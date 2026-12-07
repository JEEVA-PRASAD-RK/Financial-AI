"""Two-factor sign-in with an authenticator app (TOTP, RFC 6238).

Flow
  * Profile > Security > Turn on: POST /auth/2fa/setup returns a new secret,
    an otpauth:// link and a QR code (SVG). The secret is stored encrypted and
    is not active yet.
  * The user types the 6-digit code from the app: POST /auth/2fa/enable turns
    it on and returns 8 one-time recovery codes (shown once, stored hashed).
  * Sign-in: after the password (or Google) check, an account with 2FA gets
    {"two_factor_required": true, "challenge": ...} instead of a session. The
    challenge is a 5-minute token signed with a separate key, so it can never
    be used as an access token. POST /auth/2fa/verify with the challenge and a
    code (or a recovery code) starts the session.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from jose import JWTError, jwt
from pydantic import BaseModel, Field

from . import db
from .auth import get_current_user
from .config import get_jwt_secret_key
from .limits import WindowLimiter

ISSUER = "Finace"
DIGITS = 6
PERIOD = 30
CHALLENGE_MINUTES = 5
RECOVERY_CODES = 8

VERIFY_LIMIT = WindowLimiter("2fa_verify", 8, 600, "Too many codes tried. Wait a few minutes and try again.")
router = APIRouter()


# ── TOTP ────────────────────────────────────────────────────────────────────
def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp(secret: str, at: float | None = None, step_offset: int = 0) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    counter = int((at if at is not None else time.time()) // PERIOD) + step_offset
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return f"{code:0{DIGITS}d}"


def matching_step(secret: str, code: str, at: float | None = None) -> int | None:
    """The 30-second time step the code belongs to, or None if it doesn't match."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    now_step = int((at if at is not None else time.time()) // PERIOD)
    # Accept the previous and next 30-second window for clock drift.
    for offset in (-1, 0, 1):
        if hmac.compare_digest(totp(secret, at, offset), code):
            return now_step + offset
    return None


def verify_code(secret: str, code: str, at: float | None = None) -> bool:
    return matching_step(secret, code, at) is not None


def _use_step(user_id: int, step: int) -> bool:
    """Mark a time step as used. False if this (or a later) code was already used: no replays."""
    try:
        with db.transaction() as cursor:
            cursor.execute("SELECT totp_last_step FROM users WHERE id=%s FOR UPDATE", (user_id,))
            row = cursor.fetchone() or {}
            last = row.get("totp_last_step")
            if last is not None and int(last) >= step:
                return False
            cursor.execute("UPDATE users SET totp_last_step=%s WHERE id=%s", (step, user_id))
        return True
    except Exception as exc:  # column missing on an un-migrated database: don't lock people out
        if getattr(exc, "errno", None) == 1054:
            return True
        raise


def otpauth_uri(secret: str, email: str) -> str:
    label = quote(f"{ISSUER}:{email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&digits={DIGITS}&period={PERIOD}"


def qr_svg(uri: str) -> str:
    import segno  # optional at import time so the API starts without it

    # viewBox without fixed width/height, so the page can resize it without cropping;
    # border=4 is the quiet zone the QR standard asks for (phone cameras need it).
    return segno.make(uri, error="m").svg_inline(scale=1, border=4, omitsize=True,
                                                 dark="#000000", light="#ffffff")


# ── Secret storage (encrypted with a key derived from the JWT secret) ──────
def _fernet() -> Fernet:
    key = hashlib.sha256((get_jwt_secret_key() + ":totp").encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def _hash_recovery(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").strip().lower().encode()).hexdigest()


def new_recovery_codes() -> list[str]:
    return [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(RECOVERY_CODES)]


# ── Challenge tokens (between password check and code check) ──────────────
def _challenge_key() -> str:
    return get_jwt_secret_key() + ":2fa-challenge"


def make_challenge(user_id: int) -> str:
    now = int(time.time())
    return jwt.encode({"sub": str(user_id), "iat": now, "exp": now + CHALLENGE_MINUTES * 60, "typ": "2fa"},
                      _challenge_key(), algorithm="HS256")


def read_challenge(token: str) -> int:
    try:
        claims = jwt.decode(token, _challenge_key(), algorithms=["HS256"])
        if claims.get("typ") != "2fa":
            raise JWTError("wrong type")
        return int(claims["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(401, detail="Your sign-in step expired. Please sign in again.") from None


def is_enabled(user_id: int) -> bool:
    rows = db.execute("SELECT totp_enabled FROM users WHERE id=%s", (user_id,), fetch=True)
    return bool(rows and rows[0]["totp_enabled"])


def check_second_factor(user_id: int, code: str) -> bool:
    """True for a valid app code or an unused recovery code (which is then used up)."""
    VERIFY_LIMIT.hit(f"user:{user_id}")
    rows = db.execute("SELECT totp_secret, totp_recovery FROM users WHERE id=%s", (user_id,), fetch=True)
    if not rows:
        return False
    secret = decrypt(rows[0]["totp_secret"])
    step = matching_step(secret, code) if secret else None
    if step is not None:
        return _use_step(user_id, step)
    cleaned = str(code or "").strip()
    if len(cleaned.replace("-", "")) == 8:
        try:
            hashes = json.loads(rows[0]["totp_recovery"] or "[]")
        except ValueError:
            hashes = []
        wanted = _hash_recovery(cleaned)
        if wanted in hashes:
            hashes.remove(wanted)
            db.execute("UPDATE users SET totp_recovery=%s WHERE id=%s", (json.dumps(hashes), user_id))
            return True
    return False


# ── Routes (account settings) ───────────────────────────────────────────────
class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class DisableIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    password: str = Field(default="", max_length=128)


@router.get("/auth/2fa")
def status(current_user: dict = Depends(get_current_user)):
    rows = db.execute("SELECT totp_enabled, totp_recovery FROM users WHERE id=%s", (current_user["id"],), fetch=True)
    row = rows[0] if rows else {}
    try:
        left = len(json.loads(row.get("totp_recovery") or "[]"))
    except ValueError:
        left = 0
    return {"enabled": bool(row.get("totp_enabled")), "recovery_codes_left": left}


@router.post("/auth/2fa/setup")
def setup(request: Request, current_user: dict = Depends(get_current_user)):
    from .security import require_recent_auth  # local import: security imports this module's deps
    if is_enabled(current_user["id"]):
        raise HTTPException(409, detail="Two-factor sign-in is already on.")
    require_recent_auth(request, current_user["id"])
    if is_enabled(current_user["id"]):
        raise HTTPException(409, detail="Two-factor sign-in is already on.")
    secret = new_secret()
    db.execute("UPDATE users SET totp_secret=%s, totp_enabled=0 WHERE id=%s", (encrypt(secret), current_user["id"]))
    uri = otpauth_uri(secret, current_user.get("email") or "account")
    try:
        svg = qr_svg(uri)
    except ImportError:
        svg = None
    grouped = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    return {"secret": grouped, "otpauth_uri": uri, "qr_svg": svg}


@router.post("/auth/2fa/enable")
def enable(body: CodeIn, request: Request, current_user: dict = Depends(get_current_user)):
    VERIFY_LIMIT.hit(f"user:{current_user['id']}")
    rows = db.execute("SELECT totp_secret, totp_enabled FROM users WHERE id=%s", (current_user["id"],), fetch=True)
    secret = decrypt(rows[0]["totp_secret"]) if rows else None
    if not secret:
        raise HTTPException(400, detail="Start the setup again.")
    step = matching_step(secret, body.code)
    if step is None:
        raise HTTPException(400, detail="That code didn't match. Check the time on your phone and try the newest code.")
    codes = new_recovery_codes()
    db.execute("UPDATE users SET totp_enabled=1, totp_recovery=%s, totp_last_step=%s WHERE id=%s",
               (json.dumps([_hash_recovery(c) for c in codes]), step, current_user["id"]))
    from .security import log_event, notify
    log_event(current_user["id"], "2fa_on", request)
    notify(current_user["id"], "2fa_on", request)
    return {"enabled": True, "recovery_codes": codes}


@router.post("/auth/2fa/disable")
def disable(body: DisableIn, request: Request, current_user: dict = Depends(get_current_user)):
    from .security import log_event, notify, require_recent_auth  # local import: avoids a cycle

    rows = db.execute("SELECT password_hash, auth_provider FROM users WHERE id=%s", (current_user["id"],), fetch=True)
    if not rows:
        raise HTTPException(404, detail="Account not found.")
    # Password (or a recent "confirm it's you"; Google accounts use an emailed code), plus an app code.
    require_recent_auth(request, current_user["id"], body.password or None)
    if not check_second_factor(current_user["id"], body.code):
        raise HTTPException(400, detail="That code didn't match.")
    db.execute("UPDATE users SET totp_enabled=0, totp_secret=NULL, totp_recovery=NULL, totp_last_step=NULL WHERE id=%s",
               (current_user["id"],))
    log_event(current_user["id"], "2fa_off", request)
    notify(current_user["id"], "2fa_off", request)
    return {"enabled": False}

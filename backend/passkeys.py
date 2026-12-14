"""Sign in with a passkey: the fingerprint, face or PIN of your own device.

The device keeps a private key; Finace stores only the public half, so there
is nothing here to steal or to type into a fake page. The device checks the
person (user verification is required), and the key is in their hand, so a
passkey already counts as two steps and skips the code from the phone app.

POST /auth/passkey/register/options   signed in and confirmed → what the browser must sign
POST /auth/passkey/register           save the new passkey
GET  /auth/passkeys                   list them    DELETE /auth/passkeys/{id}
POST /auth/passkey/options            anyone → a fresh question
POST /auth/passkey/verify             the signed answer → signed in
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import db, security
from .auth import get_current_user
from .limits import WindowLimiter
from .sessions import utcnow

logger = logging.getLogger(__name__)
router = APIRouter()

MINUTES = 5
MAX_PASSKEYS = 10
OPTIONS_LIMIT = WindowLimiter("passkey_options", 60, 600, "Too many tries. Wait a few minutes and try again.")
VERIFY_LIMIT = WindowLimiter("passkey_verify", 20, 600, "Too many tries. Wait a few minutes and try again.")
FAILED = "That passkey didn't work. Try again, or sign in with your password."


def _site(request: Request) -> tuple[str, str]:
    """(origin, host) of the page that asks. A passkey belongs to exactly one website name."""
    from .main import CORS_ALLOWED_ORIGINS  # local import: main imports this module
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin not in CORS_ALLOWED_ORIGINS:
        raise HTTPException(400, detail="Passkeys work only on the Finace website itself.")
    host = urlsplit(origin).hostname or ""
    if host.replace(".", "").isdigit() or ":" in host:
        raise HTTPException(400, detail="Passkeys need a website name. Open Finace at http://localhost:5517 instead.")
    return origin, host


def _hash(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _new_challenge(user_id: int | None) -> bytes:
    challenge = secrets.token_bytes(32)
    db.execute("DELETE FROM passkey_challenges WHERE expires_at < %s", (utcnow(),))
    db.execute("INSERT INTO passkey_challenges (challenge_hash, user_id, expires_at) VALUES (%s,%s,%s)",
               (_hash(challenge), user_id, utcnow() + timedelta(minutes=MINUTES)))
    return challenge


def _take_challenge(credential: dict, user_id: int | None) -> bytes:
    """The question this answer belongs to. It works once, for the person it was made for."""
    from webauthn.helpers import base64url_to_bytes

    try:
        data = json.loads(base64url_to_bytes(credential["response"]["clientDataJSON"]))
        challenge = base64url_to_bytes(data["challenge"])
    except Exception:
        raise HTTPException(400, detail=FAILED) from None
    with db.transaction() as cur:
        cur.execute("SELECT user_id FROM passkey_challenges WHERE challenge_hash=%s AND expires_at >= %s FOR UPDATE", (_hash(challenge), utcnow()))
        rows = cur.fetchall()
        if rows:
            cur.execute("DELETE FROM passkey_challenges WHERE challenge_hash=%s", (_hash(challenge),))
    if not rows or rows[0]["user_id"] != user_id:
        raise HTTPException(400, detail="That took too long. Please try again.")
    return challenge


# ── Adding one (Profile) ────────────────────────────────────────────────────
@router.post("/auth/passkey/register/options")
def register_options(request: Request, current_user: dict = Depends(security.recent_auth)):
    import webauthn
    from webauthn.helpers import base64url_to_bytes
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement,
                                          UserVerificationRequirement)
    uid = current_user["id"]
    OPTIONS_LIMIT.hit(f"user:{uid}")
    _, host = _site(request)
    have = db.execute("SELECT credential_id FROM user_passkeys WHERE user_id=%s", (uid,), fetch=True) or []
    if len(have) >= MAX_PASSKEYS:
        raise HTTPException(400, detail=f"You can have up to {MAX_PASSKEYS} passkeys. Remove one you don't use first.")
    options = webauthn.generate_registration_options(
        rp_id=host, rp_name="Finace", user_id=hashlib.sha256(f"finace-user:{uid}".encode()).digest(),
        user_name=current_user["email"], user_display_name=current_user.get("full_name") or current_user["email"],
        challenge=_new_challenge(uid), timeout=MINUTES * 60_000,
        authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.REQUIRED,
                                                               user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(r["credential_id"])) for r in have])
    return json.loads(webauthn.options_to_json(options))


class NewPasskey(BaseModel):
    credential: dict
    name: str = Field(default="", max_length=60)


@router.post("/auth/passkey/register")
def register(body: NewPasskey, request: Request, current_user: dict = Depends(security.recent_auth)):
    import webauthn
    from webauthn.helpers import bytes_to_base64url

    from .admin import device_label
    uid = current_user["id"]
    VERIFY_LIMIT.hit(f"user:{uid}")
    origin, host = _site(request)
    challenge = _take_challenge(body.credential, uid)
    try:
        made = webauthn.verify_registration_response(credential=body.credential, expected_challenge=challenge, expected_rp_id=host,
                                                     expected_origin=origin, require_user_verification=True)
    except Exception:
        logger.info("A new passkey was refused.", exc_info=True)
        raise HTTPException(400, detail="Your device's answer couldn't be checked. Please try again.") from None
    name = " ".join(body.name.split()) or device_label(request.headers.get("user-agent"))
    if db.execute("SELECT id FROM user_passkeys WHERE credential_hash=%s", (_hash(made.credential_id),), fetch=True):
        raise HTTPException(409, detail="This passkey is already saved.")
    db.execute("INSERT INTO user_passkeys (user_id, credential_hash, credential_id, public_key, sign_count, name, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
               (uid, _hash(made.credential_id), bytes_to_base64url(made.credential_id), bytes_to_base64url(made.credential_public_key),
                made.sign_count, name[:60], utcnow()))
    security.log_event(uid, "passkey_added", request)
    security.notify(uid, "passkey_added", request, detail=name[:60])
    return {"saved": True, "name": name[:60]}


@router.get("/auth/passkeys")
def list_passkeys(current_user: dict = Depends(get_current_user)):
    rows = db.execute("SELECT id, name, created_at, last_used_at FROM user_passkeys WHERE user_id=%s ORDER BY id", (current_user["id"],), fetch=True) or []
    return {"passkeys": [{"id": r["id"], "name": r["name"], "created": r["created_at"].isoformat() if r["created_at"] else None,
                          "last_used": r["last_used_at"].isoformat() if r["last_used_at"] else None} for r in rows]}


@router.delete("/auth/passkeys/{passkey_id}")
def delete_passkey(passkey_id: int, request: Request, current_user: dict = Depends(security.recent_auth)):
    uid = current_user["id"]
    rows = db.execute("SELECT name FROM user_passkeys WHERE id=%s AND user_id=%s", (passkey_id, uid), fetch=True)
    if not rows:
        raise HTTPException(404, detail="That passkey isn't there any more.")
    db.execute("DELETE FROM user_passkeys WHERE id=%s AND user_id=%s", (passkey_id, uid))
    security.log_event(uid, "passkey_removed", request)
    security.notify(uid, "passkey_removed", request, detail=rows[0]["name"])
    return {"deleted": True}


# ── Signing in with one ─────────────────────────────────────────────────────
@router.post("/auth/passkey/options")
def sign_in_options(request: Request):
    import webauthn
    from webauthn.helpers.structs import UserVerificationRequirement
    OPTIONS_LIMIT.hit(f"ip:{security.client_ip(request) or 'unknown'}")
    _, host = _site(request)
    options = webauthn.generate_authentication_options(rp_id=host, challenge=_new_challenge(None), timeout=MINUTES * 60_000,
                                                       user_verification=UserVerificationRequirement.REQUIRED)
    return json.loads(webauthn.options_to_json(options))


class PasskeyAnswer(BaseModel):
    credential: dict


@router.post("/auth/passkey/verify")
def sign_in(body: PasskeyAnswer, request: Request, response: Response):
    import webauthn
    from webauthn.helpers import base64url_to_bytes

    from .main import _session_user, _start_session
    VERIFY_LIMIT.hit(f"ip:{security.client_ip(request) or 'unknown'}")
    origin, host = _site(request)
    challenge = _take_challenge(body.credential, None)
    try:
        wanted = _hash(base64url_to_bytes(str(body.credential.get("rawId") or body.credential.get("id") or "")))
    except Exception:
        raise HTTPException(400, detail=FAILED) from None
    rows = db.execute("SELECT id, user_id, public_key, sign_count FROM user_passkeys WHERE credential_hash=%s", (wanted,), fetch=True)
    if not rows:
        raise HTTPException(400, detail="Finace doesn't know this passkey. It may have been removed. Sign in with your password.")
    row = rows[0]
    try:
        checked = webauthn.verify_authentication_response(
            credential=body.credential, expected_challenge=challenge, expected_rp_id=host, expected_origin=origin,
            credential_public_key=base64url_to_bytes(row["public_key"]), credential_current_sign_count=int(row["sign_count"]),
            require_user_verification=True)
    except Exception:
        logger.info("A passkey sign-in was refused.", exc_info=True)
        security.log_event(row["user_id"], "login_failed", request, "passkey")
        raise HTTPException(400, detail=FAILED) from None
    db.execute("UPDATE user_passkeys SET sign_count=%s, last_used_at=%s WHERE id=%s", (checked.new_sign_count, utcnow(), row["id"]))
    payload = _session_user(row["user_id"])
    security.after_sign_in(row["user_id"], request, "login_passkey")
    token = _start_session(response, row["user_id"], payload["user"]["email"], request)
    security.grant_reauth(response, row["user_id"])  # the fingerprint or PIN was just checked
    return {**payload, "token": token, "message": "Login successful."}

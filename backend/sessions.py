"""Browser sessions in httpOnly cookies, with rotating refresh tokens.

* ``finace_access``: short-lived JWT (default 30 min). Page scripts can't
  read it, so an XSS bug can no longer steal a session from localStorage.
* ``finace_refresh``: random token (default 30 days), stored only as a hash,
  sent only to ``/auth/*``. Each use rotates it; reusing an old one revokes
  the whole family (a sign the token was copied), except within a few seconds:
  two open tabs often renew at the same moment.
* Requests authenticated by cookie must also send ``X-Requested-With`` on
  unsafe methods, which cross-site forms can't add (CSRF protection on top
  of SameSite=Lax).
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException, Response

from . import db

logger = logging.getLogger(__name__)

ACCESS_COOKIE = "finace_access"
REFRESH_COOKIE = "finace_refresh"
CSRF_HEADER = "x-requested-with"


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


ACCESS_MINUTES = _int_env("FIN_AI_ACCESS_MINUTES", 30)
REFRESH_DAYS = _int_env("FIN_AI_REFRESH_DAYS", 30)
REUSE_GRACE = timedelta(seconds=10)  # two tabs renewing together, or a lost reply


def cookie_secure() -> bool:
    return os.getenv("FIN_AI_COOKIE_SECURE", "false").strip().lower() in {"1", "true", "yes", "on"}


def cookie_samesite() -> str:
    value = os.getenv("FIN_AI_COOKIE_SAMESITE", "lax").strip().lower()
    return value if value in {"lax", "strict", "none"} else "lax"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def set_cookies(response: Response, access_token: str, refresh_token: str | None) -> None:
    common = {"httponly": True, "secure": cookie_secure(), "samesite": cookie_samesite()}
    response.set_cookie(ACCESS_COOKIE, access_token, max_age=ACCESS_MINUTES * 60, path="/", **common)
    if refresh_token:
        response.set_cookie(REFRESH_COOKIE, refresh_token, max_age=REFRESH_DAYS * 86400, path="/auth", **common)


def clear_cookies(response: Response) -> None:
    for name, path in ((ACCESS_COOKIE, "/"), (REFRESH_COOKIE, "/auth")):
        response.delete_cookie(name, path=path, secure=cookie_secure(), samesite=cookie_samesite(), httponly=True)


def _insert_refresh(cursor, user_id: int, family_id: str, user_agent: str | None) -> str:
    raw = secrets.token_urlsafe(48)
    cursor.execute(
        "INSERT INTO refresh_tokens (token_hash, user_id, family_id, expires_at, user_agent) VALUES (%s,%s,%s,%s,%s)",
        (_hash(raw), user_id, family_id, utcnow() + timedelta(days=REFRESH_DAYS), (user_agent or "")[:200]),
    )
    return raw


def new_family() -> str:
    return secrets.token_hex(16)


def start(response: Response, user_id: int, access_token: str, user_agent: str | None = None,
          family_id: str | None = None) -> bool:
    """Begin a new session family and set both cookies. The access token carries
    the same family id, so ending the family ends the access token too."""
    started = True
    try:
        with db.transaction() as cursor:
            refresh = _insert_refresh(cursor, user_id, family_id or new_family(), user_agent)
    except Exception:
        # Older databases without the refresh_tokens table: access cookie only.
        logger.warning("Could not create a refresh token; session will last %s minutes.", ACCESS_MINUTES)
        refresh, started = None, False
    set_cookies(response, access_token, refresh)
    return started


class _ReuseDetected(Exception):
    """Raised inside the transaction so the family revocation is committed, not rolled back."""
    commit_transaction = True

    def __init__(self, user_id: int):
        super().__init__(user_id)
        self.user_id = user_id


def rotate(raw_refresh: str | None, user_agent: str | None) -> tuple[dict, str, str]:
    """Validate and rotate a refresh token. Returns (user row, new refresh token, family id)."""
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Your session has ended. Please sign in again.")
    try:
        return _rotate(raw_refresh, user_agent)
    except _ReuseDetected as reuse:
        try:
            from .security import on_session_reuse  # local import: security imports this module
            on_session_reuse(reuse.user_id)
        except Exception:
            logger.warning("Could not send the stolen-session alert.", exc_info=True)
        raise HTTPException(status_code=401, detail="Your session has ended. Please sign in again.") from None


def _rotate(raw_refresh: str, user_agent: str | None) -> tuple[dict, str, str]:
    now = utcnow()
    with db.transaction() as cursor:
        cursor.execute(
            "SELECT token_hash, user_id, family_id, expires_at, revoked_at FROM refresh_tokens "
            "WHERE token_hash=%s FOR UPDATE",
            (_hash(raw_refresh),),
        )
        row = cursor.fetchone()
        if row is None or row["expires_at"] <= now:
            raise HTTPException(status_code=401, detail="Your session has ended. Please sign in again.")
        if row["revoked_at"] is not None and not _just_rotated(cursor, row, now):
            # A rotated token came back: someone else may hold a copy. End them all.
            cursor.execute(
                "UPDATE refresh_tokens SET revoked_at=%s WHERE family_id=%s AND revoked_at IS NULL",
                (now, row["family_id"]),
            )
            logger.warning("Refresh token reuse detected for user %s; session family revoked.", row["user_id"])
            raise _ReuseDetected(row["user_id"])
        cursor.execute(
            "SELECT id, full_name, email, dob, created_at FROM users WHERE id=%s AND is_verified=1",
            (row["user_id"],),
        )
        user = cursor.fetchone()
        if user is None:
            raise HTTPException(status_code=401, detail="Authenticated account is unavailable.")
        cursor.execute("UPDATE refresh_tokens SET revoked_at=%s WHERE token_hash=%s AND revoked_at IS NULL", (now, row["token_hash"]))
        new_raw = _insert_refresh(cursor, user["id"], row["family_id"], user_agent)
    return user, new_raw, row["family_id"]


def _just_rotated(cursor, row: dict, now: datetime) -> bool:
    """True when this token was renewed seconds ago and the session is still open.

    After sign-out (or a theft alert) the family has no open token left, so an
    old token can't bring the session back."""
    if now - row["revoked_at"] > REUSE_GRACE:
        return False
    cursor.execute("SELECT COUNT(*) AS n FROM refresh_tokens WHERE family_id=%s AND revoked_at IS NULL", (row["family_id"],))
    return bool((cursor.fetchone() or {}).get("n"))


def revoke(raw_refresh: str | None) -> None:
    if not raw_refresh:
        return
    try:
        rows = db.execute("SELECT family_id FROM refresh_tokens WHERE token_hash=%s", (_hash(raw_refresh),), fetch=True)
        if rows:
            db.execute(
                "UPDATE refresh_tokens SET revoked_at=%s WHERE family_id=%s AND revoked_at IS NULL",
                (utcnow(), rows[0]["family_id"]),
            )
    except Exception:
        logger.warning("Could not revoke refresh token.", exc_info=True)


def revoke_all(cursor, user_id: int) -> None:
    cursor.execute(
        "UPDATE refresh_tokens SET revoked_at=%s WHERE user_id=%s AND revoked_at IS NULL",
        (utcnow(), user_id),
    )


def purge_expired() -> None:
    try:
        db.execute("DELETE FROM refresh_tokens WHERE expires_at < %s", (utcnow() - timedelta(days=1),))
    except Exception:
        pass


# ── Google sign-in ─────────────────────────────────────────────────────────
def google_client_id() -> str:
    return os.getenv("FIN_AI_GOOGLE_CLIENT_ID", "").strip()


async def verify_google_credential(credential: str) -> dict:
    """Verify a Google Identity Services ID token; returns its claims."""
    client_id = google_client_id()
    if not client_id:
        raise HTTPException(status_code=404, detail="Google sign-in is not enabled.")
    if not credential or len(credential) > 4096:
        raise HTTPException(status_code=400, detail="Missing Google credential.")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            res = await client.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": credential})
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Couldn't reach Google. Please try again.") from exc
    if res.status_code != 200:
        raise HTTPException(status_code=401, detail="Google sign-in failed. Please try again.")
    claims = res.json()
    if (
        claims.get("aud") != client_id
        or claims.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}
        or str(claims.get("email_verified")).lower() != "true"
        or not claims.get("email")
        or not claims.get("sub")
    ):
        raise HTTPException(status_code=401, detail="Google sign-in failed. Please try again.")
    try:
        if int(claims.get("exp", 0)) < int(utcnow().replace(tzinfo=timezone.utc).timestamp()):
            raise HTTPException(status_code=401, detail="Google sign-in expired. Please try again.")
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Google sign-in failed. Please try again.") from None
    return claims

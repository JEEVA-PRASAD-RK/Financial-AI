import calendar
import logging

import jwt
import mysql.connector
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError as JWTError

from . import db, sessions
from .config import get_jwt_secret_key

ALGORITHM = "HS256"
bearer_scheme = HTTPBearer(auto_error=False)
logger = logging.getLogger(__name__)

# Flipped off automatically if the users.password_changed_at migration has not
# run yet, so authentication keeps working on an un-migrated database.
_session_revocation_supported = True


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def _fetch_user(user_id: int, family_id: str | None = None) -> dict | None:
    global _session_revocation_supported
    with db.connection() as conn:
        if _session_revocation_supported:
            cursor = conn.cursor(dictionary=True)
            try:
                if family_id:
                    # The sign-in this token belongs to must still be open, so
                    # signing out (here or from another device) works at once.
                    cursor.execute(
                        "SELECT id, email, full_name, password_changed_at, (SELECT COUNT(*) FROM refresh_tokens r "
                        "WHERE r.family_id=%s AND r.user_id=users.id AND r.revoked_at IS NULL) AS open_sessions "
                        "FROM users WHERE id=%s AND is_verified=1",
                        (family_id, user_id),
                    )
                    user = cursor.fetchone()
                    if user is not None and not user.pop("open_sessions", 1):
                        return None
                    return user
                cursor.execute(
                    "SELECT id, email, full_name, password_changed_at FROM users "
                    "WHERE id=%s AND is_verified=1",
                    (user_id,),
                )
                return cursor.fetchone()
            except mysql.connector.Error as exc:
                if getattr(exc, "errno", None) != 1054:  # 1054 = unknown column
                    raise
                _session_revocation_supported = False
                logger.warning(
                    "users.password_changed_at is missing; restart the API so the "
                    "startup migration can add it."
                )
            finally:
                cursor.close()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT id, email, full_name FROM users WHERE id=%s AND is_verified=1",
                (user_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _token_from(credentials: HTTPAuthorizationCredentials | None, request: Request | None) -> str | None:
    if credentials is not None and credentials.scheme.lower() == "bearer":
        return credentials.credentials
    if request is None:
        return None
    token = request.cookies.get(sessions.ACCESS_COOKIE)
    if token and request.method not in SAFE_METHODS and not request.headers.get(sessions.CSRF_HEADER):
        # Cookies ride along on cross-site requests; a custom header cannot.
        raise HTTPException(status_code=403, detail="Missing request header. Please reload the page.")
    return token


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    request: Request = None,
) -> dict:
    token = _token_from(credentials, request)
    if not token:
        raise _unauthorized("Authentication required.")

    try:
        claims = jwt.decode(
            token,
            get_jwt_secret_key(),
            algorithms=[ALGORITHM],
        )
        if claims.get("purpose") is not None:
            raise JWTError("Token purpose is not valid for application access.")
        user_id = int(claims["sub"])
        issued_at = int(claims.get("iat") or 0)
        family_id = str(claims.get("sid") or "") or None
    except (JWTError, KeyError, TypeError, ValueError):
        raise _unauthorized("Invalid or expired authentication token.") from None

    user = _fetch_user(user_id, family_id) if family_id else _fetch_user(user_id)
    if user is None:
        raise _unauthorized("Your session has ended. Please sign in again." if family_id
                            else "Authenticated account is unavailable.")

    # A password reset revokes every session issued before it.
    changed_at = user.pop("password_changed_at", None)
    if changed_at is not None and issued_at < calendar.timegm(changed_at.timetuple()):
        raise _unauthorized("Your session has ended. Please sign in again.")
    try:
        from .admin import record_activity  # local import: admin imports this module
        record_activity(user["id"])
    except Exception:
        pass
    return user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    request: Request = None,
) -> dict | None:
    has_cookie = request is not None and bool(request.cookies.get(sessions.ACCESS_COOKIE))
    if credentials is None and not has_cookie:
        return None
    return get_current_user(credentials, request)


def require_user_id(requested_user_id: int, current_user: dict) -> None:
    if requested_user_id != current_user["id"]:
        raise HTTPException(status_code=403, detail="Access to this user's data is forbidden.")

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
import mysql.connector

from .config import get_database_config, get_jwt_secret_key

ALGORITHM = "HS256"
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = jwt.decode(
            credentials.credentials,
            get_jwt_secret_key(),
            algorithms=[ALGORITHM],
        )
        if claims.get("purpose") is not None:
            raise JWTError("Token purpose is not valid for application access.")
        user_id = int(claims["sub"])
    except (JWTError, KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    conn = mysql.connector.connect(**get_database_config())
    try:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT id, email, full_name FROM users "
                "WHERE id=%s AND is_verified=1",
                (user_id,),
            )
            user = cursor.fetchone()
        finally:
            cursor.close()
    finally:
        conn.close()

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Authenticated account is unavailable.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict | None:
    if credentials is None:
        return None
    return get_current_user(credentials)


def require_user_id(requested_user_id: int, current_user: dict) -> None:
    if requested_user_id != current_user["id"]:
        raise HTTPException(status_code=403, detail="Access to this user's data is forbidden.")

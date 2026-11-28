"""Encryption at rest for bank statement transactions.

Statement rows hold every transaction a user uploaded (payees, amounts,
UPI references). They are stored as "enc:v1:<Fernet token>" so a leaked
database dump or backup does not expose them.

Key: FIN_AI_DATA_KEY (a Fernet key: 32 url-safe base64 bytes). Without it,
a key is derived from the JWT secret so development works out of the box;
set FIN_AI_DATA_KEY in production so rotating the JWT secret never makes
old statements unreadable.

Rows written before encryption existed are plain JSON; open_json() reads
both, and encrypt_existing() converts old rows once at startup.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from . import db
from .config import get_jwt_secret_key

logger = logging.getLogger(__name__)
PREFIX = "enc:v1:"


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    configured = os.getenv("FIN_AI_DATA_KEY", "").strip()
    if configured:
        return Fernet(configured.encode())
    derived = hashlib.sha256((get_jwt_secret_key() + ":statement-data").encode()).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def seal(text: str | None) -> str:
    """Encrypt a JSON string for storage (idempotent)."""
    text = text or "[]"
    if text.startswith(PREFIX):
        return text
    return PREFIX + _fernet().encrypt(text.encode("utf-8")).decode("ascii")


def open_text(stored: str | None, default: str = "[]") -> str:
    """Decrypt a stored value; plain (pre-encryption) values pass through."""
    if not stored:
        return default
    if not stored.startswith(PREFIX):
        return stored
    try:
        return _fernet().decrypt(stored[len(PREFIX):].encode("ascii")).decode("utf-8")
    except InvalidToken:
        logger.error("A statement could not be decrypted (wrong FIN_AI_DATA_KEY?).")
        return default


def open_json(stored: str | None, default=None):
    try:
        return json.loads(open_text(stored, json.dumps(default if default is not None else [])))
    except ValueError:
        return default if default is not None else []


def encrypt_existing(batch: int = 200) -> int:
    """Encrypt statement rows saved before encryption existed. Safe to rerun."""
    done = 0
    while True:
        rows = db.execute(
            "SELECT id, transactions_json FROM user_statements "
            "WHERE transactions_json IS NOT NULL AND transactions_json NOT LIKE 'enc:v1:%%' LIMIT %s",
            (batch,), fetch=True,
        ) or []
        if not rows:
            break
        for row in rows:
            db.execute("UPDATE user_statements SET transactions_json=%s WHERE id=%s",
                       (seal(row["transactions_json"]), row["id"]))
        done += len(rows)
    if done:
        logger.info("Encrypted %s existing statement(s).", done)
    return done

"""Encryption at rest for bank statement transactions.

Statement rows hold every transaction a user uploaded (payees, amounts,
UPI references). They are stored as "enc:v1:<Fernet token>" so a leaked
database dump or backup does not expose them.

Key: FIN_AI_DATA_KEY (a Fernet key: 32 url-safe base64 bytes). Without it,
a key is derived from the JWT secret so development works out of the box;
set FIN_AI_DATA_KEY in production so rotating the JWT secret never makes
old statements unreadable.

Adding FIN_AI_DATA_KEY later is safe: rows sealed with the derived key can
still be read. Run ``python -m backend.crypto rekey`` once afterwards to seal
them again with the new key; only then may the JWT secret be changed.
To replace FIN_AI_DATA_KEY itself, put the old one in FIN_AI_DATA_KEY_OLD,
rekey, and then remove it.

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

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from . import db
from .config import get_jwt_secret_key

logger = logging.getLogger(__name__)
PREFIX = "enc:v1:"


def derived_key(purpose: str) -> bytes:
    """A Fernet key made from the JWT secret, for servers without FIN_AI_DATA_KEY."""
    return base64.urlsafe_b64encode(hashlib.sha256((get_jwt_secret_key() + ":" + purpose).encode()).digest())


def keyring(purpose: str) -> MultiFernet:
    """Encrypts with the first key; reads anything sealed with any of them."""
    keys = [k for k in (os.getenv("FIN_AI_DATA_KEY", "").strip(), os.getenv("FIN_AI_DATA_KEY_OLD", "").strip()) if k]
    return MultiFernet([Fernet(k) for k in (*keys, derived_key(purpose))])


@lru_cache(maxsize=1)
def _fernet() -> MultiFernet:
    return keyring("statement-data")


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


def seal_text(text: str | None) -> str:
    """Encrypt any text for storage; empty stays empty (idempotent)."""
    if not text:
        return text or ""
    return seal(text)


def open_plain(stored: str | None) -> str:
    """Read text stored by seal_text (plain older values pass through)."""
    return open_text(stored, "") if stored else (stored or "")


def encrypt_existing_chats(batch: int = 500) -> int:
    """Encrypt chat messages and titles saved before chat encryption existed. Safe to rerun."""
    done = 0
    for table, column in (("chat_messages", "content"), ("chat_conversations", "title")):
        while True:
            rows = db.execute(
                f"SELECT id, {column} AS value FROM {table} WHERE {column} <> '' AND {column} NOT LIKE 'enc:v1:%%' LIMIT %s",
                (batch,), fetch=True,
            ) or []
            if not rows:
                break
            for row in rows:
                db.execute(f"UPDATE {table} SET {column}=%s WHERE id=%s", (seal(row["value"]), row["id"]))
            done += len(rows)
    if done:
        logger.info("Encrypted %s existing chat row(s).", done)
    return done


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


def rekey(batch: int = 200) -> int:
    """Seal every stored row again with the current key. Safe to rerun or interrupt."""
    _fernet.cache_clear()  # the keys may have changed since they were last read
    current = Fernet(os.getenv("FIN_AI_DATA_KEY", "").strip() or derived_key("statement-data"))
    done = 0
    for table, column in (("user_statements", "transactions_json"), ("chat_messages", "content"), ("chat_conversations", "title")):
        last = 0
        while True:
            rows = db.execute(f"SELECT id, {column} AS value FROM {table} WHERE id > %s AND {column} LIKE 'enc:v1:%%' ORDER BY id LIMIT %s",
                              (last, batch), fetch=True) or []
            if not rows:
                break
            for row in rows:
                last = row["id"]
                token = row["value"][len(PREFIX):].encode("ascii")
                try:
                    current.decrypt(token)
                    continue  # already sealed with the current key
                except InvalidToken:
                    pass
                try:
                    fresh = _fernet().rotate(token)
                except InvalidToken:
                    logger.error("%s row %s can't be read with any key; left as it is.", table, last)
                    continue
                db.execute(f"UPDATE {table} SET {column}=%s WHERE id=%s", (PREFIX + fresh.decode("ascii"), last))
                done += 1
    from . import twofactor  # local import: twofactor imports this module
    for row in db.execute("SELECT id, totp_secret FROM users WHERE totp_secret IS NOT NULL AND totp_secret <> ''", fetch=True) or []:
        secret = twofactor.decrypt(row["totp_secret"])
        if secret:
            db.execute("UPDATE users SET totp_secret=%s WHERE id=%s", (twofactor.encrypt(secret), row["id"]))
            done += 1
    return done


if __name__ == "__main__":
    import sys
    if sys.argv[1:] != ["rekey"]:
        sys.exit("Usage: python -m backend.crypto rekey")
    print(f"Sealed {rekey()} row(s) with the current key.")

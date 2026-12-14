"""Shared MySQL access for every router.

Before this module each query opened (and tore down) its own TCP connection,
so a single page load could create 5-10 MySQL connections and a burst of
logins exhausted MySQL's default ``max_connections`` (151).  All database work
now goes through one bounded connection pool:

* ``connection()`` / ``transaction()`` are for synchronous code (``def``
  endpoints, which FastAPI already runs in a worker thread).
* ``async_transaction()`` is for ``async def`` endpoints: the potentially
  blocking "wait for a free connection" step runs in a worker thread so the
  event loop never stalls.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

import mysql.connector
from fastapi import HTTPException
from mysql.connector import pooling
from starlette.concurrency import run_in_threadpool

from .config import get_database_config

logger = logging.getLogger(__name__)


def _int_env(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(low, min(high, value))


def _float_env(name: str, default: float) -> float:
    try:
        return max(0.1, float(os.getenv(name, str(default))))
    except ValueError:
        return default


# mysql-connector caps a pool at 32 connections.  Run more uvicorn workers
# (each with its own pool) to go beyond that; keep
# workers x FIN_AI_DB_POOL_SIZE below MySQL's max_connections.
POOL_SIZE = _int_env("FIN_AI_DB_POOL_SIZE", 16, 1, pooling.CNX_POOL_MAXSIZE)
ACQUIRE_TIMEOUT = _float_env("FIN_AI_DB_ACQUIRE_TIMEOUT", 10.0)
BUSY_DETAIL = "The service is busy right now. Please try again in a moment."

_pool: pooling.MySQLConnectionPool | None = None
_pool_lock = threading.Lock()
# The pool raises immediately when it is empty; this semaphore makes callers
# wait (up to ACQUIRE_TIMEOUT) for a connection to be returned instead.
_slots = threading.BoundedSemaphore(POOL_SIZE)


MAX_AMOUNT = 9_999_999_999.99  # the smallest money column is DECIMAL(12,2)


def _get_pool() -> pooling.MySQLConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = pooling.MySQLConnectionPool(
                    pool_name="finace",
                    pool_size=POOL_SIZE,
                    pool_reset_session=True,
                    **get_database_config(),
                )
    return _pool


def _open():
    """Return a raw connection.  Tests patch this to inject fakes."""
    return _get_pool().get_connection()


def acquire():
    """Block (in the calling thread) until a pooled connection is available."""
    if not _slots.acquire(timeout=ACQUIRE_TIMEOUT):
        logger.warning("Database pool exhausted for %.1fs.", ACQUIRE_TIMEOUT)
        raise HTTPException(status_code=503, detail=BUSY_DETAIL)
    try:
        return _open()
    except BaseException:
        _slots.release()
        raise


def release(conn) -> None:
    """Return a connection to the pool (pooled ``close()`` does not disconnect)."""
    try:
        conn.close()
    except Exception:  # pragma: no cover - defensive
        logger.warning("Failed to return a database connection to the pool.", exc_info=True)
    finally:
        _slots.release()


@contextmanager
def connection() -> Iterator[Any]:
    conn = acquire()
    try:
        yield conn
    finally:
        release(conn)


_unit: ContextVar[Any] = ContextVar("db_unit", default=None)


@contextmanager
def all_or_nothing() -> Iterator[None]:
    """Every execute() inside runs on one connection and is saved together at
    the end, or not at all if something fails."""
    if _unit.get() is not None:
        yield
        return
    with connection() as conn:
        conn.start_transaction()
        token = _unit.set(conn)
        try:
            yield
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            _unit.reset(token)


@contextmanager
def transaction() -> Iterator[Any]:
    """Run several statements atomically; yields a dictionary cursor."""
    with connection() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            conn.start_transaction()
            yield cursor
            conn.commit()
        except BaseException as exc:
            # Some errors must keep what was written (e.g. a wrong-code counter).
            if getattr(exc, "commit_transaction", False):
                conn.commit()
            else:
                conn.rollback()
            raise
        finally:
            cursor.close()


@asynccontextmanager
async def async_transaction():
    """Like ``transaction()`` but safe to use from ``async def`` code.

    Waiting for a free connection happens in a worker thread; the individual
    statements are short and run on the event loop.
    """
    conn = await run_in_threadpool(acquire)
    try:
        cursor = conn.cursor(dictionary=True)
        try:
            conn.start_transaction()
            yield cursor
            conn.commit()
        except BaseException as exc:
            # Some errors must keep what was written (e.g. a wrong-code counter).
            if getattr(exc, "commit_transaction", False):
                conn.commit()
            else:
                conn.rollback()
            raise
        finally:
            cursor.close()
    finally:
        release(conn)


def execute(sql: str, params=None, fetch: bool = False):
    """Run one statement in autocommit mode.

    Returns the fetched rows when ``fetch`` is true, otherwise the
    ``lastrowid`` of the statement.
    """
    shared = _unit.get()
    if shared is not None:
        return _run(shared, sql, params, fetch)
    with connection() as conn:
        return _run(conn, sql, params, fetch, commit=not fetch)


def _run(conn, sql: str, params, fetch: bool, commit: bool = False):
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(sql, params or ())
        if fetch:
            return cursor.fetchall()
        if commit:
            conn.commit()
        return cursor.lastrowid
    finally:
        cursor.close()


__all__ = [
    "ACQUIRE_TIMEOUT",
    "BUSY_DETAIL",
    "MAX_AMOUNT",
    "POOL_SIZE",
    "acquire",
    "all_or_nothing",
    "async_transaction",
    "connection",
    "execute",
    "mysql",
    "release",
    "transaction",
]

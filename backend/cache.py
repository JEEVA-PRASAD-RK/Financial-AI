"""Shared counters and small caches: Redis when configured, memory otherwise.

Set ``FIN_AI_REDIS_URL`` (e.g. ``redis://localhost:6379/0``) and install
``redis`` (backend/requirements-optional.txt) to share rate limits and caches
across workers and servers. If Redis is missing or goes down, everything
falls back to per-process memory instead of failing requests.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time

logger = logging.getLogger(__name__)

_client = None
_client_lock = threading.Lock()
_disabled_until = 0.0
_memory: dict[str, tuple[float, object]] = {}
_memory_lock = threading.Lock()
MAX_MEMORY_KEYS = 5000


def redis_client():
    """Return a connected Redis client or None (cached; retries after 30 s)."""
    global _client, _disabled_until
    url = os.getenv("FIN_AI_REDIS_URL", "").strip()
    if not url or time.monotonic() < _disabled_until:
        return None
    if _client is not None:
        return _client
    with _client_lock:
        if _client is None:
            try:
                import redis  # type: ignore
                client = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5, decode_responses=True)
                client.ping()
                _client = client
                logger.info("Connected to Redis.")
            except Exception as exc:  # ImportError or connection failure
                _disabled_until = time.monotonic() + 30
                logger.warning("Redis unavailable (%s); using in-process memory.", type(exc).__name__)
                return None
    return _client


def _redis_failed(exc: Exception) -> None:
    global _client, _disabled_until
    logger.warning("Redis error (%s); falling back to memory for 30 s.", type(exc).__name__)
    _client = None
    _disabled_until = time.monotonic() + 30


def incr_window(key: str, window_seconds: int) -> int:
    """Increment a fixed-window counter and return the new count."""
    client = redis_client()
    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            count, _ = pipe.execute()
            return int(count)
        except Exception as exc:
            _redis_failed(exc)
    now = time.monotonic()
    with _memory_lock:
        expires, value = _memory.get(key, (0.0, 0))
        if expires <= now:
            value = 0
            expires = now + window_seconds
        value = int(value) + 1
        _memory[key] = (expires, value)
        _evict(now)
        return value


def get_json(key: str):
    client = redis_client()
    if client is not None:
        try:
            raw = client.get(key)
            return json.loads(raw) if raw else None
        except Exception as exc:
            _redis_failed(exc)
    with _memory_lock:
        entry = _memory.get(key)
        if entry and entry[0] > time.monotonic():
            return entry[1]
        _memory.pop(key, None)
    return None


def set_json(key: str, value, ttl_seconds: int) -> None:
    client = redis_client()
    if client is not None:
        try:
            client.set(key, json.dumps(value, default=str), ex=ttl_seconds)
            return
        except Exception as exc:
            _redis_failed(exc)
    with _memory_lock:
        _memory[key] = (time.monotonic() + ttl_seconds, value)
        _evict(time.monotonic())


def delete(*keys: str) -> None:
    client = redis_client()
    if client is not None:
        try:
            client.delete(*keys)
        except Exception as exc:
            _redis_failed(exc)
    with _memory_lock:
        for key in keys:
            _memory.pop(key, None)


def _evict(now: float) -> None:
    if len(_memory) <= MAX_MEMORY_KEYS:
        return
    for key in [k for k, (exp, _v) in _memory.items() if exp <= now]:
        del _memory[key]
    while len(_memory) > MAX_MEMORY_KEYS:
        _memory.pop(next(iter(_memory)))


def reset_memory() -> None:
    with _memory_lock:
        _memory.clear()

"""Rate limits for expensive, non-auth endpoints (AI calls).

Authentication limits live in MySQL (see ``main._enforce_auth_rate_limit``)
because they must survive restarts. These use fixed windows in Redis when
``FIN_AI_REDIS_URL`` is set (shared by every worker/server) and per-process
memory otherwise (see backend/cache.py).
"""

from __future__ import annotations

import math
import time

from fastapi import HTTPException

from . import cache


class WindowLimiter:
    def __init__(self, name: str, limit: int, window_seconds: int, detail: str):
        self.name = name
        self.limit = limit
        self.window = window_seconds
        self.detail = detail

    def hit(self, key: str) -> None:
        now = time.time()
        bucket = int(now // self.window)
        count = cache.incr_window(f"rl:{self.name}:{key}:{bucket}", self.window)
        if count > self.limit:
            retry_after = max(1, math.ceil((bucket + 1) * self.window - now))
            raise HTTPException(status_code=429, detail=self.detail, headers={"Retry-After": str(retry_after)})

    def reset(self) -> None:
        cache.reset_memory()


# Kept for backwards compatibility with older imports.
SlidingWindowLimiter = WindowLimiter

CHAT_USER_LIMIT = WindowLimiter(
    "chat-user", 30, 10 * 60, "You're sending messages very quickly. Please wait a few minutes and try again."
)
CHAT_GUEST_LIMIT = WindowLimiter(
    "chat-guest", 20, 10 * 60, "Guest chat limit reached. Sign in to keep chatting, or try again in a few minutes."
)
SUGGESTION_LIMIT = WindowLimiter(
    "suggestion", 10, 60 * 60, "You've generated several suggestions recently. Please try again later."
)

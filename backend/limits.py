"""Small in-process rate limiter for expensive, non-auth endpoints (AI calls).

Authentication limits live in MySQL (see ``main._enforce_auth_rate_limit``)
because they must hold across restarts.  AI limits only need to stop runaway
usage and cost, so an in-memory sliding window is enough for a single
process.  When you run several uvicorn workers or servers, move this to Redis
(``INCR`` + ``EXPIRE``) so the limit is shared.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque

from fastapi import HTTPException


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float, detail: str):
        self.limit = limit
        self.window = window_seconds
        self.detail = detail
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_sweep = time.monotonic()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._sweep(now)
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= now - self.window:
                bucket.popleft()
            if len(bucket) >= self.limit:
                retry_after = max(1, math.ceil(bucket[0] + self.window - now))
                raise HTTPException(
                    status_code=429,
                    detail=self.detail,
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def _sweep(self, now: float) -> None:
        # Drop idle keys every few minutes so memory stays bounded.
        if now - self._last_sweep < 300:
            return
        self._last_sweep = now
        cutoff = now - self.window
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


CHAT_USER_LIMIT = SlidingWindowLimiter(
    30, 10 * 60, "You're sending messages very quickly. Please wait a few minutes and try again."
)
CHAT_GUEST_LIMIT = SlidingWindowLimiter(
    20, 10 * 60, "Guest chat limit reached. Sign in to keep chatting, or try again in a few minutes."
)
SUGGESTION_LIMIT = SlidingWindowLimiter(
    10, 60 * 60, "You've generated several suggestions recently. Please try again later."
)

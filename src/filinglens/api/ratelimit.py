"""Per-client request limit for the public demo API.

A fixed one-minute window per key (the client IP): simple to reason about and O(1) per request.
It is in-memory, so it is per process; the demo runs one process on one instance.

Not to be confused with `edgar/ratelimit.py`, which paces *our* outbound requests to SEC.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable

WINDOW_SECONDS = 60.0
MAX_KEYS = 10_000  # forget stale windows once this many clients are tracked


class RateLimiter:
    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        if per_minute < 1:
            raise ValueError("per_minute must be >= 1")
        self.per_minute = per_minute
        self._clock = clock
        self._windows: dict[str, tuple[float, int]] = {}  # key -> (window start, requests in it)

    def check(self, key: str) -> int | None:
        """Count one request for `key`. None if allowed, else seconds until it may retry."""
        now = self._clock()
        start, count = self._windows.get(key, (now, 0))
        if now - start >= WINDOW_SECONDS:
            start, count = now, 0
        if count >= self.per_minute:
            return max(1, math.ceil(start + WINDOW_SECONDS - now))
        if key not in self._windows and len(self._windows) >= MAX_KEYS:
            self._forget_stale(now)
        self._windows[key] = (start, count + 1)
        return None

    def _forget_stale(self, now: float) -> None:
        self._windows = {k: v for k, v in self._windows.items() if now - v[0] < WINDOW_SECONDS}

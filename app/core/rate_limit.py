"""A small, dependency-free rate limiter.

Sliding-window counters kept in memory, keyed by authenticated user (or client
IP for anonymous calls).  This is deliberately per-process: it protects a
single instance and a single user's burst behaviour.  A multi-replica
deployment should put the same policy in the ingress (see docs/deployment.md),
and this limiter stays as the last line of defence.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass

from app.core.config import settings


@dataclass
class LimitResult:
    allowed: bool
    remaining: int
    retry_after: int


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = max(1, limit)
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, cost: int = 1) -> LimitResult:
        now = time.monotonic()
        cutoff = now - self.window
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) + cost > self.limit:
                retry_after = int(self.window - (now - bucket[0])) + 1 if bucket else self.window
                return LimitResult(False, 0, max(1, retry_after))
            for _ in range(cost):
                bucket.append(now)
            return LimitResult(True, self.limit - len(bucket), 0)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)

# Expensive endpoints (generation, indexing) cost more than a GET.
ENDPOINT_COSTS: dict[str, int] = {
    "chat.ask": 5,
    "chat.stream": 5,
    "agents.run": 8,
    "documents.upload": 10,
    "documents.reindex": 10,
    "evaluation.run": 20,
    "workflows.create": 6,
}

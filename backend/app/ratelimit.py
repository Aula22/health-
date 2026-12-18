"""A small in-memory rate limiter for the one public write endpoint (listing reports).

Nothing is written to the database or to disk: client keys are salted hashes held in memory and
forgotten when the window passes. Behind a reverse proxy every visitor shares the proxy's address
unless the deployment forwards the real one (a Phase 7 task, noted in docs/ARCHITECTURE.md).
"""
from __future__ import annotations

import hashlib
import os
import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic,
                 max_keys: int = 10_000) -> None:
        self.limit, self.window, self.clock, self.max_keys = limit, window_seconds, clock, max_keys
        self._salt = os.urandom(16)
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def key(self, raw: str) -> str:
        return hashlib.sha256(self._salt + raw.encode()).hexdigest()[:24]

    def allow(self, raw: str) -> bool:
        """Count one attempt for this client; False when the client is over the limit."""
        now = self.clock()
        if len(self._hits) > self.max_keys:
            self._prune(now)
        hits = self._hits[self.key(raw)]
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True

    def retry_after(self, raw: str) -> int:
        hits = self._hits.get(self.key(raw))
        if not hits:
            return 1
        return max(1, int(self.window - (self.clock() - hits[0])) + 1)

    def _prune(self, now: float) -> None:
        for key in [k for k, hits in self._hits.items() if not hits or now - hits[-1] >= self.window]:
            del self._hits[key]

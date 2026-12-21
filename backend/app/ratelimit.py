"""In-memory per-IP rate limiting for job creation.

Two windows: a small burst limit and an hourly limit, both env-configurable.
Single-process by design (one uvicorn worker on the VPS).
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, hourly_limit: int, burst_limit: int, burst_window_seconds: int):
        self.hourly_limit = hourly_limit
        self.burst_limit = burst_limit
        self.burst_window = burst_window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check_and_record(self, ip: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds). Records the hit if allowed."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[ip]
            # Drop hits older than an hour.
            while hits and now - hits[0] >= 3600:
                hits.popleft()

            burst_hits = [t for t in hits if now - t < self.burst_window]
            if self.burst_limit > 0 and len(burst_hits) >= self.burst_limit:
                retry = int(self.burst_window - (now - burst_hits[0])) + 1
                return False, max(retry, 1)
            if self.hourly_limit > 0 and len(hits) >= self.hourly_limit:
                retry = int(3600 - (now - hits[0])) + 1
                return False, max(retry, 1)

            hits.append(now)
            return True, 0

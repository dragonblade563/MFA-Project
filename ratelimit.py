"""
Minimal in-memory sliding-window rate limiter (per key, e.g. client IP).

Limitations (documented honestly): state lives in one process's memory, so it
resets on restart and is not shared across multiple workers. A production
deployment would back this with Redis (e.g. Flask-Limiter + Redis storage).
"""
import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key, limit, window_seconds, now=None):
        """Record a hit; return False if `key` exceeded `limit` in the window."""
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self):
        with self._lock:
            self._hits.clear()

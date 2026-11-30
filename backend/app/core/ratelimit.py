"""Small in-memory rate limiter + client-IP helper (no extra dependency).
State is per process and resets on restart, which is fine for a single-worker deployment."""
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

# Only enable behind exactly ONE trusted reverse proxy / tunnel (ngrok, Cloudflare, nginx).
# The proxy appends the real client address as the LAST X-Forwarded-For entry; earlier entries can be forged.
TRUST_PROXY = os.getenv("TRUST_PROXY_HEADERS", "false").lower() in ("1", "true", "yes")


def client_ip(request) -> str:
    if TRUST_PROXY:
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[-1].strip()
    return request.client.host if getattr(request, "client", None) else "unknown"


class RateLimiter:
    def __init__(self, clock=time.monotonic):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()
        self._clock = clock

    def _prune(self, key: str, window: float) -> deque:
        q = self._hits[key]
        cutoff = self._clock() - window
        while q and q[0] <= cutoff:
            q.popleft()
        if not q:
            self._hits.pop(key, None)
            return self._hits[key]  # fresh empty deque
        return q

    def _gc(self):
        if len(self._hits) > 20000:  # bound memory under a flood of unique keys
            now = self._clock()
            for k in [k for k, q in self._hits.items() if not q or q[-1] < now - 86400]:
                self._hits.pop(k, None)

    def hit(self, key: str) -> None:
        with self._lock:
            self._gc()
            self._hits[key].append(self._clock())

    def is_blocked(self, key: str, limit: int, window: float) -> bool:
        with self._lock:
            return len(self._prune(key, window)) >= limit

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def check(self, key: str, limit: int, window: float) -> None:
        """Record one hit; raise 429 if the key already used up its limit in the window."""
        with self._lock:
            self._gc()
            q = self._prune(key, window)
            if len(q) >= limit:
                retry = max(1, int(window - (self._clock() - q[0])) + 1)
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many requests. Please try again in {retry} seconds.",
                    headers={"Retry-After": str(retry)},
                )
            q.append(self._clock())


limiter = RateLimiter()

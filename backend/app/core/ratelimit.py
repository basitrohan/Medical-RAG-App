"""Rate limiter + client-IP helper.
Default: in-memory (per process, resets on restart, no extra dependency).
Set REDIS_URL to share the state across workers/restarts; if Redis is unreachable the app keeps
working with the in-memory limiter (logged), it never fails open or crashes."""
import logging
import os
import threading
import time
import uuid
from collections import defaultdict, deque

from dotenv import load_dotenv
from fastapi import HTTPException

load_dotenv()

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


def _too_many(retry: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail=f"Too many requests. Please try again in {retry} seconds.",
        headers={"Retry-After": str(retry)},
    )


class RedisLimiter:
    """Same interface as RateLimiter, sliding window stored in Redis sorted sets (score = unix time)."""

    PREFIX = "rl:"

    def __init__(self, client, clock=time.time):
        self._r = client
        self._clock = clock

    def _k(self, key: str) -> str:
        return self.PREFIX + key

    def hit(self, key: str) -> None:
        now = self._clock()
        pipe = self._r.pipeline()
        pipe.zadd(self._k(key), {f"{now}:{uuid.uuid4().hex[:8]}": now})
        pipe.expire(self._k(key), 86400)
        pipe.execute()

    def is_blocked(self, key: str, limit: int, window: float) -> bool:
        k = self._k(key)
        pipe = self._r.pipeline()
        pipe.zremrangebyscore(k, 0, self._clock() - window)
        pipe.zcard(k)
        return pipe.execute()[-1] >= limit

    def reset(self, key: str) -> None:
        self._r.delete(self._k(key))

    def check(self, key: str, limit: int, window: float) -> None:
        # add first, then count, in one transaction: two workers can never both slip under the limit
        k, now = self._k(key), self._clock()
        member = f"{now}:{uuid.uuid4().hex[:8]}"
        pipe = self._r.pipeline(transaction=True)
        pipe.zremrangebyscore(k, 0, now - window)
        pipe.zadd(k, {member: now})
        pipe.zcard(k)
        pipe.zrange(k, 0, 0, withscores=True)
        pipe.expire(k, int(window) + 1)
        _, _, count, oldest, _ = pipe.execute()
        if count > limit:
            self._r.zrem(k, member)  # a rejected request does not extend the block
            first = oldest[0][1] if oldest else now
            raise _too_many(max(1, int(window - (now - first)) + 1))


class FallbackLimiter:
    """Use Redis; if it errors, log once and answer from the in-memory limiter instead."""

    def __init__(self, primary, fallback):
        self._p, self._f, self._warned = primary, fallback, False

    def _call(self, name, *args):
        try:
            return getattr(self._p, name)(*args)
        except HTTPException:
            raise
        except Exception as e:
            if not self._warned:
                logging.getLogger(__name__).warning("Redis rate limiter unavailable (%s: %s); using in-memory limiter", type(e).__name__, e)
                self._warned = True
            return getattr(self._f, name)(*args)

    def hit(self, key):
        return self._call("hit", key)

    def is_blocked(self, key, limit, window):
        return self._call("is_blocked", key, limit, window)

    def reset(self, key):
        return self._call("reset", key)

    def check(self, key, limit, window):
        return self._call("check", key, limit, window)


def build_limiter(url: str | None = None):
    url = os.getenv("REDIS_URL", "") if url is None else url
    memory = RateLimiter()
    if not url:
        return memory
    try:
        import redis
        client = redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        client.ping()
    except Exception as e:
        logging.getLogger(__name__).warning("REDIS_URL set but Redis is not usable (%s: %s); using in-memory limiter", type(e).__name__, e)
        return memory
    logging.getLogger(__name__).info("Rate limiting uses Redis")
    return FallbackLimiter(RedisLimiter(client), memory)


limiter = build_limiter()

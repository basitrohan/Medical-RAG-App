"""Retrieval cache: query -> the ADA chunks that retrieve() returned. NOTHING ELSE is cached.

Safety design (why this cannot weaken the guardrails)
- It sits inside retrieve(), which the API calls only AFTER the input guard and the risk triage have run on that very
  request. A cached entry therefore never lets a question skip a safety check. The guard / risk / groundedness results
  are never stored anywhere.
- Exact match only: the key is a hash of the normalised question text plus the retrieval configuration. There is no
  "similar question" matching, so one user's question cannot make another user's different question hit an entry.
- Values are public guideline text computed by our own pipeline from the ADA corpus, never user-supplied text.
- Every stored value carries an HMAC (keyed with JWT_SECRET_KEY). If someone with access to Redis edits an entry, the
  signature fails and it is treated as a miss and recomputed.
- Keys are hashes, so Redis never holds the questions themselves.
- The key includes the re-ranker, top-k, candidate count, reference filter and corpus size, so changing any of them
  (or re-ingesting the PDFs) automatically stops old entries from being served. Entries also expire (default 6 h).

Backends: in-memory (default, per process) or Redis when REDIS_URL is set. A Redis outage just means cache misses.
.env: RETRIEVAL_CACHE=true|false (default: on, but off under pytest), RETRIEVAL_CACHE_TTL_SECONDS=21600,
      RETRIEVAL_CACHE_MAX_ITEMS=500, CORPUS_VERSION=<bump after re-ingesting to force a refresh>.
"""
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from collections import OrderedDict

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger(__name__)
_PREFIX = "glyco:rc:v1:"


def enabled() -> bool:
    v = os.getenv("RETRIEVAL_CACHE")
    if v is None:
        return "PYTEST_CURRENT_TEST" not in os.environ  # keep the existing test-suite deterministic
    return v.strip().lower() in ("1", "true", "yes", "on")


def normalise(query: str) -> str:
    q = re.sub(r"\s+", " ", (query or "").strip().lower())
    return q.rstrip("?!. ")


class RetrievalCache:
    def __init__(self, ttl: int | None = None, max_items: int | None = None, redis_client=None, secret: bytes | None = None):
        self.ttl = int(ttl if ttl is not None else os.getenv("RETRIEVAL_CACHE_TTL_SECONDS", "21600"))
        self.max_items = int(max_items if max_items is not None else os.getenv("RETRIEVAL_CACHE_MAX_ITEMS", "500"))
        s = os.getenv("JWT_SECRET_KEY", "")
        self._secret = secret or (s.encode() if s else secrets.token_bytes(32))
        self._mem: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self._redis = redis_client
        self._redis_warned = False
        if self._redis is None and os.getenv("REDIS_URL"):
            try:
                import redis
                self._redis = redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=1, socket_connect_timeout=1)
            except Exception as e:  # no Redis: memory only
                log.warning("retrieval cache: Redis unavailable (%s); using memory only", type(e).__name__)

    # ---- keys and signing
    def make_key(self, query: str, fingerprint: str) -> str:
        return _PREFIX + hashlib.sha256(f"{fingerprint}\x00{normalise(query)}".encode()).hexdigest()

    def _sign(self, key: str, body: str) -> str:
        return hmac.new(self._secret, f"{key}\x00{body}".encode(), hashlib.sha256).hexdigest()

    def _pack(self, key: str, value: list) -> str:
        body = json.dumps(value, default=float, separators=(",", ":"))
        return json.dumps({"b": body, "s": self._sign(key, body)})

    def _unpack(self, key: str, raw) -> list | None:
        try:
            raw = raw.decode() if isinstance(raw, bytes) else raw
            env = json.loads(raw)
            if not hmac.compare_digest(env["s"], self._sign(key, env["b"])):
                log.warning("retrieval cache: signature mismatch, entry ignored")
                return None
            val = json.loads(env["b"])
            return val if isinstance(val, list) and val else None
        except Exception:
            return None

    # ---- get / set
    def get(self, key: str) -> list | None:
        now = time.time()
        with self._lock:
            hit = self._mem.get(key)
            if hit:
                if hit[0] > now:
                    self._mem.move_to_end(key)
                    raw = hit[1]
                else:
                    del self._mem[key]
                    hit = None
        if hit:
            return self._unpack(key, raw)
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
            except Exception as e:
                self._redis_down(e)
                return None
            if raw is not None:
                return self._unpack(key, raw)
        return None

    def set(self, key: str, value: list) -> None:
        if not value:
            return  # never cache an empty result
        try:
            packed = self._pack(key, value)
        except Exception:
            return
        with self._lock:
            self._mem[key] = (time.time() + self.ttl, packed)
            self._mem.move_to_end(key)
            while len(self._mem) > self.max_items:
                self._mem.popitem(last=False)
        if self._redis is not None:
            try:
                self._redis.setex(key, self.ttl, packed)
            except Exception as e:
                self._redis_down(e)

    def clear(self) -> None:
        with self._lock:
            self._mem.clear()

    def _redis_down(self, e: Exception) -> None:
        if not self._redis_warned:
            self._redis_warned = True
            log.warning("retrieval cache: Redis error (%s); falling back to memory for now", type(e).__name__)


_cache: RetrievalCache | None = None


def get_cache() -> RetrievalCache:
    global _cache
    if _cache is None:
        _cache = RetrievalCache()
    return _cache
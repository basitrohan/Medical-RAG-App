import json
import time

from app.retrieval.cache import RetrievalCache, normalise

CHUNKS = [{"id": "a", "text": "A1C goal <7%", "source": "ADA", "page": 3, "rerank_score": 0.9}]


class FakeRedis:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k)
    def setex(self, k, ttl, v): self.d[k] = v


class DeadRedis:
    def get(self, k): raise ConnectionError("down")
    def setex(self, k, ttl, v): raise ConnectionError("down")


def _c(**kw): return RetrievalCache(ttl=kw.pop("ttl", 60), max_items=kw.pop("max_items", 10), secret=b"s" * 32, **kw)


def test_normalise_is_exact_but_tolerates_case_space_punctuation():
    assert normalise("  What is the A1C   target? ") == normalise("what is the a1c target")
    assert normalise("A1C target") != normalise("A1C targets")  # no fuzzy matching


def test_hit_miss_and_isolation_between_keys():
    c = _c()
    k1, k2 = c.make_key("a1c target", "cfg"), c.make_key("insulin dose", "cfg")
    assert c.get(k1) is None
    c.set(k1, CHUNKS)
    assert c.get(k1) == CHUNKS and c.get(k2) is None


def test_config_change_changes_key():
    c = _c()
    assert c.make_key("q", "rerank=A") != c.make_key("q", "rerank=B")


def test_empty_results_are_not_cached():
    c = _c(); k = c.make_key("q", "cfg"); c.set(k, [])
    assert c.get(k) is None


def test_ttl_expiry():
    c = _c(ttl=0); k = c.make_key("q", "cfg"); c.set(k, CHUNKS); time.sleep(0.01)
    assert c.get(k) is None


def test_lru_bound():
    c = _c(max_items=2)
    keys = [c.make_key(f"q{i}", "cfg") for i in range(3)]
    for k in keys: c.set(k, CHUNKS)
    assert c.get(keys[0]) is None and c.get(keys[2]) == CHUNKS


def test_redis_roundtrip_shared_between_instances():
    r = FakeRedis(); a, b = _c(redis_client=r), _c(redis_client=r)
    k = a.make_key("q", "cfg"); a.set(k, CHUNKS)
    assert b.get(k) == CHUNKS  # a second worker finds it in Redis


def test_tampered_redis_entry_is_rejected():
    r = FakeRedis(); a, b = _c(redis_client=r), _c(redis_client=r)
    k = a.make_key("q", "cfg"); a.set(k, CHUNKS)
    env = json.loads(r.d[k]); env["b"] = env["b"].replace("<7%", "<15%"); r.d[k] = json.dumps(env)
    assert b.get(k) is None  # signature fails -> recomputed, poisoned text never served


def test_entry_signed_with_other_secret_is_rejected():
    r = FakeRedis(); k = "k"
    RetrievalCache(ttl=60, max_items=5, redis_client=r, secret=b"x" * 32).set(k, CHUNKS)
    assert RetrievalCache(ttl=60, max_items=5, redis_client=r, secret=b"y" * 32).get(k) is None


def test_redis_down_does_not_break_cache():
    c = _c(redis_client=DeadRedis()); k = c.make_key("q", "cfg")
    c.set(k, CHUNKS)
    assert c.get(k) == CHUNKS  # served from memory
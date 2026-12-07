"""Roles, admin endpoints and the Redis limiter (with a tiny fake Redis; no network)."""
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_auth_flow import auth, env, routes, signup_and_login  # noqa: F401  (fixtures)


@pytest.fixture
def adm(env):  # noqa: F811
    from app.api import admin
    app = FastAPI()
    app.include_router(env.routes.router)
    app.include_router(admin.router)
    env.client = TestClient(app)
    return env


def audit_query(sql):
    import sqlite3
    import app.audit.audit_log as al
    from app.core import db
    if db.is_pg():
        with db.pg_conn() as c:
            return [tuple(r) for r in c.execute(sql).fetchall()]
    return sqlite3.connect(al.DB_PATH).execute(sql).fetchall()


def make(env, name, role="user"):
    tok = signup_and_login(env, name, f"{name}@example.com")
    if role != "user":
        env.users_db.set_user_role(name, role)
    return tok


def test_new_users_are_plain_users_and_me_shows_role(adm):
    t = make(adm, "alice")
    assert adm.client.get("/me", headers=auth(t)).json() == {"username": "alice", "role": "user"}


def test_admin_routes_need_admin(adm):
    t = make(adm, "alice")
    assert adm.client.get("/admin/users").status_code == 401
    assert adm.client.get("/admin/users", headers=auth(t)).status_code == 403
    assert adm.client.post("/admin/users/alice/role", json={"role": "admin"}, headers=auth(t)).status_code == 403
    assert adm.users_db.get_user("alice")["role"] == "user"  # cannot promote yourself


def test_admin_lists_users_without_password_hashes(adm):
    make(adm, "boss", "admin"); make(adm, "bob")
    tok = adm.client.get("/me", headers=auth(make(adm, "carol", "admin")))  # sanity
    assert tok.json()["role"] == "admin"
    r = adm.client.get("/admin/users", headers=auth(signup_token(adm, "boss")))
    assert r.status_code == 200
    names = {u["username"] for u in r.json()["users"]}
    assert {"boss", "bob"} <= names and "hashed_password" not in r.text


def signup_token(env, name):
    # fresh login token for an existing user (skip the email step by minting directly)
    from app.core.security import create_access_token
    return create_access_token(name)


def test_admin_changes_role_and_it_is_audited(adm):
    make(adm, "boss", "admin"); make(adm, "bob")
    h = auth(signup_token(adm, "boss"))
    r = adm.client.post("/admin/users/bob/role", json={"role": "admin"}, headers=h)
    assert r.status_code == 200 and adm.users_db.get_user("bob")["role"] == "admin"
    assert adm.client.post("/admin/users/bob/role", json={"role": "root"}, headers=h).status_code == 400
    assert adm.client.post("/admin/users/nobody/role", json={"role": "user"}, headers=h).status_code == 404
    from app.audit.audit_log import verify_chain
    import app.audit.audit_log as al
    rows = audit_query("SELECT status, user_role, question_scrubbed FROM audit_log")
    assert ("admin", "admin", "set_role bob user->admin") in rows
    assert verify_chain(None if __import__('app.core.db', fromlist=['x']).is_pg() else al.DB_PATH)[0] is True


def test_admin_cannot_change_self(adm):
    make(adm, "boss", "admin")
    h = auth(signup_token(adm, "boss"))
    assert adm.client.post("/admin/users/boss/role", json={"role": "user"}, headers=h).status_code == 400
    assert adm.client.post("/admin/users/boss/active", json={"active": False}, headers=h).status_code == 400
    assert adm.users_db.get_user("boss")["role"] == "admin"


def test_deactivated_user_loses_access_and_demotion_is_immediate(adm):
    make(adm, "boss", "admin"); bob = make(adm, "bob", "admin")
    h = auth(signup_token(adm, "boss"))
    assert adm.client.get("/admin/users", headers=auth(bob)).status_code == 200
    adm.client.post("/admin/users/bob/role", json={"role": "user"}, headers=h)
    assert adm.client.get("/admin/users", headers=auth(bob)).status_code == 403  # old token, new role
    adm.client.post("/admin/users/bob/active", json={"active": False}, headers=h)
    assert adm.client.get("/me", headers=auth(bob)).status_code == 401


def test_audit_verify_endpoint(adm):
    make(adm, "boss", "admin")
    r = adm.client.get("/admin/audit/verify", headers=auth(signup_token(adm, "boss")))
    assert r.status_code == 200 and r.json()["ok"] is True


def test_ask_audit_records_real_role(adm):
    t = make(adm, "boss", "admin")
    adm.client.post("/ask", json={"question": "A1C target?"}, headers=auth(t))
    roles = [r[0] for r in audit_query("SELECT user_role FROM audit_log WHERE status='success'")]
    assert roles == ["admin"]


def test_old_users_table_is_migrated(tmp_path, monkeypatch):
    import sqlite3
    from app.core import users_db
    db = tmp_path / "old.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE users (username TEXT PRIMARY KEY, email TEXT UNIQUE, hashed_password TEXT NOT NULL, is_active INTEGER DEFAULT 1)")
    c.execute("INSERT INTO users (username, email, hashed_password) VALUES ('old','o@x.com','h')")
    c.commit(); c.close()
    monkeypatch.setattr(users_db, "DB_PATH", db)
    users_db.init_db(); users_db.init_db()  # idempotent
    assert users_db.get_user("old")["role"] == "user"


def test_make_admin_script(env, capsys):  # noqa: F811
    from scripts import make_admin
    signup_and_login(env, "alice")
    assert make_admin.main(["alice"]) == 0 and env.users_db.get_user("alice")["role"] == "admin"
    assert make_admin.main(["alice", "--revoke"]) == 0 and env.users_db.get_user("alice")["role"] == "user"
    assert make_admin.main(["ghost"]) == 1


# ---------------- Redis limiter ----------------
class FakeRedis:
    def __init__(self): self.z = {}
    def pipeline(self, transaction=True): return FakePipe(self)
    def delete(self, k): self.z.pop(k, None)
    def zrem(self, k, m): self.z.get(k, {}).pop(m, None)


class FakePipe:
    def __init__(self, r): self.r, self.ops = r, []
    def __getattr__(self, name):
        def add(*a, **kw): self.ops.append((name, a, kw)); return self
        return add
    def execute(self):
        out = []
        for name, a, kw in self.ops:
            z = self.r.z
            if name == "zremrangebyscore":
                k, lo, hi = a; d = z.setdefault(k, {})
                for m in [m for m, s in d.items() if lo <= s <= hi]: d.pop(m)
                out.append(0)
            elif name == "zadd":
                k, mp = a; z.setdefault(k, {}).update(mp); out.append(1)
            elif name == "zcard":
                out.append(len(z.get(a[0], {})))
            elif name == "zrange":
                items = sorted(z.get(a[0], {}).items(), key=lambda kv: kv[1])[:1]
                out.append([(m, s) for m, s in items])
            else:
                out.append(True)
        self.ops = []
        return out


def _rl(clock):
    from app.core.ratelimit import RedisLimiter
    return RedisLimiter(FakeRedis(), clock=clock)


def test_redis_limiter_blocks_after_limit_and_recovers():
    from fastapi import HTTPException
    t = [1000.0]
    rl = _rl(lambda: t[0])
    for _ in range(3):
        rl.check("k", 3, 60)
    with pytest.raises(HTTPException) as e:
        rl.check("k", 3, 60)
    assert e.value.status_code == 429 and int(e.value.headers["Retry-After"]) >= 1
    with pytest.raises(HTTPException):  # rejected hits did not extend the block
        rl.check("k", 3, 60)
    t[0] += 61
    rl.check("k", 3, 60)


def test_redis_limiter_hit_blocked_reset():
    t = [1000.0]
    rl = _rl(lambda: t[0])
    for _ in range(5):
        rl.hit("u")
    assert rl.is_blocked("u", 5, 300) is True
    rl.reset("u")
    assert rl.is_blocked("u", 5, 300) is False


def test_fallback_uses_memory_when_redis_breaks_but_keeps_429():
    from fastapi import HTTPException
    from app.core.ratelimit import FallbackLimiter, RateLimiter

    class Broken:
        def __getattr__(self, n):
            def f(*a, **k): raise ConnectionError("redis down")
            return f

    lim = FallbackLimiter(Broken(), RateLimiter())
    lim.check("k", 2, 60); lim.check("k", 2, 60)
    with pytest.raises(HTTPException) as e:
        lim.check("k", 2, 60)
    assert e.value.status_code == 429


def test_build_limiter_defaults_to_memory_and_survives_bad_url():
    from app.core.ratelimit import RateLimiter, build_limiter
    assert isinstance(build_limiter(""), RateLimiter)
    assert isinstance(build_limiter("redis://127.0.0.1:1/0"), RateLimiter)  # unreachable (or package missing) -> memory


def test_no_self_service_account_deletion(adm):
    t = make(adm, "alice")
    assert adm.client.post("/account/deactivate", headers=auth(t)).status_code in (404, 405)
    assert adm.client.delete("/admin/users/alice", headers=auth(t)).status_code == 403
    assert adm.users_db.get_user("alice")["is_active"]


def test_admin_deletes_doctor_but_audit_history_stays(adm):
    boss = make(adm, "boss", "admin"); doc = make(adm, "drbob")
    h = auth(boss)
    adm.client.post("/ask", json={"question": "A1C target?"}, headers=auth(doc))
    assert adm.client.delete("/admin/users/drbob", headers=h).json() == {"deleted": "drbob"}
    assert adm.users_db.get_user("drbob") is None
    assert adm.client.get("/me", headers=auth(doc)).status_code == 401
    ev = adm.client.get("/admin/users/drbob/logs", headers=h).json()["events"]
    assert any(e["status"] == "success" for e in ev)  # history survives account deletion
    assert adm.client.delete("/admin/users/nobody", headers=h).status_code == 404
    assert adm.client.delete("/admin/users/boss", headers=h).status_code == 400  # not yourself


def test_admin_cannot_delete_another_admin_directly(adm):
    h = auth(make(adm, "boss", "admin")); make(adm, "boss2", "admin")
    assert adm.client.delete("/admin/users/boss2", headers=h).status_code == 400
    adm.client.post("/admin/users/boss2/role", json={"role": "user"}, headers=h)
    assert adm.client.delete("/admin/users/boss2", headers=h).status_code == 200


def test_admin_can_read_one_users_logs_and_viewing_is_audited(adm):
    boss = make(adm, "boss", "admin"); doc = make(adm, "drbob"); other = make(adm, "drsue")
    for t in (doc, other):
        adm.client.post("/ask", json={"question": "What is the A1C target? call 0300 1234567"}, headers=auth(t))
    h = auth(boss)
    r = adm.client.get("/admin/users/drbob/logs", headers=h).json()["events"]
    assert r and all(e["user_id"] == "drbob" for e in r)
    assert "1234567" not in str(r) and "hash" not in str(r).lower()        # scrubbed, no hashes
    assert adm.client.get("/admin/users/drbob/logs", headers=auth(doc)).status_code == 403   # doctors cannot
    allr = adm.client.get("/admin/logs?status=success&limit=1", headers=h).json()["events"]
    assert len(allr) == 1
    assert adm.client.get("/admin/logs", headers=auth(other)).status_code == 403
    notes = [e["question_scrubbed"] for e in adm.client.get("/admin/logs?status=admin", headers=h).json()["events"]]
    assert any(n == "view_logs drbob" for n in notes)

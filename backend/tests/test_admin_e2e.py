"""Full-stack admin tests through the REAL app (app.main.app: CORS, security headers, both routers, real
signup + emailed-code login, real DB). Only the outside world is stubbed (email sending, LLM, retrieval).
Runs on SQLite by default, or on Postgres with TEST_DATABASE_URL=postgresql://... (see test_auth_flow.env)."""
import importlib
import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient

from tests.test_auth_flow import auth, env, routes, signup  # noqa: F401  (fixtures + helpers)

ORIGIN = "https://glyco.vercel.app"


@pytest.fixture
def app_env(env, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.chdir(tmp_path)  # app.main creates data/users.db relative to cwd
    monkeypatch.setenv("ALLOWED_ORIGINS", f"{ORIGIN}, http://localhost:3000")
    monkeypatch.delenv("ENABLE_DOCS", raising=False)
    sys.modules.pop("app.main", None)
    main = importlib.import_module("app.main")
    env.client = TestClient(main.app)
    env.main = main
    yield env
    sys.modules.pop("app.main", None)


def register(env, name, password="password123"):
    email = f"{name}@example.com"
    assert signup(env, name, email, password).status_code == 200
    r = env.client.post("/signup/verify", json={"username": name, "code": env.sent[email]})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def login(env, name, password="password123"):
    """The real two-step login: password, then the 6-digit code that was 'emailed'."""
    r = env.client.post("/login", data={"username": name, "password": password})
    assert r.status_code == 200 and r.json()["mfa_required"] is True, r.text
    r = env.client.post("/login/verify", json={"username": name, "code": env.login_sent[f"{name}@example.com"]})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def make_admin(env, name):
    from scripts import make_admin as script
    assert script.main([name]) == 0
    return login(env, name)  # new login, as a real admin would do


# ---------------------------------------------------------------- the whole admin lifecycle
def test_admin_lifecycle_end_to_end(app_env):
    e, c = app_env, app_env.client
    register(e, "boss"); bob_tok = register(e, "bob")
    boss = make_admin(e, "boss")
    assert c.get("/me", headers=auth(boss)).json() == {"username": "boss", "role": "admin"}
    assert c.get("/me", headers=auth(bob_tok)).json()["role"] == "user"

    # the admin sees both users and never a password hash
    users = c.get("/admin/users", headers=auth(boss))
    assert users.status_code == 200 and {"boss", "bob"} <= {u["username"] for u in users.json()["users"]}
    assert "hashed_password" not in users.text and "argon2" not in users.text

    # a normal user is refused by every admin route
    for method, path in [("get", "/admin/users"), ("get", "/admin/logs"), ("get", "/admin/audit/verify"),
                         ("post", "/admin/users/boss/role"), ("delete", "/admin/users/boss")]:
        kw = {"json": {"role": "user"}} if path.endswith("/role") else {}
        assert getattr(c, method)(path, headers=auth(bob_tok), **kw).status_code == 403, path

    # promote bob: takes effect on his EXISTING token at once (role is read from the DB on every request)
    assert c.post("/admin/users/bob/role", json={"role": "admin"}, headers=auth(boss)).status_code == 200
    assert c.get("/admin/users", headers=auth(bob_tok)).status_code == 200
    assert c.post("/admin/users/bob/role", json={"role": "user"}, headers=auth(boss)).status_code == 200
    assert c.get("/admin/users", headers=auth(bob_tok)).status_code == 403  # demotion is instant too

    # deactivate: bob's old token stops working, he cannot log in, reactivation restores him
    assert c.post("/admin/users/bob/active", json={"active": False}, headers=auth(boss)).status_code == 200
    assert c.get("/me", headers=auth(bob_tok)).status_code == 401
    assert c.post("/login", data={"username": "bob", "password": "password123"}).status_code == 401
    assert c.post("/admin/users/bob/active", json={"active": True}, headers=auth(boss)).status_code == 200
    assert c.get("/me", headers=auth(login(e, "bob"))).status_code == 200

    # delete: account is gone, old token dead, but his audit trail stays readable
    c.post("/ask", json={"question": "What is the A1C target?"}, headers=auth(login(e, "bob")))
    assert c.delete("/admin/users/bob", headers=auth(boss)).json() == {"deleted": "bob"}
    assert e.users_db.get_user("bob") is None
    assert c.get("/me", headers=auth(bob_tok)).status_code == 401
    logs = c.get("/admin/users/bob/logs", headers=auth(boss)).json()["events"]
    assert logs, "deleted user's audit entries must survive"

    # every admin action was written to the tamper-evident log, and the chain verifies
    msgs = " | ".join(ev.get("question_scrubbed", "") or "" for ev in c.get("/admin/logs", headers=auth(boss)).json()["events"])
    for expected in ("set_role bob user->admin", "set_active bob", "delete_user bob"):
        assert expected in msgs, expected
    v = c.get("/admin/audit/verify", headers=auth(boss)).json()
    assert v["ok"] is True and v["entries_checked"] >= 5


def test_admin_cannot_lock_themselves_out_or_delete_admins(app_env):
    e, c = app_env, app_env.client
    register(e, "boss"); register(e, "carol")
    boss = make_admin(e, "boss"); make_admin(e, "carol")
    h = auth(boss)
    assert c.post("/admin/users/boss/role", json={"role": "user"}, headers=h).status_code == 400
    assert c.post("/admin/users/boss/active", json={"active": False}, headers=h).status_code == 400
    assert c.delete("/admin/users/boss", headers=h).status_code == 400
    assert c.delete("/admin/users/carol", headers=h).status_code == 400  # demote first, then delete
    assert c.post("/admin/users/ghost/role", json={"role": "user"}, headers=h).status_code == 404
    assert c.post("/admin/users/carol/role", json={"role": "superuser"}, headers=h).status_code == 400


def test_forged_or_missing_tokens_get_nothing(app_env):
    e, c = app_env, app_env.client
    register(e, "boss"); make_admin(e, "boss")
    assert c.get("/admin/users").status_code == 401
    assert c.get("/admin/users", headers=auth("not.a.jwt")).status_code == 401
    import jwt
    forged = jwt.encode({"sub": "boss", "exp": 9999999999}, "wrong-secret-" + "x" * 40, algorithm="HS256")
    assert c.get("/admin/users", headers=auth(forged)).status_code == 401


def test_make_admin_script_edge_cases(app_env):
    from scripts import make_admin as script
    assert script.main(["nobody"]) == 1
    assert script.main([]) == 2
    register(app_env, "dave")
    assert script.main(["dave"]) == 0 and app_env.users_db.get_user("dave")["role"] == "admin"
    assert script.main(["dave", "--revoke"]) == 0 and app_env.users_db.get_user("dave")["role"] == "user"


def test_audit_tamper_is_detected_through_the_api(app_env):
    """Edit one audit row directly in the database; /admin/audit/verify must flip to ok=False."""
    from app.core import db
    if db.is_pg():
        pytest.skip("tamper edit below is written for the SQLite file; Postgres is covered by test_postgres_backend")
    import app.audit.audit_log as al
    e, c = app_env, app_env.client
    register(e, "boss"); boss = make_admin(e, "boss")
    c.get("/admin/users", headers=auth(boss)); c.get("/admin/logs", headers=auth(boss))
    assert c.get("/admin/audit/verify", headers=auth(boss)).json()["ok"] is True
    con = sqlite3.connect(al.DB_PATH)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):  # layer 1: the database refuses edits
        con.execute("UPDATE audit_log SET status='ok' WHERE id=(SELECT MIN(id) FROM audit_log)")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        con.execute("DELETE FROM audit_log")
    # layer 2: an attacker with the raw file removes the triggers and edits anyway -> the hash chain catches it
    con.execute("DROP TRIGGER audit_no_update")
    con.execute("UPDATE audit_log SET status='ok' WHERE id=(SELECT MIN(id) FROM audit_log)")
    con.commit(); con.close()
    bad = c.get("/admin/audit/verify", headers=auth(boss)).json()
    assert bad["ok"] is False and bad["first_bad_id"] is not None


# ---------------------------------------------------------------- browser-facing behaviour (the bugs we actually hit)
def test_cors_preflight_allows_ngrok_header_for_the_real_frontend_only(app_env):
    c = app_env.client
    pre = c.options("/me", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "GET",
                                    "Access-Control-Request-Headers": "authorization,ngrok-skip-browser-warning"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == ORIGIN
    assert "ngrok-skip-browser-warning" in pre.headers["access-control-allow-headers"].lower()
    pre = c.options("/admin/users/bob", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "DELETE"})
    assert pre.status_code == 200 and "DELETE" in pre.headers["access-control-allow-methods"]
    # a per-deploy Vercel URL or any other site is NOT allowed
    for bad in ("https://medical-rag-fgvmo9xeq-basitrohan.vercel.app", "https://evil.example"):
        r = c.options("/me", headers={"Origin": bad, "Access-Control-Request-Method": "GET"})
        assert "access-control-allow-origin" not in r.headers


def test_errors_still_carry_cors_headers_so_the_browser_shows_the_real_error(app_env):
    """A 401/429 without CORS headers looks like a 'CORS error' in the browser and hides the true cause."""
    c = app_env.client
    r = c.get("/me", headers={"Origin": ORIGIN})
    assert r.status_code == 401 and r.headers["access-control-allow-origin"] == ORIGIN
    for _ in range(6):  # 5 failed passwords for one user trips the per-user lockout
        r = c.post("/login", data={"username": "ghost", "password": "nope-nope"}, headers={"Origin": ORIGIN})
    assert r.status_code == 429 and r.headers["access-control-allow-origin"] == ORIGIN


def test_security_headers_on_every_response_and_docs_are_off(app_env):
    c = app_env.client
    for path in ("/", "/me", "/admin/users"):
        h = c.get(path).headers
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["cache-control"] == "no-store" and h["referrer-policy"] == "no-referrer"
    assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404


def test_no_self_service_account_delete_route(app_env):
    """Regression: a friend 'deleted his account' from an old frontend; the backend must have no such route."""
    e, c = app_env, app_env.client
    tok = register(e, "alice")
    for path in ("/account/deactivate", "/account/delete", "/account"):
        for m in ("post", "delete"):
            assert getattr(c, m)(path, headers=auth(tok)).status_code in (404, 405)
    assert e.users_db.get_user("alice")["is_active"]


def test_ask_stream_route_if_present(app_env):
    if not any(getattr(r, "path", "") == "/ask/stream" for r in app_env.main.app.routes):
        pytest.skip("streaming route not installed in this checkout")
    e, c = app_env, app_env.client
    tok = register(e, "alice")
    r = c.post("/ask/stream", json={"question": "What is the A1C target?"}, headers=auth(tok))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert "event: final" in r.text or '"type": "final"' in r.text or "final" in r.text
    assert c.post("/ask/stream", json={"question": "hi"}).status_code == 401


def test_admin_user_list_has_last_active(app_env):
    e, c = app_env, app_env.client
    register(e, "boss"); register(e, "bob")
    boss = make_admin(e, "boss")
    c.post("/ask", json={"question": "What is the A1C target?"}, headers=auth(login(e, "bob")))
    users = {u["username"]: u for u in c.get("/admin/users", headers=auth(boss)).json()["users"]}
    assert users["bob"]["last_active"]  # has an audit entry
    assert "hashed_password" not in str(users)


@pytest.mark.parametrize("category", ["off_topic", "injection"])
def test_refusals_still_point_to_emergency_help(app_env, monkeypatch, category):
    """e.g. 'severe chest pain radiating down my left arm' is off-topic for Glyco but must not get a bare refusal."""
    tok = register(app_env, "alice")
    monkeypatch.setattr(app_env.routes, "check_input_safety", lambda q: {"category": category, "reason": ""})
    r = app_env.client.post("/ask", json={"question": "I have severe chest pain radiating down my left arm"}, headers=auth(tok))
    assert r.status_code == 200 and "emergency" in r.json()["answer"].lower() and r.json()["sources"] == []
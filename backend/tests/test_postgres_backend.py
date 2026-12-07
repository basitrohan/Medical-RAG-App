"""Postgres-specific checks. Skipped unless TEST_DATABASE_URL points at a throwaway database:
    TEST_DATABASE_URL=postgresql://user@localhost:5433/glyco_test pytest tests/test_postgres_backend.py"""
import os
import sqlite3
import threading

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")

os.environ.setdefault("JWT_SECRET_KEY", "k" * 48)


@pytest.fixture
def pg(monkeypatch):
    import psycopg
    from app.audit import audit_log
    from app.core import db, users_db
    monkeypatch.setattr(db, "DATABASE_URL", URL)
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS users, pending_signups, login_challenges, audit_log")
    audit_log._PG_READY.discard(URL)
    users_db.init_db()
    audit_log.ensure_schema()
    return psycopg


def test_users_roundtrip_case_insensitive_and_unique(pg):
    from app.core import users_db as u
    u.create_user("alice", "A@Example.com", "h")
    assert u.get_user("ALICE")["email"] == "A@Example.com" and u.get_user("alice")["role"] == "user"
    assert u.get_user_by_email("a@example.COM") is True
    with pytest.raises(u.INTEGRITY_ERRORS):
        u.create_user("Alice", "other@example.com", "h")      # same name, different case
    with pytest.raises(u.INTEGRITY_ERRORS):
        u.create_user("bob", "a@example.com", "h")            # same email, different case
    assert u.set_user_role("alice", "admin") and u.get_user("alice")["role"] == "admin"
    assert [x["username"] for x in u.list_users()] == ["alice"]


def test_codes_upsert_and_attempts(pg):
    from app.core import users_db as u
    u.create_login_challenge("alice", "h1", "2999-01-01T00:00:00+00:00")
    u.increment_login_attempts("ALICE")
    assert u.get_login_challenge("alice")["attempts"] == 1
    u.create_login_challenge("alice", "h2", "2999-01-01T00:00:00+00:00")   # new code resets attempts
    c = u.get_login_challenge("alice")
    assert c["code"] == "h2" and c["attempts"] == 0
    u.create_pending_signup("bob", "b@x.com", "pw", "c1", "2999-01-01T00:00:00+00:00")
    u.create_pending_signup("bob", "b2@x.com", "pw", "c2", "2999-01-01T00:00:00+00:00")
    assert u.get_pending_signup("bob")["email"] == "b2@x.com"


def test_tables_have_row_level_security_on(pg):
    with pg.connect(URL) as c:
        rows = dict(c.execute("SELECT relname, relrowsecurity FROM pg_class WHERE relname IN ('users','pending_signups','login_challenges','audit_log')").fetchall())
    assert rows and all(rows.values()), rows


def test_audit_chain_is_append_only_and_detects_tampering(pg):
    from app.audit import audit_log as al
    for i in range(3):
        al.log_event(question=f"q{i}", status="success")
    assert al.verify_chain() == (True, 3, None)
    with pg.connect(URL, autocommit=True) as c:
        for sql in ("UPDATE audit_log SET user_id='x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
            with pytest.raises(pg.Error):
                c.execute(sql)
        c.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_no_modify")   # a DBA bypassing the trigger...
        c.execute("UPDATE audit_log SET risk_level='normal' WHERE id=2")
        c.execute("ALTER TABLE audit_log ENABLE TRIGGER audit_no_modify")
    assert al.verify_chain()[:1] == (False,) and al.verify_chain()[2] == 2   # ...is still caught by the hash chain


def test_concurrent_appends_keep_the_chain_valid(pg):
    from app.audit import audit_log as al
    errs = []

    def work(k):
        for i in range(10):
            al.log_event(question=f"t{k}-{i}", status="success")

    ts = [threading.Thread(target=work, args=(k,)) for k in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert al.verify_chain() == (True, 60, None)


def test_migration_from_sqlite_keeps_users_and_a_valid_chain(pg, tmp_path, monkeypatch):
    from app.audit import audit_log as al
    from app.core import db, users_db as u
    from scripts import migrate_sqlite_to_postgres as mig

    # build a "legacy" sqlite deployment
    monkeypatch.setattr(db, "DATABASE_URL", "")
    monkeypatch.setattr(u, "DB_PATH", tmp_path / "users.db")
    monkeypatch.setattr(al, "DB_PATH", str(tmp_path / "audit.db"))
    u.init_db()
    u.create_user("alice", "a@x.com", "hash-a")
    u.create_user("boss", "b@x.com", "hash-b")
    u.set_user_role("boss", "admin")
    for i in range(4):
        al.log_event(question=f"legacy {i}", status="success", user_id="alice")
    assert al.verify_chain(str(tmp_path / "audit.db"))[0]

    # copy into a clean postgres
    monkeypatch.setattr(db, "DATABASE_URL", URL)
    with pg.connect(URL, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS users, pending_signups, login_challenges, audit_log")
    al._PG_READY.discard(URL)
    assert mig.main(["--dry-run"]) == 0
    assert mig.main([]) == 0
    assert u.get_user("boss")["role"] == "admin" and u.get_user("alice")["hashed_password"] == "hash-a"
    assert al.verify_chain() == (True, 4, None)
    al.log_event(question="after migration", status="success")   # new entries extend the copied chain
    assert al.verify_chain() == (True, 5, None)
    assert mig.main([]) == 0   # re-running is harmless
    assert al.verify_chain() == (True, 5, None)

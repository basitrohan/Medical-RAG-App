"""Unit tests for the security helpers: users DB, JWT, rate limiter, validation, email address check."""
import os
import types

os.environ.setdefault("JWT_SECRET_KEY", "k" * 48)
os.environ.setdefault("SMTP_EMAIL", "test@example.com")
os.environ.setdefault("SMTP_APP_PASSWORD", "x")

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.core import email_utils, ratelimit, security, users_db, validation  # noqa: E402


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(users_db, "DB_PATH", tmp_path / "users.db")
    users_db.init_db()
    return users_db


# ---------- users DB ----------
def test_sql_injection_payloads_are_just_data(db):
    evil = "'; DROP TABLE users; --"
    db.create_user(evil, "a@x.com", "hash")
    assert db.get_user(evil)["username"] == evil           # stored and found literally
    assert db.get_user("x' OR '1'='1") is None              # does not match everything
    assert db.get_user_by_email("a@x.com' OR '1'='1") is False
    assert db.get_user("zzz") is None and db.get_user(evil) is not None  # table still exists


def test_username_and_email_lookups_ignore_case(db):
    db.create_user("Ali", "Ali@Example.com", "h")
    assert db.get_user("ali")["username"] == "Ali"
    assert db.get_user("ALI") is not None
    assert db.get_user_by_email("ali@example.com") is True


def test_pending_attempts_counter_and_purge(db):
    db.create_pending_signup("bob", "b@x.com", "h", "codehash", "2000-01-01T00:00:00+00:00")
    assert db.get_pending_signup("bob")["attempts"] == 0
    db.increment_pending_attempts("bob")
    db.increment_pending_attempts("bob")
    assert db.get_pending_signup("bob")["attempts"] == 2
    db.purge_expired_pending("2026-01-01T00:00:00+00:00")
    assert db.get_pending_signup("bob") is None


def test_replacing_pending_signup_resets_attempts(db):
    db.create_pending_signup("bob", "b@x.com", "h", "c1", "2999-01-01T00:00:00+00:00")
    db.increment_pending_attempts("bob")
    db.create_pending_signup("bob", "b@x.com", "h", "c2", "2999-01-01T00:00:00+00:00")
    assert db.get_pending_signup("bob")["attempts"] == 0


def test_old_pending_table_is_migrated(tmp_path, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE pending_signups (username TEXT PRIMARY KEY, email TEXT NOT NULL, hashed_password TEXT NOT NULL, code TEXT NOT NULL, expires_at TEXT NOT NULL)")
    c.commit(); c.close()
    monkeypatch.setattr(users_db, "DB_PATH", path)
    users_db.init_db()
    users_db.create_pending_signup("u", "e@x.com", "h", "c", "2999-01-01T00:00:00+00:00")
    assert users_db.get_pending_signup("u")["attempts"] == 0


# ---------- JWT / accounts ----------
def test_valid_token_for_active_user(db):
    db.create_user("ali", "a@x.com", security.hash_password("password123"))
    assert security.get_current_user(security.create_access_token("ali")) == "ali"


def test_deactivated_user_token_is_rejected(db):
    db.create_user("ali", "a@x.com", security.hash_password("password123"))
    token = security.create_access_token("ali")
    db.deactivate_user("ali")
    with pytest.raises(HTTPException) as e:
        security.get_current_user(token)
    assert e.value.status_code == 401


def test_token_for_deleted_user_is_rejected(db):
    db.create_user("ali", "a@x.com", "h")
    token = security.create_access_token("ali")
    db.delete_user_permanently("ali")
    with pytest.raises(HTTPException) as e:
        security.get_current_user(token)
    assert e.value.status_code == 401


def test_forged_tokens_are_rejected(db):
    db.create_user("ali", "a@x.com", "h")
    wrong_key = jwt.encode({"sub": "ali"}, "another-secret-" * 4, algorithm="HS256")
    alg_none = jwt.encode({"sub": "ali"}, None, algorithm="none")
    for bad in (wrong_key, alg_none, "not-a-token"):
        with pytest.raises(HTTPException) as e:
            security.get_current_user(bad)
        assert e.value.status_code == 401


def test_otp_hash_is_keyed_and_deterministic():
    assert security.hash_otp("123456") == security.hash_otp("123456")
    assert security.hash_otp("123456") != security.hash_otp("123457")
    assert "123456" not in security.hash_otp("123456")


# ---------- rate limiter ----------
class Clock:
    t = 0.0


def make_limiter():
    clock = Clock()
    return ratelimit.RateLimiter(clock=lambda: clock.t), clock


def test_limiter_blocks_after_limit_and_recovers():
    lim, clock = make_limiter()
    for _ in range(3):
        lim.check("k", 3, 60)
    with pytest.raises(HTTPException) as e:
        lim.check("k", 3, 60)
    assert e.value.status_code == 429 and "Retry-After" in e.value.headers
    clock.t = 61
    lim.check("k", 3, 60)  # window passed


def test_limiter_keys_are_independent_and_reset_works():
    lim, _ = make_limiter()
    for _ in range(2):
        lim.check("a", 2, 60)
    lim.check("b", 2, 60)
    assert lim.is_blocked("a", 2, 60) and not lim.is_blocked("b", 2, 60)
    lim.reset("a")
    assert not lim.is_blocked("a", 2, 60)


def test_limiter_hit_and_is_blocked():
    lim, _ = make_limiter()
    for _ in range(4):
        assert not lim.is_blocked("u", 5, 300)
        lim.hit("u")
    lim.hit("u")
    assert lim.is_blocked("u", 5, 300)


def req(host="1.2.3.4", xff=None):
    headers = {"x-forwarded-for": xff} if xff else {}
    return types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=host))


def test_client_ip_ignores_forwarded_header_by_default(monkeypatch):
    monkeypatch.setattr(ratelimit, "TRUST_PROXY", False)
    assert ratelimit.client_ip(req(xff="9.9.9.9")) == "1.2.3.4"


def test_client_ip_uses_last_forwarded_entry_when_trusted(monkeypatch):
    monkeypatch.setattr(ratelimit, "TRUST_PROXY", True)
    # the client can forge the first entries; the trusted proxy appends the real address last
    assert ratelimit.client_ip(req(xff="6.6.6.6, 5.6.7.8")) == "5.6.7.8"
    assert ratelimit.client_ip(req()) == "1.2.3.4"


# ---------- validation ----------
def test_valid_signup_is_normalised():
    assert validation.validate_signup("  Ali_01 ", " Ali@Example.COM ", "password1") == ("ali_01", "ali@example.com")


@pytest.mark.parametrize("username", ["ab", "x" * 33, "has space", "'; DROP TABLE users; --", "a@b", ""])
def test_bad_usernames_rejected(username):
    with pytest.raises(ValueError):
        validation.validate_signup(username, "a@x.com", "password1")


@pytest.mark.parametrize("email", ["a@x.com,b@y.com", "a@x.com\nBcc: z@y.com", "a b@x.com", "nodomain", "a@x", "", "a@x.com;b@y.com", "<a@x.com>"])
def test_bad_emails_rejected(email):
    with pytest.raises(ValueError):
        validation.validate_signup("alice", email, "password1")


@pytest.mark.parametrize("password", ["short", "x" * 129, ""])
def test_bad_passwords_rejected(password):
    with pytest.raises(ValueError):
        validation.validate_signup("alice", "a@x.com", password)


# ---------- email address guard ----------
def test_email_guard_allows_single_address_only():
    email_utils._validate_single_address("a@x.com")
    for bad in ("a@x.com,b@y.com", "a@x.com\r\nBcc: z@y.com", "a b@x.com", "", "a@@x.com"):
        with pytest.raises(ValueError):
            email_utils._validate_single_address(bad)

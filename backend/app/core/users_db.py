import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path("data/users.db")


@contextmanager
def _conn():
    """One short-lived connection per call; always closed, rolled back on error."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, email TEXT UNIQUE, hashed_password TEXT NOT NULL, is_active INTEGER DEFAULT 1)")
        c.execute("""CREATE TABLE IF NOT EXISTS pending_signups (
            username TEXT PRIMARY KEY, email TEXT NOT NULL, hashed_password TEXT NOT NULL,
            code TEXT NOT NULL, expires_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS login_challenges (
            username TEXT PRIMARY KEY COLLATE NOCASE, code TEXT NOT NULL, expires_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)""")
        # migrate an older pending_signups table that has no attempts column
        cols = {r[1] for r in c.execute("PRAGMA table_info(pending_signups)")}
        if "attempts" not in cols:
            c.execute("ALTER TABLE pending_signups ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")


def get_user_by_email(email: str):
    with _conn() as c:
        row = c.execute("SELECT username FROM users WHERE lower(email) = lower(?)", (email,)).fetchone()
    return row is not None


def create_user(username: str, email: str, hashed_password: str):
    with _conn() as c:
        c.execute("INSERT INTO users (username, email, hashed_password) VALUES (?, ?, ?)", (username, email, hashed_password))


def create_pending_signup(username: str, email: str, hashed_password: str, code: str, expires_at: str):
    """`code` must already be hashed by the caller. Replacing a row resets the attempt counter."""
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO pending_signups (username, email, hashed_password, code, expires_at, attempts) VALUES (?, ?, ?, ?, ?, 0)",
            (username, email, hashed_password, code, expires_at),
        )


def get_pending_signup(username: str):
    with _conn() as c:
        row = c.execute(
            "SELECT username, email, hashed_password, code, expires_at, attempts FROM pending_signups WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone()
    if not row:
        return None
    return {"username": row[0], "email": row[1], "hashed_password": row[2], "code": row[3], "expires_at": row[4], "attempts": row[5]}


def increment_pending_attempts(username: str):
    with _conn() as c:
        c.execute("UPDATE pending_signups SET attempts = attempts + 1 WHERE username = ? COLLATE NOCASE", (username,))


def purge_expired_pending(now_iso: str):
    with _conn() as c:
        c.execute("DELETE FROM pending_signups WHERE expires_at < ?", (now_iso,))


def delete_pending_signup(username: str):
    with _conn() as c:
        c.execute("DELETE FROM pending_signups WHERE username = ? COLLATE NOCASE", (username,))


def get_user(username: str):
    with _conn() as c:
        row = c.execute(
            "SELECT username, email, hashed_password, is_active FROM users WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone()
    return {"username": row[0], "email": row[1], "hashed_password": row[2], "is_active": row[3]} if row else None


def deactivate_user(username: str):
    with _conn() as c:
        c.execute("UPDATE users SET is_active = 0 WHERE username = ? COLLATE NOCASE", (username,))


def delete_user_permanently(username: str):
    with _conn() as c:
        c.execute("DELETE FROM users WHERE username = ? COLLATE NOCASE", (username,))


# ---- login codes (second step of login): one live code per user, stored hashed
def create_login_challenge(username: str, code: str, expires_at: str):
    """`code` must already be hashed. A new code replaces any earlier one and resets the attempt counter."""
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO login_challenges (username, code, expires_at, attempts) VALUES (?, ?, ?, 0)", (username, code, expires_at))


def get_login_challenge(username: str):
    with _conn() as c:
        row = c.execute("SELECT username, code, expires_at, attempts FROM login_challenges WHERE username = ? COLLATE NOCASE", (username,)).fetchone()
    return {"username": row[0], "code": row[1], "expires_at": row[2], "attempts": row[3]} if row else None


def increment_login_attempts(username: str):
    with _conn() as c:
        c.execute("UPDATE login_challenges SET attempts = attempts + 1 WHERE username = ? COLLATE NOCASE", (username,))


def delete_login_challenge(username: str):
    with _conn() as c:
        c.execute("DELETE FROM login_challenges WHERE username = ? COLLATE NOCASE", (username,))

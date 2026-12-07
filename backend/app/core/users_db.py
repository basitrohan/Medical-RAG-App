from pathlib import Path

from app.core import db
from app.core.db import INTEGRITY_ERRORS  # noqa: F401  (re-exported for the routes)

DB_PATH = Path("data/users.db")  # used only when DATABASE_URL is not set
TABLES = ("users", "pending_signups", "login_challenges")


def _conn():
    return db.connect(DB_PATH)


def init_db():
    if db.is_pg():
        return _init_pg()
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
        # migrate an older users table that has no role column (existing users become plain 'user')
        ucols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
        if "role" not in ucols:
            c.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")


def _init_pg():
    with db.pg_conn() as c:
        c.execute("SELECT pg_advisory_xact_lock(727002)")  # several workers starting at once
        c.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, email TEXT UNIQUE, hashed_password TEXT NOT NULL, is_active INTEGER DEFAULT 1, role TEXT NOT NULL DEFAULT 'user')")
        c.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'user'")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_username_lower ON users (lower(username))")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email_lower ON users (lower(email))")
        c.execute("""CREATE TABLE IF NOT EXISTS pending_signups (
            username TEXT PRIMARY KEY, email TEXT NOT NULL, hashed_password TEXT NOT NULL,
            code TEXT NOT NULL, expires_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS login_challenges (
            username TEXT PRIMARY KEY, code TEXT NOT NULL, expires_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)""")
        # Supabase exposes the public schema through its Data API: lock the tables so the public (anon) key
        # can never read them. The backend connects as the owner role, which is not affected by RLS.
        for t in TABLES:
            c.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")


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
            "INSERT INTO pending_signups (username, email, hashed_password, code, expires_at, attempts) VALUES (?, ?, ?, ?, ?, 0) "
            "ON CONFLICT (username) DO UPDATE SET email = excluded.email, hashed_password = excluded.hashed_password, "
            "code = excluded.code, expires_at = excluded.expires_at, attempts = 0",
            (username, email, hashed_password, code, expires_at),
        )


def get_pending_signup(username: str):
    with _conn() as c:
        row = c.execute(
            "SELECT username, email, hashed_password, code, expires_at, attempts FROM pending_signups WHERE lower(username) = lower(?)",
            (username,),
        ).fetchone()
    if not row:
        return None
    return {"username": row[0], "email": row[1], "hashed_password": row[2], "code": row[3], "expires_at": row[4], "attempts": row[5]}


def increment_pending_attempts(username: str):
    with _conn() as c:
        c.execute("UPDATE pending_signups SET attempts = attempts + 1 WHERE lower(username) = lower(?)", (username,))


def purge_expired_pending(now_iso: str):
    with _conn() as c:
        c.execute("DELETE FROM pending_signups WHERE expires_at < ?", (now_iso,))


def delete_pending_signup(username: str):
    with _conn() as c:
        c.execute("DELETE FROM pending_signups WHERE lower(username) = lower(?)", (username,))


def get_user(username: str):
    with _conn() as c:
        row = c.execute(
            "SELECT username, email, hashed_password, is_active, role FROM users WHERE lower(username) = lower(?)",
            (username,),
        ).fetchone()
    return {"username": row[0], "email": row[1], "hashed_password": row[2], "is_active": row[3], "role": row[4]} if row else None


# ---- roles
ROLES = ("user", "admin")


def set_user_role(username: str, role: str) -> bool:
    """Returns False if the user does not exist. Raises ValueError for an unknown role."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    with _conn() as c:
        cur = c.execute("UPDATE users SET role = ? WHERE lower(username) = lower(?)", (role, username))
        return cur.rowcount > 0


def set_user_active(username: str, active: bool) -> bool:
    with _conn() as c:
        cur = c.execute("UPDATE users SET is_active = ? WHERE lower(username) = lower(?)", (1 if active else 0, username))
        return cur.rowcount > 0


def list_users():
    """Never returns password hashes."""
    with _conn() as c:
        rows = c.execute("SELECT username, email, role, is_active FROM users ORDER BY lower(username)").fetchall()
    return [{"username": r[0], "email": r[1], "role": r[2], "is_active": bool(r[3])} for r in rows]


def deactivate_user(username: str):
    with _conn() as c:
        c.execute("UPDATE users SET is_active = 0 WHERE lower(username) = lower(?)", (username,))


def delete_user_permanently(username: str):
    with _conn() as c:
        c.execute("DELETE FROM users WHERE lower(username) = lower(?)", (username,))


# ---- login codes (second step of login): one live code per user, stored hashed
def create_login_challenge(username: str, code: str, expires_at: str):
    """`code` must already be hashed. A new code replaces any earlier one and resets the attempt counter."""
    with _conn() as c:
        c.execute(
            "INSERT INTO login_challenges (username, code, expires_at, attempts) VALUES (?, ?, ?, 0) "
            "ON CONFLICT (username) DO UPDATE SET code = excluded.code, expires_at = excluded.expires_at, attempts = 0",
            (username, code, expires_at),
        )


def get_login_challenge(username: str):
    with _conn() as c:
        row = c.execute("SELECT username, code, expires_at, attempts FROM login_challenges WHERE lower(username) = lower(?)", (username,)).fetchone()
    return {"username": row[0], "code": row[1], "expires_at": row[2], "attempts": row[3]} if row else None


def increment_login_attempts(username: str):
    with _conn() as c:
        c.execute("UPDATE login_challenges SET attempts = attempts + 1 WHERE lower(username) = lower(?)", (username,))


def delete_login_challenge(username: str):
    with _conn() as c:
        c.execute("DELETE FROM login_challenges WHERE lower(username) = lower(?)", (username,))

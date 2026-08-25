import sqlite3
from pathlib import Path

DB_PATH = Path("data/users.db")

def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, email TEXT UNIQUE, hashed_password TEXT NOT NULL, is_active INTEGER DEFAULT 1)")
    conn.execute("""CREATE TABLE IF NOT EXISTS pending_signups (
        username TEXT PRIMARY KEY, email TEXT NOT NULL, hashed_password TEXT NOT NULL,
        code TEXT NOT NULL, expires_at TEXT NOT NULL)""")
    conn.commit()
    conn.close()

def get_user_by_email(email: str):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT username FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    return row is not None

def create_user(username: str, email: str, hashed_password: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT INTO users (username, email, hashed_password) VALUES (?, ?, ?)", (username, email, hashed_password))
    conn.commit()
    conn.close()

def create_pending_signup(username: str, email: str, hashed_password: str, code: str, expires_at: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT OR REPLACE INTO pending_signups VALUES (?, ?, ?, ?, ?)", (username, email, hashed_password, code, expires_at))
    conn.commit()
    conn.close()

def get_pending_signup(username: str):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT username, email, hashed_password, code, expires_at FROM pending_signups WHERE username = ?", (username,)).fetchone()
    conn.close()
    return {"username": row[0], "email": row[1], "hashed_password": row[2], "code": row[3], "expires_at": row[4]} if row else None

def delete_pending_signup(username: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM pending_signups WHERE username = ?", (username,))
    conn.commit()
    conn.close()

def get_user(username: str):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT username, email, hashed_password, is_active FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    return {"username": row[0], "email": row[1], "hashed_password": row[2], "is_active": row[3]} if row else None

def deactivate_user(username: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE users SET is_active = 0 WHERE username = ?", (username,))
    conn.commit()
    conn.close()

def delete_user_permanently(username: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM users WHERE username = ?", (username,))
    conn.commit()
    conn.close()
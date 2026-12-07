"""Tamper-evident audit log for POST /ask.

- Append-only: SQLite triggers reject UPDATE and DELETE on the table.
- Tamper-evident: every row stores entry_hash = SHA-256(prev_hash + the row's fields), so changing or
  removing any past row breaks the chain. Check it with:  python -m app.audit.audit_log verify
- Privacy: the question is stored scrubbed (emails, phone numbers, long digit strings removed) next to a hash
  of the original. IPs are stored only as a salted, truncated hash. Passwords and tokens are never logged.
- Storage: a separate SQLite file (AUDIT_DB_PATH) by default; the audit_log table in Postgres when DATABASE_URL is set.
- A logging failure never breaks /ask (it prints an error instead).
"""
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
from app.core import db as _db
from datetime import datetime, timezone

DB_PATH = os.getenv("AUDIT_DB_PATH", "audit.db")
SALT = os.getenv("AUDIT_SALT", "change-me")  # set a real random value in .env
GENESIS = "0" * 64
_lock = threading.Lock()

FIELDS = [
    "timestamp_utc", "user_id", "user_role", "session_id", "source_ip_hash",
    "question_scrubbed", "question_hash", "status", "blocked", "safety_category", "risk_level",
    "sources_json", "retrieval_scores_json", "grounded", "model_version", "pipeline_version",
    "response_time_ms", "error",
]
STATUSES = {"success", "blocked", "emergency", "error", "timeout", "admin"}

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    {", ".join(f"{f} TEXT" for f in FIELDS)},
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""

PG_SCHEMA = [
    f"""CREATE TABLE IF NOT EXISTS audit_log (
        id BIGSERIAL PRIMARY KEY,
        {", ".join(f"{f} TEXT" for f in FIELDS)},
        prev_hash TEXT NOT NULL,
        entry_hash TEXT NOT NULL)""",
    """CREATE OR REPLACE FUNCTION audit_log_block() RETURNS trigger AS $$
       BEGIN RAISE EXCEPTION 'audit_log is append-only'; END; $$ LANGUAGE plpgsql""",
    "DROP TRIGGER IF EXISTS audit_no_modify ON audit_log",
    "CREATE TRIGGER audit_no_modify BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_block()",
    "DROP TRIGGER IF EXISTS audit_no_truncate ON audit_log",
    "CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block()",
    "ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY",  # Supabase: the public anon key must never read it
]
_PG_READY: set = set()  # database URLs whose audit schema was created by this process
_PG_LOCK_ID = 727001   # advisory lock: serialises chain appends across all workers

# ------------------------------------------------------------------ privacy helpers
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?\d[\s().-]?){9,14}\d(?!\d)")
_LONGNUM = re.compile(r"\d{6,}")


def scrub(text: str) -> str:
    """Remove obvious identifiers. Clinical numbers (glucose, A1C, doses) are short and are kept."""
    text = _EMAIL.sub("[email]", text or "")
    text = _PHONE.sub("[phone]", text)
    return _LONGNUM.sub("[number]", text)


def hash_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def hash_ip(ip: str | None) -> str | None:
    return hashlib.sha256(f"{SALT}:{ip}".encode()).hexdigest()[:16] if ip else None


# ------------------------------------------------------------------ storage
def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def ensure_schema() -> None:
    """Create the audit table if needed (both backends). Safe to call repeatedly."""
    if _db.is_pg():
        if _db.DATABASE_URL in _PG_READY:
            return
        with _db.pg_conn() as c:
            c.execute("SELECT pg_advisory_xact_lock(727003)")
            for stmt in PG_SCHEMA:
                c.execute(stmt)
        _PG_READY.add(_db.DATABASE_URL)
    else:
        _connect().close()


def _canonical(row: dict) -> str:
    return json.dumps([row.get(f) for f in FIELDS], ensure_ascii=False, separators=(",", ":"))


def _entry_hash(prev_hash: str, row: dict) -> str:
    return hashlib.sha256((prev_hash + _canonical(row)).encode("utf-8")).hexdigest()


def log_event(*, question: str, status: str, user_id=None, user_role=None, session_id=None, source_ip=None,
              blocked: bool = False, safety_category=None, risk_level=None, sources=None,
              retrieval_scores=None, grounded=None, model_version=None, pipeline_version=None,
              response_time_ms=None, error=None) -> None:
    """Append one entry. Never raises."""
    try:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {sorted(STATUSES)}")
        row = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            "user_id": None if user_id is None else str(user_id),
            "user_role": user_role,
            "session_id": session_id,
            "source_ip_hash": hash_ip(source_ip),
            "question_scrubbed": scrub(question),
            "question_hash": hash_text(question),
            "status": status,
            "blocked": int(bool(blocked)),
            "safety_category": safety_category,
            "risk_level": risk_level,
            "sources_json": json.dumps(sources or [], ensure_ascii=False),
            "retrieval_scores_json": json.dumps(retrieval_scores or [], ensure_ascii=False),
            "grounded": None if grounded is None else int(bool(grounded)),
            "model_version": model_version,
            "pipeline_version": pipeline_version,
            "response_time_ms": None if response_time_ms is None else int(response_time_ms),
            "error": (error or None) and str(error)[:500],
        }
        row = {k: (None if v is None else str(v)) for k, v in row.items()}
        if _db.is_pg():
            _append_pg(row)
            return
        with _lock:
            conn = _connect()
            try:
                conn.execute("BEGIN IMMEDIATE")  # lock so two requests can't both extend the same chain end
                last = conn.execute("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
                prev = last[0] if last else GENESIS
                digest = _entry_hash(prev, row)
                conn.execute(
                    f"INSERT INTO audit_log ({', '.join(FIELDS)}, prev_hash, entry_hash) "
                    f"VALUES ({', '.join('?' * len(FIELDS))}, ?, ?)",
                    [row[f] for f in FIELDS] + [prev, digest],
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()
    except Exception as e:  # audit problems must be loud but must not take /ask down
        print(f"[audit] FAILED to write audit entry: {type(e).__name__}: {e}", file=sys.stderr)


VIEW_FIELDS = ["id", "timestamp_utc", "user_id", "user_role", "status", "blocked", "safety_category",
               "risk_level", "question_scrubbed", "grounded", "response_time_ms", "error"]


def query_events(user_id: str | None = None, status: str | None = None, limit: int = 50, offset: int = 0) -> list[dict]:
    """Newest first. Used by the admin endpoints; returns the scrubbed question, never hashes or IP hashes."""
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    where, args = [], []
    if user_id:
        where.append("lower(user_id) = lower(?)"); args.append(user_id)
    if status:
        where.append("status = ?"); args.append(status)
    sql = (f"SELECT {', '.join(VIEW_FIELDS)} FROM audit_log" + (f" WHERE {' AND '.join(where)}" if where else "")
           + " ORDER BY id DESC LIMIT ? OFFSET ?")
    args += [limit, offset]
    ensure_schema()
    if _db.is_pg():
        with _db.pg_conn() as c:
            rows = c.execute(sql, args).fetchall()
    else:
        conn = sqlite3.connect(DB_PATH)
        try:
            rows = conn.execute(sql, args).fetchall()
        finally:
            conn.close()
    return [dict(zip(VIEW_FIELDS, r)) for r in rows]


def _append_pg(row: dict) -> None:
    ensure_schema()
    with _db.pg_conn() as c:  # one transaction: commits when the block ends
        c.execute("SELECT pg_advisory_xact_lock(?)", (_PG_LOCK_ID,))  # two workers can't extend the same chain end
        last = c.execute("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev = last[0] if last else GENESIS
        digest = _entry_hash(prev, row)
        c.execute(
            f"INSERT INTO audit_log ({', '.join(FIELDS)}, prev_hash, entry_hash) "
            f"VALUES ({', '.join('?' * len(FIELDS))}, ?, ?)",
            [row[f] for f in FIELDS] + [prev, digest],
        )


def _check_rows(rows):
    prev, n = GENESIS, 0
    for r in rows:
        rid, vals, p, h = r[0], r[1:1 + len(FIELDS)], r[-2], r[-1]
        row = dict(zip(FIELDS, vals))
        if p != prev or _entry_hash(prev, row) != h:
            return False, n, rid
        prev, n = h, n + 1
    return True, n, None


def verify_chain(db_path: str | None = None):
    """Returns (ok, entries_checked, first_bad_id). Detects edited, deleted or reordered rows."""
    query = f"SELECT id, {', '.join(FIELDS)}, prev_hash, entry_hash FROM audit_log ORDER BY id"
    if _db.is_pg() and db_path is None:
        ensure_schema()
        with _db.pg_conn() as c:
            return _check_rows(c.execute(query).fetchall())
    conn = sqlite3.connect(db_path or DB_PATH)
    try:
        return _check_rows(conn.execute(query))
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "verify":
        ok, n, bad = verify_chain()
        print(f"OK: {n} entries, chain intact." if ok else f"TAMPERING DETECTED at entry id {bad} (after {n} good entries).")
        sys.exit(0 if ok else 1)
    print("usage: python -m app.audit.audit_log verify")

"""Tamper-evident audit log for POST /ask.

- Append-only: SQLite triggers reject UPDATE and DELETE on the table.
- Tamper-evident: every row stores entry_hash = SHA-256(prev_hash + the row's fields), so changing or
  removing any past row breaks the chain. Check it with:  python -m app.audit.audit_log verify
- Privacy: the question is stored scrubbed (emails, phone numbers, long digit strings removed) next to a hash
  of the original. IPs are stored only as a salted, truncated hash. Passwords and tokens are never logged.
- Separate database file (AUDIT_DB_PATH) so it can have its own permissions and backups.
- A logging failure never breaks /ask (it prints an error instead).
"""
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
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
STATUSES = {"success", "blocked", "emergency", "error", "timeout"}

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


def verify_chain(db_path: str | None = None):
    """Returns (ok, entries_checked, first_bad_id). Detects edited, deleted or reordered rows."""
    conn = sqlite3.connect(db_path or DB_PATH)
    try:
        prev, n = GENESIS, 0
        for r in conn.execute(f"SELECT id, {', '.join(FIELDS)}, prev_hash, entry_hash FROM audit_log ORDER BY id"):
            rid, vals, p, h = r[0], r[1:1 + len(FIELDS)], r[-2], r[-1]
            row = dict(zip(FIELDS, vals))
            if p != prev or _entry_hash(prev, row) != h:
                return False, n, rid
            prev, n = h, n + 1
        return True, n, None
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "verify":
        ok, n, bad = verify_chain()
        print(f"OK: {n} entries, chain intact." if ok else f"TAMPERING DETECTED at entry id {bad} (after {n} good entries).")
        sys.exit(0 if ok else 1)
    print("usage: python -m app.audit.audit_log verify")

"""One-time copy of the local SQLite data into Postgres (e.g. Supabase). Run from backend/ with DATABASE_URL set:

    python -m scripts.migrate_sqlite_to_postgres              # users + audit log
    python -m scripts.migrate_sqlite_to_postgres --dry-run    # only show what would be copied

- Users are copied as they are (hashed passwords, roles, active flags). Existing rows in Postgres are kept.
- Audit rows are copied byte-for-byte with their ids and hashes, so the hash chain stays valid. Only done into an
  EMPTY Postgres audit table, and the chain is verified afterwards.
- Pending signups and login codes are short-lived and are not copied (people just log in again).
- The SQLite files are left untouched: keep them as your backup."""
import os
from dotenv import load_dotenv
load_dotenv()

import sqlite3
import sys
from pathlib import Path

from app.audit import audit_log
from app.core import db, users_db

def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    dry = "--dry-run" in argv
    if not db.is_pg():
        print("Set DATABASE_URL to your Postgres connection string first.")
        return 1
    users_path = Path(users_db.DB_PATH)
    audit_path = Path(audit_log.DB_PATH)
    users = []
    if users_path.exists():
        s = sqlite3.connect(users_path)
        cols = {r[1] for r in s.execute("PRAGMA table_info(users)")}
        role = "role" if "role" in cols else "'user'"
        users = s.execute(f"SELECT username, email, hashed_password, is_active, {role} FROM users").fetchall()
        s.close()
    arows = []
    if audit_path.exists():
        a = sqlite3.connect(audit_path)
        arows = a.execute(f"SELECT id, {', '.join(audit_log.FIELDS)}, prev_hash, entry_hash FROM audit_log ORDER BY id").fetchall()
        a.close()
    print(f"Found in SQLite: {len(users)} user(s), {len(arows)} audit entr(ies).")
    if dry:
        return 0

    users_db.init_db()
    audit_log.ensure_schema()
    with db.pg_conn() as c:
        for u in users:
            c.execute("INSERT INTO users (username, email, hashed_password, is_active, role) VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING", u)
        print(f"Users copied (existing ones skipped): {len(users)} processed.")
        have = c.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        if arows and have:
            print(f"Postgres audit_log already has {have} entries: skipping the audit copy (it would break the chain).")
        elif arows:
            cols = ["id"] + audit_log.FIELDS + ["prev_hash", "entry_hash"]
            for r in arows:
                c.execute(f"INSERT INTO audit_log ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", r)
            c.execute("SELECT setval(pg_get_serial_sequence('audit_log', 'id'), (SELECT MAX(id) FROM audit_log))")
            print(f"Audit entries copied: {len(arows)}.")
    ok, n, bad = audit_log.verify_chain()
    print(f"Postgres audit chain: {'OK' if ok else 'BROKEN at id ' + str(bad)} ({n} entries checked).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

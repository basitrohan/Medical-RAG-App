"""Delete ALL user accounts (users, pending signups, login codes) so people can sign up fresh.
Backs up data/users.db first. The audit log (data/audit.db) is NOT touched.
Run from backend/:   python -m scripts.reset_users        (add --yes to skip the typed confirmation)"""
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

DB = Path("data/users.db")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    from app.core import db
    if db.is_pg():
        print("DATABASE_URL is set (Postgres). This script only handles the local SQLite file.\n"
              "For Postgres take a backup first (Supabase dashboard > Database > Backups, or pg_dump), then run in the SQL editor:\n"
              "  DELETE FROM login_challenges; DELETE FROM pending_signups; DELETE FROM users;")
        return 1
    if not DB.exists():
        print(f"{DB} not found. Run this from the backend/ folder.")
        return 1
    conn = sqlite3.connect(DB)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    targets = [t for t in ("users", "pending_signups", "login_challenges") if t in tables]
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in targets}
    print("About to delete:", ", ".join(f"{n} row(s) in {t}" for t, n in counts.items()))
    if "--yes" not in argv and input('Type DELETE ALL USERS to continue: ').strip() != "DELETE ALL USERS":
        print("Cancelled. Nothing changed.")
        return 1
    conn.close()
    backup = DB.with_name(f"users.backup-{datetime.now():%Y%m%d-%H%M%S}.db")
    shutil.copy2(DB, backup)
    print(f"Backup saved: {backup}")
    conn = sqlite3.connect(DB)
    with conn:
        for t in targets:
            conn.execute(f"DELETE FROM {t}")
    conn.execute("VACUUM")
    conn.close()
    print("Done. All accounts deleted. Restart the backend (clears in-memory rate limits).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

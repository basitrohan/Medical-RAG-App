"""Database switch: SQLite (default, local file) or Postgres (set DATABASE_URL, e.g. Supabase).

All SQL in the app is written once with `?` placeholders; for Postgres they are translated to `%s`.
If DATABASE_URL is set but Postgres is unreachable the app fails loudly instead of silently falling back
to SQLite (that would split your data across two databases)."""
import atexit
import os
import sqlite3
import threading
from contextlib import contextmanager

from dotenv import load_dotenv

load_dotenv()  # must run before DATABASE_URL is read (this module is imported before security.py loads .env)

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

try:  # psycopg is only needed when DATABASE_URL is set
    import psycopg
    INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.errors.IntegrityError)
except ImportError:  # pragma: no cover
    psycopg = None
    INTEGRITY_ERRORS = (sqlite3.IntegrityError,)

_pools: dict = {}
_pool_lock = threading.Lock()


def is_pg() -> bool:
    return bool(DATABASE_URL)


def _normalize(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    local = any(h in url for h in ("@localhost", "@127.0.0.1", "@[::1]", "host=/"))
    if "sslmode=" not in url and not local:  # Supabase and other hosted databases require TLS
        url += ("&" if "?" in url else "?") + "sslmode=require"
    return url


def _pool(url: str):
    with _pool_lock:
        if url not in _pools:
            if psycopg is None:
                raise RuntimeError("DATABASE_URL is set but psycopg is not installed: pip install 'psycopg[binary,pool]'")
            from psycopg_pool import ConnectionPool
            _pools[url] = ConnectionPool(
                _normalize(url),
                min_size=1,
                max_size=int(os.getenv("DB_POOL_MAX", "5")),
                timeout=10,
                check=ConnectionPool.check_connection,   # drops connections the server closed while idle
                kwargs={"prepare_threshold": None},      # needed for Supabase's transaction pooler (port 6543)
                open=True,
            )
        return _pools[url]


def close_pools():
    with _pool_lock:
        for p in _pools.values():
            p.close()
        _pools.clear()


atexit.register(close_pools)


class _PgConn:
    """Gives a psycopg connection the same `execute(sql, params)` shape the SQLite code uses."""

    def __init__(self, conn):
        self._c = conn

    def execute(self, sql: str, params=()):
        return self._c.execute(sql.replace("?", "%s"), tuple(params))

    @property
    def raw(self):
        return self._c


@contextmanager
def pg_conn():
    """One pooled connection; commits on success, rolls back on error."""
    with _pool(DATABASE_URL).connection() as conn:
        yield _PgConn(conn)


@contextmanager
def connect(sqlite_path):
    """Short-lived connection to whichever database is configured."""
    if is_pg():
        with pg_conn() as c:
            yield c
        return
    conn = sqlite3.connect(sqlite_path, timeout=10)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

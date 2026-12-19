"""SQLite helpers. All queries use ? placeholders."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(path):
    """Open a connection with the settings every part of the app relies on."""
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    # Transactions only where transaction() opens one.
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_schema(conn):
    _add_missing_columns(conn)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def _add_missing_columns(conn):
    """Add columns that older databases are missing."""
    has_requests = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'requests'").fetchone()
    if not has_requests:
        return
    columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
    if "price" not in columns:
        conn.execute("ALTER TABLE requests ADD COLUMN price INTEGER NOT NULL DEFAULT 0 CHECK (price >= 0)")
        conn.execute("UPDATE requests SET price = (duration_minutes * 150 + 30) / 60")


def get_db():
    """The connection for the current request (opened once, closed after)."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE_PATH"])
    return g.db


def close_db(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@contextmanager
def transaction(conn):
    """Run writes as one transaction (BEGIN IMMEDIATE)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def query_one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()


def query_all(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()

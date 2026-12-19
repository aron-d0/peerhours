"""SQLite access with the standard-library sqlite3 module.

Every query in the project uses ? placeholders. The values travel to
SQLite separately from the SQL text, so a name like  x'); DROP TABLE users;--
is stored as an odd name, never run as SQL.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(path):
    """Open a connection with the settings every part of the app relies on."""
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None turns off sqlite3's hidden automatic BEGIN, so
    # transactions only happen where transaction() below opens one.
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_schema(conn):
    _add_missing_columns(conn)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def _add_missing_columns(conn):
    """Bring a database made by an older version up to date.

    CREATE TABLE IF NOT EXISTS never changes a table that already exists,
    so a column added later has to be added by hand. Sessions booked
    before prices existed get the price they would have had at the
    default rate (150 pesos an hour), rounded to the nearest peso.
    """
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
    """Run a block of writes as one unit: all of it is saved or none of it.

    BEGIN IMMEDIATE takes SQLite's write lock at the start rather than at
    the first write. Two tutees booking the same tutor at the same moment
    therefore queue up: the second one re-checks for a clash only after
    the first has saved, and is refused instead of double-booking.
    """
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

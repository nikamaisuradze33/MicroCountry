"""Central SQLite access for Microcountry.

Every module must obtain connections through this module so the entire
simulation uses exactly one database file: saves/microcountry.db.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DATABASE_PATH = BASE_DIR / "saves" / "microcountry.db"
SCHEMA_PATH = BASE_DIR / "database" / "schema.sql"

# How long SQLite waits for a lock before raising "database is locked".
BUSY_TIMEOUT_MS = 30000

# Columns added to the citizens table in citizen system v0.1. Databases
# created before this version are upgraded in place.
CITIZEN_V01_COLUMNS = {
    "gender",
    "occupation",
    "education",
    "monthly_income",
    "wealth",
    "happiness",
}


def get_connection():
    """Open a connection with foreign keys enforced and Row access enabled.

    Callers are responsible for closing the connection. Prefer
    connection() or transaction() instead of calling this directly.
    """
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH, timeout=BUSY_TIMEOUT_MS / 1000)
    connection.row_factory = sqlite3.Row

    # Foreign keys are a per-connection setting in SQLite, so every
    # connection must enable them.
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")

    return connection


@contextmanager
def connection():
    """Read connection that is always closed."""
    db = get_connection()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transaction():
    """Write transaction: BEGIN IMMEDIATE ... COMMIT (or ROLLBACK).

    BEGIN IMMEDIATE takes the write lock up front, which avoids
    "database is locked" races during read-modify-write operations.
    """
    db = get_connection()
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _table_columns(db, table):
    return {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}


def _migrate_citizens_table(db):
    """Upgrade a pre-v0.1 citizens table in place.

    The old table has no citizen-system columns. It is recreated from
    schema.sql rather than altered, so constraints and indexes match a fresh
    install exactly. Refuses to touch a table that already contains rows.
    """
    tables = {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    if "citizens" not in tables:
        return

    if CITIZEN_V01_COLUMNS <= _table_columns(db, "citizens"):
        return

    citizens = db.execute("SELECT COUNT(*) FROM citizens").fetchone()[0]
    if citizens:
        raise RuntimeError(
            "citizens table predates citizen system v0.1 and contains "
            f"{citizens} row(s); migrate it manually before starting."
        )

    db.execute("DROP TABLE citizens")


def initialize_database():
    """Create the database file, directories and missing tables/indexes.

    The schema is idempotent (CREATE ... IF NOT EXISTS), so this is safe to
    call on every start and never touches existing rows.
    """
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    with connection() as db:
        _migrate_citizens_table(db)
        db.executescript(schema)

    return DATABASE_PATH


if __name__ == "__main__":
    path = initialize_database()
    print(f"Microcountry database initialized at {path}")

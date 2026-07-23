"""
Phase 3 — Structured storage: SQLite schema and connection helper.

Design tradeoff (stated explicitly, not chosen silently):

    SQLite via stdlib `sqlite3`, NOT SQLAlchemy/Postgres.

    - scope.md commits to single-user, local, synthetic-data v1 — there is no
      concurrent-write or multi-service requirement that would justify
      Postgres, and adding it would be complexity with no corresponding
      benefit here.
    - Phase 5 (NL-to-Query) has Claude generate raw SQL text that gets
      validated (sqlglot) and then executed. An ORM would sit between the
      generated SQL and the database, which either means bypassing the ORM
      for that path anyway (so it buys nothing) or forcing generated SQL
      through ORM-mapped objects (unnecessary translation layer for a
      feature whose whole point is "validate the literal SQL before
      running it"). Stdlib `sqlite3` keeps the executed SQL == the SQL
      that was validated, with zero abstraction in between.
    - Zero extra dependency, keeps installs fast (Phase 1 policy: add deps
      only in the phase that needs them).

    If this ever needed multi-user/Postgres, the fix is swapping this module
    only — nothing above it (cleaning, categorizer, router) touches SQL
    directly except through the functions here and the query engine in
    Phase 5, both of which write portable SQL.

Schema tradeoff: single flat `transactions` table (category as a plain TEXT
column) rather than a normalized `categories` lookup table with a foreign
key. Categories are a small fixed taxonomy (13 values, defined in
docs/data_dictionary.md) with no attributes of their own — they function as
an enum, not as relational data. A flat table also means Phase 5's SQL
validator only has one table to allow-list, which is a meaningfully simpler
and more auditable safety boundary than validating multi-table joins.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "processed" / "finwise.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS transactions (
    id                INTEGER PRIMARY KEY,
    date              TEXT NOT NULL,              -- ISO 8601 YYYY-MM-DD
    description       TEXT NOT NULL,               -- cleaned, original casing preserved
    description_norm  TEXT NOT NULL,               -- upper-cased, punctuation-stripped (matching)
    amount            REAL NOT NULL,               -- signed: negative = expense, positive = income
    account           TEXT NOT NULL,
    category          TEXT,                        -- NULL until Phase 4 categorizer runs
    category_source   TEXT,                        -- 'rule' | 'model' | NULL, set by Phase 4
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions(category);
CREATE INDEX IF NOT EXISTS idx_transactions_account ON transactions(account);
"""

ALLOWED_TABLES = {"transactions"}
ALLOWED_COLUMNS = {
    "id", "date", "description", "description_norm", "amount", "account",
    "category", "category_source", "created_at",
}


@contextmanager
def get_connection(db_path: Path = DEFAULT_DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_schema(db_path: Path = DEFAULT_DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


def insert_transactions(conn: sqlite3.Connection, rows: list) -> int:
    """Bulk-insert CleanedRow objects (src.finwise.cleaning.CleanedRow).
    category / category_source are left NULL — Phase 4 populates them."""
    conn.executemany(
        """
        INSERT INTO transactions (id, date, description, description_norm, amount, account)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO NOTHING
        """,
        [
            (r.id, r.txn_date.isoformat(), r.description, r.description_norm, r.amount, r.account)
            for r in rows
        ],
    )
    return conn.total_changes

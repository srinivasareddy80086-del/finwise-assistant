"""
Phase 5 — SQL safety validation.

The core production concern the project plan calls out explicitly: NEVER
execute LLM-generated SQL blindly. This parses the generated SQL into an AST
(sqlglot) and only allows it through if it is provably a single read-only
SELECT that touches nothing but the allow-listed table/columns from
src.finwise.db -- the same schema Phase 3 defined as a flat single table
specifically to make this allow-list simple and auditable.

Regex/string-matching ("does the SQL contain the word DROP") was considered
and rejected: it's trivially bypassed by whitespace/comment tricks and case
games. Parsing to an AST and inspecting node types is the only reliable way
to know a statement is a plain SELECT.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

from finwise.db import ALLOWED_COLUMNS, ALLOWED_TABLES

MAX_ROWS = 500

_FORBIDDEN_NODE_TYPES = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Alter, exp.Create,
    exp.Attach, exp.Pragma, exp.Command,
)


class SQLValidationError(Exception):
    pass


def validate_sql(sql: str) -> str:
    """Return a safe-to-execute SQL string (with a defensive LIMIT added if
    the query didn't specify one), or raise SQLValidationError."""
    sql = sql.strip().rstrip(";")
    if not sql:
        raise SQLValidationError("empty SQL")

    try:
        statements = sqlglot.parse(sql, dialect="sqlite")
    except Exception as e:
        raise SQLValidationError(f"unparseable SQL: {e}") from e

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise SQLValidationError(
            f"expected exactly one SQL statement, got {len(statements)} "
            "(statement chaining via ';' is not allowed)"
        )
    stmt = statements[0]

    if not isinstance(stmt, exp.Select):
        raise SQLValidationError(
            f"only SELECT statements are allowed, got {type(stmt).__name__}"
        )

    forbidden = {type(n).__name__ for n in stmt.find_all(*_FORBIDDEN_NODE_TYPES)}
    if forbidden:
        raise SQLValidationError(f"disallowed statement type(s) found: {forbidden}")

    tables = {t.name.lower() for t in stmt.find_all(exp.Table)}
    disallowed_tables = tables - {t.lower() for t in ALLOWED_TABLES}
    if disallowed_tables:
        raise SQLValidationError(f"query references disallowed table(s): {disallowed_tables}")

    # SELECT-clause aliases (e.g. `SUM(-amount) AS total_spend`) can be
    # legally referenced by bare name in GROUP BY/ORDER BY -- sqlglot parses
    # those references as exp.Column nodes too, so without excluding known
    # aliases first, a query with `GROUP BY period` for an aliased `period`
    # column gets wrongly flagged as touching a disallowed column "period".
    aliases = {a.alias.lower() for a in stmt.find_all(exp.Alias) if a.alias}
    columns = {c.name.lower() for c in stmt.find_all(exp.Column)} - aliases
    allowed_lower = {c.lower() for c in ALLOWED_COLUMNS}
    disallowed_columns = columns - allowed_lower
    if disallowed_columns:
        raise SQLValidationError(f"query references disallowed column(s): {disallowed_columns}")

    if stmt.args.get("limit") is None:
        stmt = stmt.limit(MAX_ROWS)

    return stmt.sql(dialect="sqlite")

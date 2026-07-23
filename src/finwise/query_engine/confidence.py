"""
Phase 10 — confidence hedging for query answers built on very few
transactions. Mirrors the spirit of Phase 7's minimum-data forecast hedging
("don't state a number confidently on sparse data"), applied per-query
instead of per-history-length.

Scope boundary: only SUM(...)/AVG(...) single-value results with no GROUP BY
are checked. Rationale:
  - COUNT(...) results aren't hedged -- a count is exact regardless of how
    small it is; there's no "typical value" being generalized from few
    samples the way SUM/AVG imply.
  - GROUP BY (multi-row) results aren't checked -- computing a per-group
    sample size for an arbitrary grouped query is meaningfully more complex
    (a companion COUNT(*) ... GROUP BY query with matching HAVING/ORDER
    semantics), and top-N/comparison questions are less likely to be read
    as "the typical value" the way a single average is. Documented as a
    scope boundary, not silently skipped.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

MIN_CONFIDENT_ROWS = 3


def _is_hedgeable_aggregate(parsed: exp.Select) -> bool:
    if parsed.args.get("group"):
        return False
    expressions = parsed.expressions
    if len(expressions) != 1:
        return False
    return bool(list(expressions[0].find_all(exp.Sum, exp.Avg)))


def companion_count_sql(sql: str) -> str | None:
    """Given validated SQL, return a 'SELECT COUNT(*) ...' query over the
    same FROM/WHERE, or None if this query isn't a hedgeable SUM/AVG
    aggregate (see module docstring for the scope boundary)."""
    parsed = sqlglot.parse_one(sql, dialect="sqlite")
    if not isinstance(parsed, exp.Select) or not _is_hedgeable_aggregate(parsed):
        return None
    # NOTE: this sqlglot version keys the FROM clause as "from_" (trailing
    # underscore), not "from" -- verified directly against parsed.args
    # rather than assumed, after this silently returned None here.
    from_ = parsed.args.get("from_")
    if from_ is None:
        return None
    count_query = exp.select(exp.Count(this=exp.Star())).from_(from_.this)
    where = parsed.args.get("where")
    if where:
        count_query = count_query.where(where.this)
    return count_query.sql(dialect="sqlite")


def hedge_for_sample_size(n: int, min_rows: int = MIN_CONFIDENT_ROWS) -> str | None:
    if n >= min_rows:
        return None
    if n == 0:
        return None  # "no matching transactions" is already its own clear message
    plural = "transaction" if n == 1 else "transactions"
    return f"(based on only {n} {plural} -- treat this as a rough estimate, not a stable average)"

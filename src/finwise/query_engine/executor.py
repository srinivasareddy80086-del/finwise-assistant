"""
Phase 5 — execute validated SQL and format a deterministic natural-language
answer. Deliberately NOT a second Claude call: for a single aggregate/grouped
result, templated formatting is cheaper, faster (helps the latency target in
docs/metrics.md), and just as clear as an LLM restating a number in prose.
"""

from __future__ import annotations

from dataclasses import dataclass

from finwise import db

MAX_DISPLAYED_ROWS = 20


@dataclass
class ExecutionResult:
    columns: list[str]
    rows: list[tuple]


def execute(sql: str, db_path=db.DEFAULT_DB_PATH) -> ExecutionResult:
    with db.get_connection(db_path) as conn:
        cursor = conn.execute(sql)
        columns = [d[0] for d in cursor.description]
        rows = [tuple(row) for row in cursor.fetchall()]
    return ExecutionResult(columns=columns, rows=rows)


def _format_value(value) -> str:
    if value is None:
        # NULL only ever occurs here as SUM()/AVG() over zero matching rows
        # (COUNT(*) always returns 0, never NULL) -- in this schema every
        # SUM/AVG target is a dollar amount, so this is the "$0.00" case.
        return "$0.00"
    if isinstance(value, float):
        return f"${value:,.2f}"
    return str(value)


def format_answer(interpreted_summary: str, result: ExecutionResult) -> str:
    if not result.rows:
        return f"{interpreted_summary} — no matching transactions found."

    if len(result.rows) == 1 and len(result.columns) == 1:
        return f"{interpreted_summary}: {_format_value(result.rows[0][0])}"

    lines = [f"{interpreted_summary}:"]
    for row in result.rows[:MAX_DISPLAYED_ROWS]:
        parts = [f"{col} {_format_value(val)}" for col, val in zip(result.columns, row)]
        lines.append("- " + ", ".join(parts))
    remaining = len(result.rows) - MAX_DISPLAYED_ROWS
    if remaining > 0:
        lines.append(f"... and {remaining} more")
    return "\n".join(lines)

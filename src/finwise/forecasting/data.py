"""
Phase 7 — build the monthly time series forecasting operates on.

Scope decision: forecasts are computed on AGGREGATE monthly series (total
spend across all expense categories, and net cash flow), not per-category.
With only 24 months of history split across 13 categories -- several with
many $0 months, like Travel -- a per-category series would be too sparse to
forecast responsibly. This is the same "not enough data" principle Phase 6
already applied (its MIN_MERCHANT_SAMPLES fallback); documented here as an
explicit scope boundary rather than attempted and quietly unreliable.
"""

from __future__ import annotations

import sqlite3

from finwise.anomaly.stats import EXPENSE_CATEGORIES, MONTHS


def monthly_spend_series(conn: sqlite3.Connection) -> list[float]:
    """Total expense magnitude per month, across all expense categories, in
    MONTHS order (Jan 2023 .. Dec 2024). 0.0 for a month with no expenses."""
    placeholders = ",".join("?" for _ in EXPENSE_CATEGORIES)
    rows = conn.execute(
        f"SELECT substr(date, 1, 7) ym, SUM(-amount) FROM transactions "
        f"WHERE amount < 0 AND category IN ({placeholders}) GROUP BY ym",
        EXPENSE_CATEGORIES,
    ).fetchall()
    totals = dict(rows)
    return [totals.get(m, 0.0) for m in MONTHS]


def monthly_net_series(conn: sqlite3.Connection) -> list[float]:
    """Net cash flow (income - expenses, ALL categories) per month, in
    MONTHS order. Positive = saved money that month, negative = spent more
    than came in."""
    rows = conn.execute(
        "SELECT substr(date, 1, 7) ym, SUM(amount) FROM transactions GROUP BY ym"
    ).fetchall()
    totals = dict(rows)
    return [totals.get(m, 0.0) for m in MONTHS]

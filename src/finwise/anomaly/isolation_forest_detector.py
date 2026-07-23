"""
Phase 6 — IsolationForest comparison method for TRANSACTION-level anomaly
detection (the alternative the project plan explicitly names alongside
statistical thresholds). Scoped to transaction-level only: IsolationForest
needs a reasonable sample size to fit against, and per-category MONTHLY
series here are only 24 points (2 years) -- too few to fit meaningfully, so
the month-level detector stays statistical-only (see stats.py).

Fit once per category on real historical data, reused to score any number of
new values -- fitting a fresh forest per scored value would be wasteful and
also statistically wrong (the model needs to see the historical DISTRIBUTION,
not just the one point being scored).
"""

from __future__ import annotations

import sqlite3

from sklearn.ensemble import IsolationForest

from finwise.anomaly.stats import (
    EXPENSE_CATEGORIES,
    MIN_MERCHANT_SAMPLES,
    transaction_amounts,
    transaction_amounts_by_merchant,
)

CONTAMINATION = 0.03  # assumed fraction of "naturally borderline" outliers in real data
RANDOM_STATE = 42


def _fit(amounts: list[float], contamination: float) -> IsolationForest:
    forest = IsolationForest(
        contamination=contamination, random_state=RANDOM_STATE, n_estimators=100
    )
    forest.fit([[a] for a in amounts])
    return forest


def fit_category_forests(
    conn: sqlite3.Connection, contamination: float = CONTAMINATION,
) -> dict[str, IsolationForest]:
    return {c: _fit(transaction_amounts(conn, c), contamination) for c in EXPENSE_CATEGORIES}


def fit_merchant_forests(
    conn: sqlite3.Connection,
    contamination: float = CONTAMINATION,
    min_n: int = MIN_MERCHANT_SAMPLES,
) -> dict[str, dict[str, IsolationForest]]:
    """Same merchant-level-with-category-fallback granularity as
    stats.merchant_baselines, for a fair method comparison isolated to the
    detection ALGORITHM rather than conflated with a granularity change.
    Returns {category: {merchant_key: forest}}; a category also always gets
    a "__category__" fallback forest fit on all of its transactions, for
    merchants with too few samples for their own forest."""
    result: dict[str, dict[str, IsolationForest]] = {}
    for category in EXPENSE_CATEGORIES:
        by_merchant = transaction_amounts_by_merchant(conn, category)
        forests = {
            key: _fit(amounts, contamination)
            for key, amounts in by_merchant.items()
            if len(amounts) >= min_n
        }
        forests["__category__"] = _fit(transaction_amounts(conn, category), contamination)
        result[category] = forests
    return result


def is_anomaly(forest: IsolationForest, value: float) -> bool:
    # predict() returns -1 for outliers, 1 for inliers
    return forest.predict([[value]])[0] == -1

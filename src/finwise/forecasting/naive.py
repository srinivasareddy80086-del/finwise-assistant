"""Phase 7 — naive baseline: next month = average of the last `window` months.

Exactly the floor the project plan specifies. The real model (model.py) has
to beat this, not just "work."
"""

from __future__ import annotations


def naive_forecast(series: list[float], window: int = 3) -> float:
    if not series:
        raise ValueError("cannot forecast from an empty series")
    tail = series[-window:] if len(series) >= window else series
    return sum(tail) / len(tail)

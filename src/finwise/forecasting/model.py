"""
Phase 7 — real model: SARIMA (statsmodels SARIMAX).

Tradeoff (stated explicitly, verified empirically -- not asserted):

    Prophet: rejected. Heavier dependency (compiled Stan backend), and
    designed for longer series with holiday/multi-seasonality effects --
    overkill for a single 24-point monthly series.

    Holt-Winters exponential smoothing (statsmodels ExponentialSmoothing):
    tried first, rejected. Its default seasonal initialization hard-requires
    TWO FULL seasonal cycles (24 points for seasonal_periods=12) -- verified
    by testing it directly at n=13/15/18/20/24, where every n < 24 raised
    "Cannot compute initial seasonals using heuristic method with less than
    two full seasonal cycles". Since the whole dataset IS 24 months, this
    means Holt-Winters could NEVER be walk-forward validated (every
    evaluation training window is, by construction, shorter than the full
    series) -- only ever fit once on all 24 points with zero held-out
    evidence it forecasts well.

    SARIMA (SARIMAX): chosen. Its MLE/Kalman-filter estimation has no such
    hard minimum -- verified fitting successfully at n=13 through n=24 in
    the same test. This is what makes genuine walk-forward evaluation of a
    seasonal-aware model possible at all with only 24 months of history; see
    docs/phase7_results.md.

Order selection: AIC-best over a small, fixed candidate set (CANDIDATE_ORDERS
below), not a single guessed order and not a full automated search (e.g.
pmdarima's auto_arima). A first pass fixed (1,1,1)x(1,0,0,12) a priori and it
LOST to the naive baseline on both series (see docs/phase7_results.md
history) -- the total-spend series turned out to be fairly flat with only
mild seasonality, so forcing d=1 (a differencing term meant for a trending
series) was over-differencing it, a known way to hurt short-series forecast
accuracy. Comparing a handful of reasonable orders by AIC on each training
window and using whichever fits best is more rigorous than either a blind
guess or a large unconstrained search, and let the data settle the
differencing question instead of assuming it.
"""

from __future__ import annotations

import warnings

from statsmodels.tsa.statespace.sarimax import SARIMAX

# (order, seasonal_order) pairs spanning the reasonable choices for a short,
# mildly-seasonal monthly series: with/without differencing (d), with/without
# a seasonal AR or MA term, and a no-seasonal control for comparison.
CANDIDATE_ORDERS: list[tuple[tuple, tuple]] = [
    ((1, 0, 1), (1, 0, 0, 12)),
    ((1, 0, 0), (1, 0, 0, 12)),
    ((0, 0, 1), (1, 0, 0, 12)),
    ((1, 0, 1), (0, 0, 1, 12)),
    ((1, 1, 1), (1, 0, 0, 12)),
    ((0, 1, 1), (1, 0, 0, 12)),
    ((1, 0, 1), (0, 0, 0, 0)),   # no seasonal component, for comparison
]

MIN_SARIMA_MONTHS = 13  # empirically verified minimum (see module docstring)


def _fit(series: list[float], order: tuple, seasonal_order: tuple):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return SARIMAX(
            series, order=order, seasonal_order=seasonal_order,
            enforce_stationarity=False, enforce_invertibility=False,
        ).fit(disp=False)


def sarima_forecast(series: list[float]) -> float:
    if len(series) < MIN_SARIMA_MONTHS:
        raise ValueError(
            f"SARIMA needs at least {MIN_SARIMA_MONTHS} months of history, got {len(series)}"
        )
    best_aic = float("inf")
    best_model = None
    for order, seasonal_order in CANDIDATE_ORDERS:
        try:
            model = _fit(series, order, seasonal_order)
        except Exception:
            continue
        if model.aic < best_aic:
            best_aic = model.aic
            best_model = model
    if best_model is None:
        raise RuntimeError("no candidate SARIMA order could be fit")
    return float(best_model.forecast(1)[0])

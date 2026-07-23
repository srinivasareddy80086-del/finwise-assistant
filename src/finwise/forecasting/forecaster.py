"""
Phase 7 — production forecasting entry point.

Enforces the minimum-data threshold from docs/scope.md ("Forecasting on
< 6 months of history is unreliable; the bot enforces a minimum-data
threshold and hedges below it") -- MIN_HISTORY_MONTHS = 6 below is that
exact commitment, kept consistent with what was promised back in Phase 1.

Three tiers, not two, because SARIMA and the minimum-forecast threshold have
different real minimums (see model.py's MIN_SARIMA_MONTHS, empirically
verified, vs. this module's MIN_HISTORY_MONTHS which is a product/scope
decision, not a model constraint):
  < 6 months          -> refuse to forecast at all.
  6-12 months         -> naive only (too little for SARIMA), hedged.
  13+ months          -> SARIMA, with naive as a defensive fallback if
                         fitting fails for any reason.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from finwise.forecasting.model import MIN_SARIMA_MONTHS, sarima_forecast
from finwise.forecasting.naive import naive_forecast
from finwise.privacy.logging_config import get_logger

MIN_HISTORY_MONTHS = 6
_LOGGER = get_logger("finwise.forecasting")

# Phase 12 follow-up: SARIMA fitting (7 candidate orders x up to 4 fits per
# request -- the final forecast plus a 3-point walk-forward error check) was
# measured at ~646ms and rerun from scratch on every FORECAST request even
# though the underlying data hadn't changed. Cache key is (series_kind,
# tuple(series)) -- keying on the series VALUES themselves (not e.g. a
# transaction count or timestamp) means a cache entry is automatically
# invalidated the moment monthly totals actually change, with no separate
# invalidation logic to keep in sync. "Per account" in this single-user,
# aggregate-only forecasting scope (see data.py) means per series kind: the
# two series ever forecast are "spend" and "net".
_FORECAST_CACHE: dict[tuple[str, tuple[float, ...]], ForecastResult] = {}


@dataclass
class ForecastResult:
    point_estimate: float | None
    method_used: str  # 'sarima' | 'naive' | 'none'
    n_months_history: int
    hedge: str | None
    error_margin: float | None  # +/- typical error, from a light walk-forward check


def _estimate_error_margin(series: list[float], method: str, max_checks: int = 3) -> float | None:
    """Walk-forward RMSE over up to the last `max_checks` months, using
    the SAME method as the final forecast, so the hedge reflects the
    method actually being used. Returns None if there isn't enough history
    to evaluate even one held-out point."""
    errors = []
    for holdout_idx in range(max(1, len(series) - max_checks), len(series)):
        train = series[:holdout_idx]
        actual = series[holdout_idx]
        if method == "sarima" and len(train) >= MIN_SARIMA_MONTHS:
            try:
                pred = sarima_forecast(train)
            except Exception:
                continue
        elif len(train) >= 1:
            pred = naive_forecast(train)
        else:
            continue
        errors.append((pred - actual) ** 2)
    if not errors:
        return None
    return (sum(errors) / len(errors)) ** 0.5


def forecast_series(series: list[float], cache_key: str | None = None) -> ForecastResult:
    """cache_key identifies which series this is ("spend" / "net"). Passing
    None (the default, used by direct/test callers) skips the cache
    entirely -- only the production entry points below opt in."""
    if cache_key is not None:
        entry_key = (cache_key, tuple(series))
        cached = _FORECAST_CACHE.get(entry_key)
        if cached is not None:
            _LOGGER.info("Forecast cache hit: kind=%s n_months=%d", cache_key, len(series))
            return cached
        result = _forecast_series_uncached(series)
        _FORECAST_CACHE[entry_key] = result
        return result
    return _forecast_series_uncached(series)


def _forecast_series_uncached(series: list[float]) -> ForecastResult:
    n = len(series)

    if n < MIN_HISTORY_MONTHS:
        _LOGGER.info("Forecast refused: only %d month(s) of history (need %d)",
                     n, MIN_HISTORY_MONTHS)
        return ForecastResult(
            point_estimate=None, method_used="none", n_months_history=n,
            hedge=f"I don't have enough transaction history to forecast this yet "
                  f"({n} month(s) available, need at least {MIN_HISTORY_MONTHS}).",
            error_margin=None,
        )

    if n < MIN_SARIMA_MONTHS:
        point = naive_forecast(series)
        margin = _estimate_error_margin(series, "naive")
        return ForecastResult(
            point_estimate=point, method_used="naive", n_months_history=n,
            hedge=f"This forecast is based on only {n} months of history (a simple recent-"
                  f"average estimate) -- treat it as a rough approximation, not a precise number.",
            error_margin=margin,
        )

    try:
        point = sarima_forecast(series)
        margin = _estimate_error_margin(series, "sarima")
        _LOGGER.info("Forecast produced via sarima: point=%.2f n_months=%d", point, n)
        return ForecastResult(
            point_estimate=point, method_used="sarima", n_months_history=n,
            hedge=None, error_margin=margin,
        )
    except Exception:
        # A real degradation event (the primary model failed to fit) --
        # worth its own audit trail entry, distinct from an ordinary
        # successful forecast.
        _LOGGER.exception("SARIMA fit failed, falling back to naive (n_months=%d)", n)
        point = naive_forecast(series)
        margin = _estimate_error_margin(series, "naive")
        return ForecastResult(
            point_estimate=point, method_used="naive", n_months_history=n,
            hedge="The primary forecasting model couldn't fit this data; falling back to a "
                  "simpler recent-average estimate.",
            error_margin=margin,
        )


def forecast_next_month_spend(conn: sqlite3.Connection) -> ForecastResult:
    from finwise.forecasting.data import monthly_spend_series
    return forecast_series(monthly_spend_series(conn), cache_key="spend")


def forecast_next_month_net(conn: sqlite3.Connection) -> ForecastResult:
    from finwise.forecasting.data import monthly_net_series
    return forecast_series(monthly_net_series(conn), cache_key="net")

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest  # noqa: E402

from finwise import db  # noqa: E402
from finwise.forecasting.data import monthly_net_series, monthly_spend_series  # noqa: E402
from finwise.forecasting.forecaster import (  # noqa: E402
    MIN_HISTORY_MONTHS,
    forecast_series,
)
from finwise.forecasting.model import MIN_SARIMA_MONTHS, sarima_forecast  # noqa: E402
from finwise.forecasting.naive import naive_forecast  # noqa: E402


class TestNaiveForecast:
    def test_average_of_last_window(self):
        assert naive_forecast([10, 20, 30, 40, 50], window=3) == 40.0

    def test_shorter_series_than_window_uses_all_available(self):
        assert naive_forecast([10, 20], window=3) == 15.0

    def test_empty_series_raises(self):
        with pytest.raises(ValueError):
            naive_forecast([])


class TestSarimaForecast:
    def test_raises_below_minimum_months(self):
        with pytest.raises(ValueError):
            sarima_forecast([100.0] * (MIN_SARIMA_MONTHS - 1))

    def test_fits_and_forecasts_at_minimum_months(self):
        series = [5000 + 50 * i for i in range(MIN_SARIMA_MONTHS)]
        forecast = sarima_forecast(series)
        assert isinstance(forecast, float)

    def test_forecast_is_in_a_reasonable_range_for_flat_series(self):
        series = [5000.0] * 20
        forecast = sarima_forecast(series)
        assert 3000 < forecast < 7000  # not wildly off for a perfectly flat series


class TestForecastSeriesTiers:
    """The three-tier minimum-data hedging from docs/scope.md."""

    def test_below_min_history_refuses_to_forecast(self):
        result = forecast_series([100.0] * (MIN_HISTORY_MONTHS - 1))
        assert result.method_used == "none"
        assert result.point_estimate is None
        assert result.hedge is not None

    def test_between_min_history_and_sarima_minimum_uses_naive(self):
        result = forecast_series([100.0] * (MIN_SARIMA_MONTHS - 1))
        assert result.method_used == "naive"
        assert result.point_estimate is not None
        assert result.hedge is not None  # still hedged: limited history

    def test_at_or_above_sarima_minimum_uses_sarima(self):
        series = [5000 + 50 * i for i in range(MIN_SARIMA_MONTHS + 5)]
        result = forecast_series(series)
        assert result.method_used == "sarima"
        assert result.point_estimate is not None
        assert result.hedge is None

    def test_every_forecast_carries_an_error_margin_when_computable(self):
        series = [5000 + 50 * i for i in range(20)]
        result = forecast_series(series)
        assert result.error_margin is not None
        assert result.error_margin >= 0


class TestAgainstRealDB:
    """Requires data/processed/finwise.db (built in earlier phases)."""

    def test_monthly_spend_series_has_24_months_all_positive(self):
        with db.get_connection() as conn:
            series = monthly_spend_series(conn)
        assert len(series) == 24
        assert all(v > 0 for v in series)  # rent alone guarantees nonzero every month

    def test_monthly_net_series_has_24_months(self):
        with db.get_connection() as conn:
            series = monthly_net_series(conn)
        assert len(series) == 24

    def test_production_spend_forecast_runs_end_to_end(self):
        with db.get_connection() as conn:
            series = monthly_spend_series(conn)
        result = forecast_series(series)
        assert result.method_used == "sarima"
        assert result.point_estimate is not None
        assert result.point_estimate > 0

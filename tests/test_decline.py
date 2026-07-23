import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.guardrails.decline import (  # noqa: E402
    build_decline_response,
    build_limitation_response,
    build_out_of_scope_response,
)
from finwise.router.orchestrator import _extract_horizon_months, _forecast_limitation  # noqa: E402


class TestBuildDeclineResponse:
    def test_without_offer(self):
        text = build_decline_response("This is subjective.")
        assert text == "I can't help with that: This is subjective."
        assert "I can, however" not in text

    def test_with_offer(self):
        text = build_decline_response("This is subjective.", "report your totals")
        assert "I can, however, report your totals if you'd like." in text


class TestBuildOutOfScopeResponse:
    def test_default_message(self):
        text = build_out_of_scope_response()
        assert "licensed professional" in text
        assert "can't help" in text.lower()


class TestBuildLimitationResponse:
    def test_flags_future_phase(self):
        text = build_limitation_response("Some capability gap.")
        assert "future phase" in text
        assert "can't do that yet" in text.lower()


class TestExtractHorizonMonths:
    def test_defaults_to_one_month(self):
        assert _extract_horizon_months("How much will I spend next month?") == 1

    def test_explicit_months(self):
        assert _extract_horizon_months("How much will I spend in 6 months?") == 6

    def test_explicit_years(self):
        assert _extract_horizon_months("Will I be a millionaire in 10 years?") == 120

    def test_next_year(self):
        assert _extract_horizon_months("What will I spend next year?") == 12


class TestForecastLimitation:
    def test_goal_keyword_triggers_limitation(self):
        assert _forecast_limitation("Will I be a millionaire in 10 years?") is not None

    def test_multi_month_horizon_triggers_limitation(self):
        assert _forecast_limitation("How much will I spend in 6 months?") is not None

    def test_next_month_does_not_trigger_limitation(self):
        assert _forecast_limitation("How much will I spend next month?") is None

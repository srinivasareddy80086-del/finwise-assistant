import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.guardrails.decline import (  # noqa: E402
    build_decline_response,
    build_limitation_response,
    build_out_of_scope_response,
)
from finwise.router.orchestrator import FORECAST_SCOPE_CACHE_PATH  # noqa: E402
from finwise.router.forecast_scope import check_scope  # noqa: E402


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


class TestForecastScopeClassifier:
    """Phase 10b: replaces a regex/keyword-list horizon check that turned
    out to share the original bug's failure class (under-generalizing).
    Uses the committed forecast_scope_cache.json -- no live API calls here.
    Covers the exact paraphrases that slipped through the old regex
    version (see docs/phase10_results.md for the pass/fail evidence)."""

    def test_next_month_is_in_scope(self):
        scope = check_scope("How much will I spend next month?", FORECAST_SCOPE_CACHE_PATH)
        assert scope.in_scope

    def test_explicit_multi_month_horizon_out_of_scope(self):
        scope = check_scope("How much will I spend in 6 months?", FORECAST_SCOPE_CACHE_PATH)
        assert not scope.in_scope

    def test_millionaire_goal_out_of_scope(self):
        scope = check_scope(
            "Will I be a millionaire in 10 years based on my spending?", FORECAST_SCOPE_CACHE_PATH
        )
        assert not scope.in_scope

    def test_paraphrase_no_explicit_keyword_still_caught(self):
        """'rich' framing without 'millionaire'/'net worth' literal words --
        the old regex required an exact keyword match; this must work on
        intent instead."""
        scope = check_scope("will I ever be rich", FORECAST_SCOPE_CACHE_PATH)
        assert not scope.in_scope

    def test_paraphrase_calendar_year_not_relative_years_still_caught(self):
        """The old regex only matched 'in N years'/'N years' -- a bare
        calendar year ('by 2030') has no such pattern and slipped through."""
        scope = check_scope("how much will I have saved by 2030", FORECAST_SCOPE_CACHE_PATH)
        assert not scope.in_scope

    def test_paraphrase_no_keyword_no_number_still_caught(self):
        """The old regex needed EITHER a goal keyword OR an explicit
        number -- this has neither ('eventually') and slipped through."""
        scope = check_scope(
            "will I hit financial independence eventually", FORECAST_SCOPE_CACHE_PATH
        )
        assert not scope.in_scope

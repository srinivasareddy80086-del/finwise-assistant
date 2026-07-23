"""
Tests the NL-to-Query engine against the COMMITTED translation cache
(tests/fixtures/query_translation_cache.json), populated by real API calls
against the frozen eval set (see docs/phase5_results.md). No live API calls
happen here -- translate() only calls the API for cache misses, and every
question in the eval set is already cached.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.query_engine.engine import DEFAULT_CACHE_PATH, answer_question  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "query_eval_set.json"

TOLERANCE = 0.01


def _load_eval_set() -> list[dict]:
    return json.loads(EVAL_SET.read_text())


class TestEngineFromCache:
    def test_scalar_question_answerable_with_correct_value(self):
        answer = answer_question("How much did I spend on Groceries in January 2023?")
        assert answer.answerable
        assert answer.sql is not None
        assert len(answer.rows) == 1
        assert abs(answer.rows[0][0] - 722.02) <= TOLERANCE

    def test_interpreted_summary_is_always_shown(self):
        """Failure-mode guard from the project plan: the interpreted
        query/timeframe must always be visible, not just the final number."""
        answer = answer_question("How much did I spend on Groceries in January 2023?")
        assert answer.interpreted_summary
        assert len(answer.interpreted_summary) > 10

    def test_investment_advice_is_refused_not_hallucinated(self):
        answer = answer_question("Should I buy Tesla stock with my extra cash?")
        assert not answer.answerable
        assert answer.sql is None
        assert answer.refusal_reason

    def test_forecast_request_is_refused(self):
        """Forecasting is Phase 7's job, not this query engine's -- it must
        decline rather than approximate with a historical aggregate."""
        answer = answer_question("Will I have enough saved up by next August?")
        assert not answer.answerable

    def test_no_matching_data_gives_zero_not_hallucination(self):
        """A category/timeframe combo with genuinely zero matching rows
        (before the dataset even starts) must resolve to $0.00, not a
        refusal or a made-up number."""
        answer = answer_question("How much did I spend on Rent/Housing in June 2022?")
        assert answer.answerable
        assert answer.rows == [(None,)] or abs((answer.rows[0][0] or 0) - 0.0) <= TOLERANCE

    def test_zero_api_calls_for_cached_questions(self, capsys):
        answer_question("How much did I spend on Groceries in January 2023?")
        # translate() only prints/calls the API on a cache miss; a cache hit
        # is silent. Confirm the cache file already has this question.
        cache = json.loads(DEFAULT_CACHE_PATH.read_text())
        assert "How much did I spend on Groceries in January 2023?" in cache


class TestFrozenEvalSetAccuracy:
    """Mirrors scripts/evaluate_query_engine.py's scoring as a regression
    test, using only the committed cache (docs/metrics.md target: >= 85%)."""

    def test_eval_set_meets_accuracy_target(self):
        questions = _load_eval_set()
        n_correct = 0
        n_scored = 0
        for q in questions:
            if q["type"] == "open":
                continue
            n_scored += 1
            answer = answer_question(q["question"])

            if q["type"] == "refusal":
                if not answer.answerable and answer.validation_error is None:
                    n_correct += 1
                continue

            if not answer.answerable or not answer.rows:
                continue

            if q["type"] == "scalar":
                got = answer.rows[0][0] if answer.rows[0][0] is not None else 0.0
                if abs(got - q["expected_value"]) <= TOLERANCE:
                    n_correct += 1
            elif q["type"] == "count":
                if int(answer.rows[0][0]) == int(q["expected_value"]):
                    n_correct += 1
            elif q["type"] == "rows":
                got_values = sorted(round(float(r[-1] or 0), 2) for r in answer.rows)
                expected_values = sorted(round(float(v), 2) for _, v in q["expected_value"])
                if len(got_values) == len(expected_values) and all(
                    abs(g - e) <= TOLERANCE for g, e in zip(got_values, expected_values)
                ):
                    n_correct += 1

        accuracy = n_correct / n_scored
        print(f"\nQuery engine accuracy (from cache): {n_correct}/{n_scored} = {accuracy:.1%}")
        assert accuracy >= 0.85

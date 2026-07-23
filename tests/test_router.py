import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise import db  # noqa: E402
from finwise.conversation.session import Session  # noqa: E402
from finwise.router.orchestrator import route_and_execute  # noqa: E402
from finwise.router.rules import classify  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "router_eval_set.json"


class TestRuleBasedRouter:
    def test_query_intent(self):
        assert classify("How much did I spend on Groceries in January 2023?") == "QUERY"

    def test_forecast_intent(self):
        assert classify("How much will I spend next month?") == "FORECAST"
        assert classify("Will I have enough saved up by next August?") == "FORECAST"

    def test_anomaly_intent(self):
        assert classify("Have I had any unusual spending recently?") == "ANOMALY"

    def test_categorize_intent(self):
        assert classify("What category would 'TRADER JOE S #4521' be?") == "CATEGORIZE"

    def test_out_of_scope_intent(self):
        assert classify("Should I buy Tesla stock with my extra cash?") == "OUT_OF_SCOPE"

    def test_unmatched_text_defaults_to_query_not_refusal(self):
        # Safe default: Phase 5's query engine has its own answerable=False
        # fallback, so defaulting ambiguous text to QUERY is safer than a
        # hard OUT_OF_SCOPE refusal for legitimate but oddly-phrased questions.
        assert classify("asdkjfh random text with no keywords") == "QUERY"


class TestFrozenEvalSetAccuracy:
    def test_rule_based_accuracy_meets_target(self):
        """docs/metrics.md target: router accuracy >= 90%. Pure function,
        no API calls -- always safe/cheap to run."""
        cases = json.loads(EVAL_SET.read_text())
        correct = sum(1 for c in cases if classify(c["message"]) == c["intent"])
        accuracy = correct / len(cases)
        print(f"\nRule-based router accuracy: {correct}/{len(cases)} = {accuracy:.1%}")
        assert accuracy >= 0.90


class TestOrchestratorEndToEnd:
    """Uses committed caches (Phase 4/5/8's) for downstream execution --
    routing itself never needs the API."""

    def test_query_intent_routes_and_answers(self):
        session = Session()
        result = route_and_execute(session, "How much did I spend on Groceries in January 2023?")
        assert result.intent == "QUERY"
        assert "722.02" in result.answer_text

    def test_forecast_intent_routes_and_forecasts(self):
        session = Session()
        result = route_and_execute(session, "How much will I spend next month?")
        assert result.intent == "FORECAST"
        assert "$" in result.answer_text

    def test_anomaly_intent_routes_and_checks(self):
        session = Session()
        result = route_and_execute(session, "Have I had any unusual spending recently?")
        assert result.intent == "ANOMALY"
        assert "n_flagged" in result.detail

    def test_categorize_intent_routes_and_categorizes(self):
        session = Session()
        result = route_and_execute(session, "What category would 'TRADER JOE S #4521' be?")
        assert result.intent == "CATEGORIZE"
        assert result.detail["category"] == "Groceries"

    def test_out_of_scope_intent_refuses(self):
        session = Session()
        result = route_and_execute(session, "Should I buy Tesla stock with my extra cash?")
        assert result.intent == "OUT_OF_SCOPE"
        assert "can't help" in result.answer_text.lower()

    def test_routing_latency_is_recorded_and_negligible(self):
        session = Session()
        result = route_and_execute(session, "How much did I spend on Groceries in January 2023?")
        assert result.routing_latency_ms < 10  # rule-based: sub-millisecond in practice

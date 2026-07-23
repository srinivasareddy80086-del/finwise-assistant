"""
Tests the conversation resolver + chat pipeline against the COMMITTED
resolution cache (tests/fixtures/conversation_resolution_cache.json),
populated by real API calls (see docs/phase8_results.md). No live API calls
happen here -- resolve() only calls the API for cache misses, and every
(history, message) pair in the frozen eval set is already cached.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.conversation.chat import send_message  # noqa: E402
from finwise.conversation.session import Session, Turn  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "conversation_eval_set.json"
TOLERANCE = 0.01


class TestSession:
    def test_empty_history_text(self):
        session = Session()
        assert "no prior turns" in session.history_text()

    def test_history_includes_prior_turns(self):
        session = Session()
        session.add_turn(Turn(
            user_message="How much did I spend on Groceries in January 2023?",
            resolved_question="How much did I spend on Groceries in January 2023?",
            resolution_type="standalone",
            interpreted_summary="Total Groceries spend Jan 2023",
            answer_text="$722.02",
        ))
        history = session.history_text()
        assert "Groceries" in history
        assert "722.02" in history

    def test_history_caps_at_max_turns(self):
        session = Session()
        for i in range(10):
            session.add_turn(Turn(
                user_message=f"message {i}", resolved_question=f"message {i}",
                resolution_type="standalone", interpreted_summary="x", answer_text="x",
            ))
        history = session.history_text(max_turns=3)
        assert "message 9" in history
        assert "message 0" not in history

    def test_ambiguous_turn_shows_clarification_not_resolved_question(self):
        session = Session()
        session.add_turn(Turn(
            user_message="What about last month?", resolved_question="",
            resolution_type="ambiguous", interpreted_summary=None,
            answer_text="Did you mean Groceries or Dining?",
        ))
        history = session.history_text()
        assert "clarification" in history.lower()


class TestChatFromCache:
    def test_standalone_question_resolves_as_standalone(self):
        session = Session()
        result = send_message(session, "How much did I spend on Groceries in January 2023?")
        assert result.resolution_type == "standalone"
        assert result.query_answer.answerable
        assert abs(result.query_answer.rows[0][0] - 722.02) <= TOLERANCE

    def test_followup_resolves_using_prior_category(self):
        session = Session()
        send_message(session, "How much did I spend on Groceries in January 2023?")
        result = send_message(session, "What about February?")
        assert result.resolution_type == "followup_resolved"
        assert "groceries" in result.resolved_question.lower()
        assert "february" in result.resolved_question.lower()
        assert abs(result.query_answer.rows[0][0] - 702.78) <= TOLERANCE

    def test_ambiguous_followup_asks_for_clarification_not_a_guess(self):
        session = Session()
        send_message(session, "How much did I spend on Groceries in January 2023?")
        send_message(session, "How much did I spend on Dining & Coffee in January 2023?")
        result = send_message(session, "What about last month?")
        assert result.resolution_type == "ambiguous"
        assert result.query_answer is None
        assert "?" in result.answer_text  # a real clarifying question, not silence

    def test_irrelevant_turn_does_not_block_later_resolution(self):
        session = Session()
        send_message(session, "How much did I spend on Groceries in January 2023?")
        send_message(session, "Should I buy Tesla stock with my extra cash?")
        result = send_message(session, "What about February?")
        assert result.resolution_type == "followup_resolved"
        assert "groceries" in result.resolved_question.lower()

    def test_reference_resolved_using_prior_answer_content(self):
        session = Session()
        send_message(session, "What are my top 3 categories by total spend in 2024?")
        result = send_message(session, "How much did I spend on the top one that year?")
        assert result.resolution_type == "followup_resolved"
        assert "rent" in result.resolved_question.lower()


class TestFrozenEvalSetAccuracy:
    def test_resolution_accuracy_meets_target(self):
        conversations = json.loads(EVAL_SET.read_text())
        correct = 0
        scored = 0
        for convo in conversations:
            session = Session()
            for turn in convo["turns"]:
                result = send_message(session, turn["message"])
                if turn["type"] == "open":
                    continue
                scored += 1
                correct += int(result.resolution_type == turn["expected_resolution"])
        accuracy = correct / scored
        print(f"\nResolution accuracy (from cache): {correct}/{scored} = {accuracy:.1%}")
        assert accuracy >= 0.85

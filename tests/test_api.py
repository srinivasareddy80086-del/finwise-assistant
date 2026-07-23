"""
Phase 12 — FastAPI /chat and /health tests. Uses TestClient (in-process
ASGI) and committed caches -- 0 live API calls for the normal-path tests.
The failure-simulation tests mock the Anthropic client directly rather than
needing a real outage, so they're deterministic and free to run.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import anthropic  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402

client = TestClient(app)


class TestHealth:
    def test_health_reports_ok_and_db_reachable(self):
        r = client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["database_reachable"] is True


class TestChatNormalPath:
    def test_cached_question_answered(self):
        r = client.post("/chat", json={
            "message": "How much did I spend on Groceries in January 2023?",
            "session_id": "test-normal-1",
        })
        assert r.status_code == 200
        body = r.json()
        assert body["intent"] == "QUERY"
        assert "722.02" in body["answer"]

    def test_out_of_scope_question_refused(self):
        r = client.post("/chat", json={
            "message": "Should I buy Tesla stock with my extra cash?",
            "session_id": "test-normal-2",
        })
        assert r.status_code == 200
        assert r.json()["intent"] == "OUT_OF_SCOPE"

    def test_session_continuity_across_requests(self):
        """A follow-up in the SAME session_id must resolve using prior
        context -- proves the API layer's session store, not just the
        underlying orchestrator (already tested in test_router.py)."""
        session_id = "test-continuity-1"
        client.post("/chat", json={
            "message": "How much did I spend on Groceries in January 2023?",
            "session_id": session_id,
        })
        r2 = client.post("/chat", json={"message": "What about February?", "session_id": session_id})
        assert "702.78" in r2.json()["answer"]

    def test_different_sessions_do_not_share_context(self):
        client.post("/chat", json={
            "message": "How much did I spend on Groceries in January 2023?",
            "session_id": "test-isolation-a",
        })
        r = client.post("/chat", json={
            "message": "What about February?", "session_id": "test-isolation-b",
        })
        # A follow-up with no prior context in ITS OWN session should not
        # silently resolve using a different session's history.
        assert "702.78" not in r.json()["answer"]


class TestChatValidation:
    def test_empty_message_rejected(self):
        r = client.post("/chat", json={"message": "", "session_id": "test-validation-1"})
        assert r.status_code == 422

    def test_missing_session_id_rejected(self):
        r = client.post("/chat", json={"message": "hello"})
        assert r.status_code == 422

    def test_overlong_message_rejected(self):
        r = client.post("/chat", json={"message": "x" * 3000, "session_id": "test-validation-2"})
        assert r.status_code == 422


class TestRateLimiting:
    """Phase 12 follow-up: /chat triggers real, billable Claude API calls
    with no other abuse protection -- rate-limited per session_id (see
    api/main.py's _check_rate_limit). Reuses one cached question so this
    test makes 0 live API calls itself."""

    def test_excessive_requests_in_one_session_are_blocked(self):
        from api.main import _RATE_LIMIT_MAX_REQUESTS

        session_id = "test-ratelimit-1"
        message = "How much did I spend on Groceries in January 2023?"

        for _ in range(_RATE_LIMIT_MAX_REQUESTS):
            r = client.post("/chat", json={"message": message, "session_id": session_id})
            assert r.status_code == 200

        r = client.post("/chat", json={"message": message, "session_id": session_id})
        assert r.status_code == 429
        assert "Retry-After" in r.headers
        assert "Rate limit exceeded" in r.json()["detail"]

    def test_a_different_session_is_not_blocked_by_another_sessions_traffic(self):
        from api.main import _RATE_LIMIT_MAX_REQUESTS

        message = "How much did I spend on Groceries in January 2023?"
        for _ in range(_RATE_LIMIT_MAX_REQUESTS + 1):
            client.post("/chat", json={"message": message, "session_id": "test-ratelimit-2"})

        r = client.post("/chat", json={"message": message, "session_id": "test-ratelimit-3"})
        assert r.status_code == 200


class TestSimulatedClaudeAPIFailure:
    """docs/metrics.md Phase 12 requirement: behavior on a simulated Claude
    API failure or timeout. Forces the REAL failure path (mocked client
    raising inside the actual translator code) on a deliberately uncached
    question, not a hypothetical/hand-waved scenario."""

    def test_api_timeout_returns_503_with_safe_message(self):
        def fake_client():
            client_mock = MagicMock()
            client_mock.messages.create.side_effect = anthropic.APITimeoutError(
                request=MagicMock()
            )
            return client_mock

        with patch("finwise.query_engine.translator._get_client", side_effect=fake_client):
            r = client.post("/chat", json={
                "message": "What was my total spend on garden gnomes in Q7 of 1823?",
                "session_id": "test-failure-1",
            })

        assert r.status_code == 503
        body = r.json()
        assert "temporarily unavailable" in body["detail"]
        # The raw exception text must never reach the client.
        assert "APITimeoutError" not in body["detail"]
        assert "Request timed out" not in body["detail"]

    def test_api_connection_error_returns_503(self):
        def fake_client():
            client_mock = MagicMock()
            client_mock.messages.create.side_effect = anthropic.APIConnectionError(
                request=MagicMock()
            )
            return client_mock

        with patch("finwise.query_engine.translator._get_client", side_effect=fake_client):
            r = client.post("/chat", json={
                "message": "What was my total spend on moon rocks circa never?",
                "session_id": "test-failure-2",
            })
        assert r.status_code == 503

    def test_unexpected_non_api_exception_returns_500_with_safe_message(self):
        """A genuinely unexpected error (not an anthropic.APIError) must
        still be caught by the generic handler, not crash the request or
        leak a raw traceback to the caller."""
        def fake_client():
            client_mock = MagicMock()
            client_mock.messages.create.side_effect = ValueError("something unrelated broke")
            return client_mock

        with patch("finwise.query_engine.translator._get_client", side_effect=fake_client):
            r = client.post("/chat", json={
                "message": "What was my total spend on invisible unicorns?",
                "session_id": "test-failure-3",
            })

        assert r.status_code == 500
        body = r.json()
        assert "something unrelated broke" not in body["detail"]
        assert "ValueError" not in body["detail"]

    def test_failed_request_is_logged_not_silently_dropped(self):
        from finwise.privacy.logging_config import LOG_FILE

        def fake_client():
            client_mock = MagicMock()
            client_mock.messages.create.side_effect = anthropic.APITimeoutError(
                request=MagicMock()
            )
            return client_mock

        with patch("finwise.query_engine.translator._get_client", side_effect=fake_client):
            client.post("/chat", json={
                "message": "What was my total spend on a very specific unlikely question X",
                "session_id": "test-failure-4",
            })

        content = LOG_FILE.read_text()
        assert "Claude API call failed" in content

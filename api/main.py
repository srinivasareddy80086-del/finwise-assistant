"""
Phase 12 — FastAPI service wrapping the full pipeline (Phases 4-11) behind
a /chat endpoint.

Session state: an in-memory dict keyed by session_id, consistent with
src.finwise.conversation.session.Session's existing non-persisted design
(scope.md commits to single-user, and nothing in the plan requires session
state to survive a process restart). If that changes, this is the module
to extend, not redesign.

Error handling: anthropic.APIError (covers timeout/connection/rate-limit/
overloaded -- see the exception hierarchy check in this phase's commit) is
caught explicitly and returns a 503 with a safe, generic message -- never
the raw exception text, which could contain request internals. Logged via
the Phase 11 masked logger so any incidentally-sensitive content in the
error is redacted automatically, same as everywhere else in this project.
"""

from __future__ import annotations

import sys
import time
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import anthropic  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402

from api.models import ChatRequest, ChatResponse, HealthResponse  # noqa: E402
from finwise import db  # noqa: E402
from finwise.conversation.session import Session  # noqa: E402
from finwise.privacy.logging_config import get_logger  # noqa: E402
from finwise.router.orchestrator import route_and_execute  # noqa: E402

app = FastAPI(title="FinWise Assistant API", version="1.0.0")
_LOGGER = get_logger("finwise.api")

# In-memory session store. See module docstring for why this is
# deliberately not persisted.
_SESSIONS: dict[str, Session] = {}

# Every /chat call can trigger a real, billable Claude API call (translation,
# forecast-scope check, or response generation), with no other abuse
# protection in front of it. Rate-limited per session_id rather than per-IP:
# this deployment has no reverse proxy in front of it yet (see
# docker-compose.yml -- uvicorn is exposed directly), so request.client.host
# is not a trustworthy caller identity without one; session_id is already
# the app's own per-caller key (see Session, above). Fixed-window counter,
# in-memory -- consistent with the session store's own persistence model.
_RATE_LIMIT_WINDOW_SECONDS = 60
_RATE_LIMIT_MAX_REQUESTS = 20
_request_log: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(session_id: str) -> None:
    now = time.monotonic()
    log = _request_log[session_id]
    while log and now - log[0] > _RATE_LIMIT_WINDOW_SECONDS:
        log.popleft()
    if len(log) >= _RATE_LIMIT_MAX_REQUESTS:
        retry_after = int(_RATE_LIMIT_WINDOW_SECONDS - (now - log[0])) + 1
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: max {_RATE_LIMIT_MAX_REQUESTS} messages per "
                   f"{_RATE_LIMIT_WINDOW_SECONDS}s per session. Please slow down.",
            headers={"Retry-After": str(retry_after)},
        )
    log.append(now)


def _get_or_create_session(session_id: str) -> Session:
    if session_id not in _SESSIONS:
        _SESSIONS[session_id] = Session()
    return _SESSIONS[session_id]


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    try:
        with db.get_connection() as conn:
            conn.execute("SELECT 1")
        db_ok = True
    except Exception:
        _LOGGER.exception("Health check: database unreachable")
        db_ok = False
    return HealthResponse(status="ok" if db_ok else "degraded", database_reachable=db_ok)


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    _check_rate_limit(request.session_id)
    session = _get_or_create_session(request.session_id)
    start = time.perf_counter()

    try:
        result = route_and_execute(session, request.message)
    except anthropic.APIError as e:
        _LOGGER.exception(
            "Claude API call failed for session_id=%s message=%r",
            request.session_id, request.message,
        )
        raise HTTPException(
            status_code=503,
            detail="The assistant is temporarily unavailable (upstream AI service error). "
                   "Please try again in a moment.",
        ) from e
    except Exception as e:
        _LOGGER.exception(
            "Unhandled error processing session_id=%s message=%r",
            request.session_id, request.message,
        )
        raise HTTPException(
            status_code=500,
            detail="Something went wrong processing your message.",
        ) from e

    total_latency_ms = (time.perf_counter() - start) * 1000
    _LOGGER.info(
        "Chat request served session_id=%s intent=%s total_latency_ms=%.1f",
        request.session_id, result.intent, total_latency_ms,
    )

    return ChatResponse(
        session_id=request.session_id,
        intent=result.intent,
        answer=result.answer_text,
        routing_latency_ms=result.routing_latency_ms,
    )

"""
Phase 8 — single entry point: (session, new user message) -> answer.

Pipeline: resolve (Claude, using session history) -> if ambiguous, ask for
clarification and stop -> else hand the resolved standalone question to the
unchanged Phase 5 query engine -> record the turn in the session.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import anthropic

from finwise import db
from finwise.conversation.resolver import resolve
from finwise.conversation.session import Session, Turn
from finwise.query_engine.engine import QueryAnswer, answer_question

DEFAULT_CACHE_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "tests" / "fixtures" / "conversation_resolution_cache.json"
)


@dataclass
class ChatResult:
    resolution_type: str
    resolved_question: str | None
    answer_text: str
    query_answer: QueryAnswer | None  # None if this turn was a clarification request


def send_message(
    session: Session,
    message: str,
    cache_path: Path = DEFAULT_CACHE_PATH,
    db_path=db.DEFAULT_DB_PATH,
    client: anthropic.Anthropic | None = None,
) -> ChatResult:
    history_text = session.history_text()
    resolution = resolve(history_text, message, cache_path, client=client)

    if resolution.resolution_type == "ambiguous":
        session.add_turn(Turn(
            user_message=message,
            resolved_question="",
            resolution_type="ambiguous",
            interpreted_summary=None,
            answer_text=resolution.clarification_needed,
        ))
        return ChatResult(
            resolution_type="ambiguous",
            resolved_question=None,
            answer_text=resolution.clarification_needed,
            query_answer=None,
        )

    query_answer = answer_question(
        resolution.resolved_question, db_path=db_path,
    )
    session.add_turn(Turn(
        user_message=message,
        resolved_question=resolution.resolved_question,
        resolution_type=resolution.resolution_type,
        interpreted_summary=query_answer.interpreted_summary,
        answer_text=query_answer.answer_text,
    ))
    return ChatResult(
        resolution_type=resolution.resolution_type,
        resolved_question=resolution.resolved_question,
        answer_text=query_answer.answer_text,
        query_answer=query_answer,
    )

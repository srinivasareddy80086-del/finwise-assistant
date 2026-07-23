"""
Phase 5 — single entry point: NL question -> answer.

Pipeline: translate (Claude) -> validate (sqlglot, never trust generated SQL)
-> execute (SQLite) -> format (deterministic). Every stage's intermediate
output is kept on the returned QueryAnswer so callers (tests, the eventual
chat API) can show the interpreted query/timeframe alongside the answer --
per the project plan's explicit failure-mode warning, hiding the
interpreted query is how silently-wrong answers go unnoticed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import anthropic

from finwise import db
from finwise.guardrails.decline import build_decline_response
from finwise.privacy.logging_config import get_logger
from finwise.query_engine import executor, translator
from finwise.query_engine.confidence import companion_count_sql, hedge_for_sample_size
from finwise.query_engine.validator import SQLValidationError, validate_sql

_LOGGER = get_logger("finwise.query_engine")

DEFAULT_CACHE_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "tests" / "fixtures" / "query_translation_cache.json"
)


@dataclass
class QueryAnswer:
    question: str
    answerable: bool
    interpreted_summary: str
    sql: str | None            # the validated, executed SQL (None if refused/rejected)
    raw_sql: str                # exactly what Claude produced, before validation
    answer_text: str
    refusal_reason: str | None
    validation_error: str | None
    columns: list[str] | None = None   # raw result shape, for programmatic scoring
    rows: list[tuple] | None = None    # (answer_text is for humans; this is for tests)


def answer_question(
    question: str,
    cache_path: Path = DEFAULT_CACHE_PATH,
    db_path=db.DEFAULT_DB_PATH,
    client: anthropic.Anthropic | None = None,
) -> QueryAnswer:
    t = translator.translate(question, cache_path, client=client)

    if not t.answerable:
        return QueryAnswer(
            question=question,
            answerable=False,
            interpreted_summary=t.interpreted_summary,
            sql=None,
            raw_sql=t.sql,
            answer_text=build_decline_response(t.refusal_reason, t.alternative_data_offer),
            refusal_reason=t.refusal_reason,
            validation_error=None,
        )

    try:
        safe_sql = validate_sql(t.sql)
    except SQLValidationError as e:
        # The model claimed this was answerable but produced SQL that fails
        # safety validation -- never execute it. Surface as a clear failure,
        # not a hallucinated number. Logged at WARNING: a real, genuinely
        # security-relevant event worth an audit trail, distinct from an
        # ordinary refusal.
        _LOGGER.warning(
            "Generated SQL rejected by validator for question=%r: %s raw_sql=%r",
            question, e, t.sql,
        )
        return QueryAnswer(
            question=question,
            answerable=False,
            interpreted_summary=t.interpreted_summary,
            sql=None,
            raw_sql=t.sql,
            answer_text="I wasn't able to safely answer that question.",
            refusal_reason=None,
            validation_error=str(e),
        )

    result = executor.execute(safe_sql, db_path=db_path)
    answer_text = executor.format_answer(t.interpreted_summary, result)

    # Phase 10: confidence hedging on SUM/AVG answers built from very few
    # transactions -- same "don't state a number confidently on sparse
    # data" principle as Phase 7's forecast hedging, applied per-query.
    count_sql = companion_count_sql(safe_sql)
    if count_sql is not None:
        count_result = executor.execute(count_sql, db_path=db_path)
        n = count_result.rows[0][0] if count_result.rows else 0
        hedge = hedge_for_sample_size(n)
        if hedge:
            answer_text = f"{answer_text} {hedge}"

    return QueryAnswer(
        question=question,
        answerable=True,
        interpreted_summary=t.interpreted_summary,
        sql=safe_sql,
        raw_sql=t.sql,
        answer_text=answer_text,
        refusal_reason=None,
        validation_error=None,
        columns=result.columns,
        rows=result.rows,
    )

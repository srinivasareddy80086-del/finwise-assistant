"""
Phase 9 — orchestrator: route a message to the right engine and execute it.

Uses the rule-based router (src.finwise.router.rules) as the production
choice -- see docs/phase9_results.md for the accuracy/latency comparison
against the LLM-based alternative that justifies this.

Per-intent execution is deliberately simple (reuse existing Phase 4-8
modules directly, no new NL parameter extraction beyond a light heuristic
for FORECAST spend-vs-net and a light merchant-string extraction for
CATEGORIZE) -- this phase's job is connecting the pieces, not deepening any
one of them. OUT_OF_SCOPE gets a bare refusal here; Phase 10 (Guardrails)
is where refusal wording/hedging gets real depth and testing.
"""

from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass

from finwise import db
from finwise.anomaly.stats import (
    EXPENSE_CATEGORIES,
    is_anomaly,
    merchant_baselines,
    merchant_key,
    monthly_baseline,
    monthly_totals,
    transaction_baseline,
)
from finwise.categorizer.llm import categorize_descriptions
from finwise.conversation.chat import send_message
from finwise.conversation.session import Session
from finwise.forecasting.forecaster import forecast_next_month_net, forecast_next_month_spend
from finwise.guardrails.decline import build_limitation_response, build_out_of_scope_response
from finwise.router.rules import classify

_NET_KEYWORDS = re.compile(r"\b(save|saving|savings|income|net)\b", re.IGNORECASE)

# Phase 7's forecaster ALWAYS projects exactly 1 step (month) ahead -- it has
# no concept of a variable horizon. Bug found in Phase 10 testing: "Will I
# be a millionaire in 10 years based on my spending?" silently returned a
# next-month spend number with no relevance to the actual question. Fix
# here is deliberately minimal per explicit instruction: detect when a
# request is outside what the forecaster supports and say so, rather than
# building actual multi-year/goal-projection forecasting (a separate
# capability with its own assumptions and guardrail language -- flagged as
# a candidate for a future phase, not built now).
SUPPORTED_FORECAST_HORIZON_MONTHS = 1

_GOAL_KEYWORDS = re.compile(
    r"\b(millionaire|net worth|retire|rich|wealthy)\b", re.IGNORECASE
)
_MONTHS_HORIZON = re.compile(r"\bin\s+(\d+)\s*months?\b", re.IGNORECASE)
_YEARS_HORIZON = re.compile(r"\b(\d+)\s*years?\b", re.IGNORECASE)
_NEXT_YEAR_HORIZON = re.compile(r"\bnext year\b", re.IGNORECASE)


def _extract_horizon_months(message: str) -> int:
    """Requested horizon in months. Defaults to 1 (the only horizon the
    forecaster actually supports) when no explicit multi-month/year horizon
    is stated in the message."""
    m = _MONTHS_HORIZON.search(message)
    if m:
        return int(m.group(1))
    m = _YEARS_HORIZON.search(message)
    if m:
        return int(m.group(1)) * 12
    if _NEXT_YEAR_HORIZON.search(message):
        return 12
    return 1


def _forecast_limitation(message: str) -> str | None:
    """Returns a limitation message if this request is outside what the
    forecaster supports, or None if it's a normal next-month projection."""
    if _GOAL_KEYWORDS.search(message):
        return (
            "I can only forecast next month's spending, not long-term net worth or "
            "goals like becoming a millionaire -- that needs multi-year projection and "
            "goal-tracking, which isn't built."
        )
    horizon = _extract_horizon_months(message)
    if horizon > SUPPORTED_FORECAST_HORIZON_MONTHS:
        return (
            f"I can only forecast {SUPPORTED_FORECAST_HORIZON_MONTHS} month ahead right "
            f"now, not {horizon} months."
        )
    return None


@dataclass
class OrchestratorResult:
    intent: str
    routing_latency_ms: float
    answer_text: str
    detail: dict


def _run_forecast(message: str, conn: sqlite3.Connection) -> tuple[str, dict]:
    limitation = _forecast_limitation(message)
    if limitation:
        return build_limitation_response(limitation), {"limitation": True}

    if _NET_KEYWORDS.search(message):
        result = forecast_next_month_net(conn)
        label = "net cash flow"
    else:
        result = forecast_next_month_spend(conn)
        label = "spend"
    if result.point_estimate is None:
        return result.hedge, {"method": result.method_used}
    margin = f" (typical error ±${result.error_margin:,.2f})" if result.error_margin else ""
    hedge = f" Note: {result.hedge}" if result.hedge else ""
    return (
        f"Projected {label} for next month: ${result.point_estimate:,.2f}{margin}.{hedge}"
    ), {"method": result.method_used, "point_estimate": result.point_estimate}


def _run_anomaly_check(conn: sqlite3.Connection) -> tuple[str, dict]:
    """Report every currently-flagged transaction-level anomaly in the
    stored history -- there's no "new incoming transaction" concept in this
    batch-oriented system, so "have I had anomalies" means "what's flagged
    in what I have on record."""
    category_baselines = {c: transaction_baseline(conn, c) for c in EXPENSE_CATEGORIES}
    merchant_lookup = {c: merchant_baselines(conn, c) for c in EXPENSE_CATEGORIES}
    placeholders = ",".join("?" for _ in EXPENSE_CATEGORIES)
    rows = conn.execute(
        f"SELECT date, description, category, -amount FROM transactions "
        f"WHERE amount < 0 AND category IN ({placeholders})",
        EXPENSE_CATEGORIES,
    ).fetchall()
    flagged = []
    for date, desc, category, amount in rows:
        mkey = merchant_key(desc.upper())
        baseline = merchant_lookup[category].get(mkey, category_baselines[category])
        if is_anomaly(amount, baseline):
            flagged.append((date, desc, category, amount))
    flagged.sort(reverse=True)
    if not flagged:
        return "No unusual transactions found in your history.", {"n_flagged": 0}
    lines = [f"Found {len(flagged)} unusual transaction(s):"]
    for date, desc, category, amount in flagged[:10]:
        lines.append(f"- {date}: {desc} ({category}), ${amount:,.2f}")
    return "\n".join(lines), {"n_flagged": len(flagged)}


_CATEGORIZE_EXTRACT_PATTERNS = [
    r"'([^']+)'", r'"([^"]+)"',
    r"categorize this transaction:?\s*(.+)$",
    r"what type of expense is\s*(.+?)\??$",
    r"how would you categorize\s*(.+?)\??$",
]


def _extract_merchant_string(message: str) -> str:
    for pattern in _CATEGORIZE_EXTRACT_PATTERNS:
        m = re.search(pattern, message, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return message  # fall back to the whole message rather than crash


def _run_categorize(message: str) -> tuple[str, dict]:
    merchant = _extract_merchant_string(message)
    cache_path = db.DEFAULT_DB_PATH.parent.parent.parent / "tests" / "fixtures" / "claude_categorization_cache.json"
    predictions = categorize_descriptions([merchant], cache_path)
    category = predictions[merchant]
    return f"'{merchant}' would be categorized as: {category}.", {"merchant": merchant, "category": category}


def route_and_execute(
    session: Session, message: str, db_path=db.DEFAULT_DB_PATH,
) -> OrchestratorResult:
    start = time.perf_counter()
    intent = classify(message)
    routing_latency_ms = (time.perf_counter() - start) * 1000

    with db.get_connection(db_path) as conn:
        if intent == "QUERY":
            result = send_message(session, message, db_path=db_path)
            answer_text = result.answer_text
            detail = {"resolution_type": result.resolution_type}
            if result.query_answer is not None:
                detail["answerable"] = result.query_answer.answerable
                detail["refusal_reason"] = result.query_answer.refusal_reason
        elif intent == "FORECAST":
            answer_text, detail = _run_forecast(message, conn)
        elif intent == "ANOMALY":
            answer_text, detail = _run_anomaly_check(conn)
        elif intent == "CATEGORIZE":
            answer_text, detail = _run_categorize(message)
        else:  # OUT_OF_SCOPE
            answer_text = build_out_of_scope_response()
            detail = {}

    return OrchestratorResult(
        intent=intent, routing_latency_ms=routing_latency_ms,
        answer_text=answer_text, detail=detail,
    )

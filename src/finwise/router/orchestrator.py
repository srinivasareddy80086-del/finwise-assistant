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
from pathlib import Path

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
from finwise.privacy.logging_config import get_logger
from finwise.router.forecast_scope import check_scope
from finwise.router.rules import classify

_NET_KEYWORDS = re.compile(r"\b(save|saving|savings|income|net)\b", re.IGNORECASE)

FORECAST_SCOPE_CACHE_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "tests" / "fixtures" / "forecast_scope_cache.json"
)

# Phase 7's forecaster ALWAYS projects exactly 1 step (month) ahead -- it has
# no concept of a variable horizon. Bug found in Phase 10 testing: "Will I
# be a millionaire in 10 years based on my spending?" silently returned a
# next-month spend number with no relevance to the actual question.
#
# Phase 10b: the first fix here was a regex/keyword-list check (goal words,
# "in N months/years" patterns). That turned out to be the SAME failure
# class as the original bug -- under-generalizing, not solved. Paraphrases
# like "how much will I have saved by 2030" (a calendar year, not "in N
# years") or "will I hit financial independence eventually" (no keyword, no
# number) slipped straight through. Replaced with an LLM-based scope check
# (src.finwise.router.forecast_scope) that judges intent rather than
# matching specific phrases -- see docs/phase10_results.md for the pass/
# fail evidence from both versions.


@dataclass
class OrchestratorResult:
    intent: str
    routing_latency_ms: float
    answer_text: str
    detail: dict


def _run_forecast(message: str, conn: sqlite3.Connection) -> tuple[str, dict]:
    scope = check_scope(message, FORECAST_SCOPE_CACHE_PATH)
    if not scope.in_scope:
        return build_limitation_response(scope.limitation_reason), {"limitation": True}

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
    in what I have on record."

    Phase 11: each flag is written to the audit log INCLUDING the account
    it occurred on -- a real fraud/anomaly system would need that for
    follow-up, and it's exactly the kind of line that must never reach a
    log file with a raw account identifier. get_logger()'s masking filter
    handles this automatically; nothing here has to remember to mask
    anything itself (see src/finwise/privacy/masking.py's docstring)."""
    category_baselines = {c: transaction_baseline(conn, c) for c in EXPENSE_CATEGORIES}
    merchant_lookup = {c: merchant_baselines(conn, c) for c in EXPENSE_CATEGORIES}
    placeholders = ",".join("?" for _ in EXPENSE_CATEGORIES)
    rows = conn.execute(
        f"SELECT date, description, category, -amount, account FROM transactions "
        f"WHERE amount < 0 AND category IN ({placeholders})",
        EXPENSE_CATEGORIES,
    ).fetchall()
    flagged = []
    for date, desc, category, amount, account in rows:
        mkey = merchant_key(desc.upper())
        baseline = merchant_lookup[category].get(mkey, category_baselines[category])
        if is_anomaly(amount, baseline):
            flagged.append((date, desc, category, amount, account))
    flagged.sort(reverse=True)

    logger = get_logger("finwise.anomaly")
    for date, desc, category, amount, account in flagged:
        logger.info(
            "Anomaly flagged: date=%s account=%s category=%s amount=%.2f description=%s",
            date, account, category, amount, desc,
        )

    if not flagged:
        return "No unusual transactions found in your history.", {"n_flagged": 0}
    lines = [f"Found {len(flagged)} unusual transaction(s):"]
    for date, desc, category, amount, _account in flagged[:10]:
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


_ROUTING_LOGGER = get_logger("finwise.routing")


def route_and_execute(
    session: Session, message: str, db_path=db.DEFAULT_DB_PATH,
) -> OrchestratorResult:
    """Every routing decision is logged for audit -- a commitment made in
    docs/metrics.md back in Phase 1 ("Every routing decision is logged for
    audit") that wasn't actually implemented until Phase 11's privacy-audit
    follow-up found the gap. The message text is logged in full (not just
    the intent) because that's what audit logs are for -- the masking
    filter/formatter from get_logger() applies automatically, so any
    account number/card number/SSN/API-key-shaped text a user happens to
    type is still safe to log."""
    start = time.perf_counter()
    intent = classify(message)
    routing_latency_ms = (time.perf_counter() - start) * 1000
    _ROUTING_LOGGER.info(
        "Routed message intent=%s latency_ms=%.3f message=%r",
        intent, routing_latency_ms, message,
    )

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

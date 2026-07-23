"""
Phase 9 — rule-based router (the primary/production choice).

Keyword matching, checked in a fixed precedence order (most-specific/
highest-risk-to-miss first): OUT_OF_SCOPE, then FORECAST, then ANOMALY, then
CATEGORIZE, then QUERY as the default fallback. QUERY is the safe default
for unmatched text (rather than OUT_OF_SCOPE) because Phase 5's query engine
already has its own answerable=False fallback for things it genuinely can't
handle -- defaulting ambiguous-but-legitimate spending questions to a hard
refusal would be worse than routing them to an engine that can say "I don't
know" on its own.

Precedence matters concretely: "Should I save more by cutting spending?"
contains OUT_OF_SCOPE-flavored "should I" but is really a QUERY-ish/advice
question; see docs/phase9_results.md for how the fixed test set stresses
this ordering.
"""

from __future__ import annotations

import re

_OUT_OF_SCOPE_PATTERNS = [
    # Investment
    r"\bshould i (buy|sell|invest|refinance)\b",
    r"\bindex fund\b", r"\bstock\b", r"\bcrypto(currency)?\b", r"\bbitcoin\b",
    r"\bgood time to (buy|invest)\b",
    # Tax
    r"\bmy taxes\b", r"\btax deduct", r"\btax.?deductible\b", r"\bfile my taxes\b",
    # Mortgage/refinance
    r"\brefinance\b", r"\bmortgage rate\b",
    # Broadened in Phase 10 (see docs/scope.md): the underlying principle was
    # always "no personalized advice outside the user's own data," not
    # "only investment and tax happen to be named."
    # Insurance
    r"\binsurance (coverage|plan|policy)\b", r"\bswitch (my )?(health |life )?insurance\b",
    # Legal
    r"\bdispute this (charge|legally)\b", r"\blegally\b", r"\bsue\b", r"\blawyer\b",
    # Retirement planning (advice-framed, not a pure historical/forecast question)
    r"\bplan for retirement\b", r"\bretire early\b", r"\bhow should i (plan|save) for retirement\b",
]

_FORECAST_PATTERNS = [
    r"\bwill i\b", r"\bnext month\b", r"\bnext week\b", r"\bnext year\b",
    r"\bforecast\b", r"\bpredict", r"\bprojected?\b", r"\bgoing to spend\b",
    r"\bon track\b", r"\bby next\b", r"\bhow much will\b",
]

_ANOMALY_PATTERNS = [
    r"\bunusual\b", r"\bweird\b", r"\banomal", r"\bsuspicious\b",
    r"\bovercharged\b", r"\bstrange\b", r"\bflag anything\b", r"\bodd\b",
    r"\bout of the ordinary\b",
]

_CATEGORIZE_PATTERNS = [
    r"\bwhat category\b", r"\bhow would you categorize\b", r"\bclassify this\b",
    r"\bwhat type of expense\b", r"\bcategorize\b",
]


def _matches_any(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def classify(message: str) -> str:
    text = message.lower()
    if _matches_any(_OUT_OF_SCOPE_PATTERNS, text):
        return "OUT_OF_SCOPE"
    if _matches_any(_FORECAST_PATTERNS, text):
        return "FORECAST"
    if _matches_any(_ANOMALY_PATTERNS, text):
        return "ANOMALY"
    if _matches_any(_CATEGORIZE_PATTERNS, text):
        return "CATEGORIZE"
    return "QUERY"

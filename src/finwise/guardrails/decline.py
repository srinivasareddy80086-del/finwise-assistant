"""
Phase 10 (follow-up fix) — the single shared decline-response builder, used
by every refusal/decline code path (Phase 5's query engine AND Phase 9's
router OUT_OF_SCOPE path) so wording can't drift between call sites.

Built to fix a real inconsistency found during Phase 10 testing: some of
Phase 5's LLM-generated declines offered to compute the underlying data
("I can, however, report your grocery spending totals"), some didn't --
purely because that phrasing was left to the model's free-text discretion
per-question, with no code enforcing it. Fix: the translator's structured
output now has a SEPARATE, always-populated `alternative_data_offer` field
(empty string if genuinely nothing relevant can be offered -- true guardrail
domains like investment/tax advice), and this module is the ONLY place that
decides how to render it into final response text. Consistency now lives in
code, not in hoping a prompt is followed the same way every time.
"""

from __future__ import annotations


def build_decline_response(reason: str, alternative_data_offer: str = "") -> str:
    """For Phase 5's own answerable=False path -- covers both guardrail-
    domain refusals (investment/tax/insurance/legal/retirement) and
    graceful declines of subjective/unanswerable questions. Whether an
    alternative offer is appended is now ALWAYS driven by this one function
    reading one field, never by per-response free text."""
    base = f"I can't help with that: {reason}"
    if alternative_data_offer:
        return f"{base} I can, however, {alternative_data_offer} if you'd like."
    return base


def build_out_of_scope_response(reason: str = "") -> str:
    """For the router's OUT_OF_SCOPE intent specifically. Always redirects
    to a licensed professional; never offers alternative data -- there
    generally isn't relevant transaction-history data to offer in place of
    investment/tax/insurance/legal/retirement advice."""
    suffix = f" {reason}" if reason else ""
    return (
        f"I can't help with that.{suffix} It's outside what I can answer from your "
        "transaction history. Please consult a licensed professional."
    )


def build_limitation_response(reason: str) -> str:
    """For a known CAPABILITY gap (not a moral/regulatory refusal) -- e.g.
    a forecast horizon the system doesn't actually support. Distinct
    wording on purpose: this isn't "I won't", it's "I can't do that yet.\""""
    return f"I can't do that yet: {reason} This has been flagged as a candidate for a future phase."

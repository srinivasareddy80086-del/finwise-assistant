"""
Phase 11 — PII/secret masking, applied at the logging layer (see
logging_config.py), not left to individual call sites to remember.

This is the same architectural lesson Phase 10 already applied to decline
wording (src/finwise/guardrails/decline.py): consistency has to live in
one place in code, not in hoping every call site does the right thing.
Here that means a logging Filter that masks EVERY record automatically,
rather than asking every print()/logger.info() call to mask its own
arguments.

Four patterns, each independently testable:
  - Account identifiers in this schema's own shape ("checking_4471",
    "credit_card_8823") -- scope.md's explicit commitment since Phase 1.
  - Card-number-shaped digit runs (13-19 digits, optionally grouped) --
    defense in depth: this synthetic dataset never contains real card
    numbers, but a real deployment's user messages might, and masking
    shouldn't depend on knowing in advance whether that happened.
  - SSN-shaped strings (XXX-XX-XXXX) -- same defense-in-depth reasoning.
  - Anthropic API keys (sk-ant-...) -- so a key never survives into a log
    line or an exception message, even accidentally (e.g. a misconfigured
    error message that happened to interpolate an env var).
"""

from __future__ import annotations

import re

_ACCOUNT_ID_RE = re.compile(r"\b(checking|credit_card|savings)_(\d{3,6})\b", re.IGNORECASE)
_CARD_NUMBER_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_API_KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_-]{6,}")


def mask_account_identifier(text: str) -> str:
    """'checking_4471' -> 'checking_****'. Keeps the account TYPE (useful
    for reading logs -- "an anomaly on a credit card" vs "on checking" is
    meaningful) while masking the specific identifying digits."""
    return _ACCOUNT_ID_RE.sub(lambda m: f"{m.group(1)}_{'*' * len(m.group(2))}", text)


def mask_card_numbers(text: str) -> str:
    """13-19 digit runs (optionally space/dash grouped, e.g. '4111 1111
    1111 1111') -> masked except the last 4 digits, the standard partial-
    masking convention (matches how card numbers are shown on receipts)."""
    def repl(m: re.Match) -> str:
        digits = re.sub(r"[ -]", "", m.group(0))
        if len(digits) < 13:
            return m.group(0)
        return "*" * (len(digits) - 4) + digits[-4:]
    return _CARD_NUMBER_RE.sub(repl, text)


def mask_ssn(text: str) -> str:
    return _SSN_RE.sub("***-**-****", text)


def mask_api_key(text: str) -> str:
    return _API_KEY_RE.sub("sk-ant-****REDACTED****", text)


def mask_pii(text: str) -> str:
    """Apply every masking rule. This is the one function the logging
    filter calls -- adding a new PII pattern means adding it here, not
    hunting down every log call site."""
    text = mask_api_key(text)
    text = mask_account_identifier(text)
    text = mask_ssn(text)
    text = mask_card_numbers(text)
    return text

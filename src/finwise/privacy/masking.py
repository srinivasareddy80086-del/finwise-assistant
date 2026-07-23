"""
Phase 11 — PII/secret masking, applied at the logging layer (see
logging_config.py), not left to individual call sites to remember.

This is the same architectural lesson Phase 10 already applied to decline
wording (src/finwise/guardrails/decline.py): consistency has to live in
one place in code, not in hoping every call site does the right thing.
Here that means a logging Filter/Formatter that masks EVERY record
automatically, rather than asking every print()/logger.info() call to mask
its own arguments.

Scope (reworded in docs/scope.md after a verification pass found the
original wording overclaimed): this covers RUNTIME LOGS AND ERROR TRACES.
It does not, and cannot, cover committed source data or test fixtures --
those are separate artifacts written directly (CSV writers, cache files),
never passed through this module. See docs/limitations.md.

Four patterns, each independently testable:
  - Account identifiers in this schema's own shape ("checking_4471",
    "credit_card_8823") -- scope.md's explicit commitment since Phase 1.
  - Card-number-shaped digit runs -- REQUIRES adjacent card/account
    context (a field name like "card", "cc", "card_number"), not a bare
    digit-count check. A verification pass found the original bare-
    digit-count version flagged ordinary transaction/order IDs as card
    numbers, AND corrupted the surrounding text when it did (see
    docs/phase11_results.md's "Verification and follow-up fixes" section
    for the exact mechanism and the fix).
  - SSN-shaped strings (XXX-XX-XXXX) -- same defense-in-depth reasoning.
  - Anthropic API keys (sk-ant-...) -- so a key never survives into a log
    line or an exception message, even accidentally, and even if a
    literal newline happens to land in the middle of the key (verified
    against this directly -- see the newline-bridging note below).

Newline-splitting: a secret embedded in an exception message can end up
with a literal \\n in the middle of it (e.g. a wrapped error string). The
account-ID and API-key patterns below tolerate exactly ONE internal line
break (optionally followed by leading whitespace on the continuation) so a
split token still gets recognized as one unit. This is deliberately
BOUNDED (one break, not unlimited `*` repetition): PIIMaskingFormatter
masks one formatted LOG RECORD at a time (never the whole file at once --
see logging_config.py), so the blast radius of over-matching is already
contained to a single record, but an unbounded pattern could still eat
into unrelated content several lines into the same multi-line traceback.
One bridged break covers the tested/expected case without that risk.
"""

from __future__ import annotations

import re

_ACCOUNT_ID_RE = re.compile(
    r"\b(checking|credit_card|savings)_\n?[ \t]*(\d{3,6})\b", re.IGNORECASE
)
_SSN_RE = re.compile(r"\b(\d{3})-\n?[ \t]*(\d{2})-\n?[ \t]*(\d{4})\b")
_API_KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_-]+(?:\n[ \t]*[A-Za-z0-9_-]+)?")

# Card-number masking now requires real context -- a field name immediately
# before the digit run -- rather than a bare 13-19-digit heuristic. Group 1
# is the context keyword + separator (kept as-is in the output); group 2 is
# the digit run (masked). The digit-run pattern requires \d at BOTH ends
# with separators only ever BETWEEN digits, never trailing -- this is what
# fixes the earlier corruption bug (the old pattern's repetition unit was
# "digit + optional trailing separator", which could consume a real space
# AFTER the last digit; this one's unit is "optional separator + digit", so
# the match always ends exactly on a digit character).
_CARD_CONTEXT_RE = re.compile(
    r"(?i)(\b(?:card(?:_?number)?|cc|pan|credit[_ ]?card|debit[_ ]?card)\b[\s:#=_-]{0,5})"
    r"(\d(?:[ -]?\d){12,18})"
)


def mask_account_identifier(text: str) -> str:
    """'checking_4471' -> 'checking_****'. Keeps the account TYPE (useful
    for reading logs -- "an anomaly on a credit card" vs "on checking" is
    meaningful) while masking the specific identifying digits."""
    return _ACCOUNT_ID_RE.sub(lambda m: f"{m.group(1)}_{'*' * len(m.group(2))}", text)


def mask_card_numbers(text: str) -> str:
    """13-19 digit runs (optionally space/dash grouped) -> masked except
    the last 4 digits, but ONLY when immediately preceded by real card/
    account context (a field name like "card_number", "cc", "pan") --
    a bare long digit run with no such context (an ordinary transaction ID,
    order reference, etc.) is left alone."""
    def repl(m: re.Match) -> str:
        prefix = m.group(1)
        digits = re.sub(r"[ -]", "", m.group(2))
        return prefix + "*" * (len(digits) - 4) + digits[-4:]
    return _CARD_CONTEXT_RE.sub(repl, text)


def mask_ssn(text: str) -> str:
    return _SSN_RE.sub("***-**-****", text)


def mask_api_key(text: str) -> str:
    return _API_KEY_RE.sub("sk-ant-****REDACTED****", text)


def mask_pii(text: str) -> str:
    """Apply every masking rule. This is the one function the logging
    filter/formatter calls -- adding a new PII pattern means adding it
    here, not hunting down every log call site."""
    text = mask_api_key(text)
    text = mask_account_identifier(text)
    text = mask_ssn(text)
    text = mask_card_numbers(text)
    return text

"""
Phase 3 — Cleaning: parsing and normalization for raw, messy transaction rows.

Pure functions only (no I/O) so they're trivially unit-testable and reusable
from both the batch loader (scripts/build_database.py) and, later, any
ingestion of new/incremental data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

_AMOUNT_CLEAN_RE = re.compile(r"[\s$,]")
_NORM_STRIP_RE = re.compile(r"[^A-Z0-9 ]")
_NORM_WS_RE = re.compile(r"\s+")

_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y")


def parse_amount(raw: str) -> float | None:
    """Parse a possibly-messy amount string into a signed float.

    Handles: currency symbols ("$1,234.56"), thousands separators, stray
    whitespace. Returns None for genuinely unparseable values (e.g. "N/A") —
    the caller decides whether to reject or hold the row for review.
    """
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped or stripped.upper() in {"N/A", "NA", "NULL"}:
        return None
    cleaned = _AMOUNT_CLEAN_RE.sub("", stripped)
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_date(raw: str) -> date | None:
    """Parse a date string, trying ISO (YYYY-MM-DD) then US (MM/DD/YYYY).

    Returns None for blank, malformed, or out-of-range dates (e.g. day 32) —
    these are NOT silently coerced; the caller decides how to handle them.
    """
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(stripped, fmt).date()
        except ValueError:
            continue
    return None


def clean_description(raw: str) -> str:
    """Trim and collapse internal whitespace. Preserves original casing —
    downstream categorization may use case as a weak signal, and the cleaned
    (but not over-normalized) text is more useful for a human reviewing the
    ledger than an all-caps or stripped-punctuation version."""
    if raw is None:
        return ""
    return _NORM_WS_RE.sub(" ", raw.strip())


def normalize_description(cleaned: str) -> str:
    """Upper-case, strip non-alphanumeric characters, collapse whitespace.

    Used for rule-based keyword matching and as the text fed to the
    categorization model (Phase 4) — normalizing away case/punctuation noise
    (`SQ *STARBUCKS` / `Starbucks   Coffee` -> `SQ STARBUCKS` / `STARBUCKS
    COFFEE`) makes near-duplicate merchant strings match consistently.
    """
    upper = cleaned.upper()
    stripped = _NORM_STRIP_RE.sub(" ", upper)
    return _NORM_WS_RE.sub(" ", stripped).strip()


@dataclass
class CleanedRow:
    id: int
    txn_date: date
    description: str
    description_norm: str
    amount: float
    account: str


@dataclass
class RejectedRow:
    id: int
    reason: str
    raw_date: str
    raw_description: str
    raw_amount: str
    account: str


def clean_row(
    row_id: int, raw_date: str, raw_description: str, raw_amount: str, account: str,
) -> CleanedRow | RejectedRow:
    """Clean one raw row. Returns a CleanedRow on success, or a RejectedRow
    naming the specific reason it couldn't be recovered — rejects are never
    silent (see scripts/build_database.py, which writes them to an audit
    CSV rather than dropping them on the floor)."""
    parsed_date = parse_date(raw_date)
    if parsed_date is None:
        return RejectedRow(row_id, "unparseable_date", raw_date, raw_description, raw_amount, account)

    parsed_amount = parse_amount(raw_amount)
    if parsed_amount is None:
        return RejectedRow(row_id, "unparseable_amount", raw_date, raw_description, raw_amount, account)

    description = clean_description(raw_description)
    return CleanedRow(
        id=row_id,
        txn_date=parsed_date,
        description=description,
        description_norm=normalize_description(description),
        amount=parsed_amount,
        account=account.strip(),
    )


def dedupe_key(row: CleanedRow) -> tuple:
    """Rows sharing this key are treated as duplicate transactions (e.g. a
    double POS submission): same date, same normalized description, same
    signed amount, same account."""
    return (row.txn_date, row.description_norm, row.amount, row.account)


def dedupe(rows: list[CleanedRow]) -> tuple[list[CleanedRow], list[CleanedRow]]:
    """Keep the first occurrence of each dedupe_key (lowest id), return
    (kept, dropped_as_duplicate) so the caller can audit what was removed."""
    seen: dict[tuple, CleanedRow] = {}
    dropped: list[CleanedRow] = []
    for row in sorted(rows, key=lambda r: r.id):
        key = dedupe_key(row)
        if key in seen:
            dropped.append(row)
        else:
            seen[key] = row
    return list(seen.values()), dropped

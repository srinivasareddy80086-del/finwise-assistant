"""
Phase 3 — Cleaning & Storage: read the raw messy CSV, clean/normalize/dedupe,
load into SQLite, and write an audit trail of everything that was rejected
or removed (nothing is silently dropped).

Also cross-checks the automated dedup logic against data/labels/ground_truth.csv
(which independently records which rows were injected as duplicates) purely
as a reporting step — the ground truth file is never used to make cleaning
decisions, only to score how well the *automated* dedup logic did, echoing
this project's "evaluate every component separately" principle even here.

Usage:
    .venv/bin/python scripts/build_database.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402
from finwise.cleaning import CleanedRow, RejectedRow, clean_row, dedupe  # noqa: E402

RAW_CSV = REPO_ROOT / "data" / "raw" / "transactions_raw.csv"
GROUND_TRUTH_CSV = REPO_ROOT / "data" / "labels" / "ground_truth.csv"
REJECTED_OUT = REPO_ROOT / "data" / "processed" / "rejected_rows.csv"
DUPLICATES_OUT = REPO_ROOT / "data" / "processed" / "duplicates_removed.csv"


def load_raw_rows() -> list[dict]:
    with RAW_CSV.open(newline="") as f:
        return list(csv.DictReader(f))


def write_rejected(rejected: list[RejectedRow]) -> None:
    REJECTED_OUT.parent.mkdir(parents=True, exist_ok=True)
    with REJECTED_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "reason", "raw_date", "raw_description", "raw_amount", "account"])
        for r in rejected:
            w.writerow([r.id, r.reason, r.raw_date, r.raw_description, r.raw_amount, r.account])


def write_duplicates(dropped: list[CleanedRow]) -> None:
    DUPLICATES_OUT.parent.mkdir(parents=True, exist_ok=True)
    with DUPLICATES_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "date", "description", "amount", "account"])
        for r in dropped:
            w.writerow([r.id, r.txn_date.isoformat(), r.description, r.amount, r.account])


def score_dedup_against_ground_truth(dropped_ids: set[int]) -> None:
    """Report-only: compare automated dedup output to the generator's known
    injected duplicates. Not used anywhere in the cleaning decision path."""
    if not GROUND_TRUTH_CSV.exists():
        return
    with GROUND_TRUTH_CSV.open(newline="") as f:
        rows = list(csv.DictReader(f))
    true_dup_ids = {int(r["id"]) for r in rows if r["is_duplicate_of"]}

    true_positives = dropped_ids & true_dup_ids
    false_positives = dropped_ids - true_dup_ids
    false_negatives = true_dup_ids - dropped_ids

    precision = len(true_positives) / len(dropped_ids) if dropped_ids else 1.0
    recall = len(true_positives) / len(true_dup_ids) if true_dup_ids else 1.0

    print("\n--- Dedup logic vs. known-injected duplicates (report only) ---")
    print(f"  Injected duplicates (ground truth): {len(true_dup_ids)}")
    print(f"  Flagged as duplicate by dedupe():   {len(dropped_ids)}")
    print(f"  Precision: {precision:.1%}  Recall: {recall:.1%}")
    if false_positives:
        print(f"  False positives (flagged but not injected): {sorted(false_positives)}")
    if false_negatives:
        print(f"  False negatives (injected but missed):      {sorted(false_negatives)}")


def main() -> None:
    raw_rows = load_raw_rows()

    cleaned: list[CleanedRow] = []
    rejected: list[RejectedRow] = []
    for row in raw_rows:
        result = clean_row(
            row_id=int(row["id"]),
            raw_date=row["date"],
            raw_description=row["description"],
            raw_amount=row["amount"],
            account=row["account"],
        )
        if isinstance(result, RejectedRow):
            rejected.append(result)
        else:
            cleaned.append(result)

    kept, dropped_dupes = dedupe(cleaned)

    write_rejected(rejected)
    write_duplicates(dropped_dupes)

    db.init_schema()
    with db.get_connection() as conn:
        db.insert_transactions(conn, kept)
        row_count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]

    print(f"Raw rows read:              {len(raw_rows)}")
    print(f"Rejected (unparseable):     {len(rejected)}  -> {REJECTED_OUT.relative_to(REPO_ROOT)}")
    reasons = {}
    for r in rejected:
        reasons[r.reason] = reasons.get(r.reason, 0) + 1
    for reason, count in sorted(reasons.items()):
        print(f"    - {reason}: {count}")
    print(f"Duplicates removed:         {len(dropped_dupes)}  -> {DUPLICATES_OUT.relative_to(REPO_ROOT)}")
    print(f"Loaded into transactions:   {row_count}  -> data/processed/finwise.db")

    score_dedup_against_ground_truth({r.id for r in dropped_dupes})


if __name__ == "__main__":
    main()

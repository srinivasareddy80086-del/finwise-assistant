"""
Phase 4 — build the frozen categorization validation subset.

Draws a stratified sample (~15/category) from data/labels/ground_truth.csv,
restricted to ids that survived cleaning (i.e. are actually in finwise.db),
and writes it to tests/fixtures/categorization_eval_set.csv.

This is run ONCE. Per docs/metrics.md's measurement rule ("validation labels
are frozen before tuning the component they evaluate"), if the fixture file
already exists this script refuses to overwrite it — regenerating it after
looking at model results would make the eval number meaningless.

Labeling-tradeoff note (also in docs/data_dictionary.md): because the source
data is itself synthetic, this "hand-labeled subset" is drawn from the
generator's own ground truth rather than independently labeled by a human.
"""

from __future__ import annotations

import csv
import random
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402

GROUND_TRUTH_CSV = REPO_ROOT / "data" / "labels" / "ground_truth.csv"
EVAL_SET_OUT = REPO_ROOT / "tests" / "fixtures" / "categorization_eval_set.csv"
SEED = 7
PER_CATEGORY = 15


def main() -> None:
    if EVAL_SET_OUT.exists():
        print(f"{EVAL_SET_OUT.relative_to(REPO_ROOT)} already exists — frozen, not regenerating.")
        return

    with db.get_connection() as conn:
        cleaned_ids = {row[0] for row in conn.execute("SELECT id FROM transactions")}
        id_to_description = {
            row[0]: row[1] for row in conn.execute("SELECT id, description FROM transactions")
        }

    with GROUND_TRUTH_CSV.open(newline="") as f:
        ground_truth = list(csv.DictReader(f))

    by_category: dict[str, list[dict]] = {}
    for row in ground_truth:
        rid = int(row["id"])
        if rid not in cleaned_ids:
            continue  # rejected or removed as a duplicate during Phase 3 cleaning
        by_category.setdefault(row["true_category"], []).append(row)

    rng = random.Random(SEED)
    sample: list[dict] = []
    for category, rows in sorted(by_category.items()):
        n = min(PER_CATEGORY, len(rows))
        sample.extend(rng.sample(rows, n))
    rng.shuffle(sample)

    EVAL_SET_OUT.parent.mkdir(parents=True, exist_ok=True)
    with EVAL_SET_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "description", "true_category"])
        for row in sample:
            rid = int(row["id"])
            w.writerow([rid, id_to_description[rid], row["true_category"]])

    print(f"Wrote {len(sample)} rows to {EVAL_SET_OUT.relative_to(REPO_ROOT)}")
    counts = {}
    for row in sample:
        counts[row["true_category"]] = counts.get(row["true_category"], 0) + 1
    for cat, n in sorted(counts.items()):
        print(f"  {cat}: {n}")


if __name__ == "__main__":
    main()

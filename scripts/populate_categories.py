"""
Phase 4 — populate the `category` column for every transaction in the store,
using the Claude categorizer (chosen as the production categorizer since it's
expected to outperform the rule-based baseline -- see docs/phase4_results.md
for the actual eval numbers this decision is based on).

Reuses the same on-disk cache as scripts/evaluate_categorizer.py, so any
description already categorized during evaluation (the eval set + OOD set)
is NOT re-sent to the API here -- only genuinely new descriptions cost a call.

Usage:
    .venv/bin/python scripts/populate_categories.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402
from finwise.categorizer.llm import categorize_descriptions  # noqa: E402

CACHE_PATH = REPO_ROOT / "tests" / "fixtures" / "claude_categorization_cache.json"


def main() -> None:
    with db.get_connection() as conn:
        rows = conn.execute(
            "SELECT id, description FROM transactions WHERE category IS NULL"
        ).fetchall()

        if not rows:
            print("All transactions already have a category. Nothing to do.")
            return

        print(f"Categorizing {len(rows)} transactions (cache-aware)...")
        descriptions = [r["description"] for r in rows]
        predictions = categorize_descriptions(descriptions, CACHE_PATH)

        conn.executemany(
            "UPDATE transactions SET category = ?, category_source = 'model' WHERE id = ?",
            [(predictions[r["description"]], r["id"]) for r in rows],
        )

        counts = conn.execute(
            "SELECT category, COUNT(*) FROM transactions GROUP BY category ORDER BY 2 DESC"
        ).fetchall()

    print(f"\nUpdated {len(rows)} rows. Category distribution in store:")
    for category, n in counts:
        print(f"  {category}: {n}")


if __name__ == "__main__":
    main()

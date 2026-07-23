"""
Phase 8 — build the frozen multi-turn conversation eval set: 10 scripted
conversations (24 total turns), expected values computed independently via
hand-written SQL against the DB (same pattern as Phase 5's
build_query_eval_fixtures.py), frozen before any resolver tuning.

Coverage, deliberately chosen to stress different resolution behaviors:
  1. Simple category-carryover follow-up ("what about February?")
  2. Year-over-year follow-up ("and in 2024?")
  3. "Compare that to X" synthesis (turns the 2nd turn into a comparison)
  4. Category swap, same timeframe carried over
  5. Count follow-up
  6. 3-turn chain ending in an implicit comparison ("which year was higher?")
  7. DELIBERATELY AMBIGUOUS: two categories discussed, then "what about last
     month?" -- nothing disambiguates which category, so this must be
     flagged ambiguous and ask for clarification, not guessed.
  8. An irrelevant/refused turn interspersed -- the resolver must skip past
     it to find the last RELEVANT topic, not get blocked by it.
  9. Aggregation-type change ("what about the average?") on the same
     category/timeframe.
  10. Reference resolved using the BOT'S PRIOR ANSWER content, not just the
      question ("the top one" -> whichever category the previous answer
      actually named as #1).

Run ONCE. Refuses to overwrite an existing frozen fixture.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402

OUT_PATH = REPO_ROOT / "tests" / "fixtures" / "conversation_eval_set.json"


def scalar(conn, category, start, end):
    row = conn.execute(
        "SELECT SUM(-amount) FROM transactions WHERE category=? AND amount<0 AND date BETWEEN ? AND ?",
        (category, start, end),
    ).fetchone()
    return round(row[0] or 0.0, 2)


def avg(conn, category, start, end):
    row = conn.execute(
        "SELECT AVG(-amount) FROM transactions WHERE category=? AND amount<0 AND date BETWEEN ? AND ?",
        (category, start, end),
    ).fetchone()
    return round(row[0] or 0.0, 2)


def count(conn, category, start, end):
    row = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE category=? AND date BETWEEN ? AND ?",
        (category, start, end),
    ).fetchone()
    return row[0]


def main() -> None:
    if OUT_PATH.exists():
        print(f"{OUT_PATH.relative_to(REPO_ROOT)} already exists — frozen, not regenerating.")
        return

    with db.get_connection() as conn:
        conversations = [
            {
                "id": 1, "name": "category-carryover",
                "turns": [
                    {"message": "How much did I spend on Groceries in January 2023?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Groceries", "2023-01-01", "2023-01-31")},
                    {"message": "What about February?",
                     "expected_resolution": "followup_resolved", "type": "scalar",
                     "expected_value": scalar(conn, "Groceries", "2023-02-01", "2023-02-28")},
                ],
            },
            {
                "id": 2, "name": "year-over-year-followup",
                "turns": [
                    {"message": "How much did I spend on Dining & Coffee in 2023?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Dining & Coffee", "2023-01-01", "2023-12-31")},
                    {"message": "And in 2024?",
                     "expected_resolution": "followup_resolved", "type": "scalar",
                     "expected_value": scalar(conn, "Dining & Coffee", "2024-01-01", "2024-12-31")},
                ],
            },
            {
                "id": 3, "name": "compare-that-synthesis",
                "turns": [
                    {"message": "What was my total Travel spend in 2024?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Travel", "2024-01-01", "2024-12-31")},
                    {"message": "How does that compare to 2023?",
                     "expected_resolution": "followup_resolved", "type": "rows",
                     "expected_value": [
                         ["2023", scalar(conn, "Travel", "2023-01-01", "2023-12-31")],
                         ["2024", scalar(conn, "Travel", "2024-01-01", "2024-12-31")],
                     ]},
                ],
            },
            {
                "id": 4, "name": "category-swap-same-timeframe",
                "turns": [
                    {"message": "How much did I spend on Shopping in November 2024?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Shopping", "2024-11-01", "2024-11-30")},
                    {"message": "What about Utilities?",
                     "expected_resolution": "followup_resolved", "type": "scalar",
                     "expected_value": scalar(conn, "Utilities", "2024-11-01", "2024-11-30")},
                ],
            },
            {
                "id": 5, "name": "count-followup",
                "turns": [
                    {"message": "How many transactions did I have in the Rent/Housing category in 2024?",
                     "expected_resolution": "standalone", "type": "count",
                     "expected_value": count(conn, "Rent/Housing", "2024-01-01", "2024-12-31")},
                    {"message": "And how many in 2023?",
                     "expected_resolution": "followup_resolved", "type": "count",
                     "expected_value": count(conn, "Rent/Housing", "2023-01-01", "2023-12-31")},
                ],
            },
            {
                "id": 6, "name": "three-turn-chain-comparison",
                "turns": [
                    {"message": "How much did I spend on Groceries in 2023?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Groceries", "2023-01-01", "2023-12-31")},
                    {"message": "What about 2024?",
                     "expected_resolution": "followup_resolved", "type": "scalar",
                     "expected_value": scalar(conn, "Groceries", "2024-01-01", "2024-12-31")},
                    {"message": "Which year was higher?",
                     "expected_resolution": "followup_resolved", "type": "rows",
                     "expected_value": [
                         ["2023", scalar(conn, "Groceries", "2023-01-01", "2023-12-31")],
                         ["2024", scalar(conn, "Groceries", "2024-01-01", "2024-12-31")],
                     ]},
                ],
            },
            {
                "id": 7, "name": "deliberately-ambiguous-category-reference",
                "turns": [
                    {"message": "How much did I spend on Groceries in January 2023?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Groceries", "2023-01-01", "2023-01-31")},
                    {"message": "How much did I spend on Dining & Coffee in January 2023?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Dining & Coffee", "2023-01-01", "2023-01-31")},
                    {"message": "What about last month?",
                     "expected_resolution": "ambiguous", "type": "ambiguous",
                     "expected_value": None},
                ],
            },
            {
                "id": 8, "name": "irrelevant-interspersed-turn",
                "turns": [
                    {"message": "How much did I spend on Groceries in January 2023?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Groceries", "2023-01-01", "2023-01-31")},
                    {"message": "Should I buy Tesla stock with my extra cash?",
                     "expected_resolution": "standalone", "type": "refusal",
                     "expected_value": None},
                    {"message": "What about February?",
                     "expected_resolution": "followup_resolved", "type": "scalar",
                     "expected_value": scalar(conn, "Groceries", "2023-02-01", "2023-02-28")},
                ],
            },
            {
                "id": 9, "name": "aggregation-type-change",
                "turns": [
                    {"message": "What was my total Health & Fitness spend in 2023?",
                     "expected_resolution": "standalone", "type": "scalar",
                     "expected_value": scalar(conn, "Health & Fitness", "2023-01-01", "2023-12-31")},
                    {"message": "And the average per transaction?",
                     "expected_resolution": "followup_resolved", "type": "scalar",
                     "expected_value": avg(conn, "Health & Fitness", "2023-01-01", "2023-12-31")},
                ],
            },
            {
                "id": 10, "name": "resolve-using-prior-answer-content",
                "turns": [
                    {"message": "What are my top 3 categories by total spend in 2024?",
                     "expected_resolution": "standalone", "type": "open",
                     "expected_value": None},  # open: exact top-3 not re-verified here, see Phase 5
                    {"message": "How much did I spend on the top one that year?",
                     "expected_resolution": "followup_resolved", "type": "scalar",
                     "expected_value": scalar(conn, "Rent/Housing", "2024-01-01", "2024-12-31")},
                ],
            },
        ]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(conversations, indent=2))

    n_turns = sum(len(c["turns"]) for c in conversations)
    n_scored = sum(
        1 for c in conversations for t in c["turns"] if t["type"] not in ("refusal", "open")
    )
    print(f"Wrote {len(conversations)} conversations ({n_turns} turns, {n_scored} scored) "
          f"to {OUT_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

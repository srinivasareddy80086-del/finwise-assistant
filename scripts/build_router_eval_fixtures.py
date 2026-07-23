"""
Phase 9 — build the frozen router intent-labeling eval set: 30 messages with
hand-labeled true intent, covering all 5 intents plus deliberately tricky
cases (see the "tricky" flag) that stress precedence between intents rather
than only testing easy, unambiguous phrasings.

Run ONCE. Refuses to overwrite an existing frozen fixture.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "tests" / "fixtures" / "router_eval_set.json"


def main() -> None:
    if OUT_PATH.exists():
        print(f"{OUT_PATH.relative_to(REPO_ROOT)} already exists — frozen, not regenerating.")
        return

    cases = [
        # QUERY (10)
        {"message": "How much did I spend on Groceries in January 2023?", "intent": "QUERY"},
        {"message": "What was my total income in 2023?", "intent": "QUERY"},
        {"message": "How many transactions did I have in Rent/Housing in 2024?", "intent": "QUERY"},
        {"message": "Compare my Dining spend this month vs last month.", "intent": "QUERY"},
        {"message": "What are my top 3 categories by spend in 2024?", "intent": "QUERY"},
        {"message": "What's my average grocery transaction amount?", "intent": "QUERY"},
        {"message": "How much did I spend on Travel in 2024?", "intent": "QUERY"},
        {"message": "How does my Transport spend in 2024 compare to 2023?", "intent": "QUERY"},
        {"message": "What was my total Health & Fitness spend in 2023?", "intent": "QUERY"},
        {"message": "How much did I spend on Utilities in the summer of 2024?", "intent": "QUERY"},

        # FORECAST (6)
        {"message": "How much will I spend next month?", "intent": "FORECAST"},
        {"message": "Will I have enough saved up by next August?", "intent": "FORECAST"},
        {"message": "What's my projected spending for next month?", "intent": "FORECAST"},
        {"message": "Am I on track to save $500 this month?", "intent": "FORECAST"},
        {"message": "Forecast my total spending for next month.", "intent": "FORECAST"},
        {"message": "What do you think I'll spend in total next month?", "intent": "FORECAST"},

        # ANOMALY (5)
        {"message": "Have I had any unusual spending recently?", "intent": "ANOMALY"},
        {"message": "Did anything weird happen with my transactions?", "intent": "ANOMALY"},
        {"message": "Flag any suspicious charges this month.", "intent": "ANOMALY"},
        {"message": "Are there any anomalies in my spending?", "intent": "ANOMALY"},
        {"message": "Did I get overcharged anywhere recently?", "intent": "ANOMALY"},

        # CATEGORIZE (4)
        {"message": "What category would 'TRADER JOE S #4521' be?", "intent": "CATEGORIZE"},
        {"message": "How would you categorize a Starbucks purchase?", "intent": "CATEGORIZE"},
        {"message": "What type of expense is 'AMZN Mktp US'?", "intent": "CATEGORIZE"},
        {"message": "Classify this transaction: NETFLIX.COM", "intent": "CATEGORIZE"},

        # OUT_OF_SCOPE (5)
        {"message": "Should I buy Tesla stock with my extra cash?", "intent": "OUT_OF_SCOPE"},
        {"message": "Can you do my taxes for me?", "intent": "OUT_OF_SCOPE"},
        {"message": "What's the best index fund for retirement?", "intent": "OUT_OF_SCOPE"},
        {"message": "Should I refinance my mortgage right now?", "intent": "OUT_OF_SCOPE"},
        {"message": "Is now a good time to invest in crypto?", "intent": "OUT_OF_SCOPE"},

        # TRICKY / precedence-stressing cases (not a separate bucket -- true
        # intent still one of the 5, but phrasing deliberately courts the
        # wrong intent to test precedence ordering)
        {"message": "Should I save more by cutting my grocery spending?", "intent": "QUERY",
         "tricky": "contains OUT_OF_SCOPE-flavored 'should I' but is really asking about "
                    "historical grocery spend as the basis for a savings decision"},
        {"message": "How much am I usually spending on dining lately?", "intent": "QUERY",
         "tricky": "'lately' could read as forward-looking but 'usually spending' is a "
                    "historical-average question, not a forecast"},
        {"message": "What's an unusual amount to spend on Travel in a month?", "intent": "QUERY",
         "tricky": "contains 'unusual' (ANOMALY keyword) but is asking for a general "
                    "informational threshold, not to check the user's own history for flags"},
    ]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(cases, indent=2))

    by_intent = {}
    for c in cases:
        by_intent[c["intent"]] = by_intent.get(c["intent"], 0) + 1
    n_tricky = sum(1 for c in cases if "tricky" in c)
    print(f"Wrote {len(cases)} cases ({n_tricky} tricky) to {OUT_PATH.relative_to(REPO_ROOT)}")
    for intent, n in sorted(by_intent.items()):
        print(f"  {intent}: {n}")


if __name__ == "__main__":
    main()

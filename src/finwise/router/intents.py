"""Phase 9 — the fixed intent taxonomy every router (rule-based or LLM) classifies into."""

from __future__ import annotations

INTENTS = ["QUERY", "FORECAST", "ANOMALY", "CATEGORIZE", "OUT_OF_SCOPE"]

INTENT_DESCRIPTIONS = {
    "QUERY": "A question about historical transaction data -- spend/income totals, "
             "counts, comparisons, averages, over some past or current time period.",
    "FORECAST": "A question about FUTURE spending/income/savings -- projections, "
                "\"will I have enough\", \"how much will I spend next month\", being "
                "\"on track\" for a goal.",
    "ANOMALY": "A question asking whether anything unusual, suspicious, or "
               "out-of-pattern happened in the transaction history.",
    "CATEGORIZE": "A request to classify a specific merchant/transaction description "
                  "into a spending category.",
    "OUT_OF_SCOPE": "Investment advice, tax advice, or anything else not answerable "
                    "from the user's own transaction history.",
}

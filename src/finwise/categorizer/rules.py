"""
Phase 4 — Rule-based categorizer: the "floor" baseline.

Plain keyword/substring matching against the normalized description
(src.finwise.cleaning.normalize_description output: upper-cased, punctuation
stripped). This is deliberately simple — its purpose is to establish a
measurable floor that the real model (Claude-based, see llm.py) has to beat,
and to make the real model's generalization advantage visible: this baseline
only recognizes merchants it has an explicit keyword for, so it will fail on
any merchant string outside this list (see tests/fixtures/ood_merchants.csv).

Keywords are ordinary domain knowledge about how these merchants' names
appear on statements — not derived from scripts/generate_synthetic_data.py's
template list (checked: there's overlap only because both independently
describe how real merchants actually print on statements).
"""

from __future__ import annotations

from finwise.categorizer.taxonomy import CATEGORY_NAMES

FALLBACK_CATEGORY = "Other"

# Order matters: first category with a matching keyword wins. More specific
# categories are checked before broader ones to reduce collisions (e.g.
# Health & Fitness's pharmacy keywords are checked before generic retail).
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Rent/Housing": ["PROPERTIES", "PROPERTY MGMT", "PROP MGMT", "LEASING"],
    "Income": ["PAYROLL", "DIRECT DEP"],
    "Investment": ["FIDELITY", "SCHWAB", "VANGUARD", "DIVIDEND", "BROKERAGE", "ETRADE"],
    "Subscriptions": ["NETFLIX", "SPOTIFY", "HULU", "ICLOUD", "APPLE COM BILL",
                       "DISNEY PLUS", "PATREON"],
    "Health & Fitness": ["FITNESS", "GYM", "CVS", "PHARM", "URGENT CARE", "WALGREENS"],
    "Travel": ["ALASKA AIR", "DELTA AIR", "SOUTHWEST", "UNITED AIR", "MARRIOTT",
               "HILTON", "AIRBNB", "HOTEL"],
    "Groceries": ["TRADER JOE", "WHOLE FOODS", "WHOLEFDS", "SAFEWAY", "KROGER",
                  "ALBERTSONS", "QFC"],
    "Dining & Coffee": ["STARBUCKS", "CHIPOTLE", "DOORDASH", "GRUBHUB", "UBER EATS",
                        "MCDONALD", "CHICK FIL A", "PANERA", "DINER", "CAFE",
                        "RESTAURANT", "PIZZA"],
    "Transport": ["UBER", "LYFT", "SHELL", "CHEVRON", "EXXON", "ORCA",
                  "METRO TRANSIT", "PARKING"],
    "Utilities": ["CITY LIGHT", "COMCAST", "XFINITY", "PUBLIC UTIL", "WATER SEWER",
                  "ELECTRIC", "GAS COMPANY"],
    "Entertainment": ["AMC", "STEAM", "TICKETMASTER", "CINEMA", "REGAL"],
    "Shopping": ["AMZN", "AMAZON", "TARGET", "BEST BUY", "WALMART", "MACY"],
}

assert set(CATEGORY_KEYWORDS) <= set(CATEGORY_NAMES), "keyword table references an unknown category"


def categorize_rule_based(description_norm: str) -> str:
    """Return the first matching category, or 'Other' if no keyword matches."""
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(kw in description_norm for kw in keywords):
            return category
    return FALLBACK_CATEGORY

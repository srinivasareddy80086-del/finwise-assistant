"""
Fixed category taxonomy shared by every categorizer implementation (rule-based
and Claude-based) and, later, the NL-to-Query engine's category filters.

Kept as a single source of truth so the rule-based keyword table, the Claude
system prompt, and the SQL validator's allow-listed category values can never
drift out of sync with each other.
"""

from __future__ import annotations

# category -> one-line description, used verbatim in the Claude system prompt.
CATEGORIES: dict[str, str] = {
    "Groceries": "Supermarkets and grocery stores (produce, packaged food for home)",
    "Dining & Coffee": "Restaurants, cafes, coffee shops, food delivery apps",
    "Transport": "Rideshare, fuel, public transit, parking",
    "Utilities": "Electricity, gas, water/sewer, cable/internet service",
    "Rent/Housing": "Rent or mortgage payments to a landlord or property manager",
    "Shopping": "General retail: electronics, clothing, home goods, online marketplaces",
    "Entertainment": "Movies, streaming/gaming purchases, concerts, events",
    "Health & Fitness": "Pharmacy, gym memberships, urgent care, medical",
    "Travel": "Flights, hotels, short-term lodging (Airbnb)",
    "Subscriptions": "Recurring small digital subscriptions (streaming, cloud storage)",
    "Income": "Payroll / salary deposits",
    "Investment": "Brokerage transfers, contributions, dividend payouts",
    "Other": "Cash withdrawals, peer-to-peer payments, fees, checks, anything that "
             "doesn't clearly fit another category",
}

CATEGORY_NAMES: list[str] = list(CATEGORIES.keys())

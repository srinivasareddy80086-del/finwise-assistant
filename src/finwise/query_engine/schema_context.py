"""
Builds the schema description fed to the Claude system prompt, pulled from
the same sources of truth the validator and categorizer already use so the
translator can never drift out of sync with what's actually queryable
(src.finwise.db.ALLOWED_COLUMNS, src.finwise.categorizer.taxonomy.CATEGORY_NAMES).

AS_OF_DATE is a deliberate design choice, not derived from wall-clock time:
the synthetic dataset ends 2024-12-31, but the real "today" is long after
that, so anchoring relative-date questions ("this month", "last month") to
actual wall-clock time would make every "this month" query resolve to an
empty range. Pinning to two weeks before the data ends gives both "this
month" (partial: Dec 1-15) and "last month" (full: November) real,
comparable data -- the more realistic scenario for a budgeting app a user is
actually using while transactions are still coming in.
"""

from __future__ import annotations

from finwise.categorizer.taxonomy import CATEGORY_NAMES

AS_OF_DATE = "2024-12-15"

SCHEMA_DESCRIPTION = """\
Table: transactions (the ONLY table available)

Columns:
- id (INTEGER): transaction id
- date (TEXT, ISO 8601 YYYY-MM-DD): transaction date
- description (TEXT): cleaned raw merchant description (varies per transaction
  even for the same merchant, e.g. differing store numbers -- do NOT treat
  `description` as a stable merchant identity column)
- amount (REAL): SIGNED. Negative = money out (an expense/purchase).
  Positive = money in (income/deposit/dividend). "How much did I spend" means
  the sum of the absolute value of NEGATIVE amounts, i.e. SUM(-amount) WHERE
  amount < 0 for that filter, NOT SUM(amount) (which would net income
  against expenses).
- account (TEXT): one of 'checking_4471', 'credit_card_8823'
- category (TEXT): one of: {categories}

Today's date, for resolving relative time expressions ("this month", "last
month", "this year", "last 30 days"), is {as_of}. "This month" means the 1st
of the current calendar month through {as_of} (a partial month, NOT the full
month -- {as_of} is not the last day of the month). "Last month" means the
full previous calendar month.
""".format(categories=", ".join(f"'{c}'" for c in CATEGORY_NAMES), as_of=AS_OF_DATE)

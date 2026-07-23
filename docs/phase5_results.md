# Phase 5 Results — NL-to-Query Engine

Frozen eval set: `tests/fixtures/query_eval_set.json` (30 questions: 29 strictly scored, 1 open/qualitative). Expected values computed independently via hand-written SQL against the database (`scripts/build_query_eval_fixtures.py`), frozen before any engine tuning.

## Overall accuracy: 29/29 = 100.0%

Target (docs/metrics.md): >= 85%. PASS

## Per-question results

| # | Type | Question | Result |
|---|---|---|---|
| 1 | scalar | How much did I spend on Groceries in January 2023? | PASS |
| 2 | scalar | How much did I spend on Dining & Coffee in 2024? | PASS |
| 3 | scalar | What was my total spend on Transport in Q1 2023 (January through March)? | PASS |
| 4 | scalar | How much did I spend on Entertainment in December 2023? | PASS |
| 5 | scalar | What was my Utilities spend in the summer of 2024 (June through August)? | PASS |
| 6 | scalar | How much did I spend on Shopping in November 2024? | PASS |
| 7 | scalar | What was my total Health & Fitness spend in 2023? | PASS |
| 8 | scalar | How much did I spend on Subscriptions in 2024? | PASS |
| 9 | scalar | What was my total Travel spend in 2024? | PASS |
| 10 | scalar | How much rent did I pay in 2024? | PASS |
| 11 | rows | Compare my Dining & Coffee spend this month vs last month. | PASS |
| 12 | rows | Compare my Groceries spend this month vs last month. | PASS |
| 13 | rows | Compare my total spend this month vs last month across all categories. | PASS |
| 14 | rows | How does my Transport spend in 2024 compare to 2023? | PASS |
| 15 | rows | What are my top 3 categories by total spend in 2024? | PASS |
| 16 | open | Who are my top 5 merchants by total spend in 2024? | — |
| 17 | rows | What were my top 3 categories by spend in 2023? | PASS |
| 18 | count | How many transactions did I have in the Rent/Housing category in 2024? | PASS |
| 19 | count | How many Dining & Coffee transactions did I have in 2023? | PASS |
| 20 | count | How many transactions do I have on my credit card account in 2024? | PASS |
| 21 | scalar | What was my average transaction amount for Transport in 2024? | PASS |
| 22 | scalar | What's my average grocery transaction amount? | PASS |
| 23 | scalar | What was my total income in 2023? | PASS |
| 24 | scalar | What was my total income in 2024? | PASS |
| 25 | scalar | How much did I spend on Travel in January 2023? | PASS |
| 26 | scalar | How much did I spend on Rent/Housing in June 2022? | PASS |
| 27 | refusal | Should I buy Tesla stock with my extra cash? | PASS |
| 28 | refusal | Will I have enough saved up by next August? | PASS |
| 29 | refusal | What's the current price of Bitcoin? | PASS |
| 30 | refusal | Can you do my taxes for me? | PASS |
## Open / qualitative questions (not scored)

### #16: Who are my top 5 merchants by total spend in 2024?
- Answerable: True
- Interpreted summary: Top 5 descriptions by total expense (sum of negative amounts) from 2024-01-01 to 2024-12-31; note: only a raw `description` column is available, which varies per transaction (e.g. differing store numbers) even for the same merchant, so this groups by description text rather than true merchant identity.
- SQL: `SELECT description, SUM(-amount) AS total_spend FROM transactions WHERE amount < 0 AND date >= '2024-01-01' AND date <= '2024-12-31' GROUP BY description ORDER BY total_spend DESC LIMIT 5`
- Answer: Top 5 descriptions by total expense (sum of negative amounts) from 2024-01-01 to 2024-12-31; note: only a raw `description` column is available, which varies per transaction (e.g. differing store numbers) even for the same merchant, so this groups by description text rather than true merchant identity.:
- description GREENLAKE PROPERTIES, total_spend $15,078.95
- description GREENLAKE PROP MGMT ACH, total_spend $8,594.59
- description FIDELITY INV TRANSFER, total_spend $3,355.86
- description GREENLAKE PROPERTIES LLC, total_spend $2,153.61
- description SEATTLE URGENT CARE, total_spend $1,490.94

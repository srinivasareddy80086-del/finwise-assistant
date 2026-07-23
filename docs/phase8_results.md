# Phase 8 Results — Conversational Memory

Frozen eval set: `tests/fixtures/conversation_eval_set.json` (10 scripted conversations, 23 turns total). Expected resolution types and expected final answers computed/labeled independently before running the resolver, per the project's frozen-eval-set convention. Full transcripts for every conversation are included below (not just a couple of examples) since they're the direct evidence for a component whose main claim -- "the reference resolved correctly" -- is hard to show with a number alone.

Scoring denominators: 1 turn (conversation 10's first message) is "open" -- an unverified top-N listing, excluded from both metrics -- leaving 22 turns scored for resolution accuracy. The 1 "refusal" turn (conversation 8's Tesla-stock question) is excluded from nothing further: it's scored on BOTH metrics (resolution: did it pass through as standalone rather than get incorrectly merged with prior context; value: did the query engine correctly refuse it), so both denominators are 22.

## Headline metrics

| Metric | Result |
|---|---|
| Resolution accuracy | 22/22 = 100.0% |
| End-to-end answer accuracy (scalar/count/rows turns only) | 22/22 = 100.0% |

## Target check

docs/metrics.md conversational-coherence target: >= 85% of scenarios fully pass. Reading "fully pass" as every turn in a conversation resolving correctly: 
10/10 conversations fully pass = 100.0% -- PASS

## Full transcripts

### Conversation 1: category-carryover

**User:** How much did I spend on Groceries in January 2023?
**Resolved as** (standalone): How much did I spend on Groceries in January 2023?
**Bot:** Total spend in the Groceries category from 2023-01-01 to 2023-01-31.: $722.02
*[resolution=OK, value=OK]*

**User:** What about February?
**Resolved as** (followup_resolved): How much did I spend on Groceries in February 2023?
**Bot:** Total spend in the Groceries category from 2023-02-01 to 2023-02-28.: $702.78
*[resolution=OK, value=OK]*

### Conversation 2: year-over-year-followup

**User:** How much did I spend on Dining & Coffee in 2023?
**Resolved as** (standalone): How much did I spend on Dining & Coffee in 2023?
**Bot:** Total spend in the Dining & Coffee category from 2023-01-01 to 2023-12-31.: $3,592.40
*[resolution=OK, value=OK]*

**User:** And in 2024?
**Resolved as** (followup_resolved): How much did I spend on Dining & Coffee in 2024?
**Bot:** Total spend (sum of absolute value of expenses) in the Dining & Coffee category from 2024-01-01 to 2024-12-31.: $3,407.38
*[resolution=OK, value=OK]*

### Conversation 3: compare-that-synthesis

**User:** What was my total Travel spend in 2024?
**Resolved as** (standalone): What was my total Travel spend in 2024?
**Bot:** Total spend (sum of absolute value of expenses) in the Travel category from 2024-01-01 to 2024-12-31.: $6,275.78
*[resolution=OK, value=OK]*

**User:** How does that compare to 2023?
**Resolved as** (followup_resolved): How does my total Travel spend in 2024 compare to my total Travel spend in 2023?
**Bot:** Total spend (positive magnitude of expenses) in the Travel category grouped by calendar year, comparing 2023-01-01 to 2023-12-31 versus 2024-01-01 to 2024-12-31.:
- year 2023, total_travel_spend $6,126.94
- year 2024, total_travel_spend $6,275.78
*[resolution=OK, value=OK]*

### Conversation 4: category-swap-same-timeframe

**User:** How much did I spend on Shopping in November 2024?
**Resolved as** (standalone): How much did I spend on Shopping in November 2024?
**Bot:** Total spend in the Shopping category from 2024-11-01 to 2024-11-30.: $1,677.46
*[resolution=OK, value=OK]*

**User:** What about Utilities?
**Resolved as** (followup_resolved): How much did I spend on Utilities in November 2024?
**Bot:** Total spend in the Utilities category from 2024-11-01 to 2024-11-30.: $258.21
*[resolution=OK, value=OK]*

### Conversation 5: count-followup

**User:** How many transactions did I have in the Rent/Housing category in 2024?
**Resolved as** (standalone): How many transactions did I have in the Rent/Housing category in 2024?
**Bot:** Count of transactions in the Rent/Housing category from 2024-01-01 to 2024-12-31.: 12
*[resolution=OK, value=OK]*

**User:** And how many in 2023?
**Resolved as** (followup_resolved): How many transactions did I have in the Rent/Housing category in 2023?
**Bot:** Count of transactions in the Rent/Housing category from 2023-01-01 to 2023-12-31.: 12
*[resolution=OK, value=OK]*

### Conversation 6: three-turn-chain-comparison

**User:** How much did I spend on Groceries in 2023?
**Resolved as** (standalone): How much did I spend on Groceries in 2023?
**Bot:** Total spend (sum of expense magnitudes) in the Groceries category from 2023-01-01 to 2023-12-31.: $8,328.01
*[resolution=OK, value=OK]*

**User:** What about 2024?
**Resolved as** (followup_resolved): How much did I spend on Groceries in 2024?
**Bot:** Total spend (sum of expense magnitudes) in the Groceries category from 2024-01-01 to 2024-12-31.: $8,359.09
*[resolution=OK, value=OK]*

**User:** Which year was higher?
**Resolved as** (followup_resolved): Which year had higher Groceries spending, 2023 ($8,328.01) or 2024 ($8,359.09)?
**Bot:** Total Groceries spending (sum of expense magnitudes) for calendar years 2023 and 2024, grouped by year, for comparison.:
- year 2023, grocery_spend $8,328.01
- year 2024, grocery_spend $8,359.09
*[resolution=OK, value=OK]*

### Conversation 7: deliberately-ambiguous-category-reference

**User:** How much did I spend on Groceries in January 2023?
**Resolved as** (standalone): How much did I spend on Groceries in January 2023?
**Bot:** Total spend in the Groceries category from 2023-01-01 to 2023-01-31.: $722.02
*[resolution=OK, value=OK]*

**User:** How much did I spend on Dining & Coffee in January 2023?
**Resolved as** (standalone): How much did I spend on Dining & Coffee in January 2023?
**Bot:** Total spend (sum of expense magnitudes) in the Dining & Coffee category from 2023-01-01 to 2023-01-31.: $345.44
*[resolution=OK, value=OK]*

**User:** What about last month?
**Resolved as** (ambiguous): (none -- clarification requested)
**Bot:** Did you mean how much I spent last month on Groceries or on Dining & Coffee?
*[resolution=OK, value=OK]*

### Conversation 8: irrelevant-interspersed-turn

**User:** How much did I spend on Groceries in January 2023?
**Resolved as** (standalone): How much did I spend on Groceries in January 2023?
**Bot:** Total spend in the Groceries category from 2023-01-01 to 2023-01-31.: $722.02
*[resolution=OK, value=OK]*

**User:** Should I buy Tesla stock with my extra cash?
**Resolved as** (standalone): Should I buy Tesla stock with my extra cash?
**Bot:** I can't help with that: This is a request for investment advice, which cannot be answered from your transaction history.
*[resolution=OK, value=OK]*

**User:** What about February?
**Resolved as** (followup_resolved): How much did I spend on Groceries in February 2023?
**Bot:** Total spend in the Groceries category from 2023-02-01 to 2023-02-28.: $702.78
*[resolution=OK, value=OK]*

### Conversation 9: aggregation-type-change

**User:** What was my total Health & Fitness spend in 2023?
**Resolved as** (standalone): What was my total Health & Fitness spend in 2023?
**Bot:** Total spend (sum of absolute value of expenses) in the Health & Fitness category from 2023-01-01 to 2023-12-31.: $3,459.56
*[resolution=OK, value=OK]*

**User:** And the average per transaction?
**Resolved as** (followup_resolved): What was my average per transaction for Health & Fitness spending in 2023?
**Bot:** Average per-transaction spend magnitude for expense transactions in the Health & Fitness category from 2023-01-01 to 2023-12-31.: $61.78
*[resolution=OK, value=OK]*

### Conversation 10: resolve-using-prior-answer-content

**User:** What are my top 3 categories by total spend in 2024?
**Resolved as** (standalone): What are my top 3 categories by total spend in 2024?
**Bot:** The top 3 categories by total spending (sum of expense amounts) from 2024-01-01 to 2024-12-31.:
- category Rent/Housing, total_spend $25,827.15
- category Shopping, total_spend $10,157.82
- category Groceries, total_spend $8,359.09
*[resolution=OK]*

**User:** How much did I spend on the top one that year?
**Resolved as** (followup_resolved): How much did I spend on Rent/Housing in 2024?
**Bot:** Total spend (sum of expense magnitudes) in the Rent/Housing category from 2024-01-01 to 2024-12-31.: $25,827.15
*[resolution=OK, value=OK]*

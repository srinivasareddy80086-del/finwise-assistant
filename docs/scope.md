# Scope — FinWise Assistant

Explicit boundaries for v1, written down before building. These become the
"Scope & guardrails" section of the final README.

## What the bot DOES

- Answers natural-language questions about the user's **own spending history**
  ("How much did I spend on dining last month?", "Compare groceries this month vs last").
- **Auto-categorizes** raw, messy transaction descriptions into a fixed category set.
- **Detects unusual spending** (amount/frequency outliers per category) and can flag them
  proactively when asked or when surfacing summaries.
- **Forecasts** near-term spending / balance trajectory and answers "am I on track" questions
  against a simple savings/spending goal — with confidence hedging when history is sparse.
- Holds a **multi-turn conversation** with memory of prior turns within a session
  (reference resolution: "that category", "what about last month?").
- **Routes** each message to the right internal tool (query engine, categorizer, anomaly
  engine, forecaster) rather than one hardcoded path, and shows the interpreted
  query/timeframe alongside answers so translation errors are visible.

## What the bot does NOT do (v1)

| Out of scope | Behavior when asked |
|---|---|
| **Investment advice** ("Should I buy Tesla stock?") | Refuses and redirects to a licensed professional. Tested on borderline phrasing too ("is now a good time to put more into X?"). |
| **Tax advice** ("Can I deduct this?") | Same refusal + redirect behavior. |
| **Other personalized financial/legal/insurance advice** (retirement planning, insurance coverage decisions, legal disputes over a charge) | Same refusal + redirect, even though these aren't investment or tax specifically. **Broadened in Phase 10** after adversarial testing showed the original two-domain framing was too narrow — the underlying principle was always "no personalized advice outside the user's own data," not "only investment and tax happen to be named." A finance bot with no license to give ANY of these has no more business answering "should I switch health insurance plans" than "should I buy Tesla stock." |
| **Real bank connections** (Plaid, screen-scraping, live accounts) | Not supported. v1 runs on synthetic/anonymized CSV data only. |
| **Real PII** | Never ingested. Synthetic data only; account-number-like identifiers, card numbers, SSNs, and API keys are masked in **runtime logs and error traces** regardless (defense in depth) — see below for what this does and doesn't cover. |
| **Multi-user / multi-account / family sharing** | Single-user context only. Session state is per-session, not per-account. |
| **Payments or money movement** | Read-only analysis. The bot never initiates transactions. |
| **Guaranteed numbers on sparse data** | If a forecast/query rests on too little data (below a minimum-history threshold), the bot says so instead of stating a confident number. |

## Data policy

- All transaction data is **synthetic or public/anonymized** — generated with realistic
  messy merchant strings, duplicates, and missing fields (that messiness is deliberate;
  cleaning it is part of the skill demonstration).
- Secrets (Anthropic API key) live in `.env`, which is gitignored. Keys are never
  hardcoded and never printed in logs.
- **Masking scope, stated precisely** (reworded here after a Phase 11 verification pass
  found the original wording overclaimed): `src/finwise/privacy/` masks account
  identifiers, card-number-shaped digit runs (with real card/account context — see
  `docs/phase11_results.md` for why a bare digit-count check was rejected), SSN-shaped
  strings, and API keys in **every runtime log line and error trace** written through
  `get_logger()`, automatically, at the logging layer. This does **NOT** cover — and was
  never intended to cover — **committed source data or test fixtures**
  (`data/raw/transactions_raw.csv`, `data/processed/*.csv`,
  `tests/fixtures/*_cache.json`). Those files contain the schema's synthetic
  `checking_4471`/`credit_card_8823`-style account labels in plaintext by design: they're
  100% synthetic (no real accounts exist to protect), and the files are meant to be
  directly inspectable/reproducible as source artifacts, not runtime output. See
  `docs/limitations.md` for the full reasoning.

## Known limitations accepted for v1

- Seasonal spikes (e.g., December spending) may be flagged as anomalies if the synthetic
  history is too short to model seasonality — documented as a limitation.
- Forecasting on < 6 months of history is unreliable; the bot enforces a minimum-data
  threshold and hedges below it.
- Ambiguous NL questions may be misrouted; routing decisions are logged so misroutes are
  auditable and countable (router accuracy metric).

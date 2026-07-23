# FinWise Assistant

A personal finance / budgeting assistant chatbot that sits on top of transaction data and
answers natural-language spending questions, auto-categorizes messy transactions, flags
anomalies, forecasts spending, and holds multi-turn conversations — with an orchestrator
deciding which internal tool handles each message.

> **Status: in development, built phase by phase.** This README will become the full
> case study (problem, architecture, tradeoffs, per-component results, transcripts,
> limitations) in Phase 14.

## Problem

Raw transaction data (bank exports, statements) is messy, uncategorized, and hard to
query. Budgeting apps show static dashboards but can't answer specific conversational
questions or proactively warn about problems. FinWise is a chatbot over that data that can.

- **Success metrics (defined up front):** [docs/metrics.md](docs/metrics.md)
- **Scope & guardrails (what it will and won't do):** [docs/scope.md](docs/scope.md)
- **Full build plan:** [docs/project_plan.md](docs/project_plan.md)

## Architecture (target)

```
CSV/export → Cleaning + Categorizer → SQLite store
                                         │
        ┌────────────────┬───────────────┼────────────────┐
        │ Anomaly Engine │ Forecast Engine│ NL-to-Query    │
        └────────────────┴───────┬───────┴────────────────┘
                                 │
                    Agent / Orchestrator (router)
                                 │
                    Conversation Manager (multi-turn memory)
                                 │
                    FastAPI /chat  +  simple UI
                                 │
                    Guardrails + safe logging (PII masking)
```

LLM: **Anthropic Claude** via the official `anthropic` Python SDK (NL-to-query translation,
response generation, categorization assistance).

## Project structure

```
finwise-assistant/
├── api/              # FastAPI service (Phase 12)
├── data/
│   ├── raw/          # synthetic source data (Phase 2)
│   └── processed/    # cleaned data + SQLite DB (Phase 3, generated)
├── docs/             # metrics, scope, plan, phase notes
├── scripts/          # one-off generation/ingestion scripts
├── src/finwise/      # library code (cleaning, categorizer, engines, router, ...)
└── tests/            # pytest suites + committed API fixtures
```

## Setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then put your ANTHROPIC_API_KEY in .env (gitignored)
```

## Running the API

**Locally:**

```bash
.venv/bin/python scripts/build_database.py       # one-time: build SQLite store
.venv/bin/python scripts/populate_categories.py  # one-time: warm categorization cache
.venv/bin/uvicorn api.main:app --reload
```

**With Docker** (builds the store from committed data + committed caches at
image-build time — no `ANTHROPIC_API_KEY` needed to build or to answer
already-cached questions; a key is only needed at runtime for genuinely new
questions):

```bash
docker compose up --build
```

Endpoints:

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"message": "How much did I spend on Groceries in January 2023?", "session_id": "demo-1"}'
```

`session_id` is an opaque client-chosen string; reusing it across requests
carries multi-turn conversation context (in-memory only, not persisted —
see [docs/scope.md](docs/scope.md)). Full latency/load-test results and
simulated-failure behavior: [docs/phase12_results.md](docs/phase12_results.md).

## Privacy

Synthetic data only — no real PII. API keys live in `.env` (gitignored, never logged).
Every log line passes through automatic PII masking
(`src/finwise/privacy/`) — account identifiers, card-number-shaped digit
runs, SSN-shaped strings, and API keys are all redacted before reaching
`logs/finwise.log`, applied at the logging layer so no call site has to
remember to do it itself. Example: `account=credit_card_8823` is written to
the log as `account=credit_card_****`. See
[docs/scope.md](docs/scope.md) for the full policy and
[docs/phase11_results.md](docs/phase11_results.md) for the implementation,
a real before/after log example, and test evidence that secrets don't leak
into logs or error traces.

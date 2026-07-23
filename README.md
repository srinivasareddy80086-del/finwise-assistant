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

## Privacy

Synthetic data only — no real PII. API keys live in `.env` (gitignored, never logged).
Account-number-shaped strings are masked in logs and output as defense in depth.
See [docs/scope.md](docs/scope.md) for the full policy.

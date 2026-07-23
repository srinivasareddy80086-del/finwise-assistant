# FinWise Assistant — Technical Reference

This is the deep-dive companion to the [root README](../README.md), which is the
scannable case-study summary GitHub renders by default. Everything here is detail that
would clutter that page: phase-by-phase build history, design tradeoffs, full eval
breakdowns, dev setup, and implementation notes.

## Phase-by-phase build log

Built one phase at a time, in order; each phase's results were reported and approved
before the next began. Every results doc below states its frozen eval set, the target
defined *before* the phase was built, and the actual measured outcome — targets are
never adjusted retroactively to force a pass.

| Phase | What it built | Results |
|---|---|---|
| 1 | Problem definition, scope, success metrics — defined before any code | [`metrics.md`](metrics.md), [`scope.md`](scope.md) |
| 2 | Synthetic transaction data generation | [`data_dictionary.md`](data_dictionary.md) |
| 3 | Cleaning, dedup, SQLite storage | (folded into Phase 4/5 results — no dedicated doc) |
| 4 | Transaction categorization: Claude vs. rule-based baseline, in- and out-of-distribution | [`phase4_results.md`](phase4_results.md) |
| 5 | NL-to-SQL translation, schema-constrained + `sqlglot`-validated before execution | [`phase5_results.md`](phase5_results.md) |
| 6 | Anomaly detection: statistical (median/MAD) vs. IsolationForest, threshold calibration | [`phase6_results.md`](phase6_results.md) |
| 7 | Forecasting: SARIMA vs. naive, walk-forward validation, AIC order selection | [`phase7_results.md`](phase7_results.md) |
| 8 | Multi-turn conversational memory / reference resolution | [`phase8_results.md`](phase8_results.md) |
| 9 | Agent orchestration / intent routing, rule-based vs. LLM-based comparison | [`phase9_results.md`](phase9_results.md) |
| 10 | Guardrails: refusal handling, prompt-injection resistance | [`phase10_results.md`](phase10_results.md) |
| 11 | Privacy & security: PII masking at the logging layer | [`phase11_results.md`](phase11_results.md) |
| 12 | API & deployment: FastAPI, Docker, load testing, rate limiting | [`phase12_results.md`](phase12_results.md) |
| 13 | Evaluation & error analysis: consolidated metrics, weakest-component ranking, stability audit | [`phase13_results.md`](phase13_results.md) |
| 14 | Documentation (this page + the root README) | — |

Full original build plan (scope statements per phase, before any of it was built):
[`project_plan.md`](project_plan.md).

**Known gaps and deliberate scope boundaries, in one place:** [`limitations.md`](limitations.md).

## Design tradeoffs (stated explicitly, not silent choices)

A few decisions worth calling out because they were made deliberately, with a rejected
alternative and a reason — not defaults:

- **SQLite (stdlib `sqlite3`), not Postgres/SQLAlchemy.** `scope.md` commits to a
  single-user v1 with no concurrent-write requirement, so there's no benefit to the
  added complexity. An ORM would also sit between Claude's generated SQL and execution —
  either bypassed for that path anyway, or forcing generated SQL through ORM-mapped
  objects for no reason. See `src/finwise/db.py`'s module docstring for the full
  reasoning and what a Postgres migration would touch if this ever needed it.
- **Rule-based router in production, not the LLM-based one.** Both hit 97.0% accuracy on
  the labeled eval set (Phase 9) — statistically comparable for this coarse, 5-way,
  lexically-distinct classification — so the ~1000x latency gap and zero marginal API
  cost make the rule-based version the clear choice. The LLM-based router is kept in the
  codebase purely as the comparison point, not wired into the orchestrator.
- **SARIMA over Prophet or Holt-Winters.** Both alternatives were tried and rejected for
  concrete, tested reasons (Prophet: overkill dependency for a single 24-point monthly
  series; Holt-Winters: hard-requires two full seasonal cycles, which would make genuine
  walk-forward validation impossible with only 24 months of history). See
  `src/finwise/forecasting/model.py`'s module docstring.
- **PII masking at the logging layer, not per call site.** A `PIIMaskingFilter` +
  `PIIMaskingFormatter` on the shared logger means every log line is masked automatically
  — no call site has to remember to redact anything itself. The same "consistency lives
  in code, not per-call-site" principle was applied to guardrail decline responses
  (Phase 10's `build_decline_response()`).
- **Exact dependency and Docker base-image pinning**, added in the Phase 13 stability
  audit after tracing a real bug (a `sqlglot` FROM-clause key name that changed across
  versions) back to a loose `>=` constraint. Verified in a clean venv and a real
  `docker build`, not assumed correct from the existing dev environment.

## Full evaluation breakdown

[`phase13_results.md`](phase13_results.md) has the complete picture: a consolidated
metrics table across every component, a weakest-component ranking with reasoning, and a
categorized error breakdown (model/algorithm limitations, routing edge cases, real bugs
found and fixed during development, and accepted limitations) — not just the headline
numbers reproduced in the root README.

## Project structure

```
finwise-assistant/
├── api/              # FastAPI service (Phase 12)
├── data/
│   ├── raw/          # synthetic source data (Phase 2)
│   └── processed/    # cleaned data + SQLite DB (Phase 3, generated)
├── docs/              # metrics, scope, plan, phase-by-phase results, this file
├── scripts/           # one-off generation/ingestion/load-test scripts
├── src/finwise/       # library code (cleaning, categorizer, engines, router, privacy, ...)
└── tests/             # pytest suites (~200 tests) + committed API-response fixtures
```

## Dev setup

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # exact-pinned versions -- see requirements.txt's header comment
cp .env.example .env              # add your ANTHROPIC_API_KEY (gitignored, never logged)
```

**Run the API locally:**

```bash
.venv/bin/python scripts/build_database.py       # one-time: build SQLite store
.venv/bin/python scripts/populate_categories.py  # one-time: warm categorization cache
.venv/bin/uvicorn api.main:app --reload
```

**Run the API in Docker** (base image pinned to an exact digest; builds the store from
committed data + committed categorization cache at image-build time — no
`ANTHROPIC_API_KEY` needed to build or to answer already-cached questions; a key is only
needed at runtime for genuinely new questions):

```bash
docker compose up --build
```

**Run the test suite:**

```bash
.venv/bin/python -m pytest tests/ -q   # ~200 tests, all deterministic (cached/mocked API calls)
```

`session_id` on `/chat` is an opaque client-chosen string; reusing it across requests
carries multi-turn conversation context (in-memory only, not persisted — see
[`scope.md`](scope.md) and [`limitations.md`](limitations.md) for exactly what that means
on restart or if this were ever scaled to multiple workers).

## Privacy implementation

Synthetic data only — no real PII anywhere in this project. API keys live in `.env`
(gitignored, never logged). Every log line passes through automatic PII masking
(`src/finwise/privacy/`) — account identifiers, card-number-shaped digit runs,
SSN-shaped strings, and API keys are all redacted before reaching `logs/finwise.log`,
applied at the logging layer so no call site has to remember to do it itself. Example:
`account=credit_card_8823` is written to the log as `account=credit_card_****`.

See [`scope.md`](scope.md) for the full policy and [`phase11_results.md`](phase11_results.md)
for the implementation, a real before/after log example, two real bugs found and fixed
during adversarial self-testing, and the test evidence that secrets don't leak into logs
or error traces.

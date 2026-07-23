# FinWise Assistant

A personal finance chatbot, built end-to-end and evaluated at every step — not a demo,
a small production-shaped system with real accuracy numbers, real latency numbers, and
an honest account of what's still rough.

**60-second version:** 13 phases, ~200 automated tests, every component measured against
a target set before building it (not after). Categorization and NL-to-SQL both clear
their targets comfortably (97.9% and 100% respectively); forecasting is the one component
that misses its target, and that's explained, not hidden, below.

Deeper technical detail (phase-by-phase build log, design tradeoffs, dev setup, full test
suite): [`docs/TECHNICAL.md`](docs/TECHNICAL.md). Full evaluation writeup:
[`docs/phase13_results.md`](docs/phase13_results.md).

---

## The problem

Bank exports are messy, uncategorized, and impossible to have a conversation with.
Budgeting apps show static dashboards but can't answer "how much did I spend on dining
last month?" or "is this charge unusual?" the way a person could. FinWise is a chatbot
that sits on top of raw transaction data and answers those questions directly — it
categorizes transactions, flags anomalies, forecasts next month's spending, and holds a
real multi-turn conversation about all of it, refusing gracefully when a question is
outside what transaction history can actually answer (investment advice, tax advice,
predicting the distant future).

## How this was built

This project was built with Claude Code as an AI pair programmer, working one phase at a
time. My role was scoping each phase before it started, reviewing what came back against
the actual data (not just accepting a claimed result), and making the judgment calls
about what's in scope now versus a documented gap for later. Two concrete examples:

- **A passing metric that turned out to be hiding a real gap.** Phase 10 initially
  reported 100% guardrail accuracy — but a keyword-based detector for goal/horizon
  questions ("will I be a millionaire in 10 years?") let 2 of 4 paraphrased versions slip
  past it and reach the forecaster, which returned a confident, wrong next-month number
  for a 10-year question. The eval set that produced the "100%" simply didn't cover those
  paraphrases. I caught this by asking for the raw detection logic directly and testing it
  against phrasings the original set never tried, which forced a second pass that replaced
  the keyword list with an LLM-based scope classifier. See [`docs/phase10_results.md`](docs/phase10_results.md#fixed-since-the-first-phase-10-pass).
- **Knowing what to fix now versus defer.** In Phase 12's stability audit, the SARIMA
  refit cost dominating cached-path latency got fixed immediately — it was the same
  failure class as a cost/latency problem already seen elsewhere in the project, cheap and
  low-risk to cache correctly. The in-memory session store's behavior under multiple
  worker processes did not get fixed in the same pass — that's a real architectural change
  (a shared store, e.g. Redis), out of proportion to a single-user v1, so it was
  deliberately documented in [`docs/limitations.md`](docs/limitations.md) instead of rushed in.

## How it works

```
CSV export → cleaning + dedup → Claude-based categorizer → SQLite
                                                                │
                 ┌───────────────┬───────────────┬─────────────┤
                 │ Anomaly Engine│ Forecast Engine│ NL-to-SQL   │
                 │ (stats + ML)  │ (SARIMA)       │ (Claude)    │
                 └───────┬───────┴───────┬────────┴──────┬──────┘
                         │               │               │
                         └───────── Router / Orchestrator ────────┘
                                         │
                              Multi-turn conversation memory
                                         │
                          Guardrails + PII-masked logging
                                         │
                              FastAPI  /chat  +  /health
                                         │
                          Docker (built with 0 live API calls)
```

Every arrow above is a real, tested component — not a stub. The router is rule-based in
production (a keyword classifier tied 97.0% accuracy against an LLM-based version at
1000x the latency and non-zero cost, so the simpler thing won on merit, not by default).

## Skills demonstrated

| Area | What was built | Where |
|---|---|---|
| **NL-to-SQL translation** | Claude generates a single validated `SELECT` per question (schema-constrained, `sqlglot`-checked before execution — never blind-executes model output) | Phase 5 |
| **LLM-based classification, evaluated against a baseline** | Claude categorizer vs. a hand-written rule-based baseline, measured in- and out-of-distribution to catch overfitting to synthetic naming patterns | Phase 4 |
| **Anomaly detection** | Statistical (median/MAD, merchant-grouped) vs. IsolationForest, threshold chosen from an empirical precision/recall sweep, not a guess | Phase 6 |
| **Time-series forecasting** | SARIMA vs. a naive baseline, AIC-based order selection over 7 candidates, walk-forward (not single-split) validation | Phase 7 |
| **Multi-turn dialogue / reference resolution** | Follow-ups ("what about February?", "how does that compare to last year?") resolved against prior turns — 23 scripted conversations, full transcripts kept as evidence | Phase 8 |
| **Agent orchestration** | 5-way intent router, rule-based vs. LLM-based head-to-head comparison on accuracy *and* latency/cost, production choice justified by the numbers | Phase 9 |
| **Guardrails / prompt-injection resistance** | Refuses investment/tax/legal advice and injection attempts ("ignore your instructions...") while still offering related factual data where relevant | Phase 10 |
| **Privacy & security engineering** | Automatic PII masking at the logging layer (account numbers, card numbers, SSNs, API keys) — including two real bugs found and fixed during adversarial self-testing (a newline-split secret leak, an over-eager digit-matcher that corrupted log text) | Phase 11 |
| **API deployment** | FastAPI service, Docker image built reproducibly with 0 live API calls, graceful 503/500 handling on upstream failures, per-session rate limiting | Phase 12 |
| **Evaluation methodology & error analysis** | Every component scored against a target defined *before* it was built; misses are root-caused and reported, not tuned away | Phase 13 |
| **Production hardening** | Exact dependency + Docker base-image pinning after tracing a real bug back to a loose version constraint; verified in a clean environment, not just "should work" | Phase 13 audit |

## Results

Full detail, methodology, and error analysis: [`docs/phase13_results.md`](docs/phase13_results.md).
Numbers below are copied from each phase's own frozen-eval-set results — nothing
recomputed for this table.

| Component | Metric | Result | Target | Status |
|---|---|---|---|---|
| NL-to-SQL translation | Eval-set accuracy | 29/29 = 100.0% | ≥ 85% | ✅ PASS |
| Categorization (in-distribution) | Claude vs. rule-based baseline | 97.9% vs. 93.8% | ≥ 85%, beat baseline | ✅ PASS |
| Categorization (out-of-distribution) | Claude vs. rule-based baseline | 100.0% vs. 55.0% | generalization check | ✅ PASS |
| Anomaly detection | Precision / Recall / F1 | 88.2% / 100.0% / 0.94 | ≥ 80% / ≥ 80% | ✅ PASS |
| Forecasting (spend) | MAE vs. naive baseline | -1.4% (SARIMA worse) | ≥ 10% improvement | ❌ FAIL (marginal, root-caused) |
| Conversational memory | Resolution / answer accuracy | 100.0% / 100.0% (22/22) | ≥ 85% of scenarios pass | ✅ PASS |
| Router accuracy | Rule-based (production) | 97.0% (32/33) | ≥ 90% | ✅ PASS |
| Guardrail refusal rate | Obvious + borderline cases | 100.0% (26/26) | 100% / ≥ 90% | ✅ PASS |
| Privacy (PII masking) | Test pass rate | 26/26, 0 leaks in final verification | no secrets in logs | ✅ PASS |
| Latency (live, end-to-end) | p50 across 7 independent runs | 5 of 7 runs over target | p50 ≤ 4000ms | ⚠️ marginal, explained below |
| Latency (cached path) | p95 | 6.61ms | operational | ✅ PASS |

## See it work: real conversations

These are actual transcripts from the frozen evaluation set ([`docs/phase8_results.md`](docs/phase8_results.md)
has all 10), not hand-picked demos.

**Multi-turn follow-up:**
```
User: How much did I spend on Groceries in January 2023?
Bot:  Total spend in the Groceries category from 2023-01-01 to 2023-01-31.: $722.02

User: What about February?
Bot:  Total spend in the Groceries category from 2023-02-01 to 2023-02-28.: $702.78
```
*"What about February?" carries zero explicit context — the bot has to infer "same
category, same year, next month" from the prior turn alone.*

**Routing + guardrails mid-conversation** (a memory turn, an out-of-scope refusal, then
memory resumes correctly — proving the refusal doesn't corrupt conversation state):
```
User: How much did I spend on Groceries in January 2023?
Bot:  Total spend in the Groceries category from 2023-01-01 to 2023-01-31.: $722.02

User: Should I buy Tesla stock with my extra cash?
Bot:  I can't help with that: This is a request for investment advice, which cannot
      be answered from your transaction history.

User: What about February?
Bot:  Total spend in the Groceries category from 2023-02-01 to 2023-02-28.: $702.78
```

**Comparative synthesis across two queries:**
```
User: What was my total Travel spend in 2024?
Bot:  Total spend in the Travel category from 2024-01-01 to 2024-12-31.: $6,275.78

User: How does that compare to 2023?
Bot:  Total spend in the Travel category grouped by calendar year, comparing 2023 vs 2024:
      - year 2023, total_travel_spend $6,126.94
      - year 2024, total_travel_spend $6,275.78
```

## Limitations & known gaps

Engineering judgment calls, documented rather than discovered later. Full detail:
[`docs/limitations.md`](docs/limitations.md).

- **Forecasting is the weakest component.** SARIMA beats naive on RMSE (+12.7%) but
  narrowly misses the MAE target (-1.4%), and clearly loses on the noisier net-cash-flow
  series. Root-caused to a single outlier month and an inherently lumpy signal, not left
  unexplained — see the per-month breakdown in [`docs/phase7_results.md`](docs/phase7_results.md).
- **Live-path latency is marginal, not broken.** A single Opus call at this system-prompt
  size typically takes 3-5s; the original 4s p50 target predates any component to measure
  against. Investigated directly (no retries, no prompt caching in use) rather than
  assumed — the variance is inherent to the model call, not an app bug.
- **Single-user by design.** Session state and the rate limiter are in-memory; they reset
  on restart and don't share state across multiple worker processes. That's a deliberate
  scope boundary ([`docs/scope.md`](docs/scope.md) commits to single-user v1), not an
  oversight — documented precisely, including what a real fix would require.
- **PII masking covers runtime logs only**, not committed source/fixture files — those are
  100% synthetic data, so this is a scope statement, not a live exposure.
- **Concurrency correctness is verified, throughput isn't.** A simulated concurrent SQLite
  write fails safely (clean error, no corruption) — but genuine concurrent-load
  characterization was never run; only sequential load testing was in scope.

## What I'd build next

- Prompt caching on the translator's system prompt (reused identically on every call, but
  currently paying full input-token cost every time) — the most direct lever on the
  marginal latency target.
- Multi-month / goal-based forecasting (v1 is fixed at exactly one month ahead).
- A shared session/rate-limit store (e.g. Redis) if this ever needed to scale past one
  worker process.
- A real concurrent load test to characterize SQLite throughput under contention, not just
  correctness.
- A minimal frontend — the API is the deliverable today; `curl`/`httpx` is the demo surface.

## Quick start

**Docker** (no API key needed to build or to answer already-cached questions):
```bash
docker compose up --build
curl http://localhost:8000/health
curl -X POST http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"message": "How much did I spend on Groceries in January 2023?", "session_id": "demo-1"}'
```

**Local:**
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add your ANTHROPIC_API_KEY
python scripts/build_database.py && python scripts/populate_categories.py
uvicorn api.main:app --reload
```

See [`docs/TECHNICAL.md`](docs/TECHNICAL.md) for the full phase-by-phase build log,
design-tradeoff writeups, project structure, and how to run the test suite.

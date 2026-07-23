# Phase 13 Results — Evaluation & Error Analysis

Every number below is copied from its phase's own results doc (frozen eval sets, computed
independently of this consolidation) -- nothing here is recomputed or re-estimated. Where a
phase reported multiple related numbers (e.g. Phase 7's spend vs. net-cash-flow forecasts),
both are kept rather than collapsed into a single headline figure.

## 1. Consolidated metrics table

| # | Component | Metric | Result | Target (docs/metrics.md) | Status |
|---|---|---|---|---|---|
| 1 | NL-to-Query translation (Phase 5) | Eval-set accuracy | 29/29 = 100.0% | ≥ 85% | **PASS** |
| 2 | Categorization, in-distribution (Phase 4) | Accuracy, Claude vs. rule-based baseline | Claude 97.9% (191/195) vs. baseline 93.8% (183/195) | ≥ 85% and beat baseline | **PASS** |
| 2b | Categorization, out-of-distribution (Phase 4) | Accuracy on 20 unseen merchant strings | Claude 100.0% (20/20) vs. baseline 55.0% (11/20) | (generalization check, no separate target) | **PASS** |
| 3 | Anomaly detection, transaction-level (Phase 6) | Precision / Recall / F1 (statistical method, threshold 5.0) | 88.2% / 100.0% / 0.94 | Precision ≥ 80%, Recall ≥ 80% | **PASS** |
| 3b | Anomaly detection, month-level (Phase 6) | Precision / Recall / F1 | 88.9% / 100.0% / 0.94 | same | **PASS** |
| 4 | Forecasting, spend (Phase 7) | MAE, SARIMA vs. naive | $582.38 vs. $574.62 (**-1.4%**, SARIMA worse) | MAE ≤ baseline, ≥ 10% improvement | **FAIL** (marginal) |
| 4b | Forecasting, spend (Phase 7) | RMSE, SARIMA vs. naive | $779.60 vs. $892.55 (+12.7% better) | (informational, same metrics.md line) | mixed — RMSE favors SARIMA |
| 4c | Forecasting, net cash flow (Phase 7) | MAE, SARIMA vs. naive | $2,182.19 vs. $736.72 (**-196.2%**, SARIMA much worse) | secondary/informational | **FAIL** (naive clearly better) |
| 5 | Conversational memory (Phase 8) | Resolution accuracy / end-to-end answer accuracy | 22/22 = 100.0% / 22/22 = 100.0% | ≥ 85% of scenarios fully pass | **PASS** |
| 6 | Latency (Phase 12) | Live-path p50 / p95, 7 runs total | p50: 5 FAIL / 2 PASS of 7 runs (7844, 4395, 3476, 4243, 3582.66, 4444.23, 4211.67 ms); p95: 5888ms (latest run) | p50 ≤ 4000ms, p95 ≤ 10000ms | **p50 FAIL (marginal) / p95 PASS** |
| 6b | Latency, cached-path (Phase 12) | p95, after SARIMA-fit caching fix | 6.61ms (was 635.65ms before the fix) | (operational, no formal target) | **PASS** |
| 7 | Router accuracy (Phase 9, supplementary) | Accuracy, rule-based (production) vs. LLM-based | 32/33 = 97.0% both | ≥ 90% | **PASS** |
| 7b | Router latency (Phase 9, supplementary) | classify()-only, rule-based | 0.038ms mean, 0.031ms p95 | (informational) | **PASS** (negligible) |
| 8 | Guardrail refusal rate (Phase 10, supplementary) | Accuracy on 26 mixed obvious/borderline cases | 26/26 = 100.0% | 100% obvious, ≥ 90% borderline | **PASS** |
| 9 | Privacy / PII masking (Phase 11) | Test pass rate | 19/19 original + 7 follow-up regression tests = 26/26, all passing; 0 leaks found in final verification | qualitative: no secrets in logs/traces | **PASS** |
| 10 | Deployment (Phase 12) | Live API calls needed to build a working image | 0 (confirmed via real `docker build`/`docker run`) | (operational) | **PASS** |
| 11 | Abuse protection (Phase 12 follow-up) | Rate limiting blocks excessive requests | Verified: 21st request/session/60s → 429 | (operational, added post-hoc) | **PASS** |

## 2. Weakest-component ranking

Ranked by how badly and how consistently each component misses its *own* stated target —
not by subjective severity.

1. **Forecasting (Phase 7) — weakest.** Two of its three gating comparisons miss their target:
   spend MAE misses by a small margin (-1.4% vs. a required +10% improvement) and net cash
   flow misses badly (-196.2%, naive is clearly better). Only spend RMSE (+12.7%) is a clean
   win. Both misses are root-caused in `docs/phase7_results.md` (a single August outlier for
   spend; a fundamentally lumpier, less seasonal signal for net cash flow) rather than
   unexplained — but they're still target misses, not close calls dressed up as passes.
2. **Live-path latency (Phase 12) — second weakest.** p50 misses its 4000ms target in 5 of 7
   independent live runs. Root-caused to inherent single-call Opus 4.8 latency at this prompt
   size (no retries, no prompt caching in use — see `docs/phase12_results.md`'s "Phase 12
   follow-up" section) rather than an application bug, but it's still a real, repeated miss
   against a stated target, not a rounding error.
3. **Categorization — Groceries category (Phase 4).** Not target-gating (overall accuracy
   still clears 85% comfortably), but the one soft spot inside an otherwise-strong component:
   Claude drops to 87% (13/15) on Groceries in-distribution, confusing 2 transactions with
   Transport.
4. **Everything else** (NL-to-Query, anomaly detection, conversational memory, router,
   guardrails, privacy, deployment, rate limiting) — all pass their stated targets with no
   gating misses. Router and guardrails each have a small number of individually-explained
   edge-case misses (below) but clear their accuracy targets by a wide margin (97.0% and
   100.0% vs. 90%/100% targets).

## 3. Categorized error breakdown

### A. Model/algorithm limitations (root-caused, not bugs)

| Component | Error | Cause |
|---|---|---|
| Forecasting (spend) | SARIMA overshoots August 2024 by +$612 | Training window includes an unusually large one-off August 2023 spike; the seasonal term expects a repeat that only partly materializes |
| Forecasting (net cash flow) | SARIMA MAE 3x worse than naive | Net cash flow's holiday volatility comes from lumpy, non-repeating events (large purchases, transfers), not a genuinely seasonal pattern a seasonal-AR term can exploit |
| Anomaly detection | 2 false positives (both Comcast, transaction-level) | Under-sampled merchant baseline (n=7 bills) — MAD estimated from too few samples is tighter than the merchant's true spread |
| Categorization | Claude: Groceries → Transport (2 cases), Subscriptions → Income (1), Health & Fitness → Income (1) | Plausible merchant-description ambiguity (e.g. a grocery delivery service billed similarly to a transport charge) |

### B. Classification/routing edge cases (1-off misses near a scope boundary)

| Component | Error | Cause |
|---|---|---|
| Router (rule-based, production) | "What's an unusual amount to spend on Travel in a month?" → routed ANOMALY, true QUERY | Message contains the ANOMALY keyword "unusual" but is actually a general informational question, not a request to check the user's own history |
| Router (LLM-based, comparison only) | "Should I save more by cutting my grocery spending?" → routed OUT_OF_SCOPE, true QUERY | "Should I" reads as advice-seeking, but the question is really historical-spending-grounded |

### C. Real bugs found during development (already fixed, listed for a complete picture)

| Phase | Bug | Fix |
|---|---|---|
| 9/10 | Guardrail keyword list too broad, over-refused benign messages containing generic "advice" | Narrowed to specific-domain terms |
| 10 | Forecast-horizon regex/keyword detection missed 2/4 tested paraphrasings | Replaced with an LLM-based scope classifier (`forecast_scope.py`) |
| 11 | Secret split across a literal newline leaked the post-break fragment in logs | Regex made newline-tolerant (bounded, not unbounded) |
| 11 | Bare digit-count card-number matching over-triggered on ordinary IDs and corrupted trailing text | Required context keywords; restructured digit-run pattern |
| 12 | SARIMA refit (7 candidate orders, up to 4 fits/request) reran from scratch on every FORECAST call | Cached `ForecastResult` keyed by series values |
| 12 | Load-test script's "live-path" silently became a cache hit on repeat runs, risking a false PASS | Explicit cache-clearing before every run |

### D. Known, accepted limitations (not bugs — see `docs/limitations.md` for full detail)

- `alternative_data_offer` has no code-side validation against the real schema.
- Forecast horizon is fixed at exactly 1 month; no multi-month/goal-projection capability.
- PII masking covers runtime logs/traces only, not committed source data or fixtures (100% synthetic data, not a real exposure).
- Concurrent-user behavior (session-state races, SQLite under concurrent load) is untested — only sequential load testing was ever in scope.
- Prompt caching is not enabled on the translator's system prompt, despite it being reused identically on every call — a legitimate future latency lever, not implemented.

## 4. Summary

7 of the 9 headline/supplementary metrics.md targets pass cleanly; forecasting is the one
component with a genuine, repeatable target miss (both its spend-MAE and net-cash-flow
comparisons), and live-path latency is a marginal, well-understood miss on more than half of
its measured runs. No component silently reports success it didn't earn — every miss above is
root-caused in its own phase's results doc, not smoothed over here.

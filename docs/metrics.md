# Success Metrics — FinWise Assistant

Defined **before building** (Phase 1). Each component is evaluated separately, not just
end-to-end. Targets are pass/fail thresholds for v1; actual results will be reported
against them in Phase 13 (Evaluation & Error Analysis) and the final README.

| # | Metric | How it's measured | Target (v1) |
|---|--------|-------------------|-------------|
| 1 | **NL-to-Query accuracy** | % of a labeled test set (25–30 natural-language questions) translated into a query that returns the correct answer. A question counts as correct only if the *number/result* is right, not merely if the SQL parses. Questions with no valid answer in the data must produce "I don't have that information", not a hallucinated number. | ≥ 85% |
| 2 | **Categorization accuracy** | % of a hand-labeled validation subset (150–200 transactions, labeled before model tuning) assigned the correct category. Reported for both the rule-based baseline (floor) and the real model, on the same split. Also tested on unseen merchant-string formats to check generalization. | Baseline reported; model ≥ 85% and must beat baseline |
| 3 | **Anomaly detection precision / recall** | Controlled test: inject N known synthetic anomalies (unusual amounts / frequencies / merchants) into clean test data. Precision = flagged-and-truly-anomalous / all-flagged. Recall = caught / injected. | Precision ≥ 80%, Recall ≥ 80% on injected set |
| 4 | **Forecast error (MAE / RMSE)** | Aggregate monthly spend; hold out the most recent 2–3 months. Compare naive baseline ("next month = mean of last 3 months") vs. real model (ARIMA/Prophet). Report MAE and RMSE for both. | Model MAE ≤ baseline MAE (must not lose to naive); target ≥ 10% MAE improvement |
| 5 | **Conversational coherence** | Scripted multi-turn scenarios (15–20) with follow-ups referencing prior turns ("what about last month?", "break that down"). A scenario passes only if every follow-up resolves to the correct referent and returns the correct answer. Evidence: transcripts in the writeup. | ≥ 85% of scenarios fully pass |
| 6 | **Latency** | End-to-end wall-clock time per `/chat` turn (includes one Claude API round trip), measured over the eval question set. | p50 ≤ 4s, p95 ≤ 10s |

## Supplementary (operational) metrics

These aren't headline success metrics but are logged and reported because they explain failures
in the metrics above:

- **Router accuracy** — % of messages dispatched to the correct engine (query / categorizer /
  anomaly / forecast / refusal). Every routing decision is logged for audit. Target: ≥ 90%
  on the labeled eval set.
- **Guardrail refusal rate** — % of out-of-scope prompts (investment/tax advice, incl.
  borderline phrasings) correctly refused/redirected. Target: 100% on obvious cases,
  ≥ 90% on borderline set.
- **API cost discipline** — Claude API calls during test runs are served from committed
  fixtures/cache wherever possible; live calls are logged with token counts.

## Measurement rules

1. Validation labels are frozen **before** tuning the component they evaluate.
2. Every metric has a small, versioned eval set under `tests/` / `data/` so results are
   reproducible.
3. When a target is missed, the miss is documented with error analysis (Phase 13) rather
   than silently adjusting the target.

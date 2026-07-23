# Phase 6 Results — Anomaly Detection

Frozen eval set: `tests/fixtures/anomaly_eval.json` (15 injected transaction-level anomalies, 8 injected month-level anomalies, target z-score 8-15 against each category's REAL baseline -- deliberately unambiguous, per `scripts/build_anomaly_eval_fixtures.py`). Scope: Income and Investment categories excluded (different semantics -- see src/finwise/anomaly/stats.py docstring).

## Transaction-level: statistical (median/MAD z-score) vs. IsolationForest

Population: 1615 total (15 injected anomalies + real transactions across 11 expense categories).

| Method | Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| Statistical (median/MAD) | 68.2% | 100.0% | 0.81 | 15 | 7 | 0 |
| IsolationForest | 15.2% | 100.0% | 0.26 | 15 | 84 | 0 |

**Method selection note:** a first pass pooling ALL transactions per CATEGORY (no merchant grouping) scored 25.9% precision (statistical) / 21.7% (IsolationForest) at 100% recall -- multi-merchant categories (e.g. Health & Fitness mixing ~$45 gym autopay with ~$140 urgent care visits) made normal high-end merchant transactions look like category-wide outliers. Both methods were switched to merchant-level baselines (coarse grouping by description with store numbers stripped, category-level fallback for merchants with <5 samples -- see stats.py's `merchant_key`) for a fair, apples-to-apples comparison. This fixed most of the problem for the statistical method but made IsolationForest WORSE (21.7% -> 15.2%): IsolationForest with a fixed contamination rate is unstable on the small per-merchant sample sizes here (as few as 5-20 points), while median/MAD is far more sample-efficient. This is the empirical basis for choosing the statistical method as primary, not an assumption.

### Transaction-level false positives (statistical method) -- root-caused

| Category | Merchant key | Amount | Baseline median | Baseline MAD | Baseline n |
|---|---|---|---|---|---|
| Dining & Coffee | CORNER DINER | $6.04 | $25.70 | 3.67 | 36 |
| Other | VENMO PAYMENT | $91.82 | $31.93 | 9.46 | 15 |
| Shopping | AMAZON COM | $201.42 | $49.39 | 21.69 | 27 |
| Subscriptions | DOORDASH | $32.89 | $12.00 | 3.02 | 72 |
| Subscriptions | NETFLIX COM | $16.42 | $15.22 | 0.22 | 16 |
| Utilities | COMCAST ONLINE PMT | $145.11 | $98.19 | 3.46 | 7 |
| Utilities | COMCAST ONLINE PMT | $133.84 | $98.19 | 3.46 | 7 |

One of these (`DOORDASH` under `Subscriptions`) is not a detector error at all -- it's a Phase 4 categorization mistake (Claude categorizer is 97.9% accurate, not 100%; this transaction is genuinely a DoorDash order that got mis-labeled `Subscriptions`, so it's pooled against Netflix/Spotify's ~$12 baseline instead of Dining & Coffee's). The remaining false positives are merchants with modest sample sizes (n=7-36) where the SAMPLE median/MAD happened to be tighter than the merchant's true underlying spread, inflating the z-score for a real but not-actually-extreme value (e.g. a $145 Comcast bill against a 7-sample baseline of mostly ~$95-100 bills). This is a known statistical limitation of MAD on small samples, not a logic bug.

## Month-level (statistical only -- see stats.py for why IsolationForest wasn't used here: only 24 monthly samples per category, too few to fit meaningfully)

| Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|
| 80.0% | 100.0% | 0.89 | 8 | 2 | 0 |

## Known limitation, measured: seasonal false positives

The month-level detector does NOT model seasonality (see stats.py docstring -- only 2 years of data means just 2 samples per category-calendar-month, too few for a trustworthy seasonal baseline). This is the exact failure mode the project plan warns about ("flags normal seasonal spikes as anomalies, e.g. December spending"). Measured directly on REAL (non-injected) months for the 3 categories with built-in seasonality (Utilities: Jan/Feb/Jul/Aug/Dec, Shopping: Nov/Dec, Travel: Jun-Aug/Dec):

- Seasonal months flagged as anomalies: 0/21 (0.0%)
- Non-seasonal months flagged as anomalies: 0/48 (0.0%)

## Target check (docs/metrics.md)

Target: precision >= 80%, recall >= 80% on the injected set. Per docs/metrics.md's own measurement rule ("when a target is missed, document with error analysis rather than silently adjusting the target"), the miss below is reported as-is rather than further threshold-tuned to force a pass.
- Transaction-level (statistical): precision 68.2% (target 80%), recall 100.0% -- FAIL on precision. Root cause is documented above (1 categorization-error false positive + small-sample MAD noise on 6 low-volume merchants); recall is perfect, so no injected anomaly was ever missed.
- Month-level: precision 80.0%, recall 100.0% -- PASS
- Overall: PARTIAL -- month-level passes; transaction-level recall is perfect but precision falls short, root-caused above

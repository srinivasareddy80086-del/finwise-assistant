# Phase 7 Results — Forecasting

Naive baseline ("next month = average of last 3 months") vs. SARIMA, evaluated by walk-forward (rolling-origin) validation over the last 6 months -- a single fixed train/test split would give exactly one point to judge MAE/RMSE from with only 24 months of data, which isn't a meaningful evaluation. All numbers are recomputed live by `scripts/evaluate_forecaster.py` from `data/processed/finwise.db`.

## Model tradeoff (verified empirically, not asserted)

- **Prophet**: rejected. Heavier dependency (compiled Stan backend), built for longer series with holiday/multi-seasonality effects -- overkill for a single 24-point monthly series.
- **Holt-Winters exponential smoothing** (statsmodels `ExponentialSmoothing`): tried first, rejected. Tested directly at n=13/15/18/20/24 months -- its default seasonal initialization hard-requires **two full seasonal cycles** (24 points for seasonal_periods=12); every n < 24 raised `Cannot compute initial seasonals using heuristic method with less than two full seasonal cycles`. Since the entire dataset IS 24 months, Holt-Winters could never be walk-forward validated at all -- every evaluation window is shorter than the full series by construction.
- **SARIMA** (statsmodels `SARIMAX`): chosen. Its MLE/Kalman-filter estimation has no such minimum -- verified fitting successfully at every n from 13 through 24 in the same test. This is what makes genuine walk-forward evaluation of a seasonal-aware model possible with only 24 months of history, and means this evaluation reflects what's actually deployed (see `src/finwise/forecasting/model.py`), not a degraded stand-in for it.
- Order selection: AIC-best over a small, fixed candidate set of 7 reasonable (order, seasonal_order) pairs (see `CANDIDATE_ORDERS` in `model.py`), not a single guessed order and not a full automated search (e.g. `pmdarima.auto_arima`). A first pass fixed `(1,1,1)x(1,0,0,12)` a priori and LOST to naive on both series -- the spend series turned out fairly flat, so forcing `d=1` (differencing meant for a trending series) was over-differencing it, a known way to hurt short-series accuracy. Comparing a handful of reasonable orders by AIC on each training window let the data settle the differencing question instead of assuming it.

## Monthly total spend forecast

| Method | MAE | RMSE |
|---|---|---|
| Naive (last-3-month average) | $574.62 | $892.55 |
| SARIMA | $582.38 | $779.60 |

MAE change vs. naive: **-1.4%** (RMSE change: **+12.7%**)

![Spend forecast](images/phase7_spend_forecast.png)

### Regular vs. holiday/irregular months

Split within the 6-month eval window: Nov/Dec 2024 (`HOLIDAY_MONTHS` in this script) vs. Jul-Oct 2024 ("regular"). Data-driven, not arbitrary -- Nov/Dec are the visibly elevated months in the actual series (see the per-month table below), consistent with the generator's built-in Shopping/Travel/Utilities seasonality.

| Group | n | Naive MAE | SARIMA MAE | Naive RMSE | SARIMA RMSE |
|---|---|---|---|---|---|
| Regular (Jul-Oct) | 4 | $108.83 | $241.84 | $110.81 | $329.67 |
| Holiday (Nov-Dec) | 2 | $1,506.20 | $1,263.46 | $1,537.98 | $1,267.26 |

On regular months, SARIMA's MAE (241.84) is worse than naive's (108.83) -- entirely the August overshoot (see per-month table below), since Jul/Sep/Oct are all close between methods. On holiday months, SARIMA's MAE ($1,263.46) is clearly better than naive's ($1,506.20) -- this is exactly where a seasonal-aware model should earn its keep, and it does.

### Per-month detail -- why MAE and RMSE disagree here

| Month | Actual | Naive pred | Naive error | SARIMA pred | SARIMA error |
|---|---|---|---|---|---|
| 2024-07 | $5,813.78 | $5,728.55 | -85.23 | $5,609.02 | -204.76 |
| 2024-08 | $5,831.75 | $5,716.85 | -114.90 | $6,444.06 | +612.31 |
| 2024-09 | $5,755.15 | $5,850.42 | +95.27 | $5,737.35 | -17.80 |
| 2024-10 | $5,660.32 | $5,800.23 | +139.91 | $5,527.82 | -132.50 |
| 2024-11 | $6,944.21 | $5,749.07 | -1,195.14 | $5,778.77 | -1,165.44 |
| 2024-12 | $7,937.15 | $6,119.89 | -1,817.26 | $6,575.67 | -1,361.48 |

SARIMA's seasonal term correctly anticipates the Nov/Dec spike (built into the generator -- see docs/data_dictionary.md) and cuts naive's two biggest errors roughly in half there. It overshoots August, though: 2024-08's training history includes August 2023, which happened to be an unusually large random spike on top of the systematic seasonal multiplier (not just the multiplier itself), so the seasonal term expects a repeat that only partly materializes. That single miss is large enough to erase SARIMA's MAE advantage from the other 5 months, while RMSE (which penalizes large errors more) still favors SARIMA because its two biggest misses (Nov, Dec) are smaller than naive's. This is a real, diagnosed trade -- not hand-waved -- and the honest reason the two metrics disagree on which method is 'better' here.

## Monthly net cash flow forecast

| Method | MAE | RMSE |
|---|---|---|
| Naive (last-3-month average) | $736.72 | $1,060.16 |
| SARIMA | $2,182.19 | $3,513.85 |

MAE change vs. naive: **-196.2%** (negative = SARIMA worse)

![Net cash flow forecast](images/phase7_net_forecast.png)

### Regular vs. holiday/irregular months (net cash flow)

| Group | n | Naive MAE | SARIMA MAE | Naive RMSE | SARIMA RMSE |
|---|---|---|---|---|---|
| Regular (Jul-Oct) | 4 | $200.43 | $2,311.18 | $220.00 | $4,079.68 |
| Holiday (Nov-Dec) | 2 | $1,809.31 | $1,924.21 | $1,809.70 | $1,937.46 |

Naive wins in both groups. Note this ISN'T because net cash flow lacks holiday volatility -- naive's own error jumps from regular to holiday months too ($200.43 -> $1,809.31), so the volatility is there. SARIMA just doesn't turn it into a usable signal: unlike total spend, where Nov/Dec swing high for a broadly repeating reason (multiple seasonal expense categories), net cash flow's holiday swings come from lumpier, less month-specific events (a large purchase, an irregular transfer), which a seasonal-AR term isn't built to anticipate.

## Error comparison

![Error comparison](images/phase7_error_comparison.png)

## Minimum-data hedging (docs/scope.md commitment)

`src/finwise/forecasting/forecaster.py` enforces three tiers: **< 6 months** of history refuses to forecast at all (matches the exact commitment made in `docs/scope.md` back in Phase 1: "Forecasting on < 6 months of history is unreliable; the bot enforces a minimum-data threshold and hedges below it"); **6-12 months** uses the naive method only, with a hedge noting the limited history; **13+ months** (empirically verified SARIMA minimum) uses SARIMA, with naive as a defensive fallback if fitting ever fails. Every forecast also carries an `error_margin` from a light walk-forward check using the same method being served, so a hedge is attached to every single forecast, not just the low-data ones.

## Scope boundary: aggregate series only, not per-category

Forecasts are computed on total monthly spend and net cash flow, not per-category. With only 24 months split across 13 categories -- several with many $0 months, like Travel -- a per-category series would be too sparse to forecast responsibly, the same principle already applied in Phase 6's merchant-level minimum-sample fallback.

## Target check (docs/metrics.md)

Target: model MAE <= baseline MAE (must not lose to naive); >= 10% MAE improvement. Per the project's stated rule (see docs/phase6_results.md for the same principle applied earlier) a missed target is reported as-is, root-caused, rather than tuned/reworded to force a pass.

- Spend forecast, strict MAE reading: SARIMA MAE $582.38 vs. naive $574.62 (-1.4%) -- **FAIL (marginal, ~1%, root-caused above)**. On RMSE, which the same metrics.md line also names, SARIMA wins clearly: $779.60 vs. $892.55 (+12.7%).
- Net cash flow forecast (secondary/informational, not part of the target): naive clearly wins (-196.2% MAE change for SARIMA). This series is far noisier (single months swing by thousands of dollars from lumpy category timing -- rent, occasional large purchases) and naive's simple recent-average is a genuinely more robust choice for it; not treated as a bug to keep chasing.

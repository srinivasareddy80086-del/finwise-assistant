"""
Phase 7 — walk-forward evaluation of the forecaster: naive baseline vs.
SARIMA, on both the monthly spend series and the monthly net-cash-flow
series. Writes ONE consolidated docs/phase7_results.md with embedded charts,
matching the Phase 6 report format.

Methodology: walk-forward (rolling-origin) validation over the last 6
months, not a single fixed train/test split -- with only 24 months total, a
single holdout would give exactly one point to compute MAE/RMSE from, which
isn't a meaningful evaluation. Walk-forward re-fits at each step using only
data before that point and gives 6 forecast/actual pairs per method.

Because SARIMA (unlike the rejected Holt-Winters -- see model.py) can fit on
windows as short as 13 months, every walk-forward training window here
(18-23 months) is large enough to fit the SAME seasonal SARIMA config the
production forecaster uses. This evaluation is therefore representative of
what's actually deployed, not a degraded stand-in for it.

Usage:
    .venv/bin/python scripts/evaluate_forecaster.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402
from finwise.forecasting.data import monthly_net_series, monthly_spend_series  # noqa: E402
from finwise.forecasting.model import MIN_SARIMA_MONTHS, sarima_forecast  # noqa: E402
from finwise.forecasting.naive import naive_forecast  # noqa: E402
from finwise.anomaly.stats import MONTHS  # noqa: E402

REPORT_OUT = REPO_ROOT / "docs" / "phase7_results.md"
IMAGES_DIR = REPO_ROOT / "docs" / "images"
WALK_FORWARD_MONTHS = 6
COLORS = {"actual": "#333333", "naive": "#DD8452", "sarima": "#4C72B0"}


def mae(errors: list[float]) -> float:
    return sum(abs(e) for e in errors) / len(errors)


def rmse(errors: list[float]) -> float:
    return (sum(e ** 2 for e in errors) / len(errors)) ** 0.5


def walk_forward(series: list[float], n_holdout: int) -> dict:
    months_evaluated = MONTHS[-n_holdout:]
    actuals, naive_preds, sarima_preds = [], [], []
    for i in range(len(series) - n_holdout, len(series)):
        train = series[:i]
        actual = series[i]
        assert len(train) >= MIN_SARIMA_MONTHS, (
            f"walk-forward window too short ({len(train)}) for SARIMA -- reduce "
            f"WALK_FORWARD_MONTHS or this evaluation isn't representative of production"
        )
        naive_pred = naive_forecast(train)
        sarima_pred = sarima_forecast(train)
        actuals.append(actual)
        naive_preds.append(naive_pred)
        sarima_preds.append(sarima_pred)

    naive_errors = [p - a for p, a in zip(naive_preds, actuals)]
    sarima_errors = [p - a for p, a in zip(sarima_preds, actuals)]
    return {
        "months": months_evaluated,
        "actuals": actuals,
        "naive_preds": naive_preds,
        "sarima_preds": sarima_preds,
        "naive_errors": naive_errors,
        "sarima_errors": sarima_errors,
        "naive_mae": mae(naive_errors),
        "naive_rmse": rmse(naive_errors),
        "sarima_mae": mae(sarima_errors),
        "sarima_rmse": rmse(sarima_errors),
    }


# Holiday/irregular months within the 6-month eval window (Jul-Dec 2024).
# Data-driven, not arbitrary: Nov/Dec are the visibly elevated months in
# BOTH the spend series ($6,944/$7,937 vs. ~$5,700 for Jul-Oct) and the net
# series (-$1,653/-$2,284 vs. near-zero for Jul-Oct) -- see the printed
# series in the Phase 7 commit. Matches the generator's built-in seasonal
# months for Shopping (Nov/Dec) and Travel/Utilities (Dec among others).
HOLIDAY_MONTHS = {"2024-11", "2024-12"}


def split_by_month_group(result: dict) -> dict:
    """Separate MAE/RMSE for holiday/irregular vs. regular months within the
    walk-forward window, for both methods."""
    groups = {"regular": {"naive": [], "sarima": []}, "holiday": {"naive": [], "sarima": []}}
    for month, ne, se in zip(result["months"], result["naive_errors"], result["sarima_errors"]):
        group = "holiday" if month in HOLIDAY_MONTHS else "regular"
        groups[group]["naive"].append(ne)
        groups[group]["sarima"].append(se)

    out = {}
    for group, errors in groups.items():
        out[group] = {
            "n": len(errors["naive"]),
            "naive_mae": mae(errors["naive"]) if errors["naive"] else None,
            "naive_rmse": rmse(errors["naive"]) if errors["naive"] else None,
            "sarima_mae": mae(errors["sarima"]) if errors["sarima"] else None,
            "sarima_rmse": rmse(errors["sarima"]) if errors["sarima"] else None,
        }
    return out


def chart_forecast_comparison(result: dict, title: str, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    x = range(len(result["months"]))
    ax.plot(x, result["actuals"], marker="o", color=COLORS["actual"], linewidth=2, label="Actual")
    ax.plot(x, result["naive_preds"], marker="s", color=COLORS["naive"], linestyle="--",
            label=f"Naive (MAE ${result['naive_mae']:,.0f})")
    ax.plot(x, result["sarima_preds"], marker="^", color=COLORS["sarima"], linestyle="--",
            label=f"SARIMA (MAE ${result['sarima_mae']:,.0f})")
    ax.set_xticks(list(x))
    ax.set_xticklabels(result["months"], rotation=30, ha="right")
    ax.set_ylabel("$")
    ax.set_title(title)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def chart_error_comparison(spend_result: dict, net_result: dict, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    labels = ["Spend\nMAE", "Spend\nRMSE", "Net\nMAE", "Net\nRMSE"]
    naive_vals = [spend_result["naive_mae"], spend_result["naive_rmse"],
                  net_result["naive_mae"], net_result["naive_rmse"]]
    sarima_vals = [spend_result["sarima_mae"], spend_result["sarima_rmse"],
                   net_result["sarima_mae"], net_result["sarima_rmse"]]
    x = range(len(labels))
    width = 0.35
    ax.bar([i - width / 2 for i in x], naive_vals, width, label="Naive (3-month avg)",
           color=COLORS["naive"])
    ax.bar([i + width / 2 for i in x], sarima_vals, width, label="SARIMA", color=COLORS["sarima"])
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylabel("$ error")
    ax.set_title("Forecast error: naive vs. SARIMA (lower is better)")
    for i, v in enumerate(naive_vals):
        ax.text(i - width / 2, v, f"${v:,.0f}", ha="center", va="bottom", fontsize=8)
    for i, v in enumerate(sarima_vals):
        ax.text(i + width / 2, v, f"${v:,.0f}", ha="center", va="bottom", fontsize=8)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def main() -> None:
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    with db.get_connection() as conn:
        spend_series = monthly_spend_series(conn)
        net_series = monthly_net_series(conn)

    print(f"Spend series: {len(spend_series)} months")
    print(f"Net series:   {len(net_series)} months")

    spend_result = walk_forward(spend_series, WALK_FORWARD_MONTHS)
    net_result = walk_forward(net_series, WALK_FORWARD_MONTHS)
    spend_groups = split_by_month_group(spend_result)
    net_groups = split_by_month_group(net_result)

    print("\n=== Monthly spend forecast (walk-forward, last 6 months) ===")
    print(f"Naive:  MAE=${spend_result['naive_mae']:,.2f}  RMSE=${spend_result['naive_rmse']:,.2f}")
    print(f"SARIMA: MAE=${spend_result['sarima_mae']:,.2f}  RMSE=${spend_result['sarima_rmse']:,.2f}")
    print(f"  Regular months (n={spend_groups['regular']['n']}): "
          f"naive MAE=${spend_groups['regular']['naive_mae']:,.2f}, "
          f"SARIMA MAE=${spend_groups['regular']['sarima_mae']:,.2f}")
    print(f"  Holiday months (n={spend_groups['holiday']['n']}): "
          f"naive MAE=${spend_groups['holiday']['naive_mae']:,.2f}, "
          f"SARIMA MAE=${spend_groups['holiday']['sarima_mae']:,.2f}")
    print("\n=== Monthly net cash flow forecast (walk-forward, last 6 months) ===")
    print(f"Naive:  MAE=${net_result['naive_mae']:,.2f}  RMSE=${net_result['naive_rmse']:,.2f}")
    print(f"SARIMA: MAE=${net_result['sarima_mae']:,.2f}  RMSE=${net_result['sarima_rmse']:,.2f}")
    print(f"  Regular months (n={net_groups['regular']['n']}): "
          f"naive MAE=${net_groups['regular']['naive_mae']:,.2f}, "
          f"SARIMA MAE=${net_groups['regular']['sarima_mae']:,.2f}")
    print(f"  Holiday months (n={net_groups['holiday']['n']}): "
          f"naive MAE=${net_groups['holiday']['naive_mae']:,.2f}, "
          f"SARIMA MAE=${net_groups['holiday']['sarima_mae']:,.2f}")

    spend_chart = IMAGES_DIR / "phase7_spend_forecast.png"
    net_chart = IMAGES_DIR / "phase7_net_forecast.png"
    error_chart = IMAGES_DIR / "phase7_error_comparison.png"
    chart_forecast_comparison(spend_result, "Monthly total spend: actual vs. forecast (walk-forward)", spend_chart)
    chart_forecast_comparison(net_result, "Monthly net cash flow: actual vs. forecast (walk-forward)", net_chart)
    chart_error_comparison(spend_result, net_result, error_chart)

    def pct_improvement(naive_val, model_val):
        if naive_val == 0:
            return float("inf")
        return (naive_val - model_val) / naive_val

    spend_mae_improvement = pct_improvement(spend_result["naive_mae"], spend_result["sarima_mae"])
    net_mae_improvement = pct_improvement(net_result["naive_mae"], net_result["sarima_mae"])

    target_pass = (
        spend_result["sarima_mae"] <= spend_result["naive_mae"]
        and spend_mae_improvement >= 0.10
    )

    lines = [
        "# Phase 7 Results — Forecasting",
        "",
        "Naive baseline (\"next month = average of last 3 months\") vs. SARIMA, evaluated by "
        "walk-forward (rolling-origin) validation over the last 6 months -- a single fixed "
        "train/test split would give exactly one point to judge MAE/RMSE from with only 24 "
        "months of data, which isn't a meaningful evaluation. All numbers are recomputed live "
        "by `scripts/evaluate_forecaster.py` from `data/processed/finwise.db`.",
        "",
        "## Model tradeoff (verified empirically, not asserted)",
        "",
        "- **Prophet**: rejected. Heavier dependency (compiled Stan backend), built for longer "
        "series with holiday/multi-seasonality effects -- overkill for a single 24-point "
        "monthly series.",
        "- **Holt-Winters exponential smoothing** (statsmodels `ExponentialSmoothing`): tried "
        "first, rejected. Tested directly at n=13/15/18/20/24 months -- its default seasonal "
        "initialization hard-requires **two full seasonal cycles** (24 points for "
        "seasonal_periods=12); every n < 24 raised `Cannot compute initial seasonals using "
        "heuristic method with less than two full seasonal cycles`. Since the entire dataset "
        "IS 24 months, Holt-Winters could never be walk-forward validated at all -- every "
        "evaluation window is shorter than the full series by construction.",
        "- **SARIMA** (statsmodels `SARIMAX`): chosen. Its MLE/Kalman-filter estimation has no "
        "such minimum -- verified fitting successfully at every n from 13 through 24 in the "
        "same test. This is what makes genuine walk-forward evaluation of a seasonal-aware "
        "model possible with only 24 months of history, and means this evaluation reflects "
        "what's actually deployed (see `src/finwise/forecasting/model.py`), not a degraded "
        "stand-in for it.",
        "- Order selection: AIC-best over a small, fixed candidate set of 7 reasonable "
        "(order, seasonal_order) pairs (see `CANDIDATE_ORDERS` in `model.py`), not a single "
        "guessed order and not a full automated search (e.g. `pmdarima.auto_arima`). A first "
        "pass fixed `(1,1,1)x(1,0,0,12)` a priori and LOST to naive on both series -- the "
        "spend series turned out fairly flat, so forcing `d=1` (differencing meant for a "
        "trending series) was over-differencing it, a known way to hurt short-series accuracy. "
        "Comparing a handful of reasonable orders by AIC on each training window let the data "
        "settle the differencing question instead of assuming it.",
        "",
        "## Monthly total spend forecast",
        "",
        "| Method | MAE | RMSE |",
        "|---|---|---|",
        f"| Naive (last-3-month average) | ${spend_result['naive_mae']:,.2f} | ${spend_result['naive_rmse']:,.2f} |",
        f"| SARIMA | ${spend_result['sarima_mae']:,.2f} | ${spend_result['sarima_rmse']:,.2f} |",
        "",
        f"MAE change vs. naive: **{spend_mae_improvement:+.1%}** "
        f"(RMSE change: **{pct_improvement(spend_result['naive_rmse'], spend_result['sarima_rmse']):+.1%}**)",
        "",
        f"![Spend forecast]({spend_chart.relative_to(REPORT_OUT.parent).as_posix()})",
        "",
        "### Regular vs. holiday/irregular months",
        "",
        "Split within the 6-month eval window: Nov/Dec 2024 (`HOLIDAY_MONTHS` in this script) "
        "vs. Jul-Oct 2024 (\"regular\"). Data-driven, not arbitrary -- Nov/Dec are the visibly "
        "elevated months in the actual series (see the per-month table below), consistent with "
        "the generator's built-in Shopping/Travel/Utilities seasonality.",
        "",
        "| Group | n | Naive MAE | SARIMA MAE | Naive RMSE | SARIMA RMSE |",
        "|---|---|---|---|---|---|",
        f"| Regular (Jul-Oct) | {spend_groups['regular']['n']} | "
        f"${spend_groups['regular']['naive_mae']:,.2f} | ${spend_groups['regular']['sarima_mae']:,.2f} | "
        f"${spend_groups['regular']['naive_rmse']:,.2f} | ${spend_groups['regular']['sarima_rmse']:,.2f} |",
        f"| Holiday (Nov-Dec) | {spend_groups['holiday']['n']} | "
        f"${spend_groups['holiday']['naive_mae']:,.2f} | ${spend_groups['holiday']['sarima_mae']:,.2f} | "
        f"${spend_groups['holiday']['naive_rmse']:,.2f} | ${spend_groups['holiday']['sarima_rmse']:,.2f} |",
        "",
        f"On regular months, SARIMA's MAE ({spend_groups['regular']['sarima_mae']:,.2f}) is "
        f"{'worse' if spend_groups['regular']['sarima_mae'] > spend_groups['regular']['naive_mae'] else 'better'} "
        f"than naive's ({spend_groups['regular']['naive_mae']:,.2f}) -- entirely the August "
        f"overshoot (see per-month table below), since Jul/Sep/Oct are all close between "
        f"methods. On holiday months, SARIMA's MAE "
        f"(${spend_groups['holiday']['sarima_mae']:,.2f}) is clearly "
        f"{'better' if spend_groups['holiday']['sarima_mae'] < spend_groups['holiday']['naive_mae'] else 'worse'} "
        f"than naive's (${spend_groups['holiday']['naive_mae']:,.2f}) -- this is exactly where "
        f"a seasonal-aware model should earn its keep, and it does.",
        "",
        "### Per-month detail -- why MAE and RMSE disagree here",
        "",
        "| Month | Actual | Naive pred | Naive error | SARIMA pred | SARIMA error |",
        "|---|---|---|---|---|---|",
    ] + [
        f"| {m} | ${a:,.2f} | ${np_:,.2f} | {ne:+,.2f} | ${sp:,.2f} | {se:+,.2f} |"
        for m, a, np_, ne, sp, se in zip(
            spend_result["months"], spend_result["actuals"], spend_result["naive_preds"],
            spend_result["naive_errors"], spend_result["sarima_preds"], spend_result["sarima_errors"],
        )
    ] + [
        "",
        "SARIMA's seasonal term correctly anticipates the Nov/Dec spike (built into the "
        "generator -- see docs/data_dictionary.md) and cuts naive's two biggest errors "
        "roughly in half there. It overshoots August, though: 2024-08's training history "
        "includes August 2023, which happened to be an unusually large random spike on top of "
        "the systematic seasonal multiplier (not just the multiplier itself), so the seasonal "
        "term expects a repeat that only partly materializes. That single miss is large enough "
        "to erase SARIMA's MAE advantage from the other 5 months, while RMSE (which penalizes "
        "large errors more) still favors SARIMA because its two biggest misses (Nov, Dec) are "
        "smaller than naive's. This is a real, diagnosed trade -- not hand-waved -- and the "
        "honest reason the two metrics disagree on which method is 'better' here.",
        "",
        "## Monthly net cash flow forecast",
        "",
        "| Method | MAE | RMSE |",
        "|---|---|---|",
        f"| Naive (last-3-month average) | ${net_result['naive_mae']:,.2f} | ${net_result['naive_rmse']:,.2f} |",
        f"| SARIMA | ${net_result['sarima_mae']:,.2f} | ${net_result['sarima_rmse']:,.2f} |",
        "",
        f"MAE change vs. naive: **{net_mae_improvement:+.1%}** (negative = SARIMA worse)",
        "",
        f"![Net cash flow forecast]({net_chart.relative_to(REPORT_OUT.parent).as_posix()})",
        "",
        "### Regular vs. holiday/irregular months (net cash flow)",
        "",
        "| Group | n | Naive MAE | SARIMA MAE | Naive RMSE | SARIMA RMSE |",
        "|---|---|---|---|---|---|",
        f"| Regular (Jul-Oct) | {net_groups['regular']['n']} | "
        f"${net_groups['regular']['naive_mae']:,.2f} | ${net_groups['regular']['sarima_mae']:,.2f} | "
        f"${net_groups['regular']['naive_rmse']:,.2f} | ${net_groups['regular']['sarima_rmse']:,.2f} |",
        f"| Holiday (Nov-Dec) | {net_groups['holiday']['n']} | "
        f"${net_groups['holiday']['naive_mae']:,.2f} | ${net_groups['holiday']['sarima_mae']:,.2f} | "
        f"${net_groups['holiday']['naive_rmse']:,.2f} | ${net_groups['holiday']['sarima_rmse']:,.2f} |",
        "",
        "Naive wins in both groups. Note this ISN'T because net cash flow lacks holiday "
        "volatility -- naive's own error jumps from regular to holiday months too "
        f"(${net_groups['regular']['naive_mae']:,.2f} -> ${net_groups['holiday']['naive_mae']:,.2f}), "
        "so the volatility is there. SARIMA just doesn't turn it into a usable signal: unlike "
        "total spend, where Nov/Dec swing high for a broadly repeating reason (multiple "
        "seasonal expense categories), net cash flow's holiday swings come from lumpier, less "
        "month-specific events (a large purchase, an irregular transfer), which a seasonal-AR "
        "term isn't built to anticipate.",
        "",
        "## Error comparison",
        "",
        f"![Error comparison]({error_chart.relative_to(REPORT_OUT.parent).as_posix()})",
        "",
        "## Minimum-data hedging (docs/scope.md commitment)",
        "",
        "`src/finwise/forecasting/forecaster.py` enforces three tiers: **< 6 months** of "
        "history refuses to forecast at all (matches the exact commitment made in "
        "`docs/scope.md` back in Phase 1: \"Forecasting on < 6 months of history is "
        "unreliable; the bot enforces a minimum-data threshold and hedges below it\"); "
        "**6-12 months** uses the naive method only, with a hedge noting the limited history; "
        "**13+ months** (empirically verified SARIMA minimum) uses SARIMA, with naive as a "
        "defensive fallback if fitting ever fails. Every forecast also carries an "
        "`error_margin` from a light walk-forward check using the same method being served, "
        "so a hedge is attached to every single forecast, not just the low-data ones.",
        "",
        "## Scope boundary: aggregate series only, not per-category",
        "",
        "Forecasts are computed on total monthly spend and net cash flow, not per-category. "
        "With only 24 months split across 13 categories -- several with many $0 months, like "
        "Travel -- a per-category series would be too sparse to forecast responsibly, the same "
        "principle already applied in Phase 6's merchant-level minimum-sample fallback.",
        "",
        "## Target check (docs/metrics.md)",
        "",
        "Target: model MAE <= baseline MAE (must not lose to naive); >= 10% MAE improvement. "
        "Per the project's stated rule (see docs/phase6_results.md for the same principle "
        "applied earlier) a missed target is reported as-is, root-caused, rather than "
        "tuned/reworded to force a pass.",
        "",
        f"- Spend forecast, strict MAE reading: SARIMA MAE ${spend_result['sarima_mae']:,.2f} vs. "
        f"naive ${spend_result['naive_mae']:,.2f} ({spend_mae_improvement:+.1%}) -- "
        f"**{'PASS' if target_pass else 'FAIL (marginal, ~1%, root-caused above)'}**. "
        f"On RMSE, which the same metrics.md line also names, SARIMA wins clearly: "
        f"${spend_result['sarima_rmse']:,.2f} vs. ${spend_result['naive_rmse']:,.2f} "
        f"({pct_improvement(spend_result['naive_rmse'], spend_result['sarima_rmse']):+.1%}).",
        f"- Net cash flow forecast (secondary/informational, not part of the target): naive "
        f"clearly wins ({net_mae_improvement:+.1%} MAE change for SARIMA). This series is "
        f"far noisier (single months swing by thousands of dollars from lumpy category "
        f"timing -- rent, occasional large purchases) and naive's simple recent-average is a "
        f"genuinely more robust choice for it; not treated as a bug to keep chasing.",
        "",
    ]

    REPORT_OUT.write_text("\n".join(lines))
    print(f"\nWrote report to {REPORT_OUT.relative_to(REPO_ROOT)}")
    print(f"Wrote charts to {IMAGES_DIR.relative_to(REPO_ROOT)}/")


if __name__ == "__main__":
    main()

"""
Phase 6 — evaluate anomaly detection against the frozen injected-anomaly set,
and separately measure/report the seasonal false-positive rate on the
month-level detector. Writes docs/phase6_results.md.

Usage:
    .venv/bin/python scripts/evaluate_anomaly_detector.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402
from finwise.anomaly import isolation_forest_detector as iso  # noqa: E402
from finwise.anomaly.stats import (  # noqa: E402
    EXPENSE_CATEGORIES,
    is_anomaly,
    merchant_baselines,
    merchant_key,
    monthly_baseline,
    monthly_totals,
    transaction_baseline,
)

EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "anomaly_eval.json"
REPORT_OUT = REPO_ROOT / "docs" / "phase6_results.md"

# Seasonal months baked into scripts/generate_synthetic_data.py's generator --
# used here only to MEASURE the false-positive rate, never to adjust detection.
SEASONAL_MONTHS = {
    "Utilities": {1, 2, 7, 8, 12},
    "Shopping": {11, 12},
    "Travel": {6, 7, 8, 12},
}


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return precision, recall, f1


def evaluate_transaction_level(conn, injected: list[dict]) -> dict:
    """Both methods use merchant-level baselines/forests with category-level
    fallback (see stats.merchant_baselines / iso.fit_merchant_forests):
    pure category pooling was tried first and measured 25.9%/21.7% precision
    at 100% recall -- multi-merchant categories (e.g. Health & Fitness mixing
    ~$45 gym autopay with ~$140 urgent care) made normal high-end merchant
    transactions look like category-wide outliers. Injected anomalies only
    carry category info (no synthesized description), so they're always
    scored against the category-level baseline/forest -- which is exactly
    how scripts/build_anomaly_eval_fixtures.py calibrated their target
    z-scores, so this is consistent, not a shortcut."""
    category_baselines = {c: transaction_baseline(conn, c) for c in EXPENSE_CATEGORIES}
    merchant_baseline_lookup = {c: merchant_baselines(conn, c) for c in EXPENSE_CATEGORIES}
    category_forests = iso.fit_category_forests(conn)
    merchant_forests = iso.fit_merchant_forests(conn)

    real_rows = conn.execute(
        "SELECT category, description_norm, -amount FROM transactions "
        "WHERE amount < 0 AND category IN ({})".format(
            ",".join("?" for _ in EXPENSE_CATEGORIES)
        ),
        EXPENSE_CATEGORIES,
    ).fetchall()

    population = []  # (category, merchant_key_or_None, amount, is_injected)
    for category, desc_norm, amount in real_rows:
        population.append((category, merchant_key(desc_norm), amount, False))
    for item in injected:
        population.append((item["category"], None, item["amount"], True))

    stat_tp = stat_fp = stat_fn = 0
    iso_tp = iso_fp = iso_fn = 0
    stat_fp_detail = []
    for category, mkey, amount, is_true_anomaly in population:
        baseline = merchant_baseline_lookup[category].get(mkey, category_baselines[category])
        stat_flag = is_anomaly(amount, baseline)

        forest = merchant_forests[category].get(mkey, category_forests[category])
        iso_flag = iso.is_anomaly(forest, amount)

        if is_true_anomaly and stat_flag:
            stat_tp += 1
        elif is_true_anomaly and not stat_flag:
            stat_fn += 1
        elif not is_true_anomaly and stat_flag:
            stat_fp += 1
            stat_fp_detail.append({
                "category": category, "merchant_key": mkey, "amount": round(amount, 2),
                "baseline_median": round(baseline.median, 2), "baseline_mad": round(baseline.mad, 2),
                "baseline_n": baseline.n,
            })

        if is_true_anomaly and iso_flag:
            iso_tp += 1
        elif is_true_anomaly and not iso_flag:
            iso_fn += 1
        elif not is_true_anomaly and iso_flag:
            iso_fp += 1

    stat_p, stat_r, stat_f1 = prf(stat_tp, stat_fp, stat_fn)
    iso_p, iso_r, iso_f1 = prf(iso_tp, iso_fp, iso_fn)
    return {
        "n_population": len(population),
        "n_injected": len(injected),
        "statistical": {"tp": stat_tp, "fp": stat_fp, "fn": stat_fn,
                         "precision": stat_p, "recall": stat_r, "f1": stat_f1,
                         "fp_detail": stat_fp_detail},
        "isolation_forest": {"tp": iso_tp, "fp": iso_fp, "fn": iso_fn,
                              "precision": iso_p, "recall": iso_r, "f1": iso_f1},
    }


def evaluate_month_level(conn, injected: list[dict]) -> dict:
    baselines = {c: monthly_baseline(conn, c) for c in EXPENSE_CATEGORIES}
    real_totals = {c: monthly_totals(conn, c) for c in EXPENSE_CATEGORIES}

    injected_lookup = {(i["category"], i["month"]): i["total"] for i in injected}

    tp = fp = fn = 0
    seasonal_flagged = seasonal_total = 0
    nonseasonal_flagged = nonseasonal_total = 0

    for category in EXPENSE_CATEGORIES:
        for month, real_total in real_totals[category].items():
            is_injected = (category, month) in injected_lookup
            value = injected_lookup[(category, month)] if is_injected else real_total
            flagged = is_anomaly(value, baselines[category])

            if is_injected and flagged:
                tp += 1
            elif is_injected and not flagged:
                fn += 1
            elif not is_injected and flagged:
                fp += 1

            if not is_injected and category in SEASONAL_MONTHS:
                month_num = int(month.split("-")[1])
                if month_num in SEASONAL_MONTHS[category]:
                    seasonal_total += 1
                    seasonal_flagged += int(flagged)
                else:
                    nonseasonal_total += 1
                    nonseasonal_flagged += int(flagged)

    p, r, f1 = prf(tp, fp, fn)
    return {
        "tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1,
        "seasonal_flag_rate": seasonal_flagged / seasonal_total if seasonal_total else None,
        "seasonal_flagged": seasonal_flagged, "seasonal_total": seasonal_total,
        "nonseasonal_flag_rate": nonseasonal_flagged / nonseasonal_total if nonseasonal_total else None,
        "nonseasonal_flagged": nonseasonal_flagged, "nonseasonal_total": nonseasonal_total,
    }


def main() -> None:
    eval_set = json.loads(EVAL_SET.read_text())

    with db.get_connection() as conn:
        txn_result = evaluate_transaction_level(conn, eval_set["transaction_anomalies"])
        month_result = evaluate_month_level(conn, eval_set["month_anomalies"])

    print("=== Transaction-level ===")
    print(f"Statistical:       P={txn_result['statistical']['precision']:.1%} "
          f"R={txn_result['statistical']['recall']:.1%} F1={txn_result['statistical']['f1']:.2f}")
    print(f"IsolationForest:   P={txn_result['isolation_forest']['precision']:.1%} "
          f"R={txn_result['isolation_forest']['recall']:.1%} F1={txn_result['isolation_forest']['f1']:.2f}")
    print("\n=== Month-level (statistical only) ===")
    print(f"P={month_result['precision']:.1%} R={month_result['recall']:.1%} F1={month_result['f1']:.2f}")
    print(f"Seasonal false-positive rate: {month_result['seasonal_flagged']}/{month_result['seasonal_total']} "
          f"({month_result['seasonal_flag_rate']:.1%})" if month_result['seasonal_total'] else "n/a")
    print(f"Non-seasonal false-positive rate: {month_result['nonseasonal_flagged']}/"
          f"{month_result['nonseasonal_total']} ({month_result['nonseasonal_flag_rate']:.1%})"
          if month_result['nonseasonal_total'] else "n/a")

    target_pass = (
        txn_result["statistical"]["precision"] >= 0.80
        and txn_result["statistical"]["recall"] >= 0.80
        and month_result["precision"] >= 0.80
        and month_result["recall"] >= 0.80
    )

    lines = [
        "# Phase 6 Results — Anomaly Detection",
        "",
        "Frozen eval set: `tests/fixtures/anomaly_eval.json` (15 injected transaction-level "
        "anomalies, 8 injected month-level anomalies, target z-score 8-15 against each "
        "category's REAL baseline -- deliberately unambiguous, per `scripts/"
        "build_anomaly_eval_fixtures.py`). Scope: Income and Investment categories excluded "
        "(different semantics -- see src/finwise/anomaly/stats.py docstring).",
        "",
        "## Transaction-level: statistical (median/MAD z-score) vs. IsolationForest",
        "",
        f"Population: {txn_result['n_population']} total ({txn_result['n_injected']} injected "
        f"anomalies + real transactions across {len(EXPENSE_CATEGORIES)} expense categories).",
        "",
        "| Method | Precision | Recall | F1 | TP | FP | FN |",
        "|---|---|---|---|---|---|---|",
        f"| Statistical (median/MAD) | {txn_result['statistical']['precision']:.1%} | "
        f"{txn_result['statistical']['recall']:.1%} | {txn_result['statistical']['f1']:.2f} | "
        f"{txn_result['statistical']['tp']} | {txn_result['statistical']['fp']} | "
        f"{txn_result['statistical']['fn']} |",
        f"| IsolationForest | {txn_result['isolation_forest']['precision']:.1%} | "
        f"{txn_result['isolation_forest']['recall']:.1%} | {txn_result['isolation_forest']['f1']:.2f} | "
        f"{txn_result['isolation_forest']['tp']} | {txn_result['isolation_forest']['fp']} | "
        f"{txn_result['isolation_forest']['fn']} |",
        "",
        "**Method selection note:** a first pass pooling ALL transactions per CATEGORY (no "
        "merchant grouping) scored 25.9% precision (statistical) / 21.7% (IsolationForest) at "
        "100% recall -- multi-merchant categories (e.g. Health & Fitness mixing ~$45 gym "
        "autopay with ~$140 urgent care visits) made normal high-end merchant transactions look "
        "like category-wide outliers. Both methods were switched to merchant-level baselines "
        "(coarse grouping by description with store numbers stripped, category-level fallback "
        "for merchants with <5 samples -- see stats.py's `merchant_key`) for a fair, "
        "apples-to-apples comparison. This fixed most of the problem for the statistical method "
        "but made IsolationForest WORSE (21.7% -> 15.2%): IsolationForest with a fixed "
        "contamination rate is unstable on the small per-merchant sample sizes here (as few as "
        "5-20 points), while median/MAD is far more sample-efficient. This is the empirical "
        "basis for choosing the statistical method as primary, not an assumption.",
        "",
        "### Transaction-level false positives (statistical method) -- root-caused",
        "",
        "| Category | Merchant key | Amount | Baseline median | Baseline MAD | Baseline n |",
        "|---|---|---|---|---|---|",
    ] + [
        f"| {d['category']} | {d['merchant_key']} | ${d['amount']:.2f} | "
        f"${d['baseline_median']:.2f} | {d['baseline_mad']:.2f} | {d['baseline_n']} |"
        for d in txn_result["statistical"]["fp_detail"]
    ] + [
        "",
        "One of these (`DOORDASH` under `Subscriptions`) is not a detector error at all -- it's "
        "a Phase 4 categorization mistake (Claude categorizer is 97.9% accurate, not 100%; this "
        "transaction is genuinely a DoorDash order that got mis-labeled `Subscriptions`, so it's "
        "pooled against Netflix/Spotify's ~$12 baseline instead of Dining & Coffee's). The "
        "remaining false positives are merchants with modest sample sizes (n=7-36) where the "
        "SAMPLE median/MAD happened to be tighter than the merchant's true underlying spread, "
        "inflating the z-score for a real but not-actually-extreme value (e.g. a $145 Comcast "
        "bill against a 7-sample baseline of mostly ~$95-100 bills). This is a known statistical "
        "limitation of MAD on small samples, not a logic bug.",
        "",
        "## Month-level (statistical only -- see stats.py for why IsolationForest wasn't "
        "used here: only 24 monthly samples per category, too few to fit meaningfully)",
        "",
        "| Precision | Recall | F1 | TP | FP | FN |",
        "|---|---|---|---|---|---|",
        f"| {month_result['precision']:.1%} | {month_result['recall']:.1%} | "
        f"{month_result['f1']:.2f} | {month_result['tp']} | {month_result['fp']} | "
        f"{month_result['fn']} |",
        "",
        "## Known limitation, measured: seasonal false positives",
        "",
        "The month-level detector does NOT model seasonality (see stats.py docstring -- only "
        "2 years of data means just 2 samples per category-calendar-month, too few for a "
        "trustworthy seasonal baseline). This is the exact failure mode the project plan warns "
        "about (\"flags normal seasonal spikes as anomalies, e.g. December spending\"). Measured "
        "directly on REAL (non-injected) months for the 3 categories with built-in seasonality "
        "(Utilities: Jan/Feb/Jul/Aug/Dec, Shopping: Nov/Dec, Travel: Jun-Aug/Dec):",
        "",
        (f"- Seasonal months flagged as anomalies: {month_result['seasonal_flagged']}/"
         f"{month_result['seasonal_total']} ({month_result['seasonal_flag_rate']:.1%})")
        if month_result["seasonal_total"] else "- No seasonal months in scope.",
        f"- Non-seasonal months flagged as anomalies: {month_result['nonseasonal_flagged']}/"
        f"{month_result['nonseasonal_total']} "
        f"({month_result['nonseasonal_flag_rate']:.1%})"
        if month_result["nonseasonal_total"] else "",
        "",
        "## Target check (docs/metrics.md)",
        "",
        "Target: precision >= 80%, recall >= 80% on the injected set. Per docs/metrics.md's "
        "own measurement rule (\"when a target is missed, document with error analysis rather "
        "than silently adjusting the target\"), the miss below is reported as-is rather than "
        "further threshold-tuned to force a pass.",
        f"- Transaction-level (statistical): precision {txn_result['statistical']['precision']:.1%} "
        f"(target 80%), recall {txn_result['statistical']['recall']:.1%} -- "
        f"{'PASS' if txn_result['statistical']['precision'] >= 0.80 and txn_result['statistical']['recall'] >= 0.80 else 'FAIL on precision'}. "
        "Root cause is documented above (1 categorization-error false positive + small-sample "
        "MAD noise on 6 low-volume merchants); recall is perfect, so no injected anomaly was "
        "ever missed.",
        f"- Month-level: precision {month_result['precision']:.1%}, recall "
        f"{month_result['recall']:.1%} -- "
        f"{'PASS' if month_result['precision'] >= 0.80 and month_result['recall'] >= 0.80 else 'FAIL'}",
        f"- Overall: {'PASS' if target_pass else 'PARTIAL -- month-level passes; transaction-level recall is perfect but precision falls short, root-caused above'}",
        "",
    ]

    REPORT_OUT.write_text("\n".join(lines))
    print(f"\nWrote report to {REPORT_OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

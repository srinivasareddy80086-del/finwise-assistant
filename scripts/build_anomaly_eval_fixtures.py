"""
Phase 6 — build the frozen injected-anomaly eval set, per the project plan:
"inject a few known synthetic anomalies into your test data and confirm the
system catches them (precision/recall on a controlled test)."

Two separate injected sets, matching the plan's "flag transactions or
months":
  - transaction_anomalies: individually oversized single transactions
    (target z-score 8-15 against that category's REAL baseline -- deliberately
    unambiguous, not borderline, since the point is to check the detector
    catches clear cases, not to probe the exact threshold boundary).
  - month_anomalies: (category, month) aggregate spend totals far above that
    category's REAL monthly baseline.

Baselines are computed from the real, un-injected data in finwise.db so the
injected values are calibrated against genuine historical behavior. Values
themselves are frozen to JSON (not just regenerated from a fixed seed on
every run) so the eval set is a stable, reviewable artifact -- same
"frozen before tuning" principle as every other phase's eval set.

Run ONCE. Refuses to overwrite an existing frozen fixture.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402
from finwise.anomaly.stats import (  # noqa: E402
    EXPENSE_CATEGORIES,
    MONTHS,
    monthly_baseline,
    transaction_baseline,
)

OUT_PATH = REPO_ROOT / "tests" / "fixtures" / "anomaly_eval.json"
SEED = 123
N_TXN_ANOMALIES = 15
N_MONTH_ANOMALIES = 8
TARGET_Z_RANGE = (8.0, 15.0)  # deliberately unambiguous, not borderline


def injected_value(baseline_median: float, baseline_mad: float, target_z: float) -> float:
    safe_mad = max(baseline_mad, abs(baseline_median) * 0.01, 1e-6)
    return round(baseline_median + target_z * safe_mad / 0.6745, 2)


def main() -> None:
    if OUT_PATH.exists():
        print(f"{OUT_PATH.relative_to(REPO_ROOT)} already exists — frozen, not regenerating.")
        return

    rng = random.Random(SEED)

    with db.get_connection() as conn:
        txn_baselines = {c: transaction_baseline(conn, c) for c in EXPENSE_CATEGORIES}
        month_baselines = {c: monthly_baseline(conn, c) for c in EXPENSE_CATEGORIES}

    txn_anomalies = []
    for _ in range(N_TXN_ANOMALIES):
        category = rng.choice(EXPENSE_CATEGORIES)
        baseline = txn_baselines[category]
        target_z = rng.uniform(*TARGET_Z_RANGE)
        amount = injected_value(baseline.median, baseline.mad, target_z)
        date = f"{rng.choice(('2023', '2024'))}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
        txn_anomalies.append({
            "category": category, "amount": amount, "date": date, "target_z": round(target_z, 2),
        })

    month_anomalies = []
    for _ in range(N_MONTH_ANOMALIES):
        category = rng.choice(EXPENSE_CATEGORIES)
        month = rng.choice(MONTHS)
        baseline = month_baselines[category]
        target_z = rng.uniform(*TARGET_Z_RANGE)
        total = injected_value(baseline.median, baseline.mad, target_z)
        month_anomalies.append({
            "category": category, "month": month, "total": total, "target_z": round(target_z, 2),
        })

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(
        {"transaction_anomalies": txn_anomalies, "month_anomalies": month_anomalies}, indent=2,
    ))
    print(f"Wrote {N_TXN_ANOMALIES} transaction anomalies + {N_MONTH_ANOMALIES} month anomalies "
          f"to {OUT_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

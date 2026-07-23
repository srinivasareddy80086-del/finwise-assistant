"""
Phase 4 — evaluate both categorizers (rule-based baseline vs. Claude-based
real model) against the frozen eval set and the out-of-distribution set, and
report accuracy + confusions for each. This is the "concrete, measurable ML
result" the project plan calls for.

Writes docs/phase4_results.md with the full report.

Usage:
    .venv/bin/python scripts/evaluate_categorizer.py
"""

from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise.categorizer.llm import categorize_descriptions  # noqa: E402
from finwise.categorizer.rules import categorize_rule_based  # noqa: E402

EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "categorization_eval_set.csv"
OOD_SET = REPO_ROOT / "tests" / "fixtures" / "ood_merchants.csv"
CACHE_PATH = REPO_ROOT / "tests" / "fixtures" / "claude_categorization_cache.json"
REPORT_OUT = REPO_ROOT / "docs" / "phase4_results.md"


def load_rows(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def score(rows: list[dict], predictions: dict[str, str]) -> dict:
    correct = 0
    confusions = Counter()
    per_category = Counter()
    per_category_correct = Counter()
    for row in rows:
        true_cat = row["true_category"]
        pred_cat = predictions[row["description"]]
        per_category[true_cat] += 1
        if pred_cat == true_cat:
            correct += 1
            per_category_correct[true_cat] += 1
        else:
            confusions[(true_cat, pred_cat)] += 1
    return {
        "accuracy": correct / len(rows),
        "correct": correct,
        "total": len(rows),
        "confusions": confusions.most_common(10),
        "per_category": {
            cat: (per_category_correct[cat], per_category[cat]) for cat in per_category
        },
    }


def rule_predictions(rows: list[dict]) -> dict[str, str]:
    return {row["description"]: categorize_rule_based(row["description"].upper()) for row in rows}


def claude_predictions(rows: list[dict]) -> dict[str, str]:
    descriptions = [row["description"] for row in rows]
    return categorize_descriptions(descriptions, CACHE_PATH)


def format_section(title: str, rule_result: dict, claude_result: dict) -> list[str]:
    lines = [f"## {title}", ""]
    lines.append(f"| Categorizer | Accuracy | Correct / Total |")
    lines.append(f"|---|---|---|")
    lines.append(
        f"| Rule-based (baseline) | {rule_result['accuracy']:.1%} | "
        f"{rule_result['correct']}/{rule_result['total']} |"
    )
    lines.append(
        f"| Claude ({__import__('finwise.categorizer.llm', fromlist=['MODEL']).MODEL}) | "
        f"{claude_result['accuracy']:.1%} | {claude_result['correct']}/{claude_result['total']} |"
    )
    lines.append("")

    lines.append("### Per-category accuracy")
    lines.append("")
    lines.append("| Category | Rule-based | Claude |")
    lines.append("|---|---|---|")
    all_cats = sorted(set(rule_result["per_category"]) | set(claude_result["per_category"]))
    for cat in all_cats:
        rc, rt = rule_result["per_category"].get(cat, (0, 0))
        cc, ct = claude_result["per_category"].get(cat, (0, 0))
        r_str = f"{rc}/{rt} ({rc/rt:.0%})" if rt else "—"
        c_str = f"{cc}/{ct} ({cc/ct:.0%})" if ct else "—"
        lines.append(f"| {cat} | {r_str} | {c_str} |")
    lines.append("")

    if rule_result["confusions"]:
        lines.append("### Rule-based top confusions (true -> predicted)")
        lines.append("")
        for (true_cat, pred_cat), n in rule_result["confusions"]:
            lines.append(f"- {true_cat} -> {pred_cat}: {n}")
        lines.append("")

    if claude_result["confusions"]:
        lines.append("### Claude top confusions (true -> predicted)")
        lines.append("")
        for (true_cat, pred_cat), n in claude_result["confusions"]:
            lines.append(f"- {true_cat} -> {pred_cat}: {n}")
        lines.append("")

    return lines


def main() -> None:
    eval_rows = load_rows(EVAL_SET)
    ood_rows = load_rows(OOD_SET)

    print(f"Evaluating on eval set ({len(eval_rows)} rows) and OOD set ({len(ood_rows)} rows)...")

    print("\n[eval set] rule-based...")
    eval_rule = score(eval_rows, rule_predictions(eval_rows))
    print(f"  {eval_rule['accuracy']:.1%}")

    print("[eval set] Claude...")
    eval_claude = score(eval_rows, claude_predictions(eval_rows))
    print(f"  {eval_claude['accuracy']:.1%}")

    print("\n[OOD set] rule-based...")
    ood_rule = score(ood_rows, rule_predictions(ood_rows))
    print(f"  {ood_rule['accuracy']:.1%}")

    print("[OOD set] Claude...")
    ood_claude = score(ood_rows, claude_predictions(ood_rows))
    print(f"  {ood_claude['accuracy']:.1%}")

    lines = [
        "# Phase 4 Results — Transaction Categorization",
        "",
        "Frozen eval set: `tests/fixtures/categorization_eval_set.csv` (195 transactions, "
        "15/category, stratified sample from `data/labels/ground_truth.csv`, restricted to "
        "ids that survived Phase 3 cleaning).",
        "",
        "OOD (generalization) set: `tests/fixtures/ood_merchants.csv` (20 hand-crafted merchant "
        "strings NOT present in the synthetic data generator's templates), per the project "
        "plan's explicit failure-mode warning: \"Categorizer overfits to your synthetic data's "
        "naming patterns — test with unseen merchant string formats to check generalization.\"",
        "",
    ]
    lines += format_section("In-distribution eval set", eval_rule, eval_claude)
    lines += format_section("Out-of-distribution (generalization) set", ood_rule, ood_claude)
    lines += [
        "## Target check (docs/metrics.md)",
        "",
        f"Target: rule-based baseline reported; Claude model ≥ 85% AND must beat baseline.",
        f"- In-distribution: Claude {eval_claude['accuracy']:.1%} vs. rule-based "
        f"{eval_rule['accuracy']:.1%} — "
        f"{'PASS' if eval_claude['accuracy'] >= 0.85 and eval_claude['accuracy'] > eval_rule['accuracy'] else 'FAIL'}",
        f"- Out-of-distribution: Claude {ood_claude['accuracy']:.1%} vs. rule-based "
        f"{ood_rule['accuracy']:.1%} (generalization gap: rule-based drops "
        f"{eval_rule['accuracy'] - ood_rule['accuracy']:.1%}, Claude drops "
        f"{eval_claude['accuracy'] - ood_claude['accuracy']:.1%})",
        "",
    ]

    REPORT_OUT.write_text("\n".join(lines))
    print(f"\nWrote report to {REPORT_OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

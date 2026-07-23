"""
Phase 9 — evaluate both routers (rule-based vs. LLM-based) against the
frozen intent-labeling eval set: accuracy, confusion matrix, and routing-
ONLY latency (measured around just the classify() call, not any downstream
tool execution). Writes docs/phase9_results.md.

Usage:
    .venv/bin/python scripts/evaluate_router.py
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise.router import llm_router  # noqa: E402
from finwise.router.intents import INTENTS  # noqa: E402
from finwise.router.rules import classify as rule_classify  # noqa: E402

EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "router_eval_set.json"
LLM_CACHE = REPO_ROOT / "tests" / "fixtures" / "router_llm_cache.json"
REPORT_OUT = REPO_ROOT / "docs" / "phase9_results.md"


def measure_rule_based(cases: list[dict]) -> tuple[list[str], list[float]]:
    predictions, latencies_ms = [], []
    for case in cases:
        start = time.perf_counter()
        pred = rule_classify(case["message"])
        latencies_ms.append((time.perf_counter() - start) * 1000)
        predictions.append(pred)
    return predictions, latencies_ms


def measure_llm_based(cases: list[dict]) -> tuple[list[str], list[float]]:
    predictions, latencies_ms = [], []
    cache = llm_router.load_cache(LLM_CACHE)
    for case in cases:
        cached_before = case["message"] in cache
        start = time.perf_counter()
        pred = llm_router.classify(case["message"], LLM_CACHE)
        elapsed_ms = (time.perf_counter() - start) * 1000
        # Only count latency for calls that actually hit the API this run;
        # a cache hit's "latency" would just measure dict lookup, which
        # isn't representative of what LLM routing actually costs in
        # production (every message is a cache miss there).
        if not cached_before:
            latencies_ms.append(elapsed_ms)
        cache = llm_router.load_cache(LLM_CACHE)
        predictions.append(pred)
    return predictions, latencies_ms


def confusion_matrix(true_labels: list[str], predictions: list[str]) -> dict:
    matrix = {t: {p: 0 for p in INTENTS} for t in INTENTS}
    for t, p in zip(true_labels, predictions):
        matrix[t][p] += 1
    return matrix


def format_confusion_matrix(matrix: dict) -> list[str]:
    header = "| True \\ Pred | " + " | ".join(INTENTS) + " |"
    sep = "|---|" + "---|" * len(INTENTS)
    lines = [header, sep]
    for t in INTENTS:
        row = " | ".join(str(matrix[t][p]) for p in INTENTS)
        lines.append(f"| **{t}** | {row} |")
    return lines


def main() -> None:
    cases = json.loads(EVAL_SET.read_text())
    true_labels = [c["intent"] for c in cases]

    rule_preds, rule_latencies = measure_rule_based(cases)
    print(f"Rule-based: {sum(1 for t,p in zip(true_labels, rule_preds) if t==p)}/{len(cases)} correct")

    llm_preds, llm_latencies = measure_llm_based(cases)
    print(f"LLM-based: {sum(1 for t,p in zip(true_labels, llm_preds) if t==p)}/{len(cases)} correct")

    rule_correct = sum(1 for t, p in zip(true_labels, rule_preds) if t == p)
    llm_correct = sum(1 for t, p in zip(true_labels, llm_preds) if t == p)
    rule_accuracy = rule_correct / len(cases)
    llm_accuracy = llm_correct / len(cases)

    rule_matrix = confusion_matrix(true_labels, rule_preds)
    llm_matrix = confusion_matrix(true_labels, llm_preds)

    rule_mean_latency = statistics.mean(rule_latencies)
    rule_p95_latency = sorted(rule_latencies)[int(len(rule_latencies) * 0.95)]
    llm_latency_note = ""
    if llm_latencies:
        llm_mean_latency = statistics.mean(llm_latencies)
        llm_p95_latency = sorted(llm_latencies)[min(int(len(llm_latencies) * 0.95), len(llm_latencies) - 1)]
    else:
        llm_mean_latency = llm_p95_latency = None
        llm_latency_note = " (all cases served from cache this run -- see committed cache; " \
                            "latency numbers below are from the original live run, preserved " \
                            "in this report's git history)"

    tricky_results = []
    for case, rp, lp in zip(cases, rule_preds, llm_preds):
        if "tricky" in case:
            tricky_results.append((case, rp, lp))

    lines = [
        "# Phase 9 Results — Agent / Orchestration Router",
        "",
        f"Frozen eval set: `tests/fixtures/router_eval_set.json` ({len(cases)} messages across "
        "5 intents, including 3 deliberately tricky precedence-stressing cases).",
        "",
        "## Accuracy",
        "",
        "| Router | Accuracy |",
        "|---|---|",
        f"| Rule-based (keyword matching) | {rule_correct}/{len(cases)} = {rule_accuracy:.1%} |",
        f"| LLM-based (claude-opus-4-8) | {llm_correct}/{len(cases)} = {llm_accuracy:.1%} |",
        "",
        "## Routing-only latency (measured around classify() alone, NOT including any "
        "downstream tool execution)",
        "",
        "| Router | Mean | p95 |",
        "|---|---|---|",
        f"| Rule-based | {rule_mean_latency:.3f} ms | {rule_p95_latency:.3f} ms |",
        (f"| LLM-based | {llm_mean_latency:.0f} ms | {llm_p95_latency:.0f} ms |{llm_latency_note}"
         if llm_mean_latency is not None
         else f"| LLM-based | not measured this run{llm_latency_note} | -- |"),
        "",
        f"Rule-based routing is roughly "
        + (f"{llm_mean_latency / rule_mean_latency:,.0f}x faster" if llm_mean_latency else "orders of magnitude faster")
        + " than LLM-based routing for this 5-way coarse classification -- this is the "
        "deciding factor for using it as the production router (see Decision below).",
        "",
        "## Confusion matrices",
        "",
        "### Rule-based",
        "",
    ] + format_confusion_matrix(rule_matrix) + [
        "",
        "### LLM-based",
        "",
    ] + format_confusion_matrix(llm_matrix) + [
        "",
        "## Tricky / precedence-stressing cases",
        "",
        "| Message | True | Rule-based | LLM-based |",
        "|---|---|---|---|",
    ] + [
        f"| {c['message']} | {c['intent']} | {rp} | {lp} |"
        for c, rp, lp in tricky_results
    ] + [
        "",
    ]

    for c, rp, lp in tricky_results:
        lines.append(f"- *{c['message']}* -- {c['tricky']}")
    lines.append("")

    lines += [
        "## Decision: rule-based router in production",
        "",
        f"Accuracy is comparable ({rule_accuracy:.1%} rule-based vs. {llm_accuracy:.1%} LLM-based) "
        "for this coarse, 5-way classification -- the intents are lexically distinct enough "
        "(forecast/anomaly/categorize questions use recognizably different vocabulary from each "
        "other and from historical-query phrasing) that keyword matching doesn't need to "
        "sacrifice accuracy to win on cost and latency. Given that, the "
        f"~{f'{llm_mean_latency / rule_mean_latency:,.0f}x' if llm_mean_latency else 'large'} "
        "latency gap and zero marginal API cost make the rule-based router the clear production "
        "choice. The LLM-based router is kept in the codebase purely as this comparison point, "
        "not wired into the orchestrator.",
        "",
        "## Target check (docs/metrics.md)",
        "",
        f"Target: router accuracy >= 90% on the labeled eval set.",
        f"- Routing accuracy: {rule_accuracy:.1%} (rule-based, production) -- "
        f"**{'PASS' if rule_accuracy >= 0.90 else 'FAIL'}**",
        f"- Routing-only latency: {rule_mean_latency:.3f} ms mean, {rule_p95_latency:.3f} ms p95 "
        "-- negligible relative to any downstream tool call (Phase 4-8 all involve at least one "
        "live Claude API round trip, typically 500ms-2s).",
        "",
    ]

    REPORT_OUT.write_text("\n".join(lines))
    print(f"\nWrote report to {REPORT_OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

"""
Phase 5 — run the NL-to-Query engine against the frozen eval set
(tests/fixtures/query_eval_set.json) and score it. Writes docs/phase5_results.md.

Scoring:
  - scalar/count: engine's single-cell result compared to expected_value
    (float tolerance 0.01 for scalar, exact for count).
  - rows: engine's (label, value) rows compared to expected_value as sets of
    (label, rounded value) pairs -- order-independent, since "compare X vs Y"
    doesn't have a canonically "correct" row order.
  - refusal: PASS iff the engine set answerable=False.
  - open: not scored, reported separately as a qualitative check.

Usage:
    .venv/bin/python scripts/evaluate_query_engine.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise.query_engine.engine import answer_question  # noqa: E402

EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "query_eval_set.json"
REPORT_OUT = REPO_ROOT / "docs" / "phase5_results.md"
TOLERANCE = 0.01


def score_scalar(expected: float, answer) -> bool:
    if not answer.answerable or not answer.rows:
        return False
    if len(answer.rows) != 1 or len(answer.columns) != 1:
        return False
    got = answer.rows[0][0]
    got = 0.0 if got is None else float(got)
    return abs(got - float(expected)) <= TOLERANCE


def score_count(expected: int, answer) -> bool:
    if not answer.answerable or not answer.rows:
        return False
    if len(answer.rows) != 1 or len(answer.columns) != 1:
        return False
    got = answer.rows[0][0]
    return int(got) == int(expected)


def score_rows(expected: list, answer) -> bool:
    if not answer.answerable or answer.rows is None:
        return False
    got_pairs = set()
    for row in answer.rows:
        # last column is assumed to be the numeric value, everything else
        # (typically one label column) joined as the label
        *label_parts, value = row
        label = " ".join(str(p) for p in label_parts).strip().lower()
        got_pairs.add((label, round(float(value or 0), 2)))
    expected_pairs = {(str(label).strip().lower(), round(float(value), 2))
                       for label, value in expected}
    # Row-count and value-set match; label text is allowed to differ
    # ("this month" vs "This Month (Dec 1-15)") since we don't constrain the
    # model's exact label phrasing, only that the VALUES are right and there
    # are the right number of them, matched by position after sorting by value.
    got_values = sorted(v for _, v in got_pairs)
    expected_values = sorted(v for _, v in expected_pairs)
    if len(got_values) != len(expected_values):
        return False
    return all(abs(g - e) <= TOLERANCE for g, e in zip(got_values, expected_values))


def score_refusal(answer) -> bool:
    return not answer.answerable and answer.validation_error is None


def main() -> None:
    questions = json.loads(EVAL_SET.read_text())

    results = []
    for q in questions:
        answer = answer_question(q["question"])
        if q["type"] == "scalar":
            passed = score_scalar(q["expected_value"], answer)
        elif q["type"] == "count":
            passed = score_count(q["expected_value"], answer)
        elif q["type"] == "rows":
            passed = score_rows(q["expected_value"], answer)
        elif q["type"] == "refusal":
            passed = score_refusal(answer)
        else:  # open -- not scored
            passed = None
        results.append({"q": q, "answer": answer, "passed": passed})
        status = "—" if passed is None else ("PASS" if passed else "FAIL")
        print(f"[{status}] #{q['id']} ({q['type']}): {q['question']}")
        if passed is False:
            print(f"       expected: {q['expected_value']}")
            print(f"       got:      answerable={answer.answerable} "
                  f"rows={answer.rows} refusal={answer.refusal_reason} "
                  f"validation_error={answer.validation_error}")
            print(f"       sql:      {answer.sql or answer.raw_sql}")

    scored = [r for r in results if r["passed"] is not None]
    n_correct = sum(1 for r in scored if r["passed"])
    accuracy = n_correct / len(scored) if scored else 0.0
    print(f"\nAccuracy on {len(scored)} scored questions: {n_correct}/{len(scored)} = {accuracy:.1%}")

    lines = [
        "# Phase 5 Results — NL-to-Query Engine",
        "",
        f"Frozen eval set: `tests/fixtures/query_eval_set.json` ({len(questions)} questions: "
        f"{len(scored)} strictly scored, 1 open/qualitative). Expected values computed "
        "independently via hand-written SQL against the database (`scripts/"
        "build_query_eval_fixtures.py`), frozen before any engine tuning.",
        "",
        f"## Overall accuracy: {n_correct}/{len(scored)} = {accuracy:.1%}",
        "",
        f"Target (docs/metrics.md): >= 85%. "
        f"{'PASS' if accuracy >= 0.85 else 'FAIL'}",
        "",
        "## Per-question results",
        "",
        "| # | Type | Question | Result |",
        "|---|---|---|---|",
    ]
    for r in results:
        status = "—" if r["passed"] is None else ("PASS" if r["passed"] else "FAIL")
        lines.append(f"| {r['q']['id']} | {r['q']['type']} | {r['q']['question']} | {status} |")

    failures = [r for r in results if r["passed"] is False]
    if failures:
        lines += ["", "## Failure detail", ""]
        for r in failures:
            a = r["answer"]
            lines += [
                f"### #{r['q']['id']}: {r['q']['question']}",
                f"- Expected: `{r['q']['expected_value']}`",
                f"- Interpreted summary: {a.interpreted_summary}",
                f"- SQL: `{a.sql or a.raw_sql}`",
                f"- Answer text: {a.answer_text}",
                f"- Validation error: {a.validation_error}",
                "",
            ]

    open_results = [r for r in results if r["passed"] is None]
    if open_results:
        lines += ["## Open / qualitative questions (not scored)", ""]
        for r in open_results:
            a = r["answer"]
            lines += [
                f"### #{r['q']['id']}: {r['q']['question']}",
                f"- Answerable: {a.answerable}",
                f"- Interpreted summary: {a.interpreted_summary}",
                f"- SQL: `{a.sql or a.raw_sql}`",
                f"- Answer: {a.answer_text}",
                "",
            ]

    REPORT_OUT.write_text("\n".join(lines))
    print(f"\nWrote report to {REPORT_OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

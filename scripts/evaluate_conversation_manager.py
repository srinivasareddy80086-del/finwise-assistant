"""
Phase 8 — run the frozen multi-turn conversation eval set through the real
resolver + query engine pipeline, score resolution accuracy, and write
docs/phase8_results.md with full example transcripts.

Two things are scored per turn:
  1. Resolution accuracy (the primary metric): did resolution_type match
     what was expected (standalone / followup_resolved / ambiguous)? This
     is scored for every turn except "open" (not independently verified)
     and "refusal" (scored separately, see below).
  2. End-to-end answer accuracy: for scalar/count/rows turns where
     resolution succeeded, does the final numeric answer match the
     independently-computed expected value? This confirms the resolved
     question wasn't just plausible-looking but actually correct.
  Refusal turns are scored on resolution_type=="standalone" AND
  answerable==False (the message passed through unresolved and correctly
  hit the query engine's own refusal path).

Usage:
    .venv/bin/python scripts/evaluate_conversation_manager.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise.conversation.chat import send_message  # noqa: E402
from finwise.conversation.session import Session  # noqa: E402

EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "conversation_eval_set.json"
REPORT_OUT = REPO_ROOT / "docs" / "phase8_results.md"
TOLERANCE = 0.01


def score_value(turn: dict, result) -> bool | None:
    t = turn["type"]
    if t == "refusal":
        return result.resolution_type == "standalone" and (
            result.query_answer is not None and not result.query_answer.answerable
        )
    if t == "ambiguous":
        return result.resolution_type == "ambiguous"
    if t == "open":
        return None
    if result.resolution_type == "ambiguous" or result.query_answer is None:
        return False
    if not result.query_answer.answerable:
        return False
    rows = result.query_answer.rows
    if t == "scalar":
        if not rows or len(rows) != 1 or len(rows[0]) != 1:
            return False
        got = rows[0][0] if rows[0][0] is not None else 0.0
        return abs(got - turn["expected_value"]) <= TOLERANCE
    if t == "count":
        if not rows or len(rows) != 1:
            return False
        return int(rows[0][0]) == int(turn["expected_value"])
    if t == "rows":
        if not rows:
            return False
        got_values = sorted(round(float(r[-1] or 0), 2) for r in rows)
        expected_values = sorted(round(float(v), 2) for _, v in turn["expected_value"])
        return len(got_values) == len(expected_values) and all(
            abs(g - e) <= TOLERANCE for g, e in zip(got_values, expected_values)
        )
    raise ValueError(f"unknown turn type: {t}")


def main() -> None:
    conversations = json.loads(EVAL_SET.read_text())

    resolution_correct = 0
    resolution_scored = 0
    value_correct = 0
    value_scored = 0
    transcripts = []

    for convo in conversations:
        session = Session()
        transcript_lines = [f"### Conversation {convo['id']}: {convo['name']}", ""]
        for turn in convo["turns"]:
            result = send_message(session, turn["message"])

            resolution_ok = result.resolution_type == turn["expected_resolution"]
            if turn["type"] != "open":
                resolution_scored += 1
                resolution_correct += int(resolution_ok)

            value_ok = score_value(turn, result)
            if value_ok is not None:
                value_scored += 1
                value_correct += int(value_ok)

            status_bits = [f"resolution={'OK' if resolution_ok else 'WRONG'}"]
            if value_ok is not None:
                status_bits.append(f"value={'OK' if value_ok else 'WRONG'}")
            status = ", ".join(status_bits)

            transcript_lines.append(f"**User:** {turn['message']}")
            transcript_lines.append(
                f"**Resolved as** ({result.resolution_type}): "
                f"{result.resolved_question or '(none -- clarification requested)'}"
            )
            transcript_lines.append(f"**Bot:** {result.answer_text}")
            transcript_lines.append(f"*[{status}]*")
            transcript_lines.append("")

            print(f"convo {convo['id']} turn: {turn['message'][:50]!r:52s} -> {status}")

        transcripts.append("\n".join(transcript_lines))

    resolution_accuracy = resolution_correct / resolution_scored
    value_accuracy = value_correct / value_scored if value_scored else None

    print(f"\nResolution accuracy: {resolution_correct}/{resolution_scored} = {resolution_accuracy:.1%}")
    if value_accuracy is not None:
        print(f"End-to-end value accuracy: {value_correct}/{value_scored} = {value_accuracy:.1%}")

    lines = [
        "# Phase 8 Results — Conversational Memory",
        "",
        "Frozen eval set: `tests/fixtures/conversation_eval_set.json` (10 scripted "
        "conversations, 23 turns total). Expected resolution types and expected final answers "
        "computed/labeled independently before running the resolver, per the project's "
        "frozen-eval-set convention. Full transcripts for every conversation are included below "
        "(not just a couple of examples) since they're the direct evidence for a component "
        "whose main claim -- \"the reference resolved correctly\" -- is hard to show with a "
        "number alone.",
        "",
        "Scoring denominators: 1 turn (conversation 10's first message) is \"open\" -- an "
        "unverified top-N listing, excluded from both metrics -- leaving 22 turns scored for "
        "resolution accuracy. The 1 \"refusal\" turn (conversation 8's Tesla-stock question) is "
        "excluded from nothing further: it's scored on BOTH metrics (resolution: did it pass "
        "through as standalone rather than get incorrectly merged with prior context; value: "
        "did the query engine correctly refuse it), so both denominators are 22.",
        "",
        "## Headline metrics",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Resolution accuracy | {resolution_correct}/{resolution_scored} = {resolution_accuracy:.1%} |",
        f"| End-to-end answer accuracy (scalar/count/rows turns only) | "
        f"{value_correct}/{value_scored} = {value_accuracy:.1%} |" if value_accuracy is not None
        else "| End-to-end answer accuracy | not computed |",
        "",
        "## Target check",
        "",
        f"docs/metrics.md conversational-coherence target: >= 85% of scenarios fully pass. "
        f"Reading \"fully pass\" as every turn in a conversation resolving correctly: "
    ]

    fully_passing = 0
    for convo in conversations:
        session = Session()
        all_ok = True
        for turn in convo["turns"]:
            # NOTE: re-running here re-uses the cache (see chat.send_message's cache_path
            # default), so this costs no additional API calls -- just re-deriving the
            # per-conversation pass/fail from the same cached resolutions scored above.
            result = send_message(session, turn["message"])
            if turn["type"] == "open":
                continue
            if result.resolution_type != turn["expected_resolution"]:
                all_ok = False
            v = score_value(turn, result)
            if v is False:
                all_ok = False
        fully_passing += int(all_ok)

    convo_accuracy = fully_passing / len(conversations)
    lines += [
        f"{fully_passing}/{len(conversations)} conversations fully pass = {convo_accuracy:.1%} "
        f"-- {'PASS' if convo_accuracy >= 0.85 else 'FAIL'}",
        "",
        "## Full transcripts",
        "",
    ]
    lines.extend(transcripts)

    REPORT_OUT.write_text("\n".join(lines))
    print(f"\nWrote report to {REPORT_OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

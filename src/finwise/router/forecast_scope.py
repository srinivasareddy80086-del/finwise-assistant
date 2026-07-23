"""
Phase 10b — Claude-based check for whether a FORECAST-routed message is
within what Phase 7's forecaster actually supports (a single 1-month-ahead
spend or net-cash-flow projection).

Replaces an earlier regex/keyword-list approach (goal words like
"millionaire"/"retire", explicit "in N months/years" patterns) that turned
out to be the same failure class as the original bug it was meant to fix --
under-generalizing, not solved. Paraphrases like "how much will I have
saved by 2030" (a calendar year, not "in N years") or "will I hit financial
independence eventually" (no keyword, no number at all) slipped straight
through a pattern list and reached the forecaster silently. See
docs/phase10_results.md for the specific pass/fail evidence that motivated
this rewrite.

Mirrors src.finwise.query_engine.translator's already-established pattern:
Claude decides in/out of scope with a stated reason, structured JSON output,
disk-cached by message text -- one extra live call for FORECAST-routed
messages specifically (not a change to top-level routing, which stays
rule-based per Phase 9's latency-driven decision; this is a narrower,
within-branch scope check, not a general-purpose LLM router).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from finwise.privacy.logging_config import get_logger

MODEL = "claude-opus-4-8"
_LOGGER = get_logger("finwise.router.forecast_scope")

_SYSTEM_PROMPT = """\
You check whether a forecast-related question can be answered by a simple \
system that ONLY EVER projects a SINGLE month ahead -- either total \
spending or net cash flow (income minus expenses) -- based on the user's \
own past transaction history. It has NO capability for:
- Any horizon longer than 1 month, however phrased: an explicit number of \
months/years, a future calendar year or date ("by 2030", "by next \
August"), or vague long-term framing ("eventually", "someday", "down the \
road").
- Net worth, savings/investment growth, or "how much will I have saved" \
questions -- these require compounding over time, not a single month's \
spend/cash-flow projection.
- Becoming rich/wealthy/a millionaire, financial independence, or \
retirement timelines, in ANY phrasing -- these are long-horizon goal \
questions, not a next-month projection, even if the word "retire" or \
"millionaire" never appears.
- Any goal-tracking concept beyond "what will next month look like."

Decide:
- in_scope=true: a plain next-month (or unspecified/implicitly-immediate) \
spend or net-cash-flow question this system CAN answer.
- in_scope=false: anything matching the unsupported list above, however \
it's worded -- judge the INTENT, not just presence of specific keywords or \
numbers.

If in_scope=false, give a short limitation_reason stating specifically \
what's out of range (e.g. "this asks about net worth by a specific future \
year, not a 1-month spend projection", "this asks about a long-term \
financial-independence goal, not next month's spending").
"""

_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "in_scope": {"type": "boolean"},
        "limitation_reason": {"type": "string"},
    },
    "required": ["in_scope", "limitation_reason"],
    "additionalProperties": False,
}


@dataclass
class ForecastScope:
    in_scope: bool
    limitation_reason: str


def _get_client() -> anthropic.Anthropic:
    load_dotenv()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
        )
    return anthropic.Anthropic()


def load_cache(cache_path: Path) -> dict[str, dict]:
    if cache_path.exists():
        return json.loads(cache_path.read_text())
    return {}


def save_cache(cache: dict[str, dict], cache_path: Path) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True))


def _classify_once(client: anthropic.Anthropic, message: str) -> dict:
    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=_SYSTEM_PROMPT,
        output_config={"format": {"type": "json_schema", "schema": _RESULT_SCHEMA}},
        messages=[{"role": "user", "content": message}],
    )
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def check_scope(
    message: str,
    cache_path: Path,
    client: anthropic.Anthropic | None = None,
) -> ForecastScope:
    cache = load_cache(cache_path)
    if message not in cache:
        if client is None:
            client = _get_client()
        try:
            cache[message] = _classify_once(client, message)
        except Exception:
            _LOGGER.exception("Forecast-scope classification API call failed for message=%r", message)
            raise
        save_cache(cache, cache_path)
    d = cache[message]
    _LOGGER.info(
        "Forecast scope checked message=%r in_scope=%s", message, d["in_scope"]
    )
    return ForecastScope(in_scope=d["in_scope"], limitation_reason=d["limitation_reason"])

"""
Phase 9 — LLM-based router, built ONLY as an empirical comparison point for
the rule-based router (src.finwise.router.rules), same pattern as Phase 4's
rule-baseline-vs-Claude-model and Phase 6's statistical-vs-IsolationForest
comparisons. See docs/phase9_results.md for which one is actually used in
the orchestrator and why.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from finwise.router.intents import INTENT_DESCRIPTIONS, INTENTS

MODEL = "claude-opus-4-8"

_SYSTEM_PROMPT = (
    "You route a user's message in a personal finance chatbot to exactly one intent:\n\n"
    + "\n".join(f"- {name}: {desc}" for name, desc in INTENT_DESCRIPTIONS.items())
    + "\n\nReturn only the intent name."
)

_RESULT_SCHEMA = {
    "type": "object",
    "properties": {"intent": {"type": "string", "enum": INTENTS}},
    "required": ["intent"],
    "additionalProperties": False,
}


def _get_client() -> anthropic.Anthropic:
    load_dotenv()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
        )
    return anthropic.Anthropic()


def load_cache(cache_path: Path) -> dict[str, str]:
    if cache_path.exists():
        return json.loads(cache_path.read_text())
    return {}


def save_cache(cache: dict[str, str], cache_path: Path) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True))


def classify(
    message: str,
    cache_path: Path,
    client: anthropic.Anthropic | None = None,
) -> str:
    cache = load_cache(cache_path)
    if message not in cache:
        if client is None:
            client = _get_client()
        response = client.messages.create(
            model=MODEL,
            max_tokens=256,
            system=_SYSTEM_PROMPT,
            output_config={"format": {"type": "json_schema", "schema": _RESULT_SCHEMA}},
            messages=[{"role": "user", "content": message}],
        )
        text = next(b.text for b in response.content if b.type == "text")
        cache[message] = json.loads(text)["intent"]
        save_cache(cache, cache_path)
    return cache[message]

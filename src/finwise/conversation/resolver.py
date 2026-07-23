"""
Phase 8 — resolve a follow-up message (using conversation history) into a
standalone question the existing Phase 5 query engine can answer unchanged.

Scope: this resolver handles CROSS-TURN reference resolution only (category/
topic continuity -- "what about February?", "compare that to last year",
"how much did I spend on the top one?"). It deliberately does NOT re-solve
relative date phrases like "this month" -- src.finwise.query_engine.translator
already resolves those on its own with no history needed (see
schema_context.AS_OF_DATE), and duplicating that logic here would just be
two places that could disagree about what "last month" means.

One Claude call per message (matches Phase 5's translator: one live chat
message at a time, not a bulk job), structured JSON output, disk-cached by
(history, message) so repeated dev/test runs don't re-call the API.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from finwise.query_engine.schema_context import AS_OF_DATE

MODEL = "claude-opus-4-8"

_SYSTEM_PROMPT = f"""\
You resolve follow-up messages in a multi-turn conversation with a personal \
finance chatbot into a single, fully self-contained question -- one that \
could be understood with NO knowledge of the conversation history.

You'll be given the recent conversation history (prior user messages, what \
the bot understood each as, and what it answered) and the newest user \
message. Today's date, for context, is {AS_OF_DATE}.

Rules:
1. If the newest message is already a complete, standalone question with no \
reference to anything earlier in the conversation, set resolution_type= \
"standalone" and resolved_question = the message itself (lightly cleaned \
up if needed, otherwise verbatim).
2. If the newest message references prior context -- a category, timeframe, \
comparison, or a specific answer mentioned earlier ("what about February?", \
"how does that compare to last year?", "how much did I spend on the top \
one?") -- and the reference is UNAMBIGUOUS given the history, set \
resolution_type="followup_resolved" and resolved_question = a fully \
self-contained rewritten question that makes the reference explicit. Use \
the BOT'S ANSWERS in the history too, not just the questions -- e.g. if a \
prior answer named a specific category as "the top one," resolve a later \
reference to "the top one" using that named category.
3. If the reference is genuinely ambiguous -- two or more equally plausible \
referents exist in the history and nothing in the newest message \
disambiguates them -- set resolution_type="ambiguous", leave \
resolved_question as an empty string, and write a short, specific \
clarifying question in clarification_needed (e.g. "Did you mean compare \
dining or groceries spending to last year?"). Do NOT guess when genuinely \
ambiguous.
4. An irrelevant or off-topic prior turn (e.g. a refused investment-advice \
question) is not a valid referent -- look past it to the last RELEVANT \
turn when resolving a reference, do not let it block resolution.
5. Do not attempt to resolve relative date phrases like "this month" or \
"last month" yourself -- leave them as-is in resolved_question; a \
downstream component already handles those.
"""

_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "resolution_type": {
            "type": "string",
            "enum": ["standalone", "followup_resolved", "ambiguous"],
        },
        "resolved_question": {"type": "string"},
        "clarification_needed": {"type": "string"},
    },
    "required": ["resolution_type", "resolved_question", "clarification_needed"],
    "additionalProperties": False,
}


@dataclass
class Resolution:
    resolution_type: str
    resolved_question: str
    clarification_needed: str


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


def _resolve_once(client: anthropic.Anthropic, history_text: str, message: str) -> dict:
    user_content = f"Conversation history:\n{history_text}\n\nNewest user message: {message}"
    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=_SYSTEM_PROMPT,
        output_config={"format": {"type": "json_schema", "schema": _RESULT_SCHEMA}},
        messages=[{"role": "user", "content": user_content}],
    )
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def resolve(
    history_text: str,
    message: str,
    cache_path: Path,
    client: anthropic.Anthropic | None = None,
) -> Resolution:
    cache = load_cache(cache_path)
    key = f"{history_text}\n---\n{message}"
    if key not in cache:
        if client is None:
            client = _get_client()
        cache[key] = _resolve_once(client, history_text, message)
        save_cache(cache, cache_path)
    d = cache[key]
    return Resolution(
        resolution_type=d["resolution_type"],
        resolved_question=d["resolved_question"],
        clarification_needed=d["clarification_needed"],
    )

"""
Phase 4 — Claude-based categorizer: the "real model".

Design (see project README/tradeoff notes for the alternatives considered:
local embeddings + nearest-neighbor was the other option; Claude classification
was chosen per explicit project instruction to use live Claude calls for the
categorization phase, and for its semantic generalization to merchant strings
the rule-based baseline has never seen).

Cost/latency controls (per project instruction: minimize API calls, cache
results, never re-call for repeated test runs):
  - Batches many descriptions into a single request (default 40/request)
    instead of one call per transaction.
  - Caches every result to disk keyed by the exact description string, so
    re-running this module (dev iteration, tests, or re-running the full
    pipeline) only ever calls the API for descriptions not seen before.
  - Uses structured outputs (output_config.format = json_schema, with the
    category constrained to the fixed taxonomy via `enum`) so responses are
    guaranteed parseable and always a valid category -- no regex-scraping
    free text, no silent invalid-label leakage into the store.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from finwise.categorizer.taxonomy import CATEGORIES, CATEGORY_NAMES
from finwise.privacy.logging_config import get_logger

MODEL = "claude-opus-4-8"
_LOGGER = get_logger("finwise.categorizer")
# The original failure mode this was tuned around (large batches silently
# under-filling results) is now structurally prevented by _result_schema's
# `required` keys -- an incomplete response fails schema validation instead
# of quietly returning fewer items. 15 keeps API-call volume reasonable;
# see docs/phase4_results.md for accuracy at this setting.
DEFAULT_BATCH_SIZE = 15

_SYSTEM_PROMPT = (
    "You categorize personal bank transactions for a budgeting app. You will be "
    "given a numbered list of raw transaction description strings (as they "
    "literally appear on a bank/credit-card statement -- they may be abbreviated, "
    "in ALL CAPS, or contain merchant codes/reference numbers/store numbers/city "
    "state suffixes). For EACH one, assign exactly one category from this fixed "
    "taxonomy:\n\n"
    + "\n".join(f"- {name}: {desc}" for name, desc in CATEGORIES.items())
    + "\n\nRules:\n"
    "1. Identify the core merchant/brand name first and ignore trailing store "
    "numbers, branch codes, city/state suffixes, or transaction reference "
    "numbers -- they are never signal, only noise.\n"
    "2. Use your knowledge of common US statement abbreviations (e.g. "
    "\"WHOLEFDS\" = Whole Foods, \"CVS/PHARM\" = CVS Pharmacy, \"AMZN Mktp\" = "
    "Amazon) -- treat an abbreviated-but-recognizable brand exactly the same as "
    "the full name would be treated.\n"
    "3. Be consistent: two descriptions that share the same core merchant name "
    "(e.g. \"CVS PHARMACY 3120 SEATTLE WA\" and \"CVS PHARMACY 7705 SEATTLE "
    "WA\") MUST always receive the identical category -- decide from the "
    "merchant name alone, never from the specific digits or store number.\n"
    "4. Reserve \"Other\" for cases with genuinely no usable signal: blank "
    "text, generic POS text (\"POS PURCHASE\", \"DEBIT CARD PURCHASE\"), ATM/"
    "cash withdrawals, peer-to-peer payments (Venmo/Zelle/Cash App), wire fees, "
    "and paper checks. Do NOT use \"Other\" just because a brand is unfamiliar "
    "or abbreviated -- make your best inference from the merchant name first.\n\n"
    "Return one result per input index, in any order."
)

def _result_schema(n: int) -> dict:
    """Schema requiring a category for EVERY index 0..n-1.

    An array with minItems/maxItems can't express "exactly n" here -- the API
    only accepts 0 or 1 for those on array schemas. Instead this uses an
    object keyed by index string, with all n keys in `required`: object
    schemas DO support an arbitrary-length `required` list, so the model must
    supply every key or fail schema validation. This matters because a plain
    array schema let a batch return a well-formed but incomplete result
    (observed: 2 results for an 8-item batch, no error) -- those silently
    missing indices looked like legitimate "no match" output rather than the
    truncated response they actually were.
    """
    return {
        "type": "object",
        "properties": {
            str(i): {"type": "string", "enum": CATEGORY_NAMES} for i in range(n)
        },
        "required": [str(i) for i in range(n)],
        "additionalProperties": False,
    }


def load_cache(cache_path: Path) -> dict[str, str]:
    if cache_path.exists():
        return json.loads(cache_path.read_text())
    return {}


def save_cache(cache: dict[str, str], cache_path: Path) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True))


def _get_client() -> anthropic.Anthropic:
    load_dotenv()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
        )
    return anthropic.Anthropic()


def _categorize_batch_once(client: anthropic.Anthropic, descriptions: list[str]) -> dict[int, str]:
    numbered = "\n".join(f"{i}: {desc}" for i, desc in enumerate(descriptions))
    response = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=_SYSTEM_PROMPT,
        output_config={"format": {"type": "json_schema", "schema": _result_schema(len(descriptions))}},
        messages=[{"role": "user", "content": numbered}],
    )
    text = next(b.text for b in response.content if b.type == "text")
    parsed = json.loads(text)
    # schema `required` guarantees every "0".."n-1" key is present -- KeyError
    # here would mean the API accepted a response its own schema should have
    # rejected, which is worth a loud failure rather than a silent partial map.
    return {i: parsed[str(i)] for i in range(len(descriptions))}


def _categorize_batch(
    client: anthropic.Anthropic, descriptions: list[str], max_retries: int = 2,
) -> dict[int, str]:
    """One API call for up to len(descriptions) items. Returns {batch_index: category}.

    The schema (see _result_schema) requires a category for every index via
    JSON Schema `required`, so the API itself rejects an incomplete response
    rather than accepting a well-formed-but-partial one -- an earlier plain
    array-of-results schema let a batch return e.g. 2 results for an 8-item
    request with no error, and those silently missing indices looked like
    legitimate "no match" output rather than the truncated response they
    actually were. Retries are just for transient API flakiness now, not for
    covering up incomplete responses.

    NOTE: adaptive extended thinking was tried and rejected here. On an
    isolated 5-item diagnostic batch it fixed brand recognition, but on real
    8-15 item batches it caused a worse regression than the plain call. See
    docs/phase4_results.md for the numbers.
    """
    last_error: Exception | None = None
    for _ in range(max_retries + 1):
        try:
            return _categorize_batch_once(client, descriptions)
        except (KeyError, json.JSONDecodeError, anthropic.APIError) as e:
            last_error = e
    raise RuntimeError(
        f"Claude categorizer: batch of {len(descriptions)} failed after "
        f"{max_retries + 1} attempts ({last_error}). Descriptions: {descriptions}"
    )


def categorize_descriptions(
    descriptions: list[str],
    cache_path: Path,
    batch_size: int = DEFAULT_BATCH_SIZE,
    client: anthropic.Anthropic | None = None,
) -> dict[str, str]:
    """Return {description: category} for every description in the input,
    using and updating the on-disk cache. Only descriptions not already in
    the cache trigger an API call."""
    cache = load_cache(cache_path)
    unique_uncached = sorted({d for d in descriptions if d not in cache})

    if unique_uncached:
        if client is None:
            client = _get_client()
        n_calls = 0
        for start in range(0, len(unique_uncached), batch_size):
            batch = unique_uncached[start:start + batch_size]
            try:
                result = _categorize_batch(client, batch)  # raises if any index ends up missing
            except Exception:
                _LOGGER.exception(
                    "Categorization batch API call failed (batch_size=%d)", len(batch)
                )
                raise
            n_calls += 1
            for idx, category in result.items():
                cache[batch[idx]] = category
            save_cache(cache, cache_path)  # persist after every batch, not just at the end
        summary = (f"Claude categorizer: {n_calls} API call(s) for {len(unique_uncached)} "
                   f"uncached description(s); {len(descriptions) - len(unique_uncached)} served from cache.")
        print(f"  {summary}")
        _LOGGER.info(summary)
    else:
        summary = (f"Claude categorizer: all {len(descriptions)} description(s) served from "
                   f"cache (0 API calls).")
        print(f"  {summary}")
        _LOGGER.info(summary)

    return {d: cache[d] for d in descriptions}

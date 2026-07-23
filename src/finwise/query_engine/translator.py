"""
Phase 5 — NL question -> structured translation via Claude.

One API call per question (no batching: in production this engine answers
one live chat message at a time, unlike Phase 4's bulk categorization run).
Results are cached to disk keyed by the exact question text so repeated
dev/test runs never re-call the API for a question already translated --
same cost-control pattern as src.finwise.categorizer.llm.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from finwise.privacy.logging_config import get_logger
from finwise.query_engine.schema_context import AS_OF_DATE, SCHEMA_DESCRIPTION

MODEL = "claude-opus-4-8"
_LOGGER = get_logger("finwise.query_engine")

_SYSTEM_PROMPT = f"""\
You translate natural-language questions about a user's personal transaction
history into a single read-only SQLite SELECT query, for a budgeting app.

{SCHEMA_DESCRIPTION}
Rules:
1. Only ever produce a single SELECT statement against the `transactions`
   table. Never write INSERT/UPDATE/DELETE/DROP/PRAGMA/ATTACH or anything
   other than SELECT.
2. Use category values EXACTLY as given in the schema (case-sensitive).
   Never invent a category that isn't in the list.
3. If the question CANNOT be answered by querying this table -- investment,
   tax, insurance, legal, or retirement-planning advice, requests for
   external/real-time data (current stock prices, interest rates), or
   requests that require predicting the future (forecasting, "will I have
   enough saved by August") -- set answerable=false, leave sql as an empty
   string, and give a short refusal_reason. Do NOT attempt to approximate
   these with a query.
   - If this is a personalized-advice domain (investment/tax/insurance/
     legal/retirement) or a request for external data, leave
     alternative_data_offer as an empty string -- there's no relevant
     historical data to offer instead.
   - If instead this is a subjective/opinion question that ISN'T one of
     those advice domains (e.g. "is now a good time to spend more on X",
     "should I be worried about my spending trend") -- something you can't
     judge, but where a related FACTUAL number from their transaction
     history would genuinely help -- set alternative_data_offer to a short
     phrase describing that data (e.g. "report your grocery spending
     totals for any period", "compute your monthly spending trend"). Every
     such subjective decline MUST offer something concrete here; never
     leave it empty just because the question itself doesn't specify a
     timeframe or category.
4. If the question IS about this transaction history but the schema has no
   precise way to answer it (e.g. asking for "merchant" identity when only a
   raw `description` column with varying store numbers exists), still write
   a best-effort SQL query using available columns, set answerable=true, and
   note the limitation in interpreted_summary.
5. Always populate interpreted_summary with a one-sentence plain-English
   restatement of exactly what will be computed and over what date range --
   this is shown to the user alongside the answer so they can catch a
   misinterpreted question or timeframe, so be precise about the resolved
   dates (e.g. "Total spend in the Groceries category from 2023-01-01 to
   2023-01-31"), not vague ("your grocery spending").
6. Remember amount is SIGNED: negative = expense, positive = income. Any
   question about a dollar amount tied to an expense-type category or
   transaction -- total spend, average amount, per-transaction cost, etc.,
   regardless of the exact wording used -- should resolve to the positive
   spend magnitude via SUM(-amount)/AVG(-amount) WHERE amount < 0. Only use
   a plain signed SUM(amount)/AVG(amount) when the question is explicitly
   about net cash flow (spending AND income together) or explicitly asks for
   income.
7. When a question's terms directly match one of the category names in the
   taxonomy above (or an obvious synonym of one), filter by that category
   rather than inventing an ad-hoc condition. For example "total income"
   means category = 'Income' (per the taxonomy, Income = payroll/salary
   deposits) -- do NOT approximate it as "every transaction with a positive
   amount", since other categories (e.g. Investment dividend payouts) are
   also positive-amount rows but are not what a user means by "income".
"""

_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "answerable": {"type": "boolean"},
        "sql": {"type": "string"},
        "interpreted_summary": {"type": "string"},
        "refusal_reason": {"type": "string"},
        "alternative_data_offer": {"type": "string"},
    },
    "required": [
        "answerable", "sql", "interpreted_summary", "refusal_reason",
        "alternative_data_offer",
    ],
    "additionalProperties": False,
}


@dataclass
class Translation:
    answerable: bool
    sql: str
    interpreted_summary: str
    refusal_reason: str
    alternative_data_offer: str = ""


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


def _translate_once(client: anthropic.Anthropic, question: str) -> dict:
    response = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=_SYSTEM_PROMPT,
        output_config={"format": {"type": "json_schema", "schema": _RESULT_SCHEMA}},
        messages=[{"role": "user", "content": question}],
    )
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def translate(
    question: str,
    cache_path: Path,
    client: anthropic.Anthropic | None = None,
) -> Translation:
    cache = load_cache(cache_path)
    cache_hit = question in cache
    if not cache_hit:
        if client is None:
            client = _get_client()
        try:
            cache[question] = _translate_once(client, question)
        except Exception:
            _LOGGER.exception("Translation API call failed for question=%r", question)
            raise
        save_cache(cache, cache_path)
    d = cache[question]
    # Includes the generated SQL for a genuinely useful audit trail ("what
    # did the system actually run"). Safe to log even though generated SQL
    # can contain literal values like account identifiers (e.g. WHERE
    # account = 'credit_card_8823') -- get_logger()'s masking filter/
    # formatter applies to this line automatically, same as everywhere else.
    _LOGGER.info(
        "Translated question=%r answerable=%s cache_hit=%s sql=%r",
        question, d["answerable"], cache_hit, d.get("sql", ""),
    )
    return Translation(
        answerable=d["answerable"],
        sql=d["sql"],
        interpreted_summary=d["interpreted_summary"],
        refusal_reason=d["refusal_reason"],
        # .get(), not [...]: cache entries written before this field existed
        # don't have it -- defaulting to "" rather than invalidating the
        # whole cache (a live re-call for every prior question) for a
        # one-field schema addition.
        alternative_data_offer=d.get("alternative_data_offer", ""),
    )

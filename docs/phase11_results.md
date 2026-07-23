# Phase 11 Results — Privacy & Security

Before this phase, nothing in this project actually logged anything — every
script used `print()`. Phase 11 builds the first real logging
infrastructure (`src/finwise/privacy/logging_config.py`) with PII masking
applied automatically at the logging layer, not left to individual call
sites to remember (`src/finwise/privacy/masking.py`).

## Concrete before/after example

`src/finwise/router/orchestrator.py`'s `_run_anomaly_check()` logs every
flagged transaction, including its account — a real fraud/anomaly system
needs that for follow-up. This is the exact code that produced the example
below, run against the live `data/processed/finwise.db`:

**Raw input to the logger** (what the code passes to `logger.info(...)`,
using the real DB values):

```
Anomaly flagged: date=2023-11-26 account=credit_card_8823 category=Shopping amount=381.61 description=BESTBUY.COM 9671
```

**What actually reaches `logs/finwise.log`:**

```
2026-07-23 13:46:01,863 INFO finwise.anomaly: Anomaly flagged: date=2023-11-26 account=credit_card_**** category=Shopping amount=381.61 description=BESTBUY.COM 9671
```

`credit_card_8823` → `credit_card_****`. The account *type* is preserved
(useful for reading logs — "an anomaly on a credit card" vs. "on checking"
is meaningful), the identifying digits are not. This happens automatically
for every log call through `get_logger()` — masking is a property of the
logging infrastructure, not something `_run_anomaly_check()` (or any other
caller) has to remember to do.

## A real bug found while testing this: exception tracebacks bypassed the filter

The masking mechanism started as a single `logging.Filter` that rewrites
`record.msg`/`record.args`. Testing it directly against `logger.exception()`
(not just plain `logger.info()` calls) found a real gap: `logger.exception()`
appends the formatted traceback to the record *after* filtering, so a
secret embedded in an exception's message (e.g. `str(exc)` interpolated
into a log call) survived in the traceback portion even though the message
and args were correctly masked. A `logging.Filter` runs before formatting;
it can't see text a `Formatter` adds afterward.

Fixed by adding `PIIMaskingFormatter`, which masks the *complete* formatted
output string (message + args + traceback, all of it) rather than trying to
intercept every place a secret could enter a record. The Filter is kept too
(defense in depth, and it's cheap), but the Formatter is what actually
closes the gap — verified with a dedicated test
(`test_traceback_text_itself_is_masked_when_logged`) that raises a real
exception containing a fake API key and confirms it doesn't survive into
the logged traceback.

## Test evidence (confirmation, not just assertion)

`tests/test_privacy.py`, 19 tests, all passing:

| Area | What's verified |
|---|---|
| Account identifiers | `checking_4471` → `checking_****`, `credit_card_8823` → `credit_card_****`, both standalone and embedded in a realistic log line |
| Card-number-shaped digits | 13-19 digit runs (spaced or not) masked except last 4; short numbers (e.g. a 4-digit store code) correctly left alone |
| SSN-shaped strings | `123-45-6789` → `***-**-****`; non-SSN dash patterns untouched |
| Anthropic API keys | `sk-ant-...` masked to a fixed redaction marker |
| Logging filter integration | Masking applies automatically via `get_logger()` — both a pre-formatted message and `%s`-style interpolated args |
| **No secrets in logs or error traces** | A fake API key embedded in a raised exception's message, logged via `logger.exception()`, does not appear in the log file — including in the traceback text specifically (the bug described above) |
| Accidental env-key logging | Simulates the mistake of directly logging `os.environ["ANTHROPIC_API_KEY"]` and confirms the filter still catches it |
| Real orchestrator integration | Runs the actual `route_and_execute()` ANOMALY path against the live database and confirms real account values never appear unmasked in `logs/finwise.log` |

## Scope: what this does and doesn't cover

- Masking is applied at the **logging layer only** — the user-facing chat
  response for an anomaly check does not include account at all (kept
  concise), so this isn't a case of "shown to user but masked in logs";
  account information only ever exists in the log, and is masked there.
- The card-number and SSN patterns are heuristic (standard PII-scrubbing
  regexes), not exhaustive — this synthetic dataset never contains real
  card numbers or SSNs, so these rules exist as defense in depth for
  free-text user messages in a hypothetical real deployment, not because
  today's data needs them. Documented, not tested against real PII (none
  exists in this project).
- API key handling (`.env`, gitignored, never hardcoded) was already in
  place since Phase 1 (`docs/scope.md`); this phase adds the specific
  guarantee that even if a key were accidentally logged, it wouldn't
  survive into the log file.

## Target check

docs/metrics.md Phase 11 requirement: a concrete before/after masking
example (above) plus a test case confirming no raw secrets/account numbers
leak into logs or error traces (`TestNoSecretsLeakIntoLogsOrErrorTraces`,
3 tests, all passing) — **PASS**.

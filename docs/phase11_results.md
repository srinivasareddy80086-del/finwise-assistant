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

## Verification and follow-up fixes (2026-07-23)

A dedicated verification pass (not just re-reading the code) tested the
masking rules against adversarial cases beyond the original test suite and
found two real bugs, both fixed. All numbers below are from actually
running the code, not estimated.

### Bug A: a secret split by a literal newline leaked a fragment

The original `_API_KEY_RE` (`sk-ant-[A-Za-z0-9_-]{6,}`) uses a character
class that doesn't span `\n`. A secret with a literal line break in the
middle of it (e.g. a wrapped exception message) matched only up to the
break, leaving the remainder — which no longer starts with `sk-ant-` — as
plain, unmasked text.

```
BEFORE (input):  leak: sk-ant-api03-SPLITAC\nROSSLINES123456789
AFTER masking:   leak: sk-ant-****REDACTED****
                 ROSSLINES123456789          <- 19-char fragment of the
                                                 real secret, fully exposed
```

**Fix:** `_API_KEY_RE` (and `_ACCOUNT_ID_RE`, `_SSN_RE` for consistency)
now tolerate exactly ONE internal line break, optionally followed by
leading whitespace on the continuation — bounded deliberately (not an
unlimited `*` repetition) since `PIIMaskingFormatter` masks one formatted
log record at a time, and an unbounded pattern risks eating into unrelated
content further down the same multi-line record.

| Test case | Result |
|---|---|
| Exact reported case (`...SPLITAC\nROSSLINES123456789`) | PASS — fully masked |
| Different split point + indented continuation (traceback-frame style) | PASS — fully masked, trailing legitimate text (`" rejected"`) preserved |
| Regression: real multi-frame traceback (unrelated, not split) | PASS — unaffected |
| Regression: two different secrets, same line | PASS — unaffected |

### Bug B: bare digit-count matching both over-triggered AND corrupted text

The original `_CARD_NUMBER_RE` (`\b(?:\d[ -]?){13,19}\b`) flagged ANY
13-19-digit run as a card number, with no context check. Two consequences,
found by testing ordinary log lines rather than only sensitive ones:

```
BEFORE (input):  Transaction id 4471088234567 processed in batch 15
AFTER masking:   Transaction id *********4567processed in batch 15
                                              ^^^^^^^^^^^^^^^^^^^^^
                     false positive AND the space before "processed"
                     got swallowed (the pattern's repetition unit allowed
                     an optional trailing separator after the LAST digit)
```

**Fix:** `_CARD_CONTEXT_RE` now requires a real field-name context
(`card`, `card_number`, `cc`, `pan`, `credit card`, `debit card`)
immediately before the digit run — a bare long number is left alone. The
digit-run sub-pattern was also restructured so separators only ever occur
*between* digits, never trailing, which structurally eliminates the
text-corruption mechanism (not just the false-positive rate).

| Test case | Result |
|---|---|
| Original false positive (`Transaction id 4471...`) | PASS — left unchanged |
| Original false positive (`Order ref 20241211-...`) | PASS — left unchanged |
| New: `Invoice number 9988776655443 issued` | PASS — left unchanged |
| New: `Tracking number: 1Z999AA10123456784` | PASS — left unchanged |
| Regression: `card_number=4111111111111111` (real context) | PASS — still masked, prefix preserved |
| Regression: `cc: 4111 1111 1111 1111` (real context) | PASS — still masked |
| Corruption check: `card_number=...1111 was declined at checkout` | PASS — trailing text (`" was declined at checkout"`) intact |

### Scope wording correction

`docs/scope.md` originally said account-shaped identifiers are "masked in
logs and output... regardless." A verification pass found this overclaimed:
three committed files (`data/raw/transactions_raw.csv`,
`data/processed/{duplicates_removed,rejected_rows}.csv`,
`tests/fixtures/query_translation_cache.json`) contain unmasked account
values, written directly (CSV writers, a Claude-response cache) rather than
through the masking layer. Not a real security issue (100% synthetic data,
no real accounts), but the wording was imprecise. Reworded in `docs/scope.md`
to specify "runtime logs and error traces" precisely; full reasoning for why
the files themselves aren't touched is in `docs/limitations.md`.

Full test suite after both fixes: **178 passed** (8 new/updated tests in
`tests/test_privacy.py` covering both bugs' exact cases plus new variants).

## Target check

docs/metrics.md Phase 11 requirement: a concrete before/after masking
example (above) plus a test case confirming no raw secrets/account numbers
leak into logs or error traces (`TestNoSecretsLeakIntoLogsOrErrorTraces`,
3 tests, all passing) — **PASS**.

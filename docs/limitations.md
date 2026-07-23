# Known Limitations — FinWise Assistant

Deliberate v1 gaps, documented rather than silently left for someone to
discover later. Each entry states what's missing, why it wasn't fixed now,
and what a fix would look like.

## `alternative_data_offer` has no code-side validation

**What:** When Phase 5's query engine declines a subjective/unanswerable
question, it optionally offers to compute related data instead ("I can,
however, report your grocery spending totals if you'd like" —
`src/finwise/guardrails/decline.py::build_decline_response()`). *Whether*
an offer is made, and *what* it says, is decided entirely by Claude via a
prompt instruction (`src/finwise/query_engine/translator.py`) — there is no
code that checks the offered data category actually exists in the schema,
or that a domain marked "no offer" (investment/tax/insurance/legal/
retirement) genuinely has nothing relevant to offer.

**Why not fixed now:** lower severity than the forecast-horizon bug it was
found alongside — the failure mode is an occasionally irrelevant or
slightly-off offer sentence, not a wrong financial number. Explicitly
deferred per product decision (2026-07-23) rather than expanding Phase 10's
scope.

**What a fix would look like:** validate the offered data category against
`src.finwise.categorizer.taxonomy.CATEGORY_NAMES` (or the `transactions`
schema more generally) before rendering the offer — if Claude names a
category or computation that isn't actually derivable, fall back to no
offer rather than show something incorrect. Candidate for a future phase.

## Forecast horizon is fixed at exactly 1 month

**What:** Phase 7's forecaster (`src/finwise/forecasting/`) only ever
projects a single month ahead. `src/finwise/router/forecast_scope.py`
(Phase 10b) detects when a request needs a longer horizon or is really a
net-worth/goal question, and returns an explicit "I can't do that yet"
hedge instead of a wrong number — but no actual multi-month or goal-
tracking forecasting capability exists.

**Why not fixed now:** explicitly out of scope per product decision — a
real long-horizon/goal-projection forecaster is a separate capability with
its own modeling assumptions (compounding, goal contribution rates) and its
own guardrail language (e.g. hedging on projections that compound
uncertainty over years, not months). Flagged as a candidate for a future
phase rather than built as part of a bug fix.

## PII masking covers runtime logs/error traces only, not committed source data or fixtures

**What:** `src/finwise/privacy/` masks account identifiers, card numbers,
SSNs, and API keys automatically in every log line and error trace written
through `get_logger()`. It does not — and structurally cannot, since these
files are never passed through the masking layer — cover data written
directly to committed files: `data/raw/transactions_raw.csv`,
`data/processed/duplicates_removed.csv`, `data/processed/rejected_rows.csv`
(all contain the full `account` column in plaintext, e.g. `checking_4471`),
and `tests/fixtures/query_translation_cache.json` (contains one cached
Claude response with `credit_card_8823` embedded in its generated SQL and
summary, because Claude needed the literal value to build/explain the
query).

**Why not fixed now:** all of this is 100% synthetic data — there are no
real accounts to protect, and `docs/scope.md` already commits to synthetic-
only data. Redacting these files would also break their purpose: they're
meant to be directly inspectable/reproducible source artifacts (the raw
dataset, dedup/rejection audit trails, a cost-saving API response cache),
not runtime output. A verification pass on 2026-07-23 found this exposure
and confirmed the original `docs/scope.md` wording ("masked in logs and
output... regardless") overclaimed coverage — reworded there to say
"runtime logs and error traces" precisely, rather than fixing the files
themselves.

**What a fix would look like, if ever needed** (e.g. if this project's data
generator were ever pointed at real transaction data instead of synthetic):
mask account identifiers in `scripts/generate_synthetic_data.py`'s and
`scripts/build_database.py`'s CSV writers, and add a cache-entry sanitizer
to `src/finwise/query_engine/translator.py`'s `save_cache()` that runs
generated SQL/summaries through `mask_pii()` before persisting to disk —
the same masking function already used for logs, applied to a second
sink. Candidate for a future phase, not needed while data stays synthetic.

## Forecast scope check adds one live Claude call per FORECAST-routed message

**What:** the Phase 10b fix for the horizon-detection gap moved from a
free (regex) check to an LLM call (`forecast_scope.check_scope()`),
disk-cached by message text like every other Claude-backed component in
this project.

**Why not fixed now:** not a bug, a deliberate tradeoff — the regex version
was measurably wrong (under-generalized, same failure class as the
original bug), and the cost/latency of one extra classification call is
small relative to correctness for a guardrail-adjacent check. Noted here
only so the cost tradeoff is visible in one place alongside the other
known gaps, not because it needs fixing.

## Concurrent-user behavior is untested

**What:** Phase 12's load testing (`scripts/load_test.py`,
`docs/phase12_results.md`) is entirely sequential — one request completes
before the next starts, per the original plan ("a basic sequential load
test"). Behavior under genuinely concurrent request *throughput* has not
been exercised at all: `api/main.py`'s `_SESSIONS` and rate-limiter
`_request_log` are plain `dict`s with no locking, so two concurrent
requests racing on the *same* `session_id` (e.g. a client that double-
submits, or two browser tabs sharing one session) could interleave reads/
writes of session state in an untested way.

**Restart / multi-worker behavior (Phase 13 audit, precise, not just
"untested"):** both `_SESSIONS` and `_request_log` are in-memory only.
On any process restart, both silently reset to empty — an in-progress
conversation's next turn gets a fresh, empty `Session` (no error, just
lost context) and rate-limit counters zero out. `Dockerfile`'s `CMD` runs
uvicorn with its default single worker, so this doesn't happen today, but
if this were ever scaled via `--workers N` or multiple container replicas
behind a load balancer, each process would hold its *own independent*
copy of both dicts — a multi-turn conversation could silently lose
context on whichever request lands on a different worker than its
predecessor, and the rate limit would effectively multiply by worker
count (each process enforces its own 20/60s independently, with no shared
store). No code changed for this — noted here so a future scale-up
decision is made with this tradeoff visible, not discovered by surprise.

**SQLite under concurrent writes (Phase 13 audit — now verified, not just
assumed):** simulated directly (one thread holds a write transaction open
via `BEGIN IMMEDIATE`, a second thread attempts a concurrent write with a
short busy-timeout). Result: the second write raises a clean
`sqlite3.OperationalError: database is locked` — no corruption, no silent
data loss (`PRAGMA integrity_check` returned `ok`, row count unchanged).
That exception isn't `anthropic.APIError`, so it already falls through to
`api/main.py`'s generic `except Exception` handler → `500` with a safe
message, logged — the existing error handling covers this case correctly
with no gap. What remains genuinely untested is *throughput* under
concurrent load (how many simultaneous writers before lock contention
becomes a real latency problem), not correctness — correctness under
contention is now confirmed safe.

**Why not fixed now:** out of scope for Phase 12 per the original plan
(sequential load testing only) and this is a documented, single-user-
oriented project (`docs/scope.md`); genuine multi-user concurrency wasn't
a stated requirement. Documented here as an honest gap rather than
implying the sequential numbers in `docs/phase12_results.md` say anything
about concurrent-load throughput, which they don't.

**What a fix would look like, if ever needed:** a concurrent load test
(e.g. multiple threads/async clients hitting `/chat` with overlapping
`session_id`s and distinct ones) to characterize actual behavior first;
likely fixes depending on findings would be a lock around `_SESSIONS`/
`_request_log` mutations, and moving off a single shared SQLite connection
pattern (WAL mode and/or a connection-per-request pool) if contention shows
up. Candidate for a future phase, not attempted here.

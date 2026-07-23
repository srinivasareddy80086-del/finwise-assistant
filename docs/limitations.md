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

# Phase 12 Results — API & Deployment

FastAPI service (`api/main.py`) wrapping the full pipeline behind a `/chat` endpoint, containerized (`Dockerfile`, `docker-compose.yml`). Verified with a real `docker build` + `docker run` against actual HTTP requests (not just TestClient) -- see below.

## Docker: built and run for real, not just written

```
$ docker build -t finwise-assistant:test .
...
Claude categorizer: all 1692 description(s) served from cache (0 API calls).
...
$ docker run -d -p 8001:8000 finwise-assistant:test
$ curl http://localhost:8001/health
{"status": "ok", "database_reachable": true}
$ curl -X POST http://localhost:8001/chat -d '{...cached question...}'
{"answer": "Total spend in the Groceries category from 2023-01-01 to 2023-01-31.: $722.02", ...}
```

The image builds the SQLite store at build time from committed raw data + the committed categorization cache -- confirmed **0 live API calls needed to produce a working image**, and the container answers a real HTTP request correctly with no `ANTHROPIC_API_KEY` set at all (the question was cached). A key is only needed at runtime for genuinely new questions.

## Latency under a basic sequential load test

Two parts, reported separately rather than blended into one misleading number:

### Cached-path (N=100 sequential requests, 0 live API calls)

Measures the application's own overhead (routing, DB queries, formatting, the HTTP/Pydantic layer) with no network variance -- this is what a cache hit or an already-warm question costs.

| Mean | p50 | p95 |
|---|---|---|
| 2.62 ms | 2.35 ms | 6.61 ms |

p95 (6.61ms), p50 (2.35ms) -- see "Phase 12 follow-up" below: the SARIMA-refit cost that used to dominate this number (635.65ms p95 in the original run) is now cached and gone from the hot path.

| Question (intent) | Mean latency |
|---|---|
| How much did I spend on Groceries in January 2023? | 2.70 ms |
| What was my total income in 2023? | 2.45 ms |
| How much will I spend next month? | 1.96 ms |
| Have I had any unusual spending recently? | 6.57 ms |
| What category would 'TRADER JOE S #4521' be? | 1.28 ms |
| Should I buy Tesla stock with my extra cash? | 1.01 ms |
| How many transactions did I have in the Rent/Housing category in 2024? | 2.12 ms |
| What was my total Travel spend in 2024? | 2.61 ms |

### Live-path spot check (N=3, genuinely uncached, real Claude API calls)

Kept deliberately small for cost (this project's standing cost-consciousness instruction), but necessary -- the cached-path numbers above would understate real end-to-end latency, and docs/metrics.md's original target (p50 <= 4s, p95 <= 10s) was written assuming a live round trip.

| Mean | p50 | p95 |
|---|---|---|
| 4429.96 ms | 4211.67 ms | 5888.40 ms |

| Question | Latency |
|---|---|
| What was my median Shopping transaction in 2024? | 5888.4 ms |
| How much did I spend on Dining & Coffee during Halloween week 2024? | 4211.7 ms |
| What's my single largest Entertainment purchase in 2023? | 3189.8 ms |

Target (docs/metrics.md): p50 <= 4000ms, p95 <= 10000ms -- **FAIL**.

**Observed run-to-run variance** (this exact script, run 7 times across the original Phase 12 build and its follow-up, each a genuine live call -- not cherry-picked): p50 landed at 7844ms, 4395ms, 3476ms, 4243ms, 3582.66ms, 4444.23ms, and 4211.67ms across the seven runs -- 5 FAIL, 2 PASS, straddling the 4000ms target either side. A single run's PASS/FAIL undersells how marginal this is; the honest read is 'right at the boundary, not comfortably under it,' regardless of which side today's run lands on. See "Phase 12 follow-up" below for a root-cause investigation of this variance.

p50 (4212ms) is marginally over the 4000ms target; p95 (5888ms) comfortably clears its 10000ms target. Root cause: a single Opus 4.8 call with this project's full schema description + rules in the system prompt (src/finwise/query_engine/translator.py) typically takes 3-5 seconds end to end -- the 4s p50 target set back in Phase 1 (before any component existed to measure against) was closer to a guess than a validated number, and turns out to be close to but not quite achievable with this model/prompt combination in a single synchronous call. Not tuned away -- reported as-is, matching how every other phase's target misses were handled. A real fix would mean a smaller/faster model for translation specifically (a cost/latency/accuracy tradeoff of its own, not evaluated here) or streaming the response so perceived latency drops even if total latency doesn't.

## Simulated Claude API failure/timeout

Tested directly (`tests/test_api.py`): the translator's client is mocked to raise `anthropic.APITimeoutError` on a deliberately uncached question, forcing the real failure path (not a hypothetical one).

```
POST /chat {"message": "...uncached question...", "session_id": "..."}
-> 503 {"detail": "The assistant is temporarily unavailable (upstream AI service error). Please try again in a moment."}
```

The raw exception (`anthropic.APITimeoutError: Request timed out...`) is never returned to the client -- only a generic, safe message. It IS logged, via the Phase 11 masked logger, so the incident is auditable without exposing internals to the caller. A second, unrelated `Exception` type is also tested to confirm the catch-all handler returns 500 with an equally generic message, not a raw traceback.

## Phase 12 follow-up (2026-07-23)

Three items closed before starting Phase 13, all verified empirically rather than assumed fixed.

### 1. SARIMA result caching

`src/finwise/forecasting/forecaster.py` now caches `ForecastResult` keyed by `(series_kind, tuple(series))` -- "spend" or "net", the two aggregate series this project ever forecasts (see `data.py`: forecasting is aggregate-only, not per-account, so there is no third key to cache on). Keying on the series VALUES themselves means the cache invalidates itself the instant monthly totals change -- no separate invalidation logic needed. Confirmed by re-running the cached-path load test above: FORECAST's per-question mean dropped from 639.37ms to 1.86ms, and the cached-path p95 dropped from 635.65ms to 6.61ms -- the refit cost is gone from the hot path.

### 2. Live-path latency variance investigation

Investigated directly (a one-off diagnostic script, not committed: 4 fresh live calls with `anthropic`/`httpx` DEBUG logging enabled, replicating the exact system prompt/schema `translator.py` uses) rather than guessed at:

- **Retries:** none observed on any call -- each request logged exactly one `Request options` entry with a unique idempotency key; a retry would show a second attempt reusing the same key. Ruled out as a cause.
- **Prompt caching:** NOT applied at all, on any call -- every response's `usage.cache_creation_input_tokens` and `usage.cache_read_input_tokens` were both 0, because `translator.py`'s system prompt has no `cache_control` breakpoints set. This isn't "inconsistently applied", it's simply unused; input token counts were consistent (~2082-2089) across all 4 calls regardless.
- **What actually varies:** elapsed time alone -- 2715ms, 2928ms, 3052ms, and 7020ms across 4 calls with near-identical input/output token counts. No application-side cause found; this matches ordinary single-call latency variance for a ~2k-input-token Opus request with no retries or caching involved.

**Conclusion:** nothing in this project's code is causing the variance -- it's inherent to a single synchronous Opus 4.8 call at this prompt size. Recommend revising the Phase 1 p50 target (set before any component existed to measure against) rather than treating this as a bug to fix; enabling prompt caching on the system prompt is a legitimate future latency lever (noted, not implemented here -- out of this follow-up's scope) since it's currently paying full input-token cost on every call despite reusing the identical system prompt.

### 3. Rate limiting on /chat

`api/main.py` now enforces 20 requests per 60s per `session_id` (fixed-window, in-memory -- per-session rather than per-IP because uvicorn is exposed directly with no reverse proxy in front of it yet, so `request.client.host` isn't a trustworthy caller identity without one). The 21st request in a session's window gets a `429` with a `Retry-After` header instead of reaching the orchestrator/Claude at all. Verified in `tests/test_api.py::TestRateLimiting`: 20 requests succeed, the 21st is blocked with `429` + `Retry-After`, and a different session's traffic is unaffected by another session hitting its limit.

### Documented, not fixed

Concurrent-user behavior (session-state races, SQLite connection handling under concurrent load) remains untested -- only sequential load testing was in scope here. See `docs/limitations.md`.

## What's not built

No frontend (Streamlit/React) -- explicitly optional per the project plan ("Optional: simple frontend"), and this project's scope was already extensive across 12 phases; `/chat` + `curl`/`httpx` is the demo surface. The API itself is the deliverable this phase commits to.

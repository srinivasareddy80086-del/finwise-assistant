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
| 85.68 ms | 2.64 ms | 635.65 ms |

p95 (636ms) is far above p50 (3ms) -- investigated rather than left unexplained. Root cause, found by breaking latency down per question rather than assuming: it's NOT the anomaly check (a plausible first guess, since it scans the full transaction history) -- that's actually fast. It's FORECAST: "0 live API calls" does not mean "0 computational cost". Phase 7's SARIMA fitting (7 candidate orders, AIC-compared -- see src/finwise/forecasting/model.py) reruns from scratch on every single request; there's no caching of the fitted model or forecast result, unlike every Claude-backed path here.

| Question (intent) | Mean latency |
|---|---|
| How much did I spend on Groceries in January 2023? | 2.83 ms |
| What was my total income in 2023? | 2.47 ms |
| How much will I spend next month? | 639.37 ms |
| Have I had any unusual spending recently? | 7.33 ms |
| What category would 'TRADER JOE S #4521' be? | 1.52 ms |
| Should I buy Tesla stock with my extra cash? | 1.15 ms |
| How many transactions did I have in the Rent/Housing category in 2024? | 2.35 ms |
| What was my total Travel spend in 2024? | 2.68 ms |

### Live-path spot check (N=3, genuinely uncached, real Claude API calls)

Kept deliberately small for cost (this project's standing cost-consciousness instruction), but necessary -- the cached-path numbers above would understate real end-to-end latency, and docs/metrics.md's original target (p50 <= 4s, p95 <= 10s) was written assuming a live round trip.

| Mean | p50 | p95 |
|---|---|---|
| 4304.95 ms | 4242.53 ms | 5174.10 ms |

| Question | Latency |
|---|---|
| What was my median Shopping transaction in 2024? | 5174.1 ms |
| How much did I spend on Dining & Coffee during Halloween week 2024? | 3498.2 ms |
| What's my single largest Entertainment purchase in 2023? | 4242.5 ms |

Target (docs/metrics.md): p50 <= 4000ms, p95 <= 10000ms -- **FAIL**.

**Observed run-to-run variance** (this exact script, run 4 times while building this phase, each a genuine live call -- not cherry-picked): p50 landed at 7844ms, 4395ms, 3476ms, and 4243ms across the four runs -- straddling the 4000ms target every time (3 FAIL, 1 PASS). A single run's PASS/FAIL undersells how marginal this is; the honest read is 'right at the boundary, not comfortably under it,' regardless of which side today's run lands on.

p50 (4243ms) is marginally over the 4000ms target; p95 (5174ms) comfortably clears its 10000ms target. Root cause: a single Opus 4.8 call with this project's full schema description + rules in the system prompt (src/finwise/query_engine/translator.py) typically takes 3-5 seconds end to end -- the 4s p50 target set back in Phase 1 (before any component existed to measure against) was closer to a guess than a validated number, and turns out to be close to but not quite achievable with this model/prompt combination in a single synchronous call. Not tuned away -- reported as-is, matching how every other phase's target misses were handled. A real fix would mean a smaller/faster model for translation specifically (a cost/latency/accuracy tradeoff of its own, not evaluated here) or streaming the response so perceived latency drops even if total latency doesn't.

## Simulated Claude API failure/timeout

Tested directly (`tests/test_api.py`): the translator's client is mocked to raise `anthropic.APITimeoutError` on a deliberately uncached question, forcing the real failure path (not a hypothetical one).

```
POST /chat {"message": "...uncached question...", "session_id": "..."}
-> 503 {"detail": "The assistant is temporarily unavailable (upstream AI service error). Please try again in a moment."}
```

The raw exception (`anthropic.APITimeoutError: Request timed out...`) is never returned to the client -- only a generic, safe message. It IS logged, via the Phase 11 masked logger, so the incident is auditable without exposing internals to the caller. A second, unrelated `Exception` type is also tested to confirm the catch-all handler returns 500 with an equally generic message, not a raw traceback.

## What's not built

No frontend (Streamlit/React) -- explicitly optional per the project plan ("Optional: simple frontend"), and this project's scope was already extensive across 12 phases; `/chat` + `curl`/`httpx` is the demo surface. The API itself is the deliverable this phase commits to.

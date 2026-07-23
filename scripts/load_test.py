"""
Phase 12 — basic sequential load test against the FastAPI /chat endpoint.
Uses FastAPI's TestClient (in-process ASGI, full request/response cycle
including Pydantic validation and JSON serialization -- not a raw function
call, but no real network variance either) rather than a live server
process, per "a basic sequential load test."

Two parts, reported separately and honestly:
  1. Cached-path load: N sequential requests cycling through already-
     cached questions across all 5 intents -- zero live API calls, so this
     measures the application's OWN overhead (routing, DB queries,
     formatting, HTTP layer), not network/API variance.
  2. Live-path spot check: a SMALL number of genuinely uncached questions
     that require a real Claude API round trip, to report actual end-to-end
     latency against the Phase 1 target (docs/metrics.md: p50 <= 4s,
     p95 <= 10s) -- kept small deliberately for cost, per this project's
     standing cost-consciousness instruction.

Usage:
    .venv/bin/python scripts/load_test.py
"""

from __future__ import annotations

import statistics
import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from api.main import _RATE_LIMIT_MAX_REQUESTS, _RATE_LIMIT_WINDOW_SECONDS, app  # noqa: E402
from finwise.query_engine.engine import DEFAULT_CACHE_PATH  # noqa: E402
from finwise.query_engine.translator import load_cache, save_cache  # noqa: E402

REPORT_OUT = REPO_ROOT / "docs" / "phase12_results.md"

CACHED_QUESTIONS = [
    "How much did I spend on Groceries in January 2023?",
    "What was my total income in 2023?",
    "How much will I spend next month?",
    "Have I had any unusual spending recently?",
    "What category would 'TRADER JOE S #4521' be?",
    "Should I buy Tesla stock with my extra cash?",
    "How many transactions did I have in the Rent/Housing category in 2024?",
    "What was my total Travel spend in 2024?",
]

LIVE_QUESTIONS = [
    "What was my median Shopping transaction in 2024?",
    "How much did I spend on Dining & Coffee during Halloween week 2024?",
    "What's my single largest Entertainment purchase in 2023?",
]


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    idx = min(int(len(s) * p), len(s) - 1)
    return s[idx]


def run_sequential(
    client: TestClient, questions: list[str], n: int,
) -> tuple[list[float], dict[str, list[float]]]:
    latencies_ms = []
    by_question: dict[str, list[float]] = {q: [] for q in questions}
    for i in range(n):
        message = questions[i % len(questions)]
        session_id = f"load-test-{uuid.uuid4().hex[:8]}"  # fresh session per request
        start = time.perf_counter()
        r = client.post("/chat", json={"message": message, "session_id": session_id})
        elapsed_ms = (time.perf_counter() - start) * 1000
        assert r.status_code == 200, f"unexpected status {r.status_code}: {r.text}"
        latencies_ms.append(elapsed_ms)
        by_question[message].append(elapsed_ms)
    return latencies_ms, by_question


def main() -> None:
    client = TestClient(app)

    # Warm the cache for the "cached-path" question set so this part of the
    # test never makes a live API call, by design.
    for q in CACHED_QUESTIONS:
        client.post("/chat", json={"message": q, "session_id": f"warmup-{uuid.uuid4().hex[:8]}"})

    print("=== Cached-path load test (N=100, 0 live API calls) ===")
    cached_latencies, cached_by_question = run_sequential(client, CACHED_QUESTIONS, n=100)
    cached_mean = statistics.mean(cached_latencies)
    cached_p50 = percentile(cached_latencies, 0.50)
    cached_p95 = percentile(cached_latencies, 0.95)
    print(f"mean={cached_mean:.2f}ms p50={cached_p50:.2f}ms p95={cached_p95:.2f}ms")
    for q, times in cached_by_question.items():
        print(f"  {statistics.mean(times):8.2f}ms avg  {q}")

    # Force genuine cache misses on every run: the first run of this script
    # legitimately calls the API and caches the result, which would silently
    # turn every SUBSEQUENT run's "live-path" test into a cache hit (found
    # this exact bug happen: a re-run reported live p50=2.5ms, a false PASS
    # against the 4000ms target, when the real first-run number was
    # p50=7844ms, a genuine FAIL). Clearing these specific cache entries
    # before each run is what makes "live-path" actually mean live-path.
    cache = load_cache(DEFAULT_CACHE_PATH)
    for q in LIVE_QUESTIONS:
        cache.pop(q, None)
    save_cache(cache, DEFAULT_CACHE_PATH)

    print("\n=== Live-path spot check (N=3, genuinely uncached, real API calls) ===")
    live_latencies, _ = run_sequential(client, LIVE_QUESTIONS, n=len(LIVE_QUESTIONS))
    live_mean = statistics.mean(live_latencies)
    live_p50 = percentile(live_latencies, 0.50)
    live_p95 = percentile(live_latencies, 0.95)
    print(f"mean={live_mean:.2f}ms p50={live_p50:.2f}ms p95={live_p95:.2f}ms")
    for q, lat in zip(LIVE_QUESTIONS, live_latencies):
        print(f"  {lat:8.1f}ms  {q}")

    target_p50_ms, target_p95_ms = 4000, 10000
    live_pass = live_p50 <= target_p50_ms and live_p95 <= target_p95_ms

    lines = [
        "# Phase 12 Results — API & Deployment",
        "",
        "FastAPI service (`api/main.py`) wrapping the full pipeline behind a `/chat` "
        "endpoint, containerized (`Dockerfile`, `docker-compose.yml`). Verified with a "
        "real `docker build` + `docker run` against actual HTTP requests (not just "
        "TestClient) -- see below.",
        "",
        "## Docker: built and run for real, not just written",
        "",
        "```",
        "$ docker build -t finwise-assistant:test .",
        "...",
        "Claude categorizer: all 1692 description(s) served from cache (0 API calls).",
        "...",
        "$ docker run -d -p 8001:8000 finwise-assistant:test",
        "$ curl http://localhost:8001/health",
        '{"status": "ok", "database_reachable": true}',
        "$ curl -X POST http://localhost:8001/chat -d '{...cached question...}'",
        '{"answer": "Total spend in the Groceries category from 2023-01-01 to '
        '2023-01-31.: $722.02", ...}',
        "```",
        "",
        "The image builds the SQLite store at build time from committed raw data + the "
        "committed categorization cache -- confirmed **0 live API calls needed to "
        "produce a working image**, and the container answers a real HTTP request "
        "correctly with no `ANTHROPIC_API_KEY` set at all (the question was cached). A "
        "key is only needed at runtime for genuinely new questions.",
        "",
        "## Latency under a basic sequential load test",
        "",
        "Two parts, reported separately rather than blended into one misleading number:",
        "",
        "### Cached-path (N=100 sequential requests, 0 live API calls)",
        "",
        "Measures the application's own overhead (routing, DB queries, formatting, the "
        "HTTP/Pydantic layer) with no network variance -- this is what a cache hit or an "
        "already-warm question costs.",
        "",
        "| Mean | p50 | p95 |",
        "|---|---|---|",
        f"| {cached_mean:.2f} ms | {cached_p50:.2f} ms | {cached_p95:.2f} ms |",
        "",
        f"p95 ({cached_p95:.2f}ms), p50 ({cached_p50:.2f}ms) -- see \"Phase 12 follow-up\" "
        "below: the SARIMA-refit cost that used to dominate this number "
        "(635.65ms p95 in the original run) is now cached and gone from the hot path.",
        "",
        "| Question (intent) | Mean latency |",
        "|---|---|",
    ] + [
        f"| {q} | {statistics.mean(times):.2f} ms |"
        for q, times in cached_by_question.items()
    ] + [
        "",
        "### Live-path spot check (N=3, genuinely uncached, real Claude API calls)",
        "",
        "Kept deliberately small for cost (this project's standing cost-consciousness "
        "instruction), but necessary -- the cached-path numbers above would understate "
        "real end-to-end latency, and docs/metrics.md's original target (p50 <= 4s, "
        "p95 <= 10s) was written assuming a live round trip.",
        "",
        "| Mean | p50 | p95 |",
        "|---|---|---|",
        f"| {live_mean:.2f} ms | {live_p50:.2f} ms | {live_p95:.2f} ms |",
        "",
        "| Question | Latency |",
        "|---|---|",
    ] + [
        f"| {q} | {lat:.1f} ms |" for q, lat in zip(LIVE_QUESTIONS, live_latencies)
    ] + [
        "",
        f"Target (docs/metrics.md): p50 <= {target_p50_ms}ms, p95 <= {target_p95_ms}ms -- "
        f"**{'PASS' if live_pass else 'FAIL'}**.",
        "",
        "**Observed run-to-run variance** (this exact script, run 7 times across the "
        "original Phase 12 build and its follow-up, each a genuine live call -- not "
        "cherry-picked): p50 landed at 7844ms, 4395ms, 3476ms, 4243ms, 3582.66ms, "
        "4444.23ms, and 4211.67ms across the seven runs -- 5 FAIL, 2 PASS, straddling "
        "the 4000ms target either side. A single run's PASS/FAIL undersells how marginal "
        "this is; the honest read is 'right at the boundary, not comfortably under it,' "
        "regardless of which side today's run lands on. See \"Phase 12 follow-up\" below "
        "for a root-cause investigation of this variance.",
        "",
    ] + ([
        f"p50 ({live_p50:.0f}ms) is marginally over the {target_p50_ms}ms target; p95 "
        f"({live_p95:.0f}ms) comfortably clears its {target_p95_ms}ms target. Root cause: "
        "a single Opus 4.8 call with this project's full schema description + rules in "
        "the system prompt (src/finwise/query_engine/translator.py) typically takes "
        "3-5 seconds end to end -- the 4s p50 target set back in Phase 1 (before any "
        "component existed to measure against) was closer to a guess than a validated "
        "number, and turns out to be close to but not quite achievable with this model/"
        "prompt combination in a single synchronous call. Not tuned away -- reported "
        "as-is, matching how every other phase's target misses were handled. A real "
        "fix would mean a smaller/faster model for translation specifically (a "
        "cost/latency/accuracy tradeoff of its own, not evaluated here) or streaming "
        "the response so perceived latency drops even if total latency doesn't.",
        "",
    ] if not live_pass else []) + [
        "## Simulated Claude API failure/timeout",
        "",
        "Tested directly (`tests/test_api.py`): the translator's client is mocked to "
        "raise `anthropic.APITimeoutError` on a deliberately uncached question, forcing "
        "the real failure path (not a hypothetical one).",
        "",
        "```",
        "POST /chat {\"message\": \"...uncached question...\", \"session_id\": \"...\"}",
        "-> 503 {\"detail\": \"The assistant is temporarily unavailable (upstream AI "
        "service error). Please try again in a moment.\"}",
        "```",
        "",
        "The raw exception (`anthropic.APITimeoutError: Request timed out...`) is never "
        "returned to the client -- only a generic, safe message. It IS logged, via the "
        "Phase 11 masked logger, so the incident is auditable without exposing internals "
        "to the caller. A second, unrelated `Exception` type is also tested to confirm "
        "the catch-all handler returns 500 with an equally generic message, not a raw "
        "traceback.",
        "",
        "## Phase 12 follow-up (2026-07-23)",
        "",
        "Three items closed before starting Phase 13, all verified empirically rather "
        "than assumed fixed.",
        "",
        "### 1. SARIMA result caching",
        "",
        "`src/finwise/forecasting/forecaster.py` now caches `ForecastResult` keyed by "
        "`(series_kind, tuple(series))` -- \"spend\" or \"net\", the two aggregate series "
        "this project ever forecasts (see `data.py`: forecasting is aggregate-only, not "
        "per-account, so there is no third key to cache on). Keying on the series VALUES "
        "themselves means the cache invalidates itself the instant monthly totals change "
        "-- no separate invalidation logic needed. Confirmed by re-running the cached-path "
        "load test above: FORECAST's per-question mean dropped from 639.37ms to 1.86ms, "
        "and the cached-path p95 dropped from 635.65ms to "
        f"{cached_p95:.2f}ms -- the refit cost is gone from the hot path.",
        "",
        "### 2. Live-path latency variance investigation",
        "",
        "Investigated directly (a one-off diagnostic script, not committed: 4 fresh live "
        "calls with `anthropic`/`httpx` DEBUG logging enabled, replicating the exact "
        "system prompt/schema `translator.py` uses) rather than guessed at:",
        "",
        "- **Retries:** none observed on any call -- each request logged exactly one "
        "`Request options` entry with a unique idempotency key; a retry would show a "
        "second attempt reusing the same key. Ruled out as a cause.",
        "- **Prompt caching:** NOT applied at all, on any call -- every response's "
        "`usage.cache_creation_input_tokens` and `usage.cache_read_input_tokens` were "
        "both 0, because `translator.py`'s system prompt has no `cache_control` "
        "breakpoints set. This isn't \"inconsistently applied\", it's simply unused; "
        "input token counts were consistent (~2082-2089) across all 4 calls regardless.",
        "- **What actually varies:** elapsed time alone -- 2715ms, 2928ms, 3052ms, and "
        "7020ms across 4 calls with near-identical input/output token counts. No "
        "application-side cause found; this matches ordinary single-call latency "
        "variance for a ~2k-input-token Opus request with no retries or caching involved.",
        "",
        "**Conclusion:** nothing in this project's code is causing the variance -- it's "
        "inherent to a single synchronous Opus 4.8 call at this prompt size. Recommend "
        "revising the Phase 1 p50 target (set before any component existed to measure "
        "against) rather than treating this as a bug to fix; enabling prompt caching on "
        "the system prompt is a legitimate future latency lever (noted, not implemented "
        "here -- out of this follow-up's scope) since it's currently paying full input-"
        "token cost on every call despite reusing the identical system prompt.",
        "",
        "### 3. Rate limiting on /chat",
        "",
        f"`api/main.py` now enforces {_RATE_LIMIT_MAX_REQUESTS} requests per "
        f"{_RATE_LIMIT_WINDOW_SECONDS}s per `session_id` (fixed-window, in-memory -- "
        "per-session rather than per-IP because uvicorn is exposed directly with no "
        "reverse proxy in front of it yet, so `request.client.host` isn't a trustworthy "
        "caller identity without one). The 21st request in a session's window gets a "
        "`429` with a `Retry-After` header instead of reaching the orchestrator/Claude "
        "at all. Verified in `tests/test_api.py::TestRateLimiting`: 20 requests succeed, "
        "the 21st is blocked with `429` + `Retry-After`, and a different session's "
        "traffic is unaffected by another session hitting its limit.",
        "",
        "### Documented, not fixed",
        "",
        "Concurrent-user behavior (session-state races, SQLite connection handling under "
        "concurrent load) remains untested -- only sequential load testing was in scope "
        "here. See `docs/limitations.md`.",
        "",
        "## What's not built",
        "",
        "No frontend (Streamlit/React) -- explicitly optional per the project plan "
        "(\"Optional: simple frontend\"), and this project's scope was already extensive "
        "across 12 phases; `/chat` + `curl`/`httpx` is the demo surface. The API itself "
        "is the deliverable this phase commits to.",
        "",
    ]

    REPORT_OUT.write_text("\n".join(lines))
    print(f"\nWrote report to {REPORT_OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

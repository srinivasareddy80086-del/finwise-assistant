# Pinned to an exact digest (Phase 13 stability audit, 2026-07-23), not just the
# floating "3.12-slim" tag -- a rebuild months from now must use byte-identical base
# layers, same reasoning as requirements.txt's exact version pins. This digest is
# python:3.12-slim as of the pin date; bump deliberately (re-pull, re-verify the
# digest, re-test the build), not by reverting to a floating tag.
FROM python:3.12-slim@sha256:57cd7c3a7a273101a6485ba99423ee568157882804b1124b4dd04266317710de

WORKDIR /app

# System deps for scipy/statsmodels (Phase 7) wheels build cleanly on slim images.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ src/
COPY api/ api/
COPY data/raw/ data/raw/
COPY data/labels/ data/labels/
COPY tests/fixtures/ tests/fixtures/
COPY scripts/build_database.py scripts/populate_categories.py scripts/

# Build the SQLite store at image-build time from the committed raw data +
# committed categorization cache -- reproducible, no live API calls needed
# to produce a working image (matches this project's cost-conscious,
# cache-first pattern throughout).
RUN python scripts/build_database.py && python scripts/populate_categories.py

EXPOSE 8000

# ANTHROPIC_API_KEY is intentionally NOT baked into the image -- pass it at
# `docker run -e` / compose time. Never bake secrets into an image layer.
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]

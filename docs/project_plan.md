# Project: Personal Finance / Budgeting Assistant Chatbot

### A conversational agent that understands your spending, categorizes transactions, flags anomalies, forecasts your budget, and answers questions in natural language.

---

## 1. Problem Statement

**Business question:** People struggle to understand their own spending because raw transaction data (bank exports, credit card statements) is messy, uncategorized, and hard to query. Budgeting apps show static dashboards but can't answer specific, conversational questions or proactively warn users about problems.

**Goal:** Build a chatbot that sits on top of a user's transaction data and can:
- Answer natural language spending questions ("How much did I spend on dining last month?")
- Auto-categorize raw, messy transaction descriptions
- Detect unusual spending patterns and proactively flag them
- Forecast whether the user is on track for a savings/spending goal
- Hold a multi-turn conversation with memory of prior context
- Decide *which* internal tool to call (query engine, classifier, forecaster) rather than using one hardcoded path

**Success metrics (define before building):**
- Query accuracy: % of NL questions correctly translated into the right query and answered correctly
- Categorization accuracy: % of transactions correctly auto-labeled vs. a hand-labeled validation set
- Anomaly detection precision/recall: are flagged transactions actually unusual, and are real anomalies missed?
- Forecast error (MAE/RMSE): how far off is the projected balance/spending from actual
- Conversational coherence: does it correctly resolve follow-up questions referring to prior turns?
- Latency: end-to-end response time per query

**Scope boundaries (write this down explicitly — matters for the writeup):**
- No real investment/tax advice — the bot flags and redirects these questions
- Synthetic or anonymized transaction data only (no real PII)
- Single-user context for v1 (no multi-account/family sharing)

---

## 2. Architecture

```
                        ┌───────────────────────┐
                        │   Raw Transaction Data  │  (CSV/bank export, synthetic)
                        └───────────┬────────────┘
                                    │
                        ┌───────────▼────────────┐
                        │  Cleaning + Categorizer  │  (NLP classifier on descriptions)
                        └───────────┬────────────┘
                                    │
                        ┌───────────▼────────────┐
                        │   Structured Store       │  (SQLite/Postgres — categorized txns)
                        └───────────┬────────────┘
                                    │
        ┌───────────────────────────┼───────────────────────────┐
        │                           │                           │
┌───────▼────────┐        ┌─────────▼─────────┐       ┌─────────▼─────────┐
│  Anomaly Engine  │        │  Forecasting Engine │       │  NL-to-Query Engine │
│ (stat/time-series)│        │  (time-series model) │       │  (text → SQL/pandas) │
└───────┬────────┘        └─────────┬─────────┘       └─────────┬─────────┘
        │                           │                           │
        └───────────────────────────┼───────────────────────────┘
                                    │
                        ┌───────────▼────────────┐
                        │   Agent / Orchestrator   │  (decides which tool to call)
                        └───────────┬────────────┘
                                    │
                        ┌───────────▼────────────┐
                        │  Conversation Manager    │  (multi-turn state/memory)
                        └───────────┬────────────┘
                                    │
                        ┌───────────▼────────────┐
                        │   API (FastAPI) + Chat UI│
                        └───────────┬────────────┘
                                    │
                        ┌───────────▼────────────┐
                        │  Guardrails + Logging     │  (finance-specific refusals, PII masking)
                        └───────────────────────────┘
```

---

## 3. Skills Involved

| Layer | Skills / Concepts | Tools |
|---|---|---|
| Data ingestion & cleaning | Parsing bank/CSV exports, handling missing/malformed records, deduplication | `pandas`, `numpy` |
| Transaction categorization | Text classification on noisy merchant strings, embeddings + clustering as alternative | `scikit-learn`, `sentence-transformers`, or fine-tuned small classifier |
| Structured storage | Schema design for transactions/categories/goals | SQLite / PostgreSQL, `SQLAlchemy` |
| NL-to-Query translation | Prompting/parsing NL into SQL or pandas operations, validating generated queries before execution | LLM API + prompt design, `sqlglot` for validation |
| Anomaly detection | Statistical thresholds (z-score, IQR) or time-series decomposition for spend spikes | `statsmodels`, `scikit-learn` (IsolationForest) |
| Forecasting | Time-series forecasting for balance/spend trend projection | `Prophet`, `statsmodels`, or simple ARIMA |
| Conversational memory | Multi-turn state management, reference resolution ("that", "it") | LangChain memory modules or custom session state |
| Agent / tool orchestration | Routing a query to the correct sub-system (query engine vs. classifier vs. forecaster) | LangChain agents, or a custom router with function-calling |
| Guardrails | Domain-specific refusals (no investment/tax advice), confidence hedging on uncertain numbers | Prompt design + rule-based filters |
| Privacy & security | PII masking (account numbers), safe logging practices | Custom masking utils, `.env` config for secrets |
| Backend engineering | API design, error handling, input validation | FastAPI, Pydantic |
| Deployment | Containerization, environment config | Docker |
| Evaluation | Building a labeled test set, measuring accuracy per component (not just end-to-end) | Custom eval harness, `pytest` for regression checks |
| Documentation & storytelling | Case-study writeup with tradeoffs and limitations | — |

**Root skill families you're proving:** structured + unstructured data handling together, NLP-to-structured-query translation, time-series ML, agent orchestration, and responsible-AI guardrails specific to a regulated domain (finance). This combination is rare in portfolio projects and is exactly what makes it stand out.

---

## 4. Step-by-Step Build Plan

### Phase 1 — Problem Definition & Scope
- Write `metrics.md`: your 6 success metrics from Section 1, with target thresholds (e.g., "categorization accuracy ≥ 85%").
- Write `scope.md`: explicitly list what the bot will and won't do (no investment advice, synthetic data only, single-user).
- This becomes the "Problem" and "Scope" sections of your final README.

### Phase 2 — Data Collection
- Use a synthetic/public transaction dataset (e.g., Kaggle's personal finance/transaction datasets) or generate synthetic data yourself (realistic merchant strings, dates, amounts) — safer than scraping real bank data.
- Include intentionally messy data: inconsistent merchant naming, missing categories, duplicate entries. This is what makes categorization and cleaning a real skill demonstration, not a formality.

### Phase 3 — Cleaning & Storage
- Clean and normalize transaction records (dates, amounts, merchant text).
- Design a simple schema: `transactions(id, date, description, amount, category, account)`.
- Load into SQLite/Postgres — this becomes your queryable structured store.

### Phase 4 — Transaction Categorization Model
- Build a baseline: keyword/rule-based categorizer (e.g., "UBER" → Transport) as your floor.
- Build a real model: text classifier on merchant description → category, or embed descriptions and cluster/nearest-neighbor match to known categories.
- Evaluate against a hand-labeled validation subset (100-200 transactions you label yourself). Report accuracy — this is a concrete, measurable ML result for your writeup.

### Phase 5 — NL-to-Query Engine
- Start with a small set of test questions ("total spend on X category last month", "compare this month vs last month").
- Build the translation layer: LLM converts NL question → structured query (SQL or pandas operation) against your schema.
- **Validate before executing** — never run LLM-generated SQL blindly; check it only touches expected tables/columns. This is a real production concern worth documenting.
- Test edge cases: ambiguous questions, questions with no valid answer in the data (should respond "I don't have that information," not hallucinate a number).

### Phase 6 — Anomaly Detection
- Compute rolling statistics per category (mean/std of monthly spend).
- Flag transactions or months that deviate significantly (z-score, IQR, or `IsolationForest` on transaction features).
- Validate: inject a few known synthetic anomalies into your test data and confirm the system catches them (precision/recall on a controlled test).

### Phase 7 — Forecasting
- Aggregate spending/balance into a time series (daily or monthly).
- Fit a baseline (naive: "next month = average of last 3 months") then a real forecasting model (Prophet or ARIMA).
- Evaluate with MAE/RMSE on a held-out recent period — report baseline vs. model improvement, not just "it works."

### Phase 8 — Conversational Memory
- Implement session state so follow-up questions ("What about last month?") resolve correctly using prior turn context.
- Test multi-turn scenarios explicitly and document a few example conversations in your writeup — this is hard to show with just metrics, so transcripts are your evidence here.

### Phase 9 — Agent / Orchestration Layer
- Build a router: given a user message, decide whether it needs the query engine, the categorizer, the anomaly engine, or the forecaster (or a combination).
- This is your "orchestration" skill demonstration — document the decision logic clearly (rule-based router vs. LLM function-calling — pick one and justify it).

### Phase 10 — Guardrails
- Add explicit refusal/hedging behavior: test the bot with investment advice questions ("Should I buy Tesla stock?") and confirm it redirects rather than answers.
- Add confidence hedging: if a query/forecast has low reliability (sparse data), the bot should say so rather than state a number confidently.
- Document your test cases and the bot's responses — this is a genuine differentiator for a finance-domain project.

### Phase 11 — Privacy & Security
- Mask account numbers/sensitive identifiers in any logs or displayed output.
- Keep secrets (API keys) out of code via `.env` + `.gitignore`.
- Write a short "Privacy Considerations" section for your README, even if using synthetic data — shows you'd handle it correctly with real data.

### Phase 12 — API & Deployment
- Wrap the full pipeline in a FastAPI service with a `/chat` endpoint (accepts message + session id, returns response).
- Containerize with Docker.
- Optional: simple frontend (Streamlit or a minimal React chat UI) so it's demoable, not just an API.

### Phase 13 — Evaluation & Error Analysis
- Build a labeled test set covering each component: 20-30 NL queries, 100+ categorization examples, a handful of anomaly/forecast scenarios.
- Report metrics per component (not just "the chatbot works") — this is what makes the project defensible in an interview.
- Do error analysis: categorize failure types (wrong category, wrong SQL translation, missed anomaly, bad forecast) and discuss root causes for each.

### Phase 14 — Documentation (final case-study README)
Structure:
1. **Problem** — the real user pain point this solves
2. **Scope & guardrails** — what it explicitly does/doesn't do
3. **Architecture** — diagram + component breakdown
4. **Tradeoffs considered** — categorization approach, forecasting model, router design (rule-based vs. LLM), each with the rejected alternative and why
5. **Results** — metrics per component, with numbers
6. **Example conversations** — 2-3 real transcripts showing multi-turn memory and tool routing in action
7. **Limitations** — what breaks (e.g., ambiguous NL queries, cold-start forecasting with little data)
8. **Privacy & responsible-AI notes** — guardrail test cases, PII handling
9. **What I'd do with more time** — roadmap (multi-account support, real bank API integration via Plaid, etc.)

---

## 5. Common Failure Modes to Watch For

- **Categorizer overfits to your synthetic data's naming patterns** — test with unseen merchant string formats to check generalization.
- **NL-to-SQL generates a query that's syntactically valid but semantically wrong** (e.g., wrong date range) — always show the user the interpreted query/timeframe, not just the answer, so errors are visible.
- **Anomaly detector flags normal seasonal spikes as anomalies** (e.g., December spending) — account for seasonality if your data covers enough time, or explicitly note this as a known limitation.
- **Forecast on sparse/short history is unreliable** — enforce a minimum data threshold before offering a forecast, and say so if not met.
- **Router misclassifies intent** (e.g., treats a forecast question as a simple query) — log routing decisions so you can audit and improve this.
- **Guardrails only tested on obvious cases** — test borderline phrasing too (e.g., "is now a good time to spend more on X" vs. an explicit "should I invest").

---

## 6. Suggested Tech Stack

- **Language:** Python
- **Data/storage:** `pandas`, SQLite (or Postgres for a more "production" feel)
- **Categorization:** `scikit-learn` (baseline) → `sentence-transformers` embeddings (upgrade)
- **NL-to-Query:** LLM API + `sqlglot` for query validation
- **Anomaly detection:** `scikit-learn` (IsolationForest) or simple statistical thresholds
- **Forecasting:** `Prophet` or `statsmodels`
- **Orchestration:** LangChain agents, or a custom lightweight router (recommended to build the router yourself first — shows deeper understanding than only using a framework)
- **Backend:** FastAPI + Pydantic
- **Frontend (optional):** Streamlit for a fast demoable UI
- **Deployment:** Docker
- **Eval:** custom harness + `pytest`

---

## 7. What This Project Proves in an Interview

- You can combine structured data (SQL/pandas) and unstructured NLP (chat, categorization) in one coherent system — a genuinely rare combination in portfolios.
- You understand agent orchestration: deciding *which* tool to call, not just calling one model.
- You think about time-series problems (forecasting, anomaly detection) with proper baselines and evaluation.
- You take responsible-AI seriously in a regulated domain — guardrails and privacy aren't an afterthought.
- You evaluate each component separately, not just eyeball the end-to-end chatbot — this is what distinguishes a rigorous builder from someone who shipped a demo.

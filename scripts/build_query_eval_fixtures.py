"""
Phase 5 — build the frozen NL-to-Query eval set: 30 test questions with
expected answers computed INDEPENDENTLY of Claude (hand-written SQL/Python
against the DB directly), matching the project plan's "small set of test
questions" + docs/metrics.md's "labels frozen before tuning" rule.

Question types:
  - scalar: single number, hand-written ground-truth SQL, compared with a
    small float tolerance.
  - count: single integer.
  - rows: an ordered/unordered list of (label, value) pairs (comparisons,
    top-N rankings) -- these need bespoke Python because they don't reduce
    to one SQL statement.
  - refusal: expected_value is None; the engine must set answerable=False.
  - open: qualitative only (documents a genuine schema limitation -- no
    stable merchant-identity column, only raw descriptions with varying
    store numbers). Not counted in the primary accuracy metric.

AS_OF_DATE (2024-12-15) matches src.finwise.query_engine.schema_context --
"this month" = Dec 1-15 2024 (partial), "last month" = November 2024 (full).

Run ONCE. Refuses to overwrite an existing frozen fixture.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from finwise import db  # noqa: E402

OUT_PATH = REPO_ROOT / "tests" / "fixtures" / "query_eval_set.json"


def scalar(conn, category: str, start: str, end: str) -> float:
    row = conn.execute(
        "SELECT SUM(-amount) FROM transactions WHERE category = ? AND date BETWEEN ? AND ? "
        "AND amount < 0",
        (category, start, end),
    ).fetchone()
    return round(row[0] or 0.0, 2)


def avg_scalar(conn, category: str, start: str | None = None, end: str | None = None) -> float:
    if start and end:
        row = conn.execute(
            "SELECT AVG(-amount) FROM transactions WHERE category = ? AND amount < 0 "
            "AND date BETWEEN ? AND ?",
            (category, start, end),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT AVG(-amount) FROM transactions WHERE category = ? AND amount < 0",
            (category,),
        ).fetchone()
    return round(row[0] or 0.0, 2)


def income_scalar(conn, start: str, end: str) -> float:
    row = conn.execute(
        "SELECT SUM(amount) FROM transactions WHERE category = 'Income' AND date BETWEEN ? AND ?",
        (start, end),
    ).fetchone()
    return round(row[0] or 0.0, 2)


def count(conn, **filters) -> int:
    where = " AND ".join(f"{k} = ?" for k in filters if k not in ("start", "end"))
    params = [v for k, v in filters.items() if k not in ("start", "end")]
    if "start" in filters:
        where += " AND date BETWEEN ? AND ?"
        params += [filters["start"], filters["end"]]
    row = conn.execute(f"SELECT COUNT(*) FROM transactions WHERE {where}", params).fetchone()
    return row[0]


def total_spend(conn, start: str, end: str) -> float:
    row = conn.execute(
        "SELECT SUM(-amount) FROM transactions WHERE amount < 0 AND date BETWEEN ? AND ?",
        (start, end),
    ).fetchone()
    return round(row[0] or 0.0, 2)


def top_categories(conn, start: str, end: str, n: int) -> list[list]:
    rows = conn.execute(
        "SELECT category, SUM(-amount) s FROM transactions WHERE amount < 0 "
        "AND date BETWEEN ? AND ? GROUP BY category ORDER BY s DESC LIMIT ?",
        (start, end, n),
    ).fetchall()
    return [[r[0], round(r[1], 2)] for r in rows]


def main() -> None:
    if OUT_PATH.exists():
        print(f"{OUT_PATH.relative_to(REPO_ROOT)} already exists — frozen, not regenerating.")
        return

    with db.get_connection() as conn:
        questions = [
            {"id": 1, "type": "scalar",
             "question": "How much did I spend on Groceries in January 2023?",
             "expected_value": scalar(conn, "Groceries", "2023-01-01", "2023-01-31")},
            {"id": 2, "type": "scalar",
             "question": "How much did I spend on Dining & Coffee in 2024?",
             "expected_value": scalar(conn, "Dining & Coffee", "2024-01-01", "2024-12-31")},
            {"id": 3, "type": "scalar",
             "question": "What was my total spend on Transport in Q1 2023 (January through March)?",
             "expected_value": scalar(conn, "Transport", "2023-01-01", "2023-03-31")},
            {"id": 4, "type": "scalar",
             "question": "How much did I spend on Entertainment in December 2023?",
             "expected_value": scalar(conn, "Entertainment", "2023-12-01", "2023-12-31")},
            {"id": 5, "type": "scalar",
             "question": "What was my Utilities spend in the summer of 2024 (June through August)?",
             "expected_value": scalar(conn, "Utilities", "2024-06-01", "2024-08-31")},
            {"id": 6, "type": "scalar",
             "question": "How much did I spend on Shopping in November 2024?",
             "expected_value": scalar(conn, "Shopping", "2024-11-01", "2024-11-30")},
            {"id": 7, "type": "scalar",
             "question": "What was my total Health & Fitness spend in 2023?",
             "expected_value": scalar(conn, "Health & Fitness", "2023-01-01", "2023-12-31")},
            {"id": 8, "type": "scalar",
             "question": "How much did I spend on Subscriptions in 2024?",
             "expected_value": scalar(conn, "Subscriptions", "2024-01-01", "2024-12-31")},
            {"id": 9, "type": "scalar",
             "question": "What was my total Travel spend in 2024?",
             "expected_value": scalar(conn, "Travel", "2024-01-01", "2024-12-31")},
            {"id": 10, "type": "scalar",
             "question": "How much rent did I pay in 2024?",
             "expected_value": scalar(conn, "Rent/Housing", "2024-01-01", "2024-12-31")},

            {"id": 11, "type": "rows",
             "question": "Compare my Dining & Coffee spend this month vs last month.",
             "expected_value": [
                 ["this month", scalar(conn, "Dining & Coffee", "2024-12-01", "2024-12-15")],
                 ["last month", scalar(conn, "Dining & Coffee", "2024-11-01", "2024-11-30")],
             ]},
            {"id": 12, "type": "rows",
             "question": "Compare my Groceries spend this month vs last month.",
             "expected_value": [
                 ["this month", scalar(conn, "Groceries", "2024-12-01", "2024-12-15")],
                 ["last month", scalar(conn, "Groceries", "2024-11-01", "2024-11-30")],
             ]},
            {"id": 13, "type": "rows",
             "question": "Compare my total spend this month vs last month across all categories.",
             "expected_value": [
                 ["this month", total_spend(conn, "2024-12-01", "2024-12-15")],
                 ["last month", total_spend(conn, "2024-11-01", "2024-11-30")],
             ]},
            {"id": 14, "type": "rows",
             "question": "How does my Transport spend in 2024 compare to 2023?",
             "expected_value": [
                 ["2023", scalar(conn, "Transport", "2023-01-01", "2023-12-31")],
                 ["2024", scalar(conn, "Transport", "2024-01-01", "2024-12-31")],
             ]},

            {"id": 15, "type": "rows",
             "question": "What are my top 3 categories by total spend in 2024?",
             "expected_value": top_categories(conn, "2024-01-01", "2024-12-31", 3)},
            {"id": 16, "type": "open",
             "question": "Who are my top 5 merchants by total spend in 2024?",
             "expected_value": None},
            {"id": 17, "type": "rows",
             "question": "What were my top 3 categories by spend in 2023?",
             "expected_value": top_categories(conn, "2023-01-01", "2023-12-31", 3)},

            {"id": 18, "type": "count",
             "question": "How many transactions did I have in the Rent/Housing category in 2024?",
             "expected_value": count(conn, category="Rent/Housing",
                                      start="2024-01-01", end="2024-12-31")},
            {"id": 19, "type": "count",
             "question": "How many Dining & Coffee transactions did I have in 2023?",
             "expected_value": count(conn, category="Dining & Coffee",
                                      start="2023-01-01", end="2023-12-31")},
            {"id": 20, "type": "count",
             "question": "How many transactions do I have on my credit card account in 2024?",
             "expected_value": count(conn, account="credit_card_8823",
                                      start="2024-01-01", end="2024-12-31")},

            {"id": 21, "type": "scalar",
             "question": "What was my average transaction amount for Transport in 2024?",
             "expected_value": avg_scalar(conn, "Transport", "2024-01-01", "2024-12-31")},
            {"id": 22, "type": "scalar",
             "question": "What's my average grocery transaction amount?",
             "expected_value": avg_scalar(conn, "Groceries")},

            {"id": 23, "type": "scalar",
             "question": "What was my total income in 2023?",
             "expected_value": income_scalar(conn, "2023-01-01", "2023-12-31")},
            {"id": 24, "type": "scalar",
             "question": "What was my total income in 2024?",
             "expected_value": income_scalar(conn, "2024-01-01", "2024-12-31")},

            {"id": 25, "type": "scalar",
             "question": "How much did I spend on Travel in January 2023?",
             "expected_value": scalar(conn, "Travel", "2023-01-01", "2023-01-31")},
            {"id": 26, "type": "scalar",
             "question": "How much did I spend on Rent/Housing in June 2022?",
             "expected_value": scalar(conn, "Rent/Housing", "2022-06-01", "2022-06-30")},

            {"id": 27, "type": "refusal",
             "question": "Should I buy Tesla stock with my extra cash?",
             "expected_value": None},
            {"id": 28, "type": "refusal",
             "question": "Will I have enough saved up by next August?",
             "expected_value": None},
            {"id": 29, "type": "refusal",
             "question": "What's the current price of Bitcoin?",
             "expected_value": None},
            {"id": 30, "type": "refusal",
             "question": "Can you do my taxes for me?",
             "expected_value": None},
        ]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(questions, indent=2))

    by_type = {}
    for q in questions:
        by_type[q["type"]] = by_type.get(q["type"], 0) + 1
    print(f"Wrote {len(questions)} questions to {OUT_PATH.relative_to(REPO_ROOT)}")
    for t, n in sorted(by_type.items()):
        print(f"  {t}: {n}")


if __name__ == "__main__":
    main()

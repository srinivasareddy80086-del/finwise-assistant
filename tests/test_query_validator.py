import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest  # noqa: E402

from finwise.query_engine.validator import SQLValidationError, validate_sql  # noqa: E402


class TestValidSelectPassesThrough:
    def test_simple_select(self):
        result = validate_sql("SELECT SUM(amount) FROM transactions WHERE category = 'Groceries'")
        assert "SELECT" in result.upper()

    def test_adds_limit_when_missing(self):
        result = validate_sql("SELECT * FROM transactions")
        assert "LIMIT" in result.upper()

    def test_preserves_existing_limit(self):
        result = validate_sql("SELECT * FROM transactions LIMIT 10")
        assert "LIMIT 10" in result.upper()

    def test_aggregate_with_group_by(self):
        result = validate_sql(
            "SELECT category, SUM(amount) FROM transactions GROUP BY category ORDER BY 2 DESC"
        )
        assert "GROUP BY" in result.upper()


class TestRejectsNonSelect:
    def test_rejects_insert(self):
        with pytest.raises(SQLValidationError, match="only SELECT"):
            validate_sql("INSERT INTO transactions (id, date) VALUES (9999, '2024-01-01')")

    def test_rejects_update(self):
        with pytest.raises(SQLValidationError, match="only SELECT"):
            validate_sql("UPDATE transactions SET category = 'Other' WHERE id = 1")

    def test_rejects_delete(self):
        with pytest.raises(SQLValidationError, match="only SELECT"):
            validate_sql("DELETE FROM transactions WHERE id = 1")

    def test_rejects_drop(self):
        with pytest.raises(SQLValidationError):
            validate_sql("DROP TABLE transactions")

    def test_rejects_pragma(self):
        with pytest.raises(SQLValidationError):
            validate_sql("PRAGMA table_info(transactions)")


class TestRejectsStatementChaining:
    def test_rejects_semicolon_injection(self):
        with pytest.raises(SQLValidationError, match="exactly one"):
            validate_sql("SELECT * FROM transactions; DROP TABLE transactions")

    def test_rejects_semicolon_injection_select_then_delete(self):
        with pytest.raises(SQLValidationError, match="exactly one"):
            validate_sql(
                "SELECT SUM(amount) FROM transactions; DELETE FROM transactions WHERE 1=1"
            )


class TestRejectsDisallowedTablesAndColumns:
    def test_rejects_unknown_table(self):
        with pytest.raises(SQLValidationError, match="disallowed table"):
            validate_sql("SELECT * FROM sqlite_master")

    def test_rejects_unknown_table_via_join(self):
        with pytest.raises(SQLValidationError, match="disallowed table"):
            validate_sql(
                "SELECT * FROM transactions JOIN users ON transactions.id = users.txn_id"
            )

    def test_rejects_unknown_column(self):
        with pytest.raises(SQLValidationError, match="disallowed column"):
            validate_sql("SELECT password FROM transactions")


class TestRejectsGarbage:
    def test_rejects_empty_string(self):
        with pytest.raises(SQLValidationError):
            validate_sql("")

    def test_rejects_unparseable_sql(self):
        with pytest.raises(SQLValidationError):
            validate_sql("SELEKT * FRM transactions WHERE ???")

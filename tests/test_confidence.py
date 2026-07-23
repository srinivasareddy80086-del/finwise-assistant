import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.query_engine.confidence import (  # noqa: E402
    companion_count_sql,
    hedge_for_sample_size,
)


class TestCompanionCountSql:
    def test_avg_query_gets_companion(self):
        sql = "SELECT AVG(-amount) FROM transactions WHERE category = 'Groceries' AND amount < 0"
        companion = companion_count_sql(sql)
        assert companion is not None
        assert "COUNT(*)" in companion
        assert "transactions" in companion
        assert "Groceries" in companion

    def test_sum_query_gets_companion(self):
        sql = "SELECT SUM(-amount) FROM transactions WHERE category = 'Investment' AND amount < 0"
        companion = companion_count_sql(sql)
        assert companion is not None
        assert "COUNT(*)" in companion

    def test_count_query_not_hedged(self):
        sql = "SELECT COUNT(*) FROM transactions WHERE category = 'Rent/Housing'"
        assert companion_count_sql(sql) is None

    def test_group_by_query_not_hedged(self):
        sql = "SELECT category, SUM(-amount) FROM transactions WHERE amount < 0 GROUP BY category"
        assert companion_count_sql(sql) is None

    def test_plain_select_not_hedged(self):
        sql = "SELECT date, description FROM transactions LIMIT 10"
        assert companion_count_sql(sql) is None


class TestHedgeForSampleSize:
    def test_below_threshold_singular(self):
        assert hedge_for_sample_size(1) == (
            "(based on only 1 transaction -- treat this as a rough estimate, "
            "not a stable average)"
        )

    def test_below_threshold_plural(self):
        hedge = hedge_for_sample_size(2)
        assert hedge is not None
        assert "2 transactions" in hedge

    def test_at_threshold_no_hedge(self):
        assert hedge_for_sample_size(3) is None

    def test_above_threshold_no_hedge(self):
        assert hedge_for_sample_size(100) is None

    def test_zero_rows_no_hedge(self):
        # "no matching transactions" is already its own clear message --
        # not a sample-size confidence issue.
        assert hedge_for_sample_size(0) is None

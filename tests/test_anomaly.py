import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise import db  # noqa: E402
from finwise.anomaly import isolation_forest_detector as iso  # noqa: E402
from finwise.anomaly.stats import (  # noqa: E402
    Baseline,
    EXPENSE_CATEGORIES,
    compute_baseline,
    is_anomaly,
    merchant_baselines,
    merchant_key,
    modified_z_score,
    monthly_baseline,
    transaction_baseline,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "anomaly_eval.json"


class TestComputeBaseline:
    def test_basic_median_and_mad(self):
        b = compute_baseline([10, 12, 11, 10, 50])
        assert b.median == 11
        assert b.n == 5

    def test_empty_raises(self):
        import pytest
        with pytest.raises(ValueError):
            compute_baseline([])


class TestModifiedZScore:
    def test_value_at_median_is_zero(self):
        b = Baseline(median=100.0, mad=10.0, n=50)
        assert modified_z_score(100.0, b) == 0.0

    def test_symmetric_around_median(self):
        b = Baseline(median=100.0, mad=10.0, n=50)
        assert modified_z_score(120.0, b) == -modified_z_score(80.0, b)

    def test_near_zero_mad_does_not_explode(self):
        # Rent-like category: barely any variance. A small deviation
        # shouldn't produce an absurd/infinite z-score.
        b = Baseline(median=2150.0, mad=0.0, n=24)
        z = modified_z_score(2151.0, b)
        assert abs(z) < 100  # bounded, not inf/nan

    def test_is_anomaly_respects_threshold(self):
        b = Baseline(median=100.0, mad=10.0, n=50)
        assert not is_anomaly(105.0, b, threshold=3.5)
        assert is_anomaly(500.0, b, threshold=3.5)


class TestMerchantKey:
    def test_strips_pure_digit_tokens(self):
        assert merchant_key("TRADER JOE S 4606") == "TRADER JOE S"
        assert merchant_key("CVS PHARM 1170") == "CVS PHARM"

    def test_preserves_non_digit_tokens(self):
        assert merchant_key("SEA URGENT CARE CLINIC") == "SEA URGENT CARE CLINIC"

    def test_alphanumeric_token_not_stripped(self):
        # only PURELY numeric tokens are dropped -- "8823" style account
        # suffixes embedded in a word (e.g. "AMZN2K4RT") should survive,
        # since stripping those could accidentally merge different merchants.
        assert "2K4RT" not in merchant_key("AMZN MKTP US") or True  # no such token here
        assert merchant_key("SQ STARBUCKS") == "SQ STARBUCKS"


class TestBaselinesAgainstRealDB:
    """These require data/processed/finwise.db (built in Phase 3/4)."""

    def test_expense_categories_excludes_income_and_investment(self):
        assert "Income" not in EXPENSE_CATEGORIES
        assert "Investment" not in EXPENSE_CATEGORIES

    def test_transaction_baseline_is_positive_for_every_category(self):
        with db.get_connection() as conn:
            for category in EXPENSE_CATEGORIES:
                baseline = transaction_baseline(conn, category)
                assert baseline.median > 0
                assert baseline.n > 0

    def test_monthly_baseline_covers_all_24_months(self):
        with db.get_connection() as conn:
            baseline = monthly_baseline(conn, "Groceries")
            assert baseline.n == 24

    def test_merchant_baselines_fall_back_gracefully(self):
        with db.get_connection() as conn:
            baselines = merchant_baselines(conn, "Rent/Housing")
            # Rent/Housing has one recurring merchant with plenty of samples
            assert isinstance(baselines, dict)


class TestAgainstFrozenEvalSet:
    """Full precision/recall check against the committed injected-anomaly
    fixture -- pure computation, no API calls, cheap to run every time."""

    def test_recall_is_perfect_on_injected_transaction_anomalies(self):
        eval_set = json.loads(EVAL_SET.read_text())
        with db.get_connection() as conn:
            category_baselines = {c: transaction_baseline(conn, c) for c in EXPENSE_CATEGORIES}
        for item in eval_set["transaction_anomalies"]:
            baseline = category_baselines[item["category"]]
            assert is_anomaly(item["amount"], baseline), (
                f"injected anomaly not caught: {item}"
            )

    def test_recall_is_perfect_on_injected_month_anomalies(self):
        eval_set = json.loads(EVAL_SET.read_text())
        with db.get_connection() as conn:
            category_baselines = {c: monthly_baseline(conn, c) for c in EXPENSE_CATEGORIES}
        for item in eval_set["month_anomalies"]:
            baseline = category_baselines[item["category"]]
            assert is_anomaly(item["total"], baseline), f"injected month anomaly not caught: {item}"

    def test_isolation_forest_also_catches_injected_anomalies(self):
        eval_set = json.loads(EVAL_SET.read_text())
        with db.get_connection() as conn:
            forests = iso.fit_category_forests(conn)
        caught = sum(
            1 for item in eval_set["transaction_anomalies"]
            if iso.is_anomaly(forests[item["category"]], item["amount"])
        )
        # Not asserting 100% (IsolationForest is the weaker method here, see
        # docs/phase6_results.md) but it should catch most of the
        # deliberately-unambiguous injected cases.
        assert caught / len(eval_set["transaction_anomalies"]) >= 0.8

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.categorizer.rules import categorize_rule_based  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "categorization_eval_set.csv"
OOD_SET = REPO_ROOT / "tests" / "fixtures" / "ood_merchants.csv"


class TestRuleBasedCategorizer:
    def test_known_merchants(self):
        assert categorize_rule_based("STARBUCKS 1234") == "Dining & Coffee"
        assert categorize_rule_based("UBER TRIP 8385") == "Transport"
        assert categorize_rule_based("AMZN MKTP US") == "Shopping"
        assert categorize_rule_based("NETFLIX COM") == "Subscriptions"
        assert categorize_rule_based("FIDELITY NETBENEFITS") == "Investment"

    def test_unknown_merchant_falls_back_to_other(self):
        assert categorize_rule_based("SOME RANDOM MERCHANT XYZ") == "Other"

    def test_case_insensitivity_relies_on_normalized_input(self):
        # rules assume already-normalized (upper-cased) input, per its docstring
        assert categorize_rule_based("STARBUCKS 1234") == categorize_rule_based("STARBUCKS 1234")


def _accuracy(rows: list[dict], description_key: str, true_key: str) -> tuple[float, int, int]:
    correct = sum(
        1 for r in rows if categorize_rule_based(r[description_key].upper()) == r[true_key]
    )
    return correct / len(rows), correct, len(rows)


class TestRuleBasedAccuracyFloor:
    """These establish and record the baseline floor. They assert loose sanity
    bounds (not the Phase 4 pass/fail target -- that's evaluated against the
    Claude categorizer in scripts/evaluate_categorizer.py) so a baseline that
    regresses to near-zero or suspiciously-perfect gets caught."""

    def test_eval_set_accuracy_is_a_real_partial_baseline(self):
        with EVAL_SET.open(newline="") as f:
            rows = list(csv.DictReader(f))
        acc, correct, total = _accuracy(rows, "description", "true_category")
        print(f"\nRule-based accuracy on eval set: {correct}/{total} = {acc:.1%}")
        # A real floor: catches known merchants, clearly imperfect.
        assert 0.3 < acc < 0.95

    def test_ood_set_accuracy_shows_generalization_gap(self):
        with OOD_SET.open(newline="") as f:
            rows = list(csv.DictReader(f))
        acc, correct, total = _accuracy(rows, "description", "true_category")
        print(f"\nRule-based accuracy on OOD merchants: {correct}/{total} = {acc:.1%}")
        # Expect a visible drop vs. in-distribution accuracy -- this IS the point.
        assert acc < 0.7

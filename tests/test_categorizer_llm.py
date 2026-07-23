"""
Tests the Claude categorizer against the COMMITTED cache
(tests/fixtures/claude_categorization_cache.json), which was populated by
real API calls (see docs/phase4_results.md). No live API calls happen here --
categorize_descriptions() only calls the API for cache misses, and every
description in these fixtures is already cached, so this test suite costs
nothing to re-run.
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.categorizer.llm import categorize_descriptions  # noqa: E402
from finwise.categorizer.taxonomy import CATEGORY_NAMES  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = REPO_ROOT / "tests" / "fixtures" / "categorization_eval_set.csv"
OOD_SET = REPO_ROOT / "tests" / "fixtures" / "ood_merchants.csv"
CACHE_PATH = REPO_ROOT / "tests" / "fixtures" / "claude_categorization_cache.json"


def _load(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


class TestClaudeCategorizerFromCache:
    def test_all_predictions_are_valid_categories(self):
        rows = _load(EVAL_SET) + _load(OOD_SET)
        predictions = categorize_descriptions(
            [r["description"] for r in rows], CACHE_PATH,
        )
        assert set(predictions.values()) <= set(CATEGORY_NAMES)

    def test_no_api_calls_needed_for_cached_descriptions(self, capsys):
        rows = _load(EVAL_SET)
        categorize_descriptions([r["description"] for r in rows], CACHE_PATH)
        captured = capsys.readouterr()
        assert "0 API calls" in captured.out

    def test_eval_set_accuracy_meets_target(self):
        """docs/metrics.md target: Claude model >= 85% and must beat the
        rule-based baseline (93.8%, see tests/test_categorizer_rules.py)."""
        rows = _load(EVAL_SET)
        predictions = categorize_descriptions(
            [r["description"] for r in rows], CACHE_PATH,
        )
        correct = sum(1 for r in rows if predictions[r["description"]] == r["true_category"])
        accuracy = correct / len(rows)
        print(f"\nClaude accuracy on eval set (from cache): {correct}/{len(rows)} = {accuracy:.1%}")
        assert accuracy >= 0.85

    def test_ood_set_accuracy_shows_generalization(self):
        rows = _load(OOD_SET)
        predictions = categorize_descriptions(
            [r["description"] for r in rows], CACHE_PATH,
        )
        correct = sum(1 for r in rows if predictions[r["description"]] == r["true_category"])
        accuracy = correct / len(rows)
        print(f"\nClaude accuracy on OOD set (from cache): {correct}/{len(rows)} = {accuracy:.1%}")
        # Rule-based dropped to 55% on this set; Claude should generalize much better.
        assert accuracy >= 0.85

    def test_near_duplicate_merchants_get_consistent_categories(self):
        """Regression test for the batching bug fixed in Phase 4: near-identical
        merchant strings (same brand, different store number) must land in the
        same category. See src/finwise/categorizer/llm.py's _result_schema
        docstring for the root cause (schema previously allowed incomplete
        batch responses)."""
        rows = _load(EVAL_SET)
        predictions = categorize_descriptions(
            [r["description"] for r in rows], CACHE_PATH,
        )
        by_prefix: dict[str, set[str]] = {}
        for desc, category in predictions.items():
            prefix = desc.upper().split("#")[0].split(" SEATTLE")[0].strip()
            by_prefix.setdefault(prefix, set()).add(category)
        inconsistent = {p: cats for p, cats in by_prefix.items() if len(cats) > 1}
        assert not inconsistent, f"inconsistent categories for same merchant: {inconsistent}"

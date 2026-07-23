import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.cleaning import (  # noqa: E402
    CleanedRow,
    RejectedRow,
    clean_description,
    clean_row,
    dedupe,
    normalize_description,
    parse_amount,
    parse_date,
)


class TestParseAmount:
    def test_plain_negative(self):
        assert parse_amount("-64.98") == -64.98

    def test_currency_symbol(self):
        assert parse_amount("-$89.44") == -89.44
        assert parse_amount("$27.23") == 27.23

    def test_thousands_separator(self):
        assert parse_amount("-1,234.56") == -1234.56

    def test_whitespace(self):
        assert parse_amount("  -64.98  ") == -64.98

    def test_na_is_unparseable(self):
        assert parse_amount("N/A") is None
        assert parse_amount("na") is None
        assert parse_amount("") is None

    def test_garbage_is_unparseable(self):
        assert parse_amount("not a number") is None


class TestParseDate:
    def test_iso_format(self):
        assert parse_date("2024-10-16") == date(2024, 10, 16)

    def test_us_format_recovered(self):
        assert parse_date("08/14/2024") == date(2024, 8, 14)

    def test_blank_is_unparseable(self):
        assert parse_date("") is None
        assert parse_date("   ") is None

    def test_invalid_day_is_unparseable(self):
        # generator injects "YYYY-MM-32" as a deliberately bad calendar date
        assert parse_date("2023-06-32") is None


class TestDescriptionCleaning:
    def test_collapses_internal_whitespace(self):
        assert clean_description("CORNER  DINER") == "CORNER DINER"
        assert clean_description("Starbucks   Coffee") == "Starbucks Coffee"

    def test_strips_leading_trailing(self):
        assert clean_description("  SAFEWAY #123  ") == "SAFEWAY #123"

    def test_preserves_case(self):
        assert clean_description("Trader Joe's") == "Trader Joe's"

    def test_normalize_strips_punctuation_and_uppercases(self):
        assert normalize_description("SQ *STARBUCKS") == "SQ STARBUCKS"
        assert normalize_description("Trader Joe's") == "TRADER JOE S"
        assert normalize_description("Starbucks   Coffee") == "STARBUCKS COFFEE"


class TestCleanRow:
    def test_happy_path(self):
        result = clean_row(1, "2024-10-16", "BEST BUY 008715", "-$89.44", "credit_card_8823")
        assert isinstance(result, CleanedRow)
        assert result.txn_date == date(2024, 10, 16)
        assert result.amount == -89.44
        assert result.description == "BEST BUY 008715"
        assert result.description_norm == "BEST BUY 008715"

    def test_bad_date_is_rejected(self):
        result = clean_row(1, "", "SAFEWAY", "-10.00", "checking_4471")
        assert isinstance(result, RejectedRow)
        assert result.reason == "unparseable_date"

    def test_bad_amount_is_rejected(self):
        result = clean_row(1, "2024-01-01", "SAFEWAY", "N/A", "checking_4471")
        assert isinstance(result, RejectedRow)
        assert result.reason == "unparseable_amount"

    def test_us_date_and_currency_amount_both_recovered(self):
        result = clean_row(1, "08/14/2024", "AMZN MKTP US", "-$60.05", "credit_card_8823")
        assert isinstance(result, CleanedRow)
        assert result.txn_date == date(2024, 8, 14)
        assert result.amount == -60.05


class TestDedupe:
    def test_exact_duplicate_removed(self):
        rows = [
            clean_row(1, "2024-03-03", "Starbucks   Coffee", "-10.51", "credit_card_8823"),
            clean_row(2, "2024-03-03", "Starbucks   Coffee", "-10.51", "credit_card_8823"),
        ]
        kept, dropped = dedupe(rows)
        assert len(kept) == 1
        assert kept[0].id == 1
        assert len(dropped) == 1
        assert dropped[0].id == 2

    def test_lower_id_kept_regardless_of_input_order(self):
        rows = [
            clean_row(5, "2024-01-01", "SAFEWAY #123", "-40.00", "checking_4471"),
            clean_row(2, "2024-01-01", "SAFEWAY #123", "-40.00", "checking_4471"),
        ]
        kept, dropped = dedupe(rows)
        assert kept[0].id == 2
        assert dropped[0].id == 5

    def test_different_amount_not_a_duplicate(self):
        rows = [
            clean_row(1, "2024-01-01", "SAFEWAY #123", "-40.00", "checking_4471"),
            clean_row(2, "2024-01-01", "SAFEWAY #123", "-41.00", "checking_4471"),
        ]
        kept, dropped = dedupe(rows)
        assert len(kept) == 2
        assert len(dropped) == 0

    def test_different_description_formatting_still_matches_via_norm(self):
        rows = [
            clean_row(1, "2024-01-01", "SQ *STARBUCKS", "-5.00", "checking_4471"),
            clean_row(2, "2024-01-01", "SQ  *STARBUCKS", "-5.00", "checking_4471"),
        ]
        kept, dropped = dedupe(rows)
        assert len(kept) == 1
        assert len(dropped) == 1

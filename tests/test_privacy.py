"""
Phase 11 — PII masking and safe-logging tests. Uses temp log files and
unique logger names per test (not the shared application logger) so tests
don't interfere with each other or pollute the real logs/finwise.log.
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from finwise.privacy.logging_config import get_logger  # noqa: E402
from finwise.privacy.masking import (  # noqa: E402
    mask_account_identifier,
    mask_api_key,
    mask_card_numbers,
    mask_pii,
    mask_ssn,
)


class TestMaskAccountIdentifier:
    def test_checking_account(self):
        assert mask_account_identifier("checking_4471") == "checking_****"

    def test_credit_card_account(self):
        assert mask_account_identifier("credit_card_8823") == "credit_card_****"

    def test_preserves_account_type_masks_digits(self):
        result = mask_account_identifier("savings_1234")
        assert result == "savings_****"
        assert "1234" not in result

    def test_within_a_larger_log_line(self):
        line = "Anomaly flagged: date=2024-12-11 account=checking_4471 category=Shopping"
        masked = mask_account_identifier(line)
        assert "checking_4471" not in masked
        assert "checking_****" in masked
        assert "2024-12-11" in masked  # unrelated content untouched


class TestMaskCardNumbers:
    """Requires real card/account context (a field name), not a bare
    digit-count check -- see the module docstring and docs/phase11_results.md
    for why: a bare-digit-count version flagged ordinary transaction/order
    IDs as card numbers and corrupted surrounding text when it did."""

    def test_sixteen_digit_card_with_context_masked_except_last_four(self):
        result = mask_card_numbers("card_number=4111111111111111")
        assert result == "card_number=************1111"

    def test_spaced_card_number_with_context_masked(self):
        result = mask_card_numbers("cc: 4111 1111 1111 1111")
        assert "1111" in result
        assert "4111 1111 1111" not in result

    def test_short_number_not_masked(self):
        # A 4-digit store number shouldn't be treated as a card number.
        assert mask_card_numbers("store #4521") == "store #4521"

    def test_bare_digit_run_with_no_context_not_masked(self):
        """The core Bug 2 fix: no card/account keyword nearby -> untouched,
        even though the digit count alone would have matched the old regex."""
        assert mask_card_numbers("4111111111111111") == "4111111111111111"

    def test_ordinary_transaction_id_not_masked(self):
        text = "Transaction id 4471088234567 processed in batch 15"
        assert mask_card_numbers(text) == text

    def test_ordinary_order_reference_not_masked(self):
        text = "Order ref 20241211-0034567-89"
        assert mask_card_numbers(text) == text

    def test_masking_a_card_number_does_not_corrupt_trailing_text(self):
        """The original corruption bug: the old pattern's trailing optional
        separator ate the space after the last digit, merging adjacent
        words ('4567 processed' -> '4567processed'). Confirm fixed."""
        text = "card_number=4111111111111111 was declined at checkout"
        result = mask_card_numbers(text)
        assert " was declined at checkout" in result
        assert "4111111111111111" not in result


class TestMaskSSN:
    def test_ssn_pattern_masked(self):
        assert mask_ssn("SSN: 123-45-6789") == "SSN: ***-**-****"

    def test_non_ssn_dashes_untouched(self):
        assert mask_ssn("id-42-item") == "id-42-item"


class TestMaskAPIKey:
    def test_anthropic_key_masked(self):
        fake_key = "sk-ant-api03-FAKE1234567890abcdefFAKE"
        result = mask_api_key(f"Using key {fake_key} for request")
        assert fake_key not in result
        assert "REDACTED" in result

    def test_key_split_by_a_literal_newline_is_still_fully_masked(self):
        """Bug 1 regression: a secret with a literal \\n embedded in the
        middle (e.g. a wrapped exception message) used to leak the
        fragment after the line break, since the character class doesn't
        span newlines and the continuation has no 'sk-ant-' prefix to
        re-trigger matching on its own."""
        fake_key = "sk-ant-api03-SPLITACROSSLINES123456789"
        part1, part2 = fake_key[:20], fake_key[20:]
        text = f"leak: {part1}\n{part2}"
        result = mask_api_key(text)
        assert part2 not in result, f"fragment leaked: {result!r}"
        assert "REDACTED" in result

    def test_key_split_at_a_different_point_with_indented_continuation(self):
        """A second newline-split variant: different split offset, and the
        continuation line has leading whitespace (as a real traceback
        frame would), to confirm the fix isn't narrowly tuned to one exact
        split shape."""
        fake_key = "sk-ant-api03-ANOTHERSECRETVALUE987654321"
        part1, part2 = fake_key[:15], fake_key[15:]
        text = f"auth error, key={part1}\n    {part2} rejected"
        result = mask_api_key(text)
        assert part2 not in result, f"fragment leaked: {result!r}"
        assert " rejected" in result  # legitimate trailing text preserved
        assert "REDACTED" in result


class TestMaskPii:
    def test_combines_all_rules(self):
        text = "account=checking_4471 key=sk-ant-FAKEKEY1234567890 ssn=123-45-6789"
        masked = mask_pii(text)
        assert "checking_4471" not in masked
        assert "sk-ant-FAKEKEY1234567890" not in masked
        assert "123-45-6789" not in masked

    def test_leaves_non_pii_content_untouched(self):
        text = "Total spend in Groceries category: $722.02 for 15 transactions"
        assert mask_pii(text) == text


class TestLoggingFilterAppliesAutomatically:
    """The whole point: nothing calling the logger has to remember to mask
    anything -- the filter does it for every record, every time."""

    def test_account_identifier_masked_in_actual_log_output(self, tmp_path):
        log_file = tmp_path / "test.log"
        logger = get_logger("test.privacy.account", log_file=log_file)
        logger.info("Anomaly flagged: account=checking_4471 amount=389.54")

        content = log_file.read_text()
        assert "checking_4471" not in content
        assert "checking_****" in content

    def test_percent_style_args_also_masked(self, tmp_path):
        """logger.info("...%s...", value) -- args are masked too, not just
        a pre-formatted message string."""
        log_file = tmp_path / "test.log"
        logger = get_logger("test.privacy.args", log_file=log_file)
        logger.info("account=%s category=%s", "credit_card_8823", "Shopping")

        content = log_file.read_text()
        assert "credit_card_8823" not in content
        assert "credit_card_****" in content

    def test_before_after_masking_example(self, tmp_path):
        """Concrete before/after, for docs/phase11_results.md."""
        log_file = tmp_path / "test.log"
        logger = get_logger("test.privacy.beforeafter", log_file=log_file)

        raw_message = "Anomaly flagged: date=2024-12-11 account=checking_4471 category=Shopping amount=389.54"
        logger.info(raw_message)
        logged_line = log_file.read_text().strip().split(": ", 2)[-1]

        assert "checking_4471" in raw_message  # confirms the input DID contain raw PII
        assert "checking_4471" not in logged_line  # confirms it never reached the file
        assert "checking_****" in logged_line


class TestNoSecretsLeakIntoLogsOrErrorTraces:
    """docs/metrics.md Phase 11 requirement: confirm no raw secrets or
    account numbers leak into logs OR error traces."""

    def test_api_key_in_a_logged_exception_message_is_masked(self, tmp_path):
        log_file = tmp_path / "test.log"
        logger = get_logger("test.privacy.exception", log_file=log_file)
        fake_key = "sk-ant-api03-REALLYSECRETVALUE1234567890"

        try:
            raise RuntimeError(f"API call failed using key {fake_key}")
        except RuntimeError as e:
            logger.exception("Request failed: %s", str(e))

        content = log_file.read_text()
        assert fake_key not in content
        assert "REDACTED" in content

    def test_traceback_text_itself_is_masked_when_logged(self, tmp_path):
        """logger.exception() also formats the traceback into the record --
        confirm a key embedded in a raised exception's message doesn't
        survive even in the traceback portion of the log line."""
        log_file = tmp_path / "test.log"
        logger = get_logger("test.privacy.traceback", log_file=log_file)
        fake_key = "sk-ant-api03-TRACEBACKSECRET9876543210"

        def _raise():
            raise ValueError(f"bad request, key={fake_key}")

        try:
            _raise()
        except ValueError:
            logger.exception("Unhandled error in categorizer call")

        content = log_file.read_text()
        assert fake_key not in content

    def test_env_api_key_never_appears_in_orchestrator_logs(self, tmp_path, monkeypatch):
        """Even if code accidentally logged the real configured API key
        (e.g. a debug line someone left in), the masking filter must catch
        it -- this simulates that mistake directly rather than trusting it
        never happens."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-api03-ACCIDENTALLYLOGGEDKEY000")
        log_file = tmp_path / "test.log"
        logger = get_logger("test.privacy.envkey", log_file=log_file)

        import os
        logger.info("Debug: configured key is %s", os.environ["ANTHROPIC_API_KEY"])

        content = log_file.read_text()
        assert "ACCIDENTALLYLOGGEDKEY000" not in content


class TestOrchestratorAnomalyLoggingIntegration:
    """End-to-end: the real orchestrator ANOMALY code path
    (route_and_execute -> _run_anomaly_check) against the actual
    application database -- confirm flagged transactions reach the real
    log file with accounts masked, not a hand-built simulation of it."""

    def test_flagged_transactions_logged_with_masked_accounts(self):
        from finwise.conversation.session import Session
        from finwise.privacy.logging_config import LOG_FILE
        from finwise.router.orchestrator import route_and_execute

        result = route_and_execute(Session(), "Have I had any unusual spending recently?")
        assert result.detail.get("n_flagged", 0) > 0, (
            "expected at least one real flagged anomaly in the DB to test against"
        )

        # No unlink/reset here -- FileHandler flushes on every emit, and the
        # assertion (raw values absent, masked values present) is valid
        # regardless of what earlier runs already wrote to this file, since
        # raw account numbers must NEVER appear, on any run.
        content = LOG_FILE.read_text()
        assert "checking_4471" not in content
        assert "credit_card_8823" not in content
        assert "account=checking_****" in content or "account=credit_card_****" in content


class TestCoreModulesUseMaskedLogging:
    """Follow-up verification (2026-07-23): audited which core modules used
    get_logger() vs. plain print(). query_engine, categorizer, forecasting,
    and router all now log through the masked logger -- this class proves
    it end-to-end for each, not just that the import exists."""

    def test_router_logs_every_routing_decision(self):
        """Fulfills a Phase 1 commitment (docs/metrics.md: "Every routing
        decision is logged for audit") that wasn't actually implemented
        until this follow-up found the gap."""
        from finwise.conversation.session import Session
        from finwise.privacy.logging_config import LOG_FILE
        from finwise.router.orchestrator import route_and_execute

        route_and_execute(Session(), "Should I buy Tesla stock?")
        content = LOG_FILE.read_text()
        assert "finwise.routing: Routed message intent=OUT_OF_SCOPE" in content

    def test_query_engine_logs_translation_with_masked_sql(self):
        """The exact cached SQL found during the Task 1 audit
        (WHERE account = 'credit_card_8823', see docs/phase11_results.md)
        must appear masked when logged, even though it comes from a
        pre-Phase-11 cache entry, not a fresh API call."""
        from finwise.privacy.logging_config import LOG_FILE
        from finwise.query_engine.engine import answer_question

        answer_question("How many transactions do I have on my credit card account in 2024?")
        content = LOG_FILE.read_text()
        assert "credit_card_8823" not in content
        assert "credit_card_****" in content

    def test_query_engine_logs_sql_validation_failures(self, monkeypatch):
        from pathlib import Path as _Path

        from finwise.privacy.logging_config import LOG_FILE
        from finwise.query_engine import engine as engine_module
        from finwise.query_engine import translator as translator_module

        # Force a translation that claims answerable=True but returns SQL
        # that fails validation, without a live API call.
        fake_cache = _Path("/tmp/finwise_test_validation_cache.json")
        fake_cache.write_text(
            '{"bogus question": {"answerable": true, "sql": "DROP TABLE transactions", '
            '"interpreted_summary": "x", "refusal_reason": "", "alternative_data_offer": ""}}'
        )
        try:
            answer = engine_module.answer_question("bogus question", cache_path=fake_cache)
            assert not answer.answerable
            assert answer.validation_error is not None
            content = LOG_FILE.read_text()
            assert "rejected by validator" in content
        finally:
            fake_cache.unlink(missing_ok=True)

    def test_forecaster_logs_insufficient_history_refusal(self):
        from finwise.forecasting.forecaster import forecast_series
        from finwise.privacy.logging_config import LOG_FILE

        forecast_series([100.0, 200.0])  # well below MIN_HISTORY_MONTHS
        content = LOG_FILE.read_text()
        assert "Forecast refused: only 2 month" in content

    def test_forecaster_logs_successful_sarima_forecast(self):
        from finwise.forecasting.forecaster import forecast_series
        from finwise.privacy.logging_config import LOG_FILE

        series = [5000 + 50 * i for i in range(20)]
        result = forecast_series(series)
        assert result.method_used == "sarima"
        content = LOG_FILE.read_text()
        assert "Forecast produced via sarima" in content

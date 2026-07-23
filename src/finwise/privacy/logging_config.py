"""
Phase 11 — application logging, with PII masking applied automatically to
every record via a logging.Filter. Nothing that calls get_logger() has to
remember to mask anything itself -- see masking.py's docstring for why that
matters (the same "consistency lives in code, not per-call-site" lesson
Phase 10 already applied to decline wording).

Log files are gitignored (see .gitignore's existing "Logs" section from
Phase 1) -- these are local runtime artifacts, not project source.
"""

from __future__ import annotations

import logging
from pathlib import Path

from finwise.privacy.masking import mask_pii

LOG_DIR = Path(__file__).resolve().parent.parent.parent.parent / "logs"
LOG_FILE = LOG_DIR / "finwise.log"


class PIIMaskingFilter(logging.Filter):
    """Rewrites every log record's message (and any %-style args) through
    mask_pii() before it reaches a handler. Applied once per logger via
    get_logger() -- every subsequent log call through that logger is
    automatically masked, with no action needed at the call site.

    NOT sufficient on its own: a Filter runs before the record is
    formatted, but logger.exception()/logger.error(exc_info=True) appends
    the formatted TRACEBACK text separately, after filtering -- a secret
    embedded in an exception's message (e.g. str(exc) interpolated into a
    log call) would survive in the traceback portion even though msg/args
    were masked. Found by testing this directly, not assumed: see
    PIIMaskingFormatter below, which is what actually closes that gap by
    masking the complete final output string."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_pii(str(record.msg))
        if record.args:
            record.args = tuple(
                mask_pii(str(a)) if isinstance(a, str) else a for a in record.args
            )
        return True


class PIIMaskingFormatter(logging.Formatter):
    """Masks the COMPLETE formatted output -- message, interpolated args,
    AND any appended exception traceback -- in one place. This is the
    layer that actually guarantees no secret survives into a log file
    regardless of how it got into the record (a plain message, a %-arg, or
    an exception's str() pulled in via logger.exception())."""

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return mask_pii(formatted)


def get_logger(name: str, log_file: Path = LOG_FILE) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:  # already configured (e.g. re-imported in tests) -- don't duplicate
        return logger

    logger.setLevel(logging.INFO)
    logger.addFilter(PIIMaskingFilter())

    log_file.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(log_file)
    file_handler.setFormatter(
        PIIMaskingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(file_handler)

    return logger

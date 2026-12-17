"""Application logging with secret/PII redaction and request correlation IDs."""

from contextvars import ContextVar
import logging
import re

request_id_ctx: ContextVar[str] = ContextVar("axiomarc_request_id", default="-")

_SECRET_PATTERNS = (
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(?i)(gemini_api_key|api_key|authorization|cookie|session_id)\s*[:=]\s*[^\s,;]+"),
)

_PII_PATTERNS = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
)


class RedactingFilter(logging.Filter):
    """Mask API keys, session tokens, and student emails before log emission."""

    def __init__(self, secret_values: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._secret_values = tuple(s for s in secret_values if s)

    def _redact(self, text: str) -> str:
        redacted = text
        for secret in self._secret_values:
            redacted = redacted.replace(secret, "[REDACTED]")
        for pattern in _SECRET_PATTERNS:
            redacted = pattern.sub("[REDACTED]", redacted)
        for pattern in _PII_PATTERNS:
            redacted = pattern.sub("[REDACTED_EMAIL]", redacted)
        return redacted

    def filter(self, record: logging.LogRecord) -> bool:
        setattr(record, "request_id", request_id_ctx.get())
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: self._redact(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    self._redact(a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


def configure_logging(level: str = "INFO", secret_values: tuple[str, ...] = ()) -> logging.Logger:
    """Configure root AxiomArc logger with redaction filter and correlation IDs."""
    logger = logging.getLogger("axiomarc")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | req=%(request_id)s | %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    redactor = RedactingFilter(secret_values=secret_values)
    for handler in logger.handlers:
        handler.filters = [f for f in handler.filters if not isinstance(f, RedactingFilter)]
        handler.addFilter(redactor)
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)s | %(name)s | req=%(request_id)s | %(message)s"
            )
        )

    logger.propagate = False
    return logger

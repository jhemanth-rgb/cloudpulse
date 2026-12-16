import logging
import re
from collections.abc import MutableMapping
from typing import Any

import structlog

from app.core.config import get_settings

REDACTED_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "secret",
    "jwt_secret_key",
    "master_kek_b64",
    "s3_access_key",
    "s3_secret_key",
    "client_secret",
    "private_key",
    "aws_secret_access_key",
    "credentials",
    "encrypted_credentials",
    "encrypted_dek",
    "external_id",
    "api_key",
    "database_url",
    "migration_database_url",
    "redis_url",
    "dsn",
    "connection_string",
    "blob_read_write_token",
    "cron_secret",
    "internal_cron_secret",
}

_SENSITIVE_SUBSTRINGS = ("password", "secret", "token", "private_key", "kek")
_CONTROL_CHARS_RE = re.compile(r"[\r\n\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_DSN_CRED_RE = re.compile(r"((?:postgres(?:ql)?(?:\+\w+)?|rediss?)://[^:\s/@]+:)[^@\s]+(@)")


def _sanitize_value(value: Any, *, key_name: str = "") -> Any:
    lower_key = key_name.lower()
    if lower_key in REDACTED_KEYS or any(s in lower_key for s in _SENSITIVE_SUBSTRINGS):
        return "[REDACTED]"

    if isinstance(value, str):
        # Strip CRLF/control chars for log-injection safety and scrub inline DSN passwords.
        cleaned = _CONTROL_CHARS_RE.sub(" ", value)
        return _DSN_CRED_RE.sub(r"\1[REDACTED]\2", cleaned)
    if isinstance(value, dict):
        return {k: _sanitize_value(v, key_name=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    return value


def _redact_sensitive_fields(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key in list(event_dict.keys()):
        event_dict[key] = _sanitize_value(event_dict[key], key_name=str(key))
    return event_dict


def configure_logging() -> None:
    """Configure structured JSON logging with recursive secret redaction and log sanitization."""
    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    logging.basicConfig(level=level, format="%(message)s")

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact_sensitive_fields,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    """Return a bound structlog logger."""
    return structlog.get_logger(name)

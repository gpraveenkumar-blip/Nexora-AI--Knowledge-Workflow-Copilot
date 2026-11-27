"""Structured logging with request and trace correlation.

Every log line is a JSON object carrying ``request_id`` and ``trace_id`` taken
from :mod:`contextvars`, so a single HTTP request can be followed across
services.  A redaction filter removes anything that looks like a credential
before the record is serialised: secrets must never reach a log file, a
container's stdout or a log aggregator.
"""
from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

request_id_var: ContextVar[str] = ContextVar("request_id", default="")
trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")

_SECRET_PATTERNS = (
    re.compile(r"(sk-[A-Za-z0-9_\-]{12,})"),
    re.compile(r"(gsk_[A-Za-z0-9_\-]{12,})"),
    re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"),
    re.compile(r"(Bearer\s+[A-Za-z0-9._\-]{12,})", re.IGNORECASE),
    re.compile(r'("?(?:api[_-]?key|authorization|password|secret|token)"?\s*[:=]\s*"?)([^"\s,}]{6,})', re.IGNORECASE),
)

REDACTED = "***redacted***"


def redact(value: str) -> str:
    """Scrub credential-shaped substrings from arbitrary text."""
    if not value:
        return value
    cleaned = value
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 2:
            cleaned = pattern.sub(lambda m: f"{m.group(1)}{REDACTED}", cleaned)
        else:
            cleaned = pattern.sub(REDACTED, cleaned)
    return cleaned


class JsonFormatter(logging.Formatter):
    """One JSON object per line, with correlation ids and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
            "request_id": request_id_var.get(),
            "trace_id": trace_id_var.get(),
        }
        for key, value in getattr(record, "extra_fields", {}).items():
            payload[key] = redact(value) if isinstance(value, str) else value
        if record.exc_info:
            payload["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


class ConsoleFormatter(logging.Formatter):
    """Readable local output; still redacted."""

    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        rid = request_id_var.get()
        suffix = f" [{rid[:8]}]" if rid else ""
        base = f"{stamp} {record.levelname:<7} {record.name}{suffix} | {redact(record.getMessage())}"
        if record.exc_info:
            base += "\n" + redact(self.formatException(record.exc_info))
        return base


def configure_logging(level: str = "INFO", json_output: bool | None = None) -> None:
    """Install the root handler exactly once."""
    from app.core.config import settings

    if json_output is None:
        json_output = settings.is_production

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if json_output else ConsoleFormatter())
    root.addHandler(handler)

    # Third-party noise stays quiet unless we are debugging.
    for noisy in ("httpx", "httpcore", "urllib3", "sqlalchemy.engine.Engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def log_event(logger: logging.Logger, message: str, level: int = logging.INFO, **fields: Any) -> None:
    """Log a message with structured extra fields."""
    logger.log(level, message, extra={"extra_fields": fields})

"""Structured JSON logging with automatic secret redaction."""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any, Dict

from .security import redact_mapping, redact_string


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line redacted JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
        }

        extra_fields = getattr(record, "structured_data", None)
        if isinstance(extra_fields, dict):
            payload["meta"] = redact_mapping(extra_fields)

        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            payload["exception"] = redact_string(exc_text)

        return json.dumps(payload, default=str)


def configure_logging(log_level: str = "INFO") -> None:
    """Initialize structured logging on the integrateai logger namespace."""
    logger = logging.getLogger("integrateai")
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(StructuredJsonFormatter())
        logger.addHandler(handler)


def get_logger(name: str = "integrateai") -> logging.Logger:
    """Get child logger under integrateai namespace."""
    return logging.getLogger(name)

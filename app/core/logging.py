"""Structured JSON access logging.

Logs only request method, path and response status — never headers,
bodies, query strings or any payload that could contain PII/secrets.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for attr in ("method", "path", "status_code", "duration_ms"):
            value = getattr(record, attr, None)
            if value is not None:
                entry[attr] = value
        return json.dumps(entry, ensure_ascii=False)


def configure_logging() -> logging.Logger:
    logger = logging.getLogger("approval_service")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


access_logger = configure_logging()

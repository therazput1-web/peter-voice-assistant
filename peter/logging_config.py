"""Logging setup: rotating file log, plus optional JSON lines.

Default is the human-readable ``time | level | name | message`` format.
Set ``PETER_LOG_JSON=1`` (or pass ``structured=True``) for one JSON
object per line — ``{"ts", "level", "name", "msg", ...}`` — for
machine-readable logs (Phase 1, F1.24). Secrets are scrubbed by
callers via ``peter.privacy.scrub_log_text`` before logging.
"""

from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler

LOG_FILENAME = "peter.log"


class JsonFormatter(logging.Formatter):
    """One JSON object per log record."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "name": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(
    project_root: str | None = None,
    structured: bool | None = None,
) -> None:
    """Configure the root logger (idempotent enough for CLI use).

    ``structured`` defaults to the ``PETER_LOG_JSON`` env var.
    """
    if structured is None:
        structured = os.environ.get("PETER_LOG_JSON", "") in ("1", "true", "yes")
    formatter: logging.Formatter
    if structured:
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if project_root:
        file_handler = RotatingFileHandler(
            os.path.join(project_root, LOG_FILENAME),
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)
    console = handlers[0]
    console.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=handlers)

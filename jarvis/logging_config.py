"""Logging: console + rotating file (``jarvis.log``) in the project root."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler


def setup_logging(project_root: str, level: int = logging.INFO) -> None:
    log_path = os.path.join(project_root, "jarvis.log")
    file_handler = RotatingFileHandler(
        log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    console_handler = logging.StreamHandler()
    logging.basicConfig(
        level=level,
        handlers=[file_handler, console_handler],
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

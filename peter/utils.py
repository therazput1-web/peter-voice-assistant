"""Small pure helpers — kept dependency-free so they are easy to test.

The implementations live in the shared core (``peter/core.py``),
used by both the laptop and the Termux phone assistant. This module
re-exports them so existing ``from .utils import ...`` callers keep
working.
"""

from __future__ import annotations

from .core import extract_topic, safe_calculate

__all__ = ["extract_topic", "safe_calculate"]

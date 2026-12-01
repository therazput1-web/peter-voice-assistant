"""Typed errors + the per-tool error contract (Phase 1, F1.12).

The codebase has 102 bare ``except Exception`` handlers in ``peter/``
(1 Dec 2026, P6 close-out; down from 220 at the start of P6): every bug becomes "something went wrong" and the real cause
is hidden. New code raises these typed errors instead, and handlers
catch the narrowest type they can handle:

- :class:`PeterError` — base; every error carries a short ``code``
  (stable for tests/logs) and a user-facing ``message``.
- :class:`ConfigError` — bad config/profile (F1.23).
- :class:`ToolError` — a tool failed; ``tool`` names it, ``code``
  is one of ``not_found`` / ``invalid_args`` / ``not_permitted`` /
  ``unavailable`` / ``failed``.
- :class:`ModelError` — the on-device LLM / provider failed.
- :class:`NetworkError` — a network call failed (timeout, DNS, HTTP).

Legacy ``except Exception`` sites are converted opportunistically
where the failure mode is known; the remaining count is tracked by
``tests/test_errors.py`` so it can only shrink.
"""

from __future__ import annotations


class PeterError(Exception):
    """Base error: stable ``code`` + user-facing ``message``."""

    def __init__(self, message: str, code: str = "error"):
        super().__init__(message)
        self.message = message
        self.code = code


class ConfigError(PeterError):
    """Configuration or profile is invalid."""

    def __init__(self, message: str):
        super().__init__(message, code="invalid_config")


class ToolError(PeterError):
    """A tool failed. ``tool`` names the tool; ``code`` the failure."""

    def __init__(self, tool: str, message: str, code: str = "failed"):
        super().__init__(message, code=code)
        self.tool = tool


class ModelError(PeterError):
    """The on-device LLM or a provider failed."""

    def __init__(self, message: str):
        super().__init__(message, code="model_unavailable")


class NetworkError(PeterError):
    """A network call failed (timeout, DNS, HTTP error)."""

    def __init__(self, message: str):
        super().__init__(message, code="network_error")

"""Typed errors + the per-tool error contract (Phase 1, F1.12).

Zero bare ``except Exception`` handlers remain in product code
(``peter/``, ``main.py``, ``tests/``, ``android/``) as of 2 Dec 2026
(PETER 5.0 Phase 7: 7.2a narrowed 65 in ``peter/``/``main.py``/``tests/``,
7.2b narrowed 30 in ``android/``; down from 220 at the start of P6).
103 broad sites remain, every one documented with ``# noqa: BLE001``
+ reason (73 in ``peter/``, 29 in ``android/``, 1 in ``tests/``).
15 bare sites remain in ``scripts/``/``evals/`` tooling, out of scope
for the product pass. New code raises these typed errors instead, and
handlers catch the narrowest type they can handle:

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
``tests/test_wave6.py::test_new_phase1_modules_have_no_bare_except``
(allowlist test for the 15 Phase 1 modules) and by grep for bare
sites, so it can only shrink.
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

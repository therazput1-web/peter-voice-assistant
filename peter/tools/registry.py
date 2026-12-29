"""Declarative tool registry (Phase 1, F1.10).

A tool is one file in ``peter/tools/`` declaring its schema: name,
description, trigger keywords, examples, permissions, and handler.
The confidence router (``peter/router.py``) scores tools against the
query instead of the old first-keyword-match order in ``skills.py``.

Permissions (declared, enforced by the router/assistant in Phase 2):
``read`` (no state change), ``write`` (local state change),
``execute`` (runs an external program or drives another app / the
OS — terminal commands, launching apps, killing processes, browser
actions; Phase 4.1, P2 item 42), ``network`` (leaves the device),
``sensitive`` (needs PIN + confirm). A tool that only reads never
asks for confirmation; a ``write``, ``execute`` or ``sensitive``
tool does (Phase 2, A2.4).

``execute`` is distinct from ``write`` on purpose: ``write`` means
"this changes Peter's own stored state" (a reminder, a note, an
expense); ``execute`` means "this makes something else run"
(a program, a window, a browser). A tool may declare either alone:
an allow-listed read-only diagnostic command could be
``("read", "execute")`` — it changes no stored state, but it still
must not run without the user's confirmation. Every tool that
executes today also writes, so ``execute`` currently always rides
with ``write``; the separation exists so the gate can tell the two
risks apart and a future execute-only tool is gated correctly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

#: Permission tokens a tool may declare.
PERMISSIONS = ("read", "write", "execute", "network", "sensitive")

#: Four-tier risk levels (PETER 6.0 §14 / §16).
RISK_LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")

_WINDOWS_ONLY_TOOLS = frozenset({
    "desktop", "desktop_control", "vision", "browser_automation",
    "coding_agent", "devsec",
})
_ANDROID_TOOLS = frozenset({
    "phone_screen", "screen_control", "device_sync", "device_control",
    "clipboard_sync", "device_notifications", "device_health",
    "pairing", "remote_vision", "sms_autopilot",
})


def _infer_risk(permissions: tuple[str, ...]) -> str:
    if "sensitive" in permissions:
        return "CRITICAL"
    if "execute" in permissions:
        return "HIGH"
    if "write" in permissions:
        return "MEDIUM"
    return "LOW"


def _infer_devices(name: str) -> tuple[str, ...]:
    if name in _ANDROID_TOOLS:
        return ("windows", "android")
    if name in _WINDOWS_ONLY_TOOLS:
        return ("windows",)
    return ("windows", "android")


@dataclass(frozen=True)
class Tool:
    """One declarative tool: schema + handler."""

    name: str
    description: str
    keywords: tuple[str, ...]
    examples: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ("read",)
    handler: Callable | None = None
    risk_level: str | None = None
    supported_devices: tuple[str, ...] | None = None
    timeout_s: float = 30.0
    audit_required: bool | None = None
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        for permission in self.permissions:
            if permission not in PERMISSIONS:
                raise ValueError(f"unknown permission: {permission!r}")
        if not self.keywords:
            raise ValueError(f"tool {self.name!r} declares no keywords")
        if self.risk_level is not None and self.risk_level not in RISK_LEVELS:
            raise ValueError(f"unknown risk_level: {self.risk_level!r}")
        if self.timeout_s <= 0:
            raise ValueError(f"timeout_s must be positive, got {self.timeout_s!r}")

    @property
    def effective_risk(self) -> str:
        """Resolved risk tier (explicit or derived from permissions)."""
        return self.risk_level or _infer_risk(self.permissions)

    @property
    def effective_devices(self) -> tuple[str, ...]:
        """Supported execution environments (windows / android)."""
        return self.supported_devices or _infer_devices(self.name)

    @property
    def requires_audit(self) -> bool:
        """True when executions of this tool must write an audit record."""
        if self.audit_required is not None:
            return self.audit_required
        return self.effective_risk != "LOW"

    @property
    def read_only(self) -> bool:
        """True when the tool neither writes, executes nor touches
        anything sensitive — i.e. it may run without confirmation.

        ``execute`` counts here exactly like ``write``: running an
        external program is never read-only, even when the tool
        stores nothing itself (P2 item 42). All three enforcement
        points (agent loop, computer automation, workflows) read
        this one property, so the ``execute`` gate is the same gate
        as the ``write`` gate — there is no second, weaker path.
        """
        return (
            "write" not in self.permissions
            and "execute" not in self.permissions
            and "sensitive" not in self.permissions
        )

    def schema(self) -> dict[str, Any]:
        """JSON-able authoritative metadata schema (PETER 6.0 §16)."""
        return {
            "name": self.name,
            "description": self.description,
            "keywords": list(self.keywords),
            "examples": list(self.examples),
            "permissions": list(self.permissions),
            "read_only": self.read_only,
            "risk_level": self.effective_risk,
            "supported_devices": list(self.effective_devices),
            "timeout_s": self.timeout_s,
            "audit_required": self.requires_audit,
            "input_schema": self.input_schema or {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            "output_schema": self.output_schema or {
                "type": "object",
                "properties": {"reply": {"type": "string"}},
            },
        }


_REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    """Register a tool (importing its module registers it)."""
    if tool.name in _REGISTRY:
        raise ValueError(f"tool already registered: {tool.name!r}")
    _REGISTRY[tool.name] = tool
    return tool


def all_tools() -> list[Tool]:
    return list(_REGISTRY.values())


def get_tool(name: str) -> Tool | None:
    return _REGISTRY.get(name)


def clear_registry() -> None:
    """Tests only: drop every registered tool."""
    _REGISTRY.clear()


def tool_metadata_catalog() -> list[dict[str, Any]]:
    """Sorted authoritative metadata list for all registered tools."""
    return [t.schema() for t in sorted(_REGISTRY.values(), key=lambda x: x.name)]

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
from typing import Callable

#: Permission tokens a tool may declare.
PERMISSIONS = ("read", "write", "execute", "network", "sensitive")


@dataclass(frozen=True)
class Tool:
    """One declarative tool: schema + handler."""

    name: str
    description: str
    keywords: tuple[str, ...]
    examples: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ("read",)
    handler: Callable | None = None

    def __post_init__(self) -> None:
        for permission in self.permissions:
            if permission not in PERMISSIONS:
                raise ValueError(f"unknown permission: {permission!r}")
        if not self.keywords:
            raise ValueError(f"tool {self.name!r} declares no keywords")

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

    def schema(self) -> dict:
        """JSON-able schema (drives the GBNF grammar, F1.16)."""
        return {
            "name": self.name,
            "description": self.description,
            "keywords": list(self.keywords),
            "examples": list(self.examples),
            "permissions": list(self.permissions),
            "read_only": self.read_only,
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

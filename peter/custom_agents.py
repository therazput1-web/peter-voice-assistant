"""Custom agent creation (PETER 4.0, Phase 7 — 3H.59).

A custom agent is a user-defined agent *over the existing ten-agent
coordinator registry* (:mod:`peter.agents`) — a stored definition
(name, purpose, tool subset, memory categories), never a separate
codebase. Definitions live in the user's profile directory
(``~/.peter/custom-agents.json``); the built-in ten are untouched
and always win on a name clash.

Validation (enforced at creation, not at run time):

* name is lowercase kebab-case and does not collide with a built-in
* every tool exists in ``peter.tools`` (a definition naming an
  unregistered tool is refused)
* memory categories are a subset of the store's known categories
* purpose is non-empty; at most 20 tools

A custom agent runs exactly like a built-in one: :func:`build_agent`
with its spec, routing confined to its tool subset, memory confined
to its categories, handoffs audited.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

DEFAULT_CUSTOM_AGENTS_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "custom-agents.json")

#: Memory categories the store actually has (Phase 1, F1.18 / G6).
KNOWN_CATEGORIES = (
    "general", "preferences", "tasks", "decisions", "projects",
    "documents", "conversation",
)
MAX_TOOLS_PER_AGENT = 20
_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


def custom_agents_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_CUSTOM_AGENTS_FILE", "")
                or DEFAULT_CUSTOM_AGENTS_PATH)


def load_definitions(path: str | Path | None = None) -> dict[str, dict]:
    """All stored custom-agent definitions (empty when none exist)."""
    try:
        data = json.loads(custom_agents_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_definitions(definitions: dict, path=None) -> None:
    target = custom_agents_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(definitions, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")


def validate_definition(data: Any) -> list[str]:
    """Validate a custom-agent definition dict; errors, empty = valid."""
    # Local import: peter.agents imports the tool registry, and the
    # registry imports this module (the custom_agents tool) — a
    # top-level import here would be circular.
    from .agents import AGENT_SPECS
    from .tools import all_tools

    errors: list[str] = []
    if not isinstance(data, dict):
        return ["definition must be a JSON object"]
    name = data.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        errors.append("name must be lowercase kebab-case (e.g. 'study-buddy')")
    elif name in AGENT_SPECS:
        errors.append(f"name {name!r} collides with a built-in agent")
    purpose = data.get("purpose")
    if not isinstance(purpose, str) or not purpose.strip():
        errors.append("purpose must be a non-empty string")
    tools = data.get("tools")
    if not isinstance(tools, list) or not tools:
        errors.append("tools must be a non-empty list of tool names")
    else:
        known = {t.name for t in all_tools()}
        missing = [t for t in tools if t not in known]
        if missing:
            errors.append(f"unknown tools: {missing}")
        if len(tools) > MAX_TOOLS_PER_AGENT:
            errors.append(f"at most {MAX_TOOLS_PER_AGENT} tools per agent")
        if len(set(tools)) != len(tools):
            errors.append("tools must not repeat")
    for key in ("read_categories", "write_categories"):
        categories = data.get(key, [])
        if not isinstance(categories, list):
            errors.append(f"{key} must be a list")
            continue
        unknown = [c for c in categories if c not in KNOWN_CATEGORIES]
        if unknown:
            errors.append(f"{key} has unknown categories: {unknown}")
    unknown_fields = set(data) - {"name", "purpose", "tools",
                                  "read_categories", "write_categories"}
    if unknown_fields:
        errors.append(f"unknown fields: {sorted(unknown_fields)}")
    return errors


def create_definition(data: dict, path: str | Path | None = None) -> dict:
    """Validate and store a custom-agent definition; returns it."""
    errors = validate_definition(data)
    if errors:
        raise ValueError("invalid custom agent: " + "; ".join(errors))
    definitions = load_definitions(path)
    if data["name"] in definitions:
        raise ValueError(f"custom agent {data['name']!r} already exists")
    stored = {
        "name": data["name"],
        "purpose": data["purpose"].strip(),
        "tools": list(data["tools"]),
        "read_categories": list(data.get("read_categories") or ["general"]),
        "write_categories": list(data.get("write_categories") or []),
    }
    definitions[stored["name"]] = stored
    _save_definitions(definitions, path)
    return stored


def delete_definition(name: str, path: str | Path | None = None) -> bool:
    """Delete a stored custom-agent definition; False when absent."""
    definitions = load_definitions(path)
    if name not in definitions:
        return False
    del definitions[name]
    _save_definitions(definitions, path)
    return True


def get_definition(name: str, path: str | Path | None = None) -> dict | None:
    """One stored definition, or None."""
    return load_definitions(path).get(name)


def list_definitions(path: str | Path | None = None) -> list[dict]:
    """All stored custom-agent definitions, sorted by name."""
    return [load_definitions(path)[name]
            for name in sorted(load_definitions(path))]


def spec_from_definition(data: dict):
    """A stored definition as an :class:`peter.agents.AgentSpec`."""
    from .agents import AgentSpec

    return AgentSpec(
        name=data["name"],
        purpose=data["purpose"],
        tools=tuple(data["tools"]),
        read_categories=tuple(data.get("read_categories") or ["general"]),
        write_categories=tuple(data.get("write_categories") or ()),
    )


def build_custom_agent(name: str, store=None, ctx=None,
                       path: str | Path | None = None):
    """Build a custom agent by name; raises ValueError when unknown."""
    from .agents import Agent

    definition = get_definition(name, path)
    if definition is None:
        raise ValueError(f"unknown custom agent: {name!r}")
    return Agent(spec_from_definition(definition), store=store, ctx=ctx)


def list_all_agent_names(path: str | Path | None = None) -> list[str]:
    """Built-in agent names plus custom ones, sorted."""
    from .agents import list_agents

    return sorted(set(list_agents()) | set(load_definitions(path)))

"""Plugin enable/disable state (PETER 4.0, Phase 7 — 3H.58 / G24).

Plugins are installed (present on disk) or not; separately, each
installed plugin is *enabled* or *disabled* by the user. A disabled
plugin is never loaded by the agent loop and its tools are never
callable — but its files stay put, so re-enabling it is instant and
nothing is lost.

State lives in the user's own profile directory
(``~/.peter/plugins-state.json``, ``PETER_PLUGINS_STATE_FILE``
overrides), never in the repo: which plugins a user trusts is their
own data. A missing state file means "everything enabled" — the
pre-Phase-7 behaviour, unchanged for existing installs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_STATE_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "plugins-state.json"
)


def state_path(path: str | Path | None = None) -> Path:
    """Path of the plugin state file (override via env for tests)."""
    if path is not None:
        return Path(path)
    return Path(os.environ.get("PETER_PLUGINS_STATE_FILE", "") or DEFAULT_STATE_PATH)


def load_state(path: str | Path | None = None) -> dict[str, bool]:
    """``{plugin_name: enabled}``; missing/corrupt file → empty (all on)."""
    try:
        data = json.loads(state_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): bool(v) for k, v in data.items()}


def save_state(state: dict[str, bool], path: str | Path | None = None) -> None:
    """Persist the state file (mode 0600 via the parent dir's default)."""
    target = state_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")


def is_enabled(name: str, path: str | Path | None = None) -> bool:
    """True unless the user explicitly disabled *name*."""
    return load_state(path).get(name, True)


def set_enabled(name: str, enabled: bool,
                path: str | Path | None = None) -> dict[str, bool]:
    """Enable or disable *name*; returns the new state."""
    state = load_state(path)
    state[name] = bool(enabled)
    save_state(state, path)
    return state


def forget(name: str, path: str | Path | None = None) -> None:
    """Drop *name*'s state entry (used when the plugin is removed)."""
    state = load_state(path)
    if name in state:
        del state[name]
        save_state(state, path)


def enabled_plugins(names: list[str],
                    path: str | Path | None = None) -> list[str]:
    """The subset of *names* that are enabled (order preserved)."""
    state = load_state(path)
    return [name for name in names if state.get(name, True)]

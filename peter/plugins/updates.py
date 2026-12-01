"""Plugin version management + update checks (PETER 4.0, Phase 7 — AD.4).

There is no hosted plugin store and no auto-update: Peter never
downloads or installs code on its own. An *update check* compares the
installed version of each plugin against a version index the user
supplies — a local JSON file (or a marketplace directory, see
:mod:`peter.plugins.marketplace`) listing ``{name: version}`` pairs —
and reports which plugins have a newer version available. Installing
the newer version is a separate, explicit step (``plugin install``),
which re-runs the full manifest + sandbox scan before anything is
copied.

Index format::

    {"hello-world": {"version": "1.1.0", "source": "plugins/hello-world-1.1.0.zip"}}

``source`` is advisory only (a path shown to the user); it is never
fetched automatically.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .manifest import compare_versions, parse_version
from .state import is_enabled

#: A plugin whose installed version cannot be parsed is never
#: reported as up to date — it is reported as an error instead.
UPDATE_STATUSES = ("up_to_date", "update_available", "unknown", "error")


def load_index(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load a version index JSON file.

    Returns ``{name: {"version": ..., "source": ...}}``. Raises
    ``ValueError`` on a missing file, bad JSON, or a malformed entry —
    an update check that cannot read its index reports an error,
    never "up to date".
    """
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read update index {path}: {exc}") from exc
    except ValueError as exc:
        raise ValueError(f"update index {path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"update index {path} must be a JSON object")
    index: dict[str, dict[str, Any]] = {}
    for name, entry in data.items():
        if not isinstance(entry, dict) or "version" not in entry:
            raise ValueError(
                f"update index {path}: entry for {name!r} needs a 'version'"
            )
        try:
            parse_version(str(entry["version"]))
        except ValueError as exc:
            raise ValueError(
                f"update index {path}: version for {name!r} is not "
                f"valid semver: {entry['version']!r}"
            ) from exc
        index[str(name)] = {
            "version": str(entry["version"]),
            "source": entry.get("source"),
        }
    return index


def check_plugin_update(installed_version: str,
                        available_version: str) -> dict[str, Any]:
    """Compare one installed version against one available version."""
    try:
        parse_version(installed_version)
        parse_version(available_version)
    except ValueError as exc:
        return {"status": "error", "installed": installed_version,
                "available": available_version, "message": str(exc)}
    if compare_versions(available_version, installed_version) > 0:
        return {"status": "update_available", "installed": installed_version,
                "available": available_version,
                "message": f"version {available_version} is available "
                           f"(installed {installed_version})"}
    return {"status": "up_to_date", "installed": installed_version,
            "available": available_version,
            "message": f"up to date at {installed_version}"}


def check_updates(loader, index: dict[str, dict[str, Any]],
                  *, state_path=None) -> list[dict[str, Any]]:
    """Check every discovered plugin against *index*.

    ``loader`` is a :class:`peter.plugins.loader.PluginLoader` (only
    its ``discover`` + manifest reading is used — nothing is loaded).
    Plugins absent from the index are reported ``"unknown"`` (no
    update information), never as up to date.
    """
    from .manifest import load_manifest

    results: list[dict[str, Any]] = []
    for plugin_dir in loader.discover():
        try:
            manifest = load_manifest(plugin_dir)
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            # One bad manifest must not stop the check.
            results.append({"name": plugin_dir.name, "status": "error",
                            "installed": None, "available": None,
                            "message": f"cannot read manifest: {exc}",
                            "enabled": is_enabled(plugin_dir.name, state_path)})
            continue
        entry = index.get(manifest.name)
        if entry is None:
            results.append({"name": manifest.name, "status": "unknown",
                            "installed": manifest.version, "available": None,
                            "message": "no version information in the index",
                            "enabled": is_enabled(manifest.name, state_path)})
            continue
        result = check_plugin_update(manifest.version, entry["version"])
        result["name"] = manifest.name
        result["source"] = entry.get("source")
        result["enabled"] = is_enabled(manifest.name, state_path)
        results.append(result)
    return results


def format_update_report(results: list[dict[str, Any]]) -> str:
    """One human-readable line per plugin."""
    if not results:
        return "No plugins installed."
    lines = []
    for result in results:
        state = "" if result.get("enabled", True) else " (disabled)"
        lines.append(f"- {result['name']}{state}: {result['message']}")
    return "\n".join(lines)

"""Plugin marketplace (PETER 4.0, Phase 7 — 3H.58 / G24).

The marketplace is deliberately local, not a hosted store: a
*directory* of plugin packages (each a plugin directory or a
``.zip`` archive) that the user curates — a shared folder, a cloned
repo, a USB stick. Peter lists what is in it, shows each plugin's
manifest (name, version, description, permissions) *before* anything
is installed, and installs only on the user's explicit command.
Installation re-runs the full loader validation (manifest, Peter
version range, static sandbox scan), exactly like installing from
any other path — the marketplace never bypasses a check, and there
is no signing or verification beyond the manifest + scan, which the
developer guide states plainly.

No plugin is ever downloaded from the network by this module: a
marketplace entry's ``source`` is a local path. A remote marketplace
would need signed packages first (tracker B10 / AD.6) and is not
attempted here.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from .loader import PluginInstallError, PluginLoader
from .manifest import ManifestError, load_manifest


def list_available(marketplace_dir: str | Path) -> list[dict[str, Any]]:
    """Plugins offered by a marketplace directory.

    Each entry reports its manifest fields plus ``source`` (the local
    path to install from) and ``kind`` (``"directory"`` or ``"zip"``).
    A package whose manifest cannot be read is listed with
    ``"status": "invalid"`` and the error — it is never silently
    skipped, and never installable.
    """
    marketplace_dir = Path(marketplace_dir)
    if not marketplace_dir.is_dir():
        raise PluginInstallError(
            f"marketplace directory not found: {marketplace_dir}"
        )
    entries: list[dict[str, Any]] = []
    candidates: list[tuple[Path, str]] = []
    for entry in sorted(marketplace_dir.iterdir()):
        if entry.is_dir() and (entry / "plugin.json").is_file():
            candidates.append((entry, "directory"))
        elif entry.is_file() and entry.suffix.lower() == ".zip":
            candidates.append((entry, "zip"))
    for source, kind in candidates:
        if kind == "directory":
            try:
                manifest = load_manifest(source)
            except ManifestError as exc:
                entries.append({"name": source.name, "status": "invalid",
                                "source": str(source), "kind": kind,
                                "message": str(exc)})
                continue
            entries.append(_entry_from_manifest(manifest, source, kind))
        else:
            entries.append(_entry_from_zip(source))
    return entries


def _entry_from_manifest(manifest, source: Path, kind: str) -> dict[str, Any]:
    return {
        "name": manifest.name,
        "version": manifest.version,
        "description": manifest.description,
        "author": manifest.author,
        "tools": sorted(manifest.tool_names),
        "permissions": {
            "filesystem": [f"{p.path}:{p.access}"
                           for p in manifest.permissions.filesystem],
            "network": list(manifest.permissions.network),
            "shell": manifest.permissions.shell,
        },
        "status": "available",
        "source": str(source),
        "kind": kind,
        "message": f"v{manifest.version} — {manifest.description}",
    }


def _entry_from_zip(source: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(source) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile as exc:
        return {"name": source.stem, "status": "invalid",
                "source": str(source), "kind": "zip",
                "message": f"not a valid zip archive: {exc}"}
    manifest_names = [n for n in names if n.endswith("plugin.json")]
    if len(manifest_names) != 1:
        return {"name": source.stem, "status": "invalid",
                "source": str(source), "kind": "zip",
                "message": "zip must contain exactly one plugin.json"}
    try:
        data = json.loads(archive.read(manifest_names[0]).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        return {"name": source.stem, "status": "invalid",
                "source": str(source), "kind": "zip",
                "message": f"plugin.json is not valid JSON: {exc}"}
    from .manifest import validate_manifest

    try:
        manifest = validate_manifest(data, source=str(source))
    except ManifestError as exc:
        return {"name": source.stem, "status": "invalid",
                "source": str(source), "kind": "zip", "message": str(exc)}
    return _entry_from_manifest(manifest, source, "zip")


def install_from_marketplace(name: str, marketplace_dir: str | Path,
                             loader: PluginLoader | None = None,
                             *, overwrite: bool = False):
    """Install plugin *name* from a marketplace directory.

    The named package is found by manifest name (not by file name),
    then installed through the normal loader — full validation, no
    shortcut. Raises :class:`PluginInstallError` when the plugin is
    not offered, is invalid, or is already installed (unless
    ``overwrite=True``).
    """
    entries = list_available(marketplace_dir)
    match = next((e for e in entries if e["name"] == name), None)
    if match is None:
        raise PluginInstallError(
            f"plugin {name!r} is not offered by marketplace {marketplace_dir}"
        )
    if match["status"] == "invalid":
        raise PluginInstallError(
            f"plugin {name!r} in marketplace {marketplace_dir} is invalid: "
            f"{match['message']}"
        )
    loader = loader or PluginLoader()
    return loader.install(match["source"], overwrite=overwrite)

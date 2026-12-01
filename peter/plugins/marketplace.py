"""Plugin marketplace (PETER 4.0, Phase 7 — 3H.58 / G24; signing PETER 4.1 P7).

The marketplace is deliberately local, not a hosted store: a
*directory* of plugin packages (each a plugin directory or a
``.zip`` archive) that the user curates — a shared folder, a cloned
repo, a USB stick. Peter lists what is in it, shows each plugin's
manifest (name, version, description, permissions) *and its
signature status* before anything is installed, and installs only
on the user's explicit command. Installation re-runs the full
loader validation (manifest, Peter version range, static sandbox
scan, signature verification), exactly like installing from any
other path — the marketplace never bypasses a check.

Signing (see :mod:`peter.plugins.signing`): a signed package whose
signature verifies is listed as ``verified``; an unsigned package
is listed as ``unsigned`` and installs with a warning — unsigned
plugins are installable only from local, user-curated sources. A
package whose signature does not verify is listed as
``tampered`` and can never be installed. A signed package listed
without trusted keys configured reports ``unverifiable``.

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
from .signing import (
    STATUS_TAMPERED,
    verify_plugin,
    verify_plugin_zip,
)


def list_available(
    marketplace_dir: str | Path,
    trusted_keys: dict[str, bytes] | None = None,
) -> list[dict[str, Any]]:
    """Plugins offered by a marketplace directory.

    Each entry reports its manifest fields plus ``source`` (the local
    path to install from), ``kind`` (``"directory"`` or ``"zip"``)
    and ``signature_status`` (``"verified"`` / ``"unsigned"`` /
    ``"tampered"`` / ``"unknown-key"`` / ``"unverifiable"`` /
    ``"invalid"``) with ``signature_key_id`` when signed. A package
    whose manifest cannot be read is listed with ``"status":
    "invalid"`` and the error — it is never silently skipped, and
    never installable. A tampered package is listed with ``"status":
    "tampered"`` and is never installable either.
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
                                "signature_status": "invalid",
                                "signature_key_id": None,
                                "message": str(exc)})
                continue
            verification = verify_plugin(source, trusted_keys, check_files=True)
            entries.append(_entry_from_manifest(manifest, source, kind, verification))
        else:
            entries.append(_entry_from_zip(source, trusted_keys))
    return entries


def _entry_from_manifest(manifest, source: Path, kind: str, verification=None) -> dict[str, Any]:
    signature_status = verification.status if verification is not None else "unsigned"
    signature_key_id = verification.key_id if verification is not None else None
    status = "tampered" if signature_status == STATUS_TAMPERED else "available"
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
        "status": status,
        "signature_status": signature_status,
        "signature_key_id": signature_key_id,
        "source": str(source),
        "kind": kind,
        "message": (
            f"v{manifest.version} — {manifest.description} "
            f"[signature: {signature_status}"
            + (f" (key {signature_key_id})" if signature_key_id else "")
            + "]"
        ),
    }


def _entry_from_zip(source: Path, trusted_keys: dict[str, bytes] | None = None) -> dict[str, Any]:
    def invalid(message: str) -> dict[str, Any]:
        return {"name": source.stem, "status": "invalid",
                "source": str(source), "kind": "zip",
                "signature_status": "invalid", "signature_key_id": None,
                "message": message}

    try:
        with zipfile.ZipFile(source) as archive:
            names = archive.namelist()
            manifest_names = [n for n in names if n.endswith("plugin.json")]
            if len(manifest_names) != 1:
                return invalid("zip must contain exactly one plugin.json")
            try:
                data = json.loads(archive.read(manifest_names[0]).decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                return invalid(f"plugin.json is not valid JSON: {exc}")
    except zipfile.BadZipFile as exc:
        return invalid(f"not a valid zip archive: {exc}")
    from .manifest import validate_manifest

    try:
        manifest = validate_manifest(data, source=str(source))
    except ManifestError as exc:
        return invalid(str(exc))
    verification = verify_plugin_zip(source, trusted_keys)
    return _entry_from_manifest(manifest, source, "zip", verification)


def install_from_marketplace(name: str, marketplace_dir: str | Path,
                             loader: PluginLoader | None = None,
                             *, overwrite: bool = False,
                             trusted_keys: dict[str, bytes] | None = None):
    """Install plugin *name* from a marketplace directory.

    The named package is found by manifest name (not by file name),
    then installed through the normal loader — full validation, no
    shortcut. Raises :class:`PluginInstallError` when the plugin is
    not offered, is invalid, is tampered, or is already installed
    (unless ``overwrite=True``). Installing an older version over a
    newer one is refused (downgrade protection in the loader).
    An unsigned plugin installs with a warning — marketplace
    sources are local and user-curated only.
    """
    entries = list_available(marketplace_dir, trusted_keys)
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
    if match["status"] == "tampered":
        raise PluginInstallError(
            f"plugin {name!r} in marketplace {marketplace_dir} failed "
            f"signature verification ({match['signature_status']}) — "
            "refusing to install a tampered plugin"
        )
    loader = loader or PluginLoader()
    if trusted_keys is not None and loader.trusted_keys is None:
        loader.trusted_keys = trusted_keys
    return loader.install(match["source"], overwrite=overwrite)

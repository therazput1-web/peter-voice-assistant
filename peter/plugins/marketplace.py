"""Plugin marketplace (PETER 4.0, Phase 7 — 3H.58 / G24; signing PETER 4.1 P7;
hardening PETER 5.0 Phase 6, item 6.5).

The marketplace is deliberately local, not a hosted store: a
*directory* of plugin packages (each a plugin directory or a
``.zip`` archive) that the user curates — a shared folder, a cloned
repo, a USB stick. Peter lists what is in it, shows each plugin's
manifest (name, version, description, permissions) *and its
signature status* before anything is installed, and installs only
on the user's explicit command. Installation re-runs the full
loader validation (manifest, Peter version range, static sandbox
scan of the whole package, signature verification), exactly like
installing from any other path — the marketplace never bypasses a
check.

Listing is honest about what cannot be installed: a package whose
Peter version range excludes the running Peter is listed as
``incompatible`` (with the reason), a package whose static scan
finds undeclared capabilities is listed as ``unsafe`` (with the
findings), and a package declaring dangerous permissions (shell
access, a network wildcard) is flagged in
``dangerous_permissions`` — installing it needs an explicit
``allow_dangerous=True``. Installing a new version over an old one
keeps the old version until the new one has copied and loaded
successfully (rollback in :mod:`peter.plugins.loader`).

Signing (see :mod:`peter.plugins.signing`): a signed package whose
signature verifies is listed as ``verified``; an unsigned package
is listed as ``unsigned`` and installs with a warning — unsigned
plugins are installable only from local, user-curated sources. A
package whose signature does not verify is listed as
``tampered`` and can never be installed. A signed package listed
without trusted keys configured reports ``unverifiable``. With
``require_signed=True`` only ``verified`` packages install.

No plugin is ever downloaded from the network by this module: a
marketplace entry's ``source`` is a local path. A remote marketplace
would need signed packages first (tracker B10 / AD.6) and is not
attempted here.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from peter import __version__ as PETER_VERSION

from .loader import PluginInstallError, PluginLoader, PluginLoadError
from .manifest import ManifestError, PluginManifest, load_manifest
from .sandbox import scan_plugin_directory, scan_plugin_zip
from .signing import (
    STATUS_TAMPERED,
    sign_plugin,
    verify_plugin,
    verify_plugin_zip,
)


def dangerous_permissions(manifest: PluginManifest) -> list[str]:
    """Permissions in *manifest* that need an explicit user decision.

    ``shell: true`` grants arbitrary command execution, and a network
    wildcard (``*.example.org``) grants a whole domain. Both are
    legitimate when declared — the sandbox still bounds them — but a
    marketplace install refuses them unless the installer passes
    ``allow_dangerous=True``. Returns human-readable descriptions
    (empty = no dangerous permissions declared).
    """
    findings: list[str] = []
    if manifest.permissions.shell:
        findings.append(
            "shell: true — the plugin can run arbitrary shell commands"
        )
    for host in manifest.permissions.network:
        if host.startswith("*."):
            findings.append(
                f"network wildcard {host!r} — the plugin can reach any "
                f"host under that domain"
            )
    for scope in manifest.permissions.filesystem:
        if scope.path in (".", "./") and scope.allows_write:
            findings.append(
                "filesystem write to '.' — the plugin can overwrite its "
                "own code directory"
            )
    return findings


def _compatibility(manifest: PluginManifest, peter_version: str) -> tuple[bool, str | None]:
    """(compatible, error) for *manifest* against *peter_version*."""
    from .loader import check_version_compatibility

    try:
        check_version_compatibility(manifest, peter_version)
    except PluginLoadError as exc:
        return False, str(exc)
    return True, None


def list_available(
    marketplace_dir: str | Path,
    trusted_keys: dict[str, bytes] | None = None,
    *,
    peter_version: str = PETER_VERSION,
) -> list[dict[str, Any]]:
    """Plugins offered by a marketplace directory.

    Each entry reports its manifest fields plus ``source`` (the local
    path to install from), ``kind`` (``"directory"`` or ``"zip"``),
    ``signature_status`` (``"verified"`` / ``"unsigned"`` /
    ``"tampered"`` / ``"unknown-key"`` / ``"unverifiable"`` /
    ``"invalid"``) with ``signature_key_id`` when signed,
    ``compatible`` (whether the plugin's Peter version range covers
    the running Peter) with ``compatibility_error`` when it does not,
    ``scan_findings`` (static-scan findings over every ``.py`` file
    in the package — empty when clean) and ``dangerous_permissions``
    (see :func:`dangerous_permissions`). ``status`` is ``"available"``
    only when the package is installable as listed; otherwise
    ``"invalid"``, ``"tampered"``, ``"incompatible"`` or ``"unsafe"``.
    A package whose manifest cannot be read is listed with ``"status":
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
                                "compatible": False,
                                "compatibility_error": None,
                                "scan_findings": [],
                                "dangerous_permissions": [],
                                "message": str(exc)})
                continue
            verification = verify_plugin(source, trusted_keys, check_files=True)
            findings = scan_plugin_directory(source, manifest)
            entries.append(_entry_from_manifest(
                manifest, source, kind, verification,
                peter_version=peter_version, scan_findings=findings,
            ))
        else:
            entries.append(_entry_from_zip(source, trusted_keys, peter_version=peter_version))
    return entries


def _entry_from_manifest(manifest, source: Path, kind: str, verification=None,
                         *, peter_version: str = PETER_VERSION,
                         scan_findings: list[str] | None = None) -> dict[str, Any]:
    signature_status = verification.status if verification is not None else "unsigned"
    signature_key_id = verification.key_id if verification is not None else None
    compatible, compatibility_error = _compatibility(manifest, peter_version)
    findings = list(scan_findings or [])
    dangerous = dangerous_permissions(manifest)
    if signature_status == STATUS_TAMPERED:
        status = "tampered"
    elif not compatible:
        status = "incompatible"
    elif findings:
        status = "unsafe"
    else:
        status = "available"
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
        "compatible": compatible,
        "compatibility_error": compatibility_error,
        "scan_findings": findings,
        "dangerous_permissions": dangerous,
        "source": str(source),
        "kind": kind,
        "message": (
            f"v{manifest.version} — {manifest.description} "
            f"[signature: {signature_status}"
            + (f" (key {signature_key_id})" if signature_key_id else "")
            + "]"
        ),
    }


def _entry_from_zip(source: Path, trusted_keys: dict[str, bytes] | None = None,
                    *, peter_version: str = PETER_VERSION) -> dict[str, Any]:
    def invalid(message: str) -> dict[str, Any]:
        return {"name": source.stem, "status": "invalid",
                "source": str(source), "kind": "zip",
                "signature_status": "invalid", "signature_key_id": None,
                "compatible": False, "compatibility_error": None,
                "scan_findings": [], "dangerous_permissions": [],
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
    findings = scan_plugin_zip(source, manifest)
    return _entry_from_manifest(manifest, source, "zip", verification,
                                peter_version=peter_version,
                                scan_findings=findings)


def install_from_marketplace(name: str, marketplace_dir: str | Path,
                             loader: PluginLoader | None = None,
                             *, overwrite: bool = False,
                             trusted_keys: dict[str, bytes] | None = None,
                             require_signed: bool = False,
                             allow_dangerous: bool = False,
                             peter_version: str = PETER_VERSION):
    """Install plugin *name* from a marketplace directory.

    The named package is found by manifest name (not by file name),
    then installed through the normal loader — full validation, no
    shortcut. Raises :class:`PluginInstallError` when the plugin is
    not offered, is invalid, is tampered, is incompatible with the
    running Peter, fails the static scan, or declares dangerous
    permissions (unless ``allow_dangerous=True``), or is already
    installed (unless ``overwrite=True``). With
    ``require_signed=True`` only a package whose signature verifies
    installs. Installing an older version over a newer one is refused
    (downgrade protection in the loader); installing a newer version
    keeps the old one until the new one has copied and loaded, and
    rolls back to it on failure. An unsigned plugin installs with a
    warning — marketplace sources are local and user-curated only.
    """
    entries = list_available(marketplace_dir, trusted_keys, peter_version=peter_version)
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
    if match["status"] == "incompatible":
        raise PluginInstallError(
            f"plugin {name!r} in marketplace {marketplace_dir} is "
            f"incompatible with this Peter: {match['compatibility_error']}"
        )
    if match["status"] == "unsafe":
        raise PluginInstallError(
            f"plugin {name!r} in marketplace {marketplace_dir} failed "
            "the static security scan — refusing to install: "
            + "; ".join(match["scan_findings"])
        )
    if match["dangerous_permissions"] and not allow_dangerous:
        raise PluginInstallError(
            f"plugin {name!r} in marketplace {marketplace_dir} declares "
            "dangerous permission(s): "
            + "; ".join(match["dangerous_permissions"])
            + " — pass allow_dangerous=True to install it anyway"
        )
    loader = loader or PluginLoader()
    if trusted_keys is not None and loader.trusted_keys is None:
        loader.trusted_keys = trusted_keys
    return loader.install(match["source"], overwrite=overwrite,
                          require_signed=require_signed)


def default_package_name(manifest) -> str:
    """Distributable file name for a plugin: ``<name>-<version>.zip``."""
    return f"{manifest.name}-{manifest.version}.zip"


def publish_plugin(source_dir: str | Path, output_path: str | Path | None,
                   key: bytes, key_id: str, *, overwrite: bool = False) -> dict[str, Any]:
    """Package + sign a plugin directory into a distributable ``.zip``.

    The plugin is copied to a temp directory (the author's source is
    never modified), signed there with :func:`peter.plugins.signing.sign_plugin`
    (the signature lands in the *copy's* ``plugin.json``), zipped with
    a one-level ``<name>/`` wrapper directory, and then verified with
    :func:`peter.plugins.signing.verify_plugin_zip` under the same key
    before anything is returned. A package that does not verify is
    never handed out: the output file is removed and
    :class:`PluginInstallError` is raised.

    The zip is what a local marketplace directory holds (see
    :func:`list_available` / :func:`install_from_marketplace`): install
    re-validates the signature, so a tampered zip is refused there too.

    Returns ``{"name", "version", "key_id", "path", "files",
    "signature_status": "verified"}``. Raises :class:`PluginInstallError`
    when the source is not a plugin, the output already exists
    (unless ``overwrite=True``), or verification fails; signing errors
    (bad key/id) surface as :class:`peter.plugins.signing.SigningError`.

    A signature proves integrity + origin (holder of the key) only —
    it does not prove the plugin is safe, and the signed package goes
    through the same manifest, version and sandbox checks as any
    other install.
    """
    from .signing import SigningError  # local import: signing stays optional

    source_dir = Path(source_dir)
    try:
        manifest = load_manifest(source_dir)
    except ManifestError as exc:
        raise PluginInstallError(f"{source_dir}: cannot publish — {exc}") from exc
    if output_path is None:
        output_path = Path.cwd() / default_package_name(manifest)
    else:
        output_path = Path(output_path)
    if output_path.exists() and not overwrite:
        raise PluginInstallError(
            f"{output_path} already exists — pass overwrite=True to replace it"
        )
    if output_path.suffix.lower() != ".zip":
        raise PluginInstallError(f"publish output must be a .zip file: {output_path}")
    staging = Path(tempfile.mkdtemp(prefix="peter-plugin-publish-"))
    try:
        staged = staging / manifest.name
        shutil.copytree(
            source_dir, staged,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        try:
            signature = sign_plugin(staged, key, key_id)
        except SigningError:
            raise
        files = [entry["path"] for entry in signature["files"]]
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for file_path in sorted(staged.rglob("*")):
                if not file_path.is_file():
                    continue
                rel = file_path.relative_to(staged).as_posix()
                archive.write(file_path, f"{manifest.name}/{rel}")
        verification = verify_plugin_zip(output_path, {key_id: key})
        if verification.status != "verified":
            output_path.unlink(missing_ok=True)
            raise PluginInstallError(
                f"published package {output_path} failed self-verification "
                f"({verification.status}: {verification.message}) — not handed out"
            )
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return {
        "name": manifest.name,
        "version": manifest.version,
        "key_id": key_id,
        "path": str(output_path),
        "files": files,
        "signature_status": "verified",
    }

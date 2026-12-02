"""Plugin discovery, loading, install and removal (PETER 4.0, Phase 7 prep).

The loader is the only way a plugin enters Peter:

1. **Discover** — scan the plugins directory for subdirectories that
   contain a ``plugin.json``.
2. **Validate** — the manifest is validated (:mod:`peter.plugins.manifest`)
   and checked against the running Peter version
   (``min_peter_version`` / ``max_peter_version``) and the supported
   plugin API version. A signed plugin's signature is verified at
   the same time (:mod:`peter.plugins.signing`): a tampered
   signature refuses the load, an unsigned plugin loads with a
   warning.
3. **Scan** — the entry-point source is statically scanned for
   undeclared capabilities (:func:`peter.plugins.sandbox.scan_source`).
4. **Import** — the entry point is imported in isolation (its own
   module name, ``peter.plugins.loaded.<name>``) and its ``register(api)``
   function is called with a :class:`peter.plugins.sandbox.PluginAPI`.
5. **Verify** — the tools the plugin registered must match the tools
   its manifest declared, exactly. A plugin that registers an extra
   tool, or fails to register a declared one, is refused: only declared
   tools ever become callable.

**Install** means: validate the candidate first, then copy it into the
plugins directory. A plugin with an invalid manifest, a version
mismatch, a failed static scan, or a tampered signature is never
copied; a zip archive is extracted only after Zip Slip and size
checks, and installing an older version over a newer one is refused
(a downgrade must be an explicit remove-then-install). The static
scan covers **every** ``.py`` file in the package, not just the entry
point (see :mod:`peter.plugins.sandbox`). **Rollback:** replacing an
installed plugin first moves the old version aside; if the copy or
the post-install load of the new version fails, the old version is
restored, so a failed install never leaves a broken or missing
plugin behind. **Strict signing:** by default an unsigned plugin
installs from a local, user-curated source with a warning and a
tampered one is always refused; with ``require_signed=True`` an
unsigned, unverifiable or unknown-key plugin is refused too.
**Remove** means: unload the plugin from the registry, then delete its
directory. Both operations are functions here (:func:`install_plugin`,
:func:`remove_plugin`), not just documentation — the tests exercise
them end to end.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from peter import __version__ as PETER_VERSION

from .manifest import (
    ManifestError,
    PluginManifest,
    compare_versions,
    load_manifest,
    parse_version,
)
from .sandbox import (
    DenialLog,
    PluginAPI,
    PluginSandbox,
    SandboxViolationError,
    scan_plugin_directory,
    scan_source,
)
from .signing import (
    STATUS_UNSIGNED,
    STATUS_VERIFIED,
    SigningError,
    load_keyring,
    verify_plugin,
)

logger = logging.getLogger("peter.plugins.loader")

DEFAULT_PLUGINS_DIR = Path(__file__).resolve().parent.parent.parent / "plugins"
LOADED_MODULE_PREFIX = "peter.plugins.loaded"

# Zip-install safety caps: a plugin package is small source code, not
# media — an archive that exceeds these is refused, not extracted.
MAX_ZIP_FILES = 1000
MAX_ZIP_TOTAL_BYTES = 50 * 1024 * 1024  # 50 MiB uncompressed


class PluginLoadError(ValueError):
    """A plugin could not be loaded (validation, scan, import or tool mismatch)."""


class PluginInstallError(ValueError):
    """A plugin could not be installed."""


@dataclass
class LoadedPlugin:
    """A plugin that passed every check and is ready to run."""

    manifest: PluginManifest
    directory: Path
    sandbox: PluginSandbox
    api: PluginAPI
    module: Any
    tools: dict[str, Callable[[dict[str, Any]], Any]] = field(default_factory=dict)
    # Signature status from the last verification ("verified",
    # "unsigned", "unverifiable", "unknown-key"). A tampered
    # signature never reaches this object — loading refuses it.
    signature_status: str = STATUS_UNSIGNED
    signature_key_id: str | None = None

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def version(self) -> str:
        return self.manifest.version

    def call_tool(self, tool_name: str, args: dict[str, Any] | None = None) -> Any:
        """Call one of this plugin's declared tools with *args*.

        Raises :class:`KeyError` for a tool the plugin did not declare —
        undeclared tools are never callable, even if the module defines
        a function of that name.
        """
        if tool_name not in self.tools:
            raise KeyError(
                f"Plugin {self.name!r} has no declared tool {tool_name!r} "
                f"(declared: {sorted(self.tools)})"
            )
        return self.tools[tool_name](dict(args or {}))


def _extract_zip_safely(zip_path: Path, target_dir: Path) -> None:
    """Extract *zip_path* into *target_dir*, refusing unsafe archives.

    Refuses entries that would escape the target directory (absolute
    paths or ``..`` — the classic Zip Slip), archives with more than
    :data:`MAX_ZIP_FILES` entries, and archives whose total
    uncompressed size exceeds :data:`MAX_ZIP_TOTAL_BYTES` (zip-bomb
    guard). Raises :class:`PluginInstallError` on refusal.
    """
    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise PluginInstallError(
                f"{zip_path}: archive holds {len(infos)} entries "
                f"(maximum {MAX_ZIP_FILES}) — refusing to extract"
            )
        total = sum(info.file_size for info in infos)
        if total > MAX_ZIP_TOTAL_BYTES:
            raise PluginInstallError(
                f"{zip_path}: archive expands to {total} bytes "
                f"(maximum {MAX_ZIP_TOTAL_BYTES}) — refusing to extract"
            )
        for info in infos:
            name = info.filename
            if name.startswith(("/", "\\")) or ".." in Path(name).parts:
                raise PluginInstallError(
                    f"{zip_path}: archive entry {name!r} escapes the "
                    "plugin directory — refusing to extract"
                )
        archive.extractall(target_dir)


def check_version_compatibility(manifest: PluginManifest, peter_version: str = PETER_VERSION) -> None:
    """Refuse a plugin whose Peter version range excludes *peter_version*."""
    parse_version(peter_version)  # The running version must itself be valid.
    if compare_versions(manifest.min_peter_version, peter_version) > 0:
        raise PluginLoadError(
            f"Plugin {manifest.name!r} v{manifest.version} requires Peter "
            f">={manifest.min_peter_version}, running {peter_version}"
        )
    if manifest.max_peter_version is not None and compare_versions(
        manifest.max_peter_version, peter_version
    ) < 0:
        raise PluginLoadError(
            f"Plugin {manifest.name!r} v{manifest.version} supports Peter "
            f"up to {manifest.max_peter_version}, running {peter_version}"
        )


def _load_module(plugin_dir: Path, manifest: PluginManifest) -> Any:
    entry_path = (plugin_dir / manifest.entry_point).resolve()
    if not entry_path.is_file():
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: entry point {manifest.entry_point!r} not found"
        )
    if plugin_dir.resolve() not in entry_path.parents and entry_path != plugin_dir.resolve():
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: entry point escapes the plugin directory"
        )
    try:
        source = entry_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: cannot read entry point: {exc}"
        ) from exc
    scan_source(source, manifest, source_name=str(entry_path))
    module_name = f"{LOADED_MODULE_PREFIX}.{manifest.name.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(module_name, entry_path)
    if spec is None or spec.loader is None:
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: cannot create import spec for {entry_path}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:  # noqa: BLE001 - DELIBERATE broad: plugin code is arbitrary third-party code; ANY import-time failure unloads the module and re-raises
        sys.modules.pop(module_name, None)
        raise
    return module


def load_plugin(
    plugin_dir: str | Path,
    *,
    peter_version: str = PETER_VERSION,
    denials: DenialLog | None = None,
    trusted_keys: dict[str, bytes] | None = None,
    require_signed: bool = False,
) -> LoadedPlugin:
    """Load one plugin directory, running every check in order.

    Raises :class:`ManifestError`, :class:`PluginLoadError` or
    :class:`SandboxViolationError` on any failure — a failed load never
    leaves a half-registered plugin behind.

    Signature verification (see :mod:`peter.plugins.signing`) runs
    right after the manifest is read, on the manifest only — file
    hashes are checked at install time, not on every load, because
    a plugin legitimately writes state into its own directory at
    runtime. A signature that is present but does not verify
    (``tampered``) refuses the load; an unsigned plugin loads with
    a warning; a signed plugin whose key is not in *trusted_keys*
    loads with a warning that it could not be verified. With
    ``require_signed=True`` only a plugin whose signature verifies
    loads — unsigned, unverifiable and unknown-key plugins are
    refused instead of warned about. The static scan covers every
    ``.py`` file in the plugin directory, not just the entry point.
    """
    plugin_dir = Path(plugin_dir)
    try:
        manifest = load_manifest(plugin_dir)
    except ManifestError as exc:
        raise PluginLoadError(f"Cannot load plugin from {plugin_dir}: {exc}") from exc
    verification = verify_plugin(plugin_dir, trusted_keys, check_files=False)
    if verification.is_tampered:
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: signature verification failed — "
            f"{verification.message}. Refusing to load a tampered plugin."
        )
    if require_signed and verification.status != STATUS_VERIFIED:
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: strict signing is required but "
            f"the signature status is {verification.status!r} — "
            f"{verification.message}"
        )
    if verification.status == STATUS_UNSIGNED:
        logger.warning(
            "Plugin %r is not signed — installable only from a local, "
            "user-curated source; its author and contents are unverified",
            manifest.name,
        )
    elif not verification.verified:
        logger.warning(
            "Plugin %r: signature could not be verified (%s) — %s",
            manifest.name, verification.status, verification.message,
        )
    check_version_compatibility(manifest, peter_version)
    scan_findings = scan_plugin_directory(plugin_dir, manifest)
    if scan_findings:
        raise SandboxViolationError(
            f"Plugin {manifest.name!r}: static scan of the plugin package "
            f"found {len(scan_findings)} finding(s): " + "; ".join(scan_findings),
            scan_findings,
        )
    module = _load_module(plugin_dir, manifest)
    sandbox = PluginSandbox(manifest, plugin_dir, denials)
    api = PluginAPI(sandbox)
    register = getattr(module, "register", None)
    if not callable(register):
        sys.modules.pop(module.__name__, None)
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: entry point must define "
            "register(api) — none found"
        )
    try:
        register(api)
    except Exception:  # noqa: BLE001 - DELIBERATE broad: a plugin's register() is arbitrary third-party code; ANY failure unloads the module and re-raises
        sys.modules.pop(module.__name__, None)
        raise
    registered = set(api.tools)
    declared = manifest.tool_names
    if registered != declared:
        sys.modules.pop(module.__name__, None)
        missing = sorted(declared - registered)
        extra = sorted(registered - declared)
        raise PluginLoadError(
            f"Plugin {manifest.name!r}: registered tools do not match the "
            f"manifest (missing: {missing or 'none'}, "
            f"undeclared: {extra or 'none'})"
        )
    logger.info("Loaded plugin %s v%s (%d tool(s))", manifest.name, manifest.version, len(declared))
    return LoadedPlugin(
        manifest=manifest,
        directory=plugin_dir.resolve(),
        sandbox=sandbox,
        api=api,
        module=module,
        tools=dict(api.tools),
        signature_status=verification.status,
        signature_key_id=verification.key_id,
    )


class PluginLoader:
    """Discovers, loads, installs and removes plugins in one directory.

    *trusted_keys* (``{key_id: 32 raw bytes}``) verifies plugin
    signatures on load and install; *keyring_path* loads them from
    a keyring JSON file instead. With neither, a signed plugin
    loads as ``unverifiable`` (warning) and an unsigned plugin
    loads with an unsigned warning — a signature can only be
    proven tampered when its key is available (or, at install
    time, when the files differ from the signed file list).
    With *require_signed* True, only plugins whose signature
    verifies are loaded or installed — unsigned, unverifiable and
    unknown-key plugins are refused. The default (False) keeps the
    local, user-curated trust model: unsigned plugins install with
    a warning, tampered ones are always refused.
    """

    def __init__(
        self,
        plugins_dir: str | Path | None = None,
        *,
        peter_version: str = PETER_VERSION,
        trusted_keys: dict[str, bytes] | None = None,
        keyring_path: str | Path | None = None,
        require_signed: bool = False,
    ) -> None:
        self.plugins_dir = Path(plugins_dir) if plugins_dir is not None else DEFAULT_PLUGINS_DIR
        self.peter_version = peter_version
        if keyring_path is not None:
            try:
                trusted_keys = load_keyring(keyring_path)
            except SigningError as exc:
                raise PluginLoadError(f"Cannot load plugin keyring: {exc}") from exc
        self.trusted_keys = trusted_keys
        self.require_signed = require_signed
        self.loaded: dict[str, LoadedPlugin] = {}
        self.load_errors: dict[str, str] = {}
        self.denials = DenialLog()

    # -- discovery ---------------------------------------------------------

    def discover(self) -> list[Path]:
        """Directories under the plugins dir that contain a plugin.json."""
        if not self.plugins_dir.is_dir():
            return []
        found = [
            entry
            for entry in sorted(self.plugins_dir.iterdir())
            if entry.is_dir() and (entry / "plugin.json").is_file()
        ]
        return found

    def is_installed(self, name: str) -> bool:
        return (self.plugins_dir / name).is_dir()

    # -- loading ------------------------------------------------------------

    def load(self, name: str) -> LoadedPlugin:
        """Load (or reload) the installed plugin *name*."""
        plugin_dir = self.plugins_dir / name
        if not plugin_dir.is_dir():
            raise PluginLoadError(f"Plugin {name!r} is not installed in {self.plugins_dir}")
        plugin = load_plugin(
            plugin_dir, peter_version=self.peter_version, denials=self.denials,
            trusted_keys=self.trusted_keys,
            require_signed=self.require_signed,
        )
        self.loaded[plugin.name] = plugin
        return plugin

    def load_all(self) -> dict[str, LoadedPlugin]:
        """Load every discovered plugin; failures are collected, not fatal.

        Returns the plugins that loaded. Failures are logged and
        recorded in :attr:`load_errors` so one broken plugin can never
        take down the rest of Peter.
        """
        self.load_errors = {}
        for plugin_dir in self.discover():
            try:
                plugin = load_plugin(
                    plugin_dir, peter_version=self.peter_version, denials=self.denials,
                    trusted_keys=self.trusted_keys,
                    require_signed=self.require_signed,
                )
            except (ManifestError, PluginLoadError, SandboxViolationError) as exc:
                self.load_errors[plugin_dir.name] = str(exc)
                logger.warning("Skipping plugin %s: %s", plugin_dir.name, exc)
                continue
            self.loaded[plugin.name] = plugin
        return dict(self.loaded)

    def unload(self, name: str) -> bool:
        """Unload a loaded plugin; returns False when it was not loaded."""
        plugin = self.loaded.pop(name, None)
        if plugin is None:
            return False
        sys.modules.pop(plugin.module.__name__, None)
        return True

    def unload_all(self) -> None:
        for name in list(self.loaded):
            self.unload(name)

    def call_tool(self, plugin_name: str, tool_name: str, args: dict[str, Any] | None = None) -> Any:
        """Call a tool on a loaded plugin (loads it first if needed)."""
        plugin = self.loaded.get(plugin_name)
        if plugin is None:
            plugin = self.load(plugin_name)
        return plugin.call_tool(tool_name, args)

    def call_tool_isolated(
        self,
        plugin_name: str,
        tool_name: str,
        args: dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
    ) -> Any:
        """Call a tool in a separate process (see :mod:`peter.plugins.runner`).

        The plugin runs in its own process with its own memory: a
        crash, hang or exit in the plugin cannot take Peter down,
        and the plugin cannot mutate Peter's in-memory state. This
        is fault isolation, not a security boundary against a
        deliberately malicious plugin — the child runs as the same
        OS user and can read what that user can read. Arguments and
        the result must be JSON-serializable.
        """
        from .runner import run_tool_isolated

        plugin_dir = self.plugins_dir / plugin_name
        if not plugin_dir.is_dir():
            raise PluginLoadError(f"Plugin {plugin_name!r} is not installed in {self.plugins_dir}")
        return run_tool_isolated(
            plugin_dir, tool_name, args, timeout=timeout,
            peter_version=self.peter_version,
            trusted_keys=self.trusted_keys,
        )

    # -- install / remove ---------------------------------------------------

    def install(
        self, source: str | Path, *, overwrite: bool = False,
        require_signed: bool | None = None,
    ) -> LoadedPlugin:
        """Install a plugin from a directory or a ``.zip`` archive.

        The candidate is validated (manifest, version range, static
        scan of the whole package, signature verification) *before*
        anything is copied, so a bad plugin never lands in the plugins
        directory. Returns the loaded plugin. Raises
        :class:`PluginInstallError` when the source is not a plugin,
        the name is already installed (unless ``overwrite=True``), or
        validation fails. With ``require_signed=True`` (or the
        loader's ``require_signed`` when this argument is omitted),
        an unsigned, unverifiable or unknown-key plugin is refused.

        Rollback: when ``overwrite=True`` replaces an installed
        plugin, the old version is moved aside first. If copying the
        new version or loading it from its installed location then
        fails, the new (partial or broken) copy is removed and the
        old version is restored — a failed install never leaves a
        broken or missing plugin behind.
        """
        source = Path(source)
        if source.is_dir():
            candidate_dir = source
            temp_dir = None
        elif source.is_file() and source.suffix.lower() == ".zip":
            temp_dir = Path(tempfile.mkdtemp(prefix="peter-plugin-install-"))
            try:
                _extract_zip_safely(source, temp_dir)
            except PluginInstallError:
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise
            except zipfile.BadZipFile as exc:
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise PluginInstallError(f"{source}: not a valid zip archive: {exc}") from exc
            # A zip may contain the plugin at its root or one level down.
            if (temp_dir / "plugin.json").is_file():
                candidate_dir = temp_dir
            else:
                subdirs = [entry for entry in temp_dir.iterdir() if entry.is_dir()]
                plugin_dirs = [d for d in subdirs if (d / "plugin.json").is_file()]
                if len(plugin_dirs) != 1:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                    raise PluginInstallError(
                        f"{source}: zip must contain exactly one plugin "
                        "directory with a plugin.json"
                    )
                candidate_dir = plugin_dirs[0]
        else:
            raise PluginInstallError(
                f"{source}: install source must be a plugin directory or a .zip archive"
            )
        require_signed = self.require_signed if require_signed is None else require_signed
        try:
            plugin = self._validate_candidate(candidate_dir, require_signed=require_signed)
        except PluginInstallError:
            if temp_dir is not None:
                shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        target = self.plugins_dir / plugin.manifest.name
        if target.exists() and not overwrite:
            if temp_dir is not None:
                shutil.rmtree(temp_dir, ignore_errors=True)
            raise PluginInstallError(
                f"Plugin {plugin.manifest.name!r} is already installed "
                "(pass overwrite=True to replace it)"
            )
        if target.exists() and overwrite:
            # A downgrade is never an "update": installing an older
            # version over a newer one is refused outright. Remove
            # the installed plugin first if a rollback is really
            # intended — that makes the downgrade explicit.
            try:
                installed_version = load_manifest(target).version
            except ManifestError:
                installed_version = None
            if installed_version is not None and compare_versions(
                plugin.manifest.version, installed_version
            ) < 0:
                if temp_dir is not None:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                raise PluginInstallError(
                    f"Plugin {plugin.manifest.name!r} v{plugin.manifest.version} "
                    f"is older than installed v{installed_version} — refusing "
                    "a downgrade (remove the installed plugin first to roll back)"
                )
        # Rollback: move the installed version aside before replacing
        # it, so a failure below can restore it. The backup lives in
        # a temp directory outside the plugins dir, never inside it
        # (a backup left inside would be discovered as a plugin).
        backup_dir: Path | None = None
        backup_target: Path | None = None
        try:
            self.plugins_dir.mkdir(parents=True, exist_ok=True)
            if target.exists():
                backup_dir = Path(
                    tempfile.mkdtemp(prefix=f"peter-plugin-backup-{plugin.manifest.name}-")
                )
                backup_target = backup_dir / plugin.manifest.name
                shutil.move(str(target), str(backup_target))
            try:
                shutil.copytree(candidate_dir, target)
            except OSError as exc:
                self._restore_backup(target, backup_dir, backup_target)
                raise PluginInstallError(
                    f"Install of {plugin.manifest.name!r} failed while "
                    "copying the new version — the previous version was "
                    "restored"
                ) from exc
            # Load from the installed location so the registered plugin
            # is the copy Peter will actually run.
            try:
                loaded = self.load(plugin.manifest.name)
            except Exception:  # noqa: BLE001 - DELIBERATE broad: load() runs arbitrary plugin code; ANY load failure restores the previous version and re-raises
                self.unload(plugin.manifest.name)
                self._restore_backup(target, backup_dir, backup_target)
                raise
        finally:
            if temp_dir is not None:
                shutil.rmtree(temp_dir, ignore_errors=True)
            if backup_dir is not None:
                # Success (backup still present, new version installed)
                # or a completed restore (backup moved back, dir empty):
                # drop the backup dir. If the restore itself failed,
                # the backup stays on disk for manual recovery and the
                # error is logged, never swallowed.
                if (
                    backup_target is not None
                    and backup_target.exists()
                    and not target.exists()
                ):
                    logger.error(
                        "Plugin %r: rollback failed — the previous "
                        "version is preserved in %s; reinstall it "
                        "manually",
                        plugin.manifest.name, backup_target,
                    )
                else:
                    shutil.rmtree(backup_dir, ignore_errors=True)
        return loaded

    @staticmethod
    def _restore_backup(
        target: Path, backup_dir: Path | None, backup_target: Path | None
    ) -> None:
        """Remove a new/partial install and move the backed-up old version back."""
        if backup_target is None or not backup_target.exists():
            return
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        shutil.move(str(backup_target), str(target))

    def _validate_candidate(
        self, candidate_dir: Path, *, require_signed: bool = False
    ) -> LoadedPlugin:
        """Validate + load a candidate from a staging directory (no copy).

        Runs the **full** signature check first (manifest HMAC and
        on-disk file hashes): a signed candidate whose files differ
        from the signed list is tampered and is refused before
        anything is copied. An unsigned candidate is allowed with
        the usual warning — local, user-curated sources only — unless
        *require_signed* is True, in which case unsigned,
        unverifiable and unknown-key candidates are refused too.
        Then the whole package is statically scanned (every ``.py``
        file, never executed) before the candidate is loaded: scan
        findings refuse the install and are reported in the error.
        """
        verification = verify_plugin(candidate_dir, self.trusted_keys, check_files=True)
        if verification.is_tampered or verification.status == "invalid":
            raise PluginInstallError(
                f"Refusing to install {candidate_dir}: signature "
                f"verification failed — {verification.message}"
            )
        if require_signed and verification.status != STATUS_VERIFIED:
            raise PluginInstallError(
                f"Refusing to install {candidate_dir}: strict signing is "
                f"required but the signature status is "
                f"{verification.status!r} — {verification.message}"
            )
        if verification.status == "unsigned":
            logger.warning(
                "Installing unsigned plugin from %s — installable only "
                "from a local, user-curated source; its author and "
                "contents are unverified",
                candidate_dir,
            )
        elif not verification.verified:
            logger.warning(
                "Installing plugin from %s: signature could not be "
                "verified (%s) — %s",
                candidate_dir, verification.status, verification.message,
            )
        try:
            manifest = load_manifest(candidate_dir)
        except ManifestError as exc:
            raise PluginInstallError(f"Refusing to install {candidate_dir}: {exc}") from exc
        scan_findings = scan_plugin_directory(candidate_dir, manifest)
        if scan_findings:
            raise PluginInstallError(
                f"Refusing to install {candidate_dir}: static scan of the "
                f"plugin package found {len(scan_findings)} finding(s): "
                + "; ".join(scan_findings)
            )
        try:
            return load_plugin(
                candidate_dir, peter_version=self.peter_version, denials=self.denials,
                trusted_keys=self.trusted_keys,
                require_signed=require_signed,
            )
        except (ManifestError, PluginLoadError, SandboxViolationError) as exc:
            raise PluginInstallError(f"Refusing to install {candidate_dir}: {exc}") from exc
        finally:
            # The validation load registered a module; unload it so the
            # installed copy loads cleanly under its real path.
            name = None
            try:
                manifest = load_manifest(candidate_dir)
                name = manifest.name
            except ManifestError:
                pass
            if name is not None:
                module_name = f"{LOADED_MODULE_PREFIX}.{name.replace('-', '_')}"
                sys.modules.pop(module_name, None)

    def remove(self, name: str) -> bool:
        """Remove an installed plugin: unload it, then delete its directory.

        Returns True when a plugin was removed, False when *name* was
        not installed.
        """
        target = self.plugins_dir / name
        if not target.is_dir():
            return False
        self.unload(name)
        shutil.rmtree(target)
        logger.info("Removed plugin %s", name)
        return True


def install_plugin(
    source: str | Path,
    plugins_dir: str | Path | None = None,
    *,
    overwrite: bool = False,
    peter_version: str = PETER_VERSION,
    trusted_keys: dict[str, bytes] | None = None,
    keyring_path: str | Path | None = None,
    require_signed: bool = False,
) -> LoadedPlugin:
    """Install a plugin into *plugins_dir* (default: Peter's plugins dir)."""
    return PluginLoader(
        plugins_dir, peter_version=peter_version,
        trusted_keys=trusted_keys, keyring_path=keyring_path,
        require_signed=require_signed,
    ).install(source, overwrite=overwrite)


def remove_plugin(name: str, plugins_dir: str | Path | None = None) -> bool:
    """Remove the installed plugin *name* from *plugins_dir*."""
    return PluginLoader(plugins_dir).remove(name)


def manifest_template() -> dict[str, Any]:
    """A minimal valid manifest dict, for the developer guide / scaffolding."""
    return {
        "name": "my-plugin",
        "version": "0.1.0",
        "api_version": 1,
        "description": "What this plugin does, in one sentence.",
        "author": "Alex",
        "entry_point": "main.py",
        "min_peter_version": PETER_VERSION,
        "permissions": {"filesystem": [], "network": [], "shell": False},
        "tools": [{"name": "my_tool", "description": "What my_tool does."}],
    }


def scaffold_plugin(directory: str | Path, manifest_data: dict[str, Any] | None = None) -> Path:
    """Write a starter plugin directory (plugin.json + entry point stub).

    The stub is a valid, loadable plugin whose single tool does nothing
    but return a greeting — a starting point, not a feature.
    """
    from .manifest import validate_manifest

    directory = Path(directory)
    data = manifest_data if manifest_data is not None else manifest_template()
    manifest = validate_manifest(data, source="scaffold")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "plugin.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    entry = directory / manifest.entry_point
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        '"""Starter plugin — replace this with your own tools."""\n\n\n'
        "def register(api):\n"
        '    @api.tool("my_tool", "What my_tool does.")\n'
        "    def my_tool(args):\n"
        '        return {"message": "Hello from my-plugin."}\n',
        encoding="utf-8",
    )
    return directory

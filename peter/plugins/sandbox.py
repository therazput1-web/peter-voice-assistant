"""Plugin sandbox enforcement (PETER 4.0, Phase 7 prep — 3F.44/1G.1).

A plugin may ONLY use the permissions it declared in its manifest. This
module enforces that in two places, and both are real checks, not
documentation:

1. **Load-time static scan** (:func:`scan_source`, and the whole-package
   :func:`scan_plugin_directory` / :func:`scan_plugin_zip` used at
   install time) — every ``.py`` file in the plugin is parsed with
   :mod:`ast` before it is ever imported. Direct use of ``socket``/
   ``urllib``/``http.client`` without a declared network permission,
   ``subprocess``/``os.system``/``os.popen`` without the shell
   permission, a bare ``open()`` without a declared filesystem
   permission, ``ctypes``, or a dynamic-code builtin (``eval`` /
   ``exec`` / ``__import__`` / ``compile``) is refused at load/install
   time. Only the entry point used to be scanned; a helper module
   loaded with ``importlib`` could previously slip past it, so the
   install path now scans the whole package. A plugin that wants
   those capabilities must declare them *and* go through the sandbox
   API below.

2. **Runtime capability checks** (:class:`PluginSandbox`) — every I/O
   operation a plugin performs goes through the :class:`PluginAPI`
   object handed to it at registration time. Filesystem paths are
   resolved and must stay inside a declared scope, network hosts must
   match a declared allowlist entry, and shell commands are refused
   outright unless ``permissions.shell`` is true. Every refusal is
   recorded in the denial log and raises :class:`PermissionDeniedError`
   instead of performing the operation.

Honest limit (see ``docs/plugins/developer-guide.md``): this is
cooperative, capability-based sandboxing inside Peter's own process.
A plugin that deliberately reaches for ``builtins.open`` or imports
``socket`` directly can only be caught by the static scan, not by an
OS boundary. Process-level *fault* isolation — a crashing or hanging
plugin dying alone in its own process, with no shared memory — is
provided by :mod:`peter.plugins.runner` (``PluginLoader.call_tool_isolated``);
that runner is not a security boundary against a deliberately
malicious plugin, which still runs as the same OS user.
"""

from __future__ import annotations

import ast
import logging
import os
import socket
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .manifest import PluginManifest

logger = logging.getLogger("peter.plugins.sandbox")

# Modules whose import implies a capability the plugin did not declare.
_NETWORK_MODULES = {"socket", "urllib", "urllib.request", "urllib.parse", "http", "http.client", "requests"}
_SHELL_MODULES = {"subprocess", "pty", "commands"}
# Imports that escape the sandbox outright: ctypes loads native code,
# which no declared permission can bound.
_NATIVE_MODULES = {"ctypes"}
# Builtin / attribute calls that perform I/O directly.
_NETWORK_CALLS = {"socket", "create_connection", "getaddrinfo", "urlopen"}
_SHELL_CALLS = {"system", "popen", "execv", "execve", "execl", "execlp", "spawnl", "spawnlp", "fork"}
_FILE_CALLS = {"open"}
# Bare builtin calls that execute arbitrary code. A plugin that needs
# to evaluate an expression must parse it (see the calculator sample,
# which uses :mod:`ast` and never ``eval``) — there is no sandbox API
# for dynamic code execution, so no declared permission can allow
# these. (A *method* named e.g. ``_eval`` or ``obj.eval(...)`` is not
# a bare builtin call and is not flagged.)
_DYNAMIC_CODE_CALLS = {"eval", "exec", "__import__", "compile"}

MAX_COMMAND_TIMEOUT_SECONDS = 30
MAX_FETCH_BYTES = 5 * 1024 * 1024  # 5 MiB — a plugin must not download unbounded data.


class PermissionDeniedError(PermissionError):
    """A plugin attempted an operation outside its declared permissions."""

    def __init__(self, plugin_name: str, action: str, target: str, reason: str) -> None:
        super().__init__(f"Plugin {plugin_name!r}: {action} on {target!r} denied: {reason}")
        self.plugin_name = plugin_name
        self.action = action
        self.target = target
        self.reason = reason


class SandboxViolationError(ValueError):
    """A plugin's source failed the load-time static scan."""

    def __init__(self, message: str, findings: list[str] | None = None) -> None:
        super().__init__(message)
        self.findings = findings or [message]


@dataclass
class DenialRecord:
    """One refused plugin operation, kept for audit and tests."""

    plugin_name: str
    action: str
    target: str
    reason: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class DenialLog:
    """Append-only record of every permission denial for one plugin."""

    def __init__(self) -> None:
        self.records: list[DenialRecord] = []

    def record(self, plugin_name: str, action: str, target: str, reason: str) -> DenialRecord:
        entry = DenialRecord(
            plugin_name=plugin_name, action=action, target=target, reason=reason
        )
        self.records.append(entry)
        logger.warning("Plugin %r denied: %s on %r (%s)", plugin_name, action, target, reason)
        return entry

    def __len__(self) -> int:
        return len(self.records)

    def clear(self) -> None:
        self.records.clear()


def _module_base(dotted: str) -> str:
    return dotted.split(".")[0]


def _scan_tree(tree: ast.AST, manifest: PluginManifest, source_name: str) -> list[str]:
    """Collect every undeclared-capability finding in one parsed tree.

    Pure static analysis (:mod:`ast` only) — nothing here imports or
    executes the plugin code. Findings name the file and line so an
    install refusal can report exactly what was found.
    """
    findings: list[str] = []
    needs_network = bool(manifest.permissions.network)
    needs_shell = manifest.permissions.shell
    needs_filesystem = bool(manifest.permissions.filesystem)

    def where(node: ast.AST) -> str:
        return f"{source_name}: line {getattr(node, 'lineno', '?')}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                base = _module_base(alias.name)
                if base in _NETWORK_MODULES or alias.name in _NETWORK_MODULES:
                    if not needs_network:
                        findings.append(
                            f"{where(node)}: imports network module "
                            f"{alias.name!r} without a declared network permission"
                        )
                if base in _SHELL_MODULES or alias.name in _SHELL_MODULES:
                    if not needs_shell:
                        findings.append(
                            f"{where(node)}: imports shell module "
                            f"{alias.name!r} without 'shell: true'"
                        )
                if base in _NATIVE_MODULES or alias.name in _NATIVE_MODULES:
                    findings.append(
                        f"{where(node)}: imports native-code module "
                        f"{alias.name!r} — loading native code is never allowed"
                    )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            base = _module_base(module)
            if base in _NETWORK_MODULES or module in _NETWORK_MODULES:
                if not needs_network:
                    findings.append(
                        f"{where(node)}: imports from network module "
                        f"{module!r} without a declared network permission"
                    )
            if base in _SHELL_MODULES or module in _SHELL_MODULES:
                if not needs_shell:
                    findings.append(
                        f"{where(node)}: imports from shell module "
                        f"{module!r} without 'shell: true'"
                    )
            if base in _NATIVE_MODULES or module in _NATIVE_MODULES:
                findings.append(
                    f"{where(node)}: imports from native-code module "
                    f"{module!r} — loading native code is never allowed"
                )
        elif isinstance(node, ast.Call):
            func = node.func
            call_name: str | None = None
            if isinstance(func, ast.Name):
                call_name = func.id
            elif isinstance(func, ast.Attribute):
                call_name = func.attr
            if (
                isinstance(func, ast.Name)
                and func.id in _DYNAMIC_CODE_CALLS
            ):
                findings.append(
                    f"{where(node)}: calls {func.id!r} — dynamic code "
                    "execution is never allowed (parse expressions with "
                    "ast instead)"
                )
            elif call_name in _SHELL_CALLS and not needs_shell:
                findings.append(
                    f"{where(node)}: calls {call_name!r} without 'shell: true'"
                )
            elif call_name in _NETWORK_CALLS and not needs_network:
                findings.append(
                    f"{where(node)}: calls {call_name!r} without a "
                    "declared network permission"
                )
            elif call_name in _FILE_CALLS and not needs_filesystem:
                findings.append(
                    f"{where(node)}: calls open() without a declared "
                    "filesystem permission"
                )
    return findings


def scan_source(source: str, manifest: PluginManifest, *, source_name: str = "<plugin>") -> None:
    """Statically scan plugin source for undeclared capability use.

    Refuses the plugin (raises :class:`SandboxViolationError`) when its
    code imports a network module without a declared ``network``
    permission, imports a shell module or calls a shell builtin without
    ``shell: true``, calls bare ``open()`` without any declared
    filesystem permission, imports ``ctypes``, or calls a dynamic-code
    builtin (``eval`` / ``exec`` / ``__import__`` / ``compile``).
    Declared capabilities pass the scan — the runtime checks in
    :class:`PluginSandbox` still bound them to the declared scope.
    """
    try:
        tree = ast.parse(source, filename=source_name)
    except SyntaxError as exc:
        raise SandboxViolationError(
            f"{source_name}: plugin source does not parse: {exc}", [str(exc)]
        ) from exc
    findings = _scan_tree(tree, manifest, source_name)
    if findings:
        raise SandboxViolationError(
            f"{source_name}: plugin source uses capabilities it did not "
            f"declare ({len(findings)} finding(s)): " + "; ".join(findings),
            findings,
        )


def scan_plugin_directory(plugin_dir: str | Path, manifest: PluginManifest) -> list[str]:
    """Scan **every** ``.py`` file in a plugin directory (not just the entry point).

    The load-time scan (:func:`scan_source`) only ever saw the entry
    point, so a helper module loaded with ``importlib`` could import
    ``socket`` unchallenged — verified by probe 2026-12-02 (a helper
    importing ``socket`` loaded and ran). This scan closes that gap:
    it parses each file with :mod:`ast` and reports every finding,
    without importing or executing any plugin code. Returns the list
    of findings (empty = clean). ``__pycache__`` is skipped (bytecode
    is a build artefact, not plugin content).
    """
    plugin_dir = Path(plugin_dir)
    findings: list[str] = []
    for file_path in sorted(plugin_dir.rglob("*.py")):
        if "__pycache__" in file_path.parts:
            continue
        rel = file_path.relative_to(plugin_dir).as_posix()
        try:
            source = file_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(f"{rel}: cannot be read for scanning: {exc}")
            continue
        try:
            tree = ast.parse(source, filename=rel)
        except SyntaxError as exc:
            findings.append(f"{rel}: plugin source does not parse: {exc}")
            continue
        findings.extend(_scan_tree(tree, manifest, rel))
    return findings


def scan_plugin_zip(zip_path: str | Path, manifest: PluginManifest) -> list[str]:
    """Scan every ``.py`` file in a plugin ``.zip`` without extracting it.

    Same checks as :func:`scan_plugin_directory`, run in-memory on the
    archive entries, so a malicious package is refused before anything
    is written to disk. Returns the list of findings (empty = clean).
    """
    zip_path = Path(zip_path)
    try:
        with zipfile.ZipFile(zip_path) as archive:
            manifest_names = [n for n in archive.namelist() if n.endswith("plugin.json")]
            prefix = manifest_names[0][: -len("plugin.json")] if len(manifest_names) == 1 else ""
            findings: list[str] = []
            for info in archive.infolist():
                if info.is_dir() or not info.filename.endswith(".py"):
                    continue
                if not info.filename.startswith(prefix):
                    continue
                rel = info.filename[len(prefix):]
                if "__pycache__" in Path(rel).parts:
                    continue
                try:
                    source = archive.read(info.filename).decode("utf-8")
                except UnicodeDecodeError as exc:
                    findings.append(f"{rel}: cannot be decoded for scanning: {exc}")
                    continue
                try:
                    tree = ast.parse(source, filename=rel)
                except SyntaxError as exc:
                    findings.append(f"{rel}: plugin source does not parse: {exc}")
                    continue
                findings.extend(_scan_tree(tree, manifest, rel))
    except zipfile.BadZipFile as exc:
        return [f"{zip_path}: not a valid zip archive: {exc}"]
    except OSError as exc:
        return [f"{zip_path}: cannot read zip: {exc}"]
    return findings


def _host_allowed(host: str, allowlist: tuple[str, ...]) -> bool:
    """True when *host* matches an exact or ``*.domain`` allowlist entry."""
    host = host.lower().rstrip(".")
    for entry in allowlist:
        if entry.startswith("*."):
            suffix = entry[1:]  # ".example.org"
            if host.endswith(suffix) and host != suffix[1:]:
                return True
        elif host == entry:
            return True
    return False


class PluginSandbox:
    """Runtime capability enforcement for one loaded plugin.

    All paths are resolved against the plugin's own directory and must
    fall inside a declared filesystem scope. All network hosts must
    match a declared allowlist entry. Shell commands need
    ``permissions.shell``. Anything else is refused, logged and raises
    :class:`PermissionDeniedError` — the operation never happens.
    """

    def __init__(
        self,
        manifest: PluginManifest,
        plugin_dir: str | Path,
        denials: DenialLog | None = None,
    ) -> None:
        self.manifest = manifest
        self.plugin_dir = Path(plugin_dir).resolve()
        # NB: `denials if denials is not None` — NOT `denials or ...`:
        # DenialLog defines __len__, so an empty log is falsy and `or`
        # would silently discard the caller's shared log.
        self.denials = denials if denials is not None else DenialLog()

    # -- internal helpers -------------------------------------------------

    def _deny(self, action: str, target: str, reason: str) -> PermissionDeniedError:
        self.denials.record(self.manifest.name, action, target, reason)
        return PermissionDeniedError(self.manifest.name, action, target, reason)

    def _resolve_within_scope(
        self, path: str | Path, access: str
    ) -> Path:
        """Resolve *path* and check it against the declared filesystem scopes.

        Returns the resolved absolute path when allowed; raises
        :class:`PermissionDeniedError` otherwise. Symlinks are resolved
        (``Path.resolve``) so a symlink inside the plugin directory
        cannot smuggle access to a file outside it.
        """
        raw = Path(path)
        if raw.is_absolute():
            candidate = raw.resolve()
        else:
            candidate = (self.plugin_dir / raw).resolve()
        for scope in self.manifest.permissions.filesystem:
            scope_path = (self.plugin_dir / scope.path).resolve()
            if candidate == scope_path or scope_path in candidate.parents:
                if access == "write" and not scope.allows_write:
                    raise self._deny(
                        "filesystem write",
                        str(path),
                        f"scope {scope.path!r} is read-only",
                    )
                return candidate
        raise self._deny(
            f"filesystem {access}",
            str(path),
            "path is outside every declared filesystem scope "
            f"({[s.path for s in self.manifest.permissions.filesystem]!r})",
        )

    # -- filesystem --------------------------------------------------------

    def check_path(self, path: str | Path, access: str = "read") -> Path:
        """Validate *path* for *access* ('read' or 'write'); return the resolved path."""
        if access not in ("read", "write"):
            raise ValueError(f"access must be 'read' or 'write', got {access!r}")
        return self._resolve_within_scope(path, access)

    def read_text(self, path: str | Path, encoding: str = "utf-8") -> str:
        """Read a text file inside a declared read scope."""
        resolved = self._resolve_within_scope(path, "read")
        return resolved.read_text(encoding=encoding)

    def read_bytes(self, path: str | Path) -> bytes:
        """Read a binary file inside a declared read scope."""
        resolved = self._resolve_within_scope(path, "read")
        return resolved.read_bytes()

    def write_text(self, path: str | Path, content: str, encoding: str = "utf-8") -> int:
        """Write a text file inside a declared write scope."""
        resolved = self._resolve_within_scope(path, "write")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved.write_text(content, encoding=encoding)

    def write_bytes(self, path: str | Path, content: bytes) -> int:
        """Write a binary file inside a declared write scope."""
        resolved = self._resolve_within_scope(path, "write")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        return resolved.write_bytes(content)

    def list_dir(self, path: str | Path = ".") -> list[str]:
        """List entries of a directory inside a declared read scope."""
        resolved = self._resolve_within_scope(path, "read")
        if not resolved.is_dir():
            raise self._deny("filesystem list", str(path), "not a directory")
        return sorted(entry.name for entry in resolved.iterdir())

    # -- network -----------------------------------------------------------

    def check_host(self, host: str) -> str:
        """Validate *host* against the declared network allowlist."""
        host = host.lower().rstrip(".")
        if not host:
            raise self._deny("network", host, "empty host")
        if not _host_allowed(host, self.manifest.permissions.network):
            raise self._deny(
                "network",
                host,
                "host is not in the declared network allowlist "
                f"({list(self.manifest.permissions.network)!r})",
            )
        return host

    def fetch(self, url: str, timeout: float = 10.0) -> bytes:
        """Fetch *url* (http/https only) when its host is declared.

        The host check happens before any socket is opened, so an
        undeclared host is refused with no network traffic at all.
        Responses are capped at :data:`MAX_FETCH_BYTES`.
        """
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise self._deny("network", url, f"unsupported URL scheme {parsed.scheme!r}")
        if not parsed.hostname:
            raise self._deny("network", url, "URL has no host")
        self.check_host(parsed.hostname)
        request = urllib.request.Request(url, headers={"User-Agent": "Peter-Plugin/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310 -- scheme (http/https) and host allowlist are checked immediately above
                return response.read(MAX_FETCH_BYTES + 1)[: MAX_FETCH_BYTES + 1]
        except (urllib.error.URLError, socket.timeout, OSError) as exc:
            raise self._deny("network", url, f"request failed: {exc}") from exc

    # -- shell -------------------------------------------------------------

    def run_command(
        self,
        argv: list[str],
        timeout: float = MAX_COMMAND_TIMEOUT_SECONDS,
    ) -> subprocess.CompletedProcess[str]:
        """Run *argv* (no shell) — only when ``permissions.shell`` is true.

        ``shell=True`` is never used: the command is an explicit argument
        list, so no shell injection is possible through this API.
        """
        if not self.manifest.permissions.shell:
            raise self._deny("shell", " ".join(argv), "plugin did not declare 'shell: true'")
        if not argv or not all(isinstance(part, str) for part in argv):
            raise ValueError("run_command requires a non-empty list of strings")
        env = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        return subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            env={key: value for key, value in env.items() if value},
        )


class PluginAPI:
    """The only I/O surface a plugin ever sees.

    The plugin's ``register(api)`` function receives one of these. It
    exposes the sandbox operations plus :meth:`tool`, the decorator
    plugins use to register their tools. Plugins never receive the raw
    manifest, the plugin directory, or any unsandboxed handle.
    """

    def __init__(self, sandbox: PluginSandbox) -> None:
        self._sandbox = sandbox
        self._tools: dict[str, Callable[[dict[str, Any]], Any]] = {}
        self._tool_descriptions: dict[str, str] = {}

    @property
    def plugin_name(self) -> str:
        return self._sandbox.manifest.name

    @property
    def denials(self) -> DenialLog:
        return self._sandbox.denials

    # -- sandboxed I/O (thin pass-throughs) --------------------------------

    def read_text(self, path: str | Path, encoding: str = "utf-8") -> str:
        return self._sandbox.read_text(path, encoding)

    def read_bytes(self, path: str | Path) -> bytes:
        return self._sandbox.read_bytes(path)

    def write_text(self, path: str | Path, content: str, encoding: str = "utf-8") -> int:
        return self._sandbox.write_text(path, content, encoding)

    def write_bytes(self, path: str | Path, content: bytes) -> int:
        return self._sandbox.write_bytes(path, content)

    def list_dir(self, path: str | Path = ".") -> list[str]:
        return self._sandbox.list_dir(path)

    def fetch(self, url: str, timeout: float = 10.0) -> bytes:
        return self._sandbox.fetch(url, timeout)

    def run_command(
        self, argv: list[str], timeout: float = MAX_COMMAND_TIMEOUT_SECONDS
    ) -> subprocess.CompletedProcess[str]:
        return self._sandbox.run_command(argv, timeout)

    # -- tool registration --------------------------------------------------

    def tool(self, name: str, description: str) -> Callable[[Callable], Callable]:
        """Decorator: register a tool the manifest declared.

        Registering a tool the manifest did NOT declare raises
        :class:`ValueError` immediately — the loader later also refuses
        any plugin whose registered tools do not exactly match its
        manifest.
        """

        def decorator(func: Callable[[dict[str, Any]], Any]) -> Callable[[dict[str, Any]], Any]:
            if name not in self._sandbox.manifest.tool_names:
                raise ValueError(
                    f"Plugin {self.plugin_name!r}: tool {name!r} is not "
                    "declared in plugin.json — declare it or remove it"
                )
            if name in self._tools:
                raise ValueError(f"Plugin {self.plugin_name!r}: tool {name!r} registered twice")
            self._tools[name] = func
            self._tool_descriptions[name] = description
            return func

        return decorator

    @property
    def tools(self) -> dict[str, Callable[[dict[str, Any]], Any]]:
        return dict(self._tools)

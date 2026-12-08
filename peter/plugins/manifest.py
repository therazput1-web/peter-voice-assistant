"""Plugin manifest schema and validation (PETER 4.0, Phase 7 prep — 1G.1/AD.4).

A plugin is a directory inside Peter's plugins directory containing a
``plugin.json`` manifest and the Python entry-point file it names. The
manifest is the plugin's contract with Peter: it declares the plugin's
identity, the tools it provides, the Peter versions it works with, and —
most importantly — the permissions it needs. The sandbox
(:mod:`peter.plugins.sandbox`) enforces exactly those permissions and
nothing more.

Manifest fields (all names are exact; unknown fields are rejected so a
typo can never silently widen a permission)::

    {
      "name": "hello-world",            # required, kebab-case identifier
      "version": "1.0.0",               # required, strict semver MAJOR.MINOR.PATCH
      "api_version": 1,                 # required, must equal SUPPORTED_API_VERSION
      "description": "Says hello.",     # required, 1-500 chars
      "author": "Alex",                 # optional
      "entry_point": "hello.py",        # required, relative .py file in the plugin dir
      "min_peter_version": "3.8.0",     # optional, default "0.0.0"
      "max_peter_version": "4.9.9",     # optional, default none (no upper bound)
      "permissions": {                  # required (may be empty {} = no capabilities)
        "filesystem": [                 # paths RELATIVE to the plugin's own directory
          {"path": "data", "access": "read"},
          {"path": "data/out.txt", "access": "write"}
        ],
        "network": ["api.example.com", "*.example.org"],
        "shell": false
      },
      "tools": [                        # at least one tool is required
        {"name": "greet", "description": "Greet someone by name."}
      ],
      "signature": {                    # optional, added by `plugin sign`
        "algorithm": "hmac-sha256",     # only algorithm in 4.1
        "key_id": "default",            # names a key in the verifier's keyring
        "value": "<64 hex chars>",      # HMAC-SHA256 of manifest + file hashes
        "files": [                      # SHA-256 of every plugin file
          {"path": "hello.py", "sha256": "<64 hex chars>"}
        ]
      }
    }

The ``signature`` field is optional and is validated by
:func:`validate_manifest` when present (see
:mod:`peter.plugins.signing` for the trust model): it proves the
manifest and the plugin files are byte-identical to what the
holder of the signing key signed. It does NOT prove the plugin is
safe, and ``author`` remains unverified free text. An unsigned
plugin is valid — it is installable from local, user-curated
sources with a warning, never silently treated as verified.

Rules enforced by :func:`validate_manifest`:

* ``name`` matches ``^[a-z][a-z0-9_-]{0,63}$`` — lowercase, starts with a
  letter, so plugin names are safe directory names on every platform.
* ``version``, ``min_peter_version`` and ``max_peter_version`` are strict
  ``MAJOR.MINOR.PATCH`` (three non-negative integers, no ``v`` prefix,
  no pre-release/build suffixes — the first release of the versioning
  scheme keeps the comparison total and unambiguous).
* ``api_version`` must equal :data:`SUPPORTED_API_VERSION` (currently 1).
  A plugin written against a different plugin API is refused at load
  time instead of failing halfway through a call.
* ``entry_point`` must be a relative ``.py`` path that stays inside the
  plugin directory (no ``..``, no absolute path).
* ``permissions.filesystem`` entries are relative paths inside the
  plugin directory, each with ``access`` of ``"read"`` or ``"write"``
  (``"write"`` implies read of the same path). Nothing outside the
  plugin directory can ever be declared — the sandbox has no escape
  hatch for absolute paths. A path of ``"."`` (the whole plugin
  directory) is refused — declare the specific subdirectory — and
  a path declared twice is refused.
* ``permissions.network`` entries are hostnames (exact, e.g.
  ``api.example.com``, or a wildcard suffix, e.g. ``*.example.org``).
  No entry means no network access at all. A wildcard must name a
  domain (``*.example.org``); a bare top-level wildcard such as
  ``*.com`` is refused as too broad, and a host declared twice is
  refused.
* Permission categories come from the fixed allow-list
  :data:`ALLOWED_PERMISSION_KEYS` (``filesystem``, ``network``,
  ``shell``) — any other category is an unknown permission and is
  rejected.
* ``permissions.shell`` is a boolean, default ``False``.
* ``tools`` is a non-empty list of unique, valid Python-identifier
  names with a non-empty description each.
* Unknown top-level, permission, filesystem-entry or tool fields are
  rejected — a misspelled ``"netwrok"`` must never silently mean "no
  network limit".

Version compatibility is checked by the loader
(:mod:`peter.plugins.loader`) against the running Peter version, using
:func:`parse_version` / :func:`compare_versions`: a plugin is refused
when ``min_peter_version`` is newer than the running Peter, or when
``max_peter_version`` is older.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED_API_VERSION = 1

# The only permission categories a manifest may declare. Anything
# else is rejected as an unknown permission — a misspelled category
# must never silently mean "no limit". (PETER 5.0 Phase 6, item 6.5.)
ALLOWED_PERMISSION_KEYS = frozenset({"filesystem", "network", "shell"})

_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_HOST_RE = re.compile(
    r"^(\*\.)?([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*"
    r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)

_TOP_LEVEL_FIELDS = {
    "name",
    "version",
    "api_version",
    "description",
    "author",
    "entry_point",
    "min_peter_version",
    "max_peter_version",
    "permissions",
    "tools",
    "signature",
}
_REQUIRED_FIELDS = {
    "name",
    "version",
    "api_version",
    "description",
    "entry_point",
    "permissions",
    "tools",
}
_PERMISSION_FIELDS = ALLOWED_PERMISSION_KEYS
_FILESYSTEM_ENTRY_FIELDS = {"path", "access"}
_TOOL_FIELDS = {"name", "description"}
_SIGNATURE_FIELDS = {"algorithm", "key_id", "value", "files"}
_SIGNATURE_FILE_FIELDS = {"path", "sha256"}
_SIGNATURE_ALGORITHM = "hmac-sha256"
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

MAX_DESCRIPTION_LENGTH = 500


class ManifestError(ValueError):
    """Raised when a plugin manifest is missing, malformed or invalid.

    ``errors`` collects every problem found so the author can fix them
    all in one pass instead of one at a time.
    """

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or [message]


def parse_version(version: str) -> tuple[int, int, int]:
    """Parse a strict ``MAJOR.MINOR.PATCH`` version string.

    Raises :class:`ManifestError` on anything else (``"v1.0"``,
    ``"1.0"``, ``"1.0.0-beta"`` and ``"01.0.0"`` are all rejected).
    """
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        raise ManifestError(
            f"Invalid version {version!r}: expected MAJOR.MINOR.PATCH "
            "(e.g. '1.2.3', no 'v' prefix, no pre-release suffix)"
        )
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


def compare_versions(left: str, right: str) -> int:
    """Compare two semver strings: -1 if left < right, 0 if equal, 1 if >."""
    left_parsed = parse_version(left)
    right_parsed = parse_version(right)
    if left_parsed < right_parsed:
        return -1
    if left_parsed > right_parsed:
        return 1
    return 0


@dataclass(frozen=True)
class FilesystemPermission:
    """One declared filesystem scope, relative to the plugin directory."""

    path: str
    access: str  # "read" or "write" ("write" implies read of the same path)

    @property
    def allows_write(self) -> bool:
        return self.access == "write"


@dataclass(frozen=True)
class ToolDeclaration:
    """One tool the plugin declares in its manifest."""

    name: str
    description: str


@dataclass(frozen=True)
class Permissions:
    """The full permission set a plugin declares. Empty = no capabilities."""

    filesystem: tuple[FilesystemPermission, ...] = ()
    network: tuple[str, ...] = ()
    shell: bool = False


@dataclass(frozen=True)
class PluginSignature:
    """A validated plugin signature (optional manifest field).

    ``algorithm`` is ``"hmac-sha256"`` in 4.1. ``files`` is the
    signed SHA-256 list of every plugin file (except
    ``plugin.json``); the signature value is the HMAC over the
    canonical manifest (without this field) plus that list — see
    :mod:`peter.plugins.signing`.
    """

    algorithm: str
    key_id: str
    value: str
    files: tuple[dict[str, str], ...] = ()


@dataclass(frozen=True)
class PluginManifest:
    """A validated plugin manifest."""

    name: str
    version: str
    api_version: int
    description: str
    author: str | None
    entry_point: str
    min_peter_version: str
    max_peter_version: str | None
    permissions: Permissions
    tools: tuple[ToolDeclaration, ...] = field(default_factory=tuple)
    signature: PluginSignature | None = None

    @property
    def is_signed(self) -> bool:
        return self.signature is not None

    @property
    def tool_names(self) -> set[str]:
        return {tool.name for tool in self.tools}


def _is_relative_inside(path_text: str) -> bool:
    """True when *path_text* is a relative path that stays inside its base."""
    path = Path(path_text)
    if path.is_absolute():
        return False
    return ".." not in path.parts


def validate_manifest(data: object, *, source: str = "plugin.json") -> PluginManifest:
    """Validate raw parsed JSON and return a :class:`PluginManifest`.

    Raises :class:`ManifestError` listing every problem found.
    """
    errors: list[str] = []

    if not isinstance(data, dict):
        raise ManifestError(f"{source}: manifest must be a JSON object", [f"{source}: manifest must be a JSON object"])

    unknown = sorted(set(data) - _TOP_LEVEL_FIELDS)
    if unknown:
        errors.append(f"Unknown field(s): {', '.join(unknown)}")
    for missing in sorted(_REQUIRED_FIELDS - set(data)):
        errors.append(f"Missing required field: {missing!r}")

    if errors:
        raise ManifestError(
            f"{source}: invalid manifest ({len(errors)} error(s)): " + "; ".join(errors),
            errors,
        )

    name = data["name"]
    if not isinstance(name, str) or not _NAME_RE.match(name):
        errors.append(
            "Field 'name' must be a lowercase identifier matching "
            "^[a-z][a-z0-9_-]{0,63}$ (e.g. 'hello-world')"
        )

    version = data["version"]
    if not isinstance(version, str):
        errors.append("Field 'version' must be a string")
    else:
        try:
            parse_version(version)
        except ManifestError as exc:
            errors.append(f"Field 'version': {exc}")

    api_version = data["api_version"]
    if not isinstance(api_version, int) or isinstance(api_version, bool):
        errors.append("Field 'api_version' must be an integer")
    elif api_version != SUPPORTED_API_VERSION:
        errors.append(
            f"Field 'api_version' is {api_version}; this Peter supports "
            f"plugin API version {SUPPORTED_API_VERSION} only"
        )

    description = data["description"]
    if not isinstance(description, str) or not description.strip():
        errors.append("Field 'description' must be a non-empty string")
    elif len(description) > MAX_DESCRIPTION_LENGTH:
        errors.append(
            f"Field 'description' is {len(description)} chars; "
            f"maximum is {MAX_DESCRIPTION_LENGTH}"
        )

    author = data.get("author")
    if author is not None and not isinstance(author, str):
        errors.append("Field 'author' must be a string when present")

    entry_point = data["entry_point"]
    if not isinstance(entry_point, str) or not entry_point:
        errors.append("Field 'entry_point' must be a non-empty string")
    elif not entry_point.endswith(".py"):
        errors.append("Field 'entry_point' must name a .py file")
    elif not _is_relative_inside(entry_point):
        errors.append(
            "Field 'entry_point' must be a relative path inside the "
            "plugin directory (no '..', no absolute path)"
        )

    min_peter_version = data.get("min_peter_version", "0.0.0")
    if not isinstance(min_peter_version, str):
        errors.append("Field 'min_peter_version' must be a string")
    else:
        try:
            parse_version(min_peter_version)
        except ManifestError as exc:
            errors.append(f"Field 'min_peter_version': {exc}")

    max_peter_version = data.get("max_peter_version")
    if max_peter_version is not None:
        if not isinstance(max_peter_version, str):
            errors.append("Field 'max_peter_version' must be a string")
        else:
            try:
                parse_version(max_peter_version)
            except ManifestError as exc:
                errors.append(f"Field 'max_peter_version': {exc}")

    if (
        isinstance(min_peter_version, str)
        and isinstance(max_peter_version, str)
        and _VERSION_RE.match(min_peter_version)
        and _VERSION_RE.match(max_peter_version)
        and compare_versions(min_peter_version, max_peter_version) > 0
    ):
        errors.append(
            "Field 'min_peter_version' must not be newer than 'max_peter_version'"
        )

    permissions_raw = data["permissions"]
    permissions: Permissions | None = None
    if not isinstance(permissions_raw, dict):
        errors.append("Field 'permissions' must be an object")
    else:
        unknown_perms = sorted(set(permissions_raw) - _PERMISSION_FIELDS)
        if unknown_perms:
            errors.append(f"Unknown permission(s): {', '.join(unknown_perms)}")
        fs_entries: list[FilesystemPermission] = []
        fs_raw = permissions_raw.get("filesystem", [])
        if not isinstance(fs_raw, list):
            errors.append("Field 'permissions.filesystem' must be a list")
        else:
            seen_fs_paths: set[str] = set()
            for index, entry in enumerate(fs_raw):
                where = f"permissions.filesystem[{index}]"
                if not isinstance(entry, dict):
                    errors.append(f"{where} must be an object")
                    continue
                unknown_entry = sorted(set(entry) - _FILESYSTEM_ENTRY_FIELDS)
                if unknown_entry:
                    errors.append(f"{where}: unknown field(s): {', '.join(unknown_entry)}")
                entry_path = entry.get("path")
                entry_access = entry.get("access")
                entry_ok = True
                if not isinstance(entry_path, str) or not entry_path:
                    errors.append(f"{where}.path must be a non-empty string")
                    entry_ok = False
                elif entry_path in (".", "./"):
                    errors.append(
                        f"{where}.path {entry_path!r} is the whole plugin "
                        "directory — declare the specific subdirectory "
                        "instead (e.g. 'data')"
                    )
                    entry_ok = False
                elif not _is_relative_inside(entry_path):
                    errors.append(
                        f"{where}.path {entry_path!r} must stay inside the "
                        "plugin directory (relative path, no '..')"
                    )
                    entry_ok = False
                elif entry_path in seen_fs_paths:
                    errors.append(
                        f"{where}.path {entry_path!r} is declared more than once"
                    )
                    entry_ok = False
                else:
                    seen_fs_paths.add(entry_path)
                if entry_access not in ("read", "write"):
                    errors.append(f"{where}.access must be 'read' or 'write'")
                    entry_ok = False
                if entry_ok:
                    fs_entries.append(
                        FilesystemPermission(
                            path=str(entry_path), access=str(entry_access)
                        )
                    )
        network_raw = permissions_raw.get("network", [])
        network_hosts: list[str] = []
        if not isinstance(network_raw, list):
            errors.append("Field 'permissions.network' must be a list")
        else:
            seen_hosts: set[str] = set()
            for index, host in enumerate(network_raw):
                where = f"permissions.network[{index}]"
                if not isinstance(host, str) or not _HOST_RE.match(host):
                    errors.append(
                        f"{where} {host!r} is not a valid hostname "
                        "(exact host or '*.domain' wildcard)"
                    )
                elif host.lower() in seen_hosts:
                    errors.append(f"{where} {host!r} is declared more than once")
                elif host.startswith("*.") and "." not in host[2:]:
                    errors.append(
                        f"{where} {host!r} is too broad — a wildcard must "
                        "name a domain such as '*.example.org', not a "
                        "whole top-level domain"
                    )
                else:
                    seen_hosts.add(host.lower())
                    network_hosts.append(host.lower())
        shell_raw = permissions_raw.get("shell", False)
        if not isinstance(shell_raw, bool):
            errors.append("Field 'permissions.shell' must be a boolean")
        if not errors:
            permissions = Permissions(
                filesystem=tuple(fs_entries),
                network=tuple(network_hosts),
                shell=bool(shell_raw),  # nosec B604 -- no subprocess here: this only stores the plugin's declared shell permission flag
            )

    tools_raw = data["tools"]
    tools: list[ToolDeclaration] = []
    if not isinstance(tools_raw, list) or not tools_raw:
        errors.append("Field 'tools' must be a non-empty list")
    else:
        seen: set[str] = set()
        for index, tool in enumerate(tools_raw):
            where = f"tools[{index}]"
            if not isinstance(tool, dict):
                errors.append(f"{where} must be an object")
                continue
            unknown_tool = sorted(set(tool) - _TOOL_FIELDS)
            if unknown_tool:
                errors.append(f"{where}: unknown field(s): {', '.join(unknown_tool)}")
            tool_name = tool.get("name")
            tool_desc = tool.get("description")
            if not isinstance(tool_name, str) or not _IDENTIFIER_RE.match(tool_name):
                errors.append(f"{where}.name must be a valid Python identifier")
            elif tool_name in seen:
                errors.append(f"{where}.name {tool_name!r} is declared more than once")
            else:
                seen.add(tool_name)
            if not isinstance(tool_desc, str) or not tool_desc.strip():
                errors.append(f"{where}.description must be a non-empty string")
            if (
                isinstance(tool_name, str)
                and _IDENTIFIER_RE.match(tool_name)
                and isinstance(tool_desc, str)
                and tool_desc.strip()
            ):
                tools.append(ToolDeclaration(name=tool_name, description=tool_desc))

    signature_raw = data.get("signature")
    signature: PluginSignature | None = None
    if signature_raw is not None:
        where = "signature"
        if not isinstance(signature_raw, dict):
            errors.append(f"Field '{where}' must be an object")
        else:
            unknown_sig = sorted(set(signature_raw) - _SIGNATURE_FIELDS)
            if unknown_sig:
                errors.append(f"{where}: unknown field(s): {', '.join(unknown_sig)}")
            sig_algorithm = signature_raw.get("algorithm")
            sig_key_id = signature_raw.get("key_id")
            sig_value = signature_raw.get("value")
            sig_files = signature_raw.get("files")
            if sig_algorithm != _SIGNATURE_ALGORITHM:
                errors.append(
                    f"{where}.algorithm must be {_SIGNATURE_ALGORITHM!r}"
                )
            if not isinstance(sig_key_id, str) or not _KEY_ID_RE.match(sig_key_id):
                errors.append(
                    f"{where}.key_id must be a non-empty key identifier "
                    "(letters, digits, '.', '_' or '-', up to 128 chars)"
                )
            if not isinstance(sig_value, str) or not _HEX64_RE.match(sig_value):
                errors.append(
                    f"{where}.value must be 64 lowercase hex characters "
                    "(HMAC-SHA256)"
                )
            sig_file_entries: list[dict[str, str]] = []
            if not isinstance(sig_files, list):
                errors.append(f"{where}.files must be a list")
            else:
                for index, entry in enumerate(sig_files):
                    entry_where = f"{where}.files[{index}]"
                    if not isinstance(entry, dict):
                        errors.append(f"{entry_where} must be an object")
                        continue
                    unknown_file = sorted(set(entry) - _SIGNATURE_FILE_FIELDS)
                    if unknown_file:
                        errors.append(
                            f"{entry_where}: unknown field(s): {', '.join(unknown_file)}"
                        )
                    entry_path = entry.get("path")
                    entry_hash = entry.get("sha256")
                    if not isinstance(entry_path, str) or not entry_path:
                        errors.append(f"{entry_where}.path must be a non-empty string")
                    elif not _is_relative_inside(entry_path):
                        errors.append(
                            f"{entry_where}.path must stay inside the plugin directory"
                        )
                    if not isinstance(entry_hash, str) or not _HEX64_RE.match(entry_hash):
                        errors.append(
                            f"{entry_where}.sha256 must be 64 lowercase hex characters"
                        )
                    if (
                        isinstance(entry_path, str)
                        and entry_path
                        and _is_relative_inside(entry_path)
                        and isinstance(entry_hash, str)
                        and _HEX64_RE.match(entry_hash)
                    ):
                        sig_file_entries.append({"path": entry_path, "sha256": entry_hash})
            if not errors:
                signature = PluginSignature(
                    algorithm=str(sig_algorithm),
                    key_id=str(sig_key_id),
                    value=str(sig_value),
                    files=tuple(sig_file_entries),
                )

    if errors:
        raise ManifestError(
            f"{source}: invalid manifest ({len(errors)} error(s)): " + "; ".join(errors),
            errors,
        )

    assert permissions is not None  # Guaranteed when errors is empty.
    return PluginManifest(
        name=str(name),
        version=str(version),
        api_version=int(api_version),
        description=str(description),
        author=author if isinstance(author, str) else None,
        entry_point=str(entry_point),
        min_peter_version=str(min_peter_version),
        max_peter_version=max_peter_version if isinstance(max_peter_version, str) else None,
        permissions=permissions,
        tools=tuple(tools),
        signature=signature,
    )


def load_manifest(plugin_dir: str | Path) -> PluginManifest:
    """Load and validate ``plugin.json`` from *plugin_dir*.

    Raises :class:`ManifestError` when the file is missing, is not valid
    JSON, or fails validation.
    """
    plugin_dir = Path(plugin_dir)
    manifest_path = plugin_dir / "plugin.json"
    if not manifest_path.is_file():
        raise ManifestError(
            f"{manifest_path}: manifest not found — a plugin directory "
            "must contain plugin.json"
        )
    try:
        raw = manifest_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ManifestError(f"{manifest_path}: cannot read manifest: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ManifestError(
            f"{manifest_path}: invalid JSON: {exc}", [f"invalid JSON: {exc}"]
        ) from exc
    return validate_manifest(data, source=str(manifest_path))

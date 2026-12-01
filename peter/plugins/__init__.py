"""Peter plugin system (PETER 4.0, Phase 7 prep — 1G.1/AD.4/AD.5).

A plugin is a directory with a ``plugin.json`` manifest and a Python
entry point. It declares its tools and its permissions in the manifest;
the sandbox enforces exactly those permissions, and the loader only
ever exposes the declared tools.

Public surface::

    from peter.plugins import PluginLoader, PluginManifest, validate_manifest
    from peter.plugins.sandbox import PluginSandbox, PermissionDeniedError
    from peter.plugins.testing import PluginTestHarness
"""

from .loader import (
    DEFAULT_PLUGINS_DIR,
    LoadedPlugin,
    PluginInstallError,
    PluginLoadError,
    PluginLoader,
    install_plugin,
    load_plugin,
    manifest_template,
    remove_plugin,
    scaffold_plugin,
)
from .state import enabled_plugins, forget, is_enabled, set_enabled
from .manifest import (
    SUPPORTED_API_VERSION,
    FilesystemPermission,
    ManifestError,
    Permissions,
    PluginManifest,
    ToolDeclaration,
    compare_versions,
    load_manifest,
    parse_version,
    validate_manifest,
)
from .sandbox import (
    DenialLog,
    DenialRecord,
    PermissionDeniedError,
    PluginAPI,
    PluginSandbox,
    SandboxViolationError,
    scan_source,
)

__all__ = [
    "DEFAULT_PLUGINS_DIR",
    "SUPPORTED_API_VERSION",
    "DenialLog",
    "DenialRecord",
    "FilesystemPermission",
    "LoadedPlugin",
    "ManifestError",
    "Permissions",
    "PluginAPI",
    "PluginInstallError",
    "PluginLoadError",
    "PluginLoader",
    "PluginManifest",
    "PluginSandbox",
    "SandboxViolationError",
    "PermissionDeniedError",
    "ToolDeclaration",
    "compare_versions",
    "enabled_plugins",
    "forget",
    "install_plugin",
    "is_enabled",
    "load_manifest",
    "load_plugin",
    "manifest_template",
    "parse_version",
    "remove_plugin",
    "scan_source",
    "scaffold_plugin",
    "set_enabled",
    "validate_manifest",
]

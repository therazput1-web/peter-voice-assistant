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
from .runner import (
    IsolatedRunError,
    IsolatedRunTimeout,
    run_tool_isolated,
)
from .signing import (
    STATUS_TAMPERED,
    STATUS_UNSIGNED,
    STATUS_UNVERIFIABLE,
    STATUS_UNKNOWN_KEY,
    STATUS_VERIFIED,
    SignatureVerification,
    SigningError,
    generate_key,
    generate_key_hex,
    load_keyring,
    save_keyring,
    sign_plugin,
    verify_plugin,
    verify_plugin_zip,
)
from .state import enabled_plugins, forget, is_enabled, set_enabled
from .manifest import (
    ALLOWED_PERMISSION_KEYS,
    SUPPORTED_API_VERSION,
    FilesystemPermission,
    ManifestError,
    Permissions,
    PluginManifest,
    PluginSignature,
    ToolDeclaration,
    compare_versions,
    load_manifest,
    parse_version,
    validate_manifest,
)
from .marketplace import dangerous_permissions
from .sandbox import (
    DenialLog,
    DenialRecord,
    PermissionDeniedError,
    PluginAPI,
    PluginSandbox,
    SandboxViolationError,
    scan_plugin_directory,
    scan_plugin_zip,
    scan_source,
)

__all__ = [
    "ALLOWED_PERMISSION_KEYS",
    "DEFAULT_PLUGINS_DIR",
    "SUPPORTED_API_VERSION",
    "STATUS_TAMPERED",
    "STATUS_UNSIGNED",
    "STATUS_UNKNOWN_KEY",
    "STATUS_UNVERIFIABLE",
    "STATUS_VERIFIED",
    "DenialLog",
    "DenialRecord",
    "FilesystemPermission",
    "IsolatedRunError",
    "IsolatedRunTimeout",
    "LoadedPlugin",
    "ManifestError",
    "Permissions",
    "PluginAPI",
    "PluginInstallError",
    "PluginLoadError",
    "PluginLoader",
    "PluginManifest",
    "PluginSandbox",
    "PluginSignature",
    "SandboxViolationError",
    "PermissionDeniedError",
    "SignatureVerification",
    "SigningError",
    "ToolDeclaration",
    "compare_versions",
    "dangerous_permissions",
    "enabled_plugins",
    "forget",
    "generate_key",
    "generate_key_hex",
    "install_plugin",
    "is_enabled",
    "load_keyring",
    "load_manifest",
    "load_plugin",
    "manifest_template",
    "parse_version",
    "remove_plugin",
    "run_tool_isolated",
    "save_keyring",
    "scan_plugin_directory",
    "scan_plugin_zip",
    "scan_source",
    "scaffold_plugin",
    "set_enabled",
    "sign_plugin",
    "validate_manifest",
    "verify_plugin",
    "verify_plugin_zip",
]

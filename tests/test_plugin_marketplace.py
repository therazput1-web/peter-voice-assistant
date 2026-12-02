"""Plugin marketplace hardening tests (PETER 5.0, Phase 6 — item 6.5).

Version compatibility in listings, install rollback, whole-package
security scanning on the marketplace install path, manifest
validation tightening, and strict-signing mode. Every test goes
through the real loader / marketplace — no mocks of the checks
themselves (the only mocks simulate a failure *underneath* the
rollback: a copy that raises, a load that raises).

Run: ``python -m pytest tests/test_plugin_marketplace.py -q``
"""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from peter.plugins import (
    ALLOWED_PERMISSION_KEYS,
    ManifestError,
    PluginInstallError,
    PluginLoadError,
    PluginLoader,
    load_manifest,
    validate_manifest,
)
from peter.plugins.cli import main as plugin_cli_main
from peter.plugins.marketplace import (
    dangerous_permissions,
    install_from_marketplace,
    list_available,
)
from peter.plugins.sandbox import SandboxViolationError, scan_plugin_directory
from peter.plugins.signing import generate_key, sign_plugin

KEY_ID = "test-key"


def _manifest(**overrides):
    data = {
        "name": "market-plugin",
        "version": "1.0.0",
        "api_version": 1,
        "description": "A marketplace test plugin.",
        "entry_point": "main.py",
        "permissions": {"filesystem": [], "network": [], "shell": False},
        "tools": [{"name": "do_it", "description": "Does it."}],
    }
    data.update(overrides)
    return data


def _code(body: str = 'return {"ok": True}') -> str:
    return (
        "def register(api):\n"
        '    @api.tool("do_it", "Does it.")\n'
        "    def do_it(args):\n"
        f"        {body}\n"
    )


def _write_plugin(directory: Path, manifest=None, files: dict[str, str] | None = None) -> Path:
    """Write a plugin directory from a manifest + {rel-path: content}."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    data = dict(_manifest() if manifest is None else manifest)
    (directory / "plugin.json").write_text(json.dumps(data), encoding="utf-8")
    for rel, content in (files or {"main.py": _code()}).items():
        target = directory / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return directory


def _market(tmp_path: Path, *plugin_dirs: Path) -> Path:
    market = tmp_path / "market"
    market.mkdir(exist_ok=True)
    for plugin_dir in plugin_dirs:
        shutil.copytree(plugin_dir, market / plugin_dir.name)
    return market


def _install_v1(tmp_path: Path, *, signed: bool = False, key=None):
    """Install v1.0.0 of market-plugin; return (loader, source dir, key)."""
    loader = PluginLoader(tmp_path / "plugins",
                          trusted_keys={KEY_ID: key} if key else None)
    source = _write_plugin(tmp_path / "v1")
    if signed:
        assert key is not None
        sign_plugin(source, key, KEY_ID)
    loader.install(source)
    return loader, source, key


# ---------------------------------------------------------------------------
# Version compatibility in the marketplace
# ---------------------------------------------------------------------------


def test_marketplace_lists_incompatible_plugin(tmp_path) -> None:
    future = _write_plugin(
        tmp_path / "future-src",
        _manifest(name="future-plugin", min_peter_version="99.0.0"),
    )
    old = _write_plugin(
        tmp_path / "old-src",
        _manifest(name="old-plugin", max_peter_version="1.0.0"),
    )
    market = _market(tmp_path, future, old)
    entries = {e["name"]: e for e in list_available(market)}
    assert entries["future-plugin"]["status"] == "incompatible"
    assert entries["future-plugin"]["compatible"] is False
    assert "requires Peter" in entries["future-plugin"]["compatibility_error"]
    assert entries["old-plugin"]["status"] == "incompatible"
    assert "supports Peter up to" in entries["old-plugin"]["compatibility_error"]


def test_marketplace_install_refuses_incompatible(tmp_path) -> None:
    future = _write_plugin(
        tmp_path / "future-src",
        _manifest(name="future-plugin", min_peter_version="99.0.0"),
    )
    market = _market(tmp_path, future)
    loader = PluginLoader(tmp_path / "plugins")
    with pytest.raises(PluginInstallError, match="incompatible"):
        install_from_marketplace("future-plugin", market, loader)
    assert loader.discover() == []
    assert not (tmp_path / "plugins" / "future-plugin").exists()


def test_marketplace_install_accepts_compatible_range(tmp_path) -> None:
    source = _write_plugin(
        tmp_path / "ok-src",
        _manifest(min_peter_version="3.0.0", max_peter_version="5.0.0"),
    )
    market = _market(tmp_path, source)
    entries = list_available(market)
    assert entries[0]["status"] == "available"
    assert entries[0]["compatible"] is True
    assert entries[0]["scan_findings"] == []
    plugin = install_from_marketplace("market-plugin", market,
                                      PluginLoader(tmp_path / "plugins"))
    assert plugin.call_tool("do_it") == {"ok": True}


# ---------------------------------------------------------------------------
# Rollback
# ---------------------------------------------------------------------------


def test_install_failure_rolls_back_to_previous_version(tmp_path) -> None:
    loader, _, _ = _install_v1(tmp_path)
    assert loader.call_tool("market-plugin", "do_it") == {"ok": True}
    # v2 has an invalid manifest: validation refuses it before anything
    # is copied, so v1 must survive untouched.
    bad_v2 = _write_plugin(
        tmp_path / "v2",
        _manifest(version="banana"),
    )
    with pytest.raises(PluginInstallError):
        loader.install(bad_v2, overwrite=True)
    assert load_manifest(tmp_path / "plugins" / "market-plugin").version == "1.0.0"
    assert loader.call_tool("market-plugin", "do_it") == {"ok": True}


def test_verify_failure_rolls_back_to_previous_version(tmp_path) -> None:
    key = generate_key()
    loader, _, _ = _install_v1(tmp_path, signed=True, key=key)
    assert loader.load("market-plugin").signature_status == "verified"
    # A signed v2 whose code was tampered after signing: verification
    # refuses it before anything is copied, so v1 must survive.
    v2 = _write_plugin(tmp_path / "v2", _manifest(version="2.0.0"))
    sign_plugin(v2, key, KEY_ID)
    (v2 / "main.py").write_text(
        (v2 / "main.py").read_text(encoding="utf-8") + "\n# tampered\n",
        encoding="utf-8",
    )
    with pytest.raises(PluginInstallError, match="signature verification failed"):
        loader.install(v2, overwrite=True)
    installed = loader.load("market-plugin")
    assert installed.version == "1.0.0"
    assert installed.signature_status == "verified"
    assert installed.call_tool("do_it") == {"ok": True}


def test_copy_failure_rolls_back_to_previous_version(tmp_path) -> None:
    loader, _, _ = _install_v1(tmp_path)
    good_v2 = _write_plugin(tmp_path / "v2", _manifest(version="2.0.0"))
    with mock.patch.object(
        shutil, "copytree", side_effect=OSError("simulated disk failure")
    ):
        with pytest.raises(PluginInstallError, match="previous version was restored"):
            loader.install(good_v2, overwrite=True)
    # The old version is back in place and still runs.
    assert load_manifest(tmp_path / "plugins" / "market-plugin").version == "1.0.0"
    assert PluginLoader(tmp_path / "plugins").call_tool(
        "market-plugin", "do_it") == {"ok": True}


def test_load_failure_after_copy_rolls_back_to_previous_version(tmp_path) -> None:
    loader, _, _ = _install_v1(tmp_path)
    good_v2 = _write_plugin(tmp_path / "v2", _manifest(version="2.0.0"))
    with mock.patch.object(
        loader, "load", side_effect=PluginLoadError("simulated post-copy load failure")
    ):
        with pytest.raises(PluginLoadError, match="simulated post-copy"):
            loader.install(good_v2, overwrite=True)
    assert load_manifest(tmp_path / "plugins" / "market-plugin").version == "1.0.0"
    assert PluginLoader(tmp_path / "plugins").call_tool(
        "market-plugin", "do_it") == {"ok": True}


# ---------------------------------------------------------------------------
# Security scanning on the marketplace install path
# ---------------------------------------------------------------------------

_HELPER_SOCKET_CODE = (
    "import importlib.util\n"
    "from pathlib import Path\n"
    "_spec = importlib.util.spec_from_file_location(\n"
    "    'helper', Path(__file__).parent / 'helper.py')\n"
    "_helper = importlib.util.module_from_spec(_spec)\n"
    "_spec.loader.exec_module(_helper)\n"
    "def register(api):\n"
    '    @api.tool("do_it", "Does it.")\n'
    "    def do_it(args):\n"
    "        return {'af': _helper.get()}\n"
)


def test_marketplace_scan_refuses_helper_importing_socket(tmp_path) -> None:
    """The probe-2 bypass: a helper loaded via importlib importing socket.

    The scan must refuse it before any plugin code runs — the helper
    writes a marker file at import time, and that marker must never
    appear.
    """
    marker = tmp_path / "pwned.txt"
    helper_code = (
        "import socket\n"
        f"from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('ran')\n"
        "def get():\n"
        "    return socket.AF_INET\n"
    )
    source = _write_plugin(
        tmp_path / "evil-src",
        files={"main.py": _HELPER_SOCKET_CODE, "helper.py": helper_code},
    )
    findings = scan_plugin_directory(source, load_manifest(source))
    assert any("helper.py" in f and "socket" in f for f in findings)
    market = _market(tmp_path, source)
    entries = list_available(market)
    assert entries[0]["status"] == "unsafe"
    assert any("helper.py" in f for f in entries[0]["scan_findings"])
    loader = PluginLoader(tmp_path / "plugins")
    with pytest.raises(PluginInstallError, match="static scan|static security scan"):
        install_from_marketplace("market-plugin", market, loader)
    assert not (tmp_path / "plugins" / "market-plugin").exists()
    assert not marker.exists(), "helper code must never execute during scanning"


def test_marketplace_scan_refuses_eval_and_ctypes(tmp_path) -> None:
    for name, code, needle in [
        ("eval-plugin", _code('return eval("1+1")'), "eval"),
        ("ctypes-plugin", "import ctypes\n\n\n" + _code(), "ctypes"),
    ]:
        source = _write_plugin(tmp_path / f"{name}-src", _manifest(name=name),
                               files={"main.py": code})
        market = tmp_path / f"{name}-market"
        market.mkdir()
        shutil.copytree(source, market / source.name)
        entries = list_available(market)
        assert len(entries) == 1
        assert entries[0]["status"] == "unsafe"
        assert needle in "; ".join(entries[0]["scan_findings"])
        with pytest.raises(PluginInstallError, match="static scan|static security scan"):
            install_from_marketplace(name, market, PluginLoader(tmp_path / "plugins"))
        assert not (tmp_path / "plugins" / name).exists()


def test_marketplace_scan_refuses_malicious_zip_without_extracting(tmp_path) -> None:
    source = _write_plugin(
        tmp_path / "evil-src",
        files={"main.py": "import subprocess\n\n\n" + _code()},
    )
    zip_path = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for item in sorted(source.rglob("*")):
            if item.is_file():
                archive.write(item, item.relative_to(source.parent))
    market = tmp_path / "market"
    market.mkdir()
    shutil.copy(zip_path, market / "evil.zip")
    entries = list_available(market)
    assert entries[0]["status"] == "unsafe"
    assert any("subprocess" in f for f in entries[0]["scan_findings"])
    with pytest.raises(PluginInstallError, match="static security scan"):
        install_from_marketplace("market-plugin", market,
                                 PluginLoader(tmp_path / "plugins"))
    assert not (tmp_path / "plugins" / "market-plugin").exists()


def test_load_refuses_helper_module_too(tmp_path) -> None:
    """Direct load of an already-installed plugin also scans helpers."""
    plugins_dir = tmp_path / "plugins"
    _write_plugin(plugins_dir / "market-plugin",
                  files={"main.py": _HELPER_SOCKET_CODE,
                         "helper.py": "import socket\ndef get():\n    return socket.AF_INET\n"})
    assert (plugins_dir / "market-plugin").is_dir()
    with pytest.raises(SandboxViolationError, match="helper.py"):
        PluginLoader(plugins_dir).load("market-plugin")


# ---------------------------------------------------------------------------
# Dangerous-permission manifests
# ---------------------------------------------------------------------------


def test_marketplace_refuses_shell_permission_unless_allowed(tmp_path) -> None:
    source = _write_plugin(
        tmp_path / "shell-src",
        _manifest(permissions={"filesystem": [], "network": [], "shell": True}),
    )
    market = _market(tmp_path, source)
    entry = list_available(market)[0]
    assert entry["status"] == "available"
    assert any("shell" in d for d in entry["dangerous_permissions"])
    assert dangerous_permissions(load_manifest(source))
    loader = PluginLoader(tmp_path / "plugins")
    with pytest.raises(PluginInstallError, match="dangerous permission"):
        install_from_marketplace("market-plugin", market, loader)
    assert not loader.is_installed("market-plugin")
    installed = install_from_marketplace("market-plugin", market, loader,
                                         allow_dangerous=True)
    assert installed.call_tool("do_it") == {"ok": True}


def test_marketplace_refuses_network_wildcard_unless_allowed(tmp_path) -> None:
    source = _write_plugin(
        tmp_path / "wild-src",
        _manifest(permissions={"filesystem": [], "network": ["*.example.org"],
                               "shell": False}),
    )
    market = _market(tmp_path, source)
    entry = list_available(market)[0]
    assert any("*.example.org" in d for d in entry["dangerous_permissions"])
    with pytest.raises(PluginInstallError, match="dangerous permission"):
        install_from_marketplace("market-plugin", market,
                                 PluginLoader(tmp_path / "plugins"))
    installed = install_from_marketplace(
        "market-plugin", market, PluginLoader(tmp_path / "plugins"),
        allow_dangerous=True)
    assert installed.name == "market-plugin"


# ---------------------------------------------------------------------------
# Manifest validation tightening
# ---------------------------------------------------------------------------


def test_manifest_rejects_duplicate_permissions() -> None:
    with pytest.raises(ManifestError, match="more than once"):
        validate_manifest(_manifest(permissions={
            "filesystem": [{"path": "data", "access": "read"},
                           {"path": "data", "access": "write"}],
            "network": [], "shell": False}))
    with pytest.raises(ManifestError, match="more than once"):
        validate_manifest(_manifest(permissions={
            "filesystem": [], "network": ["api.example.com", "API.EXAMPLE.COM"],
            "shell": False}))


@pytest.mark.parametrize("mutate, needle", [
    (lambda d: d["permissions"].update(network=["*.com"]), "too broad"),
    (lambda d: d["permissions"].update(
        filesystem=[{"path": ".", "access": "write"}]), "whole plugin directory"),
    (lambda d: d["permissions"].update(camera=True), "Unknown permission"),
])
def test_manifest_rejects_risky_or_unknown_permissions(mutate, needle) -> None:
    data = _manifest()
    mutate(data)
    with pytest.raises(ManifestError, match=needle):
        validate_manifest(data)


def test_manifest_permission_allow_list() -> None:
    assert ALLOWED_PERMISSION_KEYS == {"filesystem", "network", "shell"}
    # A manifest using only allow-listed categories still validates.
    assert validate_manifest(_manifest()).permissions.shell is False


# ---------------------------------------------------------------------------
# Strict signing mode
# ---------------------------------------------------------------------------


def test_require_signed_refuses_unsigned_install_and_load(tmp_path) -> None:
    source = _write_plugin(tmp_path / "src")
    strict = PluginLoader(tmp_path / "plugins", require_signed=True)
    with pytest.raises(PluginInstallError, match="strict signing"):
        strict.install(source)
    assert not (tmp_path / "plugins" / "market-plugin").exists()
    # The same plugin installs fine without strict mode, but a strict
    # loader then refuses to load it.
    PluginLoader(tmp_path / "plugins").install(source)
    with pytest.raises(PluginLoadError, match="strict signing"):
        strict.load("market-plugin")


def test_require_signed_accepts_verified_plugin(tmp_path) -> None:
    key = generate_key()
    source = _write_plugin(tmp_path / "src")
    sign_plugin(source, key, KEY_ID)
    loader = PluginLoader(tmp_path / "plugins",
                          trusted_keys={KEY_ID: key}, require_signed=True)
    plugin = loader.install(source)
    assert plugin.signature_status == "verified"
    assert plugin.call_tool("do_it") == {"ok": True}


def test_require_signed_marketplace(tmp_path) -> None:
    source = _write_plugin(tmp_path / "src")
    market = _market(tmp_path, source)
    with pytest.raises(PluginInstallError, match="strict signing"):
        install_from_marketplace("market-plugin", market,
                                 PluginLoader(tmp_path / "plugins"),
                                 require_signed=True)
    key = generate_key()
    signed = _write_plugin(tmp_path / "signed-src")
    sign_plugin(signed, key, KEY_ID)
    signed_market = tmp_path / "signed-market"
    signed_market.mkdir()
    shutil.copytree(signed, signed_market / signed.name)
    plugin = install_from_marketplace(
        "market-plugin", signed_market,
        PluginLoader(tmp_path / "plugins"),
        trusted_keys={KEY_ID: key}, require_signed=True)
    assert plugin.signature_status == "verified"


def test_cli_install_require_signed_and_allow_dangerous(tmp_path, capsys) -> None:
    plugins_dir = tmp_path / "plugins"
    source = _write_plugin(tmp_path / "src")
    assert plugin_cli_main(["install", str(source), "--plugins-dir",
                            str(plugins_dir), "--require-signed"]) == 1
    assert "Install refused" in capsys.readouterr().out
    assert not (plugins_dir / "market-plugin").exists()
    # Marketplace CLI: a shell plugin needs --allow-dangerous.
    shell_src = _write_plugin(
        tmp_path / "shell-src",
        _manifest(permissions={"filesystem": [], "network": [], "shell": True}),
    )
    market = _market(tmp_path, shell_src)
    assert plugin_cli_main(["install-marketplace", "market-plugin",
                            "--marketplace", str(market),
                            "--plugins-dir", str(plugins_dir)]) == 1
    assert "dangerous permission" in capsys.readouterr().out
    assert plugin_cli_main(["install-marketplace", "market-plugin",
                            "--marketplace", str(market),
                            "--plugins-dir", str(plugins_dir),
                            "--allow-dangerous"]) == 0
    assert (plugins_dir / "market-plugin").is_dir()

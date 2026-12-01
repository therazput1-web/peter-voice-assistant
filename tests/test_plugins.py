"""Plugin system tests (PETER 4.0, Phase 7 prep — 1G.1/AD.4/AD.5/3F.44).

Run: ``python -m pytest tests/test_plugins.py -q``

No microphone, speaker or real internet is needed: network tests use
either a local HTTP server on 127.0.0.1 or a stubbed ``urlopen``.
Every test loads plugins through the real loader and the real sandbox
— a passing test means the enforcement actually ran, not that a mock
said it would.
"""

from __future__ import annotations

import http.server
import json
import sys
import threading
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from peter import __version__ as PETER_VERSION
from peter.plugins import (
    ManifestError,
    PluginInstallError,
    PluginLoadError,
    PluginLoader,
    load_manifest,
    scaffold_plugin,
    validate_manifest,
)
from peter.plugins.sandbox import (
    PermissionDeniedError,
    SandboxViolationError,
)
from peter.plugins.testing import PluginTestHarness


def _manifest(**overrides):
    """A minimal valid manifest, overridden per test."""
    data = {
        "name": "test-plugin",
        "version": "1.0.0",
        "api_version": 1,
        "description": "A test plugin.",
        "entry_point": "main.py",
        "permissions": {"filesystem": [], "network": [], "shell": False},
        "tools": [{"name": "do_it", "description": "Does it."}],
    }
    data.update(overrides)
    return data


def _tool_code(body: str) -> str:
    return (
        "def register(api):\n"
        '    @api.tool("do_it", "Does it.")\n'
        "    def do_it(args):\n"
        f"        {body}\n"
    )


# ---------------------------------------------------------------------------
# Manifest validation
# ---------------------------------------------------------------------------


def test_valid_manifest_loads() -> None:
    manifest = validate_manifest(_manifest())
    assert manifest.name == "test-plugin"
    assert manifest.version == "1.0.0"
    assert manifest.api_version == 1
    assert manifest.tool_names == {"do_it"}
    assert manifest.permissions.shell is False
    assert manifest.permissions.network == ()
    assert manifest.permissions.filesystem == ()


def test_valid_manifest_defaults() -> None:
    data = _manifest()
    data.pop("min_peter_version", None)
    manifest = validate_manifest(data)
    assert manifest.min_peter_version == "0.0.0"
    assert manifest.max_peter_version is None


@pytest.mark.parametrize(
    "mutate, reason",
    [
        (lambda d: d.update(name="Bad Name!"), "bad plugin name"),
        (lambda d: d.update(name="1abc"), "name starting with a digit"),
        (lambda d: d.update(version="1.0"), "non-semver version"),
        (lambda d: d.update(version="v1.0.0"), "'v'-prefixed version"),
        (lambda d: d.update(version="1.0.0-beta"), "pre-release version"),
        (lambda d: d.update(api_version=2), "unsupported api_version"),
        (lambda d: d.update(api_version="1"), "non-integer api_version"),
        (lambda d: d.update(description=""), "empty description"),
        (lambda d: d.update(description="x" * 501), "over-long description"),
        (lambda d: d.update(entry_point="../escape.py"), "entry point traversal"),
        (lambda d: d.update(entry_point="/etc/passwd"), "absolute entry point"),
        (lambda d: d.update(entry_point="main.txt"), "non-.py entry point"),
        (lambda d: d.update(tools=[]), "no tools declared"),
        (
            lambda d: d.update(
                tools=[
                    {"name": "do_it", "description": "One."},
                    {"name": "do_it", "description": "Two."},
                ]
            ),
            "duplicate tool name",
        ),
        (
            lambda d: d.update(tools=[{"name": "not an identifier", "description": "x"}]),
            "invalid tool name",
        ),
        (lambda d: d.update(surprise_field=True), "unknown top-level field"),
        (
            lambda d: d["permissions"].update(netwrok=["example.com"]),
            "misspelled permission key",
        ),
        (
            lambda d: d["permissions"].update(network=["not a host!!"]),
            "invalid network host",
        ),
        (
            lambda d: d["permissions"].update(filesystem=[{"path": "../x", "access": "read"}]),
            "filesystem path escaping the plugin dir",
        ),
        (
            lambda d: d["permissions"].update(filesystem=[{"path": "data", "access": "delete"}]),
            "invalid filesystem access mode",
        ),
        (lambda d: d["permissions"].update(shell="yes"), "non-boolean shell"),
        (lambda d: d.pop("tools"), "missing required field"),
        (
            lambda d: d.update(min_peter_version="2.0.0", max_peter_version="1.0.0"),
            "min newer than max",
        ),
    ],
)
def test_invalid_manifest_rejected(mutate, reason) -> None:
    data = _manifest()
    mutate(data)
    with pytest.raises(ManifestError, match=""):
        validate_manifest(data)


def test_load_manifest_missing_file(tmp_path) -> None:
    with pytest.raises(ManifestError, match="manifest not found"):
        load_manifest(tmp_path)


def test_load_manifest_bad_json(tmp_path) -> None:
    (tmp_path / "plugin.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ManifestError, match="invalid JSON"):
        load_manifest(tmp_path)


# ---------------------------------------------------------------------------
# Loading: the bundled sample plugin
# ---------------------------------------------------------------------------


def test_sample_plugin_loads_and_runs(tmp_path) -> None:
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_example("hello-world")
        assert plugin.name == "hello-world"
        assert plugin.version == "1.0.0"
        result = harness.run_tool(plugin, "greet", {"name": "Alex"})
        assert result == {"message": "Hello, Alex!", "greeting_number": 1}
        result = harness.run_tool(plugin, "greet", {"name": "Alex"})
        assert result["greeting_number"] == 2
        assert harness.run_tool(plugin, "greeting_count") == {"greeting_count": 2}
        # The counter really landed inside the plugin's own data dir.
        count_file = harness.plugins_dir / "hello-world" / "data" / "count.txt"
        assert count_file.read_text(encoding="utf-8") == "2"


def test_sample_plugin_manifest_on_disk() -> None:
    manifest = load_manifest(
        Path(__file__).resolve().parent.parent
        / "peter"
        / "plugins"
        / "examples"
        / "hello-world"
    )
    assert manifest.name == "hello-world"
    assert manifest.permissions.filesystem[0].path == "data"
    assert manifest.permissions.network == ()
    assert manifest.permissions.shell is False


# ---------------------------------------------------------------------------
# Sandbox: filesystem
# ---------------------------------------------------------------------------


def test_undeclared_filesystem_access_refused(tmp_path) -> None:
    """A plugin with no filesystem permission cannot read anything."""
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            _manifest(),
            _tool_code('return api.read_text("data/secret.txt")'),
        )
        err = harness.assert_denied(lambda: harness.run_tool(plugin, "do_it"))
        assert "filesystem" in err.action
        assert len(harness.denials) == 1
        assert harness.denials[0]["action"] == "filesystem read"


def test_filesystem_path_outside_declared_scope_refused(tmp_path) -> None:
    """A declared scope is a boundary, not a suggestion: '..' is refused."""
    manifest = _manifest(
        permissions={"filesystem": [{"path": "data", "access": "write"}], "network": [], "shell": False}
    )
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            manifest,
            _tool_code('return api.read_text("../plugin.json")'),
        )
        with pytest.raises(PermissionDeniedError, match="outside every declared"):
            harness.run_tool(plugin, "do_it")
        # An absolute path outside the plugin dir is refused too.
        plugin2 = harness.load_plugin_from_source(
            "test-plugin-abs",
            _manifest(
                name="test-plugin-abs",
                permissions={
                    "filesystem": [{"path": "data", "access": "write"}],
                    "network": [],
                    "shell": False,
                },
            ),
            _tool_code('return api.read_text("/etc/hostname")'),
        )
        with pytest.raises(PermissionDeniedError):
            harness.run_tool(plugin2, "do_it")


def test_declared_filesystem_write_and_read_work(tmp_path) -> None:
    manifest = _manifest(
        permissions={"filesystem": [{"path": "data", "access": "write"}], "network": [], "shell": False}
    )
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            manifest,
            _tool_code(
                'api.write_text("data/note.txt", "hello")\n'
                '        return {"back": api.read_text("data/note.txt")}'
            ),
        )
        assert harness.run_tool(plugin, "do_it") == {"back": "hello"}


def test_read_only_scope_refuses_writes(tmp_path) -> None:
    manifest = _manifest(
        permissions={"filesystem": [{"path": "data", "access": "read"}], "network": [], "shell": False}
    )
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            manifest,
            _tool_code('return api.write_text("data/note.txt", "x")'),
        )
        with pytest.raises(PermissionDeniedError, match="read-only"):
            harness.run_tool(plugin, "do_it")


# ---------------------------------------------------------------------------
# Sandbox: network
# ---------------------------------------------------------------------------


def test_undeclared_network_refused_without_any_traffic(tmp_path) -> None:
    """The host check runs before any socket is opened."""
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            _manifest(),
            _tool_code('return api.fetch("https://api.example.com/data")'),
        )
        with mock.patch("urllib.request.urlopen") as fake_open:
            err = harness.assert_denied(lambda: harness.run_tool(plugin, "do_it"))
            fake_open.assert_not_called()
        assert err.action == "network"
        assert "api.example.com" in err.target


def test_declared_network_fetch_works_against_local_server(tmp_path) -> None:
    """A declared host really fetches: local HTTP server, real socket."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"hello from the test server")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        manifest = _manifest(
            permissions={"filesystem": [], "network": ["127.0.0.1"], "shell": False}
        )
        with PluginTestHarness(tmp_path) as harness:
            plugin = harness.load_plugin_from_source(
                "test-plugin",
                manifest,
                _tool_code(f'return {{"body": api.fetch("http://127.0.0.1:{port}/").decode()}}'),
            )
            assert harness.run_tool(plugin, "do_it") == {"body": "hello from the test server"}
    finally:
        server.shutdown()
        server.server_close()


def test_declared_network_fetch_with_stubbed_urlopen(tmp_path) -> None:
    manifest = _manifest(
        permissions={"filesystem": [], "network": ["api.example.com"], "shell": False}
    )
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            manifest,
            _tool_code('return {"body": api.fetch("https://api.example.com/v1").decode()}'),
        )
        with harness.stub_urlopen({"https://api.example.com/v1": b"stubbed"}):
            assert harness.run_tool(plugin, "do_it") == {"body": "stubbed"}


def test_wildcard_network_allowlist(tmp_path) -> None:
    manifest = _manifest(
        permissions={"filesystem": [], "network": ["*.example.org"], "shell": False}
    )
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            manifest,
            _tool_code('return {"ok": api.fetch("https://api.example.org/x").decode()}'),
        )
        with harness.stub_urlopen({"https://api.example.org/x": b"wild"}):
            assert harness.run_tool(plugin, "do_it") == {"ok": "wild"}
        # The bare domain itself is NOT covered by *.example.org.
        with pytest.raises(PermissionDeniedError):
            plugin.api.fetch("https://example.org/x")


# ---------------------------------------------------------------------------
# Sandbox: shell
# ---------------------------------------------------------------------------


def test_shell_refused_without_permission(tmp_path) -> None:
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            _manifest(),
            _tool_code('return api.run_command(["echo", "hi"])'),
        )
        err = harness.assert_denied(lambda: harness.run_tool(plugin, "do_it"))
        assert err.action == "shell"


def test_shell_allowed_with_permission(tmp_path) -> None:
    manifest = _manifest(
        permissions={"filesystem": [], "network": [], "shell": True}
    )
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin",
            manifest,
            "import sys\n\n\n"
            + _tool_code(
                'result = api.run_command([sys.executable, "-c", "print(40 + 2)"])\n'
                '        return {"out": result.stdout.strip(), "rc": result.returncode}'
            ),
        )
        # The tool needs sys; import it inside the plugin code (not scanned).
        assert harness.run_tool(plugin, "do_it") == {"out": "42", "rc": 0}


# ---------------------------------------------------------------------------
# Static scan
# ---------------------------------------------------------------------------


def test_static_scan_rejects_direct_socket_import(tmp_path) -> None:
    code = (
        "import socket\n\n\n"
        "def register(api):\n"
        '    @api.tool("do_it", "Does it.")\n'
        "    def do_it(args):\n"
        "        return {}\n"
    )
    with PluginTestHarness(tmp_path) as harness:
        with pytest.raises(SandboxViolationError, match="network module"):
            harness.load_plugin_from_source("test-plugin", _manifest(), code)


def test_static_scan_rejects_direct_subprocess_import(tmp_path) -> None:
    code = (
        "import subprocess\n\n\n"
        "def register(api):\n"
        '    @api.tool("do_it", "Does it.")\n'
        "    def do_it(args):\n"
        "        return {}\n"
    )
    with PluginTestHarness(tmp_path) as harness:
        with pytest.raises(SandboxViolationError, match="shell module"):
            harness.load_plugin_from_source("test-plugin", _manifest(), code)


def test_static_scan_rejects_bare_open_without_filesystem_permission(tmp_path) -> None:
    code = _tool_code('return open("/etc/hostname").read()')
    with PluginTestHarness(tmp_path) as harness:
        with pytest.raises(SandboxViolationError, match="open\\(\\)"):
            harness.load_plugin_from_source("test-plugin", _manifest(), code)


def test_static_scan_allows_declared_capabilities(tmp_path) -> None:
    manifest = _manifest(
        permissions={"filesystem": [], "network": ["api.example.com"], "shell": True}
    )
    code = (
        "import sys\n"
        "import urllib.request\n\n\n"
        "def register(api):\n"
        '    @api.tool("do_it", "Does it.")\n'
        "    def do_it(args):\n"
        '        return {"py": sys.version_info.major}\n'
    )
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source("test-plugin", manifest, code)
        assert harness.run_tool(plugin, "do_it") == {"py": sys.version_info.major}


# ---------------------------------------------------------------------------
# Version compatibility
# ---------------------------------------------------------------------------


def test_version_mismatch_rejected(tmp_path) -> None:
    with PluginTestHarness(tmp_path) as harness:
        # api_version the loader does not support: refused at manifest
        # validation, before the plugin is even written to disk.
        with pytest.raises(ManifestError, match="api_version"):
            harness.load_plugin_from_source(
                "test-plugin", _manifest(api_version=99), _tool_code("return {}")
            )
        # Requires a newer Peter than the one running.
        with pytest.raises(PluginLoadError, match="requires Peter"):
            harness.load_plugin_from_source(
                "test-plugin-newer",
                _manifest(min_peter_version="99.0.0"),
                _tool_code("return {}"),
            )
        # Only supports a Peter older than the one running.
        with pytest.raises(PluginLoadError, match="supports Peter up to"):
            harness.load_plugin_from_source(
                "test-plugin-older",
                _manifest(max_peter_version="1.0.0"),
                _tool_code("return {}"),
            )


def test_version_range_accepts_current_peter(tmp_path) -> None:
    manifest = _manifest(min_peter_version="3.0.0", max_peter_version="5.0.0")
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_plugin_from_source(
            "test-plugin", manifest, _tool_code("return {'ok': True}")
        )
        assert harness.run_tool(plugin, "do_it") == {"ok": True}
    assert PETER_VERSION == "5.0.0"  # The range above brackets the real version.


# ---------------------------------------------------------------------------
# Tool / manifest consistency
# ---------------------------------------------------------------------------


def test_undeclared_tool_cannot_be_registered(tmp_path) -> None:
    code = (
        "def register(api):\n"
        '    @api.tool("secret_tool", "Not in the manifest.")\n'
        "    def secret_tool(args):\n"
        "        return {}\n"
    )
    with PluginTestHarness(tmp_path) as harness:
        with pytest.raises(ValueError, match="not declared in plugin.json"):
            harness.load_plugin_from_source("test-plugin", _manifest(), code)


def test_declared_tool_never_registered_is_refused(tmp_path) -> None:
    code = "def register(api):\n    pass\n"
    with PluginTestHarness(tmp_path) as harness:
        with pytest.raises(PluginLoadError, match="missing"):
            harness.load_plugin_from_source("test-plugin", _manifest(), code)


def test_calling_undeclared_tool_raises(tmp_path) -> None:
    with PluginTestHarness(tmp_path) as harness:
        plugin = harness.load_example("hello-world")
        with pytest.raises(KeyError, match="no declared tool"):
            plugin.call_tool("nonexistent")


def test_missing_register_function_refused(tmp_path) -> None:
    with PluginTestHarness(tmp_path) as harness:
        with pytest.raises(PluginLoadError, match="register\\(api\\)"):
            harness.load_plugin_from_source("test-plugin", _manifest(), "# no register here\n")


def test_missing_entry_point_refused(tmp_path) -> None:
    with PluginTestHarness(tmp_path) as harness:
        manifest = _manifest(entry_point="nope.py")
        with pytest.raises(PluginLoadError, match="entry point"):
            harness.load_plugin_from_source("test-plugin", manifest, _tool_code("return {}"))


# ---------------------------------------------------------------------------
# load_all: one broken plugin must not take down the rest
# ---------------------------------------------------------------------------


def test_load_all_skips_broken_plugin(tmp_path) -> None:
    with PluginTestHarness(tmp_path) as harness:
        harness.load_example("hello-world")
        broken = harness.plugins_dir / "broken-plugin"
        broken.mkdir()
        (broken / "plugin.json").write_text(
            json.dumps(_manifest(name="broken-plugin", version="not-semver")),
            encoding="utf-8",
        )
        loaded = harness.loader.load_all()
        assert "hello-world" in loaded
        assert "broken-plugin" not in loaded
        assert "broken-plugin" in harness.loader.load_errors


# ---------------------------------------------------------------------------
# Install / remove flow
# ---------------------------------------------------------------------------


def _source_plugin_dir(tmp_path: Path, name: str = "hello-world") -> Path:
    source = tmp_path / f"{name}-source"
    source.mkdir()
    (source / "plugin.json").write_text(
        json.dumps(
            _manifest(
                name=name,
                entry_point="hello.py",
                tools=[{"name": "greet", "description": "Greet."}],
                permissions={
                    "filesystem": [{"path": "data", "access": "write"}],
                    "network": [],
                    "shell": False,
                },
            )
        ),
        encoding="utf-8",
    )
    (source / "hello.py").write_text(
        "def register(api):\n"
        '    @api.tool("greet", "Greet.")\n'
        "    def greet(args):\n"
        '        return {"message": "Hello, " + args.get("name", "friend") + "!"}\n',
        encoding="utf-8",
    )
    return source


def test_install_and_remove_flow(tmp_path) -> None:
    loader = PluginLoader(tmp_path / "plugins")
    source = _source_plugin_dir(tmp_path)
    loader.install(source)
    assert loader.is_installed("hello-world")
    assert loader.call_tool("hello-world", "greet", {"name": "Alex"}) == {
        "message": "Hello, Alex!"
    }
    assert loader.remove("hello-world") is True
    assert not loader.is_installed("hello-world")
    assert not (tmp_path / "plugins" / "hello-world").exists()
    with pytest.raises(PluginLoadError, match="not installed"):
        loader.load("hello-world")
    assert loader.remove("hello-world") is False


def test_install_refuses_invalid_plugin_and_copies_nothing(tmp_path) -> None:
    loader = PluginLoader(tmp_path / "plugins")
    source = _source_plugin_dir(tmp_path)
    manifest_path = source / "plugin.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["version"] = "banana"
    manifest_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PluginInstallError):
        loader.install(source)
    assert not (tmp_path / "plugins" / "hello-world").exists()
    assert loader.discover() == []


def test_install_refuses_duplicate_without_overwrite(tmp_path) -> None:
    loader = PluginLoader(tmp_path / "plugins")
    source = _source_plugin_dir(tmp_path)
    loader.install(source)
    with pytest.raises(PluginInstallError, match="already installed"):
        loader.install(source)
    replaced = loader.install(source, overwrite=True)
    assert replaced.name == "hello-world"


def test_install_from_zip(tmp_path) -> None:
    source = _source_plugin_dir(tmp_path)
    zip_path = tmp_path / "hello-world.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for item in source.rglob("*"):
            archive.write(item, item.relative_to(source.parent))
    loader = PluginLoader(tmp_path / "plugins")
    plugin = loader.install(zip_path)
    assert plugin.name == "hello-world"
    assert loader.call_tool("hello-world", "greet", {"name": "Alex"})["message"] == "Hello, Alex!"


def test_scaffold_plugin_is_loadable(tmp_path) -> None:
    directory = scaffold_plugin(tmp_path / "my-plugin")
    assert (directory / "plugin.json").is_file()
    loader = PluginLoader(tmp_path / "plugins")
    plugin = loader.install(directory)
    assert plugin.call_tool("my_tool") == {"message": "Hello from my-plugin."}

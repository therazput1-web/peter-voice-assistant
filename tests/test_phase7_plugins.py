"""Phase 7 plugin wiring tests (3H.58 / AD.4 / G24).

Enable/disable state, version update checks, local marketplace,
agent-loop tools and the plugin CLI — on top of the prep harness
(tests/test_plugins.py, 56 tests) which covers manifest/loader/
sandbox itself.
"""

import json
import shutil
from pathlib import Path

import pytest

from peter.plugins import PluginLoader
from peter.plugins.agent import load_enabled_plugins, plugin_status, plugin_tools
from peter.plugins.cli import main as plugin_cli_main
from peter.plugins.marketplace import install_from_marketplace, list_available
from peter.plugins.state import (
    enabled_plugins,
    forget,
    is_enabled,
    load_state,
    set_enabled,
)
from peter.plugins.testing import PluginTestHarness
from peter.plugins.updates import check_plugin_update, check_updates, load_index

EXAMPLES = Path("peter/plugins/examples/hello-world")

MANIFEST = {
    "name": "hello-world",
    "version": "1.0.0",
    "api_version": 1,
    "description": "Says hello.",
    "author": "Alex",
    "entry_point": "hello.py",
    "min_peter_version": "3.8.0",
    "permissions": {"filesystem": [], "network": [], "shell": False},
    "tools": [{"name": "greet", "description": "Greet someone by name."}],
}


@pytest.fixture()
def state_file(tmp_path, monkeypatch):
    path = tmp_path / "plugins-state.json"
    monkeypatch.setenv("PETER_PLUGINS_STATE_FILE", str(path))
    return path


def test_state_defaults_to_enabled(state_file) -> None:
    assert is_enabled("hello-world") is True
    assert load_state() == {}


def test_state_disable_enable_forget(state_file) -> None:
    set_enabled("hello-world", False)
    assert is_enabled("hello-world") is False
    assert enabled_plugins(["hello-world", "other"]) == ["other"]
    set_enabled("hello-world", True)
    assert is_enabled("hello-world") is True
    forget("hello-world")
    assert load_state() == {}


def test_state_corrupt_file_means_all_enabled(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    path.write_text("not json{", encoding="utf-8")
    monkeypatch.setenv("PETER_PLUGINS_STATE_FILE", str(path))
    assert is_enabled("anything") is True


def test_update_check_newer_and_current() -> None:
    assert check_plugin_update("1.0.0", "1.1.0")["status"] == "update_available"
    assert check_plugin_update("1.1.0", "1.1.0")["status"] == "up_to_date"
    assert check_plugin_update("1.2.0", "1.1.0")["status"] == "up_to_date"
    assert check_plugin_update("bad", "1.0.0")["status"] == "error"


def test_load_index_rejects_bad_versions(tmp_path) -> None:
    bad = tmp_path / "index.json"
    bad.write_text(json.dumps({"x": {"version": "1.0"}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_index(bad)
    missing = tmp_path / "nope.json"
    with pytest.raises(ValueError):
        load_index(missing)


def test_check_updates_reports_unknown_when_not_in_index(tmp_path, state_file) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    loader.install(EXAMPLES)
    results = check_updates(loader, {})
    assert len(results) == 1
    assert results[0]["name"] == "hello-world"
    assert results[0]["status"] == "unknown"
    assert results[0]["installed"] == "1.0.0"


def test_check_updates_flags_newer_version(tmp_path, state_file) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    loader.install(EXAMPLES)
    index = {"hello-world": {"version": "1.2.0", "source": "local"}}
    results = check_updates(loader, index)
    assert results[0]["status"] == "update_available"
    assert results[0]["available"] == "1.2.0"


def test_disabled_plugin_is_not_loaded(tmp_path, state_file) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    loader.install(EXAMPLES)
    set_enabled("hello-world", False)
    load_enabled_plugins(loader)
    assert loader.loaded == {}
    rows = plugin_status(loader)
    assert rows[0]["enabled"] is False
    set_enabled("hello-world", True)
    load_enabled_plugins(loader)
    assert "hello-world" in loader.loaded


def test_plugin_tools_are_prefixed_and_confirm_gated(tmp_path, state_file) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    loader.install(EXAMPLES)
    tools = plugin_tools(loader)
    assert len(tools) == 2
    names = {t.name for t in tools}
    assert names == {"plugin:hello-world:greet",
                     "plugin:hello-world:greeting_count"}
    greet = next(t for t in tools if t.name.endswith(":greet"))
    assert "write" in greet.permissions  # agent loop confirms first

    class FakeCtx:
        def __init__(self):
            self.said = []

        def say(self, text):
            self.said.append(str(text))

    ctx = FakeCtx()
    greet.handler(ctx, "Alex")
    assert ctx.said and "Hello" in ctx.said[0]


def test_marketplace_lists_and_installs(tmp_path) -> None:
    market = tmp_path / "market"
    market.mkdir()
    shutil.copytree(EXAMPLES, market / "hello-world")
    entries = list_available(market)
    assert len(entries) == 1
    assert entries[0]["name"] == "hello-world"
    assert entries[0]["status"] == "available"
    assert "greet" in entries[0]["tools"]
    plugins_dir = tmp_path / "plugins"
    plugin = install_from_marketplace("hello-world", market,
                                      PluginLoader(plugins_dir))
    assert plugin.name == "hello-world"
    assert (plugins_dir / "hello-world" / "plugin.json").is_file()


def test_marketplace_invalid_package_listed_not_silent(tmp_path) -> None:
    market = tmp_path / "market"
    market.mkdir()
    bad = market / "bad-plugin"
    bad.mkdir()
    (bad / "plugin.json").write_text('{"name": "bad"}', encoding="utf-8")
    entries = list_available(market)
    assert entries[0]["status"] == "invalid"
    with pytest.raises(Exception):
        install_from_marketplace("bad-plugin", market,
                                 PluginLoader(tmp_path / "plugins"))


def test_cli_list_enable_disable_remove(tmp_path, state_file, capsys) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    loader.install(EXAMPLES)
    assert plugin_cli_main(["list", "--plugins-dir", str(plugins_dir)]) == 0
    assert "hello-world" in capsys.readouterr().out
    assert plugin_cli_main(["disable", "hello-world",
                            "--plugins-dir", str(plugins_dir)]) == 0
    assert is_enabled("hello-world") is False
    assert plugin_cli_main(["enable", "hello-world",
                            "--plugins-dir", str(plugins_dir)]) == 0
    assert is_enabled("hello-world") is True
    assert plugin_cli_main(["remove", "hello-world",
                            "--plugins-dir", str(plugins_dir)]) == 0
    assert not loader.is_installed("hello-world")


def test_cli_test_harness_runs_example(capsys) -> None:
    assert plugin_cli_main(["test", str(EXAMPLES)]) == 0
    assert "Test passed" in capsys.readouterr().out


def test_cli_test_rejects_broken_plugin(tmp_path) -> None:
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "plugin.json").write_text(
        json.dumps({**MANIFEST, "name": "bad", "entry_point": "missing.py"}),
        encoding="utf-8")
    assert plugin_cli_main(["test", str(bad)]) == 1


def test_harness_still_loads_example() -> None:
    with PluginTestHarness() as harness:
        plugin = harness.load_example("hello-world")
        result = harness.run_tool(plugin, "greet", {"name": "Alex"})
        assert result["message"] == "Hello, Alex!"
        assert result["greeting_number"] == 1


# ---------------------------------------------------------------------------
# PETER 4.1 P7 — item 149: plugin signing and verification (HMAC-SHA256)
# ---------------------------------------------------------------------------

import zipfile

from peter.plugins import (
    PluginLoadError,
    PluginSignature,
    load_keyring,
    save_keyring,
    sign_plugin,
    verify_plugin,
    verify_plugin_zip,
)
from peter.plugins.loader import PluginInstallError
from peter.plugins.runner import (
    IsolatedRunError,
    IsolatedRunTimeout,
    run_tool_isolated,
)
from peter.plugins.signing import generate_key

KEY_ID = "test-key"


def _write_plugin(directory, name="hello-world", manifest=None, code=None):
    """Write a minimal loadable plugin directory; returns its path."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    data = dict(MANIFEST if manifest is None else manifest)
    data["name"] = name
    (directory / "plugin.json").write_text(json.dumps(data), encoding="utf-8")
    entry = data.get("entry_point", "hello.py")
    (directory / entry).write_text(
        code
        or 'def register(api):\n    @api.tool("greet", "Greet someone by name.")\n'
           '    def greet(args):\n        return {"message": "Hello, " + str(args.get("name") or "friend") + "!"}\n',
        encoding="utf-8",
    )
    return directory


def _signed_plugin(tmp_path, key, key_id=KEY_ID):
    source = _write_plugin(tmp_path / "signed-src")
    sign_plugin(source, key, key_id)
    return source


def test_sign_verify_round_trip(tmp_path) -> None:
    key = generate_key()
    source = _signed_plugin(tmp_path, key)
    result = verify_plugin(source, {KEY_ID: key}, check_files=True)
    assert result.status == "verified"
    assert result.key_id == KEY_ID
    assert result.verified is True
    loader = PluginLoader(tmp_path / "plugins", trusted_keys={KEY_ID: key})
    plugin = loader.install(source)
    assert plugin.signature_status == "verified"
    assert plugin.signature_key_id == KEY_ID
    assert plugin.call_tool("greet", {"name": "Alex"})["message"] == "Hello, Alex!"


def test_tampered_manifest_refused_on_load(tmp_path) -> None:
    key = generate_key()
    source = _signed_plugin(tmp_path, key)
    loader = PluginLoader(tmp_path / "plugins", trusted_keys={KEY_ID: key})
    loader.install(source)
    installed = tmp_path / "plugins" / "hello-world"
    data = json.loads((installed / "plugin.json").read_text(encoding="utf-8"))
    data["description"] = "Tampered description."
    (installed / "plugin.json").write_text(json.dumps(data), encoding="utf-8")
    loader2 = PluginLoader(tmp_path / "plugins", trusted_keys={KEY_ID: key})
    with pytest.raises(PluginLoadError, match="signature verification failed"):
        loader2.load("hello-world")


def test_tampered_code_refused_on_install(tmp_path) -> None:
    key = generate_key()
    source = _signed_plugin(tmp_path, key)
    (source / "hello.py").write_text(
        (source / "hello.py").read_text(encoding="utf-8") + "\n# tampered\n",
        encoding="utf-8",
    )
    assert verify_plugin(source, {KEY_ID: key}, check_files=True).status == "tampered"
    loader = PluginLoader(tmp_path / "plugins", trusted_keys={KEY_ID: key})
    with pytest.raises(PluginInstallError, match="signature verification failed"):
        loader.install(source)
    assert not (tmp_path / "plugins" / "hello-world").exists()


def test_unsigned_local_install_warns_but_succeeds(tmp_path, caplog) -> None:
    import logging

    market = tmp_path / "market"
    market.mkdir()
    shutil.copytree(EXAMPLES, market / "hello-world")
    entries = list_available(market)
    assert entries[0]["signature_status"] == "unsigned"
    assert entries[0]["status"] == "available"
    with caplog.at_level(logging.WARNING, logger="peter.plugins.loader"):
        plugin = install_from_marketplace(
            "hello-world", market, PluginLoader(tmp_path / "plugins")
        )
    assert plugin.name == "hello-world"
    assert plugin.signature_status == "unsigned"
    assert any("not signed" in record.message for record in caplog.records)


def test_signed_plugin_unknown_key_warns_and_loads(tmp_path, caplog) -> None:
    import logging

    key = generate_key()
    other_key = generate_key()
    source = _signed_plugin(tmp_path, key)
    # The keyring holds a *different key id*: the signer's key is
    # unknown here, so the plugin loads with a warning — it is not
    # "tampered" (that verdict needs the signer's key to check the
    # HMAC against; a key id present with a *different* key value
    # is a genuine HMAC mismatch and is refused as tampered).
    loader = PluginLoader(tmp_path / "plugins", trusted_keys={"other-key": other_key})
    with caplog.at_level(logging.WARNING, logger="peter.plugins.loader"):
        plugin = loader.install(source)
    assert plugin.signature_status == "unknown-key"
    assert plugin.signature_key_id == KEY_ID
    assert any("unknown-key" in record.message for record in caplog.records)


def test_signed_plugin_without_keys_is_unverifiable(tmp_path) -> None:
    key = generate_key()
    source = _signed_plugin(tmp_path, key)
    result = verify_plugin(source, None, check_files=True)
    assert result.status == "unverifiable"
    loader = PluginLoader(tmp_path / "plugins")
    plugin = loader.install(source)
    assert plugin.signature_status == "unverifiable"


def test_manifest_rejects_malformed_signature(tmp_path) -> None:
    from peter.plugins.manifest import ManifestError, validate_manifest

    bad_algorithm = {**MANIFEST, "signature": {
        "algorithm": "ed25519", "key_id": KEY_ID,
        "value": "a" * 64, "files": []}}
    with pytest.raises(ManifestError, match="algorithm"):
        validate_manifest(bad_algorithm)
    bad_value = {**MANIFEST, "signature": {
        "algorithm": "hmac-sha256", "key_id": KEY_ID,
        "value": "not-hex", "files": []}}
    with pytest.raises(ManifestError, match="value"):
        validate_manifest(bad_value)
    good_shape = {**MANIFEST, "signature": {
        "algorithm": "hmac-sha256", "key_id": KEY_ID,
        "value": "a" * 64, "files": [{"path": "hello.py", "sha256": "b" * 64}]}}
    manifest = validate_manifest(good_shape)
    assert isinstance(manifest.signature, PluginSignature)
    assert manifest.is_signed is True


def test_marketplace_lists_signature_status_and_refuses_tampered(tmp_path) -> None:
    key = generate_key()
    market = tmp_path / "market"
    market.mkdir()
    signed = _signed_plugin(tmp_path / "signed-src", key)
    shutil.copytree(signed, market / "signed-plugin")
    entries = list_available(market, {KEY_ID: key})
    assert len(entries) == 1
    assert entries[0]["signature_status"] == "verified"
    assert entries[0]["status"] == "available"
    # Tamper the marketplace copy in place: it must now list as
    # tampered and refuse to install.
    (market / "signed-plugin" / "hello.py").write_text(
        (market / "signed-plugin" / "hello.py").read_text(encoding="utf-8")
        + "\n# tampered\n",
        encoding="utf-8",
    )
    entries = list_available(market, {KEY_ID: key})
    assert entries[0]["signature_status"] == "tampered"
    assert entries[0]["status"] == "tampered"
    with pytest.raises(PluginInstallError, match="tampered"):
        install_from_marketplace(
            "hello-world", market, PluginLoader(tmp_path / "plugins"),
            trusted_keys={KEY_ID: key},
        )


def test_marketplace_zip_signature_verified(tmp_path) -> None:
    key = generate_key()
    source = _signed_plugin(tmp_path, key)
    zip_path = tmp_path / "hello-world.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for file_path in sorted(source.rglob("*")):
            if file_path.is_file():
                archive.write(file_path, file_path.relative_to(source.parent))
    assert verify_plugin_zip(zip_path, {KEY_ID: key}).status == "verified"
    market = tmp_path / "market"
    market.mkdir()
    shutil.copy(zip_path, market / "hello-world.zip")
    entries = list_available(market, {KEY_ID: key})
    assert entries[0]["signature_status"] == "verified"
    plugin = install_from_marketplace(
        "hello-world", market, PluginLoader(tmp_path / "plugins"),
        trusted_keys={KEY_ID: key},
    )
    assert plugin.signature_status == "verified"


def test_keyring_round_trip(tmp_path) -> None:
    keyring = tmp_path / "keys.json"
    key = generate_key()
    save_keyring(keyring, {KEY_ID: key})
    assert (keyring.stat().st_mode & 0o777) == 0o600
    loaded = load_keyring(keyring)
    assert loaded == {KEY_ID: key}
    assert load_keyring(keyring)[KEY_ID].hex() == key.hex()
    with pytest.raises(Exception):
        load_keyring(tmp_path / "missing.json")


def test_cli_gen_key_sign_verify(tmp_path, capsys) -> None:
    keyring = tmp_path / "keys.json"
    assert plugin_cli_main(["gen-key", "--keyring", str(keyring)]) == 0
    assert "Generated signing key 'default'" in capsys.readouterr().out
    source = _write_plugin(tmp_path / "src")
    assert plugin_cli_main(
        ["sign", str(source), "--keyring", str(keyring)]) == 0
    out = capsys.readouterr().out
    assert "Signed" in out
    assert plugin_cli_main(
        ["verify", str(source), "--keyring", str(keyring)]) == 0
    assert "verified" in capsys.readouterr().out
    (source / "hello.py").write_text(
        (source / "hello.py").read_text(encoding="utf-8") + "\n# tampered\n",
        encoding="utf-8",
    )
    assert plugin_cli_main(
        ["verify", str(source), "--keyring", str(keyring)]) == 1
    assert "tampered" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# PETER 4.1 P7 — item 148: marketplace hardening (zip safety, downgrades)
# ---------------------------------------------------------------------------


def test_install_refuses_zip_slip(tmp_path) -> None:
    source = _write_plugin(tmp_path / "src")
    zip_path = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.write(source / "plugin.json", "plugin.json")
        archive.write(source / "hello.py", "hello.py")
        archive.writestr("../evil.txt", "escape")
    loader = PluginLoader(tmp_path / "plugins")
    with pytest.raises(PluginInstallError, match="escapes"):
        loader.install(zip_path)
    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path / "plugins" / "hello-world").exists()


def test_install_refuses_downgrade(tmp_path) -> None:
    loader = PluginLoader(tmp_path / "plugins")
    v2 = _write_plugin(tmp_path / "v2", manifest={**MANIFEST, "version": "2.0.0"})
    loader.install(v2)
    assert loader.load("hello-world").version == "2.0.0"
    v1 = _write_plugin(tmp_path / "v1", manifest={**MANIFEST, "version": "1.0.0"})
    with pytest.raises(PluginInstallError, match="downgrade"):
        loader.install(v1, overwrite=True)
    assert loader.load("hello-world").version == "2.0.0"
    # Same version reinstall with overwrite is still allowed.
    v2b = _write_plugin(tmp_path / "v2b", manifest={**MANIFEST, "version": "2.0.0"})
    assert loader.install(v2b, overwrite=True).version == "2.0.0"


# ---------------------------------------------------------------------------
# PETER 4.1 P7 — item 150: subprocess isolation (fault isolation, not a
# security boundary — see peter/plugins/runner.py for the exact claim)
# ---------------------------------------------------------------------------

_COUNTER_CODE = (
    "_COUNT = 0\n"
    "def register(api):\n"
    '    @api.tool("greet", "Greet someone by name.")\n'
    "    def greet(args):\n"
    "        global _COUNT\n"
    "        _COUNT += 1\n"
    '        return {"calls": _COUNT, "message": "Hello, " + str(args.get("name") or "friend") + "!"}\n'
)

_SLEEP_CODE = (
    "import time\n"
    "def register(api):\n"
    '    @api.tool("greet", "Greet someone by name.")\n'
    "    def greet(args):\n"
    "        time.sleep(30)\n"
    '        return {"message": "too late"}\n'
)

_EXIT_CODE = (
    "import os\n"
    "def register(api):\n"
    '    @api.tool("greet", "Greet someone by name.")\n'
    "    def greet(args):\n"
    "        os._exit(3)\n"
)

_NON_JSON_CODE = (
    "def register(api):\n"
    '    @api.tool("greet", "Greet someone by name.")\n'
    "    def greet(args):\n"
    "        return {1, 2, 3}\n"
)

_RAISE_CODE = (
    "def register(api):\n"
    '    @api.tool("greet", "Greet someone by name.")\n'
    "    def greet(args):\n"
    '        raise ValueError("boom from plugin")\n'
)


def test_isolated_run_matches_in_process(tmp_path) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    loader.install(EXAMPLES)
    isolated = loader.call_tool_isolated("hello-world", "greet", {"name": "Alex"})
    assert isolated["message"] == "Hello, Alex!"
    assert isolated["greeting_number"] == 1
    # Filesystem state is shared through the disk: the count the
    # isolated child wrote is visible to the parent afterwards.
    assert loader.call_tool("hello-world", "greeting_count") == {"greeting_count": 1}


def test_isolated_run_has_no_shared_memory(tmp_path) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    source = _write_plugin(tmp_path / "src", code=_COUNTER_CODE)
    loader.install(source)
    # Each isolated run starts a fresh process: the counter restarts.
    assert run_tool_isolated(plugins_dir / "hello-world", "greet")["calls"] == 1
    assert run_tool_isolated(plugins_dir / "hello-world", "greet")["calls"] == 1
    # The parent's in-process module was never touched by those runs.
    plugin = loader.load("hello-world")
    assert plugin.call_tool("greet")["calls"] == 1
    assert plugin.call_tool("greet")["calls"] == 2


def test_isolated_run_timeout_kills_hanging_plugin(tmp_path) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    source = _write_plugin(tmp_path / "src", code=_SLEEP_CODE)
    loader.install(source)
    with pytest.raises(IsolatedRunTimeout, match="timed out"):
        run_tool_isolated(plugins_dir / "hello-world", "greet", timeout=1.0)
    # The parent is alive and the plugin still loads afterwards.
    assert loader.load("hello-world").name == "hello-world"


def test_isolated_crash_does_not_kill_parent(tmp_path) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    source = _write_plugin(tmp_path / "src", name="crasher", code=_EXIT_CODE)
    loader.install(source)
    with pytest.raises(IsolatedRunError, match="exit 3"):
        run_tool_isolated(plugins_dir / "crasher", "greet")
    # This test process survived os._exit(3) in the child — and a
    # normal isolated run still works afterwards.
    loader.install(EXAMPLES)
    assert loader.call_tool_isolated("hello-world", "greet", {"name": "Alex"}) == {
        "message": "Hello, Alex!", "greeting_number": 1}


def test_isolated_tool_error_is_reported(tmp_path) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    source = _write_plugin(tmp_path / "src", code=_RAISE_CODE)
    loader.install(source)
    with pytest.raises(IsolatedRunError, match="boom from plugin"):
        run_tool_isolated(plugins_dir / "hello-world", "greet")


def test_isolated_non_json_result_refused(tmp_path) -> None:
    plugins_dir = tmp_path / "plugins"
    loader = PluginLoader(plugins_dir)
    source = _write_plugin(tmp_path / "src", code=_NON_JSON_CODE)
    loader.install(source)
    with pytest.raises(IsolatedRunError, match="not JSON-serializable"):
        run_tool_isolated(plugins_dir / "hello-world", "greet")

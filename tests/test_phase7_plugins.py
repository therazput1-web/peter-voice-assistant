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

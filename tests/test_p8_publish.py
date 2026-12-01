"""Tests for the P8 plugin publish flow (PETER 4.1 P8, item 172) and the
two new example plugins (`notes`, `calculator`).

Everything here runs against temporary directories and a throwaway
signing key generated in-test — no real keyring, no network, no
hosted marketplace. The shipped example directories are never
modified by the publish flow (it signs a temp copy); that is asserted
directly.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from peter.plugins import cli as plugin_cli
from peter.plugins.loader import PluginInstallError, PluginLoader
from peter.plugins.marketplace import (
    install_from_marketplace,
    list_available,
    publish_plugin,
)
from peter.plugins.signing import (
    generate_key,
    save_keyring,
    verify_plugin_zip,
)
from peter.plugins.testing import PluginTestHarness

EXAMPLES = Path(__file__).resolve().parent.parent / "peter" / "plugins" / "examples"
KEY_ID = "test-author"


# -- new example plugins, through the real testing harness ------------


def test_notes_example_add_list_delete() -> None:
    """notes: add two notes, list them in order, delete one."""
    with PluginTestHarness() as harness:
        plugin = harness.load_example("notes")
        assert harness.run_tool(plugin, "add_note", {"text": "Buy milk"}) == {
            "added": "Buy milk", "note_number": 1, "total_notes": 1}
        assert harness.run_tool(plugin, "add_note", {"text": "Call Alex"}) == {
            "added": "Call Alex", "note_number": 2, "total_notes": 2}
        assert harness.run_tool(plugin, "list_notes", {}) == {
            "notes": ["Buy milk", "Call Alex"], "total_notes": 2}
        assert harness.run_tool(plugin, "delete_note", {"index": 1}) == {
            "deleted": "Buy milk", "total_notes": 1}
        assert harness.run_tool(plugin, "list_notes", {}) == {
            "notes": ["Call Alex"], "total_notes": 1}


def test_notes_example_bad_input_returns_error_not_crash() -> None:
    """notes: empty text, multi-line text, bad index → error results."""
    with PluginTestHarness() as harness:
        plugin = harness.load_example("notes")
        assert "error" in harness.run_tool(plugin, "add_note", {"text": "  "})
        assert "error" in harness.run_tool(plugin, "add_note", {"text": "a\nb"})
        assert "error" in harness.run_tool(plugin, "delete_note", {"index": 1})
        assert "error" in harness.run_tool(plugin, "delete_note", {"index": "two"})
        assert harness.run_tool(plugin, "list_notes", {})["total_notes"] == 0


def test_calculator_example_arithmetic() -> None:
    """calculator: arithmetic, precedence, functions, constants."""
    with PluginTestHarness() as harness:
        plugin = harness.load_example("calculator")
        assert harness.run_tool(plugin, "calculate", {"expression": "(2 + 3) * 4"}) == {
            "expression": "(2 + 3) * 4", "result": 20}
        assert harness.run_tool(plugin, "calculate", {"expression": "2 ** 10"})["result"] == 1024
        assert harness.run_tool(plugin, "calculate", {"expression": "sqrt(16) + abs(-3)"})["result"] == 7.0
        assert harness.run_tool(plugin, "calculate", {"expression": "round(pi, 2)"})["result"] == 3.14


def test_calculator_example_refuses_non_arithmetic() -> None:
    """calculator: eval-style attacks and bad input → error, never executed."""
    with PluginTestHarness() as harness:
        plugin = harness.load_example("calculator")
        attack = "__import__('os').system('echo pwned')"
        result = harness.run_tool(plugin, "calculate", {"expression": attack})
        assert "error" in result
        assert "error" in harness.run_tool(plugin, "calculate", {"expression": "1 / 0"})
        assert "error" in harness.run_tool(plugin, "calculate", {"expression": "x + 1"})
        assert "error" in harness.run_tool(plugin, "calculate", {"expression": ""})
        assert "error" in harness.run_tool(
            plugin, "convert_temperature",
            {"value": 100, "from": "celsius", "to": "rankine"})


def test_calculator_example_temperature_conversion() -> None:
    """calculator: boiling point converts both ways."""
    with PluginTestHarness() as harness:
        plugin = harness.load_example("calculator")
        result = harness.run_tool(plugin, "convert_temperature",
                                  {"value": 100, "from": "celsius", "to": "fahrenheit"})
        assert result == {"value": 100.0, "from": "celsius",
                          "to": "fahrenheit", "result": 212.0}
        result = harness.run_tool(plugin, "convert_temperature",
                                  {"value": 32, "from": "fahrenheit", "to": "kelvin"})
        assert result["result"] == pytest.approx(273.15)


# -- publish: package + sign + self-verify ------------------------------


def test_publish_produces_signed_verifiable_zip(tmp_path) -> None:
    """publish signs a copy and hands out a zip that verifies."""
    key = generate_key()
    out = tmp_path / "notes-1.0.0.zip"
    package = publish_plugin(EXAMPLES / "notes", out, key, KEY_ID)
    assert package == {
        "name": "notes", "version": "1.0.0", "key_id": KEY_ID,
        "path": str(out), "files": ["README.md", "notes.py"],
        "signature_status": "verified",
    }
    assert out.is_file()
    with zipfile.ZipFile(out) as archive:
        names = sorted(archive.namelist())
    assert names == ["notes/README.md", "notes/notes.py", "notes/plugin.json"]
    verification = verify_plugin_zip(out, {KEY_ID: key})
    assert verification.status == "verified"
    assert verification.key_id == KEY_ID


def test_publish_never_modifies_the_source_directory(tmp_path) -> None:
    """The author's plugin.json stays unsigned after publishing."""
    key = generate_key()
    source_manifest = json.loads((EXAMPLES / "calculator" / "plugin.json").read_text())
    assert "signature" not in source_manifest
    publish_plugin(EXAMPLES / "calculator", tmp_path / "calc.zip", key, KEY_ID)
    after = json.loads((EXAMPLES / "calculator" / "plugin.json").read_text())
    assert "signature" not in after


def test_publish_refuses_existing_output_without_overwrite(tmp_path) -> None:
    """Publishing over an existing zip needs explicit overwrite."""
    key = generate_key()
    out = tmp_path / "notes-1.0.0.zip"
    publish_plugin(EXAMPLES / "notes", out, key, KEY_ID)
    with pytest.raises(PluginInstallError, match="already exists"):
        publish_plugin(EXAMPLES / "notes", out, key, KEY_ID)
    package = publish_plugin(EXAMPLES / "notes", out, key, KEY_ID, overwrite=True)
    assert package["signature_status"] == "verified"


def test_publish_refuses_non_plugin_source(tmp_path) -> None:
    """A directory with no manifest cannot be published."""
    key = generate_key()
    with pytest.raises(PluginInstallError, match="cannot publish"):
        publish_plugin(tmp_path, tmp_path / "x.zip", key, KEY_ID)


def test_published_zip_installs_and_runs_through_loader(tmp_path) -> None:
    """A published zip installs like any marketplace package and works."""
    key = generate_key()
    out = tmp_path / "calculator-1.0.0.zip"
    publish_plugin(EXAMPLES / "calculator", out, key, KEY_ID)
    loader = PluginLoader(tmp_path / "plugins", trusted_keys={KEY_ID: key})
    plugin = loader.install(out)
    assert plugin.name == "calculator"
    assert loader.call_tool("calculator", "calculate", {"expression": "6 * 7"}) == {
        "expression": "6 * 7", "result": 42}


def test_published_zip_lists_as_verified_in_local_marketplace(tmp_path) -> None:
    """The zip lands in a marketplace dir as a verified, installable entry."""
    key = generate_key()
    market = tmp_path / "market"
    market.mkdir()
    publish_plugin(EXAMPLES / "notes", market / "notes-1.0.0.zip", key, KEY_ID)
    entries = list_available(market, {KEY_ID: key})
    assert len(entries) == 1
    entry = entries[0]
    assert entry["name"] == "notes" and entry["status"] == "available"
    assert entry["signature_status"] == "verified"
    assert entry["kind"] == "zip"
    plugin = install_from_marketplace(
        "notes", market, PluginLoader(tmp_path / "plugins", trusted_keys={KEY_ID: key}))
    assert plugin.name == "notes"


def test_tampered_published_zip_is_refused(tmp_path) -> None:
    """Changing one byte inside a published zip fails verification + install."""
    key = generate_key()
    out = tmp_path / "notes-1.0.0.zip"
    publish_plugin(EXAMPLES / "notes", out, key, KEY_ID)
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(out) as source, \
            zipfile.ZipFile(tampered, "w", zipfile.ZIP_DEFLATED) as dest:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename.endswith("notes.py"):
                data = data.replace(b"notes.txt", b"notes.ttx")  # same length, different bytes
                assert data != source.read(item.filename)
            dest.writestr(item, data)
    assert verify_plugin_zip(tampered, {KEY_ID: key}).status == "tampered"
    loader = PluginLoader(tmp_path / "plugins", trusted_keys={KEY_ID: key})
    with pytest.raises(PluginInstallError, match="signature verification failed"):
        loader.install(tampered)


# -- CLI: plugin publish ------------------------------------------------


def _make_keyring(tmp_path) -> tuple[Path, bytes]:
    key = generate_key()
    keyring = tmp_path / "keys.json"
    save_keyring(keyring, {KEY_ID: key})
    return keyring, key


def test_cli_publish_end_to_end(tmp_path, capsys) -> None:
    """`plugin publish` writes the zip and prints the signed summary."""
    keyring, key = _make_keyring(tmp_path)
    out = tmp_path / "calculator-1.0.0.zip"
    code = plugin_cli.main([
        "publish", str(EXAMPLES / "calculator"),
        "--keyring", str(keyring), "--key-id", KEY_ID,
        "--output", str(out),
    ])
    assert code == 0
    assert out.is_file()
    captured = capsys.readouterr().out
    assert "Published calculator v1.0.0" in captured
    assert "self-verified" in captured
    assert verify_plugin_zip(out, {KEY_ID: key}).status == "verified"


def test_cli_publish_with_default_output_name(tmp_path, monkeypatch, capsys) -> None:
    """Without --output the zip lands in the cwd as <name>-<version>.zip."""
    keyring, _key = _make_keyring(tmp_path)
    monkeypatch.chdir(tmp_path)
    code = plugin_cli.main([
        "publish", str(EXAMPLES / "notes"),
        "--keyring", str(keyring), "--key-id", KEY_ID,
    ])
    assert code == 0
    assert (tmp_path / "notes-1.0.0.zip").is_file()
    assert "Published notes v1.0.0" in capsys.readouterr().out


def test_cli_publish_missing_key_fails_without_zip(tmp_path, capsys) -> None:
    """Publishing with a keyring that lacks the key id fails cleanly."""
    keyring = tmp_path / "keys.json"
    save_keyring(keyring, {"other-key": generate_key()})
    out = tmp_path / "notes-1.0.0.zip"
    code = plugin_cli.main([
        "publish", str(EXAMPLES / "notes"),
        "--keyring", str(keyring), "--key-id", KEY_ID,
        "--output", str(out),
    ])
    assert code == 1
    assert not out.exists()
    assert "not in keyring" in capsys.readouterr().out


def test_cli_test_runs_new_examples() -> None:
    """`plugin test` passes for both new examples through the harness CLI."""
    for name in ("notes", "calculator"):
        assert plugin_cli.main(["test", str(EXAMPLES / name)]) == 0

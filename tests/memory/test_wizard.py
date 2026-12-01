"""Tests for the first-run setup wizard + per-user profiles (F1.4)."""

import json
import os

from peter.config import Config
from peter.profiles import list_profiles, profile_dir, slugify
from peter.wizard import run_setup_wizard


def _answers(*values):
    it = iter(values)

    def ask(_prompt):
        return next(it)

    return ask


def test_wizard_writes_generic_profile(tmp_path) -> None:
    result = run_setup_wizard(
        input_fn=_answers("Alex", "hi", "Delhi", ""),
        print_fn=lambda _msg: None,
        base_dir=str(tmp_path / "profile"),
    )
    assert result["config"]["user_name"] == "Alex"
    assert result["config"]["language"] == "hi-IN"
    assert result["config"]["default_city"] == "Delhi"
    assert result["config"]["assistant_name"] == "Peter"
    assert result["knowledge"]["name"] == "Alex"
    assert json.load(open(os.path.join(result["profile_dir"], "config.json")))[
        "user_name"
    ] == "Alex"
    # The written config loads back through the normal loader.
    cfg = Config.load(os.path.join(result["profile_dir"], "config.json"))
    assert cfg.user_name == "Alex"
    assert cfg.display_name == "Alex"


def test_wizard_empty_name_stays_generic(tmp_path) -> None:
    result = run_setup_wizard(
        input_fn=_answers("", "", "", ""),
        print_fn=lambda _msg: None,
        base_dir=str(tmp_path / "profile"),
    )
    assert result["config"]["user_name"] == ""
    cfg = Config.load(os.path.join(result["profile_dir"], "config.json"))
    assert cfg.user_name == ""
    assert cfg.display_name == "friend"


def test_wizard_rejects_unknown_language(tmp_path) -> None:
    result = run_setup_wizard(
        input_fn=_answers("Alex", "xx", "", ""),
        print_fn=lambda _msg: None,
        base_dir=str(tmp_path / "profile"),
    )
    assert result["config"]["language"] == "en-IN"


def test_config_defaults_have_no_personal_data() -> None:
    cfg = Config.load("/nonexistent/missing.json")
    assert cfg.user_name == ""
    assert cfg.default_city == ""
    assert cfg.display_name == "friend"
    assert cfg.assistant_name == "Peter"


def test_profile_slug_and_listing(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_PROFILES_DIR", str(tmp_path / "profiles"))
    assert slugify("Alex Sharma!") == "alex-sharma"
    assert slugify("") == "user"
    os.makedirs(profile_dir("Alex"), exist_ok=True)
    assert "alex" in list_profiles()

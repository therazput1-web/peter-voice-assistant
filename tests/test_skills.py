"""Tests for the pure parts of Peter. Run: ``python -m pytest tests/ -q``

No microphone, speaker or internet is needed for these tests.
"""

import pytest

from peter import skills
from peter.assistant import Assistant
from peter.config import Config
from peter.knowledge import PROFILE_ENV_VAR
from peter.utils import extract_topic, safe_calculate


def test_safe_calculate_basic():
    assert safe_calculate("45 * 12") == 540
    assert safe_calculate("(10 + 5) / 3") == 5.0
    assert safe_calculate("100 - 37") == 63


def test_safe_calculate_rejects_code():
    with pytest.raises(ValueError):
        safe_calculate("__import__('os').system('echo hacked')")
    with pytest.raises(ValueError):
        safe_calculate("")


def test_extract_topic():
    assert extract_topic("play arijit singh songs", "play") == "arijit singh songs"
    assert (
        extract_topic("weather in muzaffarpur", "weather in", "weather", "of")
        == "muzaffarpur"
    )
    assert extract_topic("search for python tutorial", "search", "for") == "python tutorial"


def test_is_arithmetic():
    assert Assistant._is_arithmetic("what is 45 * 12")
    assert Assistant._is_arithmetic("calculate (10 + 5) / 3")
    assert not Assistant._is_arithmetic("what is the time")
    assert not Assistant._is_arithmetic("open youtube")


def test_find_handler_matches_time():
    assert skills.find_handler("what is the time") is skills.tell_time


def test_find_handler_matches_wikipedia():
    assert skills.find_handler("wikipedia apj abdul kalam") is skills.wiki


def test_find_handler_unknown_returns_none():
    assert skills.find_handler("blablabla nothing") is None


def test_all_commands_have_descriptions():
    for entry in skills.COMMANDS:
        assert entry["description"], entry["keywords"]


def test_config_defaults(tmp_path, monkeypatch):
    # Hermetic: point the local profile at an empty temp dir so no
    # real ~/.peter/profile (or its absence) can change the result.
    # A missing config file must yield the shipped generic defaults.
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    cfg = Config.load(str(tmp_path / "missing.json"))
    assert cfg.user_name == ""
    assert cfg.language == "en-IN"
    assert cfg.default_city == ""
    assert cfg.assistant_name == "Peter"
    assert cfg.display_name == "friend"


def test_assistant_handles_time_in_text_mode(capsys):
    assistant = Assistant(Config.load(None), project_root=".", text_mode=True)
    assistant.handle("what is the time")
    assert "Peter:" in capsys.readouterr().out

"""Tests for the Android (Termux) JARVIS pure helpers.

Run:  python -m pytest tests/test_android.py -q
No Termux, microphone or internet needed.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import jarvis_android as ja


def test_safe_calculate():
    assert ja.safe_calculate("45 * 12") == 540
    assert ja.safe_calculate("(10 + 5) / 3") == 5.0
    with pytest.raises(ValueError):
        ja.safe_calculate("__import__('os').system('x')")


def test_extract_topic():
    assert ja.extract_topic("play arijit singh", "play") == "arijit singh"
    assert (
        ja.extract_topic("weather in example town", "weather in", "weather", "of")
        == "example town"
    )


def test_parse_reminder():
    assert ja.parse_reminder("remind me in 5 minutes to call mom") == (5, "call mom")
    assert ja.parse_reminder("remind me in 2 hours to study") == (120, "study")
    assert ja.parse_reminder("remind me in ten minutes to drink water") == (
        10,
        "drink water",
    )
    assert ja.parse_reminder("what is the time") is None


def test_parse_phone_number():
    assert ja.parse_phone_number("call 9876543210") == "9876543210"
    assert ja.parse_phone_number("call mom") == ""


def test_find_handler_routes():
    assert ja.find_handler("what is the time") is ja.tell_time
    assert ja.find_handler("remind me in 5 minutes to call mom") is ja.remind
    assert ja.find_handler("blablabla nothing") is None


def test_all_commands_have_descriptions():
    for entry in ja.COMMANDS:
        assert entry["description"], entry["keywords"]

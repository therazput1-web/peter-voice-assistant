"""Tests for the shared core (F1.2): laptop and phone run the same code."""

import os

import pytest

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
LAPTOP_CORE = os.path.join(REPO_ROOT, "peter", "core.py")
PHONE_CORE = os.path.join(REPO_ROOT, "android", "pa_core", "core.py")
LAPTOP_PIN = os.path.join(REPO_ROOT, "peter", "pin.py")
PHONE_PIN = os.path.join(REPO_ROOT, "android", "pa_core", "pin.py")


def test_shared_core_copies_are_identical() -> None:
    """peter/core.py and android/pa_core/core.py must not drift.

    If this fails, run `python scripts/sync_android_core.py`.
    """
    assert open(LAPTOP_CORE, "rb").read() == open(PHONE_CORE, "rb").read()
    assert open(LAPTOP_PIN, "rb").read() == open(PHONE_PIN, "rb").read()


def test_shared_core_agrees_on_samples() -> None:
    from peter.core import (
        extract_topic,
        parse_phone_number,
        parse_reminder,
        safe_calculate,
    )

    assert safe_calculate("45 * 12") == 540
    assert extract_topic("weather in Delhi", "weather in", "weather", "of") == "Delhi"
    assert parse_reminder("remind me in 5 minutes to call mom") == (5, "call mom")
    assert parse_phone_number("call 9876543210") == "9876543210"
    with pytest.raises(ValueError):
        safe_calculate("__import__('os').system('x')")


def test_utils_reexports_shared_core() -> None:
    from peter import utils
    from peter.core import extract_topic, safe_calculate

    assert utils.safe_calculate is safe_calculate
    assert utils.extract_topic is extract_topic

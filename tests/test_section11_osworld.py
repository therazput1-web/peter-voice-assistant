"""Section 11 item 11.3 — OSWorld adapter tests.

Pure validation/mapping tests: no VM, no display, no PyAutoGUI.
Coordinates are checked against the 1920x1080 guest screen, and
every Peter desktop call maps to a named OSWorld action — or raises
naming the gap.
"""

from __future__ import annotations

import pytest

from peter.external_benchmarks import osworld
from peter.external_benchmarks.osworld import (
    OSWorldAction,
    OSWorldError,
    desktop_call_to_action,
    observation_request,
    observation_to_peter_input,
    parse_action,
    summarize_results,
    validate_trajectory,
)


def test_parse_click_and_validate_bounds() -> None:
    action = parse_action({"action": "click", "x": 960, "y": 540})
    assert action.kind == "click"
    assert (action.x, action.y) == (960, 540)
    assert action.to_dict() == {"action": "click", "x": 960, "y": 540, "button": "left"}


def test_parse_rejects_out_of_bounds_coordinates() -> None:
    with pytest.raises(OSWorldError, match="outside the 1920x1080"):
        parse_action({"action": "click", "x": 1920, "y": 540})
    with pytest.raises(OSWorldError, match="outside the 1920x1080"):
        parse_action({"action": "click", "x": 100, "y": -1})
    with pytest.raises(OSWorldError, match="outside the 1920x1080"):
        parse_action({"action": "click", "x": 100, "y": 1080})


def test_parse_rejects_bad_shapes() -> None:
    with pytest.raises(OSWorldError):
        parse_action({"action": "teleport", "x": 1, "y": 2})
    with pytest.raises(OSWorldError):
        parse_action({"action": "click"})  # no coordinates
    with pytest.raises(OSWorldError):
        parse_action({"action": "type", "text": "   "})  # empty text
    with pytest.raises(OSWorldError):
        parse_action({"action": "hotkey", "keys": ["ctrl"]})  # one key
    with pytest.raises(OSWorldError):
        parse_action({"action": "scroll", "direction": "up"})  # no amount
    with pytest.raises(OSWorldError):
        parse_action({"action": "fail"})  # no reason
    with pytest.raises(OSWorldError):
        parse_action("not a dict")  # type: ignore[arg-type]


def test_parse_keyboard_and_meta_actions() -> None:
    assert parse_action({"action": "type", "text": "hello"}).to_dict() == {
        "action": "type", "text": "hello",
    }
    hotkey = parse_action({"action": "hotkey", "keys": ["ctrl", "l"]})
    assert hotkey.to_dict() == {"action": "hotkey", "keys": ["ctrl", "l"]}
    assert parse_action({"action": "press", "keys": ["Enter"]}).keys == ("Enter",)
    assert parse_action({"action": "press", "key": "Escape"}).keys == ("Escape",)
    scroll = parse_action({"action": "scroll", "direction": "down", "amount": 5})
    assert scroll.to_dict()["direction"] == "down"
    assert parse_action({"action": "screenshot"}).kind == "screenshot"
    assert parse_action({"action": "wait", "duration_ms": 1000}).duration_ms == 1000
    assert parse_action({"action": "done"}).kind == "done"
    assert parse_action({"action": "fail", "reason": "app crashed"}).reason == "app crashed"


def test_parse_accepts_custom_guest_screen() -> None:
    action = parse_action({
        "action": "click", "x": 1500, "y": 899,
        "screen_width": 1600, "screen_height": 900,
    })
    assert (action.x, action.y) == (1500, 899)


def test_desktop_call_mapping() -> None:
    click = desktop_call_to_action("click", {"x": 100, "y": 200})
    assert (click.kind, click.x, click.y, click.button) == ("click", 100, 200, "left")
    assert desktop_call_to_action("click", {"x": 1, "y": 2, "button": "right"}).button == "right"
    move = desktop_call_to_action("move_mouse", {"x": 10, "y": 20})
    assert (move.kind, move.x, move.y) == ("mouse_move", 10, 20)
    assert desktop_call_to_action("type_text", {"text": "notes"}).text == "notes"
    assert desktop_call_to_action("press_key", {"key": "Enter"}).keys == ("Enter",)
    assert desktop_call_to_action("screenshot", {}).kind == "screenshot"
    assert desktop_call_to_action("list_windows", {}).kind == "screenshot"


def test_desktop_call_mapping_refuses_coordinate_free_calls() -> None:
    with pytest.raises(OSWorldError, match="no coordinate-free"):
        desktop_call_to_action("focus_window", {"title": "LibreOffice"})
    with pytest.raises(OSWorldError, match="no coordinate-free"):
        desktop_call_to_action("launch_app", {"name": "firefox"})
    with pytest.raises(OSWorldError, match="not mapped"):
        desktop_call_to_action("close_window", {"title": "x"})
    with pytest.raises(OSWorldError, match="outside"):
        desktop_call_to_action("click", {"x": 99999, "y": 1})


def test_observation_request() -> None:
    request = observation_request()
    assert request == {"observation_type": "screenshot+accessibility_tree"}
    assert observation_request("screenshot") == {"observation_type": "screenshot"}
    with pytest.raises(OSWorldError):
        observation_request("video")


def test_observation_to_peter_input() -> None:
    obs = observation_to_peter_input({
        "screenshot": "/tmp/shot.png",
        "accessibility_tree": "button 'Save'",
    })
    assert obs["screenshot"] == "/tmp/shot.png"
    assert obs["accessibility_tree"] == "button 'Save'"
    # Either half alone is enough.
    assert observation_to_peter_input({"screenshot": "/tmp/shot.png"})["accessibility_tree"] == ""
    assert observation_to_peter_input({"accessibility_tree": "x"})["screenshot"] is None
    with pytest.raises(OSWorldError, match="neither"):
        observation_to_peter_input({})
    with pytest.raises(OSWorldError):
        observation_to_peter_input("nope")  # type: ignore[arg-type]


def test_validate_trajectory() -> None:
    actions = [
        OSWorldAction(kind="screenshot"),
        OSWorldAction(kind="click", x=100, y=100),
        OSWorldAction(kind="done"),
    ]
    summary = validate_trajectory(actions)
    assert summary["steps"] == 3
    assert summary["ends_with_done_or_fail"] is True
    assert summary["kinds"] == ["screenshot", "click", "done"]


def test_validate_trajectory_enforces_budget() -> None:
    actions = [OSWorldAction(kind="screenshot")] * 16
    with pytest.raises(OSWorldError, match="over the 15-step budget"):
        validate_trajectory(actions)
    with pytest.raises(OSWorldError):
        validate_trajectory([OSWorldAction(kind="click", x=99999, y=1)])


def test_summarize_results() -> None:
    summary = summarize_results([
        {"task_id": "a", "passed": True},
        {"task_id": "b", "passed": False},
    ])
    assert summary["benchmark"] == "osworld"
    assert summary["success_rate"] == pytest.approx(0.5)
    with pytest.raises(OSWorldError):
        summarize_results([])
    with pytest.raises(OSWorldError):
        summarize_results([{"task_id": "a"}])


def test_harness_constants() -> None:
    assert osworld.OSWORLD_REPO == "https://github.com/xlang-ai/OSWorld"
    assert osworld.OSWORLD_COMMIT == "98c0c7082d428ab7c713446b7e740b9c502374d9"
    assert osworld.OSWORLD_LICENSE == "Apache-2.0"
    assert osworld.OSWORLD_TASK_COUNT == 369
    assert (osworld.DEFAULT_SCREEN_WIDTH, osworld.DEFAULT_SCREEN_HEIGHT) == (1920, 1080)
    assert osworld.DEFAULT_MAX_STEPS == 15

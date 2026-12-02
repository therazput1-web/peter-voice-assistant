"""Section 11 item 11.4 — AndroidWorld adapter tests.

Pure command-building tests: every builder returns argv vectors
(never a shell string), coordinates are checked against the Pixel 6
1080x2400 screen, and ``open_app`` refuses packages Peter may not
drive. Nothing here runs ``adb`` — there is no emulator.
"""

from __future__ import annotations

import pytest

from peter.external_benchmarks import androidworld
from peter.external_benchmarks.androidworld import (
    AndroidWorldError,
    build_double_tap,
    build_json_action,
    build_key,
    build_long_press,
    build_open_app,
    build_scroll,
    build_tap,
    build_type,
    emulator_launch_command,
    encode_input_text,
    parse_task_result,
    parse_task_state,
    peter_command_to_task_family,
    summarize_results,
    validate_coordinates,
)


def test_build_tap() -> None:
    assert build_tap(100, 200) == [["adb", "shell", "input", "tap", "100", "200"]]


def test_validate_coordinates_pixel6() -> None:
    validate_coordinates(0, 0)
    validate_coordinates(1079, 2399)
    with pytest.raises(AndroidWorldError, match="outside the 1080x2400"):
        validate_coordinates(1080, 100)
    with pytest.raises(AndroidWorldError, match="outside the 1080x2400"):
        validate_coordinates(100, 2400)
    with pytest.raises(AndroidWorldError, match="outside the 1080x2400"):
        validate_coordinates(-1, 100)
    with pytest.raises(AndroidWorldError):
        validate_coordinates(True, 100)  # type: ignore[arg-type]


def test_build_long_press_is_zero_distance_swipe() -> None:
    script = build_long_press(300, 400, duration_ms=1500)
    assert script == [
        ["adb", "shell", "input", "swipe", "300", "400", "300", "400", "1500"]
    ]
    with pytest.raises(AndroidWorldError):
        build_long_press(1, 1, duration_ms=0)


def test_build_double_tap_is_two_taps() -> None:
    tap = ["adb", "shell", "input", "tap", "50", "60"]
    assert build_double_tap(50, 60) == [tap, list(tap)]


def test_encode_input_text() -> None:
    assert encode_input_text("hello world") == "hello%sworld"
    assert encode_input_text("no-spaces") == "no-spaces"
    with pytest.raises(AndroidWorldError, match="%"):
        encode_input_text("100% sure")
    with pytest.raises(AndroidWorldError, match="control characters"):
        encode_input_text("line1\nline2")
    with pytest.raises(AndroidWorldError):
        encode_input_text("")


def test_build_type() -> None:
    assert build_type("hi there") == [["adb", "shell", "input", "text", "hi%sthere"]]


def test_build_scroll() -> None:
    assert build_scroll(540, 1800, 540, 600) == [
        ["adb", "shell", "input", "swipe", "540", "1800", "540", "600", "300"]
    ]


def test_build_key_allowlist() -> None:
    assert build_key("HOME") == [["adb", "shell", "input", "keyevent", "KEYCODE_HOME"]]
    assert build_key("back") == [["adb", "shell", "input", "keyevent", "KEYCODE_BACK"]]
    with pytest.raises(AndroidWorldError, match="not allowlisted"):
        build_key("F13")


def test_build_open_app_permitted_only() -> None:
    # WhatsApp is permitted (peter.android.policy.PERMITTED_APPS).
    assert build_open_app("com.whatsapp/com.whatsapp.Main") == [
        ["adb", "shell", "am", "start", "-n", "com.whatsapp/com.whatsapp.Main"]
    ]
    # A package Peter may not drive is refused, not launched.
    with pytest.raises(AndroidWorldError, match="not one Peter may drive"):
        build_open_app("com.android.contacts/com.android.contacts.ContactsActivity")
    with pytest.raises(AndroidWorldError, match="package/activity"):
        build_open_app("not a component")


def test_emulator_launch_command() -> None:
    assert emulator_launch_command("/home/test/Android/sdk/emulator/emulator") == [
        "/home/test/Android/sdk/emulator/emulator",
        "-avd", "AndroidWorldAvd", "-no-snapshot", "-grpc", "8554",
    ]
    with pytest.raises(AndroidWorldError):
        emulator_launch_command("")
    with pytest.raises(AndroidWorldError):
        emulator_launch_command("/bin/emulator", grpc_port=99999)


def test_build_json_action_click_type_navigate() -> None:
    click = build_json_action({"action_type": "click", "x": 10, "y": 20})
    assert click["script"] == [["adb", "shell", "input", "tap", "10", "20"]]
    assert click["terminal"] is False
    typed = build_json_action({"action_type": "type", "text": "hello world"})
    assert typed["script"] == [["adb", "shell", "input", "text", "hello%sworld"]]
    assert build_json_action({"action_type": "navigate_home"})["script"] == [
        ["adb", "shell", "input", "keyevent", "KEYCODE_HOME"]
    ]
    assert build_json_action({"action_type": "navigate_back"})["script"] == [
        ["adb", "shell", "input", "keyevent", "KEYCODE_BACK"]
    ]


def test_build_json_action_terminal_and_state_actions() -> None:
    answer = build_json_action({"action_type": "answer", "text": "done"})
    assert answer["terminal"] is True
    assert answer["answer"] == "done"
    assert answer["script"] == []
    status = build_json_action({"action_type": "status"})
    assert status["script"] == []
    assert "no ADB command" in status["note"]
    wait = build_json_action({"action_type": "wait", "duration_ms": 500})
    assert wait["script"] == []
    with pytest.raises(AndroidWorldError, match="unknown AndroidWorld action"):
        build_json_action({"action_type": "teleport", "x": 1, "y": 2})
    with pytest.raises(AndroidWorldError):
        build_json_action({"action_type": "click", "x": 99999, "y": 1})


def test_parse_task_state() -> None:
    state = parse_task_state({
        "task": "ContactsAddContact",
        "params": {"first_name": "Alex"},
        "app": "com.android.contacts",
    })
    assert state.task == "ContactsAddContact"
    assert state.params == {"first_name": "Alex"}
    assert state.app == "com.android.contacts"
    # Aliases.
    assert parse_task_state({"task_name": "ClockStopWatchRunning"}).task == (
        "ClockStopWatchRunning"
    )
    with pytest.raises(AndroidWorldError):
        parse_task_state({"params": {}})
    with pytest.raises(AndroidWorldError):
        parse_task_state({"task": "X", "params": "nope"})


def test_parse_task_result() -> None:
    assert parse_task_result({
        "task": "ContactsAddContact", "is_successful": True, "steps": 7,
    }) == {"task": "ContactsAddContact", "is_successful": True, "steps": 7}
    assert parse_task_result({"task": "X", "successful": False})["is_successful"] is False
    with pytest.raises(AndroidWorldError, match="boolean success verdict"):
        parse_task_result({"task": "X"})
    with pytest.raises(AndroidWorldError):
        parse_task_result({"task": "X", "is_successful": "yes"})


def test_peter_command_mapping_is_tiny_and_honest() -> None:
    mapped = peter_command_to_task_family("set a timer")
    assert mapped["mapped"] is True
    assert mapped["family"] == "Clock"
    assert mapped["verified_example_task"] == "ClockStopWatchRunning"
    # Peter's link check never opens the link: unmapped, not guessed.
    unmapped = peter_command_to_task_family("check this link")
    assert unmapped["mapped"] is False
    assert "reason" in unmapped
    assert peter_command_to_task_family("do something unknown")["mapped"] is False


def test_summarize_results() -> None:
    summary = summarize_results([
        {"task": "ContactsAddContact", "is_successful": True},
        {"task": "ClockStopWatchRunning", "is_successful": False},
    ])
    assert summary["benchmark"] == "androidworld"
    assert summary["tasks_run"] == 2
    assert summary["success_rate"] == pytest.approx(0.5)
    with pytest.raises(AndroidWorldError):
        summarize_results([])
    with pytest.raises(AndroidWorldError):
        summarize_results([{"task": "X"}])


def test_harness_constants() -> None:
    assert androidworld.ANDROIDWORLD_REPO == "https://github.com/google-research/android_world"
    assert androidworld.ANDROIDWORLD_COMMIT == "55ddaf5edc6f6c25673aed343907d5b9dca66f84"
    assert androidworld.ANDROIDWORLD_LICENSE == "Apache-2.0"
    assert androidworld.ANDROIDWORLD_TASK_COUNT == 116
    assert androidworld.ANDROIDWORLD_AVD == "AndroidWorldAvd"
    assert androidworld.ANDROIDWORLD_API_LEVEL == 33
    assert androidworld.ANDROIDWORLD_GRPC_PORT == 8554
    assert (androidworld.ANDROIDWORLD_SCREEN_WIDTH,
            androidworld.ANDROIDWORLD_SCREEN_HEIGHT) == (1080, 2400)

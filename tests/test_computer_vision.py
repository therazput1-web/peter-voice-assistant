"""Visual understanding tests (Phase 3, item 3B.7).

Headless here: describe_screen reports honestly that no desktop
exists, never invents a screen; propose_actions refuses
close/kill/password/click goals and proposes only safe actions.
"""

from __future__ import annotations

from peter.computer import vision


def test_describe_screen_headless_is_honest(monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    result = vision.describe_screen()
    assert result["ok"] is False
    assert "no desktop available" in result["error"]
    assert result["windows"] == []
    assert result["screenshot"] is None
    assert result["limits"]
    assert "secure windows" in " ".join(result["limits"])
    assert "No window titles" in result["description"]


def test_propose_actions_refuses_destructive_goals() -> None:
    for goal in ("close the browser window", "kill process 123",
                 "type my password", "click at 100 200"):
        result = vision.propose_actions(goal, windows=["Browser"])
        assert result["ok"] is False
        assert result["proposals"] == []
        assert result["limits"]


def test_propose_actions_matches_a_window_by_title() -> None:
    result = vision.propose_actions(
        "open my notes", windows=["Alex - Notes", "Browser"])
    assert result["ok"] is True
    assert result["proposals"][0]["tool"] == "desktop_control"
    assert result["proposals"][0]["args"]["action"] == "focus_window"
    assert result["proposals"][0]["args"]["title"] == "Alex - Notes"


def test_propose_actions_presses_a_named_key() -> None:
    result = vision.propose_actions("press enter", windows=[])
    assert result["ok"] is True
    assert result["proposals"][0]["args"]["action"] == "press_key"
    assert result["proposals"][0]["args"]["key"] == "enter"


def test_propose_actions_falls_back_to_listing_windows() -> None:
    result = vision.propose_actions("do something", windows=[])
    assert result["ok"] is True
    assert result["proposals"][0]["tool"] == "desktop"
    assert result["proposals"][0]["args"]["action"] == "list_windows"


def test_propose_actions_needs_a_goal() -> None:
    result = vision.propose_actions("   ", windows=[])
    assert result["ok"] is False
    assert "a goal is required" in result["error"]

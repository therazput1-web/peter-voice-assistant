"""Desktop control tests (Phase 3 prep, item 3B.6).

This VM is headless with no GUI backend installed, so these tests
assert the honest behaviour here: every action fails cleanly with a
"not available in this environment" result and never crashes. The
mock-backend tests prove the happy path through a fake ``pyautogui``
/ ``pygetwindow`` injected into ``sys.modules`` — that is the only
GUI exercised anywhere in this suite.
"""

from __future__ import annotations

import importlib.util
import sys
import types

import pytest

from peter.computer import desktop


def _installed_backend(name: str) -> str | None:
    """The backend name ``desktop_status()`` reports when the package
    is installed, else ``None`` — the status reports what is
    installed, never more and never less."""
    return name if importlib.util.find_spec(name) is not None else None


def test_status_reports_headless_honestly(monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    status = desktop.desktop_status()
    assert status["ok"] is True
    assert status["available"] is False
    assert status["has_display"] is False
    # Headlessness is reported by available/has_display/reasons, not
    # by hiding installed backends: pyautogui and pygetwindow both
    # ship in requirements.txt, so a fresh install honestly reports
    # them as the installed backends even though no display makes
    # them unusable here. Asserting None would contradict the
    # shipped requirements, so the expectation follows what is
    # actually installed.
    assert status["keyboard_backend"] == _installed_backend("pyautogui")
    assert status["window_backend"] == _installed_backend("pygetwindow")
    assert status["reasons"]
    assert any("no display" in reason for reason in status["reasons"])


def test_status_reports_no_backend_when_backends_absent(monkeypatch):
    """Simulate an environment with no GUI backend installed: the
    status must report ``None`` for both backends (and stay
    unavailable) instead of crashing or claiming a backend. This
    preserves the original no-backend coverage without depending on
    what the real environment happens to have installed."""
    real_find_spec = importlib.util.find_spec

    def _blocked_find_spec(name, *args, **kwargs):
        if name in ("pyautogui", "pygetwindow"):
            return None
        return real_find_spec(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", _blocked_find_spec)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    status = desktop.desktop_status()
    assert status["ok"] is True
    assert status["available"] is False
    assert status["keyboard_backend"] is None
    assert status["window_backend"] is None
    assert status["reasons"]


def test_actions_fail_cleanly_when_headless() -> None:
    for result in (
        desktop.list_windows(),
        desktop.focus_window("Alex - Notes"),
        desktop.type_text("hello"),
        desktop.press_key("enter"),
        desktop.click(10, 20),
        desktop.move_mouse(10, 20),
        desktop.screenshot(),
    ):
        assert result["ok"] is False
        assert result["available"] is False
        assert "not available in this environment" in result["error"]


def test_close_window_needs_explicit_confirmation() -> None:
    result = desktop.close_window("Alex - Notes")
    assert result["ok"] is False
    assert "confirm=True" in result["error"]


def test_close_window_without_confirmation_closes_nothing(monkeypatch) -> None:
    # Even with a backend present, no confirm means no close call.
    closed: list[str] = []

    class FakeWindow:
        title = "Alex - Notes"

        def close(self):
            closed.append(self.title)

    fake_windows = types.ModuleType("pygetwindow")
    fake_windows.getAllTitles = lambda: ["Alex - Notes"]
    fake_windows.getWindowsWithTitle = lambda title: [FakeWindow()]
    monkeypatch.setitem(sys.modules, "pygetwindow", fake_windows)
    monkeypatch.setattr(desktop, "_find_backend",
                        lambda names: "pygetwindow")
    monkeypatch.setattr(desktop, "_has_display", lambda: True)
    result = desktop.close_window("Alex - Notes")
    assert result["ok"] is False
    assert closed == []


def test_validation_rejects_bad_input_before_any_backend() -> None:
    assert desktop.click(-1, 5)["ok"] is False
    assert desktop.click(5, -2)["ok"] is False
    assert desktop.click(1.5, 5)["ok"] is False
    assert desktop.click(5, 5, button="sideways")["ok"] is False
    assert desktop.move_mouse(-1, 0)["ok"] is False
    assert desktop.press_key("  ")["ok"] is False
    assert desktop.focus_window("  ")["ok"] is False
    assert desktop.type_text("x", interval=-1)["ok"] is False


@pytest.fixture
def fake_backends(monkeypatch):
    """Inject fake pyautogui/pygetwindow and pretend a display exists."""
    typed: list[str] = []
    pressed: list[str] = []
    clicked: list[tuple] = []
    moved: list[tuple] = []

    fake_gui = types.ModuleType("pyautogui")
    fake_gui.typewrite = lambda text, interval=0.0: typed.append(text)
    fake_gui.press = lambda key: pressed.append(key)
    fake_gui.click = lambda x, y, button="left": clicked.append((x, y, button))
    fake_gui.moveTo = lambda x, y: moved.append((x, y))
    fake_gui.screenshot = lambda: types.SimpleNamespace(
        save=lambda path: None)

    class FakeWindow:
        def __init__(self, title):
            self.title = title
            self.activated = False
            self.closed = False

        def activate(self):
            self.activated = True

        def close(self):
            self.closed = True

    windows = [FakeWindow("Alex - Notes"), FakeWindow("Browser")]
    fake_win = types.ModuleType("pygetwindow")
    fake_win.getAllTitles = lambda: [w.title for w in windows]
    fake_win.getWindowsWithTitle = lambda title: [
        w for w in windows if title.lower() in w.title.lower()]
    fake_win._windows = windows
    monkeypatch.setitem(sys.modules, "pyautogui", fake_gui)
    monkeypatch.setitem(sys.modules, "pygetwindow", fake_win)
    monkeypatch.setattr(desktop, "_find_backend",
                        lambda names: names[0])
    monkeypatch.setattr(desktop, "_has_display", lambda: True)
    return {"typed": typed, "pressed": pressed, "clicked": clicked,
            "moved": moved, "windows": windows}


def test_mocked_backend_lists_and_focuses_windows(fake_backends) -> None:
    listed = desktop.list_windows()
    assert listed["ok"] is True
    assert [w["title"] for w in listed["windows"]] == [
        "Alex - Notes", "Browser"]
    focused = desktop.focus_window("notes")
    assert focused["ok"] is True
    assert focused["title"] == "Alex - Notes"
    assert fake_backends["windows"][0].activated is True


def test_mocked_backend_reports_no_match(fake_backends) -> None:
    result = desktop.focus_window("nothing here")
    assert result["ok"] is False
    assert "no window matching" in result["error"]


def test_mocked_backend_keyboard_and_mouse(fake_backends) -> None:
    assert desktop.type_text("hi Alex")["typed_chars"] == 7
    assert desktop.press_key("ENTER")["key"] == "enter"
    assert desktop.click(100, 200, button="right")["ok"] is True
    assert desktop.move_mouse(3, 4)["ok"] is True
    assert fake_backends["typed"] == ["hi Alex"]
    assert fake_backends["pressed"] == ["enter"]
    assert fake_backends["clicked"] == [(100, 200, "right")]
    assert fake_backends["moved"] == [(3, 4)]


def test_mocked_backend_close_with_confirmation(fake_backends) -> None:
    result = desktop.close_window("Browser", confirm=True)
    assert result["ok"] is True
    assert fake_backends["windows"][1].closed is True

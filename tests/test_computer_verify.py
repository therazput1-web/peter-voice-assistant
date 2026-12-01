"""Self-verification tests (Phase 3, item 3B.12).

A computer step is verified against real state — file on disk,
window in the list, process alive — and a check that cannot run
(e.g. headless) fails honestly instead of passing.
"""

from __future__ import annotations

import os
import sys
import types

from peter.computer import desktop, verify


def test_verify_file_exists_and_content(tmp_path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("hello Alex\nsecond line\n", encoding="utf-8")
    ok, detail = verify.verify_file_exists(str(target))
    assert ok is True and "exists" in detail
    ok, _ = verify.verify_file_content(str(target), "hello Alex")
    assert ok is True
    ok, detail = verify.verify_file_content(str(target), "missing marker")
    assert ok is False and "does not contain" in detail
    ok, detail = verify.verify_file_exists(str(tmp_path / "nope.txt"))
    assert ok is False and "no file" in detail


def test_verify_file_exists_parses_path_from_reply(tmp_path) -> None:
    target = tmp_path / "page.html"
    target.write_text("<h1>Hi</h1>", encoding="utf-8")
    ok, _ = verify.verify_file_exists(None, f"HTML page saved to {target}.")
    assert ok is True
    ok, detail = verify.verify_file_exists(None, "nothing here")
    assert ok is False and "no file path" in detail


def test_verify_process_state_own_pid_and_dead_pid() -> None:
    ok, _ = verify.verify_process_state(os.getpid())
    assert ok is True
    ok, detail = verify.verify_process_state(999999)
    assert ok is False and "not running" in detail
    ok, detail = verify.verify_process_state(999999, should_exist=False)
    assert ok is True
    ok, detail = verify.verify_process_state(None)
    assert ok is False and "no pid" in detail


def test_verify_window_state_headless_cannot_verify(monkeypatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    ok, detail = verify.verify_window_state("Browser")
    assert ok is False
    assert "could not verify" in detail


def test_verify_window_state_with_fake_backend(monkeypatch) -> None:
    class FakeWindow:
        def __init__(self, title):
            self.title = title

    fake_win = types.ModuleType("pygetwindow")
    fake_win.getAllTitles = lambda: ["Alex - Notes", "Browser"]
    fake_win.getWindowsWithTitle = lambda title: [
        FakeWindow(t) for t in ("Alex - Notes", "Browser")
        if title.lower() in t.lower()]
    monkeypatch.setitem(sys.modules, "pygetwindow", fake_win)
    monkeypatch.setattr(desktop, "_find_backend",
                        lambda names: "pygetwindow")
    monkeypatch.setattr(desktop, "_has_display", lambda: True)
    ok, _ = verify.verify_window_state("notes")
    assert ok is True
    ok, detail = verify.verify_window_state("missing")
    assert ok is False and "not open" in detail
    ok, _ = verify.verify_window_state("missing", should_exist=False)
    assert ok is True


def test_verify_after_unknown_tool_falls_back() -> None:
    ok, _ = verify.verify_after("time", "It is 10:00.")
    assert ok is True
    ok, _ = verify.verify_after("time", "")
    assert ok is False
    ok, _ = verify.verify_after("time", "Sorry, that went wrong.")
    assert ok is False


def test_computer_verifiers_cover_the_computer_tools() -> None:
    verifiers = verify.computer_verifiers()
    assert set(verifiers) == {
        "coding_agent", "desktop_control", "browser_automation",
        "file_intelligence",
    }
    for name, fn in verifiers.items():
        assert callable(fn)


def test_verify_after_coding_agent_checks_the_file(tmp_path) -> None:
    target = tmp_path / "hello.py"
    target.write_text("print('hi')\n", encoding="utf-8")
    ok, _ = verify.verify_after(
        "coding_agent", f"Generated {target}.", {"path": str(target)})
    assert ok is True
    ok, detail = verify.verify_after(
        "coding_agent", "Generated /tmp/nope.py.", {"path": "/tmp/nope.py"})
    assert ok is False

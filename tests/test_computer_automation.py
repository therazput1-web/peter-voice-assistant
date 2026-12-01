"""Task automation builder tests (Phase 3, item 3B.11).

Record → save → replay, with per-step confirmation for write
steps and idempotent replays via run id. The runner is injected,
so no real tool ever runs here.
"""

from __future__ import annotations

import pytest

from peter.computer import automation
from peter.tools import get_tool


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "automations.json"
    monkeypatch.setenv("PETER_AUTOMATIONS_FILE", str(path))
    return str(path)


def _fake_runner(calls):
    def runner(tool_name, query):
        calls.append((tool_name, query))
        return f"{tool_name} said ok"
    return runner


def test_record_and_list_and_get(store) -> None:
    assert automation.record_task("morning", [
        {"tool": "time", "query": "what is the time"},
        {"tool": "quote", "query": "motivate me"},
    ])["ok"] is True
    listed = automation.list_tasks()
    assert listed["tasks"] == [{"name": "morning", "steps": 2}]
    got = automation.get_task("morning")
    assert got["ok"] is True
    assert got["task"]["steps"][0]["tool"] == "time"


def test_record_rejects_unknown_tool_and_bad_name(store) -> None:
    result = automation.record_task("morning", [
        {"tool": "no_such_tool", "query": "do it"}])
    assert result["ok"] is False
    assert "unknown tool" in result["error"]
    assert automation.record_task("", [
        {"tool": "time", "query": "what is the time"}])["ok"] is False
    assert automation.record_task("morning", [])["ok"] is False
    assert automation.get_task("missing")["ok"] is False


def test_replay_runs_read_steps(store) -> None:
    automation.record_task("morning", [
        {"tool": "time", "query": "what is the time"},
        {"tool": "quote", "query": "motivate me"},
    ])
    calls: list = []
    result = automation.replay_task("morning", _fake_runner(calls))
    assert result["ok"] is True
    assert result["replayed"] is True
    assert calls == [("time", "what is the time"),
                     ("quote", "motivate me")]
    assert all(r["status"] == "done" for r in result["results"])


def test_replay_skips_write_steps_without_confirmation(store) -> None:
    # "remember" is a write tool; without confirm it must not run.
    assert get_tool("remember") is not None
    assert get_tool("remember").read_only is False
    automation.record_task("mixed", [
        {"tool": "time", "query": "what is the time"},
        {"tool": "remember", "query": "remember that my colour is blue"},
    ])
    calls: list = []
    result = automation.replay_task("mixed", _fake_runner(calls))
    assert result["ok"] is True
    assert calls == [("time", "what is the time")]
    assert result["results"][1]["status"] == "skipped"
    assert "confirmation" in result["results"][1]["reply"]


def test_replay_confirms_write_steps_per_step(store) -> None:
    automation.record_task("mixed", [
        {"tool": "time", "query": "what is the time"},
        {"tool": "remember", "query": "remember that my colour is blue"},
    ])
    calls: list = []
    # Per-step confirmation: allow only the remember step.
    result = automation.replay_task(
        "mixed", _fake_runner(calls),
        confirm=lambda step: step["tool"] == "remember")
    assert calls == [("time", "what is the time"),
                     ("remember", "remember that my colour is blue")]
    assert all(r["status"] == "done" for r in result["results"])


def test_replay_with_same_run_id_is_idempotent(store) -> None:
    automation.record_task("morning", [
        {"tool": "time", "query": "what is the time"}])
    calls: list = []
    first = automation.replay_task(
        "morning", _fake_runner(calls), run_id="run-1")
    assert first["replayed"] is True and len(calls) == 1
    second = automation.replay_task(
        "morning", _fake_runner(calls), run_id="run-1")
    assert second["cached"] is True
    assert second["replayed"] is False
    assert len(calls) == 1  # nothing re-ran
    third = automation.replay_task(
        "morning", _fake_runner(calls), run_id="run-2")
    assert third["replayed"] is True and len(calls) == 2


def test_replay_failed_step_is_reported_not_a_crash(store) -> None:
    automation.record_task("broken", [
        {"tool": "time", "query": "what is the time"}])

    def boom(tool_name, query):
        raise RuntimeError("kaboom")

    result = automation.replay_task("broken", boom)
    assert result["ok"] is False
    assert result["results"][0]["status"] == "failed"
    assert "kaboom" in result["results"][0]["reply"]


def test_delete_task(store) -> None:
    automation.record_task("morning", [
        {"tool": "time", "query": "what is the time"}])
    assert automation.delete_task("morning")["ok"] is True
    assert automation.list_tasks()["tasks"] == []
    assert automation.delete_task("morning")["ok"] is False

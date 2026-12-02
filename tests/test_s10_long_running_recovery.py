"""Section 10, item 10.7 — long-running task recovery: tests.

The roadmap said crash recovery + run-supervised exist but
long-running recovery was never tested, and there was no
resumable-task record. Measured here:

- R1: the recorder writes after EVERY step — a handler running as
  step 2 already sees step 1 on disk with steps 2-3 pending.
- R2: a paused run saved to disk resumes in a FRESH loop to
  completion, with replies intact.
- R3: a REAL crash — a child process dies (``os._exit``) during
  step 2 of a 3-step task; the parent resumes the saved record in
  a new loop and the task completes. Only the in-flight step is
  lost; it re-runs from scratch.
- R4: a record naming a tool that no longer exists fails honestly
  instead of running a different tool.
- R5: a recorder that raises never breaks a run.
- R6: a record at a confirmation gate is restored as-is, never
  auto-resumed past the gate.

The sample user is fictional; no real personal data appears here.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from peter.agent import AgentLoop
from peter.resumable import (
    StepRecorder,
    load_record,
    restore_run,
    resume_saved,
    run_to_record,
    save_run,
)
from peter.tools.registry import Tool

ROOT = Path(__file__).resolve().parent.parent


class FakeCtx:
    """Minimal ctx (same shape as tests/test_agent_multistep.py)."""

    def __init__(self):
        self.said: list[str] = []
        self.lang = "en"
        self.project_root = "/tmp"
        self.config = None

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        from peter.strings import get as _tr

        return _tr(key, self.lang, **kwargs)


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done for {query}")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


def _three_step_tools(second_handler=None, third_handler=None):
    return [
        _tool("first", ("first",),
              handler=lambda ctx, q: ctx.say("first done")),
        _tool("second", ("second",),
              handler=second_handler or (lambda ctx, q: ctx.say("second done"))),
        _tool("third", ("third",),
              handler=third_handler or (lambda ctx, q: ctx.say("third done"))),
    ]


# --------------------------------------- R1: record written after each step

def test_r1_recorder_writes_after_every_step(tmp_path) -> None:
    """R1: while step 2 runs, the record on disk already holds
    step 1 (verified) with steps 2-3 pending."""
    record_path = tmp_path / "run.json"
    seen: dict = {}

    def _second(ctx, query):
        seen["record"] = json.loads(record_path.read_text(encoding="utf-8"))
        ctx.say("second done")

    loop = AgentLoop(
        ctx=FakeCtx(), auto_confirm=True, run_recorder=StepRecorder(record_path),
        tools=_three_step_tools(second_handler=_second),
    )
    run = loop.run("do first and second and third")
    assert run.status == "done"
    mid = seen["record"]
    assert [s["tool"] for s in mid["steps"]] == ["first"]
    assert mid["steps"][0]["verified"] is True
    assert mid["steps"][0]["reply"] == "first done"
    assert [name for name, _ in mid["pending"]] == ["second", "third"]
    final = json.loads(record_path.read_text(encoding="utf-8"))
    assert final["status"] == "done"
    assert [s["tool"] for s in final["steps"]] == ["first", "second", "third"]
    assert final["pending"] == []


# --------------------------- R2: paused run resumes in a fresh loop

def test_r2_paused_run_resumes_in_a_fresh_loop(tmp_path) -> None:
    """R2: pause mid-run, save, restore in a new loop, resume —
    the task completes with every reply intact."""
    record_path = tmp_path / "run.json"
    holder: dict = {}

    def _pause_after_first(ctx, query):
        ctx.say("first done")
        holder["loop"].pause()

    loop = AgentLoop(
        ctx=FakeCtx(), auto_confirm=True, run_recorder=StepRecorder(record_path),
        tools=[
            _tool("first", ("first",), handler=_pause_after_first),
            _tool("second", ("second",),
                  handler=lambda ctx, q: ctx.say("second done")),
            _tool("third", ("third",),
                  handler=lambda ctx, q: ctx.say("third done")),
        ],
    )
    holder["loop"] = loop
    run = loop.run("do first and second and third")
    assert run.status == "paused"
    assert [t.name for t, _ in run.pending] == ["second", "third"]

    fresh = AgentLoop(ctx=FakeCtx(), auto_confirm=True,
                      tools=_three_step_tools())
    resumed = resume_saved(record_path, fresh)
    assert resumed.status == "done"
    assert resumed.replies == ["first done", "second done", "third done"]
    assert [s.tool for s in resumed.steps] == ["first", "second", "third"]


# --------------------------- R3: real crash in a child process, resume

_CHILD_DRIVER = textwrap.dedent("""\
    import os
    import sys

    sys.path.insert(0, {root!r})

    from peter.agent import AgentLoop
    from peter.resumable import StepRecorder
    from peter.tools.registry import Tool


    class Ctx:
        def __init__(self):
            self.said = []
            self.lang = "en"
            self.project_root = "/tmp"
            self.config = None

        def say(self, text):
            self.said.append(str(text))

        def t(self, key, **kwargs):
            from peter.strings import get as _tr
            return _tr(key, self.lang, **kwargs)


    def _tool(name, handler):
        return Tool(name=name, description=name, keywords=(name,),
                    permissions=("read",), handler=handler)


    def _crash(ctx, query):
        # Simulate a crash DURING step 2: no cleanup, no record
        # update for this step — exactly what a real kill does.
        os._exit(1)


    loop = AgentLoop(
        ctx=Ctx(), auto_confirm=True,
        run_recorder=StepRecorder({record!r}),
        tools=[
            _tool("first", lambda ctx, q: ctx.say("first done")),
            _tool("second", _crash),
            _tool("third", lambda ctx, q: ctx.say("third done")),
        ],
    )
    loop.run("do first and second and third")
    """)


def test_r3_crash_mid_task_resumes_in_a_new_process(tmp_path) -> None:
    """R3: the child crashes during step 2 (exit code 1). The parent
    resumes the saved record in a fresh loop and the task completes
    — only the in-flight step was lost, and it re-runs from scratch."""
    record_path = tmp_path / "run.json"
    marker = tmp_path / "second_ran.txt"
    driver = tmp_path / "crash_driver.py"
    driver.write_text(
        _CHILD_DRIVER.format(root=str(ROOT), record=str(record_path)),
        encoding="utf-8",
    )
    crashed = subprocess.run(
        [sys.executable, str(driver)],
        capture_output=True, text=True, timeout=120,
    )
    assert crashed.returncode != 0  # the child really died mid-task

    record = load_record(record_path)
    assert [s["tool"] for s in record["steps"]] == ["first"]
    assert record["steps"][0]["verified"] is True
    assert [name for name, _ in record["pending"]] == ["second", "third"]

    def _second(ctx, query):
        marker.write_text("second ran on resume", encoding="utf-8")
        ctx.say("second done")

    fresh = AgentLoop(
        ctx=FakeCtx(), auto_confirm=True,
        tools=_three_step_tools(second_handler=_second),
    )
    resumed = resume_saved(record_path, fresh)
    assert resumed.status == "done"
    assert resumed.replies == ["first done", "second done", "third done"]
    assert marker.read_text(encoding="utf-8") == "second ran on resume"


# --------------------------- R4: unknown tool fails honestly

def test_r4_unknown_tool_in_record_fails_honestly(tmp_path) -> None:
    """R4: a record whose pending step names a tool that no longer
    exists is refused with the tool named — never silently swapped
    for a different tool."""
    record = {
        "record_version": 1,
        "query": "do first and second",
        "status": "paused",
        "clarification": "",
        "proposal": None,
        "latency_ms": 0.0,
        "steps": [{
            "tool": "first", "confidence": 1.0, "status": "done",
            "reply": "first done", "verified": True, "detail": "",
            "latency_ms": 0.0,
        }],
        "pending": [["gone_tool", 1.0]],
        "saved_at": "2026-12-02T00:00:00+00:00",
    }
    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True,
                     tools=_three_step_tools())
    run = restore_run(record, loop)
    assert run.status == "failed"
    assert "gone_tool" in run.clarification
    assert run.steps[0].reply == "first done"  # completed work preserved


def test_r4_corrupt_record_is_refused(tmp_path) -> None:
    """R4b: a missing file, bad JSON, or wrong version is refused,
    not guessed at."""
    missing = tmp_path / "missing.json"
    with pytest.raises(ValueError, match="no resumable record"):
        load_record(missing)
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupt"):
        load_record(bad)
    wrong = tmp_path / "wrong.json"
    wrong.write_text('{"record_version": 99, "query": "x"}',
                     encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported.*version"):
        load_record(wrong)


# --------------------------- R5: a failing recorder never breaks a run

def test_r5_failing_recorder_never_breaks_a_run() -> None:
    """R5: the recorder raises on every call; the run still
    completes normally."""
    def _boom(run):
        raise RuntimeError("disk full")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True, run_recorder=_boom,
                     tools=_three_step_tools())
    run = loop.run("do first and second and third")
    assert run.status == "done"
    assert len(run.steps) == 3


# --------------------------- R6: a gated record is never auto-resumed

def test_r6_gated_record_restores_as_is(tmp_path) -> None:
    """R6: a record stopped at awaiting_confirmation restores with
    its proposal intact — resume_saved does NOT run it past the
    gate."""
    record_path = tmp_path / "run.json"
    calls: list[str] = []

    def _save(ctx, query):
        calls.append(query)
        ctx.say("Note saved.")

    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=False, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=lambda ctx, q: ctx.say("It is 10:00.")),
        _tool("save_note", ("save a note",),
              permissions=("read", "write"), handler=_save),
    ])
    run = loop.run("tell me the time and save a note")
    assert run.status == "awaiting_confirmation"
    # The loop's own recorder is not set here, so save explicitly.
    save_run(run, record_path)

    fresh = AgentLoop(ctx=FakeCtx(), auto_confirm=False, tools=[
        _tool("time", ("tell me the time", "time"),
              handler=lambda ctx, q: ctx.say("It is 10:00.")),
        _tool("save_note", ("save a note",),
              permissions=("read", "write"), handler=_save),
    ])
    restored = resume_saved(record_path, fresh)
    assert restored.status == "awaiting_confirmation"
    assert restored.proposal is not None
    assert restored.proposal["tool"] == "save_note"
    assert calls == []  # the write never ran past the gate


def test_record_round_trip_preserves_steps_and_pending(tmp_path) -> None:
    """Round-trip: save -> load -> restore keeps steps, replies,
    pending and the proposal."""
    record_path = tmp_path / "run.json"
    loop = AgentLoop(ctx=FakeCtx(), auto_confirm=True,
                     tools=_three_step_tools())
    run = loop.run("do first and second and third")
    assert run.status == "done"
    save_run(run, record_path)
    record = load_record(record_path)
    assert record["record_version"] == 1
    assert record["query"] == "do first and second and third"
    restored = restore_run(record, loop)
    assert restored.status == "done"
    assert restored.replies == run.replies
    assert run_to_record(restored)["steps"] == run_to_record(run)["steps"]

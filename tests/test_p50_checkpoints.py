"""PETER 5.0 Section 10, item 10.18 — task checkpoints.

A multi-step task records progress after each step to a local
store (``peter/checkpoints.py``) and can resume from the last
checkpoint after an interruption. Recording uses the loop's
existing ``run_recorder`` hook (10.7); resuming rebuilds the run
and continues its pending steps.

Safety: a run that stopped at a confirmation or PIN gate is never
resumed past the gate, and a pending tool that no longer resolves
is recorded as a failed step, never silently dropped or executed.
"""

import json

import pytest

from peter.agent import AgentLoop
from peter.checkpoints import Checkpoint, CheckpointStore
from peter.tools.registry import Tool


class FakeCtx:
    """Minimal ctx: records what handlers say, answers t() plainly."""

    def __init__(self):
        self.said: list[str] = []
        self.config = None
        self.project_root = "/tmp"

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key + (f" {kwargs}" if kwargs else "")


def _tool(name, keywords, permissions=("read",), handler=None):
    def _default(ctx, query):
        ctx.say(f"{name} done for {query}")

    return Tool(name=name, description=f"{name} tool", keywords=keywords,
                permissions=permissions, handler=handler or _default)


def _tools():
    return [_tool("time", ("time",)),
            _tool("joke", ("joke",)),
            _tool("date", ("date",))]


# --- store ------------------------------------------------------------------


def test_save_load_roundtrip(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    checkpoint = Checkpoint(
        task_id="task-1", query="tell me the time", status="paused",
        completed=[{"tool": "time", "confidence": 0.9, "status": "done",
                    "reply": "It is 06:30 PM.", "verified": True,
                    "detail": "ok", "latency_ms": 1.0}],
        pending=[{"tool": "joke", "confidence": 0.9}])
    path = store.save(checkpoint)
    assert path.name == "task-1.json"
    loaded = store.load("task-1")
    assert loaded is not None
    assert loaded.query == "tell me the time"
    assert loaded.status == "paused"
    assert [s["tool"] for s in loaded.completed] == ["time"]
    assert [p["tool"] for p in loaded.pending] == ["joke"]
    assert store.list_tasks() == ["task-1"]


def test_load_missing_or_corrupt_returns_none(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    assert store.load("nope") is None
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    assert store.load("bad") is None
    (tmp_path / "empty.json").write_text("[]", encoding="utf-8")
    assert store.load("empty") is None


def test_delete_and_invalid_task_id(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(task_id="task-1", query="x", status="done"))
    assert store.delete("task-1") is True
    assert store.delete("task-1") is False
    assert store.list_tasks() == []
    with pytest.raises(ValueError):
        store.save(Checkpoint(task_id="../evil", query="x", status="done"))
    with pytest.raises(ValueError):
        store.save(Checkpoint(task_id="has space", query="x", status="done"))


def test_recorder_chains_with_next_recorder(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    forwarded = []
    recorder = store.recorder("task-1", next_recorder=forwarded.append)
    loop = AgentLoop(ctx=FakeCtx(), tools=_tools(), auto_confirm=True,
                     run_recorder=recorder)
    run = loop.run("tell me the time")
    assert run.status == "done"
    assert len(forwarded) >= 1  # the existing recorder still ran
    loaded = store.load("task-1")
    assert loaded is not None and loaded.status == "done"
    assert loaded.pending == []


# --- resume after interruption ----------------------------------------------


def test_resume_after_interruption_completes_the_task(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    loop = AgentLoop(ctx=FakeCtx(), tools=_tools(), auto_confirm=True,
                     run_recorder=store.recorder("task-1"),
                     checkpoint_store=store)

    def _pausing_joke(ctx, query):
        loop.pause()  # interruption mid-run: the loop stops after this step
        ctx.say("joke done")

    loop.tools[1] = _tool("joke", ("joke",), handler=_pausing_joke)
    run = loop.run("tell me the time and tell me a joke and tell me the date")
    assert run.status == "paused"
    assert [s.tool for s in run.steps] == ["time", "joke"]
    assert [t.name for t, _ in run.pending] == ["date"]

    # The checkpoint on disk holds exactly that boundary.
    checkpoint = store.load("task-1")
    assert checkpoint is not None and checkpoint.status == "paused"
    assert [s["tool"] for s in checkpoint.completed] == ["time", "joke"]
    assert [p["tool"] for p in checkpoint.pending] == ["date"]

    # A NEW loop instance (a restart) resumes from the checkpoint.
    loop2 = AgentLoop(ctx=FakeCtx(), tools=_tools(), auto_confirm=True,
                      checkpoint_store=store)
    resumed = loop2.resume_checkpoint("task-1")
    assert resumed is not None
    assert resumed.status == "done"
    assert [s.tool for s in resumed.steps] == ["time", "joke", "date"]
    assert all(s.verified for s in resumed.steps)
    assert resumed.replies == ["time done for tell me the time",
                               "joke done",
                               "date done for tell me the date"]
    # The checkpoint now says done with nothing pending.
    assert store.load("task-1").status == "done"
    assert store.load("task-1").pending == []


def test_resume_unknown_task_or_no_store_returns_none(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    loop = AgentLoop(ctx=FakeCtx(), tools=_tools(), auto_confirm=True,
                     checkpoint_store=store)
    assert loop.resume_checkpoint("nope") is None
    loop_no_store = AgentLoop(ctx=FakeCtx(), tools=_tools(),
                              auto_confirm=True)
    assert loop_no_store.resume_checkpoint("task-1") is None


def test_resume_completed_run_returns_it_unchanged(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    loop = AgentLoop(ctx=FakeCtx(), tools=_tools(), auto_confirm=True,
                     run_recorder=store.recorder("task-1"),
                     checkpoint_store=store)
    run = loop.run("tell me the time")
    assert run.status == "done"
    resumed = loop.resume_checkpoint("task-1")
    assert resumed is not None and resumed.status == "done"
    assert [s.tool for s in resumed.steps] == ["time"]


def test_resume_never_skips_a_confirmation_gate(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    calls = {"n": 0}

    def _remember(ctx, query):
        calls["n"] += 1
        ctx.say("remembered")

    loop = AgentLoop(ctx=FakeCtx(), tools=[
        _tool("time", ("time",)),
        _tool("remember", ("remember",),
              permissions=("read", "write"), handler=_remember),
    ], run_recorder=store.recorder("task-1"),
        checkpoint_store=store)
    run = loop.run("tell me the time and remember that my favourite colour is blue")
    assert run.status == "awaiting_confirmation"
    assert calls["n"] == 0  # the write step never executed
    resumed = loop.resume_checkpoint("task-1")
    assert resumed is not None
    assert resumed.status == "awaiting_confirmation"
    assert calls["n"] == 0  # resuming did not skip the gate
    # The proposal is still waiting (the write step is the proposal,
    # not a pending step — nothing follows it in the plan).
    assert resumed.proposal is not None
    assert resumed.proposal["tool"] == "remember"


def test_resume_records_unresolvable_tool_as_failed(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(
        task_id="task-1",
        query="tell me the time and tell me a joke",
        status="paused", completed=[],
        pending=[{"tool": "ghost-tool", "confidence": 1.0},
                 {"tool": "joke", "confidence": 0.9}]))
    loop = AgentLoop(ctx=FakeCtx(), tools=_tools(), auto_confirm=True,
                     checkpoint_store=store)
    resumed = loop.resume_checkpoint("task-1")
    assert resumed is not None
    assert resumed.status == "done"
    by_tool = {s.tool: s for s in resumed.steps}
    assert by_tool["ghost-tool"].status == "failed"
    assert "no longer available" in by_tool["ghost-tool"].detail
    assert by_tool["joke"].verified is True


def test_checkpoint_file_is_plain_json(tmp_path) -> None:
    store = CheckpointStore(tmp_path)
    store.save(Checkpoint(task_id="task-1", query="x", status="done"))
    raw = json.loads((tmp_path / "task-1.json").read_text(encoding="utf-8"))
    assert raw["task_id"] == "task-1" and raw["status"] == "done"

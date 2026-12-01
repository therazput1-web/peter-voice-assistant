"""Phase 7 workflow tests (3H.60).

Validation, conditions, confirmation gating for write steps, and
idempotent re-runs (same run_id never re-executes).
"""


import pytest

from peter.workflows import (
    WorkflowRunner,
    list_workflows,
    load_workflow,
    save_workflow,
    validate_workflow,
)


def _read_only_workflow():
    return {
        "name": "say-hello",
        "description": "Say hello, then the time.",
        "steps": [
            {"tool": "hello", "args": {}},
            {"tool": "time", "args": {}},
        ],
    }


def _fake_call(calls):
    def call_tool(name, args, ctx):
        calls.append(name)
        return f"{name} replied"
    return call_tool


def test_validate_accepts_good_workflow() -> None:
    assert validate_workflow(_read_only_workflow()) == []


def test_validate_rejects_unknown_tool_bad_name_and_bad_condition() -> None:
    bad = {"name": "Bad Name", "steps": [{"tool": "nope", "args": {}}]}
    errors = validate_workflow(bad)
    assert any("name" in e for e in errors)
    assert any("nope" in e for e in errors)
    bad2 = {"name": "ok-name", "steps": [
        {"tool": "hello", "args": {},
         "condition": {"wrong": "x"}}]}
    assert validate_workflow(bad2)
    assert validate_workflow({"name": "ok-name", "steps": []})


def test_save_load_list_roundtrip(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    path = save_workflow(_read_only_workflow())
    assert path.name == "say-hello.json"
    assert load_workflow("say-hello")["description"].startswith("Say hello")
    assert [w["name"] for w in list_workflows()] == ["say-hello"]
    with pytest.raises(ValueError):
        save_workflow({"name": "bad", "steps": [{"tool": "nope"}]})
    with pytest.raises(FileNotFoundError):
        load_workflow("missing")


def test_runner_runs_read_only_steps(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE", str(tmp_path / "runs.json"))
    calls = []
    runner = WorkflowRunner(call_tool=_fake_call(calls))
    record = runner.run(_read_only_workflow(), run_id="run-1")
    assert record["status"] == "done"
    assert record["run_id"] == "run-1"
    assert [s["tool"] for s in record["steps"]] == ["hello", "time"]
    assert calls == ["hello", "time"]


def test_runner_replay_returns_first_result_without_rerunning(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE", str(tmp_path / "runs.json"))
    calls = []
    runner = WorkflowRunner(call_tool=_fake_call(calls))
    first = runner.run(_read_only_workflow(), run_id="run-2")
    second = runner.run(_read_only_workflow(), run_id="run-2")
    assert second["replayed"] is True
    assert second["steps"] == first["steps"]
    assert calls == ["hello", "time"]  # executed once only


def test_runner_write_steps_need_confirmation(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE", str(tmp_path / "runs.json"))
    workflow = {"name": "do-stuff", "description": "",
                "steps": [{"tool": "remember", "args": {}}]}
    calls = []
    runner = WorkflowRunner(call_tool=_fake_call(calls))
    pending = runner.run(workflow, run_id="run-3")
    assert pending["status"] == "awaiting_confirmation"
    assert calls == []  # nothing executed
    done = runner.run(workflow, run_id="run-3", confirmed=True)
    assert done["status"] == "done"
    assert calls == ["remember"]


def test_runner_condition_skips_step(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE", str(tmp_path / "runs.json"))
    workflow = {"name": "cond", "description": "", "steps": [
        {"tool": "hello", "args": {}},
        {"tool": "time", "args": {},
         "condition": {"result_contains": "never-matches"}},
        {"tool": "date", "args": {},
         "condition": {"result_contains": "hello replied"}},
    ]}
    calls = []
    runner = WorkflowRunner(call_tool=_fake_call(calls))
    record = runner.run(workflow, run_id="run-4")
    statuses = [(s["tool"], s["status"]) for s in record["steps"]]
    assert statuses == [("hello", "done"), ("time", "skipped"),
                        ("date", "done")]
    assert calls == ["hello", "date"]


def test_runner_idempotency_via_store(tmp_path, monkeypatch) -> None:
    from peter.store import PeterStore

    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE", str(tmp_path / "runs.json"))
    store = PeterStore(str(tmp_path / "peter.db"))
    calls = []
    runner = WorkflowRunner(store=store, call_tool=_fake_call(calls))
    runner.run(_read_only_workflow(), run_id="run-5")
    assert store.idempotency_seen("workflow", "run-5") is True
    assert store.claim_idempotency_key("workflow", "run-5") is False

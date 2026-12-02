"""PETER 5.0 Section 10, item 10.16 — dependency-aware workflows.

Workflows (``peter/workflows.py``) already had ordered steps and a
``condition`` gate, but no dependency-awareness: a step always ran
in listed order, and a failed step was recorded ``"done"`` with a
``"failed: ..."`` reply, so nothing downstream could tell it had
failed. Now:

- A step may declare ``"depends_on": ["label", ...]``. Steps run
  in dependency order (stable topological sort — listed order is
  kept among ready steps), a step runs only after every dependency
  completed, and a step whose dependency failed, was skipped or
  was blocked is reported ``"blocked"`` with the reason and never
  executes. Blocking cascades.
- A handler failure is a real ``"failed"`` step (and a ``"failed"``
  run), not a ``"done"`` step with a failure reply.
- Unknown dependency labels, duplicate labels and dependency
  cycles are validation errors, not runtime surprises.
"""

import pytest

from peter.workflows import (
    WorkflowRunner,
    execution_order,
    validate_workflow,
)


def _runner(tmp_path, monkeypatch, calls, fail=None):
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE", str(tmp_path / "runs.json"))

    def call_tool(name, args, ctx):
        calls.append(name)
        if fail is not None and name in fail:
            raise RuntimeError(f"{name} is down")
        return f"{name} replied"

    return WorkflowRunner(call_tool=call_tool)


def _wf(steps, name="dep-wf"):
    return {"name": name, "description": "", "steps": steps}


# --- execution_order --------------------------------------------------------


def test_order_without_dependencies_is_listed_order() -> None:
    data = _wf([{"tool": "hello", "args": {}},
                {"tool": "time", "args": {}},
                {"tool": "date", "args": {}}])
    assert execution_order(data) == [0, 1, 2]


def test_dependency_listed_later_runs_first() -> None:
    data = _wf([
        {"tool": "date", "args": {}, "label": "report",
         "depends_on": ["greet"]},
        {"tool": "hello", "args": {}, "label": "greet"},
    ])
    assert execution_order(data) == [1, 0]


def test_diamond_dependency_order_is_stable() -> None:
    data = _wf([
        {"tool": "date", "args": {}, "label": "d",
         "depends_on": ["b", "c"]},
        {"tool": "time", "args": {}, "label": "b", "depends_on": ["a"]},
        {"tool": "joke", "args": {}, "label": "c", "depends_on": ["a"]},
        {"tool": "hello", "args": {}, "label": "a"},
    ])
    assert execution_order(data) == [3, 1, 2, 0]


# --- validation -------------------------------------------------------------


def test_validate_rejects_unknown_dependency() -> None:
    data = _wf([{"tool": "hello", "args": {}, "label": "a",
                 "depends_on": ["ghost"]}])
    errors = validate_workflow(data)
    assert any("ghost" in e for e in errors)


def test_validate_rejects_duplicate_labels() -> None:
    data = _wf([{"tool": "hello", "args": {}, "label": "same"},
                {"tool": "time", "args": {}, "label": "same",
                 "depends_on": ["same"]}])
    errors = validate_workflow(data)
    assert any("duplicate" in e for e in errors)


def test_validate_rejects_cycles_and_self_dependency() -> None:
    cyclic = _wf([
        {"tool": "hello", "args": {}, "label": "a", "depends_on": ["b"]},
        {"tool": "time", "args": {}, "label": "b", "depends_on": ["a"]},
    ])
    assert any("cycle" in e for e in validate_workflow(cyclic))
    selfie = _wf([{"tool": "hello", "args": {}, "label": "a",
                   "depends_on": ["a"]}])
    assert any("cycle" in e for e in validate_workflow(selfie))


def test_validate_rejects_malformed_depends_on() -> None:
    bad = _wf([{"tool": "hello", "args": {}, "depends_on": "greet"}])
    assert validate_workflow(bad)
    bad2 = _wf([{"tool": "hello", "args": {}, "depends_on": ["a", 3]}])
    assert validate_workflow(bad2)


def test_validate_accepts_good_dependency_workflow() -> None:
    data = _wf([
        {"tool": "date", "args": {}, "label": "report",
         "depends_on": ["greet"]},
        {"tool": "hello", "args": {}, "label": "greet"},
    ])
    assert validate_workflow(data) == []


# --- runner -----------------------------------------------------------------


def test_runner_runs_dependencies_first_even_when_listed_later(
        tmp_path, monkeypatch) -> None:
    calls: list[str] = []
    runner = _runner(tmp_path, monkeypatch, calls)
    record = runner.run(_wf([
        {"tool": "date", "args": {}, "label": "report",
         "depends_on": ["greet"]},
        {"tool": "hello", "args": {}, "label": "greet"},
    ]), run_id="dep-1")
    assert record["status"] == "done"
    assert calls == ["hello", "date"]  # dependency first, listed order second
    assert [s["tool"] for s in record["steps"]] == ["hello", "date"]


def test_runner_failed_dependency_blocks_dependent(tmp_path, monkeypatch) -> None:
    calls: list[str] = []
    runner = _runner(tmp_path, monkeypatch, calls, fail={"hello"})
    record = runner.run(_wf([
        {"tool": "hello", "args": {}, "label": "greet"},
        {"tool": "time", "args": {}, "label": "when",
         "depends_on": ["greet"]},
        {"tool": "date", "args": {}, "label": "report",
         "depends_on": ["when"]},
    ]), run_id="dep-2")
    assert record["status"] == "failed"
    statuses = [(s["tool"], s["status"]) for s in record["steps"]]
    assert statuses == [("hello", "failed"), ("time", "blocked"),
                        ("date", "blocked")]
    # Blocked steps never executed; the failure cascaded.
    assert calls == ["hello"]
    blocked = record["steps"][1]
    assert "greet" in blocked["reason"] and "failed" in blocked["reason"]


def test_runner_skipped_dependency_blocks_dependent(tmp_path, monkeypatch) -> None:
    calls: list[str] = []
    runner = _runner(tmp_path, monkeypatch, calls)
    record = runner.run(_wf([
        {"tool": "hello", "args": {}, "label": "greet"},
        {"tool": "time", "args": {}, "label": "when",
         "condition": {"result_contains": "never-matches"}},
        {"tool": "date", "args": {}, "label": "report",
         "depends_on": ["when"]},
    ]), run_id="dep-3")
    statuses = [(s["tool"], s["status"]) for s in record["steps"]]
    assert statuses == [("hello", "done"), ("time", "skipped"),
                        ("date", "blocked")]
    assert calls == ["hello"]  # the blocked step never ran
    assert "skipped" in record["steps"][2]["reason"]


def test_runner_condition_still_uses_last_executed_reply(
        tmp_path, monkeypatch) -> None:
    # Unchanged semantics: a skipped step does not overwrite the
    # previous reply, so a later condition still sees the last
    # step that actually ran.
    calls: list[str] = []
    runner = _runner(tmp_path, monkeypatch, calls)
    record = runner.run(_wf([
        {"tool": "hello", "args": {}, "label": "greet"},
        {"tool": "time", "args": {}, "label": "when",
         "condition": {"result_contains": "never-matches"}},
        {"tool": "date", "args": {}, "label": "report",
         "condition": {"result_contains": "hello replied"}},
    ]), run_id="dep-4")
    assert [(s["tool"], s["status"]) for s in record["steps"]] == [
        ("hello", "done"), ("time", "skipped"), ("date", "done")]
    assert calls == ["hello", "date"]


def test_runner_failed_step_marks_run_failed(tmp_path, monkeypatch) -> None:
    calls: list[str] = []
    runner = _runner(tmp_path, monkeypatch, calls, fail={"time"})
    record = runner.run(_wf([
        {"tool": "hello", "args": {}},
        {"tool": "time", "args": {}},
    ]), run_id="dep-5")
    assert record["status"] == "failed"
    assert record["steps"][1]["status"] == "failed"
    assert record["steps"][1]["reply"].startswith("failed: ")


def test_runner_invalid_dependency_workflow_is_rejected(
        tmp_path, monkeypatch) -> None:
    calls: list[str] = []
    runner = _runner(tmp_path, monkeypatch, calls)
    with pytest.raises(ValueError, match="unknown step"):
        runner.run(_wf([
            {"tool": "hello", "args": {}, "depends_on": ["ghost"]},
        ]), run_id="dep-6")
    assert calls == []


def test_real_handler_runs_against_the_runner_context(
        tmp_path, monkeypatch) -> None:
    """10.16 regression: the runner's context must be complete.

    Handlers read ``ctx.lang`` and ``ctx.config`` (display_name,
    assistant_name, ...). Before this fix the runner's minimal ctx
    lacked both, so a real handler (e.g. ``hello``) always failed
    with AttributeError — and the old "failed: ..." reply masked it
    as a "done" step, so the dashboard workflow test passed on a
    fake success. Now the step genuinely runs.
    """
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_WORKFLOW_RUNS_FILE",
                       str(tmp_path / "runs.json"))
    runner = WorkflowRunner()  # no injected call_tool: the real path
    record = runner.run(
        _wf([{"tool": "hello", "args": {}}]), confirmed=True)
    assert record["status"] == "done"
    assert record["steps"][0]["status"] == "done"
    assert record["steps"][0]["reply"]

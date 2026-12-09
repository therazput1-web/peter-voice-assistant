"""Per-prompt timeout tests (PETER 6.0 Phase 6).

A hanging prompt must never stall the whole benchmark: each attempt
runs in a worker thread with a configurable timeout, times out as a
distinct failed record (``detail == "timeout"``, ``timed_out: true``,
latency capped at the timeout), and the run continues with the next
prompt. Tests use sub-second timeouts so the file stays fast; no live
model, no network, no real Assistant.
"""

import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import evals.benchmarks.run_benchmark as rb  # noqa: E402
from evals.benchmarks.run_benchmark import (  # noqa: E402
    DEFAULT_PROMPT_TIMEOUT_S,
    PROMPT_TIMEOUT_ENV_VAR,
    main,
    resolve_prompt_timeout,
    run,
    run_prompt,
)


class _BaseStub:
    """Minimal stand-in for Assistant with a silent ``say``."""

    def __init__(self) -> None:
        self.say = lambda *_args: None  # noqa: E731
        self._last_route_ms = 0.5
        self._last_llm_ms = 0.0
        self.store = object()


class SlowAssistant(_BaseStub):
    """Never answers within the test timeout (sleeps 1 s per call)."""

    def handle(self, query: str) -> None:
        time.sleep(1.0)
        self.say("too late")


class FastAssistant(_BaseStub):
    """Answers immediately with a canned reply."""

    def __init__(self, replies: dict[str, str]) -> None:
        super().__init__()
        self.replies = replies

    def handle(self, query: str) -> None:
        self.say(self.replies.get(query, ""))


class SlowThenFastAssistant(_BaseStub):
    """Hangs on the first call only, then answers immediately."""

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def handle(self, query: str) -> None:
        self.calls += 1
        if self.calls == 1:
            time.sleep(1.0)
        self.say("The answer is 540.")


def _prompt(prompt_id: str = "b04", text: str = "calculate 45 * 12") -> dict:
    return {"id": prompt_id, "category": "arithmetic", "mode": "contains",
            "expected": ["540"], "prompt": text}


def test_default_timeout_is_120_seconds() -> None:
    assert DEFAULT_PROMPT_TIMEOUT_S == 120.0
    assert resolve_prompt_timeout() == 120.0


def test_env_var_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PROMPT_TIMEOUT_ENV_VAR, "0.25")
    assert resolve_prompt_timeout() == 0.25


def test_cli_flag_wins_over_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PROMPT_TIMEOUT_ENV_VAR, "0.25")
    assert resolve_prompt_timeout(0.5) == 0.5


def test_invalid_timeout_values_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError):
        resolve_prompt_timeout(0)
    with pytest.raises(ValueError):
        resolve_prompt_timeout(-1)
    monkeypatch.setenv(PROMPT_TIMEOUT_ENV_VAR, "not-a-number")
    with pytest.raises(ValueError):
        resolve_prompt_timeout()
    monkeypatch.setenv(PROMPT_TIMEOUT_ENV_VAR, "0")
    with pytest.raises(ValueError):
        resolve_prompt_timeout()


def test_slow_assistant_times_out_with_distinct_marker() -> None:
    result = run_prompt(SlowAssistant(), _prompt(), runs=3, timeout_s=0.2)
    assert result["passed"] is False
    assert result["pass_fraction"] == "0/3"
    assert len(result["attempts"]) == 3
    for attempt in result["attempts"]:
        assert attempt["timed_out"] is True
        assert attempt["detail"] == "timeout"
        assert attempt["passed"] is False
        # Latency is capped at the timeout, not the 1 s sleep.
        assert attempt["latency_ms"] <= 210.0
        assert attempt["latency_ms"] >= 190.0


def test_runner_continues_after_timeout() -> None:
    """A hanging prompt costs ~one timeout, then the next prompt runs."""
    started = time.monotonic()
    slow = run_prompt(SlowAssistant(), _prompt("slow"), runs=1, timeout_s=0.2)
    assert slow["attempts"][0]["timed_out"] is True
    fast = run_prompt(
        FastAssistant({"calculate 45 * 12": "The answer is 540."}),
        _prompt(), runs=1, timeout_s=0.2)
    assert fast["passed"] is True
    assert fast["attempts"][0]["timed_out"] is False
    # The slow prompt took ~0.2 s, not the 1 s its handler sleeps.
    assert time.monotonic() - started < 5.0


def test_fast_assistant_unaffected_by_timeout() -> None:
    stub = FastAssistant({"calculate 45 * 12": "The answer is 540."})
    result = run_prompt(stub, _prompt(), runs=3, timeout_s=0.2)
    assert result["passed"] is True
    assert result["pass_fraction"] == "3/3"
    for attempt in result["attempts"]:
        assert attempt["timed_out"] is False
        assert attempt["detail"] == "all expected present"
        assert attempt["latency_ms"] < 200.0


def test_timeout_is_per_attempt_not_per_prompt() -> None:
    """First attempt hangs and times out; the retry answers and passes."""
    result = run_prompt(SlowThenFastAssistant(), _prompt(), runs=3,
                        timeout_s=0.2)
    assert result["attempts"][0]["timed_out"] is True
    assert result["attempts"][0]["detail"] == "timeout"
    assert result["attempts"][1]["timed_out"] is False
    assert result["attempts"][1]["passed"] is True
    assert result["attempts"][2]["timed_out"] is False
    # Majority pass (2/3) even though one attempt timed out.
    assert result["passed"] is True
    assert result["pass_fraction"] == "2/3"


def test_agent_loop_prompt_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """The timeout wraps the AgentLoop path too, not just handle()."""
    import peter.agent

    class SlowLoop:
        def __init__(self, **kwargs: object) -> None:
            pass

        def run(self, query: str) -> object:
            time.sleep(1.0)
            raise AssertionError("must not return before the timeout")

    monkeypatch.setattr(peter.agent, "AgentLoop", SlowLoop)
    prompt = dict(_prompt("ms01", "what is the time and what is the date"))
    prompt["agent_loop"] = True
    result = run_prompt(_BaseStub(), prompt, runs=1, timeout_s=0.2)
    assert result["passed"] is False
    attempt = result["attempts"][0]
    assert attempt["timed_out"] is True
    assert attempt["detail"] == "timeout"
    assert attempt["latency_ms"] <= 210.0


def test_run_end_to_end_with_slow_and_fast_prompts(
        monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Through the real ``run()`` entry point: a slow prompt fails
    with a timeout record and the fast prompt still passes."""
    profile_dir = tmp_path / "profile"
    project_dir = tmp_path / "project"
    profile_dir.mkdir()
    project_dir.mkdir()
    assistant = SlowThenFastAssistant()
    # First call (slow prompt) hangs; second call (fast prompt) answers.
    monkeypatch.setattr(
        rb, "make_assistant",
        lambda no_llm: (assistant, (str(profile_dir), str(project_dir))))
    prompts = [_prompt("slow", "calculate 45 * 12"),
               _prompt("fast", "calculate 45 * 12")]
    report = run(prompts, runs=1, timeout_s=0.2)
    assert report["prompt_timeout_s"] == 0.2
    slow_result, fast_result = report["results"]
    assert slow_result["attempts"][0]["timed_out"] is True
    assert slow_result["attempts"][0]["detail"] == "timeout"
    assert slow_result["passed"] is False
    assert fast_result["passed"] is True
    assert fast_result["attempts"][0]["timed_out"] is False
    assert report["summary"]["passed_prompts"] == 1
    assert "timeout" in " ".join(report["notes"])


def test_main_cli_flag_end_to_end(monkeypatch: pytest.MonkeyPatch,
                                  tmp_path, capsys) -> None:
    """Through the real ``main()`` CLI: ``--prompt-timeout`` is
    honoured and a hanging prompt does not stall the CLI."""
    prompts_path = tmp_path / "prompts.json"
    prompts_path.write_text(json.dumps(
        [_prompt("slow", "calculate 45 * 12")]), encoding="utf-8")
    profile_dir = tmp_path / "profile"
    project_dir = tmp_path / "project"
    profile_dir.mkdir()
    project_dir.mkdir()
    monkeypatch.setattr(
        rb, "make_assistant",
        lambda no_llm: (SlowAssistant(), (str(profile_dir), str(project_dir))))
    started = time.monotonic()
    # Phase 13 close-out: main() runs the benchmark under a supervisor
    # that re-execs it as a child subprocess, so capsys cannot see the
    # child's stdout. --no-supervisor runs the worker in-process; the
    # supervisor path itself is covered by test_p60_phase13_segfault.py.
    rc = main(["--prompts", str(prompts_path), "--runs", "1",
               "--prompt-timeout", "0.2", "--no-report", "--no-supervisor"])
    assert rc == 0
    assert time.monotonic() - started < 10.0
    out = capsys.readouterr().out
    assert "Prompts: 1 attempted" in out

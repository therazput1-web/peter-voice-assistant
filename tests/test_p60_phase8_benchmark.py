"""PETER 6.0 Phase 8, workstream C — benchmark harness shutdown error
+ rw17 "snooze" flakiness.

Task 1 — shutdown stdin error. A handler that asks a follow-up
(quiz mode, "search" with no topic, ...) calls ``Assistant.listen``
-> ``input()``, which blocks forever on an open stdin pipe. The
per-attempt timeout abandoned the worker thread, and at interpreter
shutdown CPython could not acquire the stdin buffer lock held by
that thread: "Fatal Python error: _enter_buffered_busy: could not
acquire lock for <_io.BufferedReader name='<stdin>'> ... possibly
due to daemon threads" (SIGABRT, exit -6) — reproduced 9 Dec 2026
with rw26/rw42 ("start a quiz") at a 5 s timeout. The fix is in
``make_assistant``: ``assistant.listen`` returns "" (mirroring the
Telegram-mode ask short-circuit), so no worker thread can ever
touch stdin. A join/cancel cannot fix this — no API unblocks a
thread stuck in a blocking stdin read — so the stdin touch itself
had to go.

Task 2 — rw17 flakiness. rw17 ("snooze", expected "snooze") passed
in subset runs and failed in full runs
(``benchmark-2026-12-09-021623.json``: reply "Okay, I will remind
you again in 5 minutes.", missing=snooze). Root cause: the reply
depended on the shared ``Assistant._last_fired`` registry. Timer
prompts earlier in the run (of27 3 min, mt18 4 min, fc01 2 min,
fc02/ns77/ns78 5 min) fire mid-run on daemon threads and set
``_last_fired``; with it unset the reply was "There is nothing to
snooze right now." (contains "snooze"), with it set the reply was
the bare confirmation (no "snooze") — the feature working was
exactly what failed the prompt. Two fixes: the English
``alarm_snoozed`` string now names the action ("Okay, snoozed — I
will remind you again in {label}."), and ``run_prompt`` only
collects ``say`` calls from the attempt's own worker thread, so a
timer/alarm/snooze fire callback can no longer inject its
"Reminder: ..." line into whatever prompt happens to be running
(and be scored as that prompt's reply).

No microphone, speaker, model or internet is needed: the assistant
runs in text mode on temp dirs, ``--no-llm``.
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import (  # noqa: E402
    _BENCH_ENV_VARS,
    make_assistant,
    run_prompt,
)

RW17 = {
    "id": "rw17",
    "category": "real_world_workflows",
    "mode": "contains",
    "expected": ["snooze"],
    "prompt": "snooze",
}
RW26 = {
    "id": "rw26",
    "category": "real_world_workflows",
    "mode": "contains",
    "expected": ["quiz"],
    "prompt": "start a quiz",
}


class _BlockingStdin:
    """A stdin that fails loudly if anything reads it.

    ``input()`` on an open pipe blocks forever; on this object it
    raises at once, so a test that touches stdin fails instead of
    hanging the suite.
    """

    def readline(self, *args, **kwargs):
        raise AssertionError("benchmark attempt touched stdin")

    def read(self, *args, **kwargs):
        raise AssertionError("benchmark attempt touched stdin")


def _assistant():
    saved_env = {key: os.environ.get(key) for key in _BENCH_ENV_VARS}
    assistant, temp_dirs = make_assistant(no_llm=True)
    return assistant, temp_dirs, saved_env


def _cleanup(temp_dirs, saved_env) -> None:
    for tmp in temp_dirs:
        shutil.rmtree(tmp, ignore_errors=True)
    for key, value in saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def test_rw17_passes_when_nothing_fired() -> None:
    """rw17 with ``_last_fired`` unset (the subset-run case)."""
    assistant, temp_dirs, saved_env = _assistant()
    try:
        assert assistant._last_fired is None
        result = run_prompt(assistant, RW17, runs=1, timeout_s=10)
        assert result["passed"] is True
        assert "snooze" in result["attempts"][0]["reply"].lower()
    finally:
        _cleanup(temp_dirs, saved_env)


def test_rw17_passes_when_a_timer_fired_earlier() -> None:
    """rw17 with ``_last_fired`` set (the full-run case).

    Before the fix this failed: the reply was "Okay, I will remind
    you again in 5 minutes." with no "snooze" in it.
    """
    assistant, temp_dirs, saved_env = _assistant()
    try:
        # What a timer/alarm fire leaves behind mid-run (see
        # peter/skills.py _timer_fired / _alarm_fired).
        assistant._last_fired = {"kind": "timer", "text": "2 minute timer"}
        result = run_prompt(assistant, RW17, runs=1, timeout_s=10)
        assert result["passed"] is True
        assert "snooze" in result["attempts"][0]["reply"].lower()
    finally:
        _cleanup(temp_dirs, saved_env)


def test_quiz_prompt_never_touches_stdin() -> None:
    """rw26 ("start a quiz") asks a follow-up via ``ask`` -> ``input``.

    Before the fix the worker blocked on stdin, the attempt timed
    out, and the abandoned thread crashed the interpreter at
    shutdown (SIGABRT). With stdin replaced by a loudly failing
    object the attempt must still finish fast, un-timed-out, and
    passing — the listen stub answers "" and quiz mode stops
    cleanly.
    """
    assistant, temp_dirs, saved_env = _assistant()
    old_stdin = sys.stdin
    sys.stdin = _BlockingStdin()  # type: ignore[assignment]
    try:
        started = time.monotonic()
        result = run_prompt(assistant, RW26, runs=1, timeout_s=10)
        elapsed = time.monotonic() - started
        assert result["attempts"][0]["timed_out"] is False
        assert result["passed"] is True
        assert elapsed < 10
        assert "quiz" in result["attempts"][0]["reply"].lower()
    finally:
        sys.stdin = old_stdin
        _cleanup(temp_dirs, saved_env)


def test_make_assistant_listen_never_reads_stdin() -> None:
    """The listen stub returns "" without touching ``sys.stdin``."""
    assistant, temp_dirs, saved_env = _assistant()
    old_stdin = sys.stdin
    sys.stdin = _BlockingStdin()  # type: ignore[assignment]
    try:
        assert assistant.listen() == ""
    finally:
        sys.stdin = old_stdin
        _cleanup(temp_dirs, saved_env)


class _NoisyAssistant:
    """Stand-in whose handle() speaks from the worker thread while a
    background thread (standing in for a timer-fire callback) also
    calls ``say`` mid-attempt."""

    def __init__(self):
        self.say = print
        self._last_route_ms = 0.0
        self._last_llm_ms = 0.0
        self.store = None

    def handle(self, query: str) -> None:
        def _noise() -> None:
            time.sleep(0.05)
            self.say("INJECTED-BY-TIMER")

        noise = threading.Thread(target=_noise)
        noise.start()
        self.say("The answer is 540.")
        noise.join()


def test_run_prompt_ignores_background_thread_say() -> None:
    """A timer firing mid-attempt must not pollute that reply."""
    stub = _NoisyAssistant()
    prompt = {
        "id": "b04",
        "category": "arithmetic",
        "mode": "contains",
        "expected": ["540"],
        "prompt": "calculate 45 * 12",
    }
    result = run_prompt(stub, prompt, runs=1, timeout_s=10)
    assert result["passed"] is True
    reply = result["attempts"][0]["reply"]
    assert reply == "The answer is 540."
    assert "INJECTED-BY-TIMER" not in reply

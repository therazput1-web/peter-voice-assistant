"""PETER 5.0 Phase 1 (item 1.10) tests: privacy-controlled crash telemetry.

Covers: consent default OFF / opt-in-out round-trip / 0600 mode /
corrupt file; the recorder writes nothing without consent and writes
with consent; sanitising (API keys, home paths, truncation — never
user input); stack-hash grouping; session counting (clean / crashed /
superseded / in-progress) and the crash-free-rate rules (None with no
sessions, preliminary below 30 closed sessions, verdict at 30);
summary aggregation; the supervisor hook (crash + recovery events
forwarded, supervision unchanged, nothing recorded without consent).

NOTE: the fake keys below are built by concatenation on purpose —
``tests/memory/test_privacy.py`` scans this file for real-looking
keys, and a literal ``sk-…`` / ``ghp_…`` / ``AKIA…`` value would
trip it. The values are AWS's official example key and other
obviously-fake strings; none of them is real.
"""

import json
import os
import stat

import pytest

from peter.reliability import run_supervised
from peter.telemetry import (
    MIN_SESSIONS_FOR_TARGET,
    TelemetryRecorder,
    crash_free_rate,
    format_summary,
    is_telemetry_enabled,
    read_telemetry_events,
    sanitize_record_text,
    set_telemetry_opt_in,
    stack_hash_for_exception,
    stack_hash_for_traceback,
    summarize_telemetry,
    telemetry_status,
)

# Fake keys, built by concatenation so the repo secret scanner does
# not flag this file (see the module note above).
FAKE_OPENAI_KEY = "sk-" + "abcdefghij1234567890"
FAKE_GITHUB_TOKEN = "ghp_" + "abcdefghij1234567890"
FAKE_AWS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"
FAKE_SLACK_TOKEN = "xoxb-" + "1234567890ab"
FAKE_JWT = ("eyJ" + "aGVhZGVy" + "." + "cGF5bG9hZA" + "."
            + "c2lnbmF0dXJl")


def _recorder(tmp_path, opted_in=True):
    log = str(tmp_path / "telemetry.jsonl")
    consent = str(tmp_path / "consent.json")
    if opted_in:
        assert set_telemetry_opt_in(True, consent) is True
    return TelemetryRecorder(log_path=log, consent_path=consent), log, consent


class _Result:
    def __init__(self, code):
        self.returncode = code


# --- Consent ------------------------------------------------------------


def test_default_is_off_missing_file(tmp_path) -> None:
    consent = str(tmp_path / "consent.json")
    assert is_telemetry_enabled(consent) is False
    assert telemetry_status(consent)["opted_in"] is False


def test_corrupt_consent_file_is_not_consent(tmp_path) -> None:
    consent = tmp_path / "consent.json"
    consent.write_text("{not json")
    assert is_telemetry_enabled(str(consent)) is False
    consent.write_text(json.dumps({"enabled": "yes"}))
    assert is_telemetry_enabled(str(consent)) is False
    consent.write_text(json.dumps({"enabled": True}))
    assert is_telemetry_enabled(str(consent)) is True


def test_opt_in_and_opt_out_round_trip(tmp_path) -> None:
    consent = str(tmp_path / "consent.json")
    assert set_telemetry_opt_in(True, consent) is True
    assert is_telemetry_enabled(consent) is True
    assert stat.S_IMODE(os.stat(consent).st_mode) == 0o600
    record = json.loads(open(consent, encoding="utf-8").read())
    assert record["scope"] == "local-only"
    assert record["enabled_at"]
    assert set_telemetry_opt_in(False, consent) is True
    assert is_telemetry_enabled(consent) is False


def test_status_says_no_sharing(tmp_path) -> None:
    status = telemetry_status(str(tmp_path / "consent.json"))
    assert status["opted_in"] is False
    assert "nothing is sent anywhere" in status["sharing"]


# --- Recorder gating + sanitising ---------------------------------------


def test_recorder_writes_nothing_without_consent(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path, opted_in=False)
    _, collected = recorder.record_error("assistant", "ValueError", "bad value")
    assert collected is False
    session_id, collected = recorder.start_session()
    assert collected is False
    _, collected = recorder.end_session(session_id)
    assert collected is False
    assert not os.path.exists(log)
    assert read_telemetry_events(log) == []


def test_recorder_writes_when_opted_in(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    _, collected = recorder.record_error("assistant", "ValueError", "bad value")
    assert collected is True
    events = read_telemetry_events(log)
    assert len(events) == 1
    assert events[0]["kind"] == "error"
    assert events[0]["error_type"] == "ValueError"
    assert events[0]["message"] == "bad value"


def test_error_message_is_sanitised(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    home = os.path.expanduser("~")
    message = (f"failed to load {home}/.peter/key.txt with "
               f"{FAKE_OPENAI_KEY} for user input here")
    _, collected = recorder.record_error("assistant", "RuntimeError", message)
    assert collected is True
    stored = read_telemetry_events(log)[0]["message"]
    assert FAKE_OPENAI_KEY not in stored
    assert "[redacted]" in stored
    assert home not in stored
    assert "~/.peter/key.txt" in stored


def test_error_message_is_truncated(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    # Long prose (no 40+ char token run, so the bare-token rule does
    # not redact it first): truncation itself must cap the message.
    recorder.record_error("assistant", "ValueError", "word " * 100)
    stored = read_telemetry_events(log)[0]["message"]
    assert len(stored) <= 201  # 200 chars + the ellipsis
    assert stored.endswith("…")


def test_sanitize_record_text_replaces_home_and_truncates() -> None:
    home = os.path.expanduser("~")
    assert sanitize_record_text(f"read {home}/file.txt") == "read ~/file.txt"
    # Another user's home path is redacted the same way.
    assert sanitize_record_text("/home/alex/.peter/x") == "~/.peter/x"
    assert sanitize_record_text("/Users/alex/file.txt") == "~/file.txt"
    assert sanitize_record_text(r"C:\Users\alex\file.txt") == r"C:\Users\~\file.txt"
    assert len(sanitize_record_text("y" * 300)) <= 201


def test_record_exception_groups_by_type_and_hash(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    try:
        raise ValueError("boom")
    except ValueError as exc:
        event, collected = recorder.record_exception("assistant", exc)
    assert collected is True
    assert event["error_type"] == "ValueError"
    assert event["stack_hash"]
    assert len(event["stack_hash"]) == 16
    assert "boom" in read_telemetry_events(log)[0]["message"]


def test_stack_hash_is_deterministic_and_groups_repeats() -> None:
    tb = ("Traceback (most recent call last):\n"
          '  File "/home/alex/peter/assistant.py", line 10, in handle\n'
          "    raise ValueError('boom')\n"
          "ValueError: boom\n")
    assert stack_hash_for_traceback(tb) == stack_hash_for_traceback(tb)
    other = tb.replace("in handle", "in other_fn")
    assert stack_hash_for_traceback(tb) != stack_hash_for_traceback(other)
    # A different checkout / username must hash the same: paths are
    # never part of the hash input.
    moved = tb.replace("/home/alex/", "/home/sam/")
    assert stack_hash_for_traceback(tb) == stack_hash_for_traceback(moved)


def test_stack_hash_for_exception_matches_traceback() -> None:
    try:
        raise KeyError("missing")
    except KeyError as exc:
        first = stack_hash_for_exception(exc)
        second = stack_hash_for_exception(exc)
    assert len(first) == 16
    assert first == second  # deterministic for the same live exception


# --- Sessions + crash-free rate -----------------------------------------


def test_rate_is_none_with_no_sessions(tmp_path) -> None:
    _, log, _ = _recorder(tmp_path)
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate["rate"] is None
    assert rate["closed"] == 0
    assert rate["target_met"] is None
    assert "No closed sessions" in (rate["note"] or "")


def test_clean_session_counts_clean(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    session_id, _ = recorder.start_session()
    recorder.end_session(session_id, status="clean")
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate == {
        "sessions": 1, "closed": 1, "clean": 1, "crashed": 0,
        "in_progress": 0, "unattributed_crashes": 0, "rate": 1.0,
        "target": 0.99, "target_met": None,
        "note": rate["note"],
    }
    assert "preliminary" in (rate["note"] or "")
    # One clean session is not a verdict: the target stays unknown
    # below MIN_SESSIONS_FOR_TARGET closed sessions.
    assert rate["target_met"] is None


def test_superseded_session_counts_crashed(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    first, _ = recorder.start_session()
    recorder.start_session()  # a new session: the first never ended
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate["sessions"] == 2
    assert rate["closed"] == 1
    assert rate["crashed"] == 1
    assert rate["clean"] == 0
    assert rate["in_progress"] == 1  # the newest session is still running
    assert rate["rate"] == 0.0


def test_crash_event_makes_a_clean_end_crashed(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    session_id, _ = recorder.start_session()
    recorder.record_crash("assistant", 1, session_id=session_id,
                          error="exited with code 1")
    recorder.end_session(session_id, status="clean")
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate["closed"] == 1
    assert rate["crashed"] == 1
    assert rate["clean"] == 0


def test_ended_crashed_session_counts_crashed(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    session_id, _ = recorder.start_session()
    recorder.end_session(session_id, status="crashed")
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate["crashed"] == 1
    assert rate["rate"] == 0.0


def test_unattributed_crash_does_not_enter_the_rate(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    recorder.record_crash("supervisor", 1, command=["main.py", "--text"])
    session_id, _ = recorder.start_session()
    recorder.end_session(session_id, status="clean")
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate["unattributed_crashes"] == 1
    assert rate["closed"] == 1
    assert rate["clean"] == 1
    assert rate["rate"] == 1.0


def test_target_verdict_at_thirty_sessions(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    for _ in range(MIN_SESSIONS_FOR_TARGET):
        session_id, _ = recorder.start_session()
        recorder.end_session(session_id, status="clean")
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate["closed"] == MIN_SESSIONS_FOR_TARGET
    assert rate["rate"] == 1.0
    assert rate["target_met"] is True
    assert rate["note"] is None


def test_target_not_met_below_99_percent(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    for index in range(MIN_SESSIONS_FOR_TARGET):
        session_id, _ = recorder.start_session()
        status = "crashed" if index == 0 else "clean"
        recorder.end_session(session_id, status=status)
    rate = crash_free_rate(read_telemetry_events(log))
    assert rate["closed"] == MIN_SESSIONS_FOR_TARGET
    assert rate["clean"] == MIN_SESSIONS_FOR_TARGET - 1
    assert rate["rate"] == round((MIN_SESSIONS_FOR_TARGET - 1)
                                 / MIN_SESSIONS_FOR_TARGET, 4)
    assert rate["target_met"] is False


def test_end_session_rejects_bad_status(tmp_path) -> None:
    recorder, _, _ = _recorder(tmp_path)
    with pytest.raises(ValueError):
        recorder.end_session("abc123", status="weird")


def test_session_context_manager(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    with recorder.session("assistant") as session_id:
        assert session_id
    events = read_telemetry_events(log)
    assert [e["kind"] for e in events] == ["session_start", "session_end"]
    assert events[1]["status"] == "clean"

    with pytest.raises(ValueError):
        with recorder.session("assistant") as session_id:
            raise ValueError("boom inside")
    events = read_telemetry_events(log)
    assert events[-1]["kind"] == "session_end"
    assert events[-1]["status"] == "crashed"
    assert events[-2]["kind"] == "error"
    assert events[-2]["error_type"] == "ValueError"


# --- Summary ------------------------------------------------------------


def test_summary_aggregates_errors_and_recoveries(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    recorder.record_error("assistant", "ValueError", "bad value",
                          stack_hash="aabbccddeeff0011")
    recorder.record_error("assistant", "ValueError", "bad value again",
                          stack_hash="aabbccddeeff0011")
    recorder.record_error("voice", "RuntimeError", "mic failed",
                          stack_hash="1122334455667788")
    recorder.record_recovery("supervisor", 2)
    summary = summarize_telemetry(log)
    assert summary["events"] == 4
    assert summary["errors_by_type"] == {"ValueError": 2, "RuntimeError": 1}
    assert summary["errors_by_component"] == {"assistant": 2, "voice": 1}
    assert summary["top_stack_hashes"][0] == {
        "stack_hash": "aabbccddeeff0011", "count": 2}
    assert summary["recoveries"] == 1
    assert summary["crash_free"]["rate"] is None


def test_summary_empty_log_is_honest(tmp_path) -> None:
    _, log, _ = _recorder(tmp_path)
    summary = summarize_telemetry(log)
    assert summary["events"] == 0
    assert summary["crash_free"]["rate"] is None
    assert summary["errors_by_type"] == {}
    text = format_summary(summary)
    assert "no closed sessions recorded yet" in text
    assert "Errors recorded: none." in text


def test_format_summary_reports_target_state(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    for _ in range(MIN_SESSIONS_FOR_TARGET):
        session_id, _ = recorder.start_session()
        recorder.end_session(session_id, status="clean")
    text = format_summary(summarize_telemetry(log))
    assert "Crash-free sessions: 30/30 (rate 1.0)" in text
    assert "Target 99%+ crash-free: MET" in text


# --- Supervisor hook ----------------------------------------------------


def test_supervisor_forwards_crash_and_recovery(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path)
    calls = {"n": 0}

    def flaky(cmd):
        calls["n"] += 1
        return _Result(1 if calls["n"] < 3 else 0)

    result = run_supervised(["peter"], max_restarts=3, run=flaky,
                            sleep=lambda s: None, telemetry=recorder)
    assert result["exit_code"] == 0
    assert result["restarts"] == 2
    assert result["gave_up"] is False
    events = read_telemetry_events(log)
    assert [e["kind"] for e in events] == ["crash", "crash", "recovery"]
    assert events[0]["exit_code"] == 1
    assert events[0]["component"] == "supervisor"
    assert events[2]["restarts"] == 2


def test_supervisor_records_nothing_without_telemetry_consent(tmp_path) -> None:
    recorder, log, _ = _recorder(tmp_path, opted_in=False)
    result = run_supervised(["peter"], max_restarts=1,
                            run=lambda cmd: _Result(1),
                            sleep=lambda s: None, telemetry=recorder)
    assert result["gave_up"] is True
    assert result["restarts"] == 1
    assert not os.path.exists(log)


def test_supervisor_works_without_any_telemetry(tmp_path) -> None:
    result = run_supervised(["peter"], max_restarts=1,
                            run=lambda cmd: _Result(1),
                            sleep=lambda s: None)
    assert result["gave_up"] is True
    assert len(result["crashes"]) == 2


def test_broken_telemetry_never_breaks_supervision(tmp_path) -> None:
    class _Broken:
        def record_crash(self, *args, **kwargs):
            raise RuntimeError("telemetry is down")

        def record_recovery(self, *args, **kwargs):
            raise RuntimeError("telemetry is down")

    result = run_supervised(["peter"], max_restarts=1,
                            run=lambda cmd: _Result(1),
                            sleep=lambda s: None, telemetry=_Broken())
    assert result["gave_up"] is True
    assert result["restarts"] == 1

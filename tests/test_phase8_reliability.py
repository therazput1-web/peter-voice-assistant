"""Phase 8 tests: crash recovery + rate-limit state (3I.69 / 3I.71)."""

from peter.reliability import (RateLimitTracker, backoff_delay, read_crashes,
                              record_crash, run_supervised)


class _Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class _Result:
    def __init__(self, code):
        self.returncode = code


def test_rate_limit_tracker_records_and_clears() -> None:
    clock = _Clock()
    tracker = RateLimitTracker(clock=clock)
    assert tracker.wait_seconds("gemini") == 0.0
    assert tracker.is_limited("gemini") is False
    tracker.record_429("gemini", retry_after=30)
    assert tracker.wait_seconds("gemini") == 30.0
    assert tracker.is_limited("gemini") is True
    clock.now += 10
    assert tracker.wait_seconds("gemini") == 20.0
    clock.now += 25
    assert tracker.wait_seconds("gemini") == 0.0
    assert tracker.status() == {}
    tracker.record_429("local")
    assert tracker.status()["local"]["hits"] == 1
    tracker.record_success("local")
    assert tracker.status() == {}


def test_rate_limit_default_wait_is_60s_and_never_shortens() -> None:
    clock = _Clock()
    tracker = RateLimitTracker(clock=clock)
    tracker.record_429("gemini")
    assert tracker.wait_seconds("gemini") == 60.0
    tracker.record_429("gemini", retry_after=5)
    assert tracker.wait_seconds("gemini") == 60.0
    tracker.record_429("gemini", retry_after=120)
    assert tracker.wait_seconds("gemini") == 120.0


def test_backoff_delay_doubles_and_caps() -> None:
    assert backoff_delay(0) == 1.0
    assert backoff_delay(1) == 2.0
    assert backoff_delay(2) == 4.0
    assert backoff_delay(10) == 60.0
    assert backoff_delay(3, base=2.0, maximum=5.0) == 5.0


def test_supervisor_clean_exit_no_restart(tmp_path):
    calls = []

    def fake_run(cmd):
        calls.append(cmd)
        return _Result(0)

    result = run_supervised(["peter"], run=fake_run, sleep=lambda s: None,
                            crash_log=str(tmp_path / "c.jsonl"))
    assert result == {"exit_code": 0, "restarts": 0, "crashes": [],
                      "gave_up": False}
    assert len(calls) == 1


def test_supervisor_restarts_then_gives_up(tmp_path):
    sleeps = []

    def fake_run(cmd):
        return _Result(1)

    log = str(tmp_path / "c.jsonl")
    result = run_supervised(["peter"], max_restarts=2, run=fake_run,
                            sleep=sleeps.append, crash_log=log,
                            crash_reporting_opt_in=True)
    assert result["exit_code"] == 1
    assert result["restarts"] == 2
    assert result["gave_up"] is True
    assert len(result["crashes"]) == 3
    assert sleeps == [1.0, 2.0]
    assert len(read_crashes(log)) == 3


def test_supervisor_recovers_after_crash(tmp_path):
    attempts = []

    def fake_run(cmd):
        attempts.append(1)
        return _Result(1 if len(attempts) < 3 else 0)

    result = run_supervised(["peter"], max_restarts=3, run=fake_run,
                            sleep=lambda s: None,
                            crash_log=str(tmp_path / "c.jsonl"))
    assert result["exit_code"] == 0
    assert result["restarts"] == 2
    assert result["gave_up"] is False


def test_supervisor_does_not_restart_unstartable_command(tmp_path) -> None:
    def fake_run(cmd):
        raise OSError("no such file")

    log = str(tmp_path / "c.jsonl")
    result = run_supervised(["/nonexistent/peter"], run=fake_run,
                            sleep=lambda s: None, crash_log=log,
                            crash_reporting_opt_in=True)
    assert result["exit_code"] == -1
    assert result["restarts"] == 0
    assert result["gave_up"] is True
    assert "could not start" in result["error"]
    assert len(read_crashes(log)) == 1


def test_crash_log_round_trip(tmp_path) -> None:
    log = str(tmp_path / "c.jsonl")
    assert read_crashes(log) == []
    assert read_crashes(str(tmp_path / "missing.jsonl")) == []
    record_crash(log, ["peter"], 1, 0)
    record_crash(log, ["peter"], 1, 1)
    entries = read_crashes(log)
    assert len(entries) == 2
    assert entries[0]["attempt"] == 0
    assert entries[1]["attempt"] == 1

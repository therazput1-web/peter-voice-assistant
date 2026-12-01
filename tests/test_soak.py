"""Soak harness tests (PETER 4.1, P1, tracker items 34/35).

Fast by design: the loop is driven by a fake clock and fake
sleep, sampling is mocked, and turns are fakes — no real long
sleeps anywhere. One test builds the real text-mode Assistant on
the fictional Alex profile in a temp dir and runs two real turns.
"""

import json
import os
import threading

import pytest

from scripts import soak
from scripts.soak import (
    ProcessSampler,
    SoakConfig,
    _CleanStop,
    parse_args,
    run_soak,
    summarize,
)


class FakeClock:
    """Monotonic clock advanced only by the fake sleep."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeSampler:
    """Canned RSS/CPU, cycling so peak != mean."""

    def __init__(self):
        self.calls = 0

    def sample(self):
        self.calls += 1
        return {"rss_mb": 100.0 + 10.0 * self.calls,
                "cpu_percent": 5.0 * self.calls}


def _cfg(tmp_path, **overrides):
    kwargs = {
        "duration_s": 10,
        "interval_s": 3,
        "output_path": str(tmp_path / "soak.json"),
    }
    kwargs.update(overrides)
    return SoakConfig(**kwargs)


def _run(cfg, tmp_path, clock=None, turn_fn=None, sampler=None,
         battery_fn=None, stop_event=None):
    clock = clock or FakeClock()
    return run_soak(
        cfg,
        turn_fn=turn_fn or (lambda: "what is the time"),
        sampler=sampler or FakeSampler(),
        clock=clock,
        sleep=clock.sleep,
        battery_fn=battery_fn or (lambda: None),
        stop_event=stop_event or threading.Event(),
        crash_log=str(tmp_path / "crashes.jsonl"),
    )


def _read_samples(cfg):
    with open(cfg.samples_path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


# --- config parsing ----------------------------------------------------


def test_parse_args_defaults() -> None:
    cfg = parse_args([])
    assert cfg.duration_s == 3600
    assert cfg.interval_s == 60
    assert cfg.max_turns == 0
    assert cfg.label == "SOAK"
    assert cfg.queries  # built-in local-only queries


def test_parse_args_accepts_72h_no_cap() -> None:
    cfg = parse_args(["--duration", "259200", "--interval", "60",
                      "--output", "out.json", "--max-turns", "5"])
    assert cfg.duration_s == 259200
    assert cfg.max_turns == 5


def test_parse_args_accepts_beyond_72h() -> None:
    # Duration is just a number; there is no artificial cap at all.
    cfg = parse_args(["--duration", "999999"])
    assert cfg.duration_s == 999999


def test_config_rejects_bad_values() -> None:
    with pytest.raises(ValueError):
        SoakConfig(duration_s=0, interval_s=60, output_path="x.json")
    with pytest.raises(ValueError):
        SoakConfig(duration_s=60, interval_s=0, output_path="x.json")
    with pytest.raises(ValueError):
        SoakConfig(duration_s=60, interval_s=60, output_path="x.json",
                   max_turns=-1)


def test_parse_args_queries_file(tmp_path) -> None:
    queries_file = tmp_path / "queries.txt"
    queries_file.write_text("what is the time\ntell me a joke\n", encoding="utf-8")
    cfg = parse_args(["--queries-file", str(queries_file)])
    assert cfg.queries == ["what is the time", "tell me a joke"]


# --- sample collection shape -------------------------------------------


def test_sample_collection_shape(tmp_path) -> None:
    cfg = _cfg(tmp_path)
    summary = _run(cfg, tmp_path)
    samples = _read_samples(cfg)
    assert summary["turns_run"] == len(samples) == 4  # t=0,3,6,9
    assert summary["stop_reason"] == "duration"
    for sample in samples:
        assert set(sample) >= {
            "ts", "elapsed_s", "turn", "query", "turn_latency_ms",
            "rss_mb", "cpu_percent", "crashes", "battery_percent",
        }
        assert sample["query"] == "what is the time"
        assert sample["rss_mb"] > 0
        assert sample["battery_percent"] is None  # no sensor on this VM
    assert summary["samples"]["samples"] == 4


def test_summary_math_peak_and_mean(tmp_path) -> None:
    cfg = _cfg(tmp_path)
    summary = _run(cfg, tmp_path)
    stats = summary["samples"]
    # FakeSampler: rss 110, 120, 130, 140; cpu 5, 10, 15, 20.
    assert stats["rss_mb"]["peak"] == 140.0
    assert stats["rss_mb"]["mean"] == 125.0
    assert stats["cpu_percent"]["peak"] == 20.0
    assert stats["cpu_percent"]["mean"] == 12.5
    assert stats["turn_latency_ms"]["mean"] == 0.0  # fake clock, instant turns


def test_summarize_direct() -> None:
    samples = [
        {"rss_mb": 100.0, "cpu_percent": 10.0, "turn_latency_ms": 5.0},
        {"rss_mb": 300.0, "cpu_percent": 30.0, "turn_latency_ms": 15.0},
        {"rss_mb": 200.0, "cpu_percent": None, "turn_latency_ms": 10.0},
    ]
    stats = summarize(samples)
    assert stats["rss_mb"] == {"peak": 300.0, "mean": 200.0}
    assert stats["cpu_percent"] == {"peak": 30.0, "mean": 20.0}
    assert stats["turn_latency_ms"]["mean"] == 10.0
    assert stats["turn_latency_ms"]["p95"] == 15.0
    assert stats["turn_latency_ms"]["peak"] == 15.0


def test_summarize_empty_samples() -> None:
    stats = summarize([])
    assert stats["samples"] == 0
    assert stats["rss_mb"] == {"peak": None, "mean": None}


# --- crash counting ------------------------------------------------------


def test_crash_counting_via_reliability_log(tmp_path):
    calls = {"n": 0}

    def flaky_turn():
        calls["n"] += 1
        if calls["n"] % 2 == 0:
            raise RuntimeError("boom")
        return "what is the time"

    cfg = _cfg(tmp_path, duration_s=9, interval_s=3)
    summary = _run(cfg, tmp_path, turn_fn=flaky_turn)
    # Turns at t=0,3,6: ok, crash, ok — wait, 9s/3s = 3 turns.
    assert summary["turns_run"] == 3
    assert summary["turns_failed"] == 1
    assert summary["crashes"] == 1
    samples = _read_samples(cfg)
    assert samples[1]["crashes"] == 1
    assert samples[2]["crashes"] == 1
    # The crash log is a real reliability crash record.
    from peter.reliability import read_crashes

    entries = read_crashes(str(tmp_path / "crashes.jsonl"))
    assert len(entries) == 1
    assert entries[0]["exit_code"] == -1
    assert "boom" in entries[0]["error"]


def test_soak_continues_after_crashing_turns(tmp_path) -> None:
    def always_crash():
        raise RuntimeError("always boom")

    cfg = _cfg(tmp_path, duration_s=6, interval_s=3)
    summary = _run(cfg, tmp_path, turn_fn=always_crash)
    assert summary["turns_run"] == 2
    assert summary["turns_failed"] == 2
    assert summary["crashes"] == 2


# --- clean stop ----------------------------------------------------------


def test_max_turns_stops_cleanly(tmp_path) -> None:
    cfg = _cfg(tmp_path, duration_s=3600, interval_s=60, max_turns=3)
    summary = _run(cfg, tmp_path)
    assert summary["turns_run"] == 3
    assert summary["stop_reason"] == "max-turns"
    assert summary["duration_actual_s"] < 3600


def test_signal_stop_writes_report(tmp_path) -> None:
    clock = FakeClock()
    stop_event = threading.Event()
    calls = {"n": 0}

    def stopping_sleep(seconds):
        calls["n"] += 1
        clock.sleep(seconds)
        # Interval is 3s, slept in 1s slices: calls 1-3 are the first
        # interval, so the stop lands during the second interval —
        # after turn 2 has run.
        if calls["n"] >= 4:
            stop_event.set()

    cfg = _cfg(tmp_path, duration_s=3600, interval_s=3)
    summary = run_soak(
        cfg,
        turn_fn=lambda: "hello",
        sampler=FakeSampler(),
        clock=clock,
        sleep=stopping_sleep,
        battery_fn=lambda: None,
        stop_event=stop_event,
        crash_log=str(tmp_path / "crashes.jsonl"),
    )
    assert summary["stop_reason"] == "signal"
    assert summary["turns_run"] == 2
    assert (tmp_path / "soak.json").exists()


def test_clean_stop_exception_is_not_a_crash(tmp_path) -> None:
    def stop_turn():
        raise _CleanStop("stop")

    cfg = _cfg(tmp_path, duration_s=3600, interval_s=60)
    summary = _run(cfg, tmp_path, turn_fn=stop_turn)
    assert summary["turns_run"] == 0
    assert summary["turns_failed"] == 0
    assert summary["crashes"] == 0
    assert summary["stop_reason"].startswith("assistant-stop")


# --- report files --------------------------------------------------------


def test_report_files_written(tmp_path) -> None:
    cfg = _cfg(tmp_path, duration_s=6, interval_s=3, label="SMOKE")
    summary = _run(cfg, tmp_path, battery_fn=lambda: 55.0)
    report = json.loads((tmp_path / "soak.json").read_text(encoding="utf-8"))
    assert report == summary
    assert report["label"] == "SMOKE"
    assert report["profile"].startswith("Alex (fictional")
    assert "NOT a 24-72h run" in report["note"]
    assert report["is_long_duration_run"] is False
    assert report["battery"]["available"] is True
    assert report["battery"]["before_percent"] == 55.0
    assert report["battery"]["drain_percent"] == 0.0
    samples = _read_samples(cfg)
    assert len(samples) == 2
    assert cfg.samples_path.endswith(".samples.jsonl")


def test_battery_unavailable_reported_honestly(tmp_path) -> None:
    cfg = _cfg(tmp_path, duration_s=3, interval_s=3)
    summary = _run(cfg, tmp_path, battery_fn=lambda: None)
    assert summary["battery"]["available"] is False
    assert summary["battery"]["before_percent"] is None
    assert summary["battery"]["drain_percent"] is None
    assert "no battery sensor" in summary["battery"]["note"]


# --- sampler fallback (no psutil) ----------------------------------------


def test_sampler_falls_back_without_psutil(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(soak, "_psutil_process", lambda: None)
    clock = FakeClock()
    sampler = ProcessSampler(clock=clock)
    first = sampler.sample()
    assert first["rss_mb"] is not None and first["rss_mb"] > 0  # /proc
    assert first["cpu_percent"] is None  # no previous reading yet
    clock.sleep(2)
    second = sampler.sample()
    assert second["cpu_percent"] is not None
    assert second["cpu_percent"] >= 0.0


# --- real assistant wiring (temp fictional profile) ----------------------


def test_real_assistant_turns_on_fictional_profile(tmp_path, monkeypatch) -> None:
    saved = {key: os.environ.get(key) for key in
             ("PETER_PROFILE_DIR", "PETER_DB_PATH", "PETER_FILES_DIR",
              "PETER_TRACE_FILE", "PETER_SECONDBRAIN_DB",
              "PETER_DASHBOARD_TOKEN_FILE")}
    try:
        profile_dir = soak.setup_soak_profile(str(tmp_path / "profile"))
        assert (tmp_path / "profile" / "config.json").exists()
        config = json.loads((tmp_path / "profile" / "config.json")
                            .read_text(encoding="utf-8"))
        assert config["user_name"] == "Alex"
        assert config["gemini_enabled"] is False
        assert config["llm_enabled"] is False
        # Paths that ignore PETER_PROFILE_DIR are redirected too:
        # tracing off, second-brain index + dashboard token in temp.
        from peter.trace import trace_path

        assert os.environ["PETER_TRACE_FILE"] == ""
        assert trace_path() is None
        assert os.environ["PETER_SECONDBRAIN_DB"] == str(
            tmp_path / "profile" / "secondbrain.db")
        assert os.environ["PETER_DASHBOARD_TOKEN_FILE"] == str(
            tmp_path / "profile" / "dashboard_token")

        assistant = soak.build_assistant(profile_dir)
        turn_fn = soak.make_turn_fn(assistant, ["what is the time",
                                                "what is 12 plus 7"])
        cfg = _cfg(tmp_path, duration_s=180, interval_s=60, max_turns=2)
        summary = _run(cfg, tmp_path, turn_fn=turn_fn, sampler=FakeSampler())
        assert summary["turns_run"] == 2
        assert summary["turns_failed"] == 0
        assert summary["crashes"] == 0
        # Replies were captured, not printed.
        assert len(assistant._soak_replies) == 2
        # The soak store resolves inside the temp profile dir,
        # never the real ~/.peter.
        from peter.store import default_db_path

        assert default_db_path() == str(tmp_path / "profile" / "peter.db")
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

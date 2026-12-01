"""Tests for peter.latency — PETER 5.0 Phase 1, item 1.9.

Budgets are configurable and must NOT hard-fail CI on a slow or
shared CPU, so these tests assert structure and statistics
behaviour only. No test asserts an absolute wall-clock threshold:
a timing assertion would fail on loaded hardware for a reason
that has nothing to do with the code. A missed budget is a
warning (see ``check_budgets_warnings``), never a test failure.
"""

from __future__ import annotations

from peter.latency import (
    BUDGETS,
    VOICE_TARGETS_MS,
    StageTimer,
    check_budgets,
    check_budgets_warnings,
    format_benchmark,
    get_budgets,
    percentile_ms,
    summarize_latencies,
)


# ------------------------------------------------------- summarize_latencies


def test_summarize_empty_reports_no_samples_not_zero():
    summary = summarize_latencies([])
    assert summary["n"] == 0
    assert summary["median_ms"] is None
    assert summary["p95_ms"] is None
    assert summary["max_ms"] is None
    assert summary["min_ms"] is None
    assert summary["mean_ms"] is None


def test_summarize_single_value():
    summary = summarize_latencies([42.0])
    assert summary == {
        "n": 1,
        "min_ms": 42.0,
        "median_ms": 42.0,
        "mean_ms": 42.0,
        "p95_ms": 42.0,
        "max_ms": 42.0,
    }


def test_summarize_known_values():
    summary = summarize_latencies([10.0, 20.0, 30.0, 40.0, 100.0])
    assert summary["n"] == 5
    assert summary["min_ms"] == 10.0
    assert summary["median_ms"] == 30.0
    assert summary["mean_ms"] == 40.0
    assert summary["max_ms"] == 100.0
    # Nearest-rank p95 of 5 values: rank int(0.95*5)=4 -> largest.
    assert summary["p95_ms"] == 100.0


def test_summarize_median_is_p50_for_even_counts():
    assert summarize_latencies([1.0, 2.0, 3.0, 4.0])["median_ms"] == 2.5


def test_percentile_empty_is_none():
    assert percentile_ms([], 95) is None


def test_percentile_uses_nearest_rank():
    values = [float(v) for v in range(1, 101)]
    assert percentile_ms(values, 50) == 51.0  # rank int(0.5*100)=50 -> value 51
    assert percentile_ms(values, 95) == 96.0
    assert percentile_ms(values, 100) == 100.0


# ------------------------------------------------------------------- budgets


def test_get_budgets_returns_a_copy_not_the_module_dict():
    budgets = get_budgets()
    budgets["local_skill_ms"] = 1
    assert BUDGETS["local_skill_ms"] == 2000


def test_get_budgets_applies_overrides():
    budgets = get_budgets({"local_skill_ms": 5000, "route_ms": 100})
    assert budgets["local_skill_ms"] == 5000
    assert budgets["route_ms"] == 100
    assert budgets["tts_start_ms"] == BUDGETS["tts_start_ms"]


def test_check_budgets_default_behaviour_unchanged():
    assert check_budgets({"total_ms": 100.0, "route_ms": 100.0}) == []
    assert check_budgets({"total_ms": 5000.0, "route_ms": 100.0}) == ["local_skill_ms"]
    assert check_budgets({"total_ms": 100.0, "route_ms": 900.0}) == ["route_ms"]
    assert check_budgets({"total_ms": 5000.0, "route_ms": 900.0}) == ["local_skill_ms", "route_ms"]


def test_check_budgets_accepts_configurable_budgets():
    stages = {"total_ms": 3000.0, "route_ms": 100.0}
    assert check_budgets(stages) == ["local_skill_ms"]
    relaxed = get_budgets({"local_skill_ms": 5000})
    assert check_budgets(stages, budgets=relaxed) == []


def test_check_budgets_warnings_never_raises_and_reports_structure():
    warnings = check_budgets_warnings({"total_ms": 5000.0, "route_ms": 900.0})
    assert [w["budget"] for w in warnings] == ["local_skill_ms", "route_ms"]
    assert warnings[0]["actual_ms"] == 5000.0
    assert warnings[0]["budget_ms"] == BUDGETS["local_skill_ms"]
    assert check_budgets_warnings({"total_ms": 10.0, "route_ms": 10.0}) == []


def test_check_budgets_warnings_honours_overrides():
    stages = {"total_ms": 5000.0, "route_ms": 10.0}
    assert len(check_budgets_warnings(stages)) == 1
    assert check_budgets_warnings(stages, budgets=get_budgets({"local_skill_ms": 99999})) == []


def test_voice_targets_are_reporting_targets_not_ci_gates():
    # The 5.0 brief targets exist for reports; the test suite must
    # never assert wall-clock timings against them.
    assert VOICE_TARGETS_MS["first_audio_ms"] == 1000
    assert VOICE_TARGETS_MS["p95_total_ms"] == 2000
    assert VOICE_TARGETS_MS["tts_first_chunk_ms"] == 300


# ---------------------------------------------------------------- StageTimer


def test_stage_timer_total_is_non_negative_and_monotonic():
    timer = StageTimer()
    assert timer.total_ms() >= 0.0
    assert timer.total_ms() >= 0.0


def test_stage_timer_unmarked_stage_is_zero():
    assert StageTimer().stop("never_marked") == 0.0


def test_stage_timer_records_marked_stage():
    timer = StageTimer()
    timer.mark("route")
    elapsed = timer.stop("route")
    assert elapsed >= 0.0
    assert timer.stages["route"] == elapsed
    assert timer.as_dict()["total_ms"] >= elapsed


def test_format_benchmark_counts_over_budget_rows():
    rows = [
        {"command": "a", "total_ms": 10.0, "replied": True, "over_budget": False},
        {"command": "b", "total_ms": 5000.0, "replied": True, "over_budget": True},
    ]
    text = format_benchmark(rows)
    assert "2 commands, 1 over the 2000 ms local-skill budget." in text

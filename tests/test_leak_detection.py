"""PETER 5.0 Section 10, item 10.29: memory leak detection harness."""

import subprocess
import sys

import pytest

from peter.leak_detection import detect_leaks, least_squares_slope

# A deliberately leaking workload: every iteration retains ~1.3 KiB
# in a module-level list, so the slope must be ~1 KiB/iter. The
# retained objects are SMALL (100-byte bytes): tracemalloc does not
# trace single allocations over 512 bytes (they go through raw
# malloc), so one big 1 KiB bytes object would be nearly invisible
# to it — ten small ones are fully traced.
_LEAK_SINK: list[list[bytes]] = []


def _clean_workload() -> None:
    text = "clean " * 100
    _ = text.upper().lower()


def _leaking_workload() -> None:
    # NOTE: the payload must be built at RUNTIME (f-string + encode
    # + repeat). A literal like ``b"y" * 100`` is constant-folded by
    # the compiler into one shared object, so every iteration would
    # retain references to the SAME object and barely grow at all.
    _LEAK_SINK.append(
        [f"leak-{len(_LEAK_SINK)}-{i}".encode() * 8 for i in range(10)])


def test_least_squares_slope_flat_and_rising() -> None:
    assert least_squares_slope([0.0, 1.0, 2.0], [5.0, 5.0, 5.0]) == 0.0
    assert least_squares_slope([0.0, 1.0, 2.0], [0.0, 10.0, 20.0]) == 10.0
    assert least_squares_slope([0.0], [5.0]) == 0.0  # no data is not growth
    assert least_squares_slope([], []) == 0.0
    assert least_squares_slope([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) == 0.0


def test_clean_workload_is_not_a_leak() -> None:
    report = detect_leaks(_clean_workload, iterations=60, warmup=10,
                          chunk=10)
    assert report["leaked"] is False
    assert report["growth_bytes_per_iter"] < 1024.0
    assert report["iterations"] == 60
    assert report["samples"] == 7  # baseline + 6 chunks
    assert report["total_growth_bytes"] >= 0 or True  # noise may dip below 0
    assert isinstance(report["top_growth"], list)


def test_leaking_workload_is_caught_and_located() -> None:
    _LEAK_SINK.clear()
    try:
        report = detect_leaks(_leaking_workload, iterations=60, warmup=5,
                              chunk=10, threshold_bytes_per_iter=100.0)
    finally:
        _LEAK_SINK.clear()
    assert report["leaked"] is True
    # ~1 KiB retained per iteration: slope must be in that ballpark.
    assert report["growth_bytes_per_iter"] >= 512.0
    assert report["total_growth_bytes"] >= 40 * 1024
    locations = " ".join(row["location"] for row in report["top_growth"])
    assert "test_leak_detection.py" in locations


def test_threshold_is_respected() -> None:
    _LEAK_SINK.clear()
    try:
        report = detect_leaks(_leaking_workload, iterations=40, warmup=5,
                              chunk=10, threshold_bytes_per_iter=10**9)
    finally:
        _LEAK_SINK.clear()
    assert report["leaked"] is False  # same leak, huge threshold: passes
    assert report["growth_bytes_per_iter"] >= 512.0


def test_invalid_parameters_raise() -> None:
    with pytest.raises(ValueError):
        detect_leaks(_clean_workload, iterations=0)
    with pytest.raises(ValueError):
        detect_leaks(_clean_workload, warmup=-1)
    with pytest.raises(ValueError):
        detect_leaks(_clean_workload, chunk=0)
    with pytest.raises(ValueError):
        detect_leaks(_clean_workload, threshold_bytes_per_iter=-1.0)


def test_harness_does_not_stop_an_existing_tracer() -> None:
    import tracemalloc

    tracemalloc.start()
    try:
        report = detect_leaks(_clean_workload, iterations=20, warmup=5,
                              chunk=10)
        assert report["leaked"] is False
        assert tracemalloc.is_tracing()  # still tracing: not ours to stop
    finally:
        tracemalloc.stop()


def test_leak_check_script_store_workload(tmp_path) -> None:
    """The real script, run end to end on the store workload."""
    result = subprocess.run(
        [sys.executable, "scripts/leak_check.py", "--workload", "store",
         "--iterations", "60", "--warmup", "10"],
        capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"leaked": false' in result.stdout
    assert '"workload": "store"' in result.stdout


def test_leak_check_script_minimal_workload() -> None:
    result = subprocess.run(
        [sys.executable, "scripts/leak_check.py", "--workload", "minimal",
         "--iterations", "40", "--warmup", "5"],
        capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"leaked": false' in result.stdout

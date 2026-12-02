"""Memory leak detection harness (PETER 5.0 Section 10, item 10.29).

Runs a repeated workload under :mod:`tracemalloc` and measures
whether traced memory grows steadily with the iteration count.
A one-off allocation is NOT a leak; a steady per-iteration slope
is. The verdict is therefore a least-squares slope over chunked
snapshots, not a single before/after difference:

* ``warmup`` iterations run first and are discarded — caches,
  lazy imports and first-use allocations settle there.
* After warmup, the workload runs in ``chunk``-sized batches and
  the current traced total is sampled after each batch.
* ``growth_bytes_per_iter`` is the least-squares slope of traced
  bytes against iteration count. ``leaked`` is True when the
  slope exceeds ``threshold_bytes_per_iter``.
* ``top_growth`` is the snapshot diff (last chunk vs baseline)
  grouped by allocation site, so a real leak points at the file
  and line that keeps allocating.

Stdlib only. ``tracemalloc`` is started by :func:`detect_leaks`
when it is not already tracing and left running in that case —
stopping somebody else's tracer would break their measurement.
The harness never imports the assistant: the workload is a
callable the caller supplies (see ``scripts/leak_check.py`` for
the built-in Peter workload). Nothing here touches the network.
"""

from __future__ import annotations

import gc
import time
import tracemalloc
from collections.abc import Callable

#: Default verdict threshold: more than 1 KiB of steady growth per
#: iteration is a leak. A clean workload measures ~0 B/iter (see
#: ``tests/test_leak_detection.py`` — the clean workload there
#: slopes at 0.0 B/iter).
DEFAULT_THRESHOLD_BYTES_PER_ITER = 1024.0

#: Default workload size. 200 iterations is enough for the slope
#: to separate a real leak (kilobytes per iteration) from noise,
#: and fast enough to run in CI.
DEFAULT_ITERATIONS = 200
DEFAULT_WARMUP = 20
DEFAULT_CHUNK = 20


def least_squares_slope(xs: list[float], ys: list[float]) -> float:
    """Slope of the least-squares line through ``(xs, ys)``.

    Returns 0.0 when the slope is undefined (fewer than two points
    or all ``xs`` identical) — no data is not growth.
    """
    n = len(xs)
    if n < 2 or len(ys) != n:
        return 0.0
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0.0:
        return 0.0
    numer = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    return numer / denom


def _top_growth(baseline: tracemalloc.Snapshot,
                current: tracemalloc.Snapshot,
                top_n: int) -> list[dict]:
    """Top allocation sites by growth between two snapshots."""
    rows: list[dict] = []
    for stat in current.compare_to(baseline, "lineno")[:top_n]:
        rows.append({
            "location": str(stat.traceback),
            "size_diff_bytes": stat.size_diff,
            "count_diff": stat.count_diff,
        })
    return rows


def detect_leaks(workload: Callable[[], None], *,
                 iterations: int = DEFAULT_ITERATIONS,
                 warmup: int = DEFAULT_WARMUP,
                 chunk: int = DEFAULT_CHUNK,
                 threshold_bytes_per_iter: float = DEFAULT_THRESHOLD_BYTES_PER_ITER,
                 top_n: int = 5) -> dict:
    """Run ``workload`` repeatedly under tracemalloc; report growth.

    Returns ``{"leaked", "iterations", "warmup",
    "threshold_bytes_per_iter", "growth_bytes_per_iter",
    "total_growth_bytes", "peak_traced_bytes", "duration_s",
    "samples", "top_growth"}``. ``leaked`` is True only when the
    per-iteration slope exceeds the threshold. Never raises for a
    workload failure — an exception from ``workload`` propagates
    (a crashing workload is a bug, not a leak verdict), but
    invalid parameters raise :class:`ValueError` up front.
    """
    if iterations <= 0:
        raise ValueError("iterations must be positive")
    if warmup < 0:
        raise ValueError("warmup must be >= 0")
    if chunk <= 0:
        raise ValueError("chunk must be positive")
    if threshold_bytes_per_iter < 0:
        raise ValueError("threshold_bytes_per_iter must be >= 0")

    started_tracing = not tracemalloc.is_tracing()
    if started_tracing:
        tracemalloc.start()
    started = time.monotonic()
    try:
        for _ in range(warmup):
            workload()
        gc.collect()
        baseline = tracemalloc.take_snapshot()
        first_total = sum(s.size for s in baseline.statistics("lineno"))
        points_x: list[float] = [0.0]
        points_y: list[float] = [float(first_total)]
        peak = first_total
        done = 0
        while done < iterations:
            step = min(chunk, iterations - done)
            for _ in range(step):
                workload()
            done += step
            gc.collect()
            current_total = tracemalloc.get_traced_memory()[0]
            peak = max(peak, current_total)
            points_x.append(float(done))
            points_y.append(float(current_total))
        final = tracemalloc.take_snapshot()
        slope = least_squares_slope(points_x, points_y)
        total_growth = points_y[-1] - points_y[0]
        return {
            "leaked": slope > threshold_bytes_per_iter,
            "iterations": iterations,
            "warmup": warmup,
            "threshold_bytes_per_iter": threshold_bytes_per_iter,
            "growth_bytes_per_iter": round(slope, 2),
            "total_growth_bytes": int(total_growth),
            "peak_traced_bytes": int(peak),
            "duration_s": round(time.monotonic() - started, 2),
            "samples": len(points_x),
            "top_growth": _top_growth(baseline, final, top_n),
        }
    finally:
        if started_tracing:
            tracemalloc.stop()

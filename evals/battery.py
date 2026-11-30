"""Battery-consumption measurement for evals (Phase 1, F1.29).

Measures the battery percentage before and after a workload
(``run_eval.py``) via ``psutil`` on a laptop, or the Termux API on
the phone when it is present. On a machine with no battery sensor
(this VM, a desktop) it reports ``available: False`` honestly —
a missing sensor is not zero drain.
"""

from __future__ import annotations

import subprocess
import time


def read_battery_percent() -> float | None:
    """Current battery %, or None when no sensor is available."""
    try:
        import psutil

        battery = psutil.sensors_battery()
        if battery is not None:
            return float(battery.percent)
    except Exception:
        pass
    # Termux phone: `termux-battery-status` reports the percentage.
    try:
        out = subprocess.run(
            ["termux-battery-status"], capture_output=True, text=True,
            timeout=5)
        import json

        return float(json.loads(out.stdout)["percentage"])
    except Exception:
        return None


def measure_during(work) -> dict:
    """Run ``work()`` and report the battery change around it."""
    before = read_battery_percent()
    started = time.monotonic()
    work()
    elapsed = time.monotonic() - started
    after = read_battery_percent()
    if before is None or after is None:
        return {
            "available": False,
            "elapsed_s": round(elapsed, 1),
            "note": "no battery sensor on this machine",
        }
    return {
        "available": True,
        "elapsed_s": round(elapsed, 1),
        "before_percent": before,
        "after_percent": after,
        "drain_percent": round(before - after, 2),
    }

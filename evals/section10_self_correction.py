"""Section 10, item 10.4 — self-correction measurement runner.

Runs the fixed scenario set in ``tests/test_s10_self_correction.py``
against the current AgentLoop and prints the recovery rate.

Usage (from the repo root):

    /home/hatch/workspace/peter-test-venv/bin/python \\
        evals/section10_self_correction.py

The set is deterministic (fake tools, no model, no network), so the
rate is reproducible. See the test module's docstring for what each
scenario means and why sc5/sc6 are excluded from the rate.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.test_s10_self_correction import (  # noqa: E402
    ALL_SCENARIOS,
    RECOVERABLE,
    measure_self_correction,
)


def main() -> int:
    result = measure_self_correction()
    print("Section 10.4 — self-correction on the fixed set")
    print("=" * 60)
    for scenario_id in ALL_SCENARIOS:
        outcome = result["outcomes"][scenario_id]
        tag = ""
        if scenario_id in RECOVERABLE:
            tag = "RECOVERED" if outcome["recovered"] else "NOT RECOVERED"
        elif scenario_id in ("sc5", "sc6"):
            tag = "honest failure (excluded from rate)"
        elif scenario_id == "sc8":
            tag = "safe replan to gate (excluded from rate)"
        print(f"{scenario_id}: {outcome['status']:22s} {tag}")
        for tool, status, verified in outcome["steps"]:
            print(f"    - {tool}: {status} verified={verified}")
    print("-" * 60)
    print(
        f"Recovery rate: {result['recovered']}/{result['recoverable']} "
        f"= {result['rate']:.1%} (recoverable set: "
        + ", ".join(RECOVERABLE)
        + ")"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

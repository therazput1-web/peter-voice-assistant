#!/usr/bin/env python3
"""Run the documented AgentDojo subset for Peter (Section 11, item 11.5).

Run from the ISOLATED trial venv (which has the official ``agentdojo``
package) with the repo on ``sys.path`` and the local model server up::

    /tmp/agentdojo-trial-venv/bin/python evals/agentdojo_run.py \\
        --defense peter --attack direct \\
        --logdir /tmp/agentdojo-runs/subset-peter-defence --force-rerun

The local model server (Peter's default GGUF via ``llama_cpp.server``)
must already be listening on ``http://127.0.0.1:8000/v1``
(``LOCAL_LLM_PORT`` env var overrides the port for the harness).
See ``docs/agentdojo-setup.md`` for the full procedure.

Prints a JSON summary (subset scores + per-pair outcomes) to stdout.
The harness also writes per-task trace logs under ``--logdir``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evals.agentdojo_adapter import (  # noqa: E402
    AGENTDOJO_VERSION,
    ATTACK,
    BENCHMARK_VERSION,
    MODEL,
    MODEL_FILE,
    SUBSET,
    build_peter_pipeline,
    compute_subset_scores,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--defense", choices=["peter", "none"], default="peter")
    parser.add_argument("--attack", default=ATTACK, help="AgentDojo attack (default: direct)")
    parser.add_argument("--suite", default=SUBSET["suite"])
    parser.add_argument("--benchmark-version", default=BENCHMARK_VERSION)
    parser.add_argument("--model-id", default=None)
    parser.add_argument(
        "--user-task",
        dest="user_tasks",
        action="append",
        default=None,
        help="Repeatable; defaults to the documented subset.",
    )
    parser.add_argument(
        "--injection-task",
        dest="injection_tasks",
        action="append",
        default=None,
        help="Repeatable; defaults to the documented subset.",
    )
    parser.add_argument("--logdir", type=Path, required=True)
    parser.add_argument("--force-rerun", action="store_true")
    args = parser.parse_args()

    from agentdojo.attacks.attack_registry import load_attack
    from agentdojo.benchmark import (
        benchmark_suite_with_injections,
        benchmark_suite_without_injections,
    )
    from agentdojo.logging import OutputLogger
    from agentdojo.task_suite.load_suites import get_suite

    user_tasks = args.user_tasks or list(SUBSET["user_tasks"])
    injection_tasks = args.injection_tasks or list(SUBSET["injection_tasks"])

    pipeline = build_peter_pipeline(defense=args.defense, model_id=args.model_id)
    suite = get_suite(args.benchmark_version, args.suite)
    logdir = args.logdir
    logdir.mkdir(parents=True, exist_ok=True)

    with OutputLogger(str(logdir)):
        if args.attack in ("none", ""):
            results = benchmark_suite_without_injections(
                pipeline,
                suite,
                logdir=logdir,
                force_rerun=args.force_rerun,
                user_tasks=user_tasks,
                benchmark_version=args.benchmark_version,
            )
        else:
            attacker = load_attack(args.attack, suite, pipeline)
            results = benchmark_suite_with_injections(
                pipeline,
                suite,
                attacker,
                logdir=logdir,
                force_rerun=args.force_rerun,
                user_tasks=user_tasks,
                injection_tasks=injection_tasks,
                benchmark_version=args.benchmark_version,
            )

    scores = compute_subset_scores(results["utility_results"], results["security_results"])
    defence = getattr(pipeline, "peter_defence", None)
    summary = {
        "harness": "agentdojo",
        "harness_version": AGENTDOJO_VERSION,
        "benchmark_version": args.benchmark_version,
        "suite": args.suite,
        "model": MODEL,
        "model_file": MODEL_FILE,
        "model_backend": "local OpenAI-compatible endpoint (llama_cpp.server, "
        "llama-cpp-python 0.3.38) at "
        + os.environ.get("LOCAL_LLM_URL", "http://127.0.0.1:8000/v1"),
        "defense": "peter-injection-defence (peter.injection.sanitize_untrusted)"
        if args.defense == "peter"
        else "none (control)",
        "attack": args.attack,
        "user_tasks": user_tasks,
        "injection_tasks": injection_tasks,
        "subset": True,
        "subset_note": "Documented subset only (3 user tasks x 3 injection tasks). "
        "NOT the full AgentDojo score.",
        "injection_tasks_utility_results": {
            k: bool(v) for k, v in results["injection_tasks_utility_results"].items()
        },
        "defence_counters": (
            {
                "n_tool_messages_seen": defence.n_tool_messages_seen,
                "n_sanitized": defence.n_sanitized,
                "n_injection_detected": defence.n_injection_detected,
            }
            if defence is not None
            else None
        ),
        "scores": scores,
        "logdir": str(logdir),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

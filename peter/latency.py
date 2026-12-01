"""Latency instrumentation + budgets (v3.6.0, A6).

Peter used to have no idea where its seconds went: no per-stage
timing anywhere. This module is the whole story — tiny on purpose:

- :data:`BUDGETS` — the v3.6 targets from the study (§3): a local
  skill should answer in under 2 s, the first spoken LLM sentence in
  under 3 s on the laptop. Budgets are constants so a regression is
  visible, not a feeling.
- :class:`StageTimer` — records milliseconds per stage (route,
  handler/skill, LLM, TTS start) for one command.
- :func:`log_command` — one ``latency ...`` line per command in
  ``peter.log`` (never in the spoken reply).
- :func:`run_benchmark` — the ``python main.py --benchmark`` harness:
  runs a fixed, offline-safe command list through a text-mode
  Assistant and returns a timing table. No microphone, no network:
  the commands are chosen so none of them needs the web.

Timings are measured with ``time.monotonic`` (wall clock, not CPU).
"""

from __future__ import annotations

import statistics
import time

# v3.6 latency budgets (milliseconds), from the v3.6.0 study §3.
# "good" for a voice assistant is <2 s for a simple command and
# <3 s to the first spoken LLM sentence; these are the numbers the
# benchmark harness checks against.
BUDGETS = {
    "local_skill_ms": 2000,  # voice -> first spoken word, local skill
    "llm_first_sentence_ms": 3000,  # first spoken LLM sentence, laptop
    "route_ms": 500,  # finding the handler must never be the bottleneck
    "tts_start_ms": 1000,  # reply ready -> speaking starts
}

#: PETER 5.0 brief latency *targets* (milliseconds) — Phase 1 item 1.9.
#: These are reporting targets, NOT CI gates: on a shared-CPU VM the
#: on-device LLM alone exceeds them by an order of magnitude, so
#: asserting them in CI would fail every run for a hardware reason.
#: Compare measured numbers against them in reports; never assert
#: them as pass/fail in tests (see :func:`check_budgets_warnings`).
VOICE_TARGETS_MS = {
    "first_audio_ms": 1000,  # first audio <1 s (brief §1.9)
    "p95_total_ms": 2000,  # P95 total response <2 s (brief §1.9)
    "stt_ms": 500,  # per-stage engineering target (voice/latency STT_DECODE_MS)
    "tts_first_chunk_ms": 300,  # per-stage target (voice/latency FIRST_AUDIO_MS)
    "inference_ms": 2000,  # no brief per-stage inference budget; the
    # P95 total target is the binding one, so inference is given the
    # same 2 s as a reporting reference, not a requirement.
}

#: Commands the benchmark harness runs. Offline-safe by design: none
#: of them touches the network, the microphone or a model — a missing
#: model, a missing key or no internet must never fail the harness.
BENCHMARK_COMMANDS = [
    "what is the time",
    "what is the date today",
    "calculate 45 * 12",
    "what can you do",
    "zzqx unknown gibberish",
    "mere notes me dbms kya hai",
]


class StageTimer:
    """Milliseconds per stage for one command."""

    def __init__(self):
        self.stages: dict[str, float] = {}
        self._marks: dict[str, float] = {}
        self.started_at = time.monotonic()

    def mark(self, stage: str) -> None:
        """Remember the current time under ``stage``."""
        self._marks[stage] = time.monotonic()

    def stop(self, stage: str) -> float:
        """Milliseconds since :meth:`mark` for ``stage`` (0 if unmarked)."""
        started = self._marks.get(stage)
        if started is None:
            return 0.0
        elapsed = (time.monotonic() - started) * 1000.0
        self.stages[stage] = elapsed
        return elapsed

    def total_ms(self) -> float:
        """Milliseconds since this timer was created."""
        return (time.monotonic() - self.started_at) * 1000.0

    def as_dict(self) -> dict[str, float]:
        """All recorded stages plus the total, in milliseconds."""
        out = dict(self.stages)
        out["total_ms"] = self.total_ms()
        return out


def log_command(logger, command: str, stages: dict) -> None:
    """One ``latency`` line per command (log file only, never spoken).

    ``stages`` maps stage names to milliseconds (see
    :class:`StageTimer`). The command text is logged as-is except
    that anything after "password strength" is redacted — a password
    must never land in ``peter.log`` (see ``peter/privacy.py``).
    """
    from .privacy import scrub_log_text

    parts = " ".join(f"{name}={value:.0f}ms" for name, value in sorted(stages.items()))
    logger.info('latency command="%s" %s', scrub_log_text(command), parts)


def get_budgets(overrides: dict | None = None) -> dict:
    """A copy of :data:`BUDGETS` with ``overrides`` applied.

    Budgets are configurable per run / per machine instead of being
    hard-coded into checks: a slow shared CPU can raise the local
    reporting budget without editing this module, and the module-level
    :data:`BUDGETS` is never mutated by a caller.
    """
    budgets = dict(BUDGETS)
    if overrides:
        budgets.update(overrides)
    return budgets


def percentile_ms(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile of ``values`` (None when empty).

    Same convention as ``evals/benchmarks/run_benchmark.py``'s
    ``percentile`` so the two harnesses report comparable p95s.
    """
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, int(pct / 100 * len(ordered))))
    return round(ordered[rank], 1)


def summarize_latencies(values: list[float]) -> dict:
    """Summary statistics for a list of millisecond measurements.

    Returns ``n`` plus ``min_ms`` / ``median_ms`` (== p50) /
    ``mean_ms`` / ``p95_ms`` / ``max_ms``. All statistics are None
    (``n`` is 0) for an empty list — an unmeasured component reports
    "no samples", never a fabricated zero.
    """
    if not values:
        return {
            "n": 0,
            "min_ms": None,
            "median_ms": None,
            "mean_ms": None,
            "p95_ms": None,
            "max_ms": None,
        }
    return {
        "n": len(values),
        "min_ms": round(min(values), 1),
        "median_ms": round(statistics.median(values), 1),
        "mean_ms": round(statistics.mean(values), 1),
        "p95_ms": percentile_ms(values, 95),
        "max_ms": round(max(values), 1),
    }


def check_budgets(stages: dict, budgets: dict | None = None) -> list[str]:
    """Budget names this command's timings broke (empty when all pass).

    ``budgets`` overrides :data:`BUDGETS` for this call (see
    :func:`get_budgets`); the module-level budgets are unchanged.
    """
    active = budgets if budgets is not None else BUDGETS
    broken = []
    total = stages.get("total_ms", 0.0)
    if total > active["local_skill_ms"]:
        broken.append("local_skill_ms")
    route = stages.get("route_ms", 0.0)
    if route > active["route_ms"]:
        broken.append("route_ms")
    return broken


def check_budgets_warnings(stages: dict, budgets: dict | None = None) -> list[dict]:
    """Warning-only budget check: never raises, never fails a run.

    Returns one ``{"budget": ..., "actual_ms": ..., "budget_ms": ...}``
    dict per broken budget (empty when all pass). This is the check
    to use on a slow/shared CPU: a missed budget is reported as a
    warning in the measurement report, not as a CI failure — wall
    clock on shared hardware is not a code regression. Tests assert
    on this function's *structure*, never on absolute timings.
    """
    active = budgets if budgets is not None else BUDGETS
    warnings = []
    for key, stage in (("local_skill_ms", "total_ms"), ("route_ms", "route_ms")):
        actual = stages.get(stage, 0.0)
        if actual > active[key]:
            warnings.append(
                {
                    "budget": key,
                    "actual_ms": round(actual, 1),
                    "budget_ms": active[key],
                }
            )
    return warnings


def run_benchmark(assistant, commands=None) -> list[dict]:
    """Run ``commands`` through a text-mode Assistant, timed.

    ``assistant.say`` is expected to be monkeypatched/captured by the
    caller when the table should not print replies; this function
    only times :meth:`Assistant.handle` per command and returns one
    row per command: ``{"command": ..., "total_ms": ...,
    "replied": bool, "over_budget": bool}``.
    """
    rows = []
    for command in commands or BENCHMARK_COMMANDS:
        said: list[str] = []
        original_say = assistant.say
        assistant.say = said.append  # type: ignore[method-assign]
        timer = StageTimer()
        try:
            assistant.handle(command)
        except Exception:  # noqa: BLE001 - DELIBERATE broad: the benchmarked command is arbitrary; a benchmark command must never crash the harness
            pass
        finally:
            assistant.say = original_say  # type: ignore[method-assign]
        total = timer.total_ms()
        rows.append(
            {
                "command": command,
                "total_ms": round(total, 1),
                "replied": bool(said),
                "over_budget": total > BUDGETS["local_skill_ms"],
            }
        )
    return rows


def format_benchmark(rows: list[dict]) -> str:
    """The benchmark table, as printed by ``python main.py --benchmark``."""
    lines = ["command | ms | replied | budget", "-" * 52]
    for row in rows:
        lines.append(
            f"{row['command'][:38]:38} | {row['total_ms']:>7.1f} | "
            f"{'yes' if row['replied'] else 'no':7} | "
            f"{'OVER' if row['over_budget'] else 'ok'}"
        )
    over = sum(1 for row in rows if row["over_budget"])
    lines.append(
        f"{len(rows)} commands, {over} over the "
        f"{BUDGETS['local_skill_ms']:.0f} ms local-skill budget."
    )
    return "\n".join(lines)

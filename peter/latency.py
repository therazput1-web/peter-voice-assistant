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

    parts = " ".join(
        f"{name}={value:.0f}ms" for name, value in sorted(stages.items())
    )
    logger.info('latency command="%s" %s', scrub_log_text(command), parts)


def check_budgets(stages: dict) -> list[str]:
    """Budget names this command's timings broke (empty when all pass)."""
    broken = []
    total = stages.get("total_ms", 0.0)
    if total > BUDGETS["local_skill_ms"]:
        broken.append("local_skill_ms")
    route = stages.get("route_ms", 0.0)
    if route > BUDGETS["route_ms"]:
        broken.append("route_ms")
    return broken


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

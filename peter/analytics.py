"""Performance + token analytics from the trace log (Phase 7, E7.12).

The per-turn trace log (``peter.trace``, F1.15) already records every
turn's tool, confidence, grounding source and stage latencies. This
module aggregates it — no new logging, no estimates:

* turns, per-tool counts, grounding split (local vs llm)
* latency: mean / p50 / p95 of total, route and llm stages
* voice latency (P9 item 186): per-stage count / mean / median /
  p95 / max over voice turns' ``stages_ms``, plus budget-breach
  counts (1,000 ms response-start, 300 ms first-audio, per-stage
  engineering budgets from ``peter.voice.latency``)
* tokens: summed ONLY when a trace entry actually carries token
  counts (``tokens`` / ``prompt_tokens`` / ``completion_tokens``).
  The current assistant does not record token counts, so the report
  says so plainly ("0 turns recorded token counts") instead of
  estimating tokens from characters. When a future LLM backend
  records them, the same report starts showing real numbers.
* cost (P9 item 187): when a :class:`peter.tokens.TokenLedger`
  is passed, tokens + cost per day and per (provider, model)
  from the ledger's recorded rows. Cost is computed only from
  rates the user configured — no rates are invented, so an
  unpriced provider's cost is reported as unknown, never $0.
  No provider in the repo exposes token usage today, so live
  calls record with unknown counts and the cap/cost only bite
  on tokens actually recorded.

The dashboard's ``GET /analytics`` serves this; ``main.py report``
already covers productivity counts (G10) — this is the latency and
token half of E7.12.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
from collections import Counter
from pathlib import Path

from .trace import trace_path


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = math.ceil(pct / 100 * len(ordered)) - 1
    return ordered[max(0, min(index, len(ordered) - 1))]


def _latency_stats(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"count": 0, "mean": None, "median": None, "p50": None,
                "p95": None, "max": None}
    p50 = _percentile(values, 50)
    return {
        "count": len(values),
        "mean": round(sum(values) / len(values), 1),
        "median": p50,
        "p50": p50,
        "p95": _percentile(values, 95),
        "max": max(values),
    }


def summarize_voice_latency(entries: list[dict]) -> dict:
    """Per-stage voice latency aggregation (PETER 4.1, item 186).

    Voice turns are the trace entries with ``"voice": True``; the
    voice pipeline records each turn's stages in ``stages_ms``
    (see :mod:`peter.voice.pipeline`). For every stage seen —
    including the two brief-budget timings ``response_start_ms``
    and ``first_audio_ms`` — this returns count / mean / median /
    p95 / max over the turns that recorded that stage, plus
    budget-breach counts: how many voice turns missed the
    1,000 ms response-start budget, how many missed the 300 ms
    first-audio budget, and per-stage breach counts against the
    engineering budgets in ``peter.voice.latency``.

    Breaches prefer the ``budgets`` dict the pipeline already
    recorded for the turn (so the aggregation agrees with the
    per-turn verdict); a turn with no recorded budgets is judged
    from its stages with :func:`peter.voice.latency.check_voice_budgets`.
    Turns with no first audio are counted under ``no_audio_turns``
    rather than silently counted as meeting either budget.
    """
    voice = [e for e in entries if e.get("voice")]
    stage_values: dict[str, list[float]] = {}
    timed_turns = 0
    response_missed = 0
    first_audio_missed = 0
    no_audio_turns = 0
    by_stage: dict[str, int] = {}
    for entry in voice:
        stages = entry.get("stages_ms")
        if not isinstance(stages, dict) or not stages:
            continue
        timed_turns += 1
        for name, value in stages.items():
            if isinstance(value, (int, float)):
                stage_values.setdefault(str(name), []).append(float(value))
        budgets = entry.get("budgets")
        if not isinstance(budgets, dict):
            try:
                from .voice.latency import check_voice_budgets

                budgets = check_voice_budgets(stages)
            except (ImportError, TypeError):
                budgets = {}
        if budgets.get("response_start") is False:
            response_missed += 1
        if budgets.get("first_audio") is False:
            first_audio_missed += 1
        broken = budgets.get("stages") or []
        if isinstance(broken, list):
            for name in broken:
                if str(name) == "no_audio":
                    no_audio_turns += 1
                else:
                    by_stage[str(name)] = by_stage.get(str(name), 0) + 1
    return {
        "voice_turns": len(voice),
        "turns_with_stage_timings": timed_turns,
        "stages": {
            name: _latency_stats(values)
            for name, values in sorted(stage_values.items())
        },
        "budget_breaches": {
            "response_start_missed": response_missed,
            "first_audio_missed": first_audio_missed,
            "by_stage": dict(sorted(by_stage.items())),
            "no_audio_turns": no_audio_turns,
        },
        "note": ("No voice turns recorded yet — run a voice turn "
                 "and per-stage latency appears here.")
        if not voice else None,
    }


def load_trace_entries(path: str | Path | None = None) -> list[dict]:
    """Trace entries as dicts; a missing/unreadable log is empty, not an error."""
    target = path or trace_path()
    if not target or not os.path.exists(target):
        return []
    entries = []
    with open(target, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
    return entries


#: Agent-run statuses that count as a completed task / a failed task
#: for the success rate (3I.73). Anything else (clarification asked,
#: confirmation awaited, cancelled, no tool found) is unresolved, not
#: a success and not a failure — it is counted separately so the rate
#: is never inflated by questions Peter asked instead of acting.
SUCCESS_STATUSES = ("done",)
FAILURE_STATUSES = ("failed", "budget_exceeded", "timeout")


def success_rate(entries: list[dict]) -> dict:
    """Task success rate from agent-loop trace entries (3I.73).

    Only entries the agent loop recorded (``agent_run: True``) carry
    an outcome. Plain turns have no outcome and are not counted —
    counting them as successes would invent a rate. When no agent
    runs are recorded, ``rate`` is None with a note saying so.
    """
    runs = [e for e in entries if e.get("agent_run")]
    by_status: dict[str, int] = {}
    for entry in runs:
        status = str(entry.get("status") or "unknown")
        by_status[status] = by_status.get(status, 0) + 1
    done = sum(by_status.get(s, 0) for s in SUCCESS_STATUSES)
    failed = sum(by_status.get(s, 0) for s in FAILURE_STATUSES)
    decided = done + failed
    return {
        "agent_runs": len(runs),
        "by_status": by_status,
        "succeeded": done,
        "failed": failed,
        "unresolved": len(runs) - decided,
        "rate": round(done / decided, 4) if decided else None,
        "note": ("No agent-loop runs recorded yet — run the agent "
                 "loop and the rate appears here.")
        if not runs else None,
    }


def summarize(entries: list[dict], ledger=None) -> dict:
    """Aggregate trace entries into the analytics payload.

    ``ledger`` is an optional :class:`peter.tokens.TokenLedger`:
    when given, the payload also carries ``monthly_tokens`` (ledger
    totals + cap status + cost). Without it the payload is exactly
    as before.
    """
    tools: Counter[str] = Counter()
    grounding: Counter[str] = Counter()
    total_ms: list[float] = []
    route_ms: list[float] = []
    llm_ms: list[float] = []
    token_turns = 0
    prompt_tokens = 0
    completion_tokens = 0
    for entry in entries:
        route = entry.get("route") or {}
        if route.get("tool"):
            tools[route["tool"]] += 1
        if entry.get("grounding"):
            grounding[str(entry["grounding"])] += 1
        latency = entry.get("latency_ms") or {}
        if isinstance(latency.get("total"), (int, float)):
            total_ms.append(float(latency["total"]))
        if isinstance(latency.get("route"), (int, float)):
            route_ms.append(float(latency["route"]))
        if isinstance(latency.get("llm"), (int, float)):
            llm_ms.append(float(latency["llm"]))
        tokens = entry.get("tokens")
        if isinstance(tokens, dict):
            prompt = tokens.get("prompt_tokens")
            completion = tokens.get("completion_tokens")
            if isinstance(prompt, (int, float)) or isinstance(completion, (int, float)):
                token_turns += 1
                prompt_tokens += int(prompt or 0)
                completion_tokens += int(completion or 0)
        elif isinstance(tokens, (int, float)):
            token_turns += 1
            completion_tokens += int(tokens)
    payload = {
        "turns": len(entries),
        "tools": dict(tools.most_common()),
        "grounding": dict(grounding),
        "success": success_rate(entries),
        "latency_ms": {
            "total": _latency_stats(total_ms),
            "route": _latency_stats(route_ms),
            "llm": _latency_stats(llm_ms),
        },
        # P4.1 P9 item 186: per-stage voice latency aggregation
        # (count/mean/median/p95/max per stage + budget breaches),
        # served by the same payload as GET /analytics and
        # `main.py analytics` — no new endpoint.
        "voice_latency": summarize_voice_latency(entries),
        "tokens": {
            "turns_recorded": token_turns,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "note": ("Token counts are summed only from turns that "
                     "recorded them; no tokens are estimated.")
            if token_turns == 0 else None,
        },
    }
    # P4.1 P3 item 88: when a token ledger is passed, the monthly
    # ledger totals (recorded per LLM call, not per trace turn) ride
    # along — same payload, one extra key, only when asked for.
    if ledger is not None:
        try:
            payload["monthly_tokens"] = {
                "ledger": ledger.monthly_totals(),
                "cap": ledger.cap_status(),
                "cost": ledger.monthly_cost(),
                # P4.1 P9 item 187: cost aggregation — tokens +
                # cost per day and per (provider, model), from the
                # same recorded ledger rows. Unpriced providers
                # report cost None (unknown), never $0. Trace turns
                # carry no provider/model, so no cost can be
                # computed from the trace alone.
                "cost_by_day": ledger.daily_cost_breakdown(),
                "cost_by_model": ledger.cost_by_model(),
            }
        except (sqlite3.Error, OSError, RuntimeError, ValueError, AttributeError, TypeError):
            pass
    return payload


def analytics(path: str | Path | None = None, ledger=None) -> dict:
    """Full analytics payload for the trace log at *path* (default log).

    ``ledger`` is an optional :class:`peter.tokens.TokenLedger` for
    the ``monthly_tokens`` section (see :func:`summarize`).
    """
    return summarize(load_trace_entries(path), ledger=ledger)


def format_analytics(payload: dict) -> str:
    """Human-readable analytics summary."""
    lines = [f"Turns recorded: {payload['turns']}"]
    total = payload["latency_ms"]["total"]
    if total["count"]:
        lines.append(
            f"Latency (total ms): mean {total['mean']}, p50 {total['p50']}, "
            f"p95 {total['p95']}, max {total['max']} (n={total['count']})")
    else:
        lines.append("Latency: no turns recorded latencies.")
    if payload["tools"]:
        top = ", ".join(f"{name}×{count}"
                        for name, count in list(payload["tools"].items())[:5])
        lines.append(f"Most used tools: {top}")
    voice = payload.get("voice_latency") or {}
    if voice.get("voice_turns"):
        breaches = voice.get("budget_breaches") or {}
        lines.append(
            f"Voice latency: {voice['voice_turns']} voice turn(s), "
            f"{voice.get('turns_with_stage_timings', 0)} with stage timings; "
            f"response-start budget missed {breaches.get('response_start_missed', 0)}, "
            f"first-audio budget missed {breaches.get('first_audio_missed', 0)}"
            + (f", no-audio turns {breaches['no_audio_turns']}"
               if breaches.get("no_audio_turns") else "")
            + ".")
        for name, stats in (voice.get("stages") or {}).items():
            if stats.get("count"):
                lines.append(
                    f"  Voice stage {name}: mean {stats['mean']} ms, "
                    f"median {stats['median']} ms, p95 {stats['p95']} ms, "
                    f"max {stats['max']} ms (n={stats['count']})")
    else:
        lines.append("Voice latency: no voice turns recorded yet.")
    success = payload.get("success") or {}
    if success.get("agent_runs"):
        rate = success.get("rate")
        lines.append(
            f"Agent task success: {success['succeeded']}/"
            f"{success['succeeded'] + success['failed']} decided "
            f"({rate if rate is not None else 'n/a'}), "
            f"{success['unresolved']} unresolved, "
            f"{success['agent_runs']} runs total.")
    else:
        lines.append("Agent task success: no agent-loop runs recorded yet.")
    if payload["grounding"]:
        lines.append("Grounding: " + ", ".join(
            f"{name}×{count}" for name, count in payload["grounding"].items()))
    tokens = payload["tokens"]
    if tokens["turns_recorded"]:
        lines.append(
            f"Tokens: {tokens['total_tokens']} total "
            f"({tokens['prompt_tokens']} prompt + "
            f"{tokens['completion_tokens']} completion) over "
            f"{tokens['turns_recorded']} turn(s).")
    else:
        lines.append("Tokens: no turns recorded token counts — nothing estimated.")
    monthly = payload.get("monthly_tokens") or {}
    if monthly:
        ledger = monthly.get("ledger") or {}
        cap = monthly.get("cap") or {}
        cost = monthly.get("cost") or {}
        lines.append(
            f"Monthly tokens (ledger): {ledger.get('total_tokens', 0)} "
            f"recorded over {ledger.get('calls', 0)} call(s)"
            + (f", {ledger.get('calls_with_unknown_tokens', 0)} call(s) "
               "reported no counts" if ledger.get('calls_with_unknown_tokens') else "")
            + ".")
        if cap.get("cap") is not None:
            lines.append(
                f"Monthly cap: {cap['used']}/{cap['cap']} used, "
                f"{cap['remaining']} remaining"
                + (" — ALERT: cap nearly reached" if cap.get("alert") else "")
                + (" — EXCEEDED" if cap.get("exceeded") else "")
                + ".")
        if cost.get("cost_usd") is not None:
            lines.append(f"Monthly cost: ${cost['cost_usd']:.4f} "
                         f"({cost.get('priced_tokens', 0)} priced tokens).")
        elif cost.get("unpriced_providers"):
            lines.append("Monthly cost: unknown — no rates configured for "
                         + ", ".join(cost["unpriced_providers"]) + ".")
        by_day = monthly.get("cost_by_day") or []
        if by_day:
            priced_days = [d for d in by_day if d.get("cost_usd") is not None]
            lines.append(
                f"Cost by day: {len(by_day)} day(s) with recorded calls"
                + (f", {len(priced_days)} priced, top "
                   f"{max(priced_days, key=lambda d: d['cost_usd'])['date']} "
                   f"${max(priced_days, key=lambda d: d['cost_usd'])['cost_usd']:.4f}"
                   if priced_days else ", none priced")
                + ".")
        by_model = monthly.get("cost_by_model") or []
        if by_model:
            top = by_model[0]
            lines.append(
                f"Cost by model: {len(by_model)} provider/model row(s); "
                f"largest {top['provider']}/{top['model']} "
                f"{top['total_tokens']} tokens"
                + (f", ${top['cost_usd']:.4f}" if top.get("cost_usd") is not None
                   else ", cost unknown (no rate configured)")
                + ".")
    return "\n".join(lines)

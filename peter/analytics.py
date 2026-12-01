"""Performance + token analytics from the trace log (Phase 7, E7.12).

The per-turn trace log (``peter.trace``, F1.15) already records every
turn's tool, confidence, grounding source and stage latencies. This
module aggregates it — no new logging, no estimates:

* turns, per-tool counts, grounding split (local vs llm)
* latency: mean / p50 / p95 of total, route and llm stages
* tokens: summed ONLY when a trace entry actually carries token
  counts (``tokens`` / ``prompt_tokens`` / ``completion_tokens``).
  The current assistant does not record token counts, so the report
  says so plainly ("0 turns recorded token counts") instead of
  estimating tokens from characters. When a future LLM backend
  records them, the same report starts showing real numbers.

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
        return {"count": 0, "mean": None, "p50": None, "p95": None,
                "max": None}
    return {
        "count": len(values),
        "mean": round(sum(values) / len(values), 1),
        "p50": _percentile(values, 50),
        "p95": _percentile(values, 95),
        "max": max(values),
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
    tools = Counter()
    grounding = Counter()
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
    return "\n".join(lines)

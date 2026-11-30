"""Per-turn trace log (Phase 1, F1.15).

Every turn records one JSON line: the query, the router's decision
(tool, confidence, ambiguous?), the arguments, the grounding source,
and the stage latencies. The log is replayable: ``replay`` re-runs
the router on a recorded query and reports whether the decision
still matches — the check that a refactor did not change routing.

The log lives at ``~/.peter/traces.jsonl`` (``PETER_TRACE_FILE``
overrides; empty string disables tracing). Queries are the user's
own words, kept on their device like the command history.
"""

from __future__ import annotations

import json
import os
import time
import uuid

DEFAULT_PATH = os.path.expanduser("~/.peter/traces.jsonl")


def trace_path() -> str | None:
    """Trace file path, or None when tracing is disabled."""
    override = os.environ.get("PETER_TRACE_FILE")
    if override is not None:
        return override or None
    return DEFAULT_PATH


class TraceLogger:
    """Append-only JSONL trace log."""

    def __init__(self, path: str | None = None):
        self.path = trace_path() if path is None else path

    @property
    def enabled(self) -> bool:
        return bool(self.path)

    def record(self, turn: dict) -> str | None:
        """Record one turn; returns its trace id, or None if disabled."""
        if not self.path:
            return None
        trace_id = uuid.uuid4().hex[:12]
        entry = {"trace_id": trace_id, "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
        entry.update(turn)
        try:
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            return None
        return trace_id

    def read_all(self) -> list[dict]:
        """All recorded turns (newest last)."""
        if not self.path or not os.path.exists(self.path):
            return []
        entries = []
        with open(self.path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        return entries


def replay(trace_id: str, path: str | None = None) -> dict | None:
    """Re-run the router on a recorded turn; compare the decision.

    Returns ``{"trace_id", "query", "recorded_tool", "replayed_tool",
    "match"}`` or None when the trace id is unknown. A mismatch after
    a refactor means routing changed and needs a look.
    """
    from .router import route

    logger = TraceLogger(path)
    for entry in logger.read_all():
        if entry.get("trace_id") == trace_id:
            replayed = route(entry.get("query", ""))
            recorded = (entry.get("route") or {}).get("tool")
            return {
                "trace_id": trace_id,
                "query": entry.get("query"),
                "recorded_tool": recorded,
                "replayed_tool": replayed.tool.name if replayed.tool else None,
                "match": recorded == (replayed.tool.name if replayed.tool else None),
            }
    return None

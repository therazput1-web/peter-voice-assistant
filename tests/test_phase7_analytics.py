"""Phase 7 analytics tests (E7.12).

Latency + tool + grounding aggregates from the trace log; tokens
summed only when a turn recorded them — never estimated.
"""

import json

from peter.analytics import analytics, format_analytics, summarize


def _write_trace(tmp_path, entries):
    path = tmp_path / "traces.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in entries),
                    encoding="utf-8")
    return path


def _entry(tool, total, route=10.0, llm=None, grounding="local", tokens=None):
    entry = {
        "query": "test",
        "route": {"tool": tool, "confidence": 0.9, "ambiguous": False},
        "grounding": grounding,
        "latency_ms": {"total": total, "route": route},
    }
    if llm is not None:
        entry["latency_ms"]["llm"] = llm
    if tokens is not None:
        entry["tokens"] = tokens
    return entry


def test_empty_log_reports_zero_turns(tmp_path) -> None:
    path = _write_trace(tmp_path, [])
    payload = analytics(path)
    assert payload["turns"] == 0
    assert payload["latency_ms"]["total"]["count"] == 0
    assert payload["tokens"]["turns_recorded"] == 0
    assert "no turns recorded token counts" in format_analytics(payload)


def test_latency_and_tool_counts(tmp_path) -> None:
    entries = [
        _entry("time", 100.0),
        _entry("time", 200.0),
        _entry("weather", 300.0, llm=150.0, grounding="llm"),
    ]
    payload = analytics(_write_trace(tmp_path, entries))
    assert payload["turns"] == 3
    assert payload["tools"] == {"time": 2, "weather": 1}
    assert payload["grounding"] == {"local": 2, "llm": 1}
    total = payload["latency_ms"]["total"]
    assert total["mean"] == 200.0
    assert total["p50"] == 200.0
    assert total["p95"] == 300.0
    assert total["max"] == 300.0
    assert payload["latency_ms"]["llm"]["count"] == 1


def test_tokens_summed_only_when_recorded(tmp_path) -> None:
    entries = [
        _entry("time", 100.0),
        _entry("weather", 200.0, grounding="llm",
               tokens={"prompt_tokens": 40, "completion_tokens": 25}),
    ]
    payload = analytics(_write_trace(tmp_path, entries))
    assert payload["tokens"]["turns_recorded"] == 1
    assert payload["tokens"]["total_tokens"] == 65
    text = format_analytics(payload)
    assert "65 total" in text


def test_malformed_lines_skipped(tmp_path) -> None:
    path = tmp_path / "traces.jsonl"
    path.write_text('{"query": "ok"}\nnot json\n{"query": "ok2"}\n',
                    encoding="utf-8")
    assert analytics(path)["turns"] == 2


def test_missing_log_is_empty() -> None:
    assert summarize([])["turns"] == 0

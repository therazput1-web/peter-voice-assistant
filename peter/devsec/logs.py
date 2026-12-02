"""Log analysis / incident investigation helpers (PETER 4.0, Phase 7,
Part 3 section G, item 53).

Parses LOCAL log files only (common formats), counts error classes,
extracts timelines, and flags suspicious patterns such as failed
logins and repeated errors — with counts. Analysis only: this module
never probes anything, never opens a network connection, and never
modifies a log file.

Authorised use only: analyse log files the user owns or has permission
to inspect, with the user's approval for that use.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from pathlib import Path

MAX_LINES = 200_000
MAX_BYTES = 50_000_000

# ISO-8601-ish timestamp at the start of a line.
_ISO_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?"
    r"(?:Z|[+-]\d{2}:?\d{2})?)"
)
# Syslog-ish: "Nov 30 21:56:35 hostname ..."
_SYSLOG_RE = re.compile(
    r"^(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2})\s+(?P<time>\d{2}:\d{2}:\d{2})\s+"
)
# Python logging style: "2026-11-30 21:56:35,123 LEVEL name: message"
_PYLOG_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:,\d+)?)\s+"
    r"(?P<level>DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\b\s*(?P<rest>.*)$"
)
# Apache common log: '127.0.0.1 - - [30/Nov/2026:21:56:35 +0530] "GET / ..." 200 123'
_APACHE_RE = re.compile(
    r'^(?P<ip>\d{1,3}(?:\.\d{1,3}){3})\s+\S+\s+\S+\s+'
    r"\[(?P<ts>[^\]]+)\]\s+\"(?P<method>[A-Z]+) (?P<path>\S+) [^\"]*\"\s+"
    r"(?P<status>\d{3})\b"
)

_LEVEL_WORDS = ("CRITICAL", "ERROR", "WARNING", "WARN", "INFO", "DEBUG")

_SUSPICIOUS_PATTERNS = (
    ("failed_login", re.compile(r"failed (password|login|logon|authentication)", re.I)),
    ("invalid_user", re.compile(r"invalid user", re.I)),
    ("auth_failure", re.compile(r"authentication (failure|failed|error)", re.I)),
    ("permission_denied", re.compile(r"permission denied", re.I)),
    ("sql_error", re.compile(r"sql (syntax|error)|database error|ORA-\d+", re.I)),
    ("traceback", re.compile(r"^Traceback \(most recent call last\)", re.I)),
    ("unauthorized", re.compile(r"\b401\b|unauthorized|unauthenticated", re.I)),
    ("repeated_404", re.compile(r'"(GET|POST|HEAD) [^"]+" 404\b')),
)

_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}


def _parse_iso(value: str) -> datetime | None:
    text = value.replace("Z", "+00:00")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_log_line(line: str) -> dict:
    """Parse one log line into ``{"timestamp", "level", "message", "raw"}``.

    ``timestamp`` is an ISO string or ``None`` when the line carries no
    parseable timestamp; ``level`` is one of DEBUG/INFO/WARNING/ERROR/
    CRITICAL or ``"UNKNOWN"``. Never raises on malformed input.
    """
    raw = line.rstrip("\n")
    entry: dict = {"timestamp": None, "level": "UNKNOWN", "message": raw, "raw": raw}
    match = _PYLOG_RE.match(raw)
    if match:
        parsed = _parse_iso(match.group("ts").replace(",", "."))
        entry["timestamp"] = parsed.isoformat() if parsed else None
        entry["level"] = "WARNING" if match.group("level") == "WARN" else match.group("level")
        entry["message"] = match.group("rest")
        return entry
    match = _APACHE_RE.match(raw)
    if match:
        try:
            parsed = datetime.strptime(match.group("ts"), "%d/%b/%Y:%H:%M:%S %z")
            entry["timestamp"] = parsed.isoformat()
        except ValueError:
            pass
        status = int(match.group("status"))
        entry["level"] = "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO"
        entry["message"] = f"{match.group('method')} {match.group('path')} -> {status}"
        return entry
    match = _ISO_RE.match(raw)
    if match:
        parsed = _parse_iso(match.group("ts"))
        entry["timestamp"] = parsed.isoformat() if parsed else None
        rest = raw[match.end():].strip()
        for word in _LEVEL_WORDS:
            if re.search(rf"\b{word}\b", rest, re.I):
                entry["level"] = "WARNING" if word == "WARN" else word
                break
        entry["message"] = rest
        return entry
    match = _SYSLOG_RE.match(raw)
    if match:
        month = _MONTHS.get(match.group("mon"))
        if month:
            now = datetime.now()
            try:
                hour, minute, second = map(int, match.group("time").split(":"))
                parsed = datetime(now.year, month, int(match.group("day")),
                                  hour, minute, second)
                entry["timestamp"] = parsed.isoformat()
            except ValueError:
                pass
        entry["message"] = raw[match.end():].strip()
        return entry
    for word in _LEVEL_WORDS:
        if re.search(rf"\b{word}\b", raw, re.I):
            entry["level"] = "WARNING" if word == "WARN" else word
            break
    return entry


def parse_log_file(path: str | Path, max_lines: int = MAX_LINES) -> dict:
    """Parse a local log file into a list of entries.

    Returns ``{"ok": True, "entries": [...], "lines_read": ...,
    "truncated": bool}`` or ``{"ok": False, "error": ...}`` for a
    missing path, a directory, or a file over the size cap. The file is
    only read, never modified.
    """
    try:
        target = Path(path)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"invalid path: {exc}"}
    if not target.exists():
        return {"ok": False, "error": f"path does not exist: {target}"}
    if not target.is_file():
        return {"ok": False, "error": f"path is not a file: {target}"}
    try:
        size = target.stat().st_size
    except OSError as exc:
        return {"ok": False, "error": f"cannot stat file: {exc}"}
    if size > MAX_BYTES:
        return {"ok": False, "error": f"file over the {MAX_BYTES}-byte size cap: {target}"}
    entries: list[dict] = []
    truncated = False
    try:
        with target.open(encoding="utf-8", errors="replace") as handle:
            for line_no, line in enumerate(handle, start=1):
                if line_no > max_lines:
                    truncated = True
                    break
                if not line.strip():
                    continue
                entry = parse_log_line(line)
                entry["line_no"] = line_no
                entries.append(entry)
    except OSError as exc:
        return {"ok": False, "error": f"cannot read file: {exc}"}
    return {
        "ok": True,
        "path": str(target),
        "entries": entries,
        "lines_read": len(entries),
        "truncated": truncated,
    }


def count_error_classes(entries: list) -> dict:
    """Count entries by level and by first-word error class.

    Returns ``{"by_level": {...}, "by_class": {...}}``. The "class" is
    the first word of the message, lower-cased, so repeated identical
    failures group together.
    """
    by_level: Counter = Counter()
    by_class: Counter = Counter()
    for entry in entries or []:
        by_level[entry.get("level", "UNKNOWN")] += 1
        message = (entry.get("message") or "").strip()
        first = message.split(None, 1)[0].lower().strip("[]():") if message else "(empty)"
        by_class[first or "(empty)"] += 1
    return {"by_level": dict(by_level), "by_class": dict(by_class.most_common(20))}


def build_timeline(entries: list) -> list[dict]:
    """Return timestamped entries sorted oldest-first.

    Entries without a parseable timestamp are left out (the count is
    reported by :func:`summarize_log`).
    """
    stamped = [e for e in (entries or []) if e.get("timestamp")]
    return sorted(stamped, key=lambda e: e["timestamp"])


def flag_suspicious(entries: list, *, max_examples: int = 5) -> dict:
    """Flag suspicious patterns in parsed entries, with counts.

    Patterns cover failed logins, invalid users, auth failures,
    permission denials, SQL/database errors, tracebacks, 401s and
    repeated 404s. Returns ``{"flags": {name: {"count": n,
    "examples": [...]}}}`` — counts only, with at most ``max_examples``
    short example lines per pattern. This is analysis of local data,
    not probing of any system.
    """
    flags: dict[str, dict] = {}
    for name, pattern in _SUSPICIOUS_PATTERNS:
        matches = [e for e in (entries or []) if pattern.search(e.get("raw", ""))]
        if matches:
            flags[name] = {
                "count": len(matches),
                "examples": [m.get("raw", "")[:200] for m in matches[:max_examples]],
            }
    return {"flags": flags}


def summarize_log(path: str | Path) -> dict:
    """Parse a log file and return the full summary in one call.

    Combines :func:`parse_log_file`, :func:`count_error_classes`,
    :func:`build_timeline` bounds and :func:`flag_suspicious`.
    """
    parsed = parse_log_file(path)
    if not parsed["ok"]:
        return parsed
    entries = parsed["entries"]
    timeline = build_timeline(entries)
    return {
        "ok": True,
        "path": parsed["path"],
        "lines_read": parsed["lines_read"],
        "truncated": parsed["truncated"],
        "entries_with_timestamp": len(timeline),
        "entries_without_timestamp": len(entries) - len(timeline),
        "first_timestamp": timeline[0]["timestamp"] if timeline else None,
        "last_timestamp": timeline[-1]["timestamp"] if timeline else None,
        "counts": count_error_classes(entries),
        "suspicious": flag_suspicious(entries),
    }

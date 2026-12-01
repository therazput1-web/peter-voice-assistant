"""Tests for peter.devsec.logs (Phase 7, item 53).

Analysis of fixture log files in pytest tmp dirs only. No probing,
no network. The sample user in fixtures is fictional.
"""

from __future__ import annotations

from peter.devsec import logs as devsec_logs

SAMPLE_LOG = """2026-11-30 21:00:01,123 INFO app: started for Alex
2026-11-30 21:00:02,456 WARNING app: retrying connection
2026-11-30 21:00:03,789 ERROR app: database error while saving
2026-11-30 21:00:04,000 ERROR app: database error while saving
Nov 30 21:00:05 myhost sshd[123]: Failed password for invalid user alex from 10.0.0.9 port 22
Nov 30 21:00:06 myhost sshd[123]: Failed password for alex from 10.0.0.9 port 22
127.0.0.1 - - [30/Nov/2026:21:00:07 +0530] "GET /missing HTTP/1.1" 404 123
127.0.0.1 - - [30/Nov/2026:21:00:08 +0530] "GET /ok HTTP/1.1" 200 456
plain line with no timestamp at all
"""


def test_parse_log_line_formats() -> None:
    pylog = devsec_logs.parse_log_line("2026-11-30 21:00:01,123 ERROR app: boom")
    assert pylog["level"] == "ERROR"
    assert pylog["timestamp"] == "2026-11-30T21:00:01.123000"

    syslog = devsec_logs.parse_log_line("Nov 30 21:00:05 myhost sshd[1]: Failed password")
    assert syslog["timestamp"] is not None
    assert syslog["timestamp"].startswith("2026-11-30T21:00:05") or \
        syslog["timestamp"].endswith("T21:00:05")

    apache = devsec_logs.parse_log_line(
        '127.0.0.1 - - [30/Nov/2026:21:00:07 +0530] "GET /x HTTP/1.1" 404 123')
    assert apache["level"] == "WARNING"
    assert apache["timestamp"] == "2026-11-30T21:00:07+05:30"

    plain = devsec_logs.parse_log_line("just a message")
    assert plain["level"] == "UNKNOWN"
    assert plain["timestamp"] is None


def test_parse_log_file_and_counts(tmp_path) -> None:
    log_file = tmp_path / "app.log"
    log_file.write_text(SAMPLE_LOG, encoding="utf-8")
    parsed = devsec_logs.parse_log_file(log_file)
    assert parsed["ok"] is True
    assert parsed["lines_read"] == 9
    assert parsed["truncated"] is False
    counts = devsec_logs.count_error_classes(parsed["entries"])
    assert counts["by_level"]["ERROR"] == 2
    assert counts["by_level"]["INFO"] == 2  # one pylog INFO + one Apache 200
    assert counts["by_level"]["WARNING"] == 2  # one pylog WARNING + one Apache 404
    assert counts["by_class"]["app"] == 4  # logger name groups the four pylog lines


def test_build_timeline_sorts_and_skips_unstamped(tmp_path) -> None:
    log_file = tmp_path / "app.log"
    log_file.write_text(SAMPLE_LOG, encoding="utf-8")
    parsed = devsec_logs.parse_log_file(log_file)
    timeline = devsec_logs.build_timeline(parsed["entries"])
    assert len(timeline) == 8  # the plain line has no timestamp
    stamps = [entry["timestamp"] for entry in timeline]
    assert stamps == sorted(stamps)


def test_flag_suspicious_counts_failed_logins(tmp_path) -> None:
    log_file = tmp_path / "app.log"
    log_file.write_text(SAMPLE_LOG, encoding="utf-8")
    parsed = devsec_logs.parse_log_file(log_file)
    flags = devsec_logs.flag_suspicious(parsed["entries"])
    assert flags["flags"]["failed_login"]["count"] == 2
    assert flags["flags"]["invalid_user"]["count"] == 1
    assert flags["flags"]["sql_error"]["count"] == 2
    assert flags["flags"]["repeated_404"]["count"] == 1


def test_summarize_log_combines_everything(tmp_path) -> None:
    log_file = tmp_path / "app.log"
    log_file.write_text(SAMPLE_LOG, encoding="utf-8")
    summary = devsec_logs.summarize_log(log_file)
    assert summary["ok"] is True
    assert summary["lines_read"] == 9
    assert summary["entries_with_timestamp"] == 8
    assert summary["entries_without_timestamp"] == 1
    assert summary["first_timestamp"] is not None
    assert summary["last_timestamp"] is not None
    assert summary["first_timestamp"] <= summary["last_timestamp"]
    assert summary["suspicious"]["flags"]["failed_login"]["count"] == 2


def test_parse_log_file_rejects_bad_paths(tmp_path) -> None:
    assert devsec_logs.parse_log_file(tmp_path / "missing.log")["ok"] is False
    assert devsec_logs.parse_log_file(tmp_path)["ok"] is False
    assert devsec_logs.summarize_log(tmp_path / "missing.log")["ok"] is False

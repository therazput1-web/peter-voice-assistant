"""Tests for laptop <-> phone sync (v3.2.0).

Run:  python -m pytest tests/test_sync.py -q
No network, no cloud: the sync file is a local JSON file the user moves
himself.
"""

import json
import os

from peter.sync import (
    DEFAULT_SYNC_FILE,
    build_sync_data,
    export_sync_file,
    import_sync_file,
    merge_sync_data,
)


def test_build_sync_data_marks_app_and_version() -> None:
    payload = build_sync_data({"my colour": "blue"}, [{"time": "07:00", "task": "study"}])
    assert payload["app"] == "peter-sync"
    assert payload["version"] == 1
    assert payload["memory"]["my colour"]["value"] == "blue"
    assert payload["memory"]["my colour"]["updated_at"]
    assert payload["schedules"][0]["task"] == "study"


def test_merge_newest_wins_and_schedules_dedupe() -> None:
    local_memory = {"my colour": "blue", "my pet": "dog"}
    local_schedules = [{"time": "07:00", "task": "study", "last_fired": ""}]
    incoming = build_sync_data(
        {"my colour": "red", "my city": "Delhi"},
        [
            {"time": "07:00", "task": "study", "last_fired": ""},
            {"time": "21:00", "task": "read", "last_fired": ""},
        ],
        reminders=["2026-11-30 07:00 — call mom"],
    )
    memory, schedules, reminders, counts = merge_sync_data(
        local_memory, local_schedules, incoming
    )
    assert memory["my colour"] == "red"  # incoming (newer) wins
    assert memory["my pet"] == "dog"  # local-only key kept
    assert memory["my city"] == "Delhi"
    assert len(schedules) == 2  # duplicate 07:00 study not added twice
    assert any(entry["task"] == "read" for entry in schedules)
    assert reminders == ["2026-11-30 07:00 — call mom"]
    assert counts["memory"] == 2
    assert counts["schedules"] == 1


def test_merge_rejects_wrong_app() -> None:
    memory, schedules, reminders, counts = merge_sync_data(
        {"a": "b"}, [], {"app": "something-else", "memory": {}}
    )
    assert memory == {"a": "b"}
    assert schedules == []
    assert reminders == []
    assert counts == {"memory": 0, "schedules": 0, "reminders": 0}


def test_export_import_round_trip(tmp_path) -> None:
    memory_path = tmp_path / "memory.json"
    schedules_path = tmp_path / "schedules.json"
    memory_path.write_text(
        json.dumps({"my colour": "blue"}), encoding="utf-8"
    )
    schedules_path.write_text(
        json.dumps([{"time": "07:00", "task": "study", "last_fired": ""}]),
        encoding="utf-8",
    )
    out_path = str(tmp_path / DEFAULT_SYNC_FILE)
    assert export_sync_file(str(tmp_path), str(memory_path), str(schedules_path), None, out_path) == out_path
    assert os.path.exists(out_path)

    # Import on a "second device" with different local data.
    memory2 = tmp_path / "memory2.json"
    schedules2 = tmp_path / "schedules2.json"
    memory2.write_text(json.dumps({"my pet": "dog"}), encoding="utf-8")
    schedules2.write_text(json.dumps([]), encoding="utf-8")
    counts = import_sync_file(str(memory2), str(schedules2), None, out_path)
    assert counts is not None
    assert counts["memory"] == 1
    assert counts["schedules"] == 1
    merged = json.loads(memory2.read_text(encoding="utf-8"))
    assert merged["my colour"] == "blue"
    assert merged["my pet"] == "dog"


def test_import_rejects_broken_file(tmp_path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    memory_path = tmp_path / "memory.json"
    schedules_path = tmp_path / "schedules.json"
    assert import_sync_file(str(memory_path), str(schedules_path), None, str(bad)) is None
    assert import_sync_file(str(memory_path), str(schedules_path), None, str(tmp_path / "missing.json")) is None

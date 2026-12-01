"""Tests for alarm parsing, timetable and Hindi time/date (v3.2.0).

Run:  python -m pytest tests/android/test_timetable.py -q
"""

import datetime
import json

from peter.features import (
    classes_today,
    format_classes,
    format_date_hindi,
    format_time_hindi,
    load_timetable,
    parse_alarm_time,
    seconds_until_alarm,
)


def test_parse_alarm_time_am_pm() -> None:
    assert parse_alarm_time("set alarm 7 am") == (7, 0)
    assert parse_alarm_time("alarm 7:30 pm") == (19, 30)
    assert parse_alarm_time("set an alarm for 12 am") == (0, 0)
    assert parse_alarm_time("set an alarm for 12 pm") == (12, 0)
    assert parse_alarm_time("alarm 19:00") == (19, 0)


def test_parse_alarm_time_baje_and_bare_hour() -> None:
    assert parse_alarm_time("subah 7 baje ka alarm lagao") == (7, 0)
    assert parse_alarm_time("alarm 9 baje") == (9, 0)
    assert parse_alarm_time("alarm 25:00") is None
    assert parse_alarm_time("what is the time") is None


def test_seconds_until_alarm_next_occurrence() -> None:
    now = datetime.datetime(2026, 11, 29, 18, 0)
    assert seconds_until_alarm(19, 0, now) == 3600
    # 7 am already passed today -> tomorrow (13 hours away).
    assert seconds_until_alarm(7, 0, now) == 13 * 3600
    assert seconds_until_alarm(18, 0, now) == 24 * 3600


def test_classes_today_sorted_and_filtered() -> None:
    timetable = {
        "monday": [
            {"time": "11:00", "subject": "Python"},
            {"time": "09:00", "subject": "DBMS"},
            {"subject": "no time, dropped"},
            {"time": "10:00", "subject": ""},
        ],
        "tuesday": [{"time": "09:00", "subject": "Maths"}],
    }
    classes = classes_today(timetable, "monday")
    assert [entry["subject"] for entry in classes] == ["DBMS", "Python"]
    assert classes_today(timetable, "tuesday")[0]["subject"] == "Maths"
    assert classes_today(timetable, "sunday") == []
    assert classes_today({}, "monday") == []


def test_load_timetable_missing_file(tmp_path) -> None:
    assert load_timetable(str(tmp_path / "missing.json")) == {}
    path = tmp_path / "timetable.json"
    path.write_text(
        json.dumps({"monday": [{"time": "09:00", "subject": "DBMS"}]}),
        encoding="utf-8",
    )
    assert load_timetable(str(path))["monday"][0]["subject"] == "DBMS"


def test_format_classes() -> None:
    classes = [
        {"time": "09:00", "subject": "DBMS"},
        {"time": "10:00", "subject": "Python"},
    ]
    assert format_classes(classes, "en") == "Today's classes: 09:00 DBMS, 10:00 Python."
    assert format_classes(classes, "hi") == "आज की क्लासें: 09:00 DBMS, 10:00 Python।"


def test_format_time_and_date_hindi() -> None:
    moment = datetime.datetime(2026, 11, 29, 17, 21)  # a Sunday
    assert format_time_hindi(moment) == "शाम 5:21"
    assert format_date_hindi(moment) == "रविवार, 29 नवंबर 2026"
    assert format_time_hindi(datetime.datetime(2026, 11, 29, 8, 5)) == "सुबह 8:05"

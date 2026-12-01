"""Calendar / contacts / email / Drive integration tests (Phase 5, 1D.3).

Every integration is gated by its opt-in; the Google providers
are honestly unavailable; the local calendar and local Drive
folder work. No real credentials or network are involved.
"""

import datetime

import pytest

from peter.android.integrations import (
    GoogleCalendarProvider,
    GoogleDriveProvider,
    IntegrationNotEnabled,
    LocalCalendar,
    LocalDrive,
    calendar_add,
    calendar_events,
    calendar_upcoming,
    drive_list,
    drive_read,
    find_contact_gated,
    gmail_status,
)
from peter.android.optins import OptInStore


def _optins(tmp_path, **enabled):
    store = OptInStore(str(tmp_path / "android_optins.json"))
    for name, value in enabled.items():
        store.set_integration(name, value)
    return store


# --- local calendar -----------------------------------------------------------

def test_local_calendar_add_list_upcoming(tmp_path) -> None:
    calendar = LocalCalendar(str(tmp_path / "calendar.json"))
    calendar.add_event("Dentist", "2026-12-10", "09:00")
    calendar.add_event("Call mom", "2026-12-10")
    events = calendar.list_events("2026-12-10")
    assert [e["title"] for e in events] == ["Call mom", "Dentist"]
    upcoming = calendar.upcoming(
        days=7, today=datetime.date(2026, 12, 9))
    assert len(upcoming) == 2
    assert calendar.upcoming(days=7, today=datetime.date(2026, 12, 20)) == []


def test_local_calendar_rejects_bad_date_and_time(tmp_path) -> None:
    calendar = LocalCalendar(str(tmp_path / "calendar.json"))
    with pytest.raises(ValueError):
        calendar.add_event("X", "10-12-2026")
    with pytest.raises(ValueError):
        calendar.add_event("X", "2026-12-10", "9am")
    with pytest.raises(ValueError):
        calendar.add_event("", "2026-12-10")


def test_calendar_gated_by_optin(tmp_path) -> None:
    calendar = LocalCalendar(str(tmp_path / "calendar.json"))
    off = _optins(tmp_path)
    with pytest.raises(IntegrationNotEnabled):
        calendar_events(optins=off, calendar=calendar)
    with pytest.raises(IntegrationNotEnabled):
        calendar_upcoming(optins=off, calendar=calendar)
    with pytest.raises(IntegrationNotEnabled):
        calendar_add("X", "2026-12-10", optins=off, calendar=calendar)
    on = _optins(tmp_path, calendar=True)
    assert calendar_add("X", "2026-12-10", optins=on, calendar=calendar)[
        "title"] == "X"
    assert len(calendar_events(optins=on, calendar=calendar)) == 1


def test_google_calendar_honestly_unavailable(tmp_path) -> None:
    provider = GoogleCalendarProvider()
    available, reason = provider.available(_optins(tmp_path))
    assert available is False
    assert "not enabled" in reason
    available, reason = provider.available(
        _optins(tmp_path, google_calendar=True))
    assert available is False
    assert "credentials" in reason


# --- contacts (gated) -----------------------------------------------------------

def test_contacts_gated_by_optin(tmp_path) -> None:
    contacts_path = tmp_path / "contacts.json"
    contacts_path.write_text(
        '[{"name": "Alex", "number": "+911234567890"}]',
        encoding="utf-8")
    with pytest.raises(IntegrationNotEnabled):
        find_contact_gated(
            "Alex", optins=_optins(tmp_path),
            contacts_path=str(contacts_path))
    found = find_contact_gated(
        "Alex", optins=_optins(tmp_path, contacts=True),
        contacts_path=str(contacts_path))
    assert found is not None and found["number"] == "+911234567890"
    assert find_contact_gated(
        "Nobody", optins=_optins(tmp_path, contacts=True),
        contacts_path=str(contacts_path)) is None


# --- email (gated, no credentials) ----------------------------------------------

def test_email_gated_and_missing_creds(tmp_path) -> None:
    with pytest.raises(IntegrationNotEnabled):
        gmail_status(optins=_optins(tmp_path), project_root=str(tmp_path))
    result = gmail_status(
        optins=_optins(tmp_path, email=True), project_root=str(tmp_path))
    assert result["ok"] is False
    assert "credentials" in result["reason"]


def test_email_reads_unread_via_fake_imap(tmp_path):
    class _FakeIMAP:
        def __init__(self, *args, **kwargs):
            pass

        def login(self, *args):
            return "OK", [b"ok"]

        def select(self, *args):
            return "OK", [b"2"]

        def search(self, *args):
            return "OK", [b"1 2"]

        def fetch(self, _num, _query):
            return "OK", [(b"1", (
                b"From: Alex <alex@example.com>\r\n"
                b"Subject: hello\r\n"
                b"Date: Mon, 1 Dec 2026 10:00:00 +0000\r\n\r\n"))]

        def logout(self):
            return "OK", [b"bye"]

        def close(self):
            return "OK", [b"closed"]

    creds_path = tmp_path / "gmail_creds.json"
    creds_path.write_text(
        '{"email": "alex@example.com", "app_password": "xxxx"}',
        encoding="utf-8")
    result = gmail_status(
        optins=_optins(tmp_path, email=True),
        project_root=str(tmp_path),
        imap_factory=lambda *a, **k: _FakeIMAP(),
    )
    assert result["ok"] is True
    assert result["unread"] == 2
    assert result["latest"][0]["subject"] == "hello"


# --- drive (local folder, gated) -------------------------------------------------

def test_drive_list_and_read_gated(tmp_path, monkeypatch) -> None:
    root = tmp_path / "peter-files"
    root.mkdir()
    monkeypatch.setenv("PETER_FILES_DIR", str(root))
    (root / "notes.txt").write_text("hello drive", encoding="utf-8")
    (root / "sub").mkdir()
    with pytest.raises(IntegrationNotEnabled):
        drive_list(optins=_optins(tmp_path), drive=LocalDrive())
    on = _optins(tmp_path, drive=True)
    files = drive_list(optins=on, drive=LocalDrive())
    assert [f["name"] for f in files] == ["notes.txt", "sub"]
    assert drive_read("notes.txt", optins=on,
                      drive=LocalDrive()) == "hello drive"


def test_drive_refuses_paths_outside_the_folder(tmp_path, monkeypatch) -> None:
    root = tmp_path / "peter-files"
    root.mkdir()
    monkeypatch.setenv("PETER_FILES_DIR", str(root))
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    on = _optins(tmp_path, drive=True)
    with pytest.raises((ValueError, PermissionError)):
        drive_read("../secret.txt", optins=on, drive=LocalDrive())


def test_google_drive_honestly_unavailable(tmp_path) -> None:
    provider = GoogleDriveProvider()
    available, reason = provider.available(_optins(tmp_path))
    assert available is False
    assert "not enabled" in reason
    available, reason = provider.available(
        _optins(tmp_path, google_drive=True))
    assert available is False
    assert "credentials" in reason

"""Real Google Calendar / Drive providers (P5 items 108-109).

OAuth2 is stdlib-only (no google-api-python-client / google-auth
in the venv): every Google endpoint is reached through an injected
``http_request`` / ``urlopen`` fake. No live network, no real
credentials, no real Google account is ever involved.
"""

import datetime
import json
import os
import stat
import threading
import time
import urllib.parse
import urllib.request

import pytest

from peter.android.integrations import (
    CALENDAR_SCOPES,
    GoogleApiError,
    GoogleCalendarProvider,
    GoogleDriveProvider,
    GoogleOAuth,
    IntegrationNotConfigured,
    IntegrationNotEnabled,
    google_calendar_upcoming,
    google_drive_create,
    google_drive_list,
    google_setup_status,
    receive_authorization_code,
    _start_code_receiver,
    _stop_code_receiver,
)
from peter.android.optins import OptInStore


# --- fakes --------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeUrlopen:
    """Stands in for urllib.request.urlopen; replays payloads."""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append((request, timeout))
        if not self.payloads:
            raise AssertionError("fake urlopen ran out of payloads")
        payload = self.payloads.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return _FakeResponse(payload)


class _RecordingHttp:
    """Stands in for the provider http_request callable."""

    def __init__(self, payload=None, fail_first=None):
        self.payload = payload if payload is not None else {}
        self.fail_first = fail_first
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append(
            {"method": method, "url": url, "headers": dict(headers),
             "body": body})
        if self.fail_first is not None and len(self.calls) == 1:
            raise self.fail_first
        return self.payload


# --- fixtures -----------------------------------------------------------------

def _optins(tmp_path, **enabled):
    store = OptInStore(str(tmp_path / "android_optins.json"))
    for name, value in enabled.items():
        store.set_integration(name, value)
    return store


def _write_client(tmp_path, fmt="installed"):
    secrets = {"client_id": "fake-client-id.apps.googleusercontent.com",
               "client_secret": "fake-client-secret"}
    if fmt == "flat":
        data = secrets
    else:
        data = {fmt: dict(secrets, auth_uri="https://example.invalid",
                           token_uri="https://example.invalid")}
    path = tmp_path / "google_client.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _write_token(tmp_path, expires_in=3600, access="fake-access"):
    token = {"access_token": access,
             "refresh_token": "fake-refresh",
             "expires_at": time.time() + expires_in,
             "scope": " ".join(CALENDAR_SCOPES),
             "token_type": "Bearer"}
    path = tmp_path / "google_token.json"
    path.write_text(json.dumps(token), encoding="utf-8")
    return str(path), token


def _calendar(tmp_path, http=None, urlopen=None):
    return GoogleCalendarProvider(
        client_path=str(tmp_path / "google_client.json"),
        token_path=str(tmp_path / "google_token.json"),
        http_request=http, urlopen=urlopen)


def _drive(tmp_path, http=None, urlopen=None):
    return GoogleDriveProvider(
        client_path=str(tmp_path / "google_client.json"),
        token_path=str(tmp_path / "google_token.json"),
        http_request=http, urlopen=urlopen)


# --- available() states ---------------------------------------------------------

def test_calendar_available_states(tmp_path) -> None:
    provider = _calendar(tmp_path)
    available, reason = provider.available(_optins(tmp_path))
    assert available is False
    assert "not enabled" in reason
    on = _optins(tmp_path, google_calendar=True)
    available, reason = provider.available(on)
    assert available is False
    assert "credentials" in reason
    _write_client(tmp_path)
    available, reason = provider.available(on)
    assert available is False
    assert "credentials" in reason  # client file, but no sign-in yet
    _write_token(tmp_path)
    available, reason = provider.available(on)
    assert available is True
    assert "configured" in reason


def test_drive_available_states(tmp_path) -> None:
    provider = _drive(tmp_path)
    on = _optins(tmp_path, google_drive=True)
    assert provider.available(_optins(tmp_path))[0] is False
    assert provider.available(on)[0] is False
    _write_client(tmp_path)
    _write_token(tmp_path)
    assert provider.available(on) == (True, "Google Drive is configured.")


# --- client secrets -------------------------------------------------------------

def test_load_client_secrets_formats(tmp_path) -> None:
    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "nope.json"))
    assert oauth.load_client_secrets() is None
    for fmt in ("installed", "web", "flat"):
        path = _write_client(tmp_path, fmt)
        oauth = GoogleOAuth(CALENDAR_SCOPES, client_path=path)
        secrets = oauth.load_client_secrets()
        assert secrets["client_id"].endswith("googleusercontent.com")
        assert secrets["client_secret"] == "fake-client-secret"
    broken = tmp_path / "broken.json"
    broken.write_text('{"installed": {"client_id": ""}}', encoding="utf-8")
    assert GoogleOAuth(CALENDAR_SCOPES,
                       client_path=str(broken)).load_client_secrets() is None


def test_authorization_url(tmp_path) -> None:
    _write_client(tmp_path)
    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "google_client.json"))
    url, state = oauth.authorization_url("http://127.0.0.1:1234/")
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert query["client_id"] == ["fake-client-id.apps.googleusercontent.com"]
    assert query["response_type"] == ["code"]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert query["redirect_uri"] == ["http://127.0.0.1:1234/"]
    assert query["scope"] == [" ".join(CALENDAR_SCOPES)]
    assert query["state"] == [state] and len(state) >= 16


def test_authorization_url_without_client_raises(tmp_path) -> None:
    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "google_client.json"))
    with pytest.raises(IntegrationNotConfigured):
        oauth.authorization_url("http://127.0.0.1:1234/")


# --- token exchange / refresh -----------------------------------------------------

def test_exchange_code_stores_token_mode_0600(tmp_path) -> None:
    _write_client(tmp_path)
    fake = _FakeUrlopen([{"access_token": "new-access",
                          "refresh_token": "new-refresh",
                          "expires_in": 3600, "token_type": "Bearer"}])
    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "google_client.json"),
                        token_path=str(tmp_path / "google_token.json"),
                        urlopen=fake)
    token = oauth.exchange_code("auth-code-123",
                                "http://127.0.0.1:1234/")
    assert token["access_token"] == "new-access"
    assert token["refresh_token"] == "new-refresh"
    assert token["expires_at"] > time.time() + 3500
    request, timeout = fake.requests[0]
    assert timeout == 15
    body = request.data.decode("utf-8")
    assert "grant_type=authorization_code" in body
    assert "code=auth-code-123" in body
    assert "fake-client-secret" in body  # sent to Google, never logged
    saved = json.loads((tmp_path / "google_token.json").read_text())
    assert saved["refresh_token"] == "new-refresh"
    mode = stat.S_IMODE(os.stat(tmp_path / "google_token.json").st_mode)
    assert mode == 0o600


def test_exchange_code_keeps_previous_refresh_token(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    fake = _FakeUrlopen([{"access_token": "rotated-access",
                          "expires_in": 3600}])
    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "google_client.json"),
                        token_path=str(tmp_path / "google_token.json"),
                        urlopen=fake)
    token = oauth.exchange_code("code", "http://127.0.0.1:1/")
    assert token["refresh_token"] == "fake-refresh"


def test_access_token_returns_stored_when_fresh(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)

    def _boom(*args, **kwargs):
        raise AssertionError("no network call should happen")

    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "google_client.json"),
                        token_path=str(tmp_path / "google_token.json"),
                        urlopen=_boom)
    assert oauth.access_token() == "fake-access"


def test_access_token_refreshes_when_expired(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path, expires_in=-10)
    fake = _FakeUrlopen([{"access_token": "refreshed-access",
                          "expires_in": 3600}])
    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "google_client.json"),
                        token_path=str(tmp_path / "google_token.json"),
                        urlopen=fake)
    assert oauth.access_token() == "refreshed-access"
    body = fake.requests[0][0].data.decode("utf-8")
    assert "grant_type=refresh_token" in body
    assert "refresh_token=fake-refresh" in body
    saved = json.loads((tmp_path / "google_token.json").read_text())
    assert saved["access_token"] == "refreshed-access"
    assert saved["refresh_token"] == "fake-refresh"  # preserved


def test_access_token_none_without_oauth(tmp_path) -> None:
    oauth = GoogleOAuth(CALENDAR_SCOPES,
                        client_path=str(tmp_path / "google_client.json"),
                        token_path=str(tmp_path / "google_token.json"))
    assert oauth.access_token() is None


# --- localhost redirect receiver --------------------------------------------------

def test_localhost_receiver_captures_code() -> None:
    server = _start_code_receiver()
    try:
        assert server.redirect_uri.startswith("http://127.0.0.1:")
        url = server.redirect_uri + "?code=auth-code-xyz&state=state-1"
        thread = threading.Thread(
            target=lambda: urllib.request.urlopen(url, timeout=5).read(),
            daemon=True)
        thread.start()
        assert server.got_code.wait(timeout=5)
        thread.join(timeout=5)
        assert server.received["code"] == "auth-code-xyz"
        assert server.received["state"] == "state-1"
        assert server.received["redirect_uri"] == server.redirect_uri
    finally:
        _stop_code_receiver(server)


def test_receive_authorization_code_times_out() -> None:
    assert receive_authorization_code(timeout=0.2) is None


# --- Calendar API -----------------------------------------------------------------

def test_calendar_list_upcoming_calls_api(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    http = _RecordingHttp({
        "items": [
            {"id": "e1", "summary": "Dentist",
             "start": {"dateTime": "2026-12-10T09:00:00+05:30"},
             "end": {"dateTime": "2026-12-10T10:00:00+05:30"},
             "location": "Clinic", "description": "checkup"},
            {"id": "e2", "summary": "Holiday",
             "start": {"date": "2026-12-11"},
             "end": {"date": "2026-12-12"}},
        ]})
    on = _optins(tmp_path, google_calendar=True)
    now = datetime.datetime(2026, 12, 9, 0, 0,
                            tzinfo=datetime.timezone.utc)
    events = _calendar(tmp_path, http=http).list_upcoming(
        days=7, max_results=5, optins=on, now=now)
    assert len(http.calls) == 1
    call = http.calls[0]
    assert call["method"] == "GET"
    assert call["url"].startswith(
        "https://www.googleapis.com/calendar/v3/calendars/primary/events?")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(call["url"]).query)
    assert query["timeMin"] == ["2026-12-09T00:00:00+00:00"]
    assert query["timeMax"] == ["2026-12-16T00:00:00+00:00"]
    assert query["singleEvents"] == ["true"]
    assert query["orderBy"] == ["startTime"]
    assert query["maxResults"] == ["5"]
    assert call["headers"]["Authorization"] == "Bearer fake-access"
    assert [e["title"] for e in events] == ["Dentist", "Holiday"]
    assert events[0]["start"] == "2026-12-10T09:00:00+05:30"
    assert events[0]["location"] == "Clinic"
    assert events[1]["start"] == "2026-12-11"  # all-day event
    assert events[1]["end"] == "2026-12-12"


def test_calendar_requires_optin_and_oauth(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    provider = _calendar(tmp_path, http=_RecordingHttp({"items": []}))
    with pytest.raises(IntegrationNotEnabled):
        provider.list_upcoming(optins=_optins(tmp_path))
    no_token = GoogleCalendarProvider(
        client_path=str(tmp_path / "google_client.json"),
        token_path=str(tmp_path / "no-token.json"),
        http_request=_RecordingHttp({"items": []}))
    with pytest.raises(IntegrationNotConfigured):
        no_token.list_upcoming(
            optins=_optins(tmp_path, google_calendar=True))


def test_calendar_api_error_propagates(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    http = _RecordingHttp(
        fail_first=GoogleApiError("Google API request failed (500)", status=500))
    with pytest.raises(GoogleApiError):
        _calendar(tmp_path, http=http).list_upcoming(
            optins=_optins(tmp_path, google_calendar=True))


def test_calendar_401_refreshes_once_and_retries(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path, expires_in=3600)
    fake_urlopen = _FakeUrlopen([
        {"access_token": "fresh-after-401", "expires_in": 3600},
        {"access_token": "fresh-after-401", "expires_in": 3600},
    ])
    http = _RecordingHttp(
        {"items": []},
        fail_first=GoogleApiError("unauthorized", status=401))
    events = _calendar(tmp_path, http=http,
                       urlopen=fake_urlopen).list_upcoming(
        optins=_optins(tmp_path, google_calendar=True))
    assert events == []
    assert len(http.calls) == 2
    assert http.calls[0]["headers"]["Authorization"] == "Bearer fake-access"
    assert http.calls[1]["headers"]["Authorization"] == (
        "Bearer fresh-after-401")


# --- Drive API --------------------------------------------------------------------

def test_drive_list_files_calls_api(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    http = _RecordingHttp({
        "files": [
            {"id": "f1", "name": "notes.txt", "mimeType": "text/plain",
             "size": "42", "modifiedTime": "2026-12-01T10:00:00Z"},
            {"id": "f2", "name": "photos", "mimeType":
             "application/vnd.google-apps.folder"},
        ]})
    files = _drive(tmp_path, http=http).list_files(
        page_size=5, optins=_optins(tmp_path, google_drive=True))
    assert len(http.calls) == 1
    call = http.calls[0]
    assert call["method"] == "GET"
    assert call["url"].startswith("https://www.googleapis.com/drive/v3/files?")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(call["url"]).query)
    assert query["pageSize"] == ["5"]
    assert "trashed = false" in query["q"][0]
    assert "files(id,name,mimeType,size,modifiedTime)" in query["fields"][0]
    assert [f["name"] for f in files] == ["notes.txt", "photos"]
    assert files[0]["size"] == "42"
    assert files[1]["size"] is None


def test_drive_list_files_with_query(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    http = _RecordingHttp({"files": []})
    _drive(tmp_path, http=http).list_files(
        query="name contains 'notes'",
        optins=_optins(tmp_path, google_drive=True))
    query = urllib.parse.parse_qs(
        urllib.parse.urlparse(http.calls[0]["url"]).query)
    assert "name contains 'notes'" in query["q"][0]


def test_drive_create_file_multipart_upload(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    http = _RecordingHttp({
        "id": "new-file-id", "name": "hello.txt",
        "mimeType": "text/plain", "size": "11",
        "modifiedTime": "2026-12-01T11:00:00Z"})
    result = _drive(tmp_path, http=http).create_file(
        "hello.txt", "hello world",
        optins=_optins(tmp_path, google_drive=True))
    assert len(http.calls) == 1
    call = http.calls[0]
    assert call["method"] == "POST"
    assert call["url"].startswith(
        "https://www.googleapis.com/upload/drive/v3/files?")
    assert "uploadType=multipart" in call["url"]
    assert call["headers"]["Content-Type"].startswith(
        "multipart/related; boundary=peter-drive-")
    assert call["headers"]["Authorization"] == "Bearer fake-access"
    body = call["body"].decode("utf-8")
    assert '"name": "hello.txt"' in body
    assert "hello world" in body
    assert result == {"id": "new-file-id", "name": "hello.txt",
                      "mimeType": "text/plain", "size": "11",
                      "modifiedTime": "2026-12-01T11:00:00Z"}


def test_drive_create_file_rejects_empty_name(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    with pytest.raises(ValueError):
        _drive(tmp_path, http=_RecordingHttp({})).create_file(
            "  ", "x", optins=_optins(tmp_path, google_drive=True))


def test_drive_requires_optin(tmp_path) -> None:
    with pytest.raises(IntegrationNotEnabled):
        _drive(tmp_path, http=_RecordingHttp({"files": []})).list_files(
            optins=_optins(tmp_path))


# --- gated helpers + setup status ---------------------------------------------------

def test_google_setup_status_steps(tmp_path) -> None:
    status = google_setup_status(
        "google_calendar", optins=_optins(tmp_path),
        provider=_calendar(tmp_path))
    assert status["available"] is False
    assert "opt in" in status["next_step"]
    _optins(tmp_path, google_calendar=True)
    on = _optins(tmp_path, google_calendar=True)
    status = google_setup_status("google_calendar", optins=on,
                                 provider=_calendar(tmp_path))
    assert "OAuth client" in status["next_step"]
    _write_client(tmp_path)
    status = google_setup_status("google_calendar", optins=on,
                                 provider=_calendar(tmp_path))
    assert "sign-in" in status["next_step"]
    _write_token(tmp_path)
    status = google_setup_status("google_calendar", optins=on,
                                 provider=_calendar(tmp_path))
    assert status == {"opted_in": True, "client_configured": True,
                      "token_configured": True, "available": True,
                      "next_step": "ready — nothing left to set up."}
    with pytest.raises(ValueError):
        google_setup_status("nope", optins=on)


def test_gated_helpers_require_optin(tmp_path) -> None:
    with pytest.raises(IntegrationNotEnabled):
        google_calendar_upcoming(optins=_optins(tmp_path))
    with pytest.raises(IntegrationNotEnabled):
        google_drive_list(optins=_optins(tmp_path))
    with pytest.raises(IntegrationNotEnabled):
        google_drive_create("a.txt", "x", optins=_optins(tmp_path))


def test_gated_helpers_use_real_api_shape(tmp_path) -> None:
    _write_client(tmp_path)
    _write_token(tmp_path)
    on_cal = _optins(tmp_path, google_calendar=True)
    on_drive = _optins(tmp_path, google_drive=True)
    http_cal = _RecordingHttp({"items": [{"id": "e1", "summary": "Call",
                                          "start": {"date": "2026-12-10"},
                                          "end": {"date": "2026-12-10"}}]})
    events = google_calendar_upcoming(
        optins=on_cal, provider=_calendar(tmp_path, http=http_cal),
        now=datetime.datetime(2026, 12, 9, tzinfo=datetime.timezone.utc))
    assert [e["title"] for e in events] == ["Call"]
    http_drive = _RecordingHttp({"files": [{"id": "f1", "name": "a.txt"}]})
    files = google_drive_list(
        optins=on_drive, provider=_drive(tmp_path, http=http_drive))
    assert [f["name"] for f in files] == ["a.txt"]
    created = google_drive_create(
        "b.txt", "bee", optins=on_drive,
        provider=_drive(tmp_path, http=_RecordingHttp({"id": "b1"})))
    assert created["id"] == "b1"

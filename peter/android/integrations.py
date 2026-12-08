"""Calendar / contacts / email / Drive integrations (Phase 5, 1D.3).

Each integration sits behind its own explicit opt-in (see
:mod:`peter.android.optins`) AND its own credentials — never
silently, never with shared or hardcoded credentials:

- **Calendar** — a local calendar (profile-local JSON, add/list/
  upcoming) works now; Google Calendar is a real provider over
  the Calendar API, behind the ``google_calendar`` opt-in AND the
  user's own OAuth credentials (see :class:`GoogleOAuth`).
  ``available()`` is False until the user completes OAuth with
  their own Google account — no shared key, no fake success.
- **Contacts** — the existing local contacts store, behind the
  ``contacts`` opt-in. No contact is ever read or spoken without it.
- **Email** — the existing Gmail IMAP client, behind the ``email``
  opt-in and the user's own app password (``gmail_creds.json`` or
  env, as before). No credentials are stored or created here.
- **Drive** — the local ``~/peter-files/`` folder (sandbox-guarded)
  works now; Google Drive is a real provider over the Drive API,
  behind the ``google_drive`` opt-in AND the user's own OAuth
  credentials. ``available()`` is False until OAuth is complete.

Google OAuth2 here is stdlib-only (``urllib`` + a localhost
redirect receiver + ``webbrowser``): the venv has no
``google-api-python-client`` / ``google-auth-oauthlib`` /
``google-auth`` installed, so no Google client library is used.
The user creates their own OAuth client in Google Cloud Console
and drops the downloaded ``google_client.json`` into their
profile folder; tokens land in ``google_token_<service>.json`` in the same
folder (mode 0600, never in the repo) — one token file per service,
because a refresh token carries exactly the scopes its own sign-in
granted and must never be shared across services (see
:func:`default_google_token_path`). Every Google API call has
a 15 s timeout, matching the Gmail discipline.
"""

from __future__ import annotations

import base64
import datetime
import email.message
import http.client
import http.server
import json
import logging
import os
import secrets
import socketserver
import threading
import time
import urllib.error
import urllib.parse
from typing import Any, cast
import urllib.request
import webbrowser

log = logging.getLogger(__name__)

from .. import contacts as _contacts
from ..errors import PeterError
from .. import gmail as _gmail
from ..features import load_json_file, save_json_file
from ..injection import contains_instruction
from ..profiles import profile_dir
from ..sandbox import guard_read, peter_files_dir
from .optins import OptInStore

CALENDAR_FILE = "calendar.json"


class IntegrationNotEnabled(ValueError):
    """The user has not opted in to this integration."""


class IntegrationNotConfigured(ValueError):
    """Opted in, but credentials / setup are still missing."""


def _require_optin(optins: OptInStore | None, name: str) -> None:
    store = optins or OptInStore()
    if not store.integration_enabled(name):
        raise IntegrationNotEnabled(
            f"{name} is not enabled — opt in first "
            f"(`python main.py phone optin {name} on`), then try again."
        )


# -- Google OAuth2 (stdlib-only) ---------------------------------------------

#: The user's own OAuth client credentials, downloaded from Google
#: Cloud Console (APIs & Services > Credentials > OAuth client ID,
#: application type "Desktop app") and placed in the profile
#: folder. Never in the repo, never shared, never logged.
GOOGLE_CLIENT_FILE = "google_client.json"
#: Stored OAuth tokens (access + refresh + expiry), profile-local,
#: mode 0600 via :func:`save_json_file`. One file per service — a
#: refresh token carries exactly the scopes its own sign-in
#: granted, so sharing one file across Calendar / Drive / Gmail
#: would hand each service a token scoped for another (a Calendar
#: call with a Drive-scoped token fails with 403). The plain
#: ``google_token.json`` name is kept only as the legacy default
#: when no service is given (see :func:`default_google_token_path`).
GOOGLE_TOKEN_FILE = "google_token.json"
GOOGLE_TOKEN_FILES = {
    "calendar": "google_token_calendar.json",
    "drive": "google_token_drive.json",
    "gmail": "google_token_gmail.json",
}

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1"

#: Same 15 s timeout discipline as Gmail (``peter/gmail.py``).
GOOGLE_HTTP_TIMEOUT_S = 15
#: Refresh the access token this many seconds before it expires.
TOKEN_REFRESH_LEEWAY_S = 60
#: Default access-token lifetime when Google answers without a
#: usable ``expires_in`` (see :func:`_token_expires_at`).
TOKEN_DEFAULT_LIFETIME_S = 3600
#: Longest wait a 429 message ever asks the user for (Retry-After
#: is honoured, never retried automatically — see
#: :class:`_GoogleApiClient`).
RATE_LIMIT_WAIT_CAP_S = 60

#: Read-only Calendar scope — the provider lists events, never
#: writes them, so it asks for nothing more.
CALENDAR_SCOPES = ("https://www.googleapis.com/auth/calendar.readonly",)
#: Drive scopes: list/search metadata, plus create files of its
#: own (``drive.file``). No full-drive access is requested.
DRIVE_SCOPES = (
    "https://www.googleapis.com/auth/drive.metadata.readonly",
    "https://www.googleapis.com/auth/drive.file",
)
#: Gmail scopes: read message metadata (headers) only, plus send.
#: ``gmail.metadata`` — not ``gmail.readonly`` — because Peter
#: never reads bodies, only sender / subject / date (the same
#: header-only rule as the IMAP path in :mod:`peter.gmail`).
#: ``gmail.send`` covers the confirmed send; nothing else.
GMAIL_SCOPES = (
    "https://www.googleapis.com/auth/gmail.metadata",
    "https://www.googleapis.com/auth/gmail.send",
)

#: Minimum OAuth scopes per service (least privilege). Each
#: provider requests exactly its own entry — never another
#: service's scopes, never a broader one:
#:
#: - ``calendar`` — ``calendar.readonly``: list events. The
#:   provider never writes, so no write scope is requested.
#: - ``drive`` — ``drive.metadata.readonly`` + ``drive.file``:
#:   listing every file's metadata needs the readonly scope
#:   (``drive.file`` alone only sees files the app created);
#:   creating files needs ``drive.file``. No full-drive scope
#:   (``https://www.googleapis.com/auth/drive``) is requested.
#: - ``gmail`` — ``gmail.metadata`` + ``gmail.send``: headers
#:   only (never bodies — ``gmail.readonly`` would allow them)
#:   plus sending. No full-mailbox scope is requested.
#:
#: The scope tuples above are derived from this table; the test
#: suite pins them so a scope can only be widened deliberately.
GOOGLE_SCOPES = {
    "calendar": CALENDAR_SCOPES,
    "drive": DRIVE_SCOPES,
    "gmail": GMAIL_SCOPES,
}


class GoogleApiError(PeterError):
    """A Google API / OAuth endpoint answered with an error.

    Joins the typed error contract (:mod:`peter.errors`); the
    ``status`` attribute and every existing ``except GoogleApiError``
    are unchanged. ``error`` is Google's machine-readable error
    code from the response body (``"invalid_grant"``,
    ``"invalid_client"``, …) or None when the endpoint gave none —
    callers use it to tell a revoked grant (re-auth needed) from a
    transient failure (keep the stored token).
    """

    def __init__(self, message: str, status: int | None = None,
                 error: str | None = None):
        super().__init__(message)
        self.status = status
        self.error = error


def default_google_client_path() -> str:
    return os.path.join(profile_dir(), GOOGLE_CLIENT_FILE)


def default_google_token_path(service: str | None = None) -> str:
    """Profile-local token path for ``service``.

    One file per service (``google_token_calendar.json`` …) so a
    refresh token — which carries exactly the scopes its own
    sign-in granted — is never reused by another service. With no
    service the legacy shared ``google_token.json`` is returned
    (kept for direct :class:`GoogleOAuth` use only; every provider
    passes its own service).
    """
    filename = GOOGLE_TOKEN_FILES.get(service) if service else None
    return os.path.join(profile_dir(), filename or GOOGLE_TOKEN_FILE)


def _token_expires_at(data: dict) -> float:
    """``expires_at`` for a token-endpoint answer.

    Google answers ``expires_in`` in seconds; a missing or
    non-numeric value falls back to :data:`TOKEN_DEFAULT_LIFETIME_S`
    instead of crashing the exchange / refresh — the stored token
    is then simply refreshed a little early on next use.
    """
    try:
        lifetime = float(data.get("expires_in", TOKEN_DEFAULT_LIFETIME_S))
    except (TypeError, ValueError):
        lifetime = float(TOKEN_DEFAULT_LIFETIME_S)
    if lifetime <= 0:
        lifetime = float(TOKEN_DEFAULT_LIFETIME_S)
    return time.time() + lifetime


def _is_invalid_grant(exc: GoogleApiError) -> bool:
    """True when Google refused the grant itself (HTTP 400 +
    ``invalid_grant``): the refresh token is dead — revoked by the
    user, expired, or issued for a deleted client — and no retry
    will ever revive it. Anything else (5xx, network, a bad
    ``invalid_client`` setup error) is not an invalid grant.
    """
    if exc.error == "invalid_grant":
        return True
    return exc.status == 400 and "invalid_grant" in str(exc)


def _save_private_json(path: str, data: dict) -> bool:
    """Write ``data`` as JSON, creating the parent dir if needed."""
    parent = os.path.dirname(path)
    if parent:
        try:
            os.makedirs(parent, exist_ok=True)
        except OSError:
            return False
    return save_json_file(path, data)


class GoogleOAuth:
    """OAuth2 authorization-code flow for Google, stdlib-only.

    No Google client library is installed in the venv (no
    ``google-api-python-client`` / ``google-auth-oauthlib`` /
    ``google-auth``), so the flow is implemented directly against
    Google's OAuth2 endpoints with ``urllib``:

    1. The user creates their own OAuth client (Desktop app) in
       Google Cloud Console and saves the downloaded JSON as
       ``google_client.json`` in their profile folder.
    2. :meth:`start_oauth_flow` builds the consent URL, opens it
       in the browser, and listens on a localhost redirect
       (``http://127.0.0.1:<port>/`` — loopback redirects need no
       registration for Desktop-app clients).
    3. The authorization code is exchanged for tokens; the
       refresh token is stored in ``google_token_<service>.json``
       (mode 0600) and the access token is refreshed automatically.
       One token file per service (see
       :func:`default_google_token_path`): a refresh token carries
       exactly the scopes its own sign-in granted.

    Nothing here makes a Google call until the user has completed
    this flow with their own account. ``urlopen`` is injectable
    (tests) — it must behave like ``urllib.request.urlopen``.

    Token lifecycle: :meth:`access_token` returns the stored
    access token while it is fresh and refreshes it (with a 60 s
    leeway) once it expires. When Google answers a refresh with
    ``invalid_grant`` the grant is dead — revoked or expired —
    so the stored token is deleted and :meth:`reauth_required`
    reports True: ``available()`` on the providers then flips
    back to False with a re-sign-in message instead of claiming
    the service is ready. Any other refresh failure (network,
    5xx) keeps the stored token: the grant may still be good and
    the next call retries the refresh.
    """

    def __init__(
        self,
        scopes,
        client_path: str | None = None,
        token_path: str | None = None,
        urlopen=None,
        service: str | None = None,
    ) -> None:
        self.scopes = tuple(scopes)
        self.service = service
        self.client_path = client_path or default_google_client_path()
        self.token_path = (
            token_path or default_google_token_path(service))
        self._urlopen = urlopen or urllib.request.urlopen
        #: True once Google has answered a refresh with
        #: ``invalid_grant`` — the stored grant is dead and the
        #: user must sign in again. Cleared by a successful
        #: exchange / sign-out.
        self._reauth_required = False

    def reauth_required(self) -> bool:
        """True when the stored grant was refused as dead.

        The token file is already deleted by then, so this is
        only the in-process signal for a better message — a fresh
        provider reports the same state through the missing file.
        """
        return self._reauth_required

    # -- stored credentials -------------------------------------------------

    def load_client_secrets(self) -> dict | None:
        """``{"client_id", "client_secret"}`` or None when absent/broken.

        Accepts Google's downloaded formats (``{"installed": {...}}``
        or ``{"web": {...}}``) and a flat ``{"client_id", ...}``
        file. The secret value is never logged.
        """
        data = load_json_file(self.client_path)
        if not isinstance(data, dict):
            return None
        section = data.get("installed") or data.get("web") or data
        if not isinstance(section, dict):
            return None
        client_id = str(section.get("client_id") or "").strip()
        client_secret = str(section.get("client_secret") or "").strip()
        if not client_id or not client_secret:
            return None
        return {"client_id": client_id, "client_secret": client_secret}

    def client_configured(self) -> bool:
        return self.load_client_secrets() is not None

    def load_token(self) -> dict | None:
        """Stored token dict, or None when absent/broken/incomplete."""
        data = load_json_file(self.token_path)
        if not isinstance(data, dict):
            return None
        if not data.get("access_token") or not data.get("refresh_token"):
            return None
        return data

    def token_configured(self) -> bool:
        """True when a refresh token is stored (OAuth completed)."""
        return self.load_token() is not None

    def save_token(self, token: dict) -> bool:
        """Persist a token dict (mode 0600). Returns False on failure."""
        return _save_private_json(self.token_path, token)

    def clear_token(self) -> None:
        """Forget stored tokens (sign out). Best effort."""
        self._reauth_required = False
        try:
            os.remove(self.token_path)
        except OSError:
            pass

    # -- authorization URL / code exchange ----------------------------------

    def authorization_url(
        self, redirect_uri: str, state: str | None = None
    ) -> tuple[str, str]:
        """Consent URL + the ``state`` to verify on return.

        Raises :class:`IntegrationNotConfigured` when no client
        credentials are stored.
        """
        secrets_ = self.load_client_secrets()
        if secrets_ is None:
            raise IntegrationNotConfigured(
                "Google OAuth client credentials are not set up — "
                "create your own OAuth client in Google Cloud Console "
                f"and save it as {GOOGLE_CLIENT_FILE} in your profile "
                "folder first; Peter never uses a shared key."
            )
        state = state or secrets.token_urlsafe(16)
        params = {
            "client_id": secrets_["client_id"],
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(self.scopes),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        return (
            GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params),
            state,
        )

    def _post_token_endpoint(self, fields: dict) -> dict:
        """POST form fields to the token endpoint; parsed JSON back."""
        body = urllib.parse.urlencode(fields).encode("utf-8")
        request = urllib.request.Request(
            GOOGLE_TOKEN_URL, data=body, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with self._urlopen(request, timeout=GOOGLE_HTTP_TIMEOUT_S) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = ""
            error_code = None
            try:
                payload = json.loads(exc.read().decode("utf-8"))
                if isinstance(payload, dict):
                    error_code = payload.get("error") or None
                    detail = str(payload.get("error_description") or "")
            except (OSError, ValueError, AttributeError, TypeError):
                pass
            raise GoogleApiError(
                f"Google token endpoint failed ({exc.code})"
                + (f": {error_code}" if error_code else "")
                + (f": {detail}" if detail else ""),
                status=exc.code,
                error=error_code,
            ) from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise GoogleApiError(f"Google token endpoint unreachable: {exc}") from exc
        if not isinstance(data, dict) or "access_token" not in data:
            raise GoogleApiError(
                "Google token endpoint answered without an access token"
            )
        return data

    def exchange_code(self, code: str, redirect_uri: str) -> dict:
        """Exchange an authorization code for tokens and store them.

        Returns the stored token dict. The refresh token is kept
        across refreshes (Google only issues it on the first
        exchange unless ``prompt=consent`` is repeated).
        """
        secrets_ = self.load_client_secrets()
        if secrets_ is None:
            raise IntegrationNotConfigured(
                "Google OAuth client credentials are not set up.")
        data = self._post_token_endpoint({
            "code": code,
            "client_id": secrets_["client_id"],
            "client_secret": secrets_["client_secret"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        })
        token = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token") or "",
            "expires_at": _token_expires_at(data),
            "scope": data.get("scope", ""),
            "token_type": data.get("token_type", "Bearer"),
        }
        if not token["refresh_token"]:
            previous = self.load_token() or {}
            token["refresh_token"] = str(previous.get("refresh_token") or "")
        if not self.save_token(token):
            raise OSError(f"could not save Google tokens to {self.token_path}")
        self._reauth_required = False
        return token

    def refresh_access_token(self) -> str | None:
        """Exchange the refresh token for a new access token.

        Returns the new access token, or None when there is no
        refresh token or Google refuses it. A refusal with
        ``invalid_grant`` means the grant is dead, so the stored
        token is deleted and :meth:`reauth_required` reports True
        — the user must sign in again. Any other refusal keeps
        the stored token: the grant may still be good.
        """
        secrets_ = self.load_client_secrets()
        stored = self.load_token()
        if secrets_ is None or stored is None:
            return None
        try:
            data = self._post_token_endpoint({
                "refresh_token": stored["refresh_token"],
                "client_id": secrets_["client_id"],
                "client_secret": secrets_["client_secret"],
                "grant_type": "refresh_token",
            })
        except GoogleApiError as exc:
            if _is_invalid_grant(exc):
                log.warning("Google refresh token refused (invalid_grant) — "
                            "stored tokens deleted; sign-in needed again.")
                self.clear_token()
                self._reauth_required = True
            else:
                log.warning("Google token refresh failed.")
            return None
        token = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token")
            or stored.get("refresh_token", ""),
            "expires_at": _token_expires_at(data),
            "scope": data.get("scope", stored.get("scope", "")),
            "token_type": data.get("token_type", "Bearer"),
        }
        if not self.save_token(token):
            return None
        self._reauth_required = False
        return token["access_token"]

    def access_token(self) -> str | None:
        """A valid access token, refreshing first when it expired.

        None when OAuth has not been completed (no refresh token)
        or the refresh is refused — callers must then send the
        user back through :meth:`start_oauth_flow`.
        """
        stored = self.load_token()
        if stored is None:
            return None
        expires_at = stored.get("expires_at")
        if isinstance(expires_at, (int, float)) and (
            expires_at - time.time() > TOKEN_REFRESH_LEEWAY_S
        ):
            return str(stored["access_token"])
        return self.refresh_access_token()

    def revoke(self) -> bool:
        """Revoke the stored tokens at Google and forget them locally."""
        stored = self.load_token()
        if stored is None:
            return True
        body = urllib.parse.urlencode(
            {"token": stored.get("refresh_token") or stored["access_token"]}
        ).encode("utf-8")
        request = urllib.request.Request(
            GOOGLE_REVOKE_URL, data=body, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with self._urlopen(request, timeout=GOOGLE_HTTP_TIMEOUT_S):
                pass
        except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
            log.warning("Google token revoke failed.")
            return False
        finally:
            self.clear_token()
        return True

    # -- interactive setup ----------------------------------------------------

    def start_oauth_flow(
        self, timeout: int = 180, open_browser: bool = True
    ) -> tuple[bool, str]:
        """Run the full consent flow in the browser; store the tokens.

        Opens the Google consent page, waits up to ``timeout``
        seconds for the localhost redirect, exchanges the code.
        Returns ``(True, message)`` on success, ``(False, reason)``
        otherwise. This is interactive — the user signs in with
        their own Google account in their own browser.
        """
        if not self.client_configured():
            return False, (
                "Google OAuth client credentials are not set up — "
                f"save your own {GOOGLE_CLIENT_FILE} in your profile "
                "folder first."
            )
        # Bind the loopback receiver FIRST so the redirect URI (with
        # its real port) is known before the consent URL is built.
        server = _start_code_receiver()
        redirect_uri = server.redirect_uri
        try:
            url, expected_state = self.authorization_url(redirect_uri)
        except IntegrationNotConfigured as exc:
            _stop_code_receiver(server)
            return False, str(exc)
        if open_browser:
            webbrowser.open(url)
        if not server.got_code.wait(timeout=timeout):
            _stop_code_receiver(server)
            return False, (
                "No authorization code arrived — the sign-in was not "
                "completed in the browser within the time limit."
            )
        received = server.received
        _stop_code_receiver(server)
        if received is None:
            return False, "Google did not return an authorization code."
        if received.get("error"):
            return False, (
                "Google sign-in was refused: "
                f"{received.get('error')!r}."
            )
        code = received.get("code")
        if not code:
            return False, "Google did not return an authorization code."
        if received.get("state") != expected_state:
            return False, (
                "Google sign-in state did not match — the reply was "
                "not for this sign-in attempt."
            )
        try:
            self.exchange_code(code, redirect_uri)
        except (GoogleApiError, OSError) as exc:
            return False, f"Google sign-in failed: {exc}"
        return True, (
            "Google sign-in complete — tokens are stored in your "
            "profile folder only."
        )


class _CodeReceiverServer(socketserver.TCPServer):
    """Loopback TCPServer carrying the OAuth redirect state.

    The handler and the sign-in flow read ``received`` / ``got_code``
    / ``redirect_uri`` off the server; declaring them here (instead
    of bolting attributes onto a plain TCPServer) keeps the types
    honest.
    """

    redirect_uri: str = ""
    received: dict[str, Any] | None = None
    got_code: threading.Event
    _receiver_thread: threading.Thread


class _OAuthCodeHandler(http.server.BaseHTTPRequestHandler):
    """Captures ``?code=`` / ``?error=`` from Google's redirect."""

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler name
        query = urllib.parse.parse_qs(
            urllib.parse.urlparse(self.path).query)
        server = cast(_CodeReceiverServer, self.server)
        server.received = {
            "code": query.get("code", [None])[0],
            "state": query.get("state", [None])[0],
            "error": query.get("error", [None])[0],
            "redirect_uri": server.redirect_uri,
        }
        body = (
            b"<html><body><h1>Peter sign-in complete</h1>"
            b"<p>You can close this tab and return to Peter.</p>"
            b"</body></html>"
        )
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        cast(_CodeReceiverServer, self.server).got_code.set()

    def log_message(self, *args) -> None:  # keep test output quiet
        pass


def _start_code_receiver(port: int = 0):
    """Bind a loopback receiver for Google's OAuth redirect.

    Returns the running server; its ``redirect_uri`` (with the
    real port) is what the consent URL must carry, and
    ``server.got_code`` is set when a redirect arrives. Only
    loopback traffic is ever accepted; nothing leaves this machine.
    Call :func:`_stop_code_receiver` when done.
    """
    server = _CodeReceiverServer(
        ("127.0.0.1", port), _OAuthCodeHandler)
    server.allow_reuse_address = True
    actual_port = server.server_address[1]
    server.redirect_uri = f"http://127.0.0.1:{actual_port}/"
    server.received = None
    server.got_code = threading.Event()
    thread = threading.Thread(target=server.serve_forever,
                              kwargs={"poll_interval": 0.1}, daemon=True)
    server._receiver_thread = thread
    thread.start()
    return server


def _stop_code_receiver(server: _CodeReceiverServer) -> None:
    """Shut a receiver started by :func:`_start_code_receiver` down."""
    server.shutdown()
    server.server_close()
    server._receiver_thread.join(timeout=2)


def receive_authorization_code(
    timeout: int = 180, port: int = 0
) -> dict | None:
    """Listen on ``127.0.0.1`` for Google's OAuth redirect.

    Binds a loopback port first (``port=0`` picks a free one) and
    returns the query it receives — ``{"code", "state", "error",
    "redirect_uri"}`` — or None on timeout. The returned
    ``redirect_uri`` (``http://127.0.0.1:<port>/``) is what the
    consent URL must carry; callers that need the URL first use
    :func:`_start_code_receiver` directly so the port is known
    before the consent page opens.
    """
    server = _start_code_receiver(port)
    try:
        if server.got_code.wait(timeout=timeout):
            return server.received
        return None
    finally:
        _stop_code_receiver(server)


def _urllib_json(
    method: str, url: str, headers: dict, body: bytes | None,
    timeout: int = GOOGLE_HTTP_TIMEOUT_S,
) -> dict:
    """One JSON request over ``urllib``; parsed dict back.

    Raises :class:`GoogleApiError` (with ``status``) on any HTTP
    error or unparseable answer — never a guessed payload. A 429
    carries the ``Retry-After`` wait in its message so the caller
    can tell the user when to try again; nothing here retries
    (see :class:`_GoogleApiClient` — no retry storm).
    """
    request = urllib.request.Request(
        url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # nosec B310 -- URLs are built only from fixed https Google API base constants
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8"))
            detail = str(payload.get("error", {}).get("message", "") or payload)
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        if exc.code == 429:
            wait = _retry_after_header(exc)
            detail = (
                "Google is rate-limiting requests"
                + (f" — try again in {wait} seconds" if wait is not None
                   else " — try again in a little while")
                + (f" ({detail})" if detail else "")
            )
        raise GoogleApiError(
            f"Google API request failed ({exc.code})"
            + (f": {detail}" if detail else ""),
            status=exc.code,
        ) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise GoogleApiError(f"Google API request failed: {exc}") from exc
    if not isinstance(data, dict):
        raise GoogleApiError("Google API answered with non-JSON data")
    return data


def _retry_after_header(exc: urllib.error.HTTPError) -> int | None:
    """``Retry-After`` seconds from an HTTP error, if Google sent one.

    Capped at :data:`RATE_LIMIT_WAIT_CAP_S` — the value is only
    ever shown to the user (nothing retries automatically), so an
    absurd header can never suggest an absurd wait.
    """
    try:
        raw = exc.headers.get("Retry-After") if exc.headers else None
    except AttributeError:
        raw = None
    if raw is None:
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if value < 0:
        return None
    return min(value, RATE_LIMIT_WAIT_CAP_S)


class _GoogleApiClient:
    """Bearer-token JSON calls to one Google API.

    ``http_request`` is injectable (tests): a callable of
    ``(method, url, headers, body_bytes) -> parsed JSON dict``.
    A 401 refreshes the token once and retries — a stale access
    token must not fail a call the user already authorized.
    Anything else (429 rate-limit, 403, 5xx, network failure) is
    raised as-is after exactly one attempt: retrying a quota or
    server error inside a voice turn would only queue up more
    failing calls (a retry storm) and stall the answer. Callers
    surface the error message to the user and let them retry.
    """

    def __init__(self, oauth: GoogleOAuth, http_request=None) -> None:
        self.oauth = oauth
        self._http_request = http_request or _urllib_json

    def request(
        self, method: str, url: str,
        body: bytes | None = None, content_type: str | None = None,
    ) -> dict:
        token = self.oauth.access_token()
        if not token:
            raise IntegrationNotConfigured(
                "Google sign-in is not finished yet — complete the "
                "OAuth flow with your own Google account first; no "
                "credentials are stored until you do."
            )
        headers = {"Authorization": f"Bearer {token}",
                   "Accept": "application/json"}
        if content_type:
            headers["Content-Type"] = content_type
        try:
            return self._http_request(method, url, headers, body)
        except GoogleApiError as exc:
            if exc.status != 401:
                raise
            fresh = self.oauth.refresh_access_token()
            if not fresh:
                raise
            headers["Authorization"] = f"Bearer {fresh}"
            return self._http_request(method, url, headers, body)


# -- calendar -----------------------------------------------------------------

def default_calendar_path() -> str:
    return os.path.join(profile_dir(), CALENDAR_FILE)


class LocalCalendar:
    """Profile-local calendar: events in one JSON file, no cloud."""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_calendar_path()

    def _load(self) -> list[dict]:
        data = load_json_file(self.path)
        if not isinstance(data, dict):
            return []
        events = data.get("events")
        return [e for e in events] if isinstance(events, list) else []

    def _save(self, events: list[dict]) -> bool:
        return save_json_file(self.path, {"app": "peter-calendar",
                                          "events": events})

    def list_events(self, date: str | None = None) -> list[dict]:
        """All events, or only those on ``date`` (``YYYY-MM-DD``)."""
        events = self._load()
        if date:
            events = [e for e in events if e.get("date") == date]
        return sorted(events, key=lambda e: (e.get("date", ""), e.get("time", "")))

    def add_event(
        self, title: str, date: str, time: str = "", notes: str = ""
    ) -> dict:
        """Add one event. ``date`` must be ``YYYY-MM-DD``; time ``HH:MM`` or empty."""
        title = (title or "").strip()
        if not title:
            raise ValueError("an event needs a title")
        try:
            datetime.date.fromisoformat(date)
        except ValueError as exc:
            raise ValueError(f"date must be YYYY-MM-DD, got {date!r}") from exc
        if time:
            try:
                datetime.datetime.strptime(time, "%H:%M")
            except ValueError as exc:
                raise ValueError(f"time must be HH:MM, got {time!r}") from exc
        events = self._load()
        event = {"title": title, "date": date, "time": time, "notes": notes}
        events.append(event)
        if not self._save(events):
            raise OSError(f"could not save the calendar to {self.path}")
        return event

    def upcoming(
        self, days: int = 7, today: datetime.date | None = None
    ) -> list[dict]:
        """Events from today through ``days`` days ahead (calendar awareness)."""
        today = today or datetime.date.today()
        end = today + datetime.timedelta(days=days)
        out = []
        for event in self._load():
            try:
                when = datetime.date.fromisoformat(str(event.get("date", "")))
            except ValueError:
                continue
            if today <= when <= end:
                out.append(event)
        return sorted(out, key=lambda e: (e.get("date", ""), e.get("time", "")))


class GoogleCalendarProvider:
    """Google Calendar over the Calendar API (read-only).

    Real OAuth2 behind the ``google_calendar`` opt-in: the user
    completes sign-in once with their own Google account (see
    :class:`GoogleOAuth`), and ``available()`` is True only while
    the opt-in is on AND client credentials AND a refresh token
    are stored. Until then it is False with the exact missing
    piece — never a pretended success. ``list_upcoming`` calls
    the real ``calendar.events.list`` endpoint; the access token
    refreshes itself when it expires. ``http_request`` is
    injectable (tests) — see :class:`_GoogleApiClient`.
    """

    def __init__(
        self, client_path: str | None = None,
        token_path: str | None = None, http_request=None,
        urlopen=None,
    ) -> None:
        self.oauth = GoogleOAuth(
            CALENDAR_SCOPES, client_path=client_path,
            token_path=token_path, urlopen=urlopen,
            service="calendar")
        self._api = _GoogleApiClient(self.oauth, http_request=http_request)

    def available(self, optins: OptInStore | None = None) -> tuple[bool, str]:
        store = optins or OptInStore()
        if not store.integration_enabled("google_calendar"):
            return False, (
                "Google Calendar is not enabled — opt in first "
                "(`python main.py phone optin google_calendar on`)."
            )
        if self.oauth.reauth_required():
            return False, (
                "Google Calendar sign-in was revoked or expired — "
                "please sign in again with your own Google account; "
                "the old tokens were deleted, nothing is stored."
            )
        if not self.oauth.client_configured():
            return False, (
                "Google Calendar credentials are not set up yet — supply "
                "your own OAuth credentials first "
                f"({GOOGLE_CLIENT_FILE} in your profile folder); "
                "Peter never uses a shared key."
            )
        if not self.oauth.token_configured():
            return False, (
                "Google Calendar credentials are not set up yet — "
                "finish sign-in with your own Google account "
                "(the OAuth flow stores your tokens locally); "
                "no credentials are stored until you do."
            )
        return True, "Google Calendar is configured."

    def list_upcoming(
        self, days: int = 7, max_results: int = 10,
        optins: OptInStore | None = None,
        now: datetime.datetime | None = None,
    ) -> list[dict]:
        """Upcoming events from the user's primary Google Calendar.

        Each event is ``{"id", "title", "start", "end",
        "location", "description"}``; ``start``/``end`` are the
        RFC 3339 timestamps (or plain dates for all-day events)
        exactly as Google returns them. Raises
        :class:`IntegrationNotEnabled` without the opt-in and
        :class:`IntegrationNotConfigured` before OAuth is done.
        """
        _require_optin(optins, "google_calendar")
        start = now or datetime.datetime.now(datetime.timezone.utc)
        if start.tzinfo is None:
            start = start.replace(tzinfo=datetime.timezone.utc)
        end = start + datetime.timedelta(days=max(days, 0))
        params = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": str(max(1, max_results)),
        }
        url = (CALENDAR_API_BASE + "/calendars/primary/events?"
               + urllib.parse.urlencode(params))
        data = self._api.request("GET", url)
        out = []
        for event in data.get("items", []) or []:
            if not isinstance(event, dict):
                continue
            start_info = event.get("start") or {}
            end_info = event.get("end") or {}
            out.append({
                "id": event.get("id"),
                "title": event.get("summary", ""),
                "start": start_info.get("dateTime") or start_info.get("date"),
                "end": end_info.get("dateTime") or end_info.get("date"),
                "location": event.get("location", ""),
                "description": event.get("description", ""),
            })
        return out


def calendar_events(
    date: str | None = None,
    optins: OptInStore | None = None,
    calendar: LocalCalendar | None = None,
) -> list[dict]:
    """Gated read of the local calendar (opt-in ``calendar`` required)."""
    _require_optin(optins, "calendar")
    return (calendar or LocalCalendar()).list_events(date)


def calendar_upcoming(
    days: int = 7,
    optins: OptInStore | None = None,
    calendar: LocalCalendar | None = None,
    today: datetime.date | None = None,
) -> list[dict]:
    """Gated calendar-awareness read (opt-in ``calendar`` required)."""
    _require_optin(optins, "calendar")
    return (calendar or LocalCalendar()).upcoming(days=days, today=today)


def calendar_add(
    title: str, date: str, time: str = "", notes: str = "",
    optins: OptInStore | None = None,
    calendar: LocalCalendar | None = None,
) -> dict:
    """Gated write to the local calendar (opt-in ``calendar`` required)."""
    _require_optin(optins, "calendar")
    return (calendar or LocalCalendar()).add_event(title, date, time, notes)


# -- contacts -----------------------------------------------------------------

def find_contact_gated(
    name: str,
    optins: OptInStore | None = None,
    contacts_path: str | None = None,
    store=None,
) -> dict | None:
    """Gated contact lookup (opt-in ``contacts`` required)."""
    _require_optin(optins, "contacts")
    path = contacts_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "..", "contacts.json")
    path = os.path.normpath(path)
    contacts = _contacts.load_contacts(path, store=store)
    return _contacts.find_contact(name, contacts)


# -- email --------------------------------------------------------------------

def gmail_status(
    optins: OptInStore | None = None,
    project_root: str | None = None,
    imap_factory=None,
) -> dict:
    """Gated Gmail read: unread count + latest subjects.

    Opt-in ``email`` required, plus the user's own credentials
    (``gmail_creds.json`` or env). Returns ``{"ok", ...}``; ``ok``
    is False with a reason when credentials or network are missing
    — never a guessed count.
    """
    _require_optin(optins, "email")
    root = project_root or os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", ".."))
    creds = _gmail.load_creds(root)
    if creds is None:
        return {
            "ok": False,
            "reason": ("Gmail credentials are not set up — add your app "
                       "password to gmail_creds.json first."),
        }
    client = _gmail.GmailClient(
        creds["email"], creds["app_password"], imap_factory=imap_factory
    )
    try:
        if not client.connect():
            return {"ok": False, "reason": "could not connect to Gmail"}
        unread = client.unread_count()
        latest = client.latest_unread(3) or []
    finally:
        client.close()
    return {
        "ok": True,
        "unread": unread,
        "latest": [
            {"from": m.get("from"), "subject": m.get("subject"),
             "date": m.get("date")}
            for m in latest
        ],
    }


# -- drive --------------------------------------------------------------------

class LocalDrive:
    """The local ``~/peter-files/`` folder as the Drive root.

    Sandbox-guarded (reads outside it are refused); lists and reads
    files the user already keeps there. This is the offline Drive:
    no upload, no cloud.
    """

    def __init__(self, root: str | None = None) -> None:
        self.root = root or peter_files_dir()

    def list_files(self, subpath: str = "") -> list[dict]:
        """Files under ``subpath`` (relative, sandboxed)."""
        target = guard_read(os.path.join(self.root, subpath))
        if not os.path.isdir(target):
            return []
        out = []
        for name in sorted(os.listdir(target)):
            full = os.path.join(target, name)
            out.append({
                "name": name,
                "path": os.path.relpath(full, self.root),
                "is_dir": os.path.isdir(full),
                "size": os.path.getsize(full) if os.path.isfile(full) else None,
            })
        return out

    def read_text(self, relpath: str, max_chars: int = 4000) -> str | None:
        """Text of one file (sandboxed); None when unreadable/binary."""
        target = guard_read(os.path.join(self.root, relpath))
        try:
            with open(target, encoding="utf-8") as f:
                return f.read(max_chars)
        except (OSError, UnicodeDecodeError):
            return None


class GoogleDriveProvider:
    """Google Drive over the Drive API (list + create files).

    Same OAuth2 discipline as :class:`GoogleCalendarProvider`:
    ``available()`` is True only while the ``google_drive``
    opt-in is on AND client credentials AND a refresh token are
    stored. ``list_files`` calls ``drive.files.list`` (most
    recently modified first); ``create_file`` uploads one text
    file with a ``multipart/related`` request. Only the
    ``drive.metadata.readonly`` + ``drive.file`` scopes are
    requested — no full-drive access. ``http_request`` is
    injectable (tests).
    """

    def __init__(
        self, client_path: str | None = None,
        token_path: str | None = None, http_request=None,
        urlopen=None,
    ) -> None:
        self.oauth = GoogleOAuth(
            DRIVE_SCOPES, client_path=client_path,
            token_path=token_path, urlopen=urlopen,
            service="drive")
        self._api = _GoogleApiClient(self.oauth, http_request=http_request)

    def available(self, optins: OptInStore | None = None) -> tuple[bool, str]:
        store = optins or OptInStore()
        if not store.integration_enabled("google_drive"):
            return False, (
                "Google Drive is not enabled — opt in first "
                "(`python main.py phone optin google_drive on`)."
            )
        if self.oauth.reauth_required():
            return False, (
                "Google Drive sign-in was revoked or expired — "
                "please sign in again with your own Google account; "
                "the old tokens were deleted, nothing is stored."
            )
        if not self.oauth.client_configured():
            return False, (
                "Google Drive credentials are not set up yet — supply "
                "your own OAuth credentials first "
                f"({GOOGLE_CLIENT_FILE} in your profile folder); "
                "Peter never uses a shared key."
            )
        if not self.oauth.token_configured():
            return False, (
                "Google Drive credentials are not set up yet — "
                "finish sign-in with your own Google account "
                "(the OAuth flow stores your tokens locally); "
                "no credentials are stored until you do."
            )
        return True, "Google Drive is configured."

    def list_files(
        self, page_size: int = 10, query: str | None = None,
        optins: OptInStore | None = None,
    ) -> list[dict]:
        """Files in the user's Drive, most recently modified first.

        Each file is ``{"id", "name", "mimeType", "size",
        "modifiedTime"}``. ``query`` is a Drive search string
        (e.g. ``"name contains 'notes'"``) passed through as
        ``q``; trashed files are always excluded. Raises
        :class:`IntegrationNotEnabled` without the opt-in and
        :class:`IntegrationNotConfigured` before OAuth is done.
        """
        _require_optin(optins, "google_drive")
        params = {
            "pageSize": str(max(1, page_size)),
            "orderBy": "modifiedTime desc",
            "fields": "files(id,name,mimeType,size,modifiedTime)",
        }
        clauses = ["trashed = false"]
        if query:
            clauses.append(f"({query})")
        params["q"] = " and ".join(clauses)
        url = DRIVE_API_BASE + "/files?" + urllib.parse.urlencode(params)
        data = self._api.request("GET", url)
        out = []
        for item in data.get("files", []) or []:
            if not isinstance(item, dict):
                continue
            out.append({
                "id": item.get("id"),
                "name": item.get("name", ""),
                "mimeType": item.get("mimeType", ""),
                "size": item.get("size"),
                "modifiedTime": item.get("modifiedTime"),
            })
        return out

    def create_file(
        self, name: str, content: str, mime_type: str = "text/plain",
        optins: OptInStore | None = None,
    ) -> dict:
        """Upload one file to the user's Drive; its metadata back.

        Returns ``{"id", "name", "mimeType", "size",
        "modifiedTime"}`` for the created file. Raises
        :class:`IntegrationNotEnabled` without the opt-in,
        :class:`IntegrationNotConfigured` before OAuth is done,
        and :class:`ValueError` for an empty name.
        """
        _require_optin(optins, "google_drive")
        name = (name or "").strip()
        if not name:
            raise ValueError("a file needs a name")
        boundary = "peter-drive-" + secrets.token_hex(8)
        metadata = json.dumps({"name": name, "mimeType": mime_type})
        body = (
            f"--{boundary}\r\n"
            "Content-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{metadata}\r\n"
            f"--{boundary}\r\n"
            f"Content-Type: {mime_type}\r\n\r\n"
            f"{content}\r\n"
            f"--{boundary}--"
        ).encode("utf-8")
        params = {
            "uploadType": "multipart",
            "fields": "id,name,mimeType,size,modifiedTime",
        }
        url = (DRIVE_UPLOAD_BASE + "/files?"
               + urllib.parse.urlencode(params))
        data = self._api.request(
            "POST", url, body=body,
            content_type=f"multipart/related; boundary={boundary}",
        )
        return {
            "id": data.get("id"),
            "name": data.get("name", name),
            "mimeType": data.get("mimeType", mime_type),
            "size": data.get("size"),
            "modifiedTime": data.get("modifiedTime"),
        }


def drive_list(
    subpath: str = "",
    optins: OptInStore | None = None,
    drive: LocalDrive | None = None,
) -> list[dict]:
    """Gated Drive listing (opt-in ``drive`` required)."""
    _require_optin(optins, "drive")
    return (drive or LocalDrive()).list_files(subpath)


def drive_read(
    relpath: str,
    optins: OptInStore | None = None,
    drive: LocalDrive | None = None,
) -> str | None:
    """Gated Drive read (opt-in ``drive`` required)."""
    _require_optin(optins, "drive")
    return (drive or LocalDrive()).read_text(relpath)


# -- gmail (API) ----------------------------------------------------------------

def _gmail_api_headers(payload: dict) -> dict:
    """``{lowercase-name: value}`` for a Gmail metadata payload."""
    headers = {}
    for header in (payload or {}).get("headers") or []:
        if not isinstance(header, dict):
            continue
        name = str(header.get("name") or "").strip().lower()
        if name:
            headers[name] = str(header.get("value") or "")
    return headers


class GoogleGmailProvider:
    """Gmail over the Gmail API (headers + send).

    The OAuth counterpart to the IMAP client in
    :mod:`peter.gmail`: same header-only rule (sender / subject /
    date — never bodies, so the scope is ``gmail.metadata``, not
    ``gmail.readonly``) and the same send gate in spirit — any
    voice wiring must go through the nonce confirmation flow
    (:mod:`peter.confirm`) exactly like
    :meth:`peter.gmail.GmailClient.send_confirmed`; this provider
    only performs the low-level send once confirmed.
    ``available()`` is True only while the ``google_gmail``
    opt-in is on AND client credentials AND a refresh token are
    stored. ``http_request`` is injectable (tests).
    """

    def __init__(
        self, client_path: str | None = None,
        token_path: str | None = None, http_request=None,
        urlopen=None,
    ) -> None:
        self.oauth = GoogleOAuth(
            GMAIL_SCOPES, client_path=client_path,
            token_path=token_path, urlopen=urlopen,
            service="gmail")
        self._api = _GoogleApiClient(self.oauth, http_request=http_request)

    def available(self, optins: OptInStore | None = None) -> tuple[bool, str]:
        store = optins or OptInStore()
        if not store.integration_enabled("google_gmail"):
            return False, (
                "Gmail (Google API) is not enabled — opt in first "
                "(`python main.py phone optin google_gmail on`)."
            )
        if self.oauth.reauth_required():
            return False, (
                "Gmail sign-in was revoked or expired — "
                "please sign in again with your own Google account; "
                "the old tokens were deleted, nothing is stored."
            )
        if not self.oauth.client_configured():
            return False, (
                "Gmail credentials are not set up yet — supply "
                "your own OAuth credentials first "
                f"({GOOGLE_CLIENT_FILE} in your profile folder); "
                "Peter never uses a shared key."
            )
        if not self.oauth.token_configured():
            return False, (
                "Gmail credentials are not set up yet — "
                "finish sign-in with your own Google account "
                "(the OAuth flow stores your tokens locally); "
                "no credentials are stored until you do."
            )
        return True, "Gmail is configured."

    def unread_count(self, optins: OptInStore | None = None) -> int:
        """Unread count (Google's ``resultSizeEstimate``).

        Raises :class:`IntegrationNotEnabled` without the opt-in
        and :class:`IntegrationNotConfigured` before OAuth is done.
        """
        _require_optin(optins, "google_gmail")
        params = {"q": "is:unread", "fields": "resultSizeEstimate"}
        url = (GMAIL_API_BASE + "/users/me/messages?"
               + urllib.parse.urlencode(params))
        data = self._api.request("GET", url)
        try:
            return int(data.get("resultSizeEstimate") or 0)
        except (TypeError, ValueError):
            return 0

    def latest_unread(
        self, count: int = 3, optins: OptInStore | None = None,
    ) -> list[dict]:
        """Sender + subject of the latest unread messages.

        Each dict is ``{"from", "subject", "date",
        "injection_flagged"}`` — the same shape (and the same
        quarantine rule) as :meth:`peter.gmail.GmailClient.latest_unread`:
        a flagged subject/sender is untrusted data, shown
        quarantined and never acted on. Only headers are fetched
        (``format=metadata``); bodies are never requested.
        """
        _require_optin(optins, "google_gmail")
        count = max(1, min(count, 10))
        params = {
            "q": "is:unread",
            "maxResults": str(count),
            "fields": "messages(id)",
        }
        url = (GMAIL_API_BASE + "/users/me/messages?"
               + urllib.parse.urlencode(params))
        data = self._api.request("GET", url)
        out = []
        for item in data.get("messages", []) or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            detail_params = {
                "format": "metadata",
                "metadataHeaders": ["From", "Subject", "Date"],
                "fields": "payload/headers",
            }
            detail_url = (
                GMAIL_API_BASE + f"/users/me/messages/{item['id']}?"
                + urllib.parse.urlencode(detail_params, doseq=True))
            detail = self._api.request("GET", detail_url)
            headers = _gmail_api_headers(detail.get("payload") or {})
            sender = headers.get("from", "")
            subject = headers.get("subject", "")
            out.append({
                "from": sender,
                "subject": subject,
                "date": headers.get("date", ""),
                "injection_flagged": contains_instruction(subject)
                or contains_instruction(sender),
            })
        return out

    def send_message(
        self, to: str, subject: str, body: str,
        optins: OptInStore | None = None,
    ) -> dict:
        """Send one plain-text email via the Gmail API.

        Returns ``{"id"}`` of the sent message. Raises
        :class:`ValueError` for a missing/invalid recipient or an
        empty subject or body — the same gate as the IMAP send —
        and :class:`IntegrationNotEnabled` /
        :class:`IntegrationNotConfigured` as usual. The body is
        never logged. Callers must confirm first (see the class
        docstring); this method only performs the send.
        """
        _require_optin(optins, "google_gmail")
        recipient = (to or "").strip()
        subject = (subject or "").strip()
        body = body or ""
        if "@" not in recipient or not recipient:
            raise ValueError(f"not a valid recipient address: {to!r}")
        if not subject:
            raise ValueError("an email needs a subject")
        if not body.strip():
            raise ValueError("an email needs a body")
        message = email.message.EmailMessage()
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        url = GMAIL_API_BASE + "/users/me/messages/send"
        data = self._api.request(
            "POST", url,
            body=json.dumps({"raw": raw}).encode("utf-8"),
            content_type="application/json",
        )
        return {"id": data.get("id")}


# -- Google providers (gated) --------------------------------------------------

def google_setup_status(
    name: str,
    optins: OptInStore | None = None,
    provider=None,
) -> dict:
    """Setup state for ``google_calendar`` / ``google_drive`` /
    ``google_gmail``.

    ``{"opted_in", "client_configured", "token_configured",
    "available", "next_step"}`` — the next step is the exact
    missing piece, so the user is never left guessing. No network
    is touched: this only reads the opt-in store and local files.
    """
    if name not in ("google_calendar", "google_drive", "google_gmail"):
        raise ValueError(f"unknown Google integration: {name!r}")
    store = optins or OptInStore()
    if provider is None:
        provider = {
            "google_calendar": GoogleCalendarProvider,
            "google_drive": GoogleDriveProvider,
            "google_gmail": GoogleGmailProvider,
        }[name]()
    opted_in = store.integration_enabled(name)
    client_ok = provider.oauth.client_configured()
    token_ok = provider.oauth.token_configured()
    available, _ = provider.available(store)
    if not opted_in:
        step = (f"opt in first (`python main.py phone optin {name} on`).")
    elif not client_ok:
        step = (f"create your own OAuth client in Google Cloud Console "
                f"and save it as {GOOGLE_CLIENT_FILE} in your profile "
                f"folder.")
    elif not token_ok:
        step = ("finish Google sign-in with your own account "
                "(the OAuth flow stores your tokens locally).")
    else:
        step = "ready — nothing left to set up."
    return {
        "opted_in": opted_in,
        "client_configured": client_ok,
        "token_configured": token_ok,
        "available": available,
        "next_step": step,
    }


def google_calendar_upcoming(
    days: int = 7, max_results: int = 10,
    optins: OptInStore | None = None,
    provider: GoogleCalendarProvider | None = None,
    now: datetime.datetime | None = None,
) -> list[dict]:
    """Gated read of the user's Google Calendar (opt-in
    ``google_calendar`` required, OAuth must be complete)."""
    return (provider or GoogleCalendarProvider()).list_upcoming(
        days=days, max_results=max_results, optins=optins, now=now)


def google_drive_list(
    page_size: int = 10, query: str | None = None,
    optins: OptInStore | None = None,
    provider: GoogleDriveProvider | None = None,
) -> list[dict]:
    """Gated listing of the user's Google Drive (opt-in
    ``google_drive`` required, OAuth must be complete)."""
    return (provider or GoogleDriveProvider()).list_files(
        page_size=page_size, query=query, optins=optins)


def google_drive_create(
    name: str, content: str, mime_type: str = "text/plain",
    optins: OptInStore | None = None,
    provider: GoogleDriveProvider | None = None,
) -> dict:
    """Gated upload of one file to the user's Google Drive (opt-in
    ``google_drive`` required, OAuth must be complete)."""
    return (provider or GoogleDriveProvider()).create_file(
        name, content, mime_type=mime_type, optins=optins)


def google_gmail_unread(
    optins: OptInStore | None = None,
    provider: GoogleGmailProvider | None = None,
) -> int:
    """Gated unread count over the Gmail API (opt-in
    ``google_gmail`` required, OAuth must be complete)."""
    return (provider or GoogleGmailProvider()).unread_count(optins=optins)


def google_gmail_latest(
    count: int = 3,
    optins: OptInStore | None = None,
    provider: GoogleGmailProvider | None = None,
) -> list[dict]:
    """Gated read of the latest unread Gmail headers (opt-in
    ``google_gmail`` required, OAuth must be complete)."""
    return (provider or GoogleGmailProvider()).latest_unread(
        count=count, optins=optins)


def google_gmail_send(
    to: str, subject: str, body: str,
    optins: OptInStore | None = None,
    provider: GoogleGmailProvider | None = None,
) -> dict:
    """Gated send of one email via the Gmail API (opt-in
    ``google_gmail`` required, OAuth must be complete).

    Low-level send only — any voice path must confirm first
    through the nonce flow (:mod:`peter.confirm`), exactly like
    the IMAP send.
    """
    return (provider or GoogleGmailProvider()).send_message(
        to, subject, body, optins=optins)

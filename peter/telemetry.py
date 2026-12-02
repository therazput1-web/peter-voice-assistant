"""Privacy-controlled crash telemetry + error tracking (PETER 5.0 Phase 1, item 1.10).

Why a new module instead of extending :mod:`peter.reliability`: that
module already covers three things (rate limits, the supervisor, DB
integrity/recovery) and is ~700 lines. Telemetry is a fourth, separate
concern — consent, session markers, structured error records and the
crash-free-rate calculation — with its own storage file and CLI. It
REUSES the pieces that already exist instead of duplicating them:

* the consent pattern from :mod:`peter.reliability` (explicit opt-in,
  default OFF, mode-0600 consent file) — same shape, separate record,
  because telemetry covers more than crash reporting (error tracking,
  sessions) and must be switchable on its own;
* the supervisor (:func:`peter.reliability.run_supervised`), which
  accepts an optional :class:`TelemetryRecorder` and forwards each
  crash / recovery to it (duck-typed, consent-checked inside);
* the scrubber (:func:`peter.privacy.scrub_log_text`) — every recorded
  message is scrubbed, so no secret ever lands in a telemetry record;
* the local-first JSONL pattern of the crash log
  (``~/.peter/crashes.jsonl``) — telemetry is a second local-only
  JSONL file, not a new database table, so no schema migration and no
  risk to the beta crash tables in ``peter/beta.py``.

Consent model (the whole point of this module):

* Default OFF. A missing consent file, a corrupt file, or
  ``{"enabled": false}`` all mean NOT opted in. Nothing is recorded
  without an explicit opt-in — the recorder is a no-op until then.
* ``main.py telemetry on`` / ``telemetry off`` flips it; the choice
  is stored in ``~/.peter/telemetry_consent.json`` (mode 0600) with
  a timestamp and a ``"scope": "local-only"`` marker.
* Local-first only. Telemetry NEVER leaves the device: there is no
  reporting endpoint, no upload, no sharing. Opting into *sharing*
  is explicitly out of scope — it does not exist, and any future
  sharing feature must ask for consent again before a single byte
  leaves the machine (the same rule the crash log already states).

What is recorded (only while opted in):

* ``session_start`` / ``session_end`` markers with a random session
  id and a component name — these are what make the crash-free rate
  measurable. A session that ends ``"clean"`` is clean; a session
  that ends ``"crashed"``, carries a crash event, or is superseded
  by a newer session without ever ending is crashed.
* ``error`` records: timestamp, component, error type (an exception
  class name, e.g. ``ValueError``), a scrubbed + truncated message
  (200 chars max), and a ``stack_hash`` — the first 16 hex chars of
  the SHA-256 of the traceback's function names + exception type.
  The hash groups repeat crashes without storing any frame, file
  path or user data.
* ``crash`` records from the supervisor (exit code, command) and
  ``recovery`` records when the supervisor restarts the process
  back to a clean exit.

What is NEVER recorded: user input (the message is a scrubbed error
message, never a query), file paths containing usernames (the home
directory is replaced with ``~``), secrets of any kind (API keys,
tokens, passwords, PINs, OTPs — see :func:`peter.privacy.scrub_log_text`),
phone numbers, emails, DOBs, PNRs, or any personal data. The sample
user in docs/tests is the fictional "Alex" only.

The 99%+ crash-free target: :func:`crash_free_rate` returns ``None``
until at least one session has closed, and the target verdict stays
"unknown" until 30 sessions have closed — one clean session is not
evidence of a 99% rate. The target is NOT MET until it is measured
over real sessions; this module makes the measurement possible, it
does not claim the rate.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import traceback
import uuid
from contextlib import contextmanager

from .privacy import scrub_log_text

#: Where telemetry events live by default (local-only, never in the repo).
DEFAULT_TELEMETRY_LOG = os.path.expanduser("~/.peter/telemetry.jsonl")

#: Where the telemetry opt-in lives (local-only, mode 0600).
#: A missing file, a corrupt file, or ``{"enabled": false}`` all
#: mean the same thing: NOT opted in. Opt-in is explicit only.
DEFAULT_TELEMETRY_CONSENT_FILE = os.path.expanduser(
    "~/.peter/telemetry_consent.json")

#: Error messages are truncated to this many characters: an error
#: message is a diagnostic, never a transcript of what the user said.
MAX_MESSAGE_CHARS = 200

#: The 5.0 brief's crash-free target (99%+ crash-free sessions).
TARGET_CRASH_FREE_RATE = 0.99

#: Minimum closed sessions before the target verdict means anything.
#: Below this the verdict is "unknown", never "met" — one clean
#: session is not evidence of a 99% rate.
MIN_SESSIONS_FOR_TARGET = 30


def is_telemetry_enabled(consent_path: str | None = None) -> bool:
    """True only when the user has explicitly opted in.

    Default OFF: a missing consent file is NOT consent, and neither
    is a corrupt one. The flag is read fresh on every call, so the
    user can revoke it at any time by deleting the file or opting
    out — the next event is then not recorded.
    """
    path = consent_path or DEFAULT_TELEMETRY_CONSENT_FILE
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("enabled") is True


def set_telemetry_opt_in(enabled: bool,
                         consent_path: str | None = None) -> bool:
    """Record the user's telemetry choice. False on failure.

    The file is written mode 0600 (owner read/write only) and
    records when the choice was made plus the scope
    (``"local-only"`` — telemetry never leaves the device).
    Passing ``False`` opts out again — recording stops from the
    next event.
    """
    path = consent_path or DEFAULT_TELEMETRY_CONSENT_FILE
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        record = {
            "enabled": bool(enabled),
            "enabled_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "scope": "local-only",
            "version": 1,
        }
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(record, handle)
        os.chmod(path, 0o600)
        return True
    except OSError:
        return False


def telemetry_status(consent_path: str | None = None,
                     log_path: str | None = None) -> dict:
    """One honest row describing telemetry as it stands today."""
    path = consent_path or DEFAULT_TELEMETRY_CONSENT_FILE
    return {
        "opted_in": is_telemetry_enabled(path),
        "consent_file": path,
        "log_file": log_path or DEFAULT_TELEMETRY_LOG,
        # No endpoint exists: telemetry today is a local log file
        # only. Nothing leaves the machine, and that must be stated
        # wherever this status is shown.
        "sharing": "none — local-only, no reporting endpoint exists, "
                   "nothing is sent anywhere",
    }


# --- Sanitising ---------------------------------------------------------

#: ``/home/<user>`` / ``/Users/<user>`` — the username is replaced
#: with ``~`` so no username ever lands in a telemetry record.
_HOME_DIR_RE = re.compile(r"(?i)(/home/|/Users/)[^/\s]+")
#: ``C:\Users\<user>`` — same rule on Windows paths.
_WINDOWS_HOME_RE = re.compile(r"(?i)C:\\Users\\[^\\\s]+")


def sanitize_record_text(text: str) -> str:
    """Make ``text`` safe to store in a telemetry record.

    Runs :func:`peter.privacy.scrub_log_text` (passwords, PINs,
    OTPs, API keys, tokens), replaces the user's home directory
    with ``~`` (no username in a record), and truncates to
    :data:`MAX_MESSAGE_CHARS` — an error message is a diagnostic,
    never a transcript of what the user said.
    """
    cleaned = scrub_log_text(text or "")
    home = os.path.expanduser("~")
    if home and home != "~":
        cleaned = cleaned.replace(home, "~")
    cleaned = _HOME_DIR_RE.sub("~", cleaned)
    cleaned = _WINDOWS_HOME_RE.sub(r"C:\\Users\\~", cleaned)
    if len(cleaned) > MAX_MESSAGE_CHARS:
        cleaned = cleaned[:MAX_MESSAGE_CHARS] + "…"
    return cleaned


def stack_hash_for_traceback(tb_text: str) -> str:
    """Group key for a traceback: first 16 hex chars of its SHA-256.

    Only the traceback's function names + the exception line are
    hashed — never file paths, line numbers or messages — so the
    same crash in a different checkout or on a different machine
    groups together, and the hash itself leaks nothing.
    """
    frames: list[str] = []
    exception_line = ""
    for line in (tb_text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("File "):
            match = re.search(r", in (\S+)", stripped)
            if match:
                frames.append(match.group(1))
        elif stripped and not stripped.startswith("Traceback") \
                and ":" in stripped and not line.startswith((" ", "\t")):
            exception_line = stripped
    digest = hashlib.sha256(
        "\n".join(frames + [exception_line]).encode("utf-8")).hexdigest()
    return digest[:16]


def stack_hash_for_exception(exc: BaseException) -> str:
    """Stack hash for a live exception (see :func:`stack_hash_for_traceback`)."""
    try:
        tb_text = "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__))
    except (AttributeError, TypeError, ValueError):
        tb_text = f"{type(exc).__name__}: {exc}"
    return stack_hash_for_traceback(tb_text)


# --- Event log ----------------------------------------------------------


def read_telemetry_events(log_path: str, limit: int = 1000) -> list[dict]:
    """Telemetry events, oldest first. A missing log is empty, not an error."""
    if not log_path or not os.path.exists(log_path):
        return []
    events: list[dict] = []
    with open(log_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
    return events[-limit:]


def _new_session_id() -> str:
    return uuid.uuid4().hex[:12]


class TelemetryRecorder:
    """Consent-gated writer of telemetry events (local JSONL only).

    Every method is a no-op returning ``(event, False)`` while the
    user has not opted in — the event dict is still built and
    returned, so a caller can report it in memory without
    persisting it. Recording never raises: a telemetry log that
    cannot be written must not hide the error it was recording.
    """

    def __init__(self, log_path: str | None = None,
                 consent_path: str | None = None):
        self.log_path = log_path or DEFAULT_TELEMETRY_LOG
        self.consent_path = consent_path or DEFAULT_TELEMETRY_CONSENT_FILE

    @property
    def enabled(self) -> bool:
        """Fresh consent check on every call — revocation is immediate."""
        return is_telemetry_enabled(self.consent_path)

    def _append(self, event: dict) -> tuple[dict, bool]:
        if not self.enabled:
            return {**event, "collected": False}, False
        try:
            parent = os.path.dirname(self.log_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({**event, "collected": True},
                                        ensure_ascii=False) + "\n")
        except OSError:
            return {**event, "collected": False}, False
        return {**event, "collected": True}, True

    def start_session(self, component: str = "assistant") -> tuple[str, bool]:
        """Mark a session start. Returns ``(session_id, collected)``."""
        session_id = _new_session_id()
        _, collected = self._append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "kind": "session_start",
            "session_id": session_id,
            "component": sanitize_record_text(component),
        })
        return session_id, collected

    def end_session(self, session_id: str, status: str = "clean",
                    component: str = "assistant") -> tuple[dict, bool]:
        """Mark a session end: ``status`` is ``"clean"`` or ``"crashed"``."""
        if status not in ("clean", "crashed"):
            raise ValueError(
                "session end status must be 'clean' or 'crashed'")
        return self._append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "kind": "session_end",
            "session_id": session_id,
            "component": sanitize_record_text(component),
            "status": status,
        })

    def record_error(self, component: str, error_type: str,
                     message: str = "", stack_hash: str | None = None,
                     session_id: str | None = None) -> tuple[dict, bool]:
        """One structured error record. Never stores user input,
        file paths with usernames, or secrets — see
        :func:`sanitize_record_text`."""
        event: dict = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "kind": "error",
            "component": sanitize_record_text(component),
            "error_type": sanitize_record_text(error_type)[:64],
            "message": sanitize_record_text(message),
        }
        if stack_hash:
            event["stack_hash"] = str(stack_hash)[:16]
        if session_id:
            event["session_id"] = session_id
        return self._append(event)

    def record_exception(self, component: str, exc: BaseException,
                         session_id: str | None = None) -> tuple[dict, bool]:
        """Record a live exception: type + scrubbed message + stack hash."""
        return self.record_error(
            component, type(exc).__name__, str(exc),
            stack_hash=stack_hash_for_exception(exc),
            session_id=session_id)

    def record_crash(self, component: str, exit_code: int,
                     command: list[str] | None = None,
                     error: str = "",
                     session_id: str | None = None) -> tuple[dict, bool]:
        """One crash record — the supervisor's view of a crash.

        ``command`` is the supervised program (e.g. ``["main.py",
        "--text"]``), never user input. Called by
        :func:`peter.reliability.run_supervised` when a recorder is
        passed; the consent check lives here, so the supervisor
        stays unconditional.
        """
        event: dict = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "kind": "crash",
            "component": sanitize_record_text(component),
            "error_type": "ProcessExit",
            "exit_code": int(exit_code),
            "message": sanitize_record_text(error),
        }
        if command:
            event["command"] = [sanitize_record_text(str(part))
                                for part in command]
        if session_id:
            event["session_id"] = session_id
        return self._append(event)

    def record_recovery(self, component: str, restarts: int,
                        session_id: str | None = None) -> tuple[dict, bool]:
        """The supervisor brought the process back after a crash.

        Recorded on a clean exit that follows one or more restarts —
        the recovery half of the crash story, so a crash that was
        recovered from is distinguishable from one that gave up.
        """
        event: dict = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "kind": "recovery",
            "component": sanitize_record_text(component),
            "restarts": int(restarts),
        }
        if session_id:
            event["session_id"] = session_id
        return self._append(event)

    @contextmanager
    def session(self, component: str = "assistant"):
        """Session start/end around a block of work.

        Ends ``"clean"`` when the block returns, ``"crashed"`` (and
        records the exception) when it raises — the exception is
        re-raised, never swallowed. Yields the session id.
        """
        session_id, _ = self.start_session(component)
        try:
            yield session_id
        except BaseException as exc:  # noqa: BLE001 - the session must be marked crashed for any failure, then re-raised
            self.record_exception(component, exc, session_id=session_id)
            self.end_session(session_id, status="crashed",
                             component=component)
            raise
        else:
            self.end_session(session_id, status="clean",
                             component=component)


# --- Crash-free rate ----------------------------------------------------


def crash_free_rate(events: list[dict]) -> dict:
    """Crash-free rate from session markers — or why there is none yet.

    A session is *closed* when it has a ``session_end`` event, or
    when a later session started (superseded without ending = the
    process died without a clean exit). The newest session with no
    end marker is *in progress* and is excluded — it has not
    decided yet. A closed session is clean only when it ended
    ``"clean"`` AND carries no crash event.

    Returns ``{"sessions", "closed", "clean", "crashed",
    "in_progress", "rate", "target", "target_met", "note"}``.
    ``rate`` is ``None`` with no closed sessions (never 0% or
    100% from no data), and ``target_met`` is ``None`` until
    :data:`MIN_SESSIONS_FOR_TARGET` sessions have closed — the
    99%+ target is NOT MET until it is measured over real sessions.
    """
    sessions: dict[str, dict] = {}
    order: list[str] = []
    unattributed_crashes = 0
    for event in events:
        kind = event.get("kind")
        session_id = event.get("session_id")
        if kind == "crash" and not session_id:
            unattributed_crashes += 1
        if not session_id:
            continue
        entry = sessions.setdefault(
            session_id, {"has_end": False, "end_status": None,
                         "has_crash": False})
        if session_id not in order:
            order.append(session_id)
        if kind == "session_end":
            entry["has_end"] = True
            entry["end_status"] = event.get("status")
        elif kind == "crash":
            entry["has_crash"] = True
    closed = 0
    clean = 0
    crashed = 0
    in_progress = 0
    for index, session_id in enumerate(order):
        entry = sessions[session_id]
        is_last = index == len(order) - 1
        if not entry["has_end"] and is_last:
            in_progress += 1  # still running — not decided yet
            continue
        closed += 1
        if entry["has_end"] and entry["end_status"] == "clean" \
                and not entry["has_crash"]:
            clean += 1
        else:
            crashed += 1
    rate = round(clean / closed, 4) if closed else None
    if rate is None:
        target_met = None
        note = ("No closed sessions recorded yet — run opted-in "
                "sessions and the crash-free rate appears here.")
    elif closed < MIN_SESSIONS_FOR_TARGET:
        target_met = None
        note = (f"Only {closed} closed session(s) so far — the 99%+ "
                f"target verdict needs {MIN_SESSIONS_FOR_TARGET}; "
                "the rate below is preliminary, not a verdict.")
    else:
        target_met = rate >= TARGET_CRASH_FREE_RATE
        note = None
    return {
        "sessions": len(order),
        "closed": closed,
        "clean": clean,
        "crashed": crashed,
        "in_progress": in_progress,
        "unattributed_crashes": unattributed_crashes,
        "rate": rate,
        "target": TARGET_CRASH_FREE_RATE,
        "target_met": target_met,
        "note": note,
    }


def summarize_telemetry(log_path: str | None = None) -> dict:
    """Telemetry summary: sessions, crash-free rate, error tracking.

    Error tracking aggregates recorded errors by type and by stack
    hash (top 5 of each) — repeat crashes group together without
    any record ever holding user data. An empty log reports zeros
    and ``rate: None``, never an invented rate.
    """
    path = log_path or DEFAULT_TELEMETRY_LOG
    events = read_telemetry_events(path)
    rate = crash_free_rate(events)
    by_type: dict[str, int] = {}
    by_hash: dict[str, int] = {}
    by_component: dict[str, int] = {}
    recoveries = 0
    for event in events:
        kind = event.get("kind")
        if kind == "error" or kind == "crash":
            error_type = str(event.get("error_type") or "unknown")
            by_type[error_type] = by_type.get(error_type, 0) + 1
            stack_hash = event.get("stack_hash")
            if stack_hash:
                by_hash[str(stack_hash)] = \
                    by_hash.get(str(stack_hash), 0) + 1
            component = str(event.get("component") or "unknown")
            by_component[component] = by_component.get(component, 0) + 1
        elif kind == "recovery":
            recoveries += 1
    top_hashes = sorted(by_hash.items(), key=lambda item: -item[1])[:5]
    return {
        "log_file": path,
        "events": len(events),
        "crash_free": rate,
        "errors_by_type": dict(
            sorted(by_type.items(), key=lambda item: -item[1])),
        "errors_by_component": dict(
            sorted(by_component.items(), key=lambda item: -item[1])),
        "top_stack_hashes": [{"stack_hash": h, "count": c}
                             for h, c in top_hashes],
        "recoveries": recoveries,
    }


def format_summary(summary: dict) -> str:
    """Human-readable telemetry summary."""
    rate = summary["crash_free"]
    lines = [f"Telemetry events recorded: {summary['events']}"]
    if rate["closed"]:
        lines.append(
            f"Crash-free sessions: {rate['clean']}/{rate['closed']} "
            f"(rate {rate['rate']})"
            + (f", {rate['in_progress']} in progress" if rate["in_progress"]
               else "")
            + (f", {rate['unattributed_crashes']} supervisor crash(es) "
               "outside any session" if rate["unattributed_crashes"] else "")
            + ".")
        if rate["target_met"] is True:
            lines.append("Target 99%+ crash-free: MET "
                         f"({rate['closed']} closed sessions).")
        elif rate["target_met"] is False:
            lines.append("Target 99%+ crash-free: NOT MET "
                         f"({rate['closed']} closed sessions).")
        else:
            lines.append("Target 99%+ crash-free: not measured yet — "
                         f"needs {MIN_SESSIONS_FOR_TARGET} closed "
                         f"sessions ({rate['closed']} so far).")
    else:
        lines.append("Crash-free sessions: no closed sessions recorded yet.")
    if rate.get("note"):
        lines.append(rate["note"])
    if summary["errors_by_type"]:
        lines.append("Errors by type: " + ", ".join(
            f"{name}×{count}"
            for name, count in summary["errors_by_type"].items()))
    else:
        lines.append("Errors recorded: none.")
    if summary["top_stack_hashes"]:
        lines.append("Top crash groups (stack hash): " + ", ".join(
            f"{row['stack_hash']}×{row['count']}"
            for row in summary["top_stack_hashes"]))
    if summary["recoveries"]:
        lines.append(f"Supervisor recoveries: {summary['recoveries']}.")
    return "\n".join(lines)

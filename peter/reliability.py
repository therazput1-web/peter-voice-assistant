"""Crash recovery + API rate-limit management (Phase 8, 3I.69 / 3I.71).

Two small, honest pieces of production reliability:

* :class:`RateLimitTracker` — per-provider rate-limit state. It
  records 429 / "rate limit" responses (with any ``Retry-After``
  the provider gave) and answers "how long must I wait before
  calling this provider again". It never invents a limit: a provider
  with no recorded 429 has no wait. :class:`peter.providers.ProviderRouter`
  feeds it from real provider errors (see ``providers.py``).
* :func:`run_supervised` — restart-on-crash supervisor for the
  assistant loop and the dashboard. A child that exits non-zero is
  logged to a JSONL crash log and restarted with exponential
  backoff (1s, 2s, 4s, … capped at 60s) up to ``max_restarts``
  times; then it stops and says so. A child that cannot even start
  (bad path, missing interpreter) is a configuration error, not a
  crash — it is logged once and NOT restarted, because restarting
  it would fail the same way forever. ``main.py run-supervised``
  is the CLI front end.

Crash-reporting consent (PETER 4.1 P2 item 55): crash logs are
collected ONLY when the user has explicitly opted in —
:func:`is_crash_reporting_enabled` (default OFF: no consent file
means no collection) and :func:`set_crash_reporting_opt_in`
(recorded in ``~/.peter/crash_reporting_consent.json``, mode
0600). ``run_supervised`` consults that flag unless the caller
passes ``crash_reporting_opt_in`` explicitly. Two honest limits:

* the flag gates LOCAL collection only. There is NO reporting
  endpoint and nothing is ever sent anywhere — "sent" does not
  exist yet. Any future endpoint must ask for consent again
  before a single byte leaves the machine.
* :func:`record_crash` itself is the low-level writer and stays
  ungated: it writes exactly what its caller asked it to write.
  The consent check belongs to the caller — use
  :func:`record_crash_if_consented` or ``run_supervised`` —
  because test harnesses (``scripts/soak.py``) record their own
  crash samples deliberately and must not be silently gated.
"""

from __future__ import annotations

import json
import os
import subprocess
import time

#: Backoff between restarts: base * 2**attempt, capped here.
DEFAULT_BACKOFF_BASE_S = 1.0
DEFAULT_BACKOFF_MAX_S = 60.0
DEFAULT_MAX_RESTARTS = 3

#: Where the crash log lives by default (local-only, never in the repo).
DEFAULT_CRASH_LOG = os.path.expanduser("~/.peter/crashes.jsonl")

#: Where the crash-reporting opt-in lives (local-only, mode 0600).
#: A missing file, a corrupt file, or ``{"enabled": false}`` all
#: mean the same thing: NOT opted in. Opt-in is explicit only.
DEFAULT_CRASH_CONSENT_FILE = os.path.expanduser(
    "~/.peter/crash_reporting_consent.json")


def is_crash_reporting_enabled(consent_path: str | None = None) -> bool:
    """True only when the user has explicitly opted in (item 55).

    Default OFF: a missing consent file is NOT consent, and neither
    is a corrupt one. The flag is read fresh on every call, so the
    user can revoke it at any time by deleting the file or opting
    out — the next crash is then not collected.
    """
    path = consent_path or DEFAULT_CRASH_CONSENT_FILE
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("enabled") is True


def set_crash_reporting_opt_in(enabled: bool,
                               consent_path: str | None = None) -> bool:
    """Record the user's crash-reporting choice. False on failure.

    The file is written mode 0600 (owner read/write only). Passing
    ``False`` opts out again — collection stops from the next crash.
    """
    path = consent_path or DEFAULT_CRASH_CONSENT_FILE
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"enabled": bool(enabled)}, handle)
        os.chmod(path, 0o600)
        return True
    except OSError:
        return False


def crash_reporting_status(consent_path: str | None = None) -> dict:
    """One honest row describing crash reporting as it stands today."""
    path = consent_path or DEFAULT_CRASH_CONSENT_FILE
    return {
        "opted_in": is_crash_reporting_enabled(path),
        "consent_file": path,
        # No endpoint exists: "reporting" today is a local log file
        # only. Nothing leaves the machine, and that must be stated
        # wherever this status is shown.
        "reporting": "local-only — no reporting endpoint exists, "
                     "nothing is sent anywhere",
    }


class RateLimitTracker:
    """Per-provider 429 state. Clock is injectable for tests."""

    def __init__(self, clock: callable = time.monotonic):
        self._clock = clock
        #: provider -> {"limited_until": float, "hits": int,
        #:              "last_retry_after": float | None}
        self._state: dict[str, dict] = {}

    def record_429(self, provider: str, retry_after: float | None = None,
                   now: float | None = None) -> None:
        """A 429 (or rate-limit error) from ``provider``.

        ``retry_after`` is the provider's own Retry-After value in
        seconds when one was given; otherwise a conservative 60 s
        is used. A later 429 extends the wait; it never shortens it
        below what is already recorded unless the provider says so.
        """
        now = self._clock() if now is None else now
        wait = float(retry_after) if retry_after is not None else 60.0
        if wait < 0:
            wait = 0.0
        entry = self._state.setdefault(
            provider, {"limited_until": now, "hits": 0,
                       "last_retry_after": None})
        entry["limited_until"] = max(entry["limited_until"], now + wait)
        entry["hits"] += 1
        entry["last_retry_after"] = wait

    def record_success(self, provider: str) -> None:
        """A successful call clears the limit for ``provider``."""
        self._state.pop(provider, None)

    def wait_seconds(self, provider: str,
                     now: float | None = None) -> float:
        """Seconds to wait before calling ``provider`` again (0 = go)."""
        now = self._clock() if now is None else now
        entry = self._state.get(provider)
        if not entry:
            return 0.0
        return max(0.0, entry["limited_until"] - now)

    def is_limited(self, provider: str, now: float | None = None) -> bool:
        return self.wait_seconds(provider, now=now) > 0

    def status(self, now: float | None = None) -> dict:
        """One row per limited provider: hits + seconds remaining."""
        now = self._clock() if now is None else now
        return {
            provider: {"hits": entry["hits"],
                       "wait_seconds": round(self.wait_seconds(provider, now), 1),
                       "last_retry_after": entry["last_retry_after"]}
            for provider, entry in self._state.items()
            if self.wait_seconds(provider, now=now) > 0
        }


# --- Crash log ---------------------------------------------------------


def record_crash(log_path: str, command: list[str], exit_code: int,
                 attempt: int, error: str = "") -> dict:
    """Append one crash entry to the JSONL crash log. Never raises:
    a crash log that cannot be written must not hide the crash."""
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "command": list(command),
        "exit_code": exit_code,
        "attempt": attempt,
        "error": error,
    }
    try:
        parent = os.path.dirname(log_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return entry


def record_crash_if_consented(log_path: str, command: list[str],
                              exit_code: int, attempt: int, error: str = "",
                              *, opted_in: bool | None = None,
                              consent_path: str | None = None
                              ) -> tuple[dict, bool]:
    """Record a crash only when the user opted in (item 55).

    ``opted_in`` overrides the consent file when given; otherwise
    the flag file is consulted (default OFF). Returns
    ``(entry, collected)``: ``collected`` is False — and nothing is
    written — when the user has not opted in. The entry itself is
    still built and returned, so the caller can report the crash
    in-memory (e.g. in a supervisor result) without persisting it.
    """
    collect = opted_in if opted_in is not None \
        else is_crash_reporting_enabled(consent_path)
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "command": list(command),
        "exit_code": exit_code,
        "attempt": attempt,
        "error": error,
        "collected": bool(collect),
    }
    if not collect:
        return entry, False
    try:
        parent = os.path.dirname(log_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return entry, True


def read_crashes(log_path: str, limit: int = 50) -> list[dict]:
    """Crash entries, newest last. A missing log is empty, not an error."""
    if not log_path or not os.path.exists(log_path):
        return []
    entries: list[dict] = []
    with open(log_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
    return entries[-limit:]


# --- Supervisor --------------------------------------------------------


def backoff_delay(attempt: int, base: float = DEFAULT_BACKOFF_BASE_S,
                  maximum: float = DEFAULT_BACKOFF_MAX_S) -> float:
    """Delay before restart number ``attempt`` (0-based): base * 2**n,
    capped at ``maximum``. Deterministic — no jitter, so a restart
    sequence is reproducible in tests and in the log."""
    return min(maximum, base * (2 ** attempt))


def run_supervised(command: list[str], *, max_restarts: int = DEFAULT_MAX_RESTARTS,
                   backoff_base: float = DEFAULT_BACKOFF_BASE_S,
                   backoff_max: float = DEFAULT_BACKOFF_MAX_S,
                   crash_log: str | None = None,
                   sleep: callable = time.sleep,
                   run: callable = subprocess.run,
                   crash_reporting_opt_in: bool | None = None,
                   consent_path: str | None = None) -> dict:
    """Run ``command``; restart it on non-zero exit with backoff.

    Returns ``{"exit_code", "restarts", "crashes", "gave_up"}``.
    ``restarts`` counts restarts actually performed; ``gave_up`` is
    True when the child still failed after ``max_restarts`` restarts.
    A clean exit (0) stops the loop at once with ``gave_up`` False.
    A child that cannot start (OSError from the runner) is logged
    once and NOT restarted.

    Crash-reporting consent (item 55): the crash LOG is written
    only when the user opted in. ``crash_reporting_opt_in`` forces
    the choice when given; otherwise the consent flag file is
    consulted (default OFF — a missing file means no collection).
    Opting out does NOT change supervision: restarts, exit codes
    and ``gave_up`` behave identically, and the returned
    ``"crashes"`` list still reports each crash in memory for this
    run — only the persistent log file is gated. That is the whole
    point of the flag: the log file is the collection.
    """
    log_path = crash_log or DEFAULT_CRASH_LOG
    collect = crash_reporting_opt_in if crash_reporting_opt_in is not None \
        else is_crash_reporting_enabled(consent_path)
    restarts = 0
    crashes: list[dict] = []
    while True:
        try:
            result = run(command)
            exit_code = getattr(result, "returncode", 0)
        except OSError as exc:
            entry, _ = record_crash_if_consented(
                log_path, command, -1, restarts,
                error=f"could not start: {exc}", opted_in=collect)
            crashes.append(entry)
            return {"exit_code": -1, "restarts": restarts,
                    "crashes": crashes, "gave_up": True,
                    "error": f"could not start: {exc}"}
        if exit_code == 0:
            return {"exit_code": 0, "restarts": restarts,
                    "crashes": crashes, "gave_up": False}
        entry, _ = record_crash_if_consented(
            log_path, command, exit_code, restarts,
            error=f"exited with code {exit_code}", opted_in=collect)
        crashes.append(entry)
        if restarts >= max_restarts:
            return {"exit_code": exit_code, "restarts": restarts,
                    "crashes": crashes, "gave_up": True}
        delay = backoff_delay(restarts, base=backoff_base, maximum=backoff_max)
        sleep(delay)
        restarts += 1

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
import logging
import os
import sqlite3
import subprocess
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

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

    def __init__(self, clock: Callable[[], float] = time.monotonic):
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
                   sleep: Callable[[float], None] = time.sleep,
                   run: Callable[..., Any] = subprocess.run,
                   crash_reporting_opt_in: bool | None = None,
                   consent_path: str | None = None,
                   telemetry=None) -> dict:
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

    Telemetry (PETER 5.0 Phase 1, item 1.10): ``telemetry`` is an
    optional :class:`peter.telemetry.TelemetryRecorder` (duck-typed:
    any object with ``record_crash`` / ``record_recovery``). Each
    crash is forwarded to it as a structured telemetry crash event
    and a clean exit after restarts as a recovery event. The
    recorder checks its OWN consent flag (default OFF), so passing
    it changes nothing for a user who has not opted into telemetry
    — and a telemetry failure never breaks supervision: every call
    is guarded.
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
            _telemetry_crash(telemetry, command, -1,
                             f"could not start: {exc}")
            return {"exit_code": -1, "restarts": restarts,
                    "crashes": crashes, "gave_up": True,
                    "error": f"could not start: {exc}"}
        if exit_code == 0:
            if restarts:
                _telemetry_recovery(telemetry, restarts)
            return {"exit_code": 0, "restarts": restarts,
                    "crashes": crashes, "gave_up": False}
        entry, _ = record_crash_if_consented(
            log_path, command, exit_code, restarts,
            error=f"exited with code {exit_code}", opted_in=collect)
        crashes.append(entry)
        _telemetry_crash(telemetry, command, exit_code,
                         f"exited with code {exit_code}")
        if restarts >= max_restarts:
            return {"exit_code": exit_code, "restarts": restarts,
                    "crashes": crashes, "gave_up": True}
        delay = backoff_delay(restarts, base=backoff_base, maximum=backoff_max)
        sleep(delay)
        restarts += 1


def _telemetry_crash(telemetry, command: list[str], exit_code: int,
                     error: str) -> None:
    """Forward one crash to the telemetry recorder, if any.

    Guarded: telemetry must never break supervision, so any failure
    (no recorder, no method, a write error) is swallowed. The
    recorder itself enforces its consent flag.
    """
    if telemetry is None:
        return
    try:
        telemetry.record_crash("supervisor", exit_code,
                               command=list(command), error=error)
    except Exception:  # noqa: BLE001 - DELIBERATE broad: telemetry is an injected recorder; ANY recorder failure must be swallowed so supervision never breaks (pinned by test_broken_telemetry_never_breaks_supervision)
        log.debug("telemetry crash record failed", exc_info=True)


def _telemetry_recovery(telemetry, restarts: int) -> None:
    """Forward a supervisor recovery (clean exit after restarts)."""
    if telemetry is None:
        return
    try:
        telemetry.record_recovery("supervisor", restarts)
    except Exception:  # noqa: BLE001 - DELIBERATE broad: same rule as record_crash above — an injected recorder must never break supervision
        log.debug("telemetry recovery record failed", exc_info=True)


# ----------------------------------------------------------------------
# Database integrity checks + corruption recovery (PETER 4.1 P9
# items 173, 174, 175). Wiring: a startup check (called from
# ``main.py`` before the Assistant starts), a ``db check`` CLI
# command, and DurableScheduler jobs ("db-integrity-check",
# "backup", "retention-purge") executed by
# :func:`run_due_maintenance_jobs` on startup.
# ----------------------------------------------------------------------

#: DurableScheduler job name for the recurring integrity check.
INTEGRITY_JOB_NAME = "db-integrity-check"
#: DurableScheduler job name for the recurring retention purge.
RETENTION_JOB_NAME = "retention-purge"
#: Default hours between scheduled integrity checks.
DEFAULT_INTEGRITY_INTERVAL_HOURS = 24


def _now_s(now: str | None = None) -> str:
    return now or time.strftime("%Y-%m-%d %H:%M:%S")


def _add_hours(now_s: str, hours: float) -> str:
    import datetime as _dt

    now_dt = _dt.datetime.strptime(now_s, "%Y-%m-%d %H:%M:%S")
    return (now_dt + _dt.timedelta(hours=hours)).strftime(
        "%Y-%m-%d %H:%M:%S")


def _pending_job(store, name: str) -> dict | None:
    """The pending DurableScheduler job called ``name``, if any."""
    for job in store.due_jobs("9999-12-31 23:59:59"):
        if job["name"] == name and job["status"] == "pending":
            return job
    return None


def _schedule_recurring(store, name: str, kind: str,
                        interval_hours: float, now_s: str,
                        payload: dict | None = None) -> dict:
    """Register a recurring maintenance job, idempotently.

    First run is due immediately (``run_at`` = ``now_s``); later
    runs are scheduled by :func:`run_due_maintenance_jobs` after
    each successful run. A second call returns the pending job
    instead of stacking a duplicate.
    """
    from .scheduler import DurableScheduler

    existing = _pending_job(store, name)
    if existing is not None:
        return {"job_id": existing["id"], "name": name,
                "run_at": existing["run_at"],
                "interval_hours": interval_hours}
    body = {"kind": kind, "interval_hours": interval_hours}
    body.update(payload or {})
    job_id = DurableScheduler(store).schedule(name, now_s, body)
    return {"job_id": job_id, "name": name, "run_at": now_s,
            "interval_hours": interval_hours}


def schedule_integrity_check(store, interval_hours: float = DEFAULT_INTEGRITY_INTERVAL_HOURS,
                             now: str | None = None) -> dict:
    """Register the recurring DB integrity check (item 174).

    Returns ``{"job_id", "name", "run_at", "interval_hours"}``.
    """
    return _schedule_recurring(store, INTEGRITY_JOB_NAME,
                               "db-integrity-check", interval_hours,
                               _now_s(now))


def schedule_retention_purge(store, policy: dict | None = None,
                             now: str | None = None) -> dict:
    """Register the recurring retention purge (item 182).

    The interval comes from the policy (``purge_interval_hours``,
    default 24h); the policy itself is stored on the job payload so
    the runner enforces exactly what was configured.
    """
    from .privacy import load_retention_policy

    policy = load_retention_policy(policy)
    return _schedule_recurring(
        store, RETENTION_JOB_NAME, "retention-purge",
        policy["purge_interval_hours"], _now_s(now),
        {"policy": policy})


def _append_recovery_log(profile_dir: str | None, line: str) -> None:
    """Append one timestamped line to ``<profile>/recovery.log``.

    Best-effort: a log that cannot be written must never break the
    recovery itself. The log is the permanent record of exactly
    what a recovery did (restore vs rebuild, which backup, what
    was quarantined).
    """
    if not profile_dir:
        return
    try:
        os.makedirs(profile_dir, exist_ok=True)
        path = os.path.join(profile_dir, "recovery.log")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(
                f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {line}\n")
    except OSError:
        pass


def recover_corrupt_store(db_path: str, backup_root: str | None = None,
                          profile_dir: str | None = None) -> dict:
    """Recover a corrupt database file (item 173).

    ``db_path`` is the corrupt file — callers pass a corrupted COPY
    in tests, never the live DB, unless the live DB is genuinely
    corrupt (startup recovery). Steps:

    1. The corrupt file is quarantined (renamed to
       ``peter.db.corrupt-<stamp>`` next to it) — never deleted
       outright, so the damage stays inspectable.
    2. The latest VERIFIED backup under ``backup_root`` is restored
       (``verify_backup`` must pass; a tampered backup is skipped
       and recorded, never restored).
    3. With no verified backup, an empty store is rebuilt from the
       schema (``PeterStore`` creates it) — Peter starts again
       instead of crashing on a corrupt DB.

    The restored/rebuilt store is integrity-checked before this
    returns. Returns ``{"action", "ok", "backup", "quarantined",
    "skipped_backups", "notes", "integrity"}`` where ``action`` is
    ``"restored_from_backup"`` or ``"rebuilt_empty"``. Never raises
    for a missing/corrupt input: failures are reported in the dict.
    """
    from .backup import (default_backup_root, list_backups,
                         restore_backup)
    from .store import PeterStore

    root = backup_root or default_backup_root()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    quarantined = f"{db_path}.corrupt-{stamp}"
    notes: list[str] = []
    skipped: list[str] = []
    action = "rebuilt_empty"
    backup_used: str | None = None

    # 1. Quarantine the corrupt file (and its stale WAL sidecars,
    # which belong to the corrupt generation, not the restored one).
    try:
        if os.path.exists(db_path):
            os.rename(db_path, quarantined)
            notes.append(f"quarantined corrupt database to {quarantined}")
        for suffix in ("-wal", "-shm"):
            sidecar = db_path + suffix
            if os.path.exists(sidecar):
                os.remove(sidecar)
    except OSError as exc:
        return {"action": "failed", "ok": False, "backup": None,
                "quarantined": None, "skipped_backups": skipped,
                "notes": [f"could not quarantine corrupt database: {exc}"],
                "integrity": {"ok": False, "result": "quarantine failed",
                              "errors": [str(exc)]}}

    # 2. Restore the latest verified backup, if one exists.
    for candidate in list_backups(root):
        if not candidate["ok"]:
            skipped.append(candidate["path"])
            notes.append(
                f"skipped backup {candidate['path']}: failed verification "
                f"({'; '.join(candidate['problems'])})")
            continue
        try:
            restore_backup(candidate["path"], db_path,
                           profile_dir=profile_dir)
            backup_used = candidate["path"]
            action = "restored_from_backup"
            notes.append(f"restored from verified backup {backup_used}")
            break
        except (OSError, ValueError) as exc:
            skipped.append(candidate["path"])
            notes.append(
                f"skipped backup {candidate['path']}: restore failed ({exc})")
    if backup_used is None:
        notes.append("no verified backup available; rebuilding an empty store")

    # 3. Rebuild when nothing was restored, then verify.
    store = None
    try:
        store = PeterStore(db_path)
        integrity = store.integrity_check()
    except (OSError, sqlite3.Error, ValueError) as exc:
        # A corrupt DB fails here; a sealed DB whose key is gone
        # fails here too (ValueError) — report, don't crash.
        integrity = {"ok": False, "result": "unreadable",
                     "errors": [str(exc)]}
    finally:
        if store is not None:
            try:
                store.close()
            except (AttributeError, RuntimeError):
                log.debug("store close failed during recovery", exc_info=True)
    ok = bool(integrity.get("ok"))
    if not ok:
        action = "failed"
        notes.append(
            f"recovered store failed its integrity check: "
            f"{integrity.get('result')}")
    report = {"action": action, "ok": ok, "backup": backup_used,
              "quarantined": quarantined if os.path.exists(quarantined) else None,
              "skipped_backups": skipped, "notes": notes,
              "integrity": integrity}
    _append_recovery_log(
        profile_dir,
        f"recover {db_path}: action={action} ok={ok} "
        f"backup={backup_used or '-'} quarantined={report['quarantined'] or '-'} "
        f"notes={'; '.join(notes)}")
    return report


def check_store_on_startup(db_path: str | None = None,
                           backup_root: str | None = None,
                           profile_dir: str | None = None) -> dict:
    """Startup integrity check (item 174) with corruption recovery
    (item 173). Returns ``{"status", "db_path", "integrity",
    "recovery"}`` where ``status`` is:

    - ``"ok"`` — the store opened and ``integrity_check`` passed.
    - ``"no_database"`` — no ``peter.db`` exists yet (a fresh
      install; the store is created on first use).
    - ``"key_missing"`` — the sealed live store exists but the
      device key file is gone (PETER 6.0 Phase 2, G1). This is
      NOT corruption and is NOT recovered: the sealed file is
      left exactly where it is, so restoring the key file later
      recovers everything. No quarantine, no rebuild — a rebuild
      would destroy the only copy of the data.
    - ``"recovered"`` — corruption was found and
      :func:`recover_corrupt_store` restored or rebuilt the store.
    - ``"failed"`` — corruption was found but recovery failed;
      ``recovery`` / ``integrity`` say why. Never raises: startup
      must not die because the check died.
    """
    from .store import PeterStore, default_db_path

    path = db_path or default_db_path()
    if not os.path.exists(path):
        return {"status": "no_database", "db_path": path,
                "integrity": {"ok": False, "result": "missing file",
                              "errors": [f"no such database file: {path}"]},
                "recovery": None}
    store = None
    key_missing = False
    try:
        store = PeterStore(path)
        try:
            store.checkpoint("TRUNCATE")
        except sqlite3.Error:
            pass  # checkpoint is best-effort; the check still runs
        integrity = store.integrity_check()
    except ValueError as exc:
        # A sealed store whose device key is gone is NOT
        # corruption: the sealed file is intact and must stay
        # exactly where it is, so restoring the key file later
        # recovers everything. Any other ValueError (a tampered
        # envelope, an unrecognized file) IS corruption and goes
        # through recovery below.
        if "device key is missing" in str(exc):
            key_missing = True
            integrity = {"ok": False, "result": "key_missing",
                         "errors": [str(exc)]}
        else:
            integrity = {"ok": False, "result": "unreadable",
                         "errors": [str(exc)]}
    except (OSError, sqlite3.Error) as exc:  # a corrupt DB fails open here
        integrity = {"ok": False, "result": "unreadable",
                     "errors": [str(exc)]}
    finally:
        if store is not None:
            try:
                store.close()
            except (AttributeError, RuntimeError):
                log.debug("store close failed during startup check",
                          exc_info=True)
    if integrity.get("ok"):
        return {"status": "ok", "db_path": path,
                "integrity": integrity, "recovery": None}
    if key_missing:
        return {"status": "key_missing", "db_path": path,
                "integrity": integrity, "recovery": None}
    # Corrupt (or unreadable): recover, then report the integrity
    # the recovery itself measured on its live connection (a
    # read-only re-check cannot recover a -wal sidecar copied in
    # from a backup, so it can misreport a healthy restore).
    recovery = recover_corrupt_store(path, backup_root=backup_root,
                                     profile_dir=profile_dir)
    status = "recovered" if recovery.get("ok") else "failed"
    final = recovery.get("integrity") or integrity
    return {"status": status, "db_path": path,
            "integrity": final, "recovery": recovery}


#: Env var suppressing scheduled backups (PETER 6.0 Phase 19,
#: item (b)). TEST-ONLY: set to "1" by ``tests/conftest.py`` for
#: the whole suite and by the benchmark harness
#: (``evals/benchmarks/run_benchmark.py``) for a run, so a due
#: backup job with no explicit root never writes into the live
#: ``~/.peter/backups`` mid-suite / mid-benchmark. Production never
#: sets it, so production backup behaviour is unchanged. A backup
#: job with an explicit root (the backup tests, the CLI) still
#: runs with the var set — only the fall back to the live default
#: root is suppressed (see :func:`run_due_maintenance_jobs`).
DISABLE_SCHEDULED_BACKUP_ENV_VAR = "PETER_DISABLE_SCHEDULED_BACKUP"


def scheduled_backup_disabled() -> bool:
    """True when the test-only scheduled-backup suppression is on.

    Accepts the usual truthy spellings ("1", "true", "yes", "on",
    case-insensitive); anything else — including unset — means
    scheduled backups run normally.
    """
    return os.environ.get(
        DISABLE_SCHEDULED_BACKUP_ENV_VAR, ""
    ).strip().lower() in ("1", "true", "yes", "on")


def run_due_maintenance_jobs(store, now: str | None = None,
                             backup_root: str | None = None) -> list[dict]:
    """Run due DurableScheduler maintenance jobs (items 174/175/182).

    Dispatches on the job ``name`` (the payload ``kind`` matches it):

    - ``"backup"`` — :func:`peter.backup.run_backup_job`.
    - ``"db-integrity-check"`` — ``store.integrity_check()`` on the
      live connection; a failed check is recorded on the job (the
      job outcome is ``"failed"`` with the errors) but does NOT
      restore anything mid-run — recovery belongs to startup
      (:func:`check_store_on_startup`), where the store can be
      safely closed first.
    - ``"retention-purge"`` — ``store.purge_expired`` with the
      policy stored on the job payload.

    Each job is marked ``done`` or ``failed`` (with the error) via
    ``store.mark_job``; a bad job never blocks the rest. A job that
    ran ``done`` is rescheduled ``interval_hours`` later (from
    ``now``), so the schedule is recurring. A failed job is NOT
    rescheduled — it stays failed for inspection instead of
    retrying forever. Returns the jobs that ran, each with
    ``"outcome"`` and its result (``"backup"``, ``"integrity"`` or
    ``"purged"``). Jobs of other kinds (reminders, …) are left
    alone for their own handler.

    Scheduled-backup suppression (PETER 6.0 Phase 19, item (b)):
    when :func:`scheduled_backup_disabled` is true and a due backup
    job has no explicit root anywhere (neither its payload nor the
    ``backup_root`` argument names one), the job would fall back to
    the live ``~/.peter/backups`` — it is SKIPPED instead: left
    pending (not marked done or failed, not rescheduled) and
    reported with ``"outcome": "skipped"``. A test run must never
    write into the real backups dir — a 24 h backup fired mid-suite
    in Phase 18 exactly that way — while a job with an explicit
    (temp) root still runs, so the backup tests are unaffected.
    """
    from .backup import BACKUP_JOB_NAME, run_backup_job

    now_s = _now_s(now)
    ran: list[dict] = []
    for job in store.due_jobs(now_s):
        name = job["name"]
        if name not in (BACKUP_JOB_NAME, INTEGRITY_JOB_NAME, RETENTION_JOB_NAME):
            continue
        try:
            payload = json.loads(job.get("payload") or "{}")
        except ValueError:
            payload = {}
        try:
            if name == BACKUP_JOB_NAME:
                effective_root = payload.get("backup_root") or backup_root
                if effective_root is None and scheduled_backup_disabled():
                    # PETER 6.0 Phase 19 (b): test-only suppression.
                    # No explicit root means run_backup_job would
                    # fall back to the live ~/.peter/backups. Leave
                    # the job pending — do not mark it, do not
                    # reschedule it — and report the skip so the
                    # suppression is visible, not silent.
                    ran.append({
                        **job,
                        "outcome": "skipped",
                        "reason": (
                            "scheduled backup suppressed by "
                            f"{DISABLE_SCHEDULED_BACKUP_ENV_VAR}: "
                            "no explicit backup root, refusing to "
                            "write into the live ~/.peter/backups"
                        ),
                    })
                    continue
                result = run_backup_job(
                    store, backup_root=effective_root,
                    encrypted=bool(payload.get("encrypted", False)))
                outcome: dict = {"backup": result}
            elif name == INTEGRITY_JOB_NAME:
                integrity = store.integrity_check()
                outcome = {"integrity": integrity}
                if not integrity.get("ok"):
                    raise ValueError(
                        "integrity check failed: "
                        + "; ".join(integrity.get("errors") or ["unknown"]))
            else:
                from .privacy import load_retention_policy

                purged = store.purge_expired(
                    now=now_s,
                    policy=load_retention_policy(payload.get("policy")))
                outcome = {"purged": purged}
            store.mark_job(job["id"], "done")
            interval = payload.get("interval_hours") or 24
            try:
                interval_f = float(interval)
            except (TypeError, ValueError):
                interval_f = 24.0
            from .scheduler import DurableScheduler

            DurableScheduler(store).schedule(
                name, _add_hours(now_s, interval_f), payload)
            ran.append({**job, "outcome": "done", **outcome})
        except Exception as exc:  # noqa: BLE001 - a bad job must not block the rest
            store.mark_job(job["id"], "failed", str(exc))
            ran.append({**job, "outcome": "failed", "error": str(exc)})
    return ran


def run_startup_checks(profile_dir: str | None = None) -> dict:
    """All P9 startup maintenance, best-effort (items 173/174/175/182).

    1. Integrity check on the store (+ recovery when corrupt).
    2. Ensure the recurring jobs exist (backup per the profile's
       backup schedule, daily integrity check, retention purge per
       the profile's retention policy).
    3. Run any maintenance jobs already due.

    Returns ``{"db_status", "integrity", "recovery", "ran", "jobs"}``.
    Never raises — every step is guarded, so a maintenance failure
    can never stop Peter starting.
    """
    from .backup import (backup_schedule_for_profile,
                         schedule_backup_job)
    from .knowledge import profile_dir as _default_profile_dir
    from .privacy import retention_policy_for_profile
    from .store import PeterStore, default_db_path

    profile = profile_dir or _default_profile_dir()
    report: dict = {"db_status": "unknown", "integrity": None,
                    "recovery": None, "ran": [], "jobs": {}}
    try:
        checked = check_store_on_startup(profile_dir=profile)
        report["db_status"] = checked["status"]
        report["integrity"] = checked["integrity"]
        report["recovery"] = checked["recovery"]
    except Exception as exc:  # noqa: BLE001 - startup must never die here
        report["db_status"] = "check_failed"
        report["recovery"] = {"action": "failed", "ok": False,
                              "notes": [f"startup check raised: {exc}"]}
    store = None
    try:
        store = PeterStore(default_db_path())
        jobs: dict = {}
        schedule = backup_schedule_for_profile(profile)
        if schedule.get("enabled"):
            jobs["backup"] = schedule_backup_job(
                store, interval_hours=schedule["interval_hours"],
                encrypted=bool(schedule.get("encrypted", False)))
        jobs["db-integrity-check"] = schedule_integrity_check(store)
        policy = retention_policy_for_profile(profile)
        jobs["retention-purge"] = schedule_retention_purge(store, policy=policy)
        report["jobs"] = jobs
        report["ran"] = run_due_maintenance_jobs(store)
    except Exception as exc:  # noqa: BLE001 - same rule as above
        report.setdefault("notes", []).append(
            f"startup maintenance raised: {exc}")
    finally:
        if store is not None:
            try:
                store.close()
            except (AttributeError, RuntimeError):
                log.debug("store close failed during startup maintenance",
                          exc_info=True)
    return report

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
                   run: callable = subprocess.run) -> dict:
    """Run ``command``; restart it on non-zero exit with backoff.

    Returns ``{"exit_code", "restarts", "crashes", "gave_up"}``.
    ``restarts`` counts restarts actually performed; ``gave_up`` is
    True when the child still failed after ``max_restarts`` restarts.
    A clean exit (0) stops the loop at once with ``gave_up`` False.
    A child that cannot start (OSError from the runner) is logged
    once and NOT restarted.
    """
    log_path = crash_log or DEFAULT_CRASH_LOG
    restarts = 0
    crashes: list[dict] = []
    while True:
        try:
            result = run(command)
            exit_code = getattr(result, "returncode", 0)
        except OSError as exc:
            entry = record_crash(log_path, command, -1, restarts,
                                 error=f"could not start: {exc}")
            crashes.append(entry)
            return {"exit_code": -1, "restarts": restarts,
                    "crashes": crashes, "gave_up": True,
                    "error": f"could not start: {exc}"}
        if exit_code == 0:
            return {"exit_code": 0, "restarts": restarts,
                    "crashes": crashes, "gave_up": False}
        entry = record_crash(log_path, command, exit_code, restarts,
                             error=f"exited with code {exit_code}")
        crashes.append(entry)
        if restarts >= max_restarts:
            return {"exit_code": exit_code, "restarts": restarts,
                    "crashes": crashes, "gave_up": True}
        delay = backoff_delay(restarts, base=backoff_base, maximum=backoff_max)
        sleep(delay)
        restarts += 1

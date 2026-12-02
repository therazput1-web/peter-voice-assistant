"""PIN hashing + unlock sessions (Phase 1, S5.4 / S-01).

The old PIN was an unsalted SHA-256 of a 4–6 digit number — offline
brute-forceable in seconds if the config leaked. PINs are now stored
as a salted, memory-hard hash:

- Argon2id when ``argon2-cffi`` is installed (``pip install
  "peter-voice-assistant[security]"``), else
- scrypt from the standard library (``n=2**14, r=8, p=1``).

Both are encoded in one versioned format (``$argon2id$…`` /
``$scrypt$…``) so the verifier can tell them apart from the legacy
unsalted SHA-256 hex, which is still ACCEPTED (so existing phones
keep working) but flagged by :func:`needs_rehash` — callers re-hash
on the next successful unlock.

A :class:`PinSession` adds the unlock timeout: a successful unlock
authorises sensitive actions for ``timeout_s`` (default 5 minutes),
then locks again.

Brute-force protection (PETER 6.0, G3): the session counts
consecutive failed unlocks and locks the PIN out after
``MAX_PIN_FAILURES`` (5) of them. The lockout escalates — 60
seconds, then 5 minutes, then 15 minutes (the cap) — and while
locked out even the correct PIN is refused. The counter and the
lockout are PERSISTED to a small JSON state file
(``pin_attempts.json`` in the profile dir, mode 0600) when the
session is given a ``state_path``, so restarting the process does
not clear them; without a ``state_path`` the same rules apply in
memory only. The file holds counts and timestamps only — never
the PIN, never its hash. A successful unlock resets the counter
and the escalation level; a lockout expiry resets the counter for
a fresh window but keeps the escalation level, so a legitimate
user is never locked out permanently while repeated guessing
keeps getting slower. Changing the PIN also resets the counter
(see ``Assistant.set_pin`` / ``Assistant.set_pin_hash``).

The Termux phone assistant carries a byte-identical copy at
``android/pa_core/pin.py`` (it cannot import the ``peter`` package);
keep it in sync with ``scripts/sync_android_core.py``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import Callable

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32

#: Failed unlocks in a row before the PIN locks out (PETER 6.0, G3).
MAX_PIN_FAILURES = 5

#: Lockout durations in seconds, escalating per lockout: the first
#: lockout is 60 s, the second 5 minutes, the third and every later
#: one 15 minutes (the cap). The escalation level resets only on a
#: successful unlock, so repeated guessing keeps getting slower
#: while a legitimate user is never locked out permanently — every
#: lockout expires on its own.
PIN_LOCKOUT_LADDER_S: tuple[float, ...] = (60.0, 300.0, 900.0)

#: Name of the persisted attempt-state file inside the profile dir.
#: Holds counts/timestamps only — never the PIN or its hash.
PIN_ATTEMPTS_FILENAME = "pin_attempts.json"


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_pin(pin: str) -> str:
    """Salted memory-hard hash of a PIN (never store the PIN itself)."""
    if not pin:
        raise ValueError("PIN must not be empty")
    try:
        from argon2.low_level import Type, hash_secret_raw

        salt = secrets.token_bytes(16)
        raw = hash_secret_raw(
            pin.encode("utf-8"), salt, time_cost=2, memory_cost=65536,
            parallelism=1, hash_len=_DKLEN, type=Type.ID,
        )
        return f"$argon2id$t=2$m=65536$p=1${_b64encode(salt)}${_b64encode(raw)}"
    except ImportError:
        salt = secrets.token_bytes(16)
        raw = hashlib.scrypt(
            pin.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R,
            p=_SCRYPT_P, dklen=_DKLEN,
        )
        return (f"$scrypt$n={_SCRYPT_N}$r={_SCRYPT_R}$p={_SCRYPT_P}$"
                f"{_b64encode(salt)}${_b64encode(raw)}")


def _is_legacy_sha256(value: str) -> bool:
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value.lower())


def needs_rehash(stored: str) -> bool:
    """True when ``stored`` is the legacy unsalted SHA-256 format."""
    return bool(stored) and _is_legacy_sha256(stored)


def verify_pin(pin: str, stored: str) -> bool:
    """True when ``pin`` matches ``stored`` (any supported format)."""
    if not pin or not stored:
        return False
    if _is_legacy_sha256(stored):
        # Legacy path (S-01 migration): still accepted, but the
        # caller must re-hash on success — see needs_rehash().
        return hmac.compare_digest(
            hashlib.sha256(pin.encode("utf-8")).hexdigest(), stored.lower())
    try:
        parts = stored.split("$")
        # ['', 'scrypt'|'argon2id', params..., salt, hash]
        if parts[1] == "scrypt":
            params = {}
            for piece in parts[2:-2]:
                key, _, val = piece.partition("=")
                params[key] = int(val)
            raw = hashlib.scrypt(
                pin.encode("utf-8"), salt=_b64decode(parts[-2]),
                n=params["n"], r=params["r"], p=params["p"], dklen=_DKLEN)
            return hmac.compare_digest(raw, _b64decode(parts[-1]))
        if parts[1] == "argon2id":
            from argon2.low_level import Type, hash_secret_raw

            params = {}
            for piece in parts[2:-2]:
                key, _, val = piece.partition("=")
                params[key] = int(val)
            raw = hash_secret_raw(
                pin.encode("utf-8"), _b64decode(parts[-2]),
                time_cost=params["t"], memory_cost=params["m"],
                parallelism=params["p"], hash_len=_DKLEN, type=Type.ID)
            return hmac.compare_digest(raw, _b64decode(parts[-1]))
    except (ValueError, IndexError, KeyError, ImportError):
        return False
    return False


# -- brute-force attempt state (PETER 6.0, G3) -----------------------
#
# The state is a plain dict so it round-trips through JSON exactly:
# ``{"failures": int, "locked_until": float | None,
# "lockout_count": int}``. ``locked_until`` is a wall-clock epoch
# (``time.time``) so a lockout outlives a process restart; the
# unlock timeout itself still uses ``time.monotonic`` (it never
# needs to survive a restart — a restart locks the session anyway).


def _fresh_attempt_state() -> dict:
    return {"failures": 0, "locked_until": None, "lockout_count": 0}


def _load_attempt_state(state_path: str | None) -> dict:
    """Read the persisted attempt state; fresh state when absent.

    A missing, unreadable or malformed file is treated as fresh
    state — the counter degrades, never the gate: the PIN itself
    still has to verify, so a corrupt state file cannot unlock
    anything, it only loses the failure history.
    """
    state = _fresh_attempt_state()
    if not state_path:
        return state
    try:
        with open(state_path, encoding="utf-8") as f:
            loaded = json.load(f)
    except (OSError, ValueError):
        return state
    if not isinstance(loaded, dict):
        return state
    try:
        failures = int(loaded.get("failures", 0))
        lockout_count = int(loaded.get("lockout_count", 0))
    except (TypeError, ValueError):
        return state
    locked_until = loaded.get("locked_until")
    if locked_until is not None:
        try:
            locked_until = float(locked_until)
        except (TypeError, ValueError):
            return state
    state["failures"] = max(0, failures)
    state["locked_until"] = locked_until
    state["lockout_count"] = max(0, lockout_count)
    return state


def _save_attempt_state(state_path: str | None, state: dict) -> None:
    """Persist the attempt state (0600, atomic replace).

    Best effort and never raising: the in-memory state still
    protects this process when the write fails; a failed write
    just means a restart would clear the counter. The PIN gate
    itself never depends on this file.
    """
    if not state_path:
        return
    try:
        directory = os.path.dirname(state_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp_path = state_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, state_path)
        try:
            os.chmod(state_path, 0o600)
        except OSError:
            pass
    except OSError:
        pass


class PinSession:
    """An unlock that expires: sensitive actions need a fresh unlock.

    Brute-force protection (PETER 6.0, G3): consecutive failed
    unlocks count against ``max_failures`` (default 5); reaching it
    locks the PIN out for an escalating duration from
    ``lockout_ladder`` (60 s, 5 min, 15 min cap). While locked out
    :meth:`unlock` refuses even the correct PIN. The state is
    persisted to ``state_path`` when given (``pin_attempts.json``
    in the profile dir on the laptop, next to ``peter_config.json``
    on the phone) so a restart does not clear it; without a
    ``state_path`` the same rules apply in memory only. ``clock``
    is injectable (defaults to ``time.time``) so tests can move
    time past a lockout without waiting.
    """

    def __init__(
        self,
        timeout_s: int = 300,
        state_path: str | None = None,
        max_failures: int = MAX_PIN_FAILURES,
        lockout_ladder: tuple[float, ...] = PIN_LOCKOUT_LADDER_S,
        clock: Callable[[], float] = time.time,
    ):
        self.timeout_s = timeout_s
        self.state_path = state_path
        self.max_failures = max_failures
        self.lockout_ladder = lockout_ladder
        self._clock = clock
        self._unlocked_at: float | None = None
        self._memory_state = _fresh_attempt_state()

    # -- attempt state ------------------------------------------------

    def _read_state(self) -> dict:
        if self.state_path is None:
            return self._memory_state
        return _load_attempt_state(self.state_path)

    def _write_state(self, state: dict) -> None:
        if self.state_path is None:
            self._memory_state = state
            return
        _save_attempt_state(self.state_path, state)

    def _lockout_seconds(self, lockout_count: int) -> float:
        index = min(max(lockout_count - 1, 0), len(self.lockout_ladder) - 1)
        return self.lockout_ladder[index]

    def is_locked_out(self) -> bool:
        """True while a lockout is in force.

        An expired lockout clears itself on this check: the failure
        counter resets for a fresh window, but the escalation level
        (``lockout_count``) is kept, so the next lockout is longer.
        """
        state = self._read_state()
        locked_until = state["locked_until"]
        if locked_until is None:
            return False
        if self._clock() >= locked_until:
            state["failures"] = 0
            state["locked_until"] = None
            self._write_state(state)
            return False
        return True

    def lockout_remaining_s(self) -> float:
        """Seconds left on the current lockout; 0 when not locked."""
        state = self._read_state()
        locked_until = state["locked_until"]
        if locked_until is None:
            return 0.0
        return max(0.0, locked_until - self._clock())

    def failure_count(self) -> int:
        """Consecutive failures since the last success or expiry."""
        return int(self._read_state()["failures"])

    def reset_attempts(self) -> None:
        """Clear the failure counter and any lockout.

        Used when the PIN is (re)set: a PIN change is an owner
        action, so the new PIN starts with a clean counter.
        """
        self._write_state(_fresh_attempt_state())

    # -- unlock -------------------------------------------------------

    def unlock(self, pin: str, stored: str) -> bool:
        """Verify the PIN; on success start (or restart) the timeout.

        Fails closed while locked out — even the correct PIN is
        refused until the lockout expires, and attempts made while
        locked out do not extend the lockout (a lockout cannot be
        stretched into a permanent lockout by hammering it). A
        failed attempt counts toward the lockout threshold; a
        successful unlock resets the counter and the escalation.
        """
        if self.is_locked_out():
            return False
        if verify_pin(pin, stored):
            self._write_state(_fresh_attempt_state())
            self._unlocked_at = time.monotonic()
            return True
        state = self._read_state()
        state["failures"] = int(state["failures"]) + 1
        if state["failures"] >= self.max_failures:
            state["lockout_count"] = int(state["lockout_count"]) + 1
            state["locked_until"] = (
                self._clock()
                + self._lockout_seconds(state["lockout_count"])
            )
            state["failures"] = 0
        self._write_state(state)
        return False

    def is_unlocked(self) -> bool:
        if self._unlocked_at is None:
            return False
        if time.monotonic() - self._unlocked_at > self.timeout_s:
            self._unlocked_at = None
            return False
        return True

    def lock(self) -> None:
        self._unlocked_at = None

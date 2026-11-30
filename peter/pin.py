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

The Termux phone assistant carries a byte-identical copy at
``android/pa_core/pin.py`` (it cannot import the ``peter`` package);
keep it in sync with ``scripts/sync_android_core.py``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32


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


class PinSession:
    """An unlock that expires: sensitive actions need a fresh unlock."""

    def __init__(self, timeout_s: int = 300):
        self.timeout_s = timeout_s
        self._unlocked_at: float | None = None

    def unlock(self, pin: str, stored: str) -> bool:
        """Verify the PIN; on success start (or restart) the timeout."""
        if verify_pin(pin, stored):
            self._unlocked_at = time.monotonic()
            return True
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

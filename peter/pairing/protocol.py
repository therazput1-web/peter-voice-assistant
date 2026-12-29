"""Validated Windows <-> Android bridge command protocol (PETER 6.0 §9).

Defines structured, anti-replay, expiring command envelopes and
verified responses that travel over :mod:`peter.pairing.channel`
(TLS + HMAC).

Every command carries:
- ``command_id`` — unique id for deduplication and correlation.
- ``device_id`` — target paired device identifier.
- ``task_id`` — orchestrator task / run id.
- ``action_type`` — allowlisted device action.
- ``arguments`` — validated JSON object of scalar/bounded args.
- ``permission_level`` — one of ``LOW``, ``MEDIUM``, ``HIGH``, ``CRITICAL``.
- ``created_at`` / ``expires_at`` — UTC epoch timestamps (bounded TTL).
- ``nonce`` — unique request nonce rejected on replay.

Also provides :func:`verify_peer_cert_fingerprint` so TLS clients
can enforce pinned SHA-256 server certificate fingerprints stored in
:class:`peter.pairing.pairing.PairingSession`.
"""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ..errors import PeterError
from ..security_engine import RISK_LEVELS, RISK_LOW
from ..zero_trust import ZeroTrustPolicy, _validate_args

_DEFAULT_ARG_POLICY = ZeroTrustPolicy()

ALLOWED_ACTIONS = frozenset({
    "device.status",
    "device.health",
    "phone.describe",
    "phone.act",
    "phone.screenshot",
    "phone.open_app",
    "phone.open_url",
    "clipboard.get",
    "clipboard.set",
    "notify.list",
    "notify.send",
    "notify.dismiss",
    "sync.push",
    "remote_vision.request",
})

RESPONSE_STATUSES = frozenset({
    "completed",
    "failed",
    "refused",
    "expired",
    "waiting_user",
    "cancelled",
})

MAX_TTL_SECONDS = 300.0
DEFAULT_TTL_SECONDS = 60.0
MAX_CLOCK_SKEW_SECONDS = 30.0
MAX_SEEN_ENTRIES = 4096


class ProtocolValidationError(PeterError):
    """Raised when a bridge command or response fails validation/replay."""


def _require_non_empty_str(data: dict[str, Any], key: str, max_len: int = 128) -> str:
    val = data.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ProtocolValidationError(f"{key!r} must be a non-empty string")
    cleaned = val.strip()
    if len(cleaned) > max_len:
        raise ProtocolValidationError(f"{key!r} exceeds {max_len} characters")
    return cleaned


@dataclass(frozen=True)
class CommandEnvelope:
    """One authenticated, expiring cross-device command."""

    command_id: str
    device_id: str
    task_id: str
    action_type: str
    arguments: dict[str, Any] = field(default_factory=dict)
    permission_level: str = RISK_LOW
    created_at: float = 0.0
    expires_at: float = 0.0
    nonce: str = ""

    @classmethod
    def create(
        cls,
        *,
        device_id: str,
        task_id: str,
        action_type: str,
        arguments: dict[str, Any] | None = None,
        permission_level: str = RISK_LOW,
        ttl_s: float = DEFAULT_TTL_SECONDS,
        now: float | None = None,
    ) -> CommandEnvelope:
        ts = time.time() if now is None else float(now)
        bounded_ttl = max(1.0, min(MAX_TTL_SECONDS, float(ttl_s)))
        env = cls(
            command_id=uuid.uuid4().hex,
            device_id=device_id.strip(),
            task_id=task_id.strip(),
            action_type=action_type.strip(),
            arguments=dict(arguments or {}),
            permission_level=permission_level.strip().upper(),
            created_at=ts,
            expires_at=ts + bounded_ttl,
            nonce=uuid.uuid4().hex,
        )
        env.validate(now=ts)
        return env

    def validate(self, *, now: float | None = None) -> None:
        if not self.command_id or len(self.command_id) > 128:
            raise ProtocolValidationError("invalid command_id")
        if not self.device_id or len(self.device_id) > 128:
            raise ProtocolValidationError("invalid device_id")
        if not self.task_id or len(self.task_id) > 128:
            raise ProtocolValidationError("invalid task_id")
        if self.action_type not in ALLOWED_ACTIONS:
            raise ProtocolValidationError(
                f"disallowed action_type: {self.action_type!r}"
            )
        if self.permission_level not in RISK_LEVELS:
            raise ProtocolValidationError(
                f"invalid permission_level: {self.permission_level!r}"
            )
        if not self.nonce or len(self.nonce) < 16 or len(self.nonce) > 128:
            raise ProtocolValidationError("invalid nonce")
        ok, reason = _validate_args(self.arguments, _DEFAULT_ARG_POLICY)
        if not ok:
            raise ProtocolValidationError(f"invalid arguments: {reason}")
        if self.expires_at <= self.created_at:
            raise ProtocolValidationError("expires_at must be after created_at")
        if self.expires_at - self.created_at > MAX_TTL_SECONDS + 1.0:
            raise ProtocolValidationError("command TTL exceeds maximum")
        current = time.time() if now is None else float(now)
        if self.created_at > current + MAX_CLOCK_SKEW_SECONDS:
            raise ProtocolValidationError("command created_at is in the future")
        if current > self.expires_at:
            raise ProtocolValidationError("command has expired")

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "device_id": self.device_id,
            "task_id": self.task_id,
            "action_type": self.action_type,
            "arguments": self.arguments,
            "permission_level": self.permission_level,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "nonce": self.nonce,
        }

    @classmethod
    def from_dict(
        cls,
        data: Any,
        *,
        now: float | None = None,
    ) -> CommandEnvelope:
        if not isinstance(data, dict):
            raise ProtocolValidationError("command payload must be a JSON object")
        args = data.get("arguments", {})
        if not isinstance(args, dict):
            raise ProtocolValidationError("arguments must be a JSON object")
        created_at = data.get("created_at")
        expires_at = data.get("expires_at")
        if isinstance(created_at, bool) or not isinstance(created_at, (int, float)):
            raise ProtocolValidationError("created_at must be numeric")
        if isinstance(expires_at, bool) or not isinstance(expires_at, (int, float)):
            raise ProtocolValidationError("expires_at must be numeric")
        env = cls(
            command_id=_require_non_empty_str(data, "command_id"),
            device_id=_require_non_empty_str(data, "device_id"),
            task_id=_require_non_empty_str(data, "task_id"),
            action_type=_require_non_empty_str(data, "action_type"),
            arguments=args,
            permission_level=_require_non_empty_str(
                data, "permission_level", max_len=16
            ).upper(),
            created_at=float(created_at),
            expires_at=float(expires_at),
            nonce=_require_non_empty_str(data, "nonce"),
        )
        env.validate(now=now)
        return env


@dataclass(frozen=True)
class CommandResponse:
    """Structured, verified response for a :class:`CommandEnvelope`."""

    command_id: str
    device_id: str
    status: str
    result: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    verified: bool = False
    timestamp: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if self.status not in RESPONSE_STATUSES:
            raise ProtocolValidationError(
                f"invalid response status: {self.status!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "device_id": self.device_id,
            "status": self.status,
            "result": self.result,
            "error": self.error,
            "verified": self.verified,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: Any) -> CommandResponse:
        if not isinstance(data, dict):
            raise ProtocolValidationError("response payload must be a JSON object")
        res = data.get("result", {})
        if not isinstance(res, dict):
            raise ProtocolValidationError("result must be a JSON object")
        ts = data.get("timestamp", time.time())
        if isinstance(ts, bool) or not isinstance(ts, (int, float)):
            raise ProtocolValidationError("timestamp must be numeric")
        return cls(
            command_id=_require_non_empty_str(data, "command_id"),
            device_id=_require_non_empty_str(data, "device_id"),
            status=_require_non_empty_str(data, "status", max_len=32),
            result=res,
            error=str(data.get("error") or ""),
            verified=bool(data.get("verified", False)),
            timestamp=float(ts),
        )


class CommandReplayGuard:
    """Thread-safe anti-replay & duplicate-command filter for bridge nodes."""

    def __init__(self, *, max_entries: int = MAX_SEEN_ENTRIES) -> None:
        self._lock = threading.Lock()
        self._max_entries = max(16, int(max_entries))
        self._seen_commands: dict[str, float] = {}
        self._seen_nonces: dict[str, float] = {}

    def accept(
        self,
        envelope: CommandEnvelope,
        *,
        expected_device_id: str | None = None,
        now: float | None = None,
    ) -> None:
        """Validate and register ``envelope``; raises on replay/expiry/mismatch."""
        current = time.time() if now is None else float(now)
        envelope.validate(now=current)
        if expected_device_id and envelope.device_id != expected_device_id:
            raise ProtocolValidationError(
                f"device mismatch: expected {expected_device_id!r}, "
                f"got {envelope.device_id!r}"
            )
        with self._lock:
            self._prune_locked(current)
            if envelope.command_id in self._seen_commands:
                raise ProtocolValidationError(
                    f"duplicate command_id: {envelope.command_id!r}"
                )
            if envelope.nonce in self._seen_nonces:
                raise ProtocolValidationError("replayed command nonce")
            self._seen_commands[envelope.command_id] = envelope.expires_at
            self._seen_nonces[envelope.nonce] = envelope.expires_at

    def _prune_locked(self, now: float) -> None:
        expired_cmds = [k for k, exp in self._seen_commands.items() if exp < now]
        for k in expired_cmds:
            del self._seen_commands[k]
        expired_nonces = [k for k, exp in self._seen_nonces.items() if exp < now]
        for k in expired_nonces:
            del self._seen_nonces[k]
        while len(self._seen_commands) >= self._max_entries:
            oldest = next(iter(self._seen_commands))
            del self._seen_commands[oldest]
        while len(self._seen_nonces) >= self._max_entries:
            oldest = next(iter(self._seen_nonces))
            del self._seen_nonces[oldest]


def cert_sha256_fingerprint(der_bytes: bytes) -> str:
    """Lowercase hex SHA-256 fingerprint of a DER-encoded X.509 certificate."""
    return hashlib.sha256(der_bytes).hexdigest().lower()


def verify_peer_cert_fingerprint(
    tls_sock: Any,
    expected_fingerprint: str,
) -> tuple[bool, str]:
    """Verify a connected TLS socket's peer cert matches ``expected_fingerprint``.

    Accepts colon-separated or plain hex SHA-256 strings. Empty expected
    fingerprint skips pinning and returns ``(True, "")``.
    """
    expected = expected_fingerprint.replace(":", "").strip().lower()
    if not expected:
        return True, ""
    get_cert = getattr(tls_sock, "getpeercert", None)
    if not callable(get_cert):
        return False, "socket does not expose peer certificate"
    der = get_cert(binary_form=True)
    if not isinstance(der, (bytes, bytearray)) or not der:
        return False, "peer presented no certificate"
    actual = cert_sha256_fingerprint(bytes(der))
    if not hmac.compare_digest(actual, expected):
        return False, (
            f"TLS certificate fingerprint mismatch (expected {expected[:16]}…, "
            f"got {actual[:16]}…)"
        )
    return True, actual

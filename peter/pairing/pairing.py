"""Authenticated pairing: codes, two-sided confirmation, revocable sessions.

Flow (explicit state transitions -- nothing happens implicitly)::

    request_pairing()          REQUESTED
      -> issue_code()          CODE_ISSUED   (6-digit code, 5 min, single-use)
      -> verify_code()         AWAITING_CONFIRM (code consumed; 5 bad tries -> DENIED)
      -> confirm("laptop")     AWAITING_CONFIRM (one side confirmed)
      -> confirm("phone")      PAIRED (session key derived; both sides confirmed)
      -> revoke()              REVOKED (terminal, permanent, from any live state)

Terminal states are ``EXPIRED``, ``REVOKED`` and ``DENIED``. A revoked
session can never authenticate again: :meth:`PairingStore.authenticate`
returns ``False`` for it, and there is no transition out of ``REVOKED``.

Security properties (real, not theatre):

- The pairing code is never stored in cleartext. Only a salted
  SHA-256 hash of it lives in the store; verification uses
  :func:`hmac.compare_digest` (constant time).
- Codes are 6 digits from :mod:`secrets` (about 20 bits of entropy).
  That is weak against an online brute-force *on its own*, so the
  store locks a session after :data:`MAX_CODE_ATTEMPTS` wrong guesses
  and the code expires after :data:`DEFAULT_CODE_TTL_SECONDS`.
  Six digits are the honest scope of a code a person reads off one
  screen and types on another; the docs state this limit plainly.
  The pairing code is a *bootstrap* secret: once both sides confirm,
  the channel is protected by TLS plus a per-session HMAC key derived
  from the code (see :func:`derive_session_key`), and the code itself
  is dead (single-use).
- The session key is derived with HMAC-SHA256 over the code hash and
  the session id. It is stored in the session file (mode ``0600``)
  because this package's store is a plain file; the threat model in
  ``docs/pairing.md`` says what that does and does not protect.
  Phase 5 will move session state into ``peter.db`` -- this module
  deliberately does not touch ``peter/store.py``.

Clock: every method accepts an optional ``now`` (timezone-aware UTC
``datetime``) so tests can move time without sleeping. Production
callers pass nothing and get ``datetime.now(timezone.utc)``.

The store is a single JSON file written atomically (temp file +
``os.replace``) with mode ``0600``. It assumes one process at a time;
concurrent writers are out of scope for this groundwork and are
documented as such.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

# --- states -----------------------------------------------------------------

REQUESTED = "requested"
CODE_ISSUED = "code_issued"
AWAITING_CONFIRM = "awaiting_confirm"
PAIRED = "paired"
EXPIRED = "expired"
REVOKED = "revoked"
DENIED = "denied"

TERMINAL_STATES = frozenset({EXPIRED, REVOKED, DENIED})
LIVE_STATES = frozenset({REQUESTED, CODE_ISSUED, AWAITING_CONFIRM, PAIRED})

CONFIRM_SIDES = ("laptop", "phone")

DEFAULT_CODE_TTL_SECONDS = 300  # 5 minutes: long enough to type, short enough to matter
DEFAULT_SESSION_TTL_SECONDS = 30 * 24 * 3600  # paired sessions live 30 days
MAX_CODE_ATTEMPTS = 5
CODE_DIGITS = 6

STORE_APP = "peter-pairing"
STORE_VERSION = 1


class PairingError(ValueError):
    """Raised when a pairing transition is not allowed in the current state."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _generate_code() -> str:
    """A 6-digit code from a CSPRNG. Leading zeros are kept (zero-padded)."""
    return f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}"


def _hash_code(code: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode("utf-8")).hexdigest()


def derive_session_key(code_hash: str, session_id: str) -> str:
    """Derive the per-session channel key (hex) from the verified code.

    HMAC-SHA256 keyed by the code hash over the session id. The code
    hash, not the code, is the input, so the raw code never has to be
    retained after verification.
    """
    return hmac.new(
        code_hash.encode("utf-8"),
        f"peter-pairing-session:{session_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


@dataclass
class PairingSession:
    """One pairing attempt / session. Serialised to JSON by the store."""

    session_id: str
    device_name: str
    device_kind: str  # e.g. "phone" or "laptop" -- the *remote* device
    state: str = REQUESTED
    created_at: str = ""
    code_expires_at: str = ""
    code_hash: str = ""
    code_salt: str = ""
    code_used: bool = False
    code_attempts: int = 0
    confirmed: dict = field(default_factory=lambda: {"laptop": False, "phone": False})
    session_key: str = ""  # hex HMAC key; set only once PAIRED
    paired_at: str = ""
    session_expires_at: str = ""
    revoked_at: str = ""
    # Phase 5 (3D.28): the phone's LAN endpoint, recorded only when
    # the user supplies it (`main.py pairing endpoint`). The laptop
    # uses it to open the encrypted channel; it is never guessed.
    endpoint_host: str = ""
    endpoint_port: int = 0
    cert_fingerprint: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "PairingSession":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in known})

    def is_expired(self, now: datetime | None = None) -> bool:
        """True if a live session's code or paired lifetime has run out."""
        now = now or _now()
        if self.state in (CODE_ISSUED, AWAITING_CONFIRM) and self.code_expires_at:
            if now >= _parse_iso(self.code_expires_at):
                return True
        if self.state == PAIRED and self.session_expires_at:
            if now >= _parse_iso(self.session_expires_at):
                return True
        return False


class PairingStore:
    """File-based store for pairing sessions.

    ``path`` is the JSON file (created on first write, mode ``0600``).
    Pass a path under the user's profile directory in production; tests
    use a temp dir. The store holds salted code hashes and, for paired
    sessions, the derived session key -- protect the file accordingly.
    """

    def __init__(
        self,
        path: str,
        code_ttl_seconds: int = DEFAULT_CODE_TTL_SECONDS,
        session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
    ) -> None:
        self.path = path
        self.code_ttl_seconds = code_ttl_seconds
        self.session_ttl_seconds = session_ttl_seconds
        self._sessions: dict[str, PairingSession] = {}
        self._load()

    # -- persistence ---------------------------------------------------------

    def _load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return  # missing or corrupt file: start empty, do not crash
        if not isinstance(data, dict) or data.get("app") != STORE_APP:
            return
        for raw in data.get("sessions", []):
            if isinstance(raw, dict) and raw.get("session_id"):
                try:
                    session = PairingSession.from_dict(raw)
                except TypeError:
                    continue
                self._sessions[session.session_id] = session

    def _save(self) -> None:
        payload = {
            "app": STORE_APP,
            "version": STORE_VERSION,
            "sessions": [s.to_dict() for s in self._sessions.values()],
        }
        directory = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=directory, prefix=".pairing-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    # -- lookup ---------------------------------------------------------------

    def get(self, session_id: str) -> PairingSession | None:
        return self._sessions.get(session_id)

    def list_sessions(self) -> list[PairingSession]:
        return sorted(self._sessions.values(), key=lambda s: s.created_at)

    def sweep_expired(self, now: datetime | None = None) -> list[str]:
        """Mark live sessions whose code/lifetime expired. Returns their ids."""
        now = now or _now()
        expired = []
        for session in self._sessions.values():
            if session.state in LIVE_STATES and session.is_expired(now):
                session.state = EXPIRED
                expired.append(session.session_id)
        if expired:
            self._save()
        return expired

    # -- flow -----------------------------------------------------------------

    def request_pairing(
        self, device_name: str, device_kind: str, now: datetime | None = None
    ) -> PairingSession:
        """Start a pairing: the remote device asks to pair with this one."""
        now = now or _now()
        if not device_name.strip():
            raise PairingError("device_name must not be empty")
        if device_kind not in ("phone", "laptop", "tablet", "desktop"):
            raise PairingError(f"unknown device_kind: {device_kind!r}")
        session = PairingSession(
            session_id=uuid.uuid4().hex,
            device_name=device_name.strip(),
            device_kind=device_kind,
            state=REQUESTED,
            created_at=_iso(now),
        )
        self._sessions[session.session_id] = session
        self._save()
        return session

    def issue_code(
        self, session_id: str, now: datetime | None = None
    ) -> tuple[PairingSession, str]:
        """Generate the short-lived pairing code for a requested session.

        Returns ``(session, code)``. The code is returned exactly once --
        it is never written to the store, only its salted hash. The
        caller shows it to the user (e.g. on the laptop screen) so they
        can type it on the phone.
        """
        now = now or _now()
        session = self._require(session_id)
        if session.state != REQUESTED:
            raise PairingError(
                f"cannot issue a code while session is {session.state!r}"
            )
        code = _generate_code()
        session.code_salt = secrets.token_hex(16)
        session.code_hash = _hash_code(code, session.code_salt)
        session.code_used = False
        session.code_attempts = 0
        session.code_expires_at = _iso(
            now + timedelta(seconds=self.code_ttl_seconds)
        )
        session.state = CODE_ISSUED
        self._save()
        return session, code

    def verify_code(
        self, session_id: str, code: str, now: datetime | None = None
    ) -> PairingSession:
        """Check the code the remote device typed in.

        On success the code is consumed (single-use) and the session
        moves to AWAITING_CONFIRM. On a wrong code the attempt counter
        rises; at :data:`MAX_CODE_ATTEMPTS` the session is DENIED.
        An expired or already-used code raises :class:`PairingError`.
        """
        now = now or _now()
        session = self._require(session_id)
        if session.state != CODE_ISSUED:
            raise PairingError(
                f"cannot verify a code while session is {session.state!r}"
            )
        if session.is_expired(now):
            session.state = EXPIRED
            self._save()
            raise PairingError("pairing code has expired")
        if session.code_used:
            raise PairingError("pairing code has already been used")
        if not isinstance(code, str) or len(code) != CODE_DIGITS or not code.isdigit():
            raise PairingError("code must be a 6-digit number")
        expected = _hash_code(code, session.code_salt)
        if not hmac.compare_digest(expected, session.code_hash):
            session.code_attempts += 1
            if session.code_attempts >= MAX_CODE_ATTEMPTS:
                session.state = DENIED
            self._save()
            raise PairingError(
                f"wrong pairing code "
                f"({session.code_attempts}/{MAX_CODE_ATTEMPTS} attempts)"
            )
        session.code_used = True
        # The hash is kept until pairing completes: confirm() derives
        # the session key from it, then wipes it. The raw code is never
        # stored, and a used code cannot verify again (state has moved).
        session.state = AWAITING_CONFIRM
        self._save()
        return session

    def confirm(
        self, session_id: str, side: str, now: datetime | None = None
    ) -> PairingSession:
        """Record one side's explicit confirmation.

        ``side`` is ``"laptop"`` or ``"phone"``. Both sides must confirm
        -- this is the user-confirm-on-both-devices step: the person
        pairing taps "Yes, pair" on each device. When the second side
        confirms, the session becomes PAIRED and the session key is
        derived.
        """
        now = now or _now()
        session = self._require(session_id)
        if side not in CONFIRM_SIDES:
            raise PairingError(f"side must be one of {CONFIRM_SIDES}, got {side!r}")
        if session.state != AWAITING_CONFIRM:
            raise PairingError(
                f"cannot confirm while session is {session.state!r}"
            )
        if session.is_expired(now):
            session.state = EXPIRED
            self._save()
            raise PairingError("pairing code has expired")
        if session.confirmed[side]:
            raise PairingError(f"{side} has already confirmed this session")
        session.confirmed[side] = True
        if all(session.confirmed.values()):
            # Both sides confirmed: derive the channel key from the
            # verified code hash, then wipe every trace of the code
            # (hash and salt). The code is single-use and now dead.
            session.session_key = derive_session_key(
                session.code_hash, session.session_id
            )
            session.code_hash = ""
            session.code_salt = ""
            session.state = PAIRED
            session.paired_at = _iso(now)
            session.session_expires_at = _iso(
                now + timedelta(seconds=self.session_ttl_seconds)
            )
        self._save()
        return session

    def revoke(
        self, session_id: str, now: datetime | None = None
    ) -> PairingSession:
        """Revoke a session permanently. Revoked sessions never authenticate.

        Works from any live state (including PAIRED). Revoking an
        already-terminal session is a no-op that returns it unchanged;
        there is no un-revoke.
        """
        now = now or _now()
        session = self._require(session_id)
        if session.state in TERMINAL_STATES:
            return session
        session.state = REVOKED
        session.revoked_at = _iso(now)
        session.session_key = ""  # the key dies with the session
        self._save()
        return session

    def deny(self, session_id: str) -> PairingSession:
        """The user refused the pairing on this device. Terminal."""
        session = self._require(session_id)
        if session.state in TERMINAL_STATES:
            return session
        session.state = DENIED
        session.session_key = ""
        self._save()
        return session

    def authenticate(self, session_id: str, now: datetime | None = None) -> bool:
        """True only for a live PAIRED session that has not expired.

        This is the gate the channel handshake calls: a revoked (or
        expired, denied, or never-paired) session never authenticates,
        even if the caller still holds its old session key.
        """
        now = now or _now()
        session = self._sessions.get(session_id)
        if session is None or session.state != PAIRED:
            return False
        if session.is_expired(now):
            session.state = EXPIRED
            self._save()
            return False
        return True

    def session_key(self, session_id: str) -> str | None:
        """The channel HMAC key for a PAIRED session, else None."""
        session = self._sessions.get(session_id)
        if session is None or session.state != PAIRED or not session.session_key:
            return None
        return session.session_key

    def set_endpoint(
        self, session_id: str, host: str, port: int,
        cert_fingerprint: str = "",
    ) -> PairingSession:
        """Record the phone's LAN endpoint (Phase 5, 3D.28).

        Only the user supplies this (`main.py pairing endpoint`);
        it is never guessed or probed. The endpoint is used to open
        the encrypted channel to an already-paired phone.
        """
        session = self._require(session_id)
        if not host or not (0 < port < 65536):
            raise ValueError("endpoint needs a host and a port 1-65535")
        session.endpoint_host = host
        session.endpoint_port = port
        if cert_fingerprint:
            session.cert_fingerprint = cert_fingerprint
        self._save()
        return session

    # -- helpers ---------------------------------------------------------------

    def _require(self, session_id: str) -> PairingSession:
        session = self._sessions.get(session_id)
        if session is None:
            raise PairingError(f"unknown session: {session_id!r}")
        return session

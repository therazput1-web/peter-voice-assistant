"""Centralized Security & Cloud-Privacy Engine (PETER 6.0, Layer 4).

Single authoritative policy enforcement point across Assistant,
AgentLoop, WorkflowRunner, Dashboard, and Hybrid AI Brain.

Reuses PETER's existing primitives rather than duplicating them:
- ``peter.emergency`` — global emergency stop halt.
- ``peter.pin`` — Argon2id/scrypt PIN gate with persisted lockout.
- ``peter.zero_trust`` — default-deny allow-list & recursive arg checks.
- ``peter.malicious_content`` & ``peter.injection`` — untrusted command
  smuggling screening.
- ``peter.privacy`` — secret / credential scrubbing.
- ``peter.audit`` — hash-chained audit logging with sensitive arg
  redaction.

Risk classification (aligned with PETER 6.0 §14):
- ``LOW``: read / network only (no state change, no external execution).
- ``MEDIUM``: local ``write`` (reminders, notes, expenses, non-sensitive
  drafts).
- ``HIGH``: ``execute`` (OS/app/browser/process control, external tools).
- ``CRITICAL``: ``sensitive`` (calls, SMS, pairing, screen/device
  control, financial/irreversible operations) — always requires BOTH
  explicit confirmation AND an unlocked PIN (voice never authorises).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from . import audit as _audit
from . import emergency as _emergency
from .malicious_content import classify_content
from .privacy import scrub_log_text
from .zero_trust import ZeroTrustGate, ZeroTrustPolicy, _validate_args

_DEFAULT_ZT_POLICY = ZeroTrustPolicy()

RISK_LOW = "LOW"
RISK_MEDIUM = "MEDIUM"
RISK_HIGH = "HIGH"
RISK_CRITICAL = "CRITICAL"
RISK_LEVELS = (RISK_LOW, RISK_MEDIUM, RISK_HIGH, RISK_CRITICAL)

#: Patterns that MUST NEVER silently leave the device to a cloud LLM.
_CLOUD_PRIVATE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("api_key", re.compile(
        r"\b(?:AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9\-_]{16,}|"
        r"gh[po]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
        r"AKIA[0-9A-Z]{16}|hf_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9\-]{10,})\b"
    )),
    ("bearer_or_jwt", re.compile(
        r"(?:\bBearer\s+[A-Za-z0-9._\-]{12,}|"
        r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b)"
    )),
    ("private_key_pem", re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    )),
    ("password_literal", re.compile(
        r"(?i)\b(?:my\s+)?(?:password|passcode|passwd|secret\s*key|"
        r"client_secret|access_token|refresh_token)\s*(?:is|hai|=|:)\s*\S+"
    )),
    ("otp_or_pin", re.compile(
        r"(?i)\b(?:otp|one[\s\-]time\s+password|upi\s*pin|atm\s*pin|"
        r"mpin|cvv)\s*(?:is|hai|=|:)?\s*\d{3,8}\b"
    )),
    ("payment_card", re.compile(
        r"(?i)\b(?:card\s*(?:number|no\.?)|debit\s*card|credit\s*card)"
        r"[^\d]{0,16}(?:\d[\s\-]?){13,19}\b"
    )),
    ("aadhaar_number", re.compile(
        r"(?i)\b(?:aadhaar|aadhar)\s*(?:number|no\.?|card)?\s*"
        r"(?:is|hai|=|:)?\s*\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b"
    )),
    ("pan_number", re.compile(
        r"(?i)\bpan\s*(?:number|no\.?|card)?\s*(?:is|hai|=|:)?\s*"
        r"[A-Z]{5}\d{4}[A-Z]\b"
    )),
)


def risk_for_permissions(permissions: tuple[str, ...] | list[str]) -> str:
    """Map tool permission tokens onto PETER 6.0's 4-tier risk model."""
    perms = set(permissions or ())
    if "sensitive" in perms:
        return RISK_CRITICAL
    if "execute" in perms:
        return RISK_HIGH
    if "write" in perms:
        return RISK_MEDIUM
    return RISK_LOW


def risk_for_tool(tool: Any) -> str:
    """Return the risk tier for a registered Tool (or dict/object)."""
    explicit = getattr(tool, "risk_level", None)
    if explicit in RISK_LEVELS:
        return str(explicit)
    perms = getattr(tool, "permissions", ("read",))
    return risk_for_permissions(perms)


@dataclass(frozen=True)
class CloudPrivacyResult:
    """Outcome of checking outbound cloud-AI text for private/secret data."""

    allowed: bool
    reasons: tuple[str, ...] = ()
    sanitized_text: str = ""


def check_cloud_privacy(
    prompt: str,
    *,
    allow_private_cloud: bool = False,
) -> CloudPrivacyResult:
    """Refuse sending passwords, OTPs, PINs, tokens, or IDs to cloud AI.

    Local-first privacy rule (§5): never silently send credentials,
    OTPs, PINs, private keys, or sensitive identifiers to cloud models.
    When ``allow_private_cloud`` is False (default), any match blocks
    the cloud call cleanly and provides a scrubbed representation.
    """
    text = prompt or ""
    reasons: list[str] = []
    for label, pattern in _CLOUD_PRIVATE_PATTERNS:
        if pattern.search(text):
            reasons.append(label)
    scrubbed = scrub_log_text(text)
    if scrubbed != text and "scrubbed_secret" not in reasons:
        reasons.append("scrubbed_secret")
    if reasons and not allow_private_cloud:
        return CloudPrivacyResult(
            allowed=False,
            reasons=tuple(reasons),
            sanitized_text=scrubbed,
        )
    return CloudPrivacyResult(
        allowed=True,
        reasons=tuple(reasons),
        sanitized_text=scrubbed,
    )


@dataclass(frozen=True)
class AuthorizationResult:
    """Centralized authorization verdict for one tool / device action."""

    allowed: bool
    risk_level: str
    reason: str = ""
    requires_confirmation: bool = False
    requires_pin: bool = False
    blocked_by: str = ""


class SecurityEngine:
    """Centralized authorization, risk, injection, and audit boundary."""

    def __init__(
        self,
        *,
        store: Any = None,
        zero_trust: ZeroTrustGate | None = None,
        pin_gate: Callable[[], tuple[bool, str]] | None = None,
        check_emergency: bool = True,
    ) -> None:
        self.store = store
        self.zero_trust = zero_trust
        self._pin_gate = pin_gate
        self.check_emergency = check_emergency

    def _record(
        self,
        event: str,
        target: str,
        detail: str,
        *,
        actor: str = "security_engine",
        store: Any = None,
    ) -> None:
        active_store = store if store is not None else self.store
        if active_store is None:
            return
        _audit.audit_event(
            active_store,
            event,
            target,
            scrub_log_text(detail),
            actor=actor,
        )

    def authorize_tool(
        self,
        tool: Any,
        args: dict[str, Any] | None = None,
        *,
        confirmed: bool = False,
        pin_gate: Callable[[], tuple[bool, str]] | None = None,
        store: Any = None,
        actor: str = "orchestrator",
    ) -> AuthorizationResult:
        """Enforce emergency stop, args, zero-trust, confirmation, and PIN."""
        if tool is None:
            return AuthorizationResult(
                allowed=False,
                risk_level=RISK_HIGH,
                reason="unknown tool",
                blocked_by="unknown_tool",
            )
        tool_name = str(getattr(tool, "name", "unknown"))
        risk = risk_for_tool(tool)
        is_read_only = bool(getattr(tool, "read_only", risk == RISK_LOW))
        needs_confirm = not is_read_only
        needs_pin = risk == RISK_CRITICAL or "sensitive" in (
            getattr(tool, "permissions", ()) or ()
        )

        # 1. Emergency stop halts all non-read-only or automated operations.
        if self.check_emergency and _emergency.is_engaged():
            reason = (
                "Emergency stop is engaged — action refused until resumed "
                "(python main.py emergency-resume)."
            )
            self._record(
                "security.emergency_blocked",
                tool_name,
                reason,
                actor=actor,
                store=store,
            )
            return AuthorizationResult(
                allowed=False,
                risk_level=risk,
                reason=reason,
                requires_confirmation=needs_confirm,
                requires_pin=needs_pin,
                blocked_by="emergency_stop",
            )

        # 2. Argument structure validation (depth, types, size, no dunders).
        payload = args if isinstance(args, dict) else {}
        arg_policy = (
            self.zero_trust.policy
            if self.zero_trust is not None
            else _DEFAULT_ZT_POLICY
        )
        args_ok, args_reason = _validate_args(payload, arg_policy)
        if not args_ok:
            self._record(
                "security.args_refused",
                tool_name,
                args_reason,
                actor=actor,
                store=store,
            )
            return AuthorizationResult(
                allowed=False,
                risk_level=risk,
                reason=f"invalid arguments: {args_reason}",
                requires_confirmation=needs_confirm,
                requires_pin=needs_pin,
                blocked_by="arg_validation",
            )

        # 3. Screen string args for dangerous command smuggling.
        for key, val in payload.items():
            if isinstance(val, str) and val.strip():
                verdict = classify_content(val)
                cats = verdict.get("categories") or ()
                if verdict.get("verdict") == "malicious" and (
                    "dangerous_command" in cats
                ):
                    reason = (
                        f"refused malicious command pattern in arg {key!r}"
                    )
                    self._record(
                        "security.malicious_arg_blocked",
                        tool_name,
                        reason,
                        actor=actor,
                        store=store,
                    )
                    return AuthorizationResult(
                        allowed=False,
                        risk_level=risk,
                        reason=reason,
                        requires_confirmation=needs_confirm,
                        requires_pin=needs_pin,
                        blocked_by="malicious_content",
                    )

        # 4. Confirmation gate for write / execute / sensitive tools.
        if needs_confirm and not confirmed:
            reason = (
                f"tool {tool_name!r} ({risk} risk) requires explicit "
                "user confirmation"
            )
            self._record(
                "security.confirmation_required",
                tool_name,
                reason,
                actor=actor,
                store=store,
            )
            return AuthorizationResult(
                allowed=False,
                risk_level=risk,
                reason=reason,
                requires_confirmation=True,
                requires_pin=needs_pin,
                blocked_by="confirmation",
            )

        # 5. PIN gate for CRITICAL / sensitive tools (fail closed).
        if needs_pin:
            gate = pin_gate if pin_gate is not None else self._pin_gate
            if gate is None:
                reason = (
                    f"tool {tool_name!r} is CRITICAL/sensitive and requires "
                    "an active PIN session (fail closed)"
                )
                self._record(
                    "security.pin_refused",
                    tool_name,
                    reason,
                    actor=actor,
                    store=store,
                )
                return AuthorizationResult(
                    allowed=False,
                    risk_level=risk,
                    reason=reason,
                    requires_confirmation=needs_confirm,
                    requires_pin=True,
                    blocked_by="pin",
                )
            pin_ok, pin_reason = gate()
            if not pin_ok:
                self._record(
                    "security.pin_refused",
                    tool_name,
                    pin_reason or "PIN locked",
                    actor=actor,
                    store=store,
                )
                return AuthorizationResult(
                    allowed=False,
                    risk_level=risk,
                    reason=pin_reason or "PIN unlock required",
                    requires_confirmation=needs_confirm,
                    requires_pin=True,
                    blocked_by="pin",
                )

        # 6. Zero-trust allowlist + policy check when configured.
        if self.zero_trust is not None:
            zt_ok, zt_reason = self.zero_trust.check(
                tool, payload, confirmed=confirmed
            )
            if not zt_ok:
                self._record(
                    "security.zero_trust_refused",
                    tool_name,
                    zt_reason,
                    actor=actor,
                    store=store,
                )
                return AuthorizationResult(
                    allowed=False,
                    risk_level=risk,
                    reason=f"zero-trust refusal: {zt_reason}",
                    requires_confirmation=needs_confirm,
                    requires_pin=needs_pin,
                    blocked_by="zero_trust",
                )

        # 7. Audit permitted consequential executions.
        if risk != RISK_LOW:
            active_store = store if store is not None else self.store
            if active_store is not None:
                _audit.record_tool_execution(active_store, tool_name, payload)
        return AuthorizationResult(
            allowed=True,
            risk_level=risk,
            reason="authorized",
            requires_confirmation=needs_confirm,
            requires_pin=needs_pin,
        )

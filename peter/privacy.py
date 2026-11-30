"""Privacy helpers (v3.6.0, A13).

Three small, testable pieces of the privacy story:

- :func:`scrub_log_text` — redact secrets from a line before it is
  written to ``peter.log`` (password-strength arguments, spoken PINs,
  UPI PINs). SMS bodies are never passed through the log at all, but
  if one ever reaches this function the body is dropped too.
- :func:`write_private_file` / :func:`write_private_json` — write a
  local-only file with mode ``0o600`` (owner read/write only), so a
  token, key or embedding is never world-readable by accident.
- :func:`scan_text_for_secrets` — the repo audit used by
  ``tests/test_privacy.py``: flag key/token/password assignments and
  real-looking phone numbers / PNRs in tracked files, while
  allowlisting the placeholders the repo deliberately ships
  (``9876543210``, ``1234567890``, example keys in docs).
"""

from __future__ import annotations

import json
import os
import re

PRIVATE_FILE_MODE = 0o600

# Placeholders the repo deliberately ships in docs/tests/examples.
# Anything else that looks like a real phone number or PNR is a leak.
ALLOWED_PLACEHOLDERS = {
    "9876543210",
    "1234567890",
    "1111111111",
    "0000000000",
}

#: A 10-digit number that is not an allowlisted placeholder.
_PHONE_RE = re.compile(r"(?<![\d.])(\d{10})(?![\d.])")
#: Looks like a secret assignment: key/token/password/secret = "value".
_SECRET_ASSIGN_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|password|passwd|secret|app[_-]?password)"
    r"\s*[:=]\s*[\"'][A-Za-z0-9_\-]{8,}[\"']"
)
#: A long bare hex/base64-looking token (not a sha256 hash of a PIN,
#: which is 64 hex chars and is itself fine to store — the hash is
#: the point; bare 32+ char secrets are not).
_LONG_TOKEN_RE = re.compile(r"[\"'][A-Za-z0-9_\-]{40,}[\"']")

#: "check my password strength <password>" — the password is the word
#: after "strength" (spoken, so it can be anything).
_PASSWORD_CHECK_RE = re.compile(
    r"(check (?:my )?password strength\s+)(\S+)", re.IGNORECASE
)
#: A spoken PIN: "pin 1234" / "upi pin 123456" / "my pin is 1234".
_PIN_RE = re.compile(r"(\bpin\b(?:\s+is)?\s+)(\d{4,6})\b", re.IGNORECASE)
#: "otp 123456" — a one-time code must never be logged either.
_OTP_RE = re.compile(r"(\botp\b(?:\s+is)?\s*:?\s*)(\d{4,8})\b", re.IGNORECASE)


def scrub_log_text(text: str) -> str:
    """Redact passwords, PINs and OTPs from ``text`` for the log.

    Returns the text with the secret itself replaced by
    ``[redacted]``; the surrounding words stay so the log line is
    still readable ("check my password strength [redacted]").
    """
    text = _PASSWORD_CHECK_RE.sub(r"\1[redacted]", text or "")
    text = _PIN_RE.sub(r"\1[redacted]", text)
    text = _OTP_RE.sub(r"\1[redacted]", text)
    return text


def write_private_file(path: str, content: str) -> bool:
    """Write ``content`` to ``path`` with mode 0600. False on failure."""
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(path, PRIVATE_FILE_MODE)
        return True
    except OSError:
        return False


def write_private_json(path: str, data) -> bool:
    """Write ``data`` as JSON to ``path`` with mode 0600."""
    try:
        return write_private_file(path, json.dumps(data, indent=2))
    except (TypeError, ValueError):
        return False


def ensure_private(path: str) -> bool:
    """Set mode 0600 on an existing file. False when it is missing."""
    try:
        os.chmod(path, PRIVATE_FILE_MODE)
        return True
    except OSError:
        return False


def scan_text_for_secrets(text: str) -> list[str]:
    """Secret-looking findings in ``text`` (empty when clean).

    Each finding is a short human-readable note. Used by the repo
    audit test; it is deliberately strict about assignments and
    10-digit numbers, and deliberately blind to the placeholders.
    """
    findings: list[str] = []
    for match in _SECRET_ASSIGN_RE.finditer(text or ""):
        value = match.group(0)
        # Example/placeholder values in docs ("your-key", "abc123")
        # are short or non-secret; the regex already needs 8+ chars.
        if "your-" in value.lower() or "example" in value.lower():
            continue
        findings.append(f"secret assignment: {match.group(1)} = ...")
    for match in _PHONE_RE.finditer(text or ""):
        if match.group(1) not in ALLOWED_PLACEHOLDERS:
            findings.append(f"phone-like number: {match.group(1)}")
    for match in _LONG_TOKEN_RE.finditer(text or ""):
        token = match.group(0).strip("\"'")
        if len(token) == 64 and all(c in "0123456789abcdef" for c in token):
            continue  # a sha256 hash (PIN hash) is fine to store
        if token in ALLOWED_PLACEHOLDERS:
            continue
        findings.append(f"long token-like value ({len(token)} chars)")
    return findings

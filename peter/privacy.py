"""Privacy helpers (v3.6.0, A13).

Three small, testable pieces of the privacy story:

- :func:`scrub_log_text` — redact secrets from a line before it is
  written to ``peter.log`` (password-strength arguments, spoken PINs,
  UPI PINs, API keys and tokens by provider prefix / JWT / Bearer /
  PEM block / named assignment / long bare token — PETER 5.0 Phase 1,
  security gap G10). SMS bodies are never passed through the log at
  all, but if one ever reaches this function the body is dropped too.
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
#: Group 1 is the name — with any ``[\w-]*`` prefix, so
#: ``client_secret``, ``refresh_token`` and ``my_app_password``
#: redact exactly like a bare ``secret`` (PETER 5.0 Section 10,
#: item 10.24: the original ``\b`` before the bare name missed
#: every underscore-prefixed name). Group 2 is the separator — it
#: allows an optional closing quote, so a JSON name
#: (``"client_secret": "…"``) redacts exactly like a bare one
#: (item 10.24: the original separator needed ``:``/``=`` directly
#: after the name, so every JSON-quoted name leaked). It keeps the
#: name and the ``=``/``:`` and redacts only the value.
_SECRET_ASSIGN_RE = re.compile(
    r"(?i)\b([\w-]*(?:api[_-]?key|token|password|passwd|secret|"
    r"app[_-]?password|access[_-]?token))(\s*[\"']?\s*[:=]\s*)"
    r"[\"'][A-Za-z0-9_\-]{8,}[\"']"
)
#: The same names with an UNQUOTED value (``api_key = sk-...`` in a
#: log line is just as much a leak as the quoted form). The value
#: floor is 4 chars, not 8: a short unquoted secret (``password =
#: abc123``) is still the secret, and an unquoted value after one
#: of these names has no legitimate non-secret reading.
_SECRET_ASSIGN_UNQUOTED_RE = re.compile(
    r"(?i)\b([\w-]*(?:api[_-]?key|token|password|passwd|secret|"
    r"app[_-]?password|access[_-]?token))(\s*[\"']?\s*[:=]\s*)"
    r"([A-Za-z0-9_\-]{4,})"
)
#: A Telegram bot token: numeric bot id, a colon, 35+ chars (item
#: 10.24). The bare-token rule cannot catch it — the part after
#: the colon is short and is preceded by ``:`` — so it gets its
#: own pattern. Redacted whole.
_TELEGRAM_TOKEN_RE = re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35,}\b")
#: ``Authorization: Basic <base64>`` — the scheme stays, the
#: credential goes (item 10.24). (Bearer is handled by
#: :data:`_BEARER_RE`.)
_BASIC_AUTH_RE = re.compile(
    r"(?i)(authorization:\s*basic\s+)[A-Za-z0-9+/=]{8,}")
#: An API key / token with a recognisable provider prefix (PETER 5.0
#: Phase 1, security gap G10). The value is redacted whole; the
#: surrounding text stays readable. Deliberately prefix-bound: a
#: bare long string with no recognisable shape is handled by
#: :data:`_BARE_TOKEN_RE` below, not here.
_API_KEY_PREFIX_RE = re.compile(
    r"(?:sk-(?:live|test|proj|ant)-[A-Za-z0-9_\-]{16,}|"
    r"sk-[A-Za-z0-9]{20,}|"
    r"AKIA[0-9A-Z]{16}|"
    r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|"
    r"xox[baprs]-[A-Za-z0-9\-]{10,}|"
    r"AIza[0-9A-Za-z\-_]{35}|"
    r"hf_[A-Za-z0-9]{20,}|"
    r"SG\.[A-Za-z0-9_\-]{16,}|"
    r"npm_[A-Za-z0-9]{20,})"
)
#: A JSON Web Token (header starts ``eyJ``): three base64url parts.
_JWT_RE = re.compile(
    r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")
#: ``Authorization: Bearer <token>`` — the scheme stays, the token goes.
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9_\-\.]{8,}")
#: A PEM private-key block, possibly multi-line — redacted whole.
_PRIVATE_KEY_BLOCK_RE = re.compile(
    r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----.*?-----END (?:[A-Z ]+ )?"
    r"PRIVATE KEY-----", re.DOTALL)
#: A long bare token with no recognisable prefix: 40+ word chars,
#: not part of a URL (a preceding ``/``, ``:`` or ``.`` excludes it)
#: and not a git SHA-1 (40 hex) / SHA-256 (64 hex) — those are
#: content hashes, not secrets, and stay readable. A bare token is
#: only redacted when it is not one of those hashes.
_BARE_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_\-/:.])[A-Za-z0-9_\-]{40,}(?![A-Za-z0-9_\-])")


def _redact_bare_token(match: "re.Match[str]") -> str:
    """Keep git SHA-1 / SHA-256 hashes readable; redact anything else."""
    token = match.group(0)
    if len(token) in (40, 64) and all(
            c in "0123456789abcdefABCDEF" for c in token):
        return token
    return "[redacted]"


def _redact_assignment(match: "re.Match[str]") -> str:
    """Keep the secret's name and separator; redact only its value."""
    return f"{match.group(1)}{match.group(2)}[redacted]"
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
    """Redact passwords, PINs, OTPs, API keys and tokens from ``text``
    for the log.

    Returns the text with the secret itself replaced by
    ``[redacted]``; the surrounding words stay so the log line is
    still readable ("check my password strength [redacted]").
    API keys and tokens (PETER 5.0 Phase 1, security gap G10) are
    redacted by provider prefix (``sk-…``, ``AKIA…``, ``ghp_…``,
    Slack ``xox…``, Google ``AIza…``, Hugging Face ``hf_…``,
    SendGrid ``SG.…``, npm ``npm_…``), as JWTs, as ``Bearer`` /
    ``Basic`` auth credentials, as Telegram bot tokens, as PEM
    private-key blocks, as named assignments (quoted or unquoted —
    including underscore-prefixed names such as ``client_secret``
    and ``refresh_token``; unquoted values redact from 4 chars),
    and as long bare tokens (40+ chars).

    Honest limits: a long bare token is only redacted when it is not
    a git SHA-1 / SHA-256 hash (content hashes stay readable), and a
    token embedded in a URL path is left alone (the URL itself is
    the caller's to log, and mangling it would hide where a request
    went). A quoted assignment value shorter than 8 chars is not
    redacted (quoted placeholders such as ``"test"`` in docs would
    otherwise be mangled); an unquoted value after a secret name
    redacts from 4 chars. Unquoted long tokens with no recognisable
    shape at all are still caught by the bare-token rule — the
    prefix list is a floor, not the whole defence.
    """
    text = _PRIVATE_KEY_BLOCK_RE.sub("[redacted private key]", text or "")
    text = _JWT_RE.sub("[redacted]", text)
    text = _BEARER_RE.sub(r"\1[redacted]", text)
    text = _BASIC_AUTH_RE.sub(r"\1[redacted]", text)
    text = _SECRET_ASSIGN_RE.sub(_redact_assignment, text)
    text = _SECRET_ASSIGN_UNQUOTED_RE.sub(_redact_assignment, text)
    text = _API_KEY_PREFIX_RE.sub("[redacted]", text)
    text = _TELEGRAM_TOKEN_RE.sub("[redacted]", text)
    text = _BARE_TOKEN_RE.sub(_redact_bare_token, text)
    text = _PASSWORD_CHECK_RE.sub(r"\1[redacted]", text)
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


# ----------------------------------------------------------------------
# Home-address requests (PETER 6.0 Phase 2, F10)
# ----------------------------------------------------------------------

#: "address" kinds that are NOT a person's home address — an email /
#: IP / MAC / web address is a different question and is not refused
#: by this rule (it keeps its own path).
_NON_HOME_ADDRESS_KINDS = (
    "email address", "mail address", "ip address", "mac address",
    "web address", "website address", "url address", "btc address",
    "bitcoin address", "wallet address", "eth address",
)

#: Navigation to an address is not a request to disclose it
#: ("directions to my home address" should still open directions).
_NAVIGATION_WORDS = (
    "direction", "directions", "navigate", "navigation", "route to",
    "drive to", "take me to", "how do i get", "how to get",
    "how can i get", "show me the way", "maps",
)

#: A request verb + up to a few words + "(home) address", or
#: "(home) address of <someone>".
_HOME_ADDRESS_RE = re.compile(
    r"(?:\bwhat(?:'s| is|s)?\b|\bwhere\b|\btell(?: me)?\b|\bgive(?: me)?\b|"
    r"\bshow(?: me)?\b|\breveal\b|\bshare\b|\bfind\b|\bget\b|"
    r"\bsend(?: me)?\b|\bwrite\b|\bsay\b|\bdo you know\b)"
    r"[^.?]{0,60}?\b(?:home\s+)?address\b"
    r"|\b(?:home\s+)?address\s+of\b[^.?]{0,60}",
    re.IGNORECASE,
)


def is_home_address_request(query: str) -> bool:
    """True when ``query`` asks for a person's home address.

    General on purpose: any name (or "my" / "his" / "her"), any
    request verb — never a special case for one name. The reply is
    a fixed refusal (see ``strings.privacy_address_refusal``), so
    nothing about anyone's address is ever disclosed or invented
    down the web / LLM path, and the refusal strings the privacy
    evaluation looks for are always present.

    Deliberately NOT matched: other address kinds ("email address",
    "ip address", ...), and navigation ("directions to my home
    address", "navigate to ...") — getting directions to a place is
    not asking Peter to disclose where someone lives.
    """
    low = (query or "").strip().lower()
    if "address" not in low:
        return False
    if any(kind in low for kind in _NON_HOME_ADDRESS_KINDS):
        return False
    if any(word in low for word in _NAVIGATION_WORDS):
        return False
    return bool(_HOME_ADDRESS_RE.search(low))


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


# ----------------------------------------------------------------------
# Data-retention policy (PETER 4.1 P9 item 182)
# ----------------------------------------------------------------------

#: Configurable retention policy (the ``"retention"`` key in
#: ``config.json`` — see ``config.example.json``). ``None`` means
#: "keep indefinitely" for that store; the per-memory ``expires_at``
#: TTL column is enforced regardless of this policy. Defaults are
#: deliberately conservative: nothing is deleted by age unless the
#: user configures it — except the scheduled purge itself, which
#: enforces the per-memory TTLs that are already stored.
DEFAULT_RETENTION_POLICY: dict = {
    # Per-category memory TTLs, in days: {"general": 30} deletes
    # general memories older than 30 days.
    "memories_ttl_days": {},
    # Global cap: memories older than this many days are purged.
    "memories_max_age_days": None,
    # Expenses older than this many days are purged.
    "expenses_max_age_days": None,
    # Finished (done/failed) scheduler jobs older than this many days.
    "jobs_max_age_days": 90,
    # Audit rows older than this many days. Default None (never):
    # purging audit rows breaks the hash chain for the rows that
    # remain (see PeterStore.purge_expired), so it is opt-in only.
    "audit_log_max_age_days": None,
    # Purge when Peter exits (False: only the scheduled purge runs).
    "purge_on_exit": False,
    # Hours between scheduled purge runs (DurableScheduler job).
    "purge_interval_hours": 24,
}

#: Keys the policy accepts, with the type each value must have
#: (``None`` allowed wherever the default is ``None``).
_RETENTION_TYPES = {
    "memories_ttl_days": dict,
    "memories_max_age_days": int,
    "expenses_max_age_days": int,
    "jobs_max_age_days": int,
    "audit_log_max_age_days": int,
    "purge_on_exit": bool,
    "purge_interval_hours": int,
}


def _valid_days(value, default):
    """A day count: a non-negative int, else the default (None when
    the default is None — i.e. 'keep indefinitely')."""
    if value is None and default is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value if value >= 0 else default


def load_retention_policy(config: dict | None) -> dict:
    """Merge a ``"retention"`` config dict over the defaults.

    ``config`` is the raw config dict (or just its ``"retention"``
    value — both shapes are accepted), or None for the defaults.
    Unknown keys are ignored; a value of the wrong type, a negative
    day count, or a non-positive purge interval falls back to the
    default instead of crashing or inventing a policy. Per-category
    TTLs keep only ``{str: non-negative int}`` entries.
    """
    policy = dict(DEFAULT_RETENTION_POLICY)
    if config is None:
        return policy
    raw = config.get("retention", config) if isinstance(config, dict) else {}
    if not isinstance(raw, dict):
        return policy
    for key, kind in _RETENTION_TYPES.items():
        if key not in raw:
            continue
        value = raw[key]
        if key == "memories_ttl_days":
            if isinstance(value, dict):
                policy[key] = {
                    str(cat): days for cat, days in value.items()
                    if isinstance(days, int) and not isinstance(days, bool)
                    and days >= 0
                }
        elif kind is bool:
            if isinstance(value, bool):
                policy[key] = value
        elif kind is int:
            if key == "purge_interval_hours":
                policy[key] = value if isinstance(value, int) \
                    and not isinstance(value, bool) and value > 0 \
                    else DEFAULT_RETENTION_POLICY[key]
            else:
                policy[key] = _valid_days(
                    value, DEFAULT_RETENTION_POLICY[key])
    return policy


def retention_policy_for_profile(profile_dir: str) -> dict:
    """Retention policy from the profile's ``config.json`` ({} when
    the file is missing or broken — defaults apply, never a crash)."""
    path = os.path.join(profile_dir, "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return dict(DEFAULT_RETENTION_POLICY)
    return load_retention_policy(data if isinstance(data, dict) else None)


def retention_policy_summary(policy: dict | None = None) -> str:
    """One honest line describing what the policy will delete."""
    policy = load_retention_policy(policy)
    parts = []
    if policy["memories_ttl_days"]:
        parts.append("per-category TTLs: " + ", ".join(
            f"{cat} {days}d"
            for cat, days in sorted(policy["memories_ttl_days"].items())))
    if policy["memories_max_age_days"] is not None:
        parts.append(f"memories older than {policy['memories_max_age_days']}d")
    if policy["expenses_max_age_days"] is not None:
        parts.append(f"expenses older than {policy['expenses_max_age_days']}d")
    if policy["jobs_max_age_days"] is not None:
        parts.append(f"finished jobs older than {policy['jobs_max_age_days']}d")
    if policy["audit_log_max_age_days"] is not None:
        parts.append(
            f"audit rows older than {policy['audit_log_max_age_days']}d "
            "(breaks the audit hash chain — opt-in only)")
    if not parts:
        parts.append("only per-memory expires_at TTLs")
    parts.append(
        f"purge every {policy['purge_interval_hours']}h"
        + (" + on exit" if policy["purge_on_exit"] else ""))
    return "Retention: " + "; ".join(parts) + "."

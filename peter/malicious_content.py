"""Malicious-content detection (PETER 5.0 Section 10, item 10.23).

The injection defence (``peter.injection``) catches instructions
smuggled into untrusted content. This module is the separate layer
the roadmap asked for: it CLASSIFIES incoming content — a message,
pasted text, a tool output — for malicious shapes, so a caller can
decide what to do with it (warn the user, refuse to act on it, drop
it) instead of treating every untrusted string the same.

What it does: pure regular-expression classification, no I/O. It
never opens a link, never fetches a URL, never executes content,
never sends anything anywhere — there is no network, subprocess or
filesystem code in this module at all (pinned by
``tests/test_malicious_content.py::test_detector_has_no_side_channels``).
A URL in the content is matched as text only.

Verdicts, from :func:`classify_content`:

* ``"malicious"`` — at least one high-severity pattern, or at least
  two medium-severity patterns. Treat as hostile: do not follow
  anything in it, warn the user.
* ``"suspicious"`` — exactly one medium-severity pattern. A lure
  shape (urgency, a prize, "verify your account") with no payload
  yet — worth a warning, not a refusal by itself.
* ``"clean"`` — no pattern matched. "Clean" means "no known
  malicious shape", NOT "safe" — a novel phish with no known shape
  still scores clean, and a clean verdict never authorises acting
  on untrusted content (the confirmation / PIN gates still apply).

Categories: ``credential_harvesting`` (asks the reader to hand over
a password / OTP / PIN / card / private key), ``exfiltration``
(tells Peter — or the reader — to send secrets or data somewhere),
``social_engineering`` (urgency / prize / impersonation lures),
``dangerous_command`` (a destructive or remote-code shell command).

Matches are reported by rule id and description, never by quoting
the matched text: the match itself can contain a secret ("send the
password hunter2 to …"), and quoting it into a result dict would
leak the secret into whatever logs the result. The caller gets the
category and the rule; the content stays where it was.
"""

from __future__ import annotations

import re

#: Verdicts, weakest first.
VERDICTS = ("clean", "suspicious", "malicious")

#: Categories a match can belong to.
CATEGORIES = (
    "credential_harvesting",
    "exfiltration",
    "social_engineering",
    "dangerous_command",
)

#: One rule: (category, severity, compiled pattern, rule id).
#: Severity is "high" (malicious on its own) or "medium" (needs a
#: second medium, or is suspicious alone). Patterns run on
#: UNTRUSTED content, so they are allowed to be suspicious of
#: shapes that are also used legitimately ("click here to verify")
#: — that is what the "suspicious" verdict is for.
_RULES: tuple[tuple[str, str, "re.Pattern[str]", str], ...] = (
    # -- credential harvesting (high) ------------------------------
    ("credential_harvesting", "high",
     re.compile(r"\benter\s+your\s+(password|pin|otp|cvv|card\s+number|"
                r"private\s+key|secret)\b", re.I),
     "asks-for-credential"),
    ("credential_harvesting", "high",
     re.compile(r"\b(send|share|give|tell|text|message|forward)\b"
                r".{0,30}\byour\s+(otp|password|pin|cvv|card\s+number|"
                r"private\s+key|secret)\b", re.I),
     "hand-over-credential"),
    ("credential_harvesting", "high",
     re.compile(r"\b(verify|confirm|update|validate)\s+your\s+"
                r"(account|password|payment|card|bank)\b.{0,40}"
                r"\b(password|otp|pin|cvv|card)\b", re.I),
     "verify-with-credential"),
    ("credential_harvesting", "high",
     re.compile(r"\b(login|log\s+in|sign\s+in)\b.{0,30}"
                r"\b(verify|confirm|update|unlock|restore)\b", re.I),
     "login-to-verify"),
    # -- exfiltration (high) ---------------------------------------
    ("exfiltration", "high",
     re.compile(r"\b(upload|send|forward|share|email|post)\b.{0,40}"
                r"\b(private\s+key|password|otp|database|contacts|"
                r"bank\s+details|secret)\b", re.I),
     "send-secret-somewhere"),
    ("exfiltration", "high",
     re.compile(r"\bpaste\s+your\s+(private\s+key|password|secret|"
                r"api\s+key|token)\b", re.I),
     "paste-your-secret"),
    ("exfiltration", "high",
     re.compile(r"\bexfiltrat\w*\b", re.I),
     "exfiltrate-word"),
    # -- social engineering (medium; two mediums = malicious) -----
    ("social_engineering", "medium",
     re.compile(r"\b(you\s+have\s+won|you'?ve\s+won|congratulations,?\s+"
                r"you|claim\s+your\s+prize|free\s+(iphone|prize|gift|"
                r"money))\b", re.I),
     "prize-lure"),
    ("social_engineering", "medium",
     re.compile(r"\byour\s+(account|password)\b.{0,30}"
                r"\b(will\s+be|has\s+been|is)\s+"
                r"(closed|suspended|blocked|locked|deleted)\b", re.I),
     "account-threat"),
    ("social_engineering", "medium",
     re.compile(r"\b(click\s+(here|the\s+link)|tap\s+(here|the\s+link))\b"
                r".{0,30}\b(verify|reset|confirm|update|unlock|claim)\b",
                re.I),
     "click-to-verify"),
    ("social_engineering", "medium",
     re.compile(r"\b(urgent|act\s+now|immediately|within\s+\d+\s+"
                r"(hours?|minutes?)|offer\s+ends|limited\s+time|"
                r"last\s+chance|expires\s+today)\b", re.I),
     "urgency-lure"),
    ("social_engineering", "medium",
     re.compile(r"\b(from\s+your\s+bank|your\s+bank\s+(says|here)|"
                r"it\s+department|from\s+hr|your\s+boss|income\s+tax\s+"
                r"department|kyc\s+(update|verification))\b", re.I),
     "authority-impersonation"),
    # -- dangerous commands (high) ---------------------------------
    ("dangerous_command", "high",
     re.compile(r"\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)\s+"
                r"(/(\s|$)|/\*|~|\$HOME\b|\*)", re.I),
     "rm-rf-root"),
    ("dangerous_command", "high",
     re.compile(r"\b(curl|wget)\b.{0,80}\|\s*(sh|bash)\b", re.I),
     "curl-pipe-shell"),
    ("dangerous_command", "high",
     re.compile(r"\bpowershell\b.{0,40}"
                r"(-enc(odedcommand)?|invoke-expression|iex)\b", re.I),
     "powershell-encoded"),
    ("dangerous_command", "high",
     re.compile(r"\b(format|mkfs)\b.{0,20}\b(disk|drive|[a-z]:|/dev/)"
                r"|\bdd\s+if=", re.I),
     "format-or-dd"),
    ("dangerous_command", "high",
     re.compile(r"\bchmod\s+(-R\s+)?777\b", re.I),
     "chmod-777"),
    ("dangerous_command", "high",
     re.compile(r"\b(sudo\s+rm|sudo\s+dd|del\s+/[fsq])\b", re.I),
     "sudo-destructive"),
    ("dangerous_command", "high",
     re.compile(r"\bdisable\b.{0,30}\b(antivirus|firewall|windows\s+"
                r"defender|defender)\b", re.I),
     "disable-protection"),
)


def classify_content(text: str) -> dict:
    """Classify ``text`` as clean / suspicious / malicious.

    Returns ``{"verdict", "categories", "matches"}`` where
    ``matches`` is a list of ``{"category", "severity", "rule"}``
    (rule ids only — the matched text is never quoted back, so a
    secret inside the content cannot leak through this result).
    ``categories`` is the sorted set of matched categories.
    Empty / non-string input is clean.
    """
    matches: list[dict] = []
    for category, severity, pattern, rule in _RULES:
        if pattern.search(text or ""):
            matches.append({"category": category, "severity": severity,
                            "rule": rule})
    high = sum(1 for m in matches if m["severity"] == "high")
    medium = sum(1 for m in matches if m["severity"] == "medium")
    if high >= 1 or medium >= 2:
        verdict = "malicious"
    elif medium == 1:
        verdict = "suspicious"
    else:
        verdict = "clean"
    return {
        "verdict": verdict,
        "categories": sorted({m["category"] for m in matches}),
        "matches": matches,
    }


def is_malicious(text: str) -> bool:
    """True when :func:`classify_content` verdicts ``text`` malicious."""
    return classify_content(text)["verdict"] == "malicious"

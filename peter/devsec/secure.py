"""Secure-dev recommendations (PETER 4.0, Phase 7, Part 3 section G,
item 54).

Read-only static checks over a LOCAL codebase: hardcoded-secret
patterns, overly broad file permissions, and plaintext credential
files. Findings are reported; files are never modified and findings
are never sent anywhere.

Secret values are NEVER included in output — a finding records the
file, line number and pattern name only, plus a redacted preview
(``***``) so the user can locate the line themselves. This module does
not open, probe or test any credential, and it must never be used on a
codebase the user does not own or have permission to review.

Authorised use only: scan codebases the user owns, with the user's
approval for that use.
"""

from __future__ import annotations

import re
import stat
from pathlib import Path

MAX_FILES = 20_000
MAX_FILE_BYTES = 2_000_000

_SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv", "node_modules", ".tox",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
    ".eggs", "htmlcov",
}

# NOTE: these patterns detect *likely* hardcoded secrets in source the
# user owns. They are heuristics, not proof — a match may be a test
# fixture or a placeholder. Every finding must be reviewed by a human.
SECRET_PATTERNS = (
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("aws_secret_assignment", re.compile(
        r"(?i)\baws[_-]?secret[_-]?access[_-]?key\s*=\s*['\"][^'\"]+['\"]")),
    ("private_key_header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("api_key_assignment", re.compile(
        r"(?i)\b(api[_-]?key|apikey)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]")),
    ("password_assignment", re.compile(
        r"(?i)\bpassword\s*[:=]\s*['\"][^'\"]{4,}['\"]")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-.]{20,}")),
    ("generic_secret_assignment", re.compile(
        r"(?i)\b(secret|token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("jwt_like", re.compile(r"\beyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")),
)

# Files that commonly hold plaintext credentials. Only the NAME and
# permissions are reported; contents are never read by this module.
CREDENTIAL_FILENAMES = {
    ".env", ".env.local", ".env.production", "credentials.json",
    "credentials.yaml", "credentials.yml", "secrets.json", "secrets.yaml",
    "id_rsa", "id_ed25519", "id_dsa", "id_ecdsa", ".netrc", ".aws",
    "service-account.json", "keystore.jks",
}
CREDENTIAL_SUFFIXES = (".pem", ".key", ".p12", ".pfx")


def _iter_files(root: Path):
    count = 0
    for path in sorted(root.rglob("*")):
        if count >= MAX_FILES:
            break
        if path.is_dir():
            continue
        if any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        count += 1
        yield path


def scan_secrets(path: str | Path) -> dict:
    """Scan a local directory for hardcoded-secret patterns.

    Returns ``{"ok": True, "files_scanned": n, "findings": [...]}``.
    Each finding is ``{"file": ..., "line": int, "pattern": ...}`` —
    the matched value is never included. Binary files, files over the
    size cap, skipped directories and credential-named files (whose
    contents are never read) are not scanned. Read-only.
    """
    try:
        root = Path(path)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"invalid path: {exc}"}
    if not root.exists():
        return {"ok": False, "error": f"path does not exist: {root}"}
    if not root.is_dir():
        return {"ok": False, "error": f"path is not a directory: {root}"}
    findings: list[dict] = []
    scanned = 0
    for file_path in _iter_files(root):
        # Never read credential files' contents: their existence is
        # reported by find_credential_files(); scanning them would
        # load live secrets into memory for no benefit.
        if (file_path.name in CREDENTIAL_FILENAMES
                or file_path.name.endswith(CREDENTIAL_SUFFIXES)):
            continue
        try:
            if file_path.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        try:
            text = file_path.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError):
            continue
        scanned += 1
        for line_no, line in enumerate(text.splitlines(), start=1):
            for name, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append({
                        "file": str(file_path.relative_to(root)),
                        "line": line_no,
                        "pattern": name,
                        "preview": "*** (value redacted — open the file to review)",
                    })
    return {"ok": True, "path": str(root), "files_scanned": scanned, "findings": findings}


def check_permissions(path: str | Path) -> dict:
    """Report files with overly broad permissions in a local directory.

    Flags world-writable files and credential-named files that are
    readable by group/others. Returns ``{"ok": True, "findings": [...]}``
    with ``{"file", "mode", "issue"}`` per finding. Read-only.
    """
    try:
        root = Path(path)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"invalid path: {exc}"}
    if not root.exists():
        return {"ok": False, "error": f"path does not exist: {root}"}
    if not root.is_dir():
        return {"ok": False, "error": f"path is not a directory: {root}"}
    findings: list[dict] = []
    checked = 0
    for file_path in _iter_files(root):
        try:
            mode = stat.S_IMODE(file_path.stat().st_mode)
        except OSError:
            continue
        checked += 1
        rel = str(file_path.relative_to(root))
        if mode & stat.S_IWOTH:
            findings.append({
                "file": rel, "mode": oct(mode),
                "issue": "world-writable — any local user can modify this file",
            })
        name = file_path.name
        is_credential = (
            name in CREDENTIAL_FILENAMES
            or name.endswith(CREDENTIAL_SUFFIXES)
            or name.startswith(".env")
        )
        if is_credential and (mode & (stat.S_IRGRP | stat.S_IROTH)):
            findings.append({
                "file": rel, "mode": oct(mode),
                "issue": "credential file is readable by group/others — restrict to owner-only (0600)",
            })
    return {"ok": True, "path": str(root), "files_checked": checked, "findings": findings}


def find_credential_files(path: str | Path) -> dict:
    """List plaintext credential files present in a local directory.

    Returns names and permissions only — contents are never read.
    Returns ``{"ok": True, "files": [{"file", "mode"}]}``.
    """
    try:
        root = Path(path)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"invalid path: {exc}"}
    if not root.exists():
        return {"ok": False, "error": f"path does not exist: {root}"}
    if not root.is_dir():
        return {"ok": False, "error": f"path is not a directory: {root}"}
    found: list[dict] = []
    for file_path in _iter_files(root):
        name = file_path.name
        if name in CREDENTIAL_FILENAMES or name.endswith(CREDENTIAL_SUFFIXES):
            try:
                mode = oct(stat.S_IMODE(file_path.stat().st_mode))
            except OSError:
                mode = "unknown"
            found.append({"file": str(file_path.relative_to(root)), "mode": mode})
    return {"ok": True, "path": str(root), "files": found}


def secure_review(path: str | Path) -> dict:
    """Run all three checks and return a combined recommendation report.

    Combines :func:`scan_secrets`, :func:`check_permissions` and
    :func:`find_credential_files`, plus a short list of generic
    recommendations. Nothing is modified and nothing leaves the machine.
    """
    secrets = scan_secrets(path)
    if not secrets["ok"]:
        return secrets
    permissions = check_permissions(path)
    if not permissions["ok"]:
        return permissions
    credentials = find_credential_files(path)
    if not credentials["ok"]:
        return credentials
    recommendations = [
        "Move every hardcoded secret into environment variables or a secret manager; rotate any secret that was committed.",
        "Keep credential files out of version control (check .gitignore) and set them owner-only (0600).",
        "Prefer least-privilege file permissions: 0644 for regular files, 0600 for anything sensitive.",
        "Review each finding by hand — patterns are heuristics and test fixtures can match them.",
    ]
    return {
        "ok": True,
        "path": secrets["path"],
        "files_scanned": secrets["files_scanned"],
        "secret_findings": secrets["findings"],
        "permission_findings": permissions["findings"],
        "credential_files": credentials["files"],
        "recommendations": recommendations,
    }

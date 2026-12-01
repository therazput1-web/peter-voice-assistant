"""Static file analysis, honest scope (Phase 8, 3F.39 / S5.14).

A small, read-only static scan: secret-pattern checks (reusing
``peter.devsec.secure``), suspicious shell/payload strings, and — for
APK files — the declared permissions via ``aapt2`` when it exists.
It is explicitly NOT an antivirus: a clean result means "no static
indicator found", never "this file is safe". Nothing is executed,
nothing is uploaded, nothing is quarantined; findings are reported
for a human to judge. Anything the scan cannot check (a file too
large to read, a missing ``aapt2``) is reported as unavailable,
never silently skipped.
"""

from __future__ import annotations

import os
import re
import subprocess

#: Files larger than this are not read in full (reported, not scanned).
MAX_SCAN_BYTES = 50 * 1024 * 1024
#: Text preview cap for the secret-pattern scan.
TEXT_SCAN_BYTES = 1024 * 1024

#: Shell/payload strings that deserve a human look. A match is a
#: *finding*, not a verdict — build scripts legitimately contain
#: some of these.
_SUSPICIOUS_RES = (
    (re.compile(r"powershell[^\n]{0,80}-e(?:nc|ncode)", re.IGNORECASE),
     "encoded PowerShell payload"),
    (re.compile(r"curl[^\n]{0,120}\|\s*(?:sh|bash)", re.IGNORECASE),
     "piped remote script into a shell"),
    (re.compile(r"wget[^\n]{0,120}\|\s*(?:sh|bash)", re.IGNORECASE),
     "piped remote script into a shell"),
    (re.compile(r"base64\s+-d[^\n]{0,80}\|\s*(?:sh|bash)", re.IGNORECASE),
     "base64-decoded content piped into a shell"),
    (re.compile(r"chmod\s+\+x[^\n]{0,40}&&[^\n]{0,40}(?:sh|bash|python)",
                re.IGNORECASE),
     "make-executable then run in one line"),
)

#: Android permissions that are sensitive enough to flag for review
#: when an APK declares them. Presence is not malware — Peter's own
#: APK legitimately declares INTERNET + RECORD_AUDIO — but SMS/call
#: permissions in an app that should not need them deserve a look.
SENSITIVE_PERMISSIONS = (
    "android.permission.SEND_SMS",
    "android.permission.READ_SMS",
    "android.permission.RECEIVE_SMS",
    "android.permission.CALL_PHONE",
    "android.permission.READ_CALL_LOG",
    "android.permission.READ_CONTACTS",
    "android.permission.ACCESS_FINE_LOCATION",
    "android.permission.RECORD_AUDIO",
    "android.permission.CAMERA",
    "android.permission.BIND_ACCESSIBILITY_SERVICE",
    "android.permission.SYSTEM_ALERT_WINDOW",
    "android.permission.REQUEST_INSTALL_PACKAGES",
)

NOT_ANTIVIRUS_NOTE = (
    "Static scan only — not an antivirus. A clean result means no "
    "static indicator was found, never that the file is safe."
)


def _apk_permissions(path: str) -> dict:
    """Permissions from ``aapt2 dump badging``. When aapt2 is absent
    the check is honestly unavailable."""
    try:
        result = subprocess.run(
            ["aapt2", "dump", "badging", path],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return {"available": False,
                "note": "aapt2 not installed — APK permission check unavailable"}
    if result.returncode != 0:
        return {"available": False,
                "note": "aapt2 could not read this APK",
                "error": (result.stderr or "").strip()[:200]}
    permissions = sorted(set(re.findall(
        r"uses-permission: name='([^']+)'", result.stdout or "")))
    sensitive = [p for p in permissions if p in SENSITIVE_PERMISSIONS]
    return {"available": True, "permissions": permissions,
            "sensitive": sensitive}


def scan_file(path: str) -> dict:
    """Static scan of one file. Never raises for a bad path — the
    problem is reported in the result."""
    if not os.path.exists(path):
        return {"path": path, "ok": False, "findings": [],
                "error": "file does not exist",
                "note": NOT_ANTIVIRUS_NOTE}
    if os.path.isdir(path):
        return {"path": path, "ok": False, "findings": [],
                "error": "path is a directory — use scan_path",
                "note": NOT_ANTIVIRUS_NOTE}
    size = os.path.getsize(path)
    findings: list[dict] = []
    checks: dict = {"size_bytes": size}
    if size > MAX_SCAN_BYTES:
        return {"path": path, "ok": False, "findings": findings,
                "error": f"file too large to scan ({size} bytes)",
                "note": NOT_ANTIVIRUS_NOTE}
    try:
        with open(path, "rb") as handle:
            head = handle.read(TEXT_SCAN_BYTES)
    except OSError as exc:
        return {"path": path, "ok": False, "findings": findings,
                "error": f"cannot read file: {exc}",
                "note": NOT_ANTIVIRUS_NOTE}
    try:
        text = head.decode("utf-8")
        is_text = True
    except UnicodeDecodeError:
        text = ""
        is_text = False
    checks["is_text"] = is_text
    if is_text:
        from .devsec.secure import SECRET_PATTERNS

        for line_no, line in enumerate(text.splitlines(), start=1):
            for name, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append({
                        "kind": "secret-pattern",
                        "detail": f"line {line_no}: {name} "
                                  "(value redacted — open the file to review)",
                    })
        for pattern, label in _SUSPICIOUS_RES:
            if pattern.search(text):
                findings.append({"kind": "suspicious-string",
                                 "detail": label})
    if path.lower().endswith(".apk"):
        apk = _apk_permissions(path)
        checks["apk"] = apk
        for permission in apk.get("sensitive", []):
            findings.append({"kind": "sensitive-permission",
                             "detail": f"APK declares {permission}"})
    return {"path": path, "ok": True, "findings": findings,
            "checks": checks, "note": NOT_ANTIVIRUS_NOTE}


def scan_path(path: str, max_files: int = 200) -> dict:
    """Static scan of one file or a directory tree (bounded).
    Returns per-file results plus a roll-up."""
    if os.path.isfile(path):
        results = [scan_file(path)]
    elif os.path.isdir(path):
        results = []
        for root, dirs, names in os.walk(path):
            dirs[:] = sorted(d for d in dirs
                             if d not in ("__pycache__", ".git"))
            for name in sorted(names):
                if len(results) >= max_files:
                    break
                results.append(scan_file(os.path.join(root, name)))
            if len(results) >= max_files:
                break
    else:
        return {"path": path, "ok": False, "results": [],
                "error": "path does not exist",
                "note": NOT_ANTIVIRUS_NOTE}
    total_findings = sum(len(r["findings"]) for r in results)
    return {"path": path, "ok": True, "results": results,
            "files_scanned": len(results),
            "total_findings": total_findings,
            "note": NOT_ANTIVIRUS_NOTE}

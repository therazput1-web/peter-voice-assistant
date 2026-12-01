"""Basic static APK scan (moved verbatim from ``android/peter_android.py``).

Basic static check of APK files before installing. NOT a full
antivirus: real protection is Google Play Protect plus installing
only from the Play Store.
"""

from __future__ import annotations

import os
import re


DANGEROUS_COMBOS = [
    ({"android.permission.SEND_SMS", "android.permission.READ_CONTACTS", "android.permission.RECEIVE_BOOT_COMPLETED"},
     "Can send SMS, read contacts and start on boot — classic SMS-fraud combo"),
    ({"android.permission.BIND_DEVICE_ADMIN"},
     "Asks for device-admin rights — can lock or wipe the phone"),
    ({"android.permission.READ_SMS", "android.permission.INTERNET"},
     "Can read SMS messages and send data online — OTP theft risk"),
    ({"android.permission.SYSTEM_ALERT_WINDOW", "android.permission.BIND_ACCESSIBILITY_SERVICE"},
     "Can draw over other apps and read the screen — overlay-scam risk"),
    ({"android.permission.READ_SMS", "android.permission.SEND_SMS"},
     "Can read and send SMS without you seeing it"),
]

SUSPICIOUS_PACKAGE_WORDS = [
    "systemupdate", "system-update", "googleplay", "google-play",
    "playstore", "play-store", "securityupdate",
]


def _apk_strings(data: bytes) -> list:
    """Printable ASCII strings (4+ chars) from binary data.

    Real manifests store text as UTF-16LE, so both encodings are tried.
    This is approximate — a basic static check, not a full parser.
    """
    strings = []
    text = data.decode("ascii", errors="ignore")
    strings.extend(re.findall(r"[ -~]{4,}", text))
    text16 = data.decode("utf-16-le", errors="ignore")
    strings.extend(re.findall(r"[ -~]{4,}", text16))
    return strings


def _manifest_tokens(strings: list) -> list:
    """Split extracted manifest strings into tokens.

    Real manifests separate strings with non-printable bytes, but a
    plain-text manifest may run them together with spaces or quotes —
    split those too so permissions and package names are still found.
    """
    tokens = []
    for s in strings:
        tokens.extend(re.split(r"[\s\"'=<>,;]+", s))
    return [t for t in tokens if t]


def _guess_package(strings: list) -> str:
    """Best-guess package name from manifest strings (may be empty)."""
    for s in strings:
        if s.startswith("android.permission."):
            continue
        if re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+", s or ""):
            return s
    return ""


def scan_apk_file(path: str):
    """Basic static check of one APK. Returns (verdict, package, [reasons]).

    Verdict is SAFE or SUSPICIOUS. This checks the app's requested
    permissions and package name only — it is NOT a full antivirus.
    """
    import zipfile

    try:
        with zipfile.ZipFile(path) as zf:
            try:
                manifest = zf.read("AndroidManifest.xml")
            except KeyError:
                return "SUSPICIOUS", "", ["No AndroidManifest.xml — not a real app file"]
    except (OSError, zipfile.BadZipFile):
        return "SUSPICIOUS", "", ["Could not open the file as an APK (zip)"]
    strings = _apk_strings(manifest)
    tokens = _manifest_tokens(strings)
    permissions = {t for t in tokens if t.startswith("android.permission.")}
    package = _guess_package(tokens)
    reasons = []
    for combo, reason in DANGEROUS_COMBOS:
        if combo.issubset(permissions):
            reasons.append(reason)
    low_package = package.lower()
    for word in SUSPICIOUS_PACKAGE_WORDS:
        if word in low_package:
            reasons.append(
                f"Package name looks like a fake system app ('{word}' in {package})"
            )
            break
    verdict = "SUSPICIOUS" if reasons else "SAFE"
    return verdict, package, reasons


def scan_apks_in_folder(folder: str):
    """Scan every .apk in a folder. Returns [(path, verdict, package, reasons)]."""
    results = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return results
    for name in names:
        if name.lower().endswith(".apk"):
            path = os.path.join(folder, name)
            verdict, package, reasons = scan_apk_file(path)
            results.append((path, verdict, package, reasons))
    return results


def default_downloads_folder() -> str:
    """Best-guess Downloads folder on the phone."""
    candidates = [
        os.path.expanduser("~/storage/downloads"),
        "/sdcard/Download",
        os.path.expanduser("~/storage/shared/Download"),
    ]
    for folder in candidates:
        if os.path.isdir(folder):
            return folder
    return candidates[0]

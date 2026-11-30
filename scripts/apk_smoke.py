"""APK smoke suite (v3.6.0, A14) — pre-phone checks for the Peter APK.

Runs against a built APK (default: ~/workspace/peter-apk/
peter-v1-debug.apk) and asserts what the phone test (B1) starts
from:

- ``aapt2 dump badging``: package is com.peter.voiceassistant, the
  launcher activity is MainActivity, and the permissions are exactly
  the intended set (INTERNET + RECORD_AUDIO — no surprise
  permissions, no SMS/location/camera).
- ``apksigner verify`` passes (signed, v2 signature present).
- ``zipalign -c`` passes (aligned for install).
- ``classes.dex`` exists and contains the Peter classes.
- The APK is a reasonable size (< 20 MB for a v1 face app).

Exit 0 when every assertion passes; exit 1 otherwise. The JSON
report goes to the scratch dir (or --out). Run it as part of the
build pipeline so every APK the phone receives is pre-checked.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_APK = os.path.join(
    os.path.expanduser("~"), "workspace", "peter-apk", "peter-v1-debug.apk"
)
DEFAULT_OUT_DIR = os.path.join(
    os.path.expanduser("~"), "workspace", "peter-v36-scratch"
)
SDK = os.environ.get("ANDROID_SDK_ROOT", os.path.join(os.path.expanduser("~"), "Android", "sdk"))
BUILD_TOOLS = os.path.join(SDK, "build-tools", "34.0.0")

EXPECTED_PACKAGE = "com.peter.voiceassistant"
EXPECTED_PERMISSIONS = {"android.permission.INTERNET", "android.permission.RECORD_AUDIO"}
EXPECTED_ACTIVITY = "com.peter.voiceassistant.MainActivity"
EXPECTED_CLASSES = (
    "com/peter/voiceassistant/MainActivity",
    "com/peter/voiceassistant/PeterClient",
    "com/peter/voiceassistant/ChatAdapter",
)
MAX_APK_BYTES = 20 * 1024 * 1024


def _run(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except OSError as exc:
        return 127, str(exc)
    except subprocess.TimeoutExpired:
        return 124, "timed out"


def _dex_classes(apk_path: str) -> list[str]:
    """Class names in classes.dex (via dexdump when available)."""
    dexdump = os.path.join(BUILD_TOOLS, "dexdump")
    if not os.path.isfile(dexdump):
        return []
    try:
        with zipfile.ZipFile(apk_path) as zf:
            dex = zf.read("classes.dex")
    except (KeyError, OSError, zipfile.BadZipFile):
        return []
    tmp = os.path.join(tempfile.gettempdir(), "peter-classes.dex")
    with open(tmp, "wb") as f:
        f.write(dex)
    _rc, out = _run([dexdump, tmp])
    try:
        os.remove(tmp)
    except OSError:
        pass
    return re.findall(r"Class descriptor\s*:\s*'L([^']+);'", out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-check the Peter APK.")
    parser.add_argument("--apk", default=DEFAULT_APK)
    parser.add_argument("--out", default=None, help="JSON report path.")
    args = parser.parse_args(argv)

    checks: list[dict] = []

    def check(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})
        print(f"  [{'PASS' if passed else 'FAIL'}] {name} {detail}")

    apk = args.apk
    print(f"APK: {apk}")
    exists = os.path.isfile(apk)
    check("apk exists", exists)
    if not exists:
        print("ERROR: no APK to check.")
        return 1
    size = os.path.getsize(apk)
    check("apk size < 20 MB", size < MAX_APK_BYTES, f"({size} bytes)")

    aapt2 = os.path.join(BUILD_TOOLS, "aapt2")
    apksigner = os.path.join(BUILD_TOOLS, "apksigner")
    zipalign = os.path.join(BUILD_TOOLS, "zipalign")

    rc, badging = _run([aapt2, "dump", "badging", apk])
    check("aapt2 dump badging runs", rc == 0)
    package = re.search(r"package: name='([^']+)'", badging)
    check("package is com.peter.voiceassistant",
          bool(package) and package.group(1) == EXPECTED_PACKAGE,
          f"({package.group(1) if package else '?'})")
    permissions = set(re.findall(r"uses-permission: name='([^']+)'", badging))
    check("permissions are exactly INTERNET + RECORD_AUDIO",
          permissions == EXPECTED_PERMISSIONS,
          f"({sorted(permissions)})")
    activity = re.search(r"launchable-activity: name='([^']+)'", badging)
    check("launcher activity is MainActivity",
          bool(activity) and activity.group(1) == EXPECTED_ACTIVITY,
          f"({activity.group(1) if activity else '?'})")
    rc, xmltree = _run(
        [aapt2, "dump", "xmltree", apk, "--file", "AndroidManifest.xml"]
    )
    check("manifest allows cleartext (127.0.0.1 dashboard)",
          rc == 0 and "usesCleartextTraffic" in xmltree
          and "=true" in xmltree,
          "(plain HTTP only for the localhost dashboard)")

    rc, verify = _run([apksigner, "verify", "--verbose", apk])
    check("apksigner verify passes", rc == 0, verify.strip().splitlines()[-1][:80] if verify.strip() else "")
    check("v2 signature present", "Verified using v2 scheme (APK Signature Scheme v2): true" in verify)

    rc, _out = _run([zipalign, "-c", "-v", "4", apk])
    check("zipalign check passes", rc == 0)

    try:
        with zipfile.ZipFile(apk) as zf:
            names = zf.namelist()
    except zipfile.BadZipFile:
        names = []
    check("classes.dex present", "classes.dex" in names)
    check("AndroidManifest.xml present", "AndroidManifest.xml" in names)

    classes = _dex_classes(apk)
    if classes:
        missing = [c for c in EXPECTED_CLASSES if c not in classes]
        check("dex contains the Peter classes", not missing,
              f"(missing: {missing})" if missing else f"({len(classes)} classes)")
    else:
        check("dex contains the Peter classes", False, "(dexdump unavailable)")

    passed = all(c["passed"] for c in checks)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_path = args.out or os.path.join(
        DEFAULT_OUT_DIR, f"apk-smoke-{stamp}.json"
    )
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "apk": apk,
                "size_bytes": size,
                "checks": checks,
                "passed": passed,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    print(f"Report written to {out_path}")
    print("ALL CHECKS PASSED" if passed else "SOME CHECKS FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

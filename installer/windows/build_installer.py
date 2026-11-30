"""Build the Windows one-click installer (Phase 1, F1.6).

Run on Windows with Inno Setup 6 installed:
    python installer/windows/build_installer.py

What it does:
1. Copies the repo (minus tests, docs, .github, installer itself)
   into installer/windows/staging/.
2. Downloads the PyAudio wheel for the local Python (cp312 /
   win_amd64) into staging/vendor/ — PyAudio is installed from
   that wheel, NOT via pipwin.exe, which Device Guard blocks on
   some machines.
3. Writes staging/install_deps.bat (pip install -r requirements.txt
   but SKIPPING webrtcvad — it needs MSVC build tools; Peter falls
   back to RMS loudness detection without it) and staging/peter.bat
   / setup.bat launchers.
4. Runs ISCC.exe on peter.iss (skipped with a warning when Inno
   Setup is not installed — the staging dir is still usable as a
   manual install).

NOT built or tested on Windows in this VM (Linux only) — the
first real build must run on a Windows machine; see README.md.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.request

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
STAGING = os.path.join(os.path.dirname(__file__), "staging")
SKIP_DIRS = {".git", ".github", "tests", "docs", "installer", "__pycache__",
             ".pytest_cache", "android"}
SKIP_FILES = {".gitignore"}

PYAUDIO_WHEEL = (
    "https://download.lfd.uci.edu/pythonlibs/archived/"
    "PyAudio-0.2.14-cp312-cp312-win_amd64.whl"
)


def stage_repo() -> None:
    if os.path.exists(STAGING):
        shutil.rmtree(STAGING)
    os.makedirs(os.path.join(STAGING, "vendor"))
    for name in os.listdir(REPO_ROOT):
        if name in SKIP_DIRS or name in SKIP_FILES:
            continue
        src = os.path.join(REPO_ROOT, name)
        dst = os.path.join(STAGING, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc"))
        else:
            shutil.copy2(src, dst)


def fetch_pyaudio() -> str | None:
    wheel = os.path.join(STAGING, "vendor", os.path.basename(PYAUDIO_WHEEL))
    try:
        urllib.request.urlretrieve(PYAUDIO_WHEEL, wheel)
        return wheel
    except Exception as exc:  # network may be unavailable; warn, don't fail
        print(f"WARNING: could not download PyAudio wheel: {exc}")
        print("Install PyAudio yourself first, or run install_deps.bat "
              "with network access.")
        return None


def write_launchers() -> None:
    with open(os.path.join(STAGING, "install_deps.bat"), "w") as handle:
        handle.write(
            "@echo off\r\n"
            "REM Install Peter's dependencies. webrtcvad is skipped on\r\n"
            "REM purpose (needs MSVC build tools); Peter falls back to\r\n"
            "REM RMS loudness detection for voice activity.\r\n"
            "python -m pip install --upgrade pip\r\n"
            "python -m pip install vendor\\PyAudio-*.whl\r\n"
            "python -m pip install -r requirements.txt --ignore-installed webrtcvad\r\n"
            "echo Done. Run setup.bat to introduce yourself to Peter.\r\n"
            "pause\r\n"
        )
    with open(os.path.join(STAGING, "peter.bat"), "w") as handle:
        handle.write('@echo off\r\npython "%~dp0main.py" %*\r\n')
    with open(os.path.join(STAGING, "setup.bat"), "w") as handle:
        handle.write('@echo off\r\npython "%~dp0main.py" setup\r\n')


def build() -> int:
    stage_repo()
    fetch_pyaudio()
    write_launchers()
    iss = os.path.join(os.path.dirname(__file__), "peter.iss")
    iscc = shutil.which("ISCC.exe") or shutil.which("iscc")
    if iscc is None:
        print("Inno Setup (ISCC.exe) not found — staging dir is ready at")
        print(f"  {STAGING}")
        print("Run ISCC.exe peter.iss on Windows to produce the installer.")
        return 0
    result = subprocess.run([iscc, iss])
    return result.returncode


if __name__ == "__main__":
    sys.exit(build())

"""Build the Windows one-click installer (Phase 1, F1.6; PETER 6.0
Phase 2 item (h)).

Run on Windows with Inno Setup 6 installed:
    python installer/windows/build_installer.py

What it does:
1. Copies the repo (minus tests, docs, .github, installer itself,
   android*, evals, build, website, caches — and NEVER the user's
   personal files: my_info_private.json, config.json, knowledge.json,
   history.json) into installer/windows/staging/.
2. Downloads the PyAudio wheel for the local Python (cp313 /
   win_amd64 on Python 3.13) into staging/vendor/ — PyAudio is
   installed from that wheel first, NOT via pipwin.exe, which
   Device Guard blocks on some machines. install_deps.bat falls
   back to `pip install PyAudio`, then pipwin.
3. Writes staging/install_deps.bat (pip install from
   staging/requirements-install.txt — a staged copy of
   requirements.txt, plus the audioop-lts + standard-aifc backports
   Python 3.13 needs) and staging/peter.bat / peter-text.bat /
   setup.bat launchers. NOTE (Phase 5, 8 Dec 2026): the staged copy
   used to filter the ``webrtcvad`` line out, because webrtcvad
   2.0.10 needed MSVC build tools; the requirement is now
   ``webrtcvad-wheels``, which ships binary Windows wheels, so
   nothing is filtered any more and Windows gets real VAD.
4. Runs ISCC.exe on peter-setup.iss (skipped with a warning when
   Inno Setup is not installed — the staging dir is still usable
   as a manual install).

First compiled 2026-12-02 under Wine in this VM (see BUILD.md);
install on a real Windows machine and run the smoke checklist in
docs/device-testing.md before calling the installer shipped.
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
             ".ruff_cache", ".pytest_cache", ".mypy_cache", "android",
             "android-app", "evals", "build", "website",
             "peter_voice_assistant.egg-info"}
# Phase 9 (9 Dec 2026): .ruff_cache was missing from SKIP_DIRS, so the
# ruff cache (2.3 MB, regenerated on every lint run) was staged into
# the installer. It is a cache, never shipped.
# NEVER ship personal data in the installer. The working copy holds the
# user's real profile (my_info_private.json: date of birth, emails,
# phone; knowledge.json: name, hometown, college, GID; config.json;
# history.json). Only the *.example.json templates ship — first run
# creates a fresh local profile via `python main.py setup`.
SKIP_FILES = {".gitignore", "my_info_private.json", "config.json",
              "knowledge.json", "history.json", "peter.log",
              "contacts.json", "timetable.json", ".coverage",
              "coverage.xml"}

PYAUDIO_WHEEL = (
    "https://download.lfd.uci.edu/pythonlibs/archived/"
    f"PyAudio-0.2.14-cp{sys.version_info.major}"
    f"{sys.version_info.minor}-cp{sys.version_info.major}"
    f"{sys.version_info.minor}-win_amd64.whl"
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
            # Phase 9 (9 Dec 2026): exclude cache dirs at every depth,
            # not just top level — .ruff_cache (and .pytest_cache /
            # .mypy_cache, for consistency with SKIP_DIRS) can appear
            # nested too, e.g. if a tool is ever run inside a subdir.
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
                "__pycache__", ".ruff_cache", ".pytest_cache",
                ".mypy_cache", "*.pyc"))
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


def write_filtered_requirements() -> str:
    """Stage a requirements file for the installer (item 60 fix).

    History: the old ``install_deps.bat`` ran ``pip install -r
    requirements.txt --ignore-installed webrtcvad`` — but
    ``--ignore-installed`` is a boolean flag, so ``webrtcvad`` was
    parsed as an EXTRA package to install, not as a package to
    skip. The installer therefore tried to install exactly the
    package it claims to skip, and webrtcvad 2.0.10 aborts the
    whole install on machines without MSVC build tools. Filtering
    the requirement line out of a staged copy was the correct
    skip — and that is what this function used to do.

    Phase 5 (8 Dec 2026): the skip is gone. The requirement is
    now ``webrtcvad-wheels``, which ships binary Windows wheels
    (win_amd64, cp310-314), so it installs on Windows without any
    build tools and the installer gets real VAD instead of the
    RMS fallback. This function now stages a plain copy of
    ``requirements.txt`` (kept as a separate file so
    ``install_deps.bat`` still installs from the staged copy, and
    so a future skip — if one is ever needed again — has one
    place to live). The original ``requirements.txt`` is left
    untouched.
    """
    src = os.path.join(REPO_ROOT, "requirements.txt")
    dst = os.path.join(STAGING, "requirements-install.txt")
    with open(src, encoding="utf-8") as handle:
        lines = handle.readlines()
    with open(dst, "w", encoding="utf-8") as handle:
        handle.write(
            "# Staged by build_installer.py: a copy of requirements.txt.\n"
            "# Phase 5 (8 Dec 2026): nothing is filtered out any more.\n"
            "# webrtcvad-wheels ships binary Windows wheels, so the old\n"
            "# webrtcvad skip (it needed MSVC build tools) is obsolete.\n"
            "# Do not edit by hand.\n")
        handle.writelines(lines)
    return dst


def write_launchers() -> None:
    with open(os.path.join(STAGING, "install_deps.bat"), "w") as handle:
        handle.write(
            "@echo off\r\n"
            "REM Install Peter's dependencies. webrtcvad-wheels ships\r\n"
            "REM binary Windows wheels, so real voice-activity\r\n"
            "REM detection installs with no build tools (the old\r\n"
            "REM webrtcvad 2.0.10 needed MSVC build tools and was\r\n"
            "REM skipped here; that skip was removed in Phase 5).\r\n"
            "REM The install runs from requirements-install.txt, a\r\n"
            "REM staged copy of requirements.txt — `pip install -r\r\n"
            "REM requirements.txt --ignore-installed webrtcvad` does\r\n"
            "REM NOT skip a package (the flag takes no value).\r\n"
            "REM Python 3.13 needs the audioop-lts + standard-aifc\r\n"
            "REM backports (audioop/aifc were removed in 3.13); they\r\n"
            "REM are harmless on 3.11/3.12.\r\n"
            "python -m pip install --upgrade pip\r\n"
            "if exist vendor\\PyAudio-*.whl python -m pip install vendor\\PyAudio-*.whl\r\n"
            "if not exist vendor\\PyAudio-*.whl python -m pip install PyAudio\r\n"
            "if errorlevel 1 python -m pipwin install pyaudio\r\n"
            "if errorlevel 1 echo WARNING: PyAudio install failed - voice input needs PyAudio; install it yourself if the microphone does not work.\r\n"
            "python -m pip install audioop-lts standard-aifc\r\n"
            "python -m pip install -r requirements-install.txt\r\n"
            "echo Done. Run setup.bat to introduce yourself to Peter.\r\n"
            "pause\r\n"
        )
    with open(os.path.join(STAGING, "peter.bat"), "w") as handle:
        handle.write('@echo off\r\npython "%~dp0main.py" %*\r\n')
    with open(os.path.join(STAGING, "peter-text.bat"), "w") as handle:
        handle.write('@echo off\r\npython "%~dp0main.py" --text %*\r\n')
    with open(os.path.join(STAGING, "setup.bat"), "w") as handle:
        handle.write('@echo off\r\npython "%~dp0main.py" setup\r\n')


def build() -> int:
    stage_repo()
    fetch_pyaudio()
    write_filtered_requirements()
    write_launchers()
    iss = os.path.join(os.path.dirname(__file__), "peter-setup.iss")
    iscc = shutil.which("ISCC.exe") or shutil.which("iscc")
    if iscc is None:
        print("Inno Setup (ISCC.exe) not found — staging dir is ready at")
        print(f"  {STAGING}")
        print("Run ISCC.exe peter-setup.iss on Windows to produce the installer.")
        return 0
    result = subprocess.run([iscc, iss])
    return result.returncode


if __name__ == "__main__":
    sys.exit(build())

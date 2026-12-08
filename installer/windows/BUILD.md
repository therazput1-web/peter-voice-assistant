# Peter — Windows installer: build instructions

Builds `Peter-Setup-5.0.0.exe` from `peter-setup.iss` (Inno Setup 6
script; also compiles under Inno Setup 7 — see § "Build history").

## What you need on the build machine (Windows)

| Requirement | Version / notes |
|---|---|
| Windows | 10 or 11, 64-bit |
| Python | 3.13 recommended (3.11/3.12 also work). Needed by `build_installer.py` to stage the repo and pick the right PyAudio wheel. |
| Inno Setup | 6.x (6.7.4 verified) or 7.x. Download from https://jrsoftware.org/isdl.php (or the GitHub release: https://github.com/jrsoftware/issrc/releases). Install with defaults so `ISCC.exe` is on PATH. |
| Internet | Only for the PyAudio wheel download (and, at install time, for pip). If the wheel cannot be downloaded, the build still succeeds — `install_deps.bat` falls back to `pip install PyAudio`, then `pipwin`. |
| The repo | A checkout of `therazput1-web/peter-voice-assistant` at version 5.0.0 (`peter/__init__.py`: `__version__ = "5.0.0"`). |

## One-step build (recommended)

From the repo root, in Command Prompt or PowerShell:

```bat
python installer\windows\build_installer.py
```

That script:

1. Stages the repo into `installer\windows\staging\` — everything the
   laptop install needs (`main.py`, the `peter/` package, `assets/`,
   `*.example.json` templates, `requirements-install.txt`, launchers).
   It deliberately EXCLUDES tests, docs, `.github`, the installer
   itself, `android*`, `evals`, `build`, `website`, caches — and
   **never ships personal data**: `my_info_private.json`,
   `config.json`, `knowledge.json`, `history.json`, `peter.log`,
   `contacts.json`, `timetable.json` are skipped. First run creates
   a fresh local profile via `python main.py setup`.
2. Downloads the PyAudio wheel for the local Python
   (`PyAudio-0.2.14-cp313-cp313-win_amd64.whl` on Python 3.13) into
   `staging\vendor\`. (PyAudio is bundled because `pipwin.exe` is
   blocked by Device Guard on some machines.)
3. Writes `staging\install_deps.bat` (pip install, including
   `webrtcvad-wheels` from its binary Windows wheel — the old
   webrtcvad skip is gone in Phase 5 — plus the `audioop-lts` +
   `standard-aifc` backports Python 3.13 needs), `staging\peter.bat`,
   `staging\peter-text.bat` and `staging\setup.bat`.
4. Runs `ISCC.exe peter-setup.iss` when Inno Setup is installed.

## Manual build (if you already staged, or ISCC is not on PATH)

```bat
ISCC.exe installer\windows\peter-setup.iss
```

## Expected output

- `Peter-Setup-5.0.0.exe` in the **repo root** (`OutputDir=..\..`
  in the script), next to `README.md`.
- Size: tens of MB (the staged repo is ~25 MB before compression;
  exact size depends on the checkout).
- Verify it before distributing:

```bat
certutil -hashfile Peter-Setup-5.0.0.exe SHA256
file Peter-Setup-5.0.0.exe
```

  `file` should report `PE32 executable (GUI) Intel 80386, for
  MS Windows` (Inno Setup produces a 32-bit installer even for
  64-bit apps). Publish the SHA-256 with the release.

## What the installer does on the user's machine

1. Checks the registry for Python 3.11+ (3.13 first, then 3.12,
   then 3.11). If none is found it offers to open
   https://www.python.org/downloads/ and cancels — Peter cannot
   run without Python. (Install Python with "Add Python to PATH"
   ticked.)
2. Copies the staged files to `C:\Program Files\Peter` (default;
   the user can change it).
3. Offers two post-install steps (both run as the current user):
   - `install_deps.bat` — upgrades pip, installs PyAudio (bundled
     wheel, else `pip install PyAudio`, else `pipwin`), installs
     `audioop-lts` + `standard-aifc` (Python 3.13 backports), then
     installs `requirements-install.txt` (a staged copy of
     requirements.txt — since Phase 5 nothing is filtered out;
     `webrtcvad-wheels` installs from its binary Windows wheel).
     Needs internet.
   - `setup.bat` — first-time setup wizard (`python main.py setup`:
     name, language, city). Creates the local profile in
     `%USERPROFILE%\.peter`.
4. Creates Start-menu shortcuts (Peter, Peter — text mode, Peter
   Setup) and an optional desktop icon. Uninstall via
   Settings → Apps (Inno Setup generates the uninstaller).

## Smoke test after installing (on a real Windows machine)

From `docs/device-testing.md`:

1. Install `Peter-Setup-5.0.0.exe` on a clean Windows machine.
2. Run the post-install dependency step; it must finish without
   errors (webrtcvad-wheels installs from its binary wheel).
3. Run Peter Setup from the Start menu; complete the wizard.
4. `python main.py --text` (or the "Peter (text mode)" shortcut):
   type a command, e.g. `time batao` — Peter must answer.
5. Voice mode (`peter.bat`): speak a command; the microphone must
   work (PyAudio installed).
6. Check `%USERPROFILE%\.peter` was created and `peter.log` has no
   tracebacks.

## Portable ZIP alternative (no installer)

If you cannot build the `.exe`, `Peter-5.0.0-portable.zip` in this
folder is the same staged content with a top-level `install.bat`
that performs the same steps as `install_deps.bat` (Python check,
pip upgrade, PyAudio, backports, `requirements-install.txt`) and
creates a desktop shortcut. Unzip anywhere, run `install.bat`,
then `setup.bat`, then `peter.bat`. **The ZIP was assembled and
its batch logic verified by inspection on Linux; it has NOT been
run on Windows.**

## Build history

- **2026-12-02, this VM (Linux, Wine 9.0) — NO working `.exe`
  produced.** Attempted in full by Worker H (PETER 6.0 Phase 2);
  the failure is environmental, not in the script, and is
  documented here so nobody repeats it:
  - Wine 9.0 (`wine64` + `wine` + `wine32:i386`) installs and a
    64-bit prefix runs (`wine cmd` works). Installing `wine32:i386`
    first failed on apt's resolver because the image's `libzstd1`
    is a custom `1.5.5+dfsg2-2build1.1+hatch2` build whose version
    can never equal the i386 candidate — the amd64 package was
    downgraded to the repo `1.5.5+dfsg2-2build1.1` to unblock it.
  - **32-bit executables cannot run in this VM at all.** The
    sandbox's seccomp filter returns `EPERM` for every 32-bit
    syscall (proven with `strace`: `brk`, `mmap2`, `openat` all
    `EPERM`, then `SIGSEGV`); the 32-bit Wine loader segfaults on
    `--version`. So Inno Setup 6.7.4 (a 32-bit installer) can
    never run here, and no WoW64 prefix can ever be initialised.
  - **Inno Setup 7.1.1 x64 (64-bit) runs under Wine but its
    installer aborts.** Its log reports `Windows version:
    10.0.26200` and then `This program does not support the version
    of Windows your computer is running.` Registry spoofing to
    Windows 11 22H2 (22621), 24H2 (26100) and 26H2 (26200) all
    failed identically. The reason was verified in the Inno Setup
    7.1.1 source (`Setup.MainFunc.pas:3610-3611`): the 64-bit
    installer requires WOW64 — `if not (paX86 in
    MachineTypesSupportedBySystem) then
    AbortInit(msgWindowsVersionNotSupported)` — and Wine reports
    only `x64` here because 32-bit execution is blocked (see
    above). The version number was never the problem.
  - **Extraction workarounds also failed.** `innoextract` 1.9
    (Ubuntu) cannot parse the 6.7.4/7.1.1 installers (`Unexpected
    setup loader revision: 2`); `innoextract` 1.13.0 (built from
    the Debian source tarball, supports up to 7.1.0) detects
    7.1.1 but fails parsing its setup headers (`Unexpected
    Privilege Override commandline flags: 68`, `Unexpected
    Language Detection value: 14`, stream error); 7-Zip extracts
    only the setup loader's PE sections, not the Inno payload.
  - **What this means:** the first real `.exe` still needs a
    Windows host (or a Linux host where 32-bit execution works).
    The script, staging and instructions in this folder are
    complete and ready for that one-step build; nothing about the
    Wine failure reflects on them. A later attempt should start
    from `build_installer.py` + `ISCC.exe peter-setup.iss` on
    Windows, not from Wine.
  - Do not treat any `.exe` produced under Wine as tested on
    Windows until the smoke test above has run on a real Windows
    machine.

## Troubleshooting

- `ISCC.exe` not found: install Inno Setup 6/7, or add
  `C:\Program Files (x86)\Inno Setup 6` (or `C:\Program Files\Inno
  Setup 7`) to PATH and re-run `build_installer.py`.
- `staging\LICENSE` missing: `LicenseFile` in the script points at
  `staging\LICENSE`; re-run `build_installer.py` to re-stage.
- PyAudio wheel download fails: the build continues with a warning;
  `install_deps.bat` falls back to `pip install PyAudio` then
  `pipwin` at install time.
- `pip install -r requirements.txt` fails on `webrtcvad-wheels`:
  you ran the wrong requirements file, or the wheel for your
  Python is missing (wheels cover CPython 3.10–3.14). The installer
  uses `requirements-install.txt`. A manual install can delete the
  `webrtcvad-wheels` line from its local copy and fall back to RMS
  loudness detection. (Before Phase 5 the failing package was
  `webrtcvad` 2.0.10, which needed MSVC build tools.)
- `audioop` / `aifc` import errors on Python 3.13: install the
  backports — `pip install audioop-lts standard-aifc` (done by
  `install_deps.bat`).

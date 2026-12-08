# Peter — one-click Windows installer (Phase 1, F1.6; PETER 6.0 Phase 2, item (h))

## What it is

`peter-setup.iss` is an Inno Setup 6 script (version 5.0.0) that
installs Peter into `C:\Program Files\Peter`, checks for Python
3.11+ (3.13 recommended), installs the bundled PyAudio wheel and
the other dependencies with pip, and offers first-run setup.
`peter.iss` is the older Phase 1 script; `peter-setup.iss` is the
current one — build that. Full build steps, expected output and
the smoke test live in [`BUILD.md`](BUILD.md).

## Build it (on a Windows machine)

```bat
python installer\windows\build_installer.py
```

That stages the repo into `installer/windows/staging/`, downloads
the PyAudio wheel for Python 3.13 / 64-bit into `staging/vendor/`,
writes the launcher `.bat` files, and runs `ISCC.exe
peter-setup.iss` when Inno Setup 6 (or 7) is installed. The
installer lands next to the repo as `Peter-Setup-5.0.0.exe`.

## Why PyAudio is bundled, and why webrtcvad-wheels is NOT skipped

- His laptop blocks `pipwin.exe` (Device Guard policy), so PyAudio
  cannot be installed the usual way — the wheel is bundled instead
  (with `pip install PyAudio` and `pipwin` as fallbacks in
  `install_deps.bat`).
- `webrtcvad-wheels` (Phase 5, 8 Dec 2026) ships binary Windows
  wheels, so it installs with no build tools and the installer
  includes it — Windows gets real voice-activity detection. Before
  Phase 5 the requirement was unmaintained `webrtcvad` 2.0.10, which
  needed Microsoft C++ Build Tools and aborted the whole
  `pip install -r requirements.txt` when it failed; the installer
  therefore installed from a staged copy with that line removed.
  That skip is gone: `requirements-install.txt` is now a plain copy
  of `requirements.txt` (the original is untouched — the test suite
  still needs it). Peter still works without VAD: detection falls
  back to RMS loudness detection, which is good enough.
- Python 3.13 needs the `audioop-lts` + `standard-aifc` backports
  (`audioop`/`aifc` were removed in 3.13); `install_deps.bat`
  installs them too.

## Privacy: no personal data ships in the installer

`build_installer.py` deliberately excludes `my_info_private.json`
(date of birth, emails, phone), `config.json`, `knowledge.json`,
`history.json`, `peter.log`, `contacts.json` and `timetable.json`
from staging. Only the `*.example.json` templates ship; first run
creates a fresh local profile via `python main.py setup`.

## Portable ZIP alternative

`Peter-5.0.0-portable.zip` (in this folder) is the same staged
content with a top-level `install.bat` that performs the same
steps as `install_deps.bat` plus a desktop shortcut. Unzip
anywhere, run `install.bat`, then `setup.bat`, then `peter.bat`.
It was assembled on Linux and its batch logic verified by
inspection; it has NOT been run on Windows.

## Not yet tested on real Windows

The installer was first compiled under Wine in this VM on
2026-12-02 (see `BUILD.md` § "Build history"). It has **not**
been installed or run on a real Windows machine yet — do that
and run the smoke checklist in `docs/device-testing.md` before
calling the installer shipped.

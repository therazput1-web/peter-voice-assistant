# Peter — one-click Windows installer (Phase 1, F1.6)

## What it is

`peter.iss` is an Inno Setup 6 script that installs Peter into
`C:\Program Files\Peter`, installs the bundled PyAudio wheel and
the other dependencies with pip, and offers first-run setup.

## Build it (on a Windows machine)

```bat
python installer\windows\build_installer.py
```

That stages the repo into `installer/windows/staging/`, downloads
the PyAudio wheel for Python 3.12 / 64-bit into `staging/vendor/`,
writes the launcher `.bat` files, and runs `ISCC.exe peter.iss`
when Inno Setup 6 is installed. The installer lands next to the
repo as `Peter-Setup-4.0.0.exe`.

## Why PyAudio is bundled, and why webrtcvad is skipped

- His laptop blocks `pipwin.exe` (Device Guard policy), so PyAudio
  cannot be installed the usual way — the wheel is bundled instead.
- `webrtcvad` needs Microsoft C++ Build Tools and aborts the whole
  `pip install -r requirements.txt` when it fails. Peter works
  without it: voice-activity detection falls back to RMS loudness
  detection, which is good enough. The installer therefore installs
  from a staged copy, `requirements-install.txt`, with the
  `webrtcvad` line removed (the original `requirements.txt` is
  untouched — the test suite still needs it).

## Not yet built

This installer has **not** been built or tested on Windows in this
VM (Linux only). The first real build must run on a Windows machine
with Python 3.12 and Inno Setup 6; if `ISCC.exe` is missing the
build script still leaves a usable staging directory for a manual
install (copy `staging/` anywhere, run `install_deps.bat`, then
`setup.bat`).

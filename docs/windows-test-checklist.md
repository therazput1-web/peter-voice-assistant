# Windows 10/11 Compatibility Test Checklist (Phase 8, 3I.66)

> **Status: CHECKLIST ONLY — nothing here has been verified on Windows.**
> This VM runs Linux. Every item below is the user's job on a real
> Windows 10 / Windows 11 machine. Tick each box only after running it
> on that machine; never mark an item done from a Linux run.

## Setup

- [ ] Fresh clone on Windows 10 (21H2+) and on Windows 11 (23H2+).
- [ ] Python 3.11 and Python 3.12 installers from python.org, "Add Python
      to PATH" ticked. Confirm `python --version` prints the expected
      version on each.
- [ ] `pip install -r requirements.txt` completes. Record any package
      that fails (PyAudio is the known one — use the installer instead).
- [ ] Python 3.13 (if installed): confirm `audioop-lts` + `standard-aifc`
      backports are needed and sufficient (see `docs/version-support.md`).
- [ ] One-click installer: run `python installer\windows\build_installer.py`
      on Windows, then run the produced `Peter-Setup-4.0.0.exe` on a clean
      machine (no Python, no Peter). Confirm Peter starts afterwards.
- [ ] `pipx install .` in a clean venv: `peter --version` prints 4.0.0.

## First run

- [ ] `python main.py setup` — wizard asks name, language, city; profile
      created at `%USERPROFILE%\.peter\profile\`; `config.json` +
      `knowledge.json` are local-only.
- [ ] `python main.py --text` — typed commands work with no microphone.
- [ ] `python main.py` (voice mode) — microphone is found; a spoken
      "what is the time" is answered; no "No microphone found" error.
- [ ] Wake word: `python main.py --wake-word` waits for "Hey Peter" and
      does not fire on "peter pan" or TV speech (note any false trigger).

## Core behaviour on Windows

- [ ] Agent loop: `python main.py agent "set a timer for 5 minutes"` —
      proposes, waits for confirmation, then runs. `agent` cancellation
      works (Ctrl+C mid-run leaves no half-applied state).
- [ ] Desktop control: launch an app, focus a window, list processes.
      Close/kill asks for confirmation twice and refuses without it.
- [ ] `webrtcvad-wheels` installs from its binary wheel: confirm
      real VAD works on Windows (RMS loudness fallback only when the
      package is absent; no crash on missing module).
- [ ] `pipwin.exe` blocked by Device Guard (if applicable): confirm the
      `python -m pipwin install pyaudio` workaround from the notes works.
- [ ] Dashboard: `python main.py --dashboard` serves the page on
      127.0.0.1:8765; token-gated endpoints return 401 without the token.
- [ ] Backup/restore: `main.py backup create` then `backup restore <dir>
      confirm` — data survives the round trip on Windows paths.
- [ ] Crash recovery: `main.py run-supervised` restarts Peter after a
      forced crash (kill the child process) with backoff; crash log at
      `%USERPROFILE%\.peter\crashes.jsonl` records it.

## Voice on Windows

- [ ] Speech recognition accuracy on real speech (quiet room + noisy room).
- [ ] TTS: Piper voice first-audio latency — measure against the 300 ms
      budget and the 1 s response-start budget (both missed on the VM;
      see `docs/voice/phase4.md` §6).
- [ ] Barge-in: interrupt Peter mid-reply; confirm it stops and listens.
- [ ] Bhojpuri: confirm the labelled Hindi-voice fallback is what the
      user hears (no native on-device Bhojpuri voice exists yet — B4).

## Full suite on Windows

- [ ] `pip install -r requirements-dev.txt` then
      `python -m pytest tests/ -q` — record passed/failed/skipped. Any
      failure that passes on Linux is a Windows-specific finding: file it
      in the failure tracker (`main.py failures list`).
- [ ] `python scripts/run_regression.py` — full suite + eval gates pass.

## Known Windows-specific limits (do not re-discover, verify)

- Gradle does not run in this VM — irrelevant on Windows; the Kotlin
  app still needs Android Studio / a dev machine for `./gradlew`.
- The `peter.bat` / `setup.bat` launchers assume the staging layout from
  `installer/windows/build_installer.py`.
- Long Windows paths (>260 chars) in `~/.peter` have not been tested.

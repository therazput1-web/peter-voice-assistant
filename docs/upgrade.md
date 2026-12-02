# Upgrading Peter — 4.1 → 5.0

> **Status (2 Dec 2026): there is no 5.0.0 release yet.** PETER 5.0 is in
> Phase 7; the latest measured verification is in
> `PETER_50_TEST_REPORT.md` (Phase 6: 3,723 passed, 2 pre-existing
> environment failures, 12 skipped; public benchmark original 205 now
> 205/205, 1.00; expanded tuning 694/853, 81.4%). There are no
> release artifacts, no signed APK, no built Windows installer and no
> checksums for 5.0. "Upgrading to 5.0" today means updating to the
> current working copy / `main` branch — not installing a release.
> When a real 5.0.0 release exists, its notes and checksums will be in
> `docs/releases.md`.

For a first install (not an upgrade), see `docs/getting-started.md`.
Every command and path below was checked against this working copy;
nothing here is invented.

## What changes in 5.0 (so far)

Phase 0 changed documentation and measurement only — no user-facing
feature was added, removed or changed. What exists:

- `PETER_50_MASTER_AUDIT.md` — full repo audit (registry verification,
  13 doc/code contradictions, tech debt, security gaps).
- `PETER_50_TEST_REPORT.md` — re-run baseline (suite + benchmark +
  evals + function calling + CI state).
- `PETER_50_SECURITY_REPORT.md` — security self-assessment (not an
  independent audit).
- `PETER_50_IMPLEMENTATION_ROADMAP.md` — the Phase 1–14 plan.
- This file, `docs/releases.md` (5.0.0 draft notes) and
  `docs/device-testing.md`.

**Nothing in 5.0 so far changes your profile, your data, or how any
command works.** The 125 features, 77 Agent Tools, 14
function-calling tools, 10 specialised agents, confirmation gates and
local-first storage are preserved as-is (audit §1, §9).

Known limitations that carry over unchanged from 4.1 — see the
"Honest limits" section in `docs/getting-started.md` §9 and the
website. In particular: the APK has not been verified on a real phone;
the one-click Windows installer has never been built; the hotword
model still false-triggers on "peter pan"; live-database encryption
still needs a key decision (audit §6).

## Before you upgrade — back up first

Your profile lives **outside** the code folder, so replacing the code
does not normally touch it — but back it up anyway before any big
update.

### 1. Built-in backup (recommended)

```
python main.py backup create
python main.py backup list
```

`backup create` writes a backup with a SHA-256 manifest (see
`main.py` `backup` subcommand: `backup create [dest] |
backup list [dest] | backup verify <dir> |
backup restore <dir> confirm`). Verify it before you trust it:

```
python main.py backup verify <dir>
```

### 2. Copy the profile folder by hand as well

Laptop:

```
~/.peter/profile/        # config.json, knowledge.json, peter.db, traces.jsonl
~/.peter/dashboard_token # per-install dashboard token (0600)
```

Copy the whole `~/.peter/` folder somewhere safe. Also keep copies of
any local-only files you created in the repo folder
(`my_info_private.json`, `gemini_key.txt`, `train_key.txt`,
`youtube_key.txt`, `telegram_token.txt`, `gmail_creds.json`) — they are
gitignored and never pushed, and a fresh ZIP download would not
contain them. **Never put these files in a backup you share with
anyone; they hold your keys and private details.**

### 3. Note what you have installed

- `python main.py --version` — prints the version you are running now.
- `python main.py --check-update` — checks GitHub Releases for a newer
  version (check-only; exit 0 = up to date, 1 = update available or
  check failed, 2 = check could not run). It never installs anything.

## Upgrade steps — Windows laptop

1. Close Peter if it is running.
2. Get the new code — either pull, or download a fresh ZIP:
   ```
   git pull
   ```
   or GitHub → Code → Download ZIP and replace the repo folder. If you
   replace the folder, copy your local-only files (see §2 above) back
   into it afterwards.
3. Reinstall the dependencies from the repo root:
   ```
   pip install -r requirements.txt
   ```
   `requirements.txt` still contains an active `webrtcvad==2.0.10`
   line, which needs Microsoft C++ Build Tools — without them the
   install fails at that package and aborts the whole install. Either
   install the build tools first, or delete the `webrtcvad` line from
   your local copy of `requirements.txt` before installing (Peter falls
   back to RMS loudness detection without it; the one-click installer
   already skips it). See `docs/getting-started.md` §2.
4. Confirm it runs:
   ```
   python main.py --version
   python main.py --text
   ```
5. If the wizard prompts changed, re-run `python main.py setup` — it
   rewrites `~/.peter/profile/config.json` and `knowledge.json` and
   never deletes your stored memories (`peter.db` is untouched by the
   wizard).

## Upgrade steps — Android phone (Termux)

1. In Termux, get the new code (`git pull`, or download the ZIP and
   move the `android` folder into Termux storage).
2. Reinstall the phone dependencies from the `android` folder:
   ```
   cd peter-voice-assistant/android
   pip install -r android/requirements.txt
   ```
   On Python 3.13+ (Termux ships 3.14), `android/requirements.txt`
   already includes the `audioop-lts` + `standard-aifc` backports.
   `pkg install flac` is still required — without it every voice
   command fails.
3. Copy the fresh code over and, if a new APK is provided, reinstall
   it; copy the dashboard token (`~/.peter/dashboard_token`) if it
   changed. **No new APK is provided for 5.0 yet** — the APK has not
   been built by Gradle here and has never been installed on a real
   phone.
4. Try text mode first: `python peter_android.py --text`.

Full phone guide: `android/README.md`.

## Rollback — going back to 4.1

1. Stop Peter.
2. Restore your profile from the backup you made before upgrading:
   ```
   python main.py backup restore <dir> confirm
   ```
   (`backup restore` verifies the SHA-256 manifest before restoring;
   the encryption key is never backed up — see `docs/releases.md`.)
   If you also copied `~/.peter/` by hand, copy it back instead.
3. Get the 4.1 code back: `git checkout` the 4.1 commit you were on
   (or re-download the 4.1 code), then reinstall dependencies
   (`pip install -r requirements.txt` / `pip install -r
   android/requirements.txt`).
4. On the phone, copy the 4.1 code back and reinstall the 4.1 APK if
   you replaced it.
5. Confirm with `python main.py --version` and one `--text` command.

If the upgrade never touched your profile (the normal case — the
profile lives outside the code folder), step 2 is a precaution and
step 3 alone is the rollback.

## What needs your action

- **Back up first** — the one step that cannot be done for you later.
  Do it before every upgrade, not just this one.
- **Reinstall dependencies after every code update** — new code with
  old libraries is the most common cause of a broken upgrade.
- **Keep your keys and local-only files out of the repo folder when
  you replace it** — copy them back afterwards (see §2).
- **Windows installer users:** there is no 5.0 installer to download.
  The installer must be built on a Windows machine (see below); until
  then, use the manual steps above.
- **Phone users:** no new APK exists for 5.0 yet. Do not expect a new
  APK file from this upgrade.
- **Pending from 4.1 (unchanged by 5.0):** hotword retraining needs
  your voice samples (`docs/hotword-retrain-checklist.md`); the
  encrypted-memory key decision and the APK signing decision are still
  yours (see `docs/releases.md`).

## Windows installer — build steps (for a Windows machine)

**Status: PARTIAL.** The sources exist and are documented; the
installer has never been built or tested on Windows, and there is no
Windows environment in this VM. Do **not** attempt this build here.

Sources (verified in this working copy):

- `installer/windows/build_installer.py` — the build script.
- `installer/windows/peter.iss` — Inno Setup 6 script; installs Peter
  into `C:\Program Files\Peter`. Its version string is still `4.0.0`
  (`#define MyAppVersion "4.0.0"`, `OutputBaseFilename=
  Peter-Setup-{#MyAppVersion}`), so the file it produces is still
  named `Peter-Setup-4.0.0.exe` until that file is bumped for 5.0.
- `installer/windows/README.md` — full details.

Requirements on the Windows machine: Python 3.12 (the bundled PyAudio
wheel is `PyAudio-0.2.14-cp312-cp312-win_amd64.whl`) and Inno Setup 6
(`ISCC.exe` on PATH).

Steps:

```bat
python installer\windows\build_installer.py
```

What the script does:

1. Copies the repo (minus `tests`, `docs`, `.github`, `installer`,
   `android`, `__pycache__`, `.git`) into
   `installer/windows/staging/`.
2. Downloads the PyAudio wheel for Python 3.12 / 64-bit into
   `staging/vendor/` (PyAudio is installed from that wheel, not via
   `pipwin.exe`, which Device Guard blocks on some machines). If the
   download fails it warns and continues — install PyAudio yourself
   in that case.
3. Writes `staging/requirements-install.txt` — a copy of
   `requirements.txt` with the `webrtcvad` line removed (webrtcvad
   needs MSVC build tools; Peter falls back to RMS loudness detection
   without it) — plus `staging/install_deps.bat`,
   `staging/peter.bat` and `staging/setup.bat` launchers.
4. Runs `ISCC.exe` on `peter.iss` when Inno Setup is installed. If
   `ISCC.exe` is not found it stops with a warning and the staging
   directory is still usable as a manual install.

Then run the produced `Peter-Setup-4.0.0.exe` on a clean machine (no
Python, no Peter) and confirm Peter starts. Record the result in
`docs/device-testing.md` — the first real build and its result are
still unrecorded.

## Checking the upgrade worked

```
python main.py --version
python main.py --text        # type "what is the time"
python main.py --check-update
```

If something breaks, check `peter.log` (laptop) or
`peter_android.log` in the `android` folder (phone); every turn is
also traced to `~/.peter/traces.jsonl`. Troubleshooting table:
`docs/getting-started.md` §8.

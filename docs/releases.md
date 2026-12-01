# GitHub Releases — how Peter ships one

## 5.0.0 — DRAFT (Phase 1 in progress, 1 Dec 2026)

> **No 5.0.0 release exists.** This section is a draft for the release
> that does not exist yet. Do not treat anything below as shipped.
> **Checksums: PENDING** — there are no release artifacts to checksum
> (no signed APK, no built Windows installer, no release files of any
> kind). When artifacts exist, `scripts/make_release.py <directory>
> <version>` writes `SHA256SUMS` and `release-notes.md`; verify with
> `sha256sum -c SHA256SUMS`.

### What is in progress

- **Phase 0 audit done** (1 Dec 2026): `PETER_50_MASTER_AUDIT.md`,
  `PETER_50_TEST_REPORT.md`, `PETER_50_SECURITY_REPORT.md`,
  `PETER_50_IMPLEMENTATION_ROADMAP.md`. No user-facing feature was
  added, removed or changed in Phase 0 — documentation and measurement
  only.
- **Phase 1 (product authenticity) in progress:** website updated to
  5.0.0 (in progress) at `website/index.html`; upgrade instructions in
  `docs/upgrade.md`; device-testing documentation in
  `docs/device-testing.md`.
- **Measured baseline (1 Dec 2026, test VM):** test suite 3,214 passed,
  2 pre-existing environment failures (`tests/test_offline.py` — a
  Vosk model exists in the test VM; they pass in CI), 11 skipped;
  public benchmark 164/205 prompts passed (task success 0.80), target
  0.92+ in Phase 3; function calling (14 tools, separate from the 77
  Agent Tools) 42/42 value-exact (100%). Full numbers:
  `PETER_50_TEST_REPORT.md`.

### Known limitations (carried over from 4.1, unchanged)

- APK never built by Gradle here, never installed or verified on a
  real phone; no real-device testing exists (only the 2 confirmed
  facts in `docs/device-testing.md`).
- Windows installer never built or tested on Windows (see below).
- No comparison benchmark vs Google Assistant / Siri / ChatGPT Voice.
- Live database (`peter.db`) is not encrypted at rest; encrypted
  memory needs a key decision.
- Hotword model TTS-trained, false-triggers on "peter pan".
- Demo video and feature GIFs do not exist (script exists at
  `docs/demo-video-script.md`; recording needs a real device and the
  user).
- No screenshots exist in the repo (only the logo and Android launcher
  icons) — see `docs/device-testing.md`.

### Windows installer (PARTIAL)

Sources exist (`installer/windows/build_installer.py`,
`installer/windows/peter.iss`, `installer/windows/README.md`); the
installer has never been built or tested on Windows and there is no
Windows environment in this VM. Build steps are documented in
`docs/upgrade.md` ("Windows installer — build steps"). The version
string in `peter.iss` is still `4.0.0`, so the file it would produce
is still named `Peter-Setup-4.0.0.exe` until that file is bumped for
5.0. Owner: a Windows machine.

### What still blocks a 5.0.0 release

1. **No artifacts.** Nothing to checksum, sign or publish yet.
2. **Signing.** See the pre-existing note under "What is still
   blocked" below (B10) — unresolved.
3. **Publishing the release.** Creating a GitHub Release needs the
   browser route (the snapshot push cannot create releases).
4. **Docker image.** The `Dockerfile` has not been built — there is no
   Docker in this VM.

## What exists now (Phase 7, E7.14 / E7.15)

- **Checksums + release notes tooling**: `scripts/make_release.py
  <directory> <version>` writes `SHA256SUMS` and `release-notes.md`
  (the version's section from `docs/CHANGELOG.md` plus the checksum
  table) for a directory of release files, e.g. a signed APK.
  Verify with `sha256sum -c SHA256SUMS`.
- **Auto-update check**: `peter/update.py` is check-only (exit 0 =
  up to date, 1 = update available, 2 = could not check) and never
  downloads or installs anything. It reads the public GitHub
  Releases API for this repo. Wiring it into startup is Phase 8's
  work, deliberately not done here.

## What is still blocked (honest, not hidden)

1. **Signing (B10).** The signing key exists (ADR 0013: release keystore generated 1 Dec 2026, PKCS12, RSA 2048, 25 years, alias `peter-release`, stored outside the repo at mode 0600). What is still missing is the **build**: the APK cannot be built in this VM (no Gradle/Android SDK), so no signed release can be produced here. Until a machine with Gradle builds it, no release can claim to be signed — the release notes say so explicitly.
2. **Publishing the release.** Creating a GitHub Release needs the
   browser route (the snapshot push cannot create releases). The
   release files (APK + `SHA256SUMS` + `release-notes.md`) are
   prepared locally; the release itself is created by the user or
   via the browser.
3. **Docker image.** The `Dockerfile` has not been built — there is
   no Docker in this VM. `docker build` must run on a machine with
   Docker before any image is published or announced.

## Release checklist (for when the blocks clear)

1. Build the signed APK (signing key exists per ADR 0013; build needs a machine with Gradle/Android SDK).
2. `python scripts/make_release.py <release-dir> <version>`.
3. Create the GitHub Release with the APK, `SHA256SUMS` and
   `release-notes.md` attached.
4. `python -m peter.update` against the new release to confirm the
   auto-update check sees it.

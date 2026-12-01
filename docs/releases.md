# GitHub Releases — how Peter ships one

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

1. **Signing (B10).** There is no signing key and no decision on
   one. Until the user decides how the APK is signed, no release can
   claim to be signed — the release notes say so explicitly.
2. **Publishing the release.** Creating a GitHub Release needs the
   browser route (the snapshot push cannot create releases). The
   release files (APK + `SHA256SUMS` + `release-notes.md`) are
   prepared locally; the release itself is created by the user or
   via the browser.
3. **Docker image.** The `Dockerfile` has not been built — there is
   no Docker in this VM. `docker build` must run on a machine with
   Docker before any image is published or announced.

## Release checklist (for when the blocks clear)

1. Build the signed APK (signing key decision first).
2. `python scripts/make_release.py <release-dir> <version>`.
3. Create the GitHub Release with the APK, `SHA256SUMS` and
   `release-notes.md` attached.
4. `python -m peter.update` against the new release to confirm the
   auto-update check sees it.

# Reproducible builds (PETER 5.0 Section 10, item 10.34)

Status: **PARTIAL**. The two halves that can be established in
this Linux VM are established and verified below. A fully
reproducible *binary* build (Windows installer, Android APK)
cannot be verified here — see "Remaining blocker".

## Deterministic inputs

Every dependency Peter ships or tests with is pinned to an exact
version:

* `requirements.lock` — 68 pinned entries (67 packages), **all** `name==version`
  with per-package sha256 hashes on continuation lines (verified
  by `scripts/verify_release_checksums.py --check-lock`; the
  check joins the pip-compile backslash continuations first and
  fails the run if any entry is unpinned). The lock is the
  Phase 10 pip-compile hashed closure of `requirements.txt` +
  `requirements-dev.txt` (`pip-compile --generate-hashes`,
  2 Dec 2026; regenerated 8 Dec 2026 for the Phase 5
  webrtcvad-wheels swap; regenerated 9 Dec 2026 (Phase 11) for
  per-version markers — numpy 2.4.6 on Python < 3.12 / 2.5.5 on
  >= 3.12, pillow 13.0.0 on 3.11 only): install it with
  `pip install --require-hashes -r requirements.lock` and pip
  verifies each download against its hash instead of trusting the
  index. (67 packages in the lock — the 66-package requirements
  closure plus the `--allow-unsafe` `pip` line, counting numpy
  once; 68 pin entries because numpy carries two marker variants;
  setuptools is no longer pinned since Phase 5.)
* `requirements.txt` — the runtime pins (`SpeechRecognition==3.18.0`,
  `requests==2.34.2`, …) plus `webrtcvad-wheels==2.0.14.post1`
  (maintained fork of unmaintained webrtcvad 2.0.10; see
  `docs/voice-activity-detection-decision.md`). The old load-bearing
  `setuptools<81` cap was removed in Phase 5 with the swap.
* `pyproject.toml` `[project]` — the same runtime pins, and
  `[project.optional-dependencies] dev` pins the test toolchain
  (`pytest==9.0.3`, `ruff==0.6.9`, `mypy==2.4.1`,
  `pytest-cov==7.1.0`, `pip-audit==2.10.1`). Note: `numpy` and
  `pypdf` in the dev extras are still unpinned — they are
  test-only, but pinning them in the lockfile is what the lock
  check above covers for the *installed* set.
* `installer/windows/build_installer.py` downloads one vendored
  wheel from a fixed URL (`PyAudio-0.2.14-cp312-cp312-win_amd64.whl`)
  — a pinned artifact, not "latest".

Re-check the pins any time the lock changes:

```bash
python scripts/verify_release_checksums.py --check-lock
# lockfile OK: 127 pinned entries in requirements.lock
```

## Verifiable outputs (checksums)

`scripts/make_release.py` writes a `SHA256SUMS` file (GNU
`sha256sum` format, one `<sha256>  <name>` line per file) plus
`release-notes.md` for any release directory, and
`scripts/verify_release_checksums.py` re-hashes every listed
file and reports per-file pass/fail:

```bash
# Build the release directory however the release is produced,
# then:
python scripts/make_release.py <release-dir> 5.0.0
python scripts/verify_release_checksums.py <release-dir>/SHA256SUMS
# OK   peter-5.0.0.zip: match
# checksums: 1/1 match

# Anyone verifying a download uses the same file:
sha256sum -c SHA256SUMS
```

A tampered file, a missing file, or a malformed line fails the
run and is named (covered by `tests/test_verify_release_checksums.py`,
including a full round-trip through `make_release.write_release`).
This tool does not sign anything: signing needs the signing-key
decision (tracker B10) and is out of scope here.

## What is reproducible today

* The Python install: `pip install .` from a clean venv installs
  exactly the pinned set (verified end to end by
  `scripts/verify_fresh_install.py`, which also runs `pip check`
  and a smoke subset of the suite in the fresh venv).
* A release directory's contents: checksummed and verifiable as
  above.

## Remaining blocker

A **byte-identical rebuild of the Windows installer and the
Android APK cannot be verified in this VM**:

* The Windows installer (`installer/windows/build_installer.py` +
  `peter.iss`) needs Inno Setup 6 on a Windows machine; it has
  never been built on Windows from this tree. Its staging step is
  deterministic in what it copies, but the ISCC-compiled
  installer binary has not had two builds compared.
* The Android APK needs the Gradle toolchain, which does not
  build in this VM.

Until a Windows machine runs the installer build twice from a
clean checkout (with `SOURCE_DATE_EPOCH` set and the same Inno
Setup version) and an APK build is compared the same way, the
binary half of reproducibility stays **BLOCKED on the
Windows/Gradle toolchain**, not on anything in this repo. The
procedure to run when that hardware exists:

1. Clean checkout at the release tag, twice, into two directories.
2. In each: `python installer/windows/build_installer.py`
   (Windows) or the Gradle APK build (Android).
3. `python scripts/make_release.py <dir> <version>` in each, then
   `python scripts/verify_release_checksums.py` across the two
   `SHA256SUMS` files — identical hashes mean a reproducible
   binary build.

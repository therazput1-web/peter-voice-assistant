# ADR 0011: Production readiness is check-only updates, verified backups, honest failure tracking

- Status: Accepted (Phase 8, Production Readiness)
- Date: 2026-12-01

## Context

Phase 8 had to make Peter releasable: beta feedback, crash
handling, backups, release verification and a one-command
regression gate — without a signing infrastructure, without
real-device evidence, and without pretending any of those
existed. The decisions were mostly about what NOT to claim.

## Decision

- Updates stay check-only until rollback exists (item 188):
  the update checker reports that an update is available and
  verifies checksums, but it never installs. The signed-release
  verification path exists and never reports `verified` — there
  is no signing infrastructure yet, so a `verified` answer
  would be invented.
- Backups verify on restore (`peter/backup.py`): a backup is a
  timestamped directory with a SHA-256 manifest, and restore
  re-hashes every file against the manifest. A backup that does
  not verify is reported as such, not restored hopefully.
- Crashes are supervised, not hidden (`peter/reliability.py`):
  a crash log, an exponential-backoff supervisor (1 s, 2 s,
  4 s, … capped at 60 s, up to `max_restarts`), and
  per-provider rate-limit state. A crash is recorded with
  the user's consent flag for local crash reporting (default
  OFF, item 55).
- Failure tracking is public and honest (`peter/beta.py`):
  beta feedback plus a failure tracker rendered from the live
  data. The first rendered report honestly shows zero
  real-device failures — because no real device has run it
  (blocked item 19), not because none exist.
- Static file analysis is labelled what it is
  (`peter/file_scan.py`: secrets, suspicious shell strings,
  APK permissions) — NOT an antivirus. It never claims to
  detect malware.
- One-command regression (`scripts/run_regression.py`): the
  full suite plus the 200-prompt offline eval gate, so a
  release is judged by the same numbers every time. AI
  replies are evaluated deterministically over recorded
  replies (`peter/quality.py`), never by re-asking a model
  for its opinion of itself.

## Consequences

- A release can be cut (SHA256SUMS + release notes from the
  CHANGELOG via `scripts/make_release.py`) without ever
  implying the release was installed, signed, or tested on a
  real device.
- The beta program, the failure tracker and the quality eval
  all degrade to honest zeroes when their evidence does not
  exist yet, instead of to plausible-looking numbers.

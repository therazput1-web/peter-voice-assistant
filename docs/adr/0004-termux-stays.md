# ADR 0004: The Termux script stays (no move to legacy/)

- Status: Accepted (Phase 1, F1.3)
- Date: 2026-11-30

## Context

`android/peter_android.py` (9,843 lines after the Phase 1 split) runs in
Termux and is a fork that imports nothing from `peter/`. The Kotlin APK in
`android-app/` is the newer client. The question was whether the Termux
script moves to `legacy/` now that the app exists.

## Decision

It stays. The Kotlin app is a thin client over the dashboard server and does
not fully cover the Termux script: calls, SMS drafts, flashlight,
Termux:Widget shortcuts, Termux:API access and on-device automation still
need the script. Moving it to `legacy/` would delete a working feature
without a documented replacement (non-negotiable rule 1).

## Consequences

- The script is maintained: it was split in Phase 1 (`android/pa_core/`
  modules) and its shared pieces are synced byte-identical from `peter/`
  by `scripts/sync_android_core.py`.
- Revisit when the APK covers the full Termux feature set; the decision
  then needs the same evidence (feature-by-feature coverage), not a date.

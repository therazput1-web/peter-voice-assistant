# ADR 0001: One SQLite database replaces 20+ JSON state files

- Status: Accepted (Phase 1, F1.8)
- Date: 2026-11-30

## Context

Peter kept state in 20+ JSON files (`memory.json`, `expenses.json`,
`deadlines.json`, `habits.json`, `alarms.json`, `schedules.json`, ...).
Each file had its own load/save helpers, no transactions, no audit trail,
and no way to answer "what changed, and can it be undone?".

## Decision

One SQLite database (`~/.peter/profile/peter.db`, WAL mode) — `peter/store.py`
(`PeterStore`) — holds memories, expenses, deadlines, habits, alarms,
schedules, contacts, diary, study sessions, routine patterns, audit log,
idempotency keys and durable jobs. Migration (`migrate_from_json`) preserves
existing data: raw file contents are kept verbatim in `legacy_files`, plus a
best-effort typed import, idempotent via a `meta` key.

## Consequences

- New Phase 1 features (audit, idempotency, scheduler, memory schema) store
  in the DB.
- Legacy JSON readers remain authoritative in Phase 1; each moves to the
  store one module at a time in Phase 2, with its tests. No big-bang switch.
- Rollback: the JSON files are untouched by migration, so deleting `peter.db`
  returns Peter to JSON-only state (minus the new features' data).

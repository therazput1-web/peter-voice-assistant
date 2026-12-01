# ADR 0009: Proactive state lives in peter.db, on the durable scheduler

- Status: Accepted (Phase 6, Proactive)
- Date: 2026-12-01

## Context

Phase 6 added the proactive layer (`peter/proactive/`: daily
planner, smart reminders, routine learning, goals, productivity
reports, service, context). It needed somewhere to keep goals,
milestones and reminders across restarts, and something to run
the daily planning work on — without inventing a second store or
a second scheduler.

## Decision

- Same store, no new one: goals, milestones and reminders live
  in `peter.db` (schema v3 — the `goals` / `goal_milestones`
  tables from `peter.proactive.goals.GOALS_TABLE_SCHEMA`, plus
  `reminders`), created by the same `CREATE TABLE IF NOT
  EXISTS` pattern as every other table. Opening an existing
  database gains them with all rows preserved.
- Same scheduler: proactive work runs on the durable scheduler
  (`peter/scheduler.py`, jobs in the store's `jobs` table), so a
  planned run survives a restart instead of living in memory.
- Routine learning reads the `routine_patterns` table Peter has
  kept since Phase 1; it learns from what the user actually did,
  and a learned pattern is a suggestion (a nudge), not an action
  taken on the user's behalf.

## Consequences

- Proactive data gets the store's guarantees for free: WAL,
  transactions, the audit log, backup/restore, and the
  integrity checks from ADR 0011's tooling (item 141).
- Deleting the profile deletes the proactive state with it —
  there is no second copy to forget (and the stale-wipe fix,
  item 189, covers the store explicitly).

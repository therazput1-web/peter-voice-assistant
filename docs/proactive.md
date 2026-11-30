# Proactive Intelligence — Phase 6 (items 3E.29–3E.35)

New package `peter/proactive/` (pure logic, standard library only).
Every module works **only on data passed in by the caller** — there
is no live calendar, email, location, app, microphone, network, or
file access anywhere in this package, and nothing here speaks,
notifies, or schedules anything by itself. The caller supplies
structured inputs (from the user's own data, with their opt-in) and
gets back a plan, a due list, learned patterns, progress reports,
or cited suggestions.

Sample data in tests and examples uses the fictional user "Alex".
No real personal data is hardcoded anywhere in this package.

## Modules

### `peter/proactive/planner.py` — Daily AI Planner (3E.29)

`build_day_plan(date, tasks, habits, day_start="09:00",
day_end="21:00", break_minutes=10) -> DayPlan`

- **Input:** `TaskInput(title, estimated_minutes, due=None,
  priority=1–5, must_do=False, kind="task")` and
  `HabitInput(name, preferred_time="HH:MM", minutes=30)`.
- **Output:** `DayPlan` with `TimeBlock`s (title, start, end, kind,
  reason) plus an `unscheduled` list — anything that does not fit
  is reported with a reason, never silently dropped.
- **Prioritisation:** overdue → due today → `must_do` → higher
  priority → sooner deadline → longer estimate. Habits anchor at
  their preferred time when the slot is free, otherwise take the
  first free gap. Short breaks are inserted between blocks.
- `plan_summary(plan)` renders one human-readable summary.

### `peter/proactive/reminders.py` — Smart Reminder Engine (3E.30)

- **Model:** `Reminder(title, due, recurrence="none"|"daily"|
  "weekly", reminder_id="", snoozed_until=None, done=False)`.
  `snooze(minutes)` and `mark_done()` return copies; the original
  is never mutated.
- **Computation:** `due_reminders(reminders, now)`,
  `overdue_reminders(reminders, now)` (with `overdue_minutes`),
  `next_occurrence(reminder, after)` for daily/weekly recurrence.
- **Summaries:** `summarize_reminder(reminder, now)` and
  `summarize_all(reminders, now)` — natural-language lines such as
  "Overdue by 60 min: Submit assignment (was due Tue 01 Dec, 09:00)."
- **Scheduling is delegated, not re-implemented:** `to_job_payload(
  reminder)` builds the dict the existing durable scheduler stores
  (`peter.scheduler.DurableScheduler.schedule(...)` with
  `run_at=effective_due` and the payload's `"text"` spoken by the
  handler). This module schedules nothing and imports no scheduler.

### `peter/proactive/routines.py` — Routine Learning (3E.31)

`detect_patterns(records, min_occurrences=3)` from
`RoutineRecord(action, occurred_at, context="")` records.

- **Output:** `{"patterns": [LearnedPattern, ...], "too_few": [...]}`.
  A `LearnedPattern` reports occurrences, `typical_hour` (modal
  hour) with `hour_spread`, `typical_weekdays`, longest daily
  `streak`, and `confidence` (0.0–1.0, from occurrence count and
  time consistency — a ranking heuristic, not a probability).
- **No invented routines:** an action is only reported if it
  actually appears in the records and meets `min_occurrences`;
  anything rarer is listed under `too_few` ("not enough data yet").
- `pattern_summary(result)` renders the findings in plain language.

### `peter/proactive/context.py` — Context Awareness + Predictive Suggestions (3E.32, 3E.33)

`suggest_next_actions(records, now) -> list[Suggestion]` from
`ActivityRecord(record_id, kind, title, occurred_at,
status="done"|"in_progress", detail="", tags=())`.

- **Rules, in order, at most one suggestion per rule:**
  1. `resume` — the most recent `in_progress` activity.
  2. `routine` — an activity seen 3+ times, mostly within one hour
     of `now` ("usually done around now").
  3. `follow_up` — the most recent record tagged `follow_up`.
- **Every suggestion cites its source:** `Suggestion` always
  carries `source_record_id`, and constructing one without it
  raises `ValueError`. With no records the answer is `[]` — never
  a guess.
- `current_context_summary(records, now)` summarises the recent
  context, grounded in the records given.
- **No interruption is built in:** nothing here speaks or sends a
  notification. The caller decides whether and how to present a
  suggestion, and the user can opt out.

### `peter/proactive/goals.py` — Goal Tracking (3E.35)

- **Model:** `Goal(title, target, current=0, unit="",
  deadline=None, milestones=[], created=None)` with
  `Milestone(title, done=False)`. `add_progress(amount)` and
  `complete_milestone(title)` return updated copies.
- **Computation:** `progress_fraction` / `progress_percent`
  (capped at 100%), `milestone_progress`, `days_remaining`,
  `goal_status` (`completed` | `overdue` | `at_risk` — deadline
  within 7 days and under 50% — | `behind` — progress lags the
  share of elapsed time since creation — | `on_track`),
  `goal_report` (JSON-friendly dict) and `goals_summary` (text).
- **Persistence — schema only:** `GOALS_TABLE_SCHEMA` defines the
  `goals` + `goal_milestones` tables for `peter.db`. This module
  never touches the store; the Phase 6 coordinator adds the table
  to `peter/store.py` (owned by another stream).

## Tests

One file per module, deterministic fixtures (fictional "Alex"),
no clock, network, or files:

| Test file | Module |
|---|---|
| `tests/test_proactive_planner.py` | planner |
| `tests/test_proactive_reminders.py` | reminders |
| `tests/test_proactive_routines.py` | routines |
| `tests/test_proactive_goals.py` | goals |
| `tests/test_proactive_context.py` | context |

Run: `python -m pytest tests/test_proactive_*.py -q`
Lint: `python -m ruff check peter/proactive tests/test_proactive_*.py`

## What honestly still needs live data sources

None of this is wired to a live source yet — that is deliberate,
and the gaps are listed here rather than papered over:

- **Calendar:** the planner takes tasks/deadlines as data. Real
  calendar awareness needs an opt-in calendar integration (the
  user connects their own calendar and grants access); no calendar
  credentials are read or stored here.
- **Email:** reminders and goals take their inputs as data. Any
  future "remind me about this email" flow needs the user's
  opt-in Gmail access; nothing here reads email.
- **Location:** reminders are location-free by design. Location-
  based reminders ("when I get home") need an opt-in location
  source on the user's device, which does not exist in this phase.
- **Current app / activity:** context awareness works from
  activity records the caller supplies. Detecting the currently
  open app or project needs a permission-gated OS hook (Phase 6
  coordinator / platform stream) and explicit user consent.
- **Persistence:** goals (and learned patterns beyond the
  existing `routine_patterns` table) need the Phase 6 coordinator
  to add the `goals` table to `peter.db` per `GOALS_TABLE_SCHEMA`.
- **Firing reminders:** needs the caller to hand
  `to_job_payload(...)` to `DurableScheduler.schedule(...)`; this
  package does not start a scheduler thread or speak reminders.
- **Notifications / interruptions:** predictive suggestions are
  data only. Any spoken or on-screen nudge needs the Phase 6
  coordinator to add a presentation layer with user controls
  (including a way to turn suggestions off entirely).

## What Phase 6 still needs from the user

1. **Opt-ins (each separate, each revocable):** calendar access,
   email access, location access, and current-app detection —
   none is assumed; each needs the user to connect/grant it.
2. **How proactive Peter should be:** whether suggestions may be
   spoken unprompted, shown silently, or only on request — and a
   quiet-hours preference if spoken nudges are wanted.
3. **Goals persistence confirmation:** the coordinator's go-ahead
   to add the `goals` table to `peter.db` (schema is ready in
   `peter/proactive/goals.py`).

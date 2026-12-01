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

## Wiring (Phase 6 coordinator — done 1 Dec 2026)

The package is now wired into Peter by `peter/proactive/service.py`
(`ProactiveService`):

- **Planner (3E.29):** reads deadlines + habits from `peter.db`
  (store v3); calendar events are included as fixed busy blocks
  only when the `calendar` opt-in is on — otherwise the plan has
  no calendar input at all. Habits with no preferred time are
  placed as ordinary 30-minute blocks, never anchored at an
  invented hour. Study planning (G9) is a planner mode:
  `build_study_plan` turns every deadline into a study block.
  (Fixed along the way: the planner hardcoded every task block's
  kind to `"task"`, ignoring `TaskInput.kind` — study blocks now
  keep their kind.)
- **Reminders (3E.30):** persist in the `reminders` table and fire
  through the durable scheduler (`to_job_payload` → `schedule`).
  `fire_job` stays quiet when a reminder was done or snoozed past
  the firing, and re-schedules the next occurrence for daily/weekly
  reminders. The assistant's scheduler thread routes reminder jobs
  through `fire_job` (`peter/assistant.py`).
- **Routines (3E.31):** learned from the stored command history
  (`history.json`, intent = first two words), persisted in the
  `routine_patterns` table; nothing below `min_occurrences` is
  reported as a pattern.
- **Context (3E.32):** activity records are built from real store
  rows (study sessions, deadlines, diary); every suggestion cites
  its `source_record_id`.
- **Suggestions (3E.33):** default proactivity mode is
  `on_request` (stored in `peter.db` meta as `proactive.mode`) —
  nothing is spoken or shown unprompted until the user sets `show`
  or `speak` (`python main.py proactive mode <mode>`).
- **Knowledge (3E.34):** answers come from the second brain and
  always end with a `Sources:` line; no match is an honest
  "couldn't find anything … I won't guess".
- **Goals (3E.35):** the `goals` + `goal_milestones` tables from
  `GOALS_TABLE_SCHEMA` live in `peter.db` (store schema v3 —
  existing databases gain them on open, all rows preserved).
- **Productivity reports (G10):** real counts from the store
  (study minutes, deadlines, reminders, habits, goals).
- **Tools (70 total):** `day_plan`, `smart_reminder`,
  `routines_learn`, `suggestions`, `knowledge_ask`, `goal_track`,
  `productivity_report` — in the `productivity` and `planning`
  agent specs. Router tie-break (Phase 6): when two phrase
  keywords tie, the match resolves only when one matched phrase
  strictly contains the other ("what should i do next" beats
  vision's "what should i do"; "remind me every day" beats
  "remind me"). Unrelated phrase ties stay ambiguous, as before.
- **CLI:** `python main.py plan [YYYY-MM-DD|study]`,
  `goals list|add <title> <target>|progress <id> <amount>|milestone <id> <title>|report <id>`,
  `reminders list|add <title> [at HH:MM]|snooze <id> <minutes>|done <id>`,
  `proactive status|mode <on_request|show|speak>|suggestions`,
  `report [7|30]`.

## What honestly still needs live data sources

- **Calendar:** the planner takes opt-in local-calendar events as
  busy blocks. Google Calendar stays honestly unavailable (needs
  his credentials + opt-in, Phase 5).
- **Email:** reminders and goals take their inputs as data. Any
  future "remind me about this email" flow needs the user's
  opt-in Gmail access; nothing here reads email.
- **Location:** reminders are location-free by design. Location-
  based reminders ("when I get home") need an opt-in location
  source on the user's device, which does not exist in this phase.
- **Current app / activity:** context awareness works from
  activity records in the store. Detecting the currently open app
  or project needs a permission-gated OS hook and explicit user
  consent, which does not exist in this phase.
- **Notifications / interruptions:** predictive suggestions are
  data only. Spoken nudges need the user to set proactivity mode
  to `speak` (default is `on_request`); there is no push channel.

## What Phase 6 still needs from the user

1. **Opt-ins (each separate, each revocable):** calendar access
   (planner busy blocks), email access, location access, and
   current-app detection — none is assumed.
2. **How proactive Peter should be:** `on_request` (default),
   `show`, or `speak` — set with
   `python main.py proactive mode <mode>`; quiet-hours preference
   if spoken nudges are wanted (not built yet).

# Function calling

Peter's function calling is a separate system from the 77 Agent
Tools in `peter/tools/`. The Agent Tools are the skill registry
(keyword routing + handlers); this module
(`peter/function_calling.py`) is the guarded LLM path: the
on-device model picks ONE tool from an allowlist and fills in its
arguments as JSON, the validator checks every argument, and a
consequential tool is only *proposed* — it runs after the user's
explicit "yes" on the next turn. A wrong model output can never
act on its own.

## The 34 tools

The shipped set is `MULTI_TOOL_TOOLS` (config D34, 34 tools).
`TOOLS` and `MULTI_TOOL_TOOLS` hold the identical set — the
audit-verified invariant — and every tool appears in exactly one
group of the grouped prompt. The 14 original tools (D14, 42/42
value-exact on 1 Dec 2026) keep their order; the 20 new tools
(PETER 5.0 Phase 3 task 3.6) follow in group order.

| Tool | Args | Consequential | Backend (real, existing) |
| --- | --- | --- | --- |
| `set_timer` | minutes 1–600 | yes | `peter/tools/timer.py` |
| `set_alarm` | time HH:MM | yes | `peter/tools/alarm.py` |
| `add_expense` | amount, category enum | yes | `peter/expenses.py` |
| `remember` | key, value | yes | memory (`answer_from_memory`) |
| `weather` | city | no | `peter/skills.py` `weather` |
| `search_notes` | query | no | `peter/tools/search_notes.py` |
| `add_reminder` | text, time HH:MM | yes | `peter/tools/reminders.py` |
| `get_expenses_today` | — | no | `peter/expenses.py` |
| `get_time` | — | no | `peter/tools/time.py` |
| `get_date` | — | no | `peter/tools/date.py` |
| `tell_joke` | — | no | `peter/tools/joke.py` |
| `wiki_search` | query | no | `peter/tools/wiki.py` |
| `get_news` | — | no | `peter/tools/news.py` |
| `get_quote` | — | no | `peter/tools/quote.py` |
| `add_deadline` | subject, date | yes | `peter/deadlines.py` (`deadline_add`) |
| `list_deadlines` | — | no | `peter/deadlines.py` (`deadlines_list`) |
| `add_habit` | name | yes | `peter/habits.py` (`habit_add`) |
| `list_habits` | — | no | `peter/habits.py` (`habits_list`) |
| `mark_habit_done` | name | yes | `peter/habits.py` `mark_done` |
| `take_note` | text | yes | `peter/skills.py` `take_note` |
| `get_diary` | — | no | `peter/diary.py` (`diary`) |
| `start_quiz` | subject enum (18 banks) | no | `peter/quiz.py`, banks in `quiz/` |
| `convert_units` | value, from_unit, to_unit | no | `peter/features.py` `convert_units` |
| `translate_text` | text, language enum (24) | no | `peter/features.py` `LANG_CODES` via `peter/skills.py` `translate` |
| `get_cricket_score` | — | no | `peter/skills.py` `cricket` |
| `get_train_status` | train_no 4–5 digits, date | no | `peter/train.py` |
| `get_pnr_status` | pnr exactly 10 digits | no | `peter/train.py` |
| `open_file` | name | no | `peter/skills.py` `open_file_by_name` |
| `set_brightness` | level 0–100 | yes | `peter/skills.py` `brightness` |
| `get_system_status` | — | no | `peter/skills.py` `system_status` |
| `get_wifi_status` | — | no | `peter/skills.py` `wifi_status` |
| `get_calendar_events` | — | no | `peter/tools/calendar.py` (local calendar, opt-in) |
| `create_calendar_event` | title, date, time HH:MM | yes | `peter/tools/calendar.py` (local calendar, opt-in) |
| `call_contact` | name | yes | `peter/skills.py` `call_contact` (looks the contact up and speaks the number) |

Deliberately NOT a tool: `send_sms`. There is no send-SMS
backend — the laptop has no SMS and the phone skill only
reads/replies — so a tool with no backend would be a fake.

## Argument validation

`validate_tool_call` checks every argument (type, range, format,
enum membership) and returns `(action, cleaned_args, "")` on
success or `(None, None, reason)` on failure. Invalid values are
rejected with a clear error, never silently coerced to a wrong
value. The kinds:

- `int` / `number` — range-checked (`minutes` 1–600,
  `level` 0–100, `amount` 0.01–10,000,000, `value` > 0).
- `time` — strict `HH:MM` 24-hour.
- `category` — expense enum, with an explicit synonym map
  (`chai`/`tea` → `food`, `books` → `shopping`); anything else
  is rejected.
- `text` — non-empty, max length per tool; underscores become
  spaces and listed American spellings become the user's British
  ones (`favorite` → `favourite`), because a stored underscore
  key can never be recalled.
- `date` — `YYYY-MM-DD`, or the words `today` / `tomorrow`
  (normalised to ISO using the repo's `date.today()` convention,
  same as `deadlines`/`diary`/`habits`). Must be a real calendar
  date from today to 730 days ahead; past dates are rejected.
- `pnr` — exactly 10 digits (an int is normalised to its digit
  string).
- `train_no` — 4–5 digits.
- `language` — one of the 24 languages in `LANG_CODES`
  (`mandarin` → `chinese` is the only synonym).
- `quiz_subject` — one of the 18 subjects with a question bank
  in `quiz/` (synonyms: `data structures` → `datastructures`,
  `cyber security` → `cybersecurityfundamentals`, and others).
- `unit` — one of the backend's own unit tables (length +
  weight + temperature from `peter/features.py`). Currency codes
  (`usd`, `inr`) are NOT accepted: the backend handles currency
  through a separate live-rates path, and `convert_units` covers
  physical units only.

The validator's enums are pinned to the backends by tests
(`tests/test_function_calling_v50.py` asserts `CONVERT_UNITS`
equals the backend tables, `TRANSLATE_LANGUAGES` equals
`LANG_CODES`, and `QUIZ_SUBJECTS` equals the banks on disk), so
a backend change that adds or removes a value fails loudly in
tests instead of silently at execution time.

## Confirmation

A consequential tool — anything that writes, changes a device
setting, or contacts someone (12 tools: `set_timer`,
`set_alarm`, `add_expense`, `remember`, `add_reminder`,
`add_deadline`, `add_habit`, `mark_habit_done`, `take_note`,
`set_brightness`, `create_calendar_event`, `call_contact`) — is
only *proposed*: the Assistant speaks the confirmation sentence
from `describe_proposal` (which names the user's own words back
to them, in English or Hindi) and acts only on an explicit "yes"
on the next turn. Read-only tools execute at once — there is
nothing to undo. `open_file` is read-only here: it opens a file
the user named, writes nothing, sends nothing, contacts nobody
(same permission as the Agent Tool registry, which lists it as
`read`). `start_quiz` is read-only too: it starts an interactive
session, not a write.

## Retry discipline

One attempt per turn (`MAX_TOOL_CALL_ATTEMPTS_PER_TURN = 1`).
A failed parse or validation returns `None` and the caller
(`LocalLLM.ask_tool_call` in `peter/llm.py`, via
`Assistant._ask_llm`) falls back to the normal chat answer.
There is no retry loop anywhere in this module, so a bad model
output can never loop forever. The same limit holds per tool:
every tool gets at most that one attempt per turn.

## The prompt

The shipped prompt is the grouped prompt
(`build_multi_tool_prompt`, built by
`build_grouped_tool_prompt`): tools grouped by intent (Time,
Money, Memory, Study, Communication, Device, Travel,
Information, Utilities) with a one-line description each, plus
disambiguation rules and a copy-the-user's-words-exactly
instruction. Schema-only listing with `<...>` slots — NO
concrete example values: the v3.7.0 echo failure came from
examples (the model echoed the `add_expense` example for every
request). The prompt text is pinned byte-identical in
`tests/test_v38a.py` (`PROBED_D34_PROMPT`); a single changed
word is a different configuration and needs re-probing.

Routing: `tool_for_intent` picks a hint by keyword (the same
deterministic routing the skill registry uses) — the hint only
decides that the request is a multi-tool request; the model
chooses among all 34 tools. `is_tool_intent` gates the attempt.
`call` needs a word boundary so `recall` is never mistaken for
a phone call, and `mark ... done` / `did my ...` route to
`mark_habit_done` even without the word `habit`.

## Evaluation

Probe: `scripts/probe_tools_v50.py` (real Qwen2.5-1.5B,
temperature 0.0, `--configs D34,D14`). Each tool gets 3 model
prompts (clean, variant phrasing, third phrasing) plus validator
edge cases run directly (invalid value, missing required arg,
ambiguous input). Ship bar: >= 90% value-exact per config.
Report: `evals/reports/tools-2026-12-02.json`.

<!-- MEASURED RESULTS — interim, 2 Dec 2026 ~01:50 IST. The D34
model probe is still running (see below); the numbers here are
the results so far, not the final ones. Update this section from
evals/reports/tools-2026-12-02.json once the probe completes —
do not present interim numbers as final. -->

## Evaluation (interim — probe still running)

- Validator edge cases: **44/44 (100%)** — every new tool's
  invalid value, missing required arg and ambiguous input is
  rejected (or accepted, where the validator documents that
  behaviour, e.g. extra args ignored, `data_structures`
  normalising to `datastructures`).
- Model probe (config D34, real Qwen2.5-1.5B, temp 0.0):
  **12/12 value-exact so far** — `set_timer` 3/3, `set_alarm`
  3/3, `add_expense` 3/3, `weather` 3/3. The remaining 30 tools
  are being probed by a detached background run
  (`scripts/probe_tools_v50.py --configs D34`, resumable — it
  saves after every tool and skips finished tools on re-run).
  Per-tool accuracy for all 34 tools lands in
  `evals/reports/tools-2026-12-02.json` (`configs.D34.per_tool`
  and `.rows`); the ship bar is >= 90% value-exact per config.
- Why the probe is slow: the VM is shared with other PETER 5.0
  workers running the same model at the same time, so a single
  prompt takes 12–408 s of wall time (per-prompt latencies are
  recorded in the report rows). The first D34 run was killed by
  a VM restart with no config saved; the script now saves after
  every tool and resumes, so a kill loses at most one tool.
- The separate 14-tool D14 regression config was deliberately
  NOT run: D34 already measures the 14 original tools under the
  new 34-tool prompt (same 3 prompts each), so the regression
  comparison (D34 per-tool rows vs the 1 Dec 2026 D14 report,
  42/42) is available from D34 alone. Re-run with
  `--configs D34,D14` if the disentangled 14-tool number is
  ever wanted.
- To check or resume the probe:
  `python scripts/probe_tools_v50.py --configs D34` (from the
  repo root, with the test venv). It resumes from the partial
  report automatically.

## Tests

- `tests/test_function_calling_v50.py` — the 34-tool suite:
  schema validity of all 34 tools, `TOOLS` /
  `MULTI_TOOL_TOOLS` identical sets, backend-enum sync,
  validation accepts valid calls and rejects invalid values
  (parametrised per kind), consequential tools require
  confirmation with a specific proposal sentence, parser handles
  the new tools in flat and nested form, routing for the new
  tools, grouped prompt lists all 34 tools, retry discipline = 1.
- `tests/test_v38a.py` — pins the shipped 34-tool prompt
  byte-identical (`PROBED_D34_PROMPT`) and cross-checks it
  against the probe report; keeps the historical 14-tool D14
  literal and the 1 Dec 2026 report numbers.
- `tests/test_p3_function_calling.py` — grouped-prompt shape and
  the 34-tool shipped set.
- `tests/test_v37a.py`, `tests/llm/test_v37a.py` — the original
  single-tool routing and validation behaviour, unchanged.

Run with the repo test venv:
`/home/hatch/workspace/peter-test-venv/bin/python -m pytest
tests/test_function_calling_v50.py tests/test_v38a.py
tests/test_p3_function_calling.py -q`

# Permission boundaries (PETER 5.0 Section 10, item 10.26)

The single statement of what Peter may do on his own, what needs
the user to say yes, and what is forbidden outright. It is derived
from the code, not from intent: every claim below names the place
that enforces it, and `tests/test_permission_boundaries.py` fails
if the registry, the function-calling table, or this document drift
apart. If you add a tool, update all three together.

## The model: three authorisations, never one

Peter acts from three different sources, and each has its own gate.
A gate from one source never substitutes for another — a nonce
confirmation is not a PIN, and a PIN is not a confirmation.

| Source | What it authorises | Gate |
|---|---|---|
| The user's own command (voice / text / dashboard) | The action the user just asked for, in their own words | None for reads and writes — the command itself is the authorisation. Sensitive tools additionally need a PIN (below). |
| An LLM-proposed tool call (function calling) | One validated tool call the model proposed from the user's request | Consequential calls need a nonce confirmation ("yes `<nonce>`", one turn only). The only sensitive action in that allowlist, `call_contact`, additionally needs a PIN at execution time. |
| A multi-step agent plan (agent loop, workflows, computer automation, parallel runs) | Each planned step, in order | Any step whose tool is not read-only needs confirmation first (unless the user already confirmed that exact plan). Sensitive steps additionally need a PIN at execution time, re-checked even after confirmation. |

## Permission tokens

Declared per tool in `peter/tools/registry.py` (`Tool.permissions`,
`PERMISSIONS`). `Tool.read_only` is True exactly when a tool
declares none of `write`, `execute`, `sensitive` — every
enforcement point reads that one property, so there is no second,
weaker gate.

| Token | Meaning |
|---|---|
| `read` | No state change; may run on the user's command with no confirmation. |
| `write` | Changes Peter's own stored state (a reminder, a note, an expense). Needs confirmation when proposed by the model or a plan; runs on a direct user command. |
| `execute` | Runs an external program or drives another app / the OS (terminal commands, launching apps, browser actions). Never read-only, even when it stores nothing. Same gate as `write`. |
| `network` | Leaves the device (web, phone sync). A read-only network tool (weather, news) runs without confirmation; a network write still needs the write gate. |
| `sensitive` | Needs a PIN **and** a confirmation. PIN first, at execution time, fail closed: no PIN configured, or a locked / expired session, refuses outright. A voice match never satisfies it. |

## Per-category table (79 tools, verified 9 Dec 2026)

### Read-only — run on the user's command, no confirmation (38)

`about_user`, `analytics`, `convert`, `custom_agents`, `date`,
`day_plan`, `deadlines_list`, `desktop`, `devsec`, `diary`,
`exam_countdown`, `file_intelligence`, `good_morning`, `habits_list`, `hello`, `help`, `history`,
`introduce`, `joke`, `knowledge_ask`, `morning_briefing`,
`open_file`, `phone_drive`, `phone_screen`, `plugins`,
`productivity_report`, `quiz`, `quote`, `recall`, `reminders`,
`routines_learn`, `search_notes`, `stop`, `suggestions`,
`system_status`, `time`, `vision`, `wifi`

Note: `open_file` is read-only by design — opening a file the
user named is a read, not an execution. It launches the file's
associated app, which is the documented exception, not an
oversight.

### Read + network — read-only, leaves the device (12)

`cricket`, `device_health`, `dictionary`, `directions`, `news`,
`phone_email`, `remote_vision`, `speed_test`, `train`, `translate`,
`weather`, `wiki`

### Read + write — local state change (17)

`alarm`, `automation`, `brightness`, `change_voice`, `coding_agent`,
`deadline_add`, `expenses`, `goal_track`, `habit_add`,
`model_selector`, `plugin_manage`, `remember`, `schedule_reminder`,
`smart_reminder`, `take_note`, `timer`, `workflow`

### Write only (1)

`calendar`

### Network + write (3)

`clipboard_sync`, `device_notifications`, `device_sync`

### Execute — runs something else (3)

`browser_automation` (`read` + `write` + `execute` + `network`),
`coding` (`read` + `write` + `execute`),
`desktop_control` (`read` + `write` + `execute`)

### Sensitive — PIN + confirmation (5)

| Tool | Permissions | What the PIN protects |
|---|---|---|
| `call` | `read` + `sensitive` | Placing a call / revealing a contact's number. Legacy path (`skills.call_contact`) enforces the PIN itself via `_require_pin`, so the gate holds even when the router abstains and the legacy handler runs. |
| `sms_autopilot` | `sensitive` | Bank-SMS autopilot (opt-in, off by default): status, enable/disable. |
| `pairing` | `write` + `sensitive` | Authenticated pairing: status, session list, revocation. |
| `screen_control` | `write` + `sensitive` | Phone app control through Accessibility: tap, scroll, type, back, home, fill forms. |
| `device_control` | `write` + `sensitive` + `network` | Bidirectional control of the paired phone: status, health, clipboard, notifications. |

No other tool declares `sensitive`. If a new tool needs it, add
it here, to the PIN gates, and to the tests — a sensitive tool
that is not in this table is a bug.

## Enforcement points (where the gates live)

1. **Direct router path** — `Assistant._handle_inner`
   (`peter/assistant.py`): a routed tool with `sensitive` in its
   permissions runs `pin_gate()` before its handler; refusal is
   audited as `tool_call.pin_refused`. Non-sensitive tools run on
   the user's command.
2. **Legacy handler path** — `skills.find_handler`: handlers run
   on the user's command. The sensitive legacy handler
   (`call_contact`) enforces the PIN itself; the others are
   read/write tools whose authorisation is the command.
3. **Function calling** — `Assistant._ask_llm`
   (`peter/assistant.py`) + `peter/function_calling.py`:
   `is_consequential(action)` decides the nonce confirmation;
   `_execute_tool_call` re-checks the PIN for `call_contact` and
   ground-checks financial / messaging actions against what the
   user actually said (`tool_call.grounding_refused` on mismatch).
   The function-calling table (34 tools) and the registry (79
   tools) are separate systems; `tests/test_permission_boundaries.py`
   pins their agreement tool by tool, including the two deliberate
   exceptions: `get_expenses_today` and `get_calendar_events`
   are read-only views of write tools, so they are not
   consequential even though their registry counterparts are not
   read-only.
4. **Agent loop** — `Agent._execute_plan` (`peter/agent.py`): a
   non-read-only step stops at `awaiting_confirmation` unless
   the user confirmed that plan (`confirm_and_run` sets
   `auto_confirm` for exactly that run); a sensitive step then
   stops at `awaiting_pin` unless the PIN session is unlocked
   right then — confirmation does not bypass the PIN gate, and
   the gate is re-checked on the confirmed run, so an expired
   session still refuses. A fallback is never a write / execute /
   sensitive tool (`Agent._try_fallback`).
5. **Workflows / computer automation / parallel runs** —
   `peter/workflows.py`, `peter/computer/automation.py`,
   `peter/parallel.py`: all read `Tool.read_only` for the same
   confirmation gate.
6. **Dashboard** — `POST /command` (`peter/dashboard.py`)
   requires the per-install token (`X-Peter-Token`, mode 0600)
   and routes through the normal command handler, so every gate
   above applies to dashboard commands too.

## Forbidden — never allowed, in any path

- Disabling, bypassing or auto-approving the PIN, the nonce
  confirmation, or any gate in this document. There is no
  auto-approve mode.
- Sending an SMS from the laptop (no SMS backend — `send_sms`
  is deliberately absent from the function-calling allowlist).
- Handling a UPI PIN, or moving money without the user's
  confirmation. UPI is a prefilled payment link only; Peter
  never sees the PIN.
- Executing content from untrusted sources, or opening links
  from untrusted content (see `peter/injection.py` and
  `peter/malicious_content.py`).
- Sharing, sending or speaking a password, OTP, PIN, private
  key or other credential, to anyone, for any reason.
- Running a tool the user did not ask for: a proposed action
  whose amount, recipient or message does not match what the
  user said is refused by the grounding check, even after a
  nonce confirmation.
- A wipe ("delete everything") without the double confirmation
  (arm, then "yes, delete everything" while armed). The wipe is
  irreversible and is audited before it runs
  (`peter/audit.py::record_wipe`).

## Destructive direct commands

A direct user command is its own authorisation, including for
deletes — "delete expense 500" deletes it. The safety net is
not a confirmation prompt but reversibility: expenses and
reminders are undoable (`peter/audit.py::undo_last`), and the
wipe — the one delete with no inverse — needs the double
confirmation above.

## Audit

Every decision in this document leaves a row in the hash-chained
audit log (`peter/audit.py`, item 10.25): `pin.attempt`,
`tool_call.pin_refused`, `tool_call.confirmed`,
`tool_call.denied`, `tool_call.confirm_failed`,
`tool_call.grounding_refused`, `tool_call.execute` (arguments
redacted), `key_rotation*`, `wipe_data`, `emergency.stop/resume`.
`audit_coverage()` reports any of these with zero rows.

## Changing this document

A new tool, a changed permission, or a new gate needs all three:
the registry declaration, this document, and
`tests/test_permission_boundaries.py`. A permission change that
is not in the doc fails the doc test; a sensitive tool that is
not in the sensitive table fails the registry test.

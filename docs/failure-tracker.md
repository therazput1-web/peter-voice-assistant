# Public Failure Tracker

How PETER records, triages, and publishes its failures — honestly.
No failure is listed here unless it really happened and is recorded
somewhere verifiable first.

> **Publication status: content-ready only, NOT published.** Putting
> this tracker anywhere public needs the project owner's explicit
> go-ahead. Nothing in this document has been posted, shared, or
> published anywhere.

## Purpose

The tracker is the public record of what is broken or has broken in
PETER, so users can see known problems before they hit them and
contributors can see what needs fixing. It lists real failures only:
a failure is never added from a guess, a hunch, or a test that merely
skipped. (A skipped test is not a failure; a flaky test is, and it is
already in the tracker.)

## What it lists

Each entry comes from the `failures` table in `peter.db`
(`peter/beta.py`) and has:

| Field | Meaning |
|---|---|
| Title | Short description of the failure |
| Area | Subsystem (e.g. `voice`, `tests`, `android-build`, `memory`) |
| First seen | Date the failure was first observed |
| Source | Where it was recorded (tracker/roadmap section, test run, or phase report) — so anyone can verify it |
| Status | `open` or `fixed` |
| Detail | What happened, in plain words |

Severity and reproduction steps are **not** stored in the tracker.
Where a published rendering shows them, they read "not recorded"
rather than guessed.

## Current state (honest, as of 2 December 2026)

**0 real failures recorded — no users yet.**

The live store is empty: the `beta_feedback` table holds 0 rows and
the `failures` table holds 0 rows. There are no beta users yet
(recruitment is the owner's job — roadmap item 2.1), so no
user-reported failure could exist, and none is claimed.

The tracker *code* ships with a seed list of 7 failures already
recorded in the program's own tracker and roadmap documents (flaky
live-network speed test; Playwright Chromium download failure;
MiniLM tokenizer snapshot failure; Gradle download/daemon failure;
JVM loopback TCP blocked in the VM sandbox; shipped wake-word model
failing its ship bars; voice latency budgets missed on the VM).
Those 7 rows are inserted only by running `main.py failures seed`
— they are **not** in the live store today — and seeding is
idempotent: re-running it never duplicates a row and never invents
a new one. Every seeded row names its source document so a reader
can verify it.

**0 real-device failures have ever been recorded.** That zero is
honest, not a clean bill of health: the APK has never been installed
or run on a real device, so no failure could have been observed on
one. A failure counts as a real-device failure only when its source
or detail names the real-device run (e.g. "real device",
"phone-test"); a row that says it was *not* a real-device failure
does not count.

## How a failure gets added

1. The failure must be real and recorded somewhere first — a test
   run, a phase report, the tracker, or the roadmap.
2. It is added with its source, so anyone can verify it:
   `peter.beta.record_failure(store, title, area=…, source=…,
   detail=…)`.
3. A duplicate title is refused — the existing row is the record.
   Duplicates are grouped under the first report, never deleted:
   they are the frequency signal.
4. Failures reported by beta users arrive as feedback first
   (`main.py beta submit <category> "<text>"`, the dashboard
   `POST /beta/feedback`, or the CLI) and are triaged into tracker
   rows by a maintainer.

## How status changes work

- Feedback moves `new` → `triaged` → `fixed` / `wontfix`
  (`peter.beta.set_feedback_status`).
- Failures move `open` → `fixed` (`main.py failures fix <id>`).
  A failure is closed only once the fix has landed **with a
  regression test**; the release changelog names the fixed items.
- If a failure cannot be reproduced, that is recorded and the row
  stays open — it is never closed as "cannot reproduce" without the
  attempt recorded.
- The dashboard (`GET /beta`, token-gated) shows the live summary
  counts plus the open failures; `main.py failure-report` renders
  the full report from the tracker. An empty tracker renders an
  honest "0 failures recorded", never an invented row.

## Privacy rule

**No personal data in the tracker — ever.**

- Failure rows contain no names, contact details, device
  identifiers, account data, or log contents. Device logs are
  attached only by naming the log file in the source when the
  failure is recorded from a device; log contents are never pasted
  into the tracker.
- Beta feedback may include an optional contact field, supplied by
  the submitter themselves so they can be told when a fix lands.
  Contact details are stored in the feedback table only, are never
  copied into the failure tracker, and are never published.
  The dashboard's `GET /beta` endpoint exposes counts and failure
  rows only — no feedback text and no contact details.
- No personal data is collected without consent (roadmap item
  2.17). Feedback is submitted by the user (CLI, token-gated
  dashboard endpoint); nothing is collected silently.

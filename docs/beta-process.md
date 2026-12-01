# Beta Program — Feedback & Failure Process (Phase 8, 1F.3 / 1F.4, G19)

How real users' reports turn into fixes. No fake users, no invented
feedback, no invented failures — the process only works on real input.

## The pieces (all shipped in Phase 8)

| Piece | Where | What it holds |
|---|---|---|
| Feedback store | `peter.db` → `beta_feedback` (`peter/beta.py`) | Real submissions only: category (`bug` / `feature` / `praise` / `other`), text, optional contact, status (`new` → `triaged` → `fixed` / `wontfix`), timestamp |
| Failure tracker | `peter.db` → `failures` (`peter/beta.py`) | Real failures only, each with area, first-seen date, source (tracker/roadmap section), status (`open` / `fixed`) |
| CLI | `main.py beta …` / `main.py failures …` | Submit, list, summary, seed, fix |
| Dashboard | `GET /beta` (summary + open failures), `POST /beta/feedback` (token-gated) | Read the tracker; submit feedback from the local dashboard |

## How a user submits feedback

1. **CLI:** `python main.py beta submit bug "The timer voice is too quiet"`
   (category first, text in quotes). The reply confirms the row number.
2. **Dashboard:** `POST /beta/feedback` with the dashboard token:
   `{"category": "bug", "text": "...", "contact": "…"}` (contact optional).
3. **Voice:** not wired — feedback is text, so it is recorded verbatim.
   (Saying it aloud would risk transcription changing the report.)

## How a failure gets recorded

- A failure is added ONLY when it is real and recorded somewhere first
  (a test run, a phase report, the tracker, the roadmap). The row must
  name its source so anyone can verify it:
  `main.py failures` shows the list; new real failures are added with
  `peter.beta.record_failure(store, title, area=…, source=…, detail=…)`.
- A duplicate title is refused — the existing row is the record.
- **Seeding:** `main.py failures seed` inserts the 7 failures already
  recorded in the program (flaky speed test, Playwright download,
  MiniLM tokenizer, Gradle, JVM loopback, wake-word ship bars, voice
  latency budgets). It is idempotent — re-running it changes nothing.
- Never add a failure from a guess, a hunch, or a test that merely
  skipped. A skipped test is not a failure; a flaky test is, and it is
  already in the tracker.

## The fix loop (G19 — "fix frequently reported bugs")

1. **Triage (weekly, or when a report lands):** `main.py beta list` and
   `main.py failures list`. Set status: `triaged` for feedback being
   worked on. Group duplicates under the first report; do not delete
   duplicates — they are the frequency signal.
2. **Reproduce:** reproduce the bug on the same kind of machine the
   reporter used (VM, Windows laptop, or real phone — the report should
   say which). If it cannot be reproduced, say so in the row's status
   and keep it open; do not close it as "cannot reproduce" without the
   attempt recorded.
3. **Fix + test:** the fix lands with a regression test that fails
   before the fix and passes after it. The test name cites the feedback
   or failure id.
4. **Close:** `main.py failures fix <id>` for failures;
   `peter.beta.set_feedback_status(store, id, "fixed")` for feedback.
   The CHANGELOG entry for the release names the fixed items.
5. **Report back:** the reporter (if they left contact) gets the fix
   version. No contact → the fix is still listed in the release notes.

## What is still missing (blocked on the user, B6)

- **Beta users themselves (50–100).** Recruitment is the user's job.
  Until real users exist, the store is honestly empty: `main.py beta
  summary` prints `0 total`. That zero is a fact, not a failure.
- The first fixes therefore await real reports. Nothing in this process
  invents a report to have something to fix.

# Android Failure Report — TEMPLATE (P1 item 20)

> **How to use this template:** copy it to
> `docs/android/failure-report-YYYY-MM-DD.md` and fill it in from the
> failure tracker (`main.py failures list` / `main.py failure-report`),
> which renders this same structure from the real rows. **Never
> pre-fill a failure you did not observe.** An empty table is an honest
> empty table — it means no failure has been recorded, not that the
> build is proven good. See `docs/beta-process.md` for how a failure
> gets recorded in the first place.
>
> **Status of this template:** the APK has never been installed or run
> on a real device (P1 item 19 never happened), so no section below
> has ever been filled in from a real device. Every field that has no
> real value yet must read `not recorded`, not a guess.

## 1. Device / build under test

| Field | Value |
|---|---|
| Device model | `[e.g. Samsung Galaxy A15 5G — fill in only the phone actually used]` |
| Android version | `[e.g. Android 14 — fill in only the version actually on that phone]` |
| APK version / build | `[APK file name + version, e.g. the output of scripts/make_release.py]` |
| Install source | `[how the APK reached the phone — sideload / adb install / …]` |
| Tester | `[name/handle of the real person who ran the test]` |
| Test date | `[YYYY-MM-DD]` |

Leave a field as `not recorded` when there is no real value. Do not
copy a value from another phone, another build, or the VM.

## 2. Failure summary

`[N]` failures recorded in the tracker (`[N]` open, `[N]` fixed).
When the tracker is empty, this section reads exactly:

> No failures recorded.

| ID | Title | Area | Severity | Status | First seen | Repro steps |
|---:|---|---|---|---|---|---|
| `[tracker id]` | `[exact title from the tracker row]` | `[tracker area]` | `[critical / high / medium / low — only if the tester assigned one; otherwise "not recorded"]` | `[open / fixed]` | `[YYYY-MM-DD]` | `[numbered steps that reproduce it on the device, or "not recorded"]` |

Rules for this table:

- One row per failure **in the tracker** (`peter/beta.py`,
  table `failures`). A failure that is not in the tracker does not
  belong here — record it first (`peter.beta.record_failure`, with a
  source naming where it was observed), then add the row.
- Title, area, status, and first-seen date are copied verbatim from
  the tracker row. Never reword a title to sound worse — or better.
- **Severity and repro steps are not stored in the tracker.** Fill
  them in only from what the tester actually observed; otherwise
  write `not recorded`. Never guess a severity, and never write repro
  steps you did not run.
- A skipped test is not a failure. A flaky test is, and it is already
  in the tracker when it was recorded there.

## 3. Environment

| Field | Value |
|---|---|
| Android version | `[as section 1]` |
| APK version / build | `[as section 1]` |
| Network | `[Wi-Fi / mobile data / offline — the network actually in use during the test]` |
| Battery / power state | `[e.g. 62%, not in battery saver — only if measured]` |
| Other apps running | `[only if relevant to a failure, e.g. "YouTube in foreground during wake-word test"]` |

## 4. Logs / evidence

One block per failure in section 2. No failure → this section reads:

> No failures recorded, so there are no logs or evidence pointers to list.

### Failure #[ID]: [title]

- Area: `[area]`
- Status: `[open / fixed]`
- First seen: `[YYYY-MM-DD]`
- Source: `[where it was recorded — tracker/roadmap section, test name, or device run; this is what makes the row verifiable]`
- Detail: `[the tracker's detail text, verbatim]`
- Device log: `[logcat excerpt file / screenshot path — attach the real file; "not attached" if none was captured]`
- Tester notes: `[anything the tester observed that the tracker row does not say]`

Never paste a log line you did not capture, and never attach a
screenshot from a different phone or build. A missing log is reported
as missing, not reconstructed.

## 5. Triage notes

- Which open failures were reproduced on the device, and which could
  not be reproduced (with the attempt recorded — "could not
  reproduce" without an attempt is not a triage outcome).
- Which failures are blocked on something outside the test (a missing
  permission, a missing credential, a device the tester does not
  have) — name the blocker, do not close the failure.
- Fixes land with a regression test that fails before the fix and
  passes after it; the test name cites the failure id. Close with
  `main.py failures fix <id>` (see `docs/beta-process.md`).

When the tracker is empty, this section reads:

> Nothing to triage — the tracker is empty.

## 6. Real-device failures recorded: [N]

**This section is the honest headline of the report.** It counts only
failures whose tracker row names a real-device run in its source —
a VM failure, however real, is not a real-device failure.

- **If the count is 0:** write the reason in full. As of the first
  rendering (2026-12-01) the reason is: **the APK has never been
  installed or run on a real device (P1 item 19 never happened), so
  no failure could have been observed on one.** A zero here is not a
  clean bill of health — it is the absence of any observation.
- **If the count is above 0:** name the rows (failure ids) whose
  source names the device run, and the device each was seen on.
  The count only moves when a real-device failure is recorded with
  its device run in the source — never by reclassifying a VM failure.

## Rendering

`peter.beta.render_failure_report(store)` renders this exact
structure from the live tracker (`main.py failure-report` prints it).
The rendered report is the tracker speaking; this template is the
blank form a human fills in by hand when a device test happens.
Both must agree: a rendered report never contains a failure the
template would not allow, and a hand-filled report never contains a
failure the tracker does not hold.

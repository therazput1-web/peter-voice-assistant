# Device Testing — what is actually known (PETER 5.0, Phase 1)

> **Honest scope:** this file consolidates only what is confirmed.
> Nothing beyond the two facts in §1 has been verified on a real
> device. Anything listed in §3 as "unknown / not yet recorded" must
> not be filled in from memory, estimates or a VM run — record it only
> after running it on the actual device and writing the result here.

## 1. Confirmed facts (exactly two)

1. **Laptop test passed on 1 Dec 2026 (no errors).**
2. **Phone update done on 1 Dec 2026.**

That is the complete confirmed device-testing evidence. Source:
`PETER_50_MASTER_AUDIT.md` §8 (Phase 0 audit, 1 Dec 2026).

## 2. Checklists (unfilled — the work to do)

The checklists below exist and are the procedure for real-device
testing. They are **not filled with results** — ticking a box requires
running that item on the actual device.

- **Windows laptop:** `docs/windows-test-checklist.md` — "CHECKLIST
  ONLY — nothing here has been verified on Windows." Covers fresh
  clone on Windows 10 (21H2+) and Windows 11 (23H2+), Python 3.11 /
  3.12 install, `pip install -r requirements.txt`, the one-click
  installer (`python installer\windows\build_installer.py` then the
  produced `Peter-Setup-4.0.0.exe` on a clean machine), first run
  (`python main.py setup`, `--text`, voice mode), wake word, agent
  loop, desktop control, dashboard on 127.0.0.1:8765, backup/restore,
  crash recovery (`run-supervised`), voice accuracy, TTS latency,
  barge-in, Bhojpuri fallback.
- **Android phone:** `docs/android/phone-test-final.md` — "CHECKLIST
  ONLY — nothing here has been verified on a real phone. The APK has
  never been installed or run on a real device." Supersedes
  `docs/android/phone-test-phase5.md` and `docs/phone-test-v1.md`.
  Covers APK install & run (Android 11+), Accessibility grants,
  pairing / sync / control, battery & background reliability, and all
  phone features that need the device.
- **Hotword retraining:** `docs/hotword-retrain-checklist.md` —
  recordings from 20+ speakers are still needed (user recruits);
  current model is TTS-trained and false-triggers on "peter pan".

Related records: `docs/android/failure-report-2026-12-01.md` and
`docs/android/failure-report.md` (failure reports — read them before
testing, do not treat them as test results).

## 3. Unknown / not yet recorded

Do not claim any of the following until it is measured on a real
device and written down here with the date:

- **Device models** — no laptop model and no phone model is recorded.
- **OS versions** — no Windows version/build and no Android version
  is recorded for either confirmed fact.
- **Test cases run** — for the 1 Dec 2026 laptop test, which cases ran
  is not recorded; for the 1 Dec 2026 phone update, what was updated
  and what was checked afterwards is not recorded.
- **Results detail** — beyond "passed (no errors)" for the laptop
  test, no per-case results, timings or logs are recorded.
- **Voice accuracy** on real speech (quiet room / noisy room) —
  unmeasured.
- **Voice response latency** (first audio <1 s; P95 <2 s; STT /
  inference / TTS split) — unmeasured on a real device. Text-mode
  latency only: median 1.8 ms, p95 5,697.1 ms (LLM path) — see
  `PETER_50_TEST_REPORT.md` §2.
- **Crash-free rate** — unmeasured (99%+ target, Phase 1 item 1.10).
- **Battery drain, memory usage, CPU, long-duration stability
  (24–72 h)** — unmeasured; the VM has no battery sensor.
- **APK install/run on a real phone** — never done (Gradle build not
  available in this VM; APK never built here, never installed on a
  real phone).
- **Offline functionality with internet disconnected** — not tested on
  a device.
- **Accessibility actions on real apps** (WhatsApp, Maps, YouTube) —
  loopback/VM only.
- **Any comparison with other assistants on equivalent tasks** — not
  measured.

## 4. What the VM numbers are — and are not

The numbers in `PETER_50_TEST_REPORT.md` (Phase 6 verification,
2 Dec 2026: 3,723 passed, 2 pre-existing environment failures,
12 skipped; benchmark original 205 now 205/205, 1.00; expanded
tuning 694/853, 81.4%) are **VM numbers**: text-mode, shared CPU, no microphone, no
phone, no battery. They measure routing, local skills, the on-device
LLM path and the test suite. They say nothing about voice accuracy,
phone latency, battery, crash-free rate or real-device behaviour, and
must never be presented as device-test results.

## 5. How to record a new result

When a test is run on a real device, add a dated entry under §1 in
this file with: date, device model, OS version, which checklist items
ran, per-item result, and where the logs live. Update the matching
checklist boxes at the same time. If a result contradicts a claim
elsewhere in the docs, say so here and flag it — do not silently
overwrite the checklist.

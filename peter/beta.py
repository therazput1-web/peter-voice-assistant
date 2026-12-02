"""Beta feedback + public failure tracker (Phase 8, 1F.3 / 1F.4, G19).

Two store-backed tables (schema v4, ``peter.store``):

* ``beta_feedback`` — what real beta users report. Categories are
  ``bug`` / ``feature`` / ``praise`` / ``other``; status moves
  ``new`` -> ``triaged`` -> ``fixed`` / ``wontfix``. There are no
  fake users and no invented feedback: rows only exist when a real
  person submitted them (CLI ``beta submit``, voice, or the token-gated
  dashboard endpoint ``POST /beta/feedback``). An empty store is an
  honest empty store — "no feedback yet", not zero users.
* ``failures`` — the public failure tracker. Every row is a REAL
  failure already recorded in the tracker / roadmap / phase reports.
  :func:`seed_failures` inserts exactly that recorded list (and
  nothing else); it is idempotent — re-running it never duplicates a
  row and never invents a new one. A failure is never added from a
  guess, a hunch, or a test that merely skipped.

Beta users themselves are still blocked on recruitment (B6): 50–100
real users is the user's job. What Phase 8 ships is the scaffolding
plus the process (``docs/beta-process.md``).
"""

from __future__ import annotations

import sqlite3
import time

#: Allowed feedback categories.
CATEGORIES = ("bug", "feature", "praise", "other")

#: Allowed feedback statuses.
STATUSES = ("new", "triaged", "fixed", "wontfix")

#: Failures already recorded in the tracker / roadmap / phase reports.
#: Each entry names its source so a reader can verify it. Add a row
#: here ONLY when a real failure has been recorded somewhere — never
#: invent one.
KNOWN_FAILURES: tuple[dict, ...] = (
    {
        "title": "Live-network speed test is flaky",
        "area": "tests",
        "first_seen": "2026-11-30",
        "source": "docs/v40-tracker.md M3/M6/M8 (Phase 1–6 reports)",
        "detail": "The test that hits the live network fails "
                  "intermittently and passes on re-run. It is a "
                  "flaky test, not a product failure — but it is "
                  "recorded here because it fails in CI-like runs.",
    },
    {
        "title": "Playwright Chromium binary download fails in this VM",
        "area": "computer-automation",
        "first_seen": "2026-12-01",
        "source": "docs/v40-tracker.md M5 (Phase 3); 3B.8",
        "detail": "Chromium download failed twice (Playwright "
                  "1.65.2, Chrome for Testing 159.0.8154.6, "
                  "'Download failure, code=1'). The 4 Playwright "
                  "tests skip until the binary lands on a real "
                  "machine; the driver code itself is unit-tested.",
    },
    {
        "title": "MiniLM tokenizer snapshot download fails (CAS error)",
        "area": "memory",
        "first_seen": "2026-11-30",
        "source": "docs/v40-tracker.md 1B.3 (Phase 2)",
        "detail": "MiniLM-L6-v2 weights downloaded but the tokenizer "
                  "files never landed — snapshot download failed with "
                  "a CAS error. Embeddings fall back to the llama-cpp "
                  "Qwen path; retry needs the user's decision.",
    },
    {
        "title": "Gradle wrapper download fails; installed Gradle daemon IPC fails",
        "area": "android-build",
        "first_seen": "2026-12-01",
        "source": "docs/v40-tracker.md M7 (Phase 5); 1D.4",
        "detail": "Gradle wrapper download fails with SSLException "
                  "in this VM; installed Gradle 8.5 fails on daemon "
                  "IPC. `./gradlew :app:testDebugUnitTest` needs a "
                  "dev machine. Kotlin is verified via kotlinc + "
                  "JUnit instead.",
    },
    {
        "title": "JVM loopback TCP blocked by the VM sandbox",
        "area": "android-tests",
        "first_seen": "2026-12-01",
        "source": "docs/v40-tracker.md M7 (Phase 5); 3H.64",
        "detail": "PeterClientStatusTest skips itself in this VM — "
                  "JVM loopback TCP is blocked by the sandbox. The "
                  "test runs on a real machine.",
    },
    {
        "title": "Shipped wake-word model fails the ship bars",
        "area": "voice",
        "first_seen": "2026-12-01",
        "source": "docs/v40-tracker.md 1C.1 (Phase 4)",
        "detail": "Measured TPR 1.00 / FAR 0.38 / 'peter pan' 0.83 "
                  "against bars TPR >= 0.90 / FAR <= 0.05 / "
                  "'peter pan' < 0.50. The model does NOT ship; "
                  "retrain needs the user's voice recordings (B3).",
    },
    {
        "title": "Voice latency budgets missed on this VM",
        "area": "voice",
        "first_seen": "2026-12-01",
        "source": "docs/v40-tracker.md 1C.3 / 2E.28 (Phase 4)",
        "detail": "Piper first audio 533-783 ms warm (budget 300 "
                  "ms); response start 2,641/4,094 ms (budget "
                  "1,000 ms). The budgets are implemented and "
                  "measured — they are missed on this VM and must "
                  "be re-measured on a phone.",
    },
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# --- Beta feedback -----------------------------------------------------


def submit_feedback(store, text: str, category: str = "other",
                    contact: str = "") -> dict:
    """Store one feedback row. Raises ValueError on empty text or a
    bad category — an empty row is not feedback."""
    text = (text or "").strip()
    if not text:
        raise ValueError("feedback text must not be empty")
    if category not in CATEGORIES:
        raise ValueError(
            f"unknown feedback category {category!r} "
            f"(allowed: {', '.join(CATEGORIES)})")
    created = _now()
    cursor = store.conn.execute(
        "INSERT INTO beta_feedback (category, text, contact, status, "
        "created_at) VALUES (?, ?, ?, 'new', ?)",
        (category, text, (contact or "").strip(), created))
    store.conn.commit()
    return {"id": cursor.lastrowid, "category": category, "text": text,
            "contact": (contact or "").strip(), "status": "new",
            "created_at": created}


def list_feedback(store, category: str | None = None,
                  status: str | None = None) -> list[dict]:
    """Feedback rows, newest first. No rows is an honest empty list."""
    query = ("SELECT id, category, text, contact, status, created_at "
             "FROM beta_feedback")
    clauses, params = [], []
    if category is not None:
        clauses.append("category = ?")
        params.append(category)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id DESC"
    return [dict(row) for row in store.conn.execute(query, params)]


def set_feedback_status(store, feedback_id: int, status: str) -> bool:
    """Move one feedback row to a new status. False when unknown."""
    if status not in STATUSES:
        raise ValueError(
            f"unknown feedback status {status!r} "
            f"(allowed: {', '.join(STATUSES)})")
    cursor = store.conn.execute(
        "UPDATE beta_feedback SET status = ? WHERE id = ?",
        (status, feedback_id))
    store.conn.commit()
    return cursor.rowcount > 0


def feedback_summary(store) -> dict:
    """Counts by category and status; ``total`` 0 means no feedback
    has arrived yet — reported as such, never padded."""
    rows = list_feedback(store)
    by_category = {name: 0 for name in CATEGORIES}
    by_status = {name: 0 for name in STATUSES}
    for row in rows:
        by_category[row["category"]] = by_category.get(row["category"], 0) + 1
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
    return {"total": len(rows), "by_category": by_category,
            "by_status": by_status}


# --- Failure tracker ---------------------------------------------------


def seed_failures(store) -> dict:
    """Insert the recorded failures (see :data:`KNOWN_FAILURES`).

    Idempotent: a title already present is left alone. Returns
    ``{"inserted": n, "already_present": m}``. Nothing is ever
    invented here — the list is the recorded list, nothing more.
    """
    inserted = 0
    already = 0
    for failure in KNOWN_FAILURES:
        cursor = store.conn.execute(
            "INSERT OR IGNORE INTO failures (title, area, first_seen, "
            "source, status, detail, created_at) "
            "VALUES (?, ?, ?, ?, 'open', ?, ?)",
            (failure["title"], failure["area"], failure["first_seen"],
             failure["source"], failure["detail"], _now()))
        store.conn.commit()
        if cursor.rowcount:
            inserted += 1
        else:
            already += 1
    return {"inserted": inserted, "already_present": already}


def record_failure(store, title: str, area: str = "", detail: str = "",
                   source: str = "", first_seen: str = "") -> dict:
    """Record one real failure. Raises ValueError on an empty title.
    A duplicate title is refused — the existing row is the record."""
    title = (title or "").strip()
    if not title:
        raise ValueError("failure title must not be empty")
    try:
        cursor = store.conn.execute(
            "INSERT INTO failures (title, area, first_seen, source, "
            "status, detail, created_at) VALUES (?, ?, ?, ?, 'open', ?, ?)",
            (title, area, first_seen or _now()[:10], source, detail, _now()))
        store.conn.commit()
    except sqlite3.IntegrityError:
        raise ValueError(f"failure already recorded: {title!r}")
    if not cursor.rowcount:
        raise ValueError(f"failure already recorded: {title!r}")
    return {"id": cursor.lastrowid, "title": title, "area": area,
            "status": "open", "detail": detail}


def list_failures(store, status: str | None = None) -> list[dict]:
    """Failure rows, oldest first (first-seen order)."""
    query = ("SELECT id, title, area, first_seen, source, status, "
             "detail, created_at FROM failures")
    params: list = []
    if status is not None:
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY id ASC"
    return [dict(row) for row in store.conn.execute(query, params)]


def set_failure_status(store, failure_id: int, status: str) -> bool:
    """Close / reopen a failure. ``status`` is ``open`` or ``fixed``."""
    if status not in ("open", "fixed"):
        raise ValueError("failure status must be 'open' or 'fixed'")
    cursor = store.conn.execute(
        "UPDATE failures SET status = ? WHERE id = ?",
        (status, failure_id))
    store.conn.commit()
    return cursor.rowcount > 0


def failure_summary(store) -> dict:
    """Counts: total, open, fixed. Zero open failures is a claim the
    tracker must earn — it only happens when every row is fixed."""
    rows = list_failures(store)
    return {"total": len(rows),
            "open": sum(1 for r in rows if r["status"] == "open"),
            "fixed": sum(1 for r in rows if r["status"] == "fixed")}


# --- Android failure report (P1 item 20) -------------------------------


def _is_real_device_failure(row: dict) -> bool:
    """True when a failure row says it came from a real device.

    The tracker has no device-origin column, so the marker is the
    row's own ``source`` / ``detail`` naming the real-device run
    (e.g. "real device", "phone-test"). A failure recorded from a
    real device MUST name that run in its source — that is what
    ``docs/beta-process.md`` already requires of every row. The
    seeded rows name tracker/roadmap sections only, so they never
    count here: a VM failure is a real failure, but it is not a
    real-device failure.

    A NEGATED mention does not count: a row that says the failure
    was "not a real device" failure (e.g. a VM run) must never
    inflate the real-device count.
    """
    text = f"{row.get('source', '')} {row.get('detail', '')}".lower()
    negated = (
        "not a real device",
        "no real device",
        "not from a real device",
        "never on a real device",
        "not a phone-test",
        "no phone-test",
    )
    if any(phrase in text for phrase in negated):
        return False
    return "real device" in text or "phone-test" in text


def real_device_failure_count(store) -> int:
    """How many tracker rows came from a real device. Zero today:
    the APK has never run on one (P1 item 19 never happened)."""
    return sum(1 for row in list_failures(store)
               if _is_real_device_failure(row))


def render_failure_report(store, generated_on: str | None = None,
                          device: str = "", apk_version: str = "",
                          android_version: str = "",
                          network: str = "") -> str:
    """Render the Android failure report from the failure tracker.

    The report follows ``docs/android/failure-report.md``. Every row
    comes from :func:`list_failures` — an empty tracker renders an
    honest "0 failures", never an invented row. Severity and repro
    steps are NOT stored in the tracker, so they render as
    "not recorded" rather than guessed. Optional ``device`` /
    ``apk_version`` / ``android_version`` / ``network`` describe the
    build under test when one exists; left blank they render as
    "not recorded", because no real device has run the APK yet.
    """
    date = generated_on or time.strftime("%Y-%m-%d")
    summary = failure_summary(store)
    rows = list_failures(store)
    real_device = real_device_failure_count(store)
    not_recorded_device = "not recorded — no real device has run the APK yet"
    lines = [f"# Android Failure Report — {date}",
             "",
             "Rendered from the beta failure tracker "
             "(`peter/beta.py`, table `failures`). Every row below is a "
             "real recorded failure; nothing here is invented, estimated, "
             "or filled in from a guess.",
             "",
             "## 1. Device / build under test",
             "",
             f"- Device: {device or not_recorded_device}",
             f"- Android version: {android_version or 'not recorded'}",
             f"- APK version / build: {apk_version or 'not recorded'}",
             f"- Network: {network or 'not recorded'}",
             "",
             "## 2. Failure summary",
             "",
             f"{summary['total']} failures recorded in the tracker "
             f"({summary['open']} open, {summary['fixed']} fixed)."]
    if not rows:
        lines.append("")
        lines.append("No failures recorded.")
    else:
        lines.append("")
        lines.append("| ID | Title | Area | Severity | Status | "
                     "First seen | Repro steps |")
        lines.append("|---:|---|---|---|---|---|---|")
        for row in rows:
            lines.append(
                f"| {row['id']} | {row['title']} | {row['area']} | "
                f"not recorded | {row['status']} | {row['first_seen']} | "
                f"not recorded |")
        lines.append("")
        lines.append("Severity and repro steps are not stored in the "
                     "failure tracker, so they render as \"not recorded\" "
                     "— never guessed. Detail and source for each row "
                     "follow in section 4.")
    lines.append("")
    lines.append("## 3. Environment")
    lines.append("")
    lines.append(f"- Android version: {android_version or 'not recorded'}")
    lines.append(f"- APK version / build: {apk_version or 'not recorded'}")
    lines.append(f"- Network: {network or 'not recorded'}")
    lines.append("- Test run: no real-device test run has happened yet "
                 "(see section 6).")
    lines.append("")
    lines.append("## 4. Logs / evidence")
    lines.append("")
    if not rows:
        lines.append("No failures recorded, so there are no logs or "
                     "evidence pointers to list.")
        lines.append("")
    else:
        for row in rows:
            lines.append(f"### Failure #{row['id']}: {row['title']}")
            lines.append("")
            lines.append(f"- Area: {row['area']}")
            lines.append(f"- Status: {row['status']}")
            lines.append(f"- First seen: {row['first_seen']}")
            lines.append(f"- Source: {row['source'] or 'not recorded'}")
            lines.append(f"- Detail: {row['detail'] or 'not recorded'}")
            lines.append("- Device log: not attached — attach the "
                         "logcat / screenshot named in the source "
                         "when the failure is recorded from a device.")
            lines.append("")
    lines.append("## 5. Triage notes")
    lines.append("")
    if not rows:
        lines.append("Nothing to triage — the tracker is empty.")
    else:
        lines.append(f"{summary['open']} failure(s) open, "
                     f"{summary['fixed']} fixed. Triage each open row "
                     "with `main.py failures fix <id>` once a fix lands "
                     "with a regression test (see `docs/beta-process.md`).")
    lines.append("")
    lines.append("## 6. Real-device failures recorded: "
                 f"{real_device}")
    lines.append("")
    if real_device == 0:
        lines.append("**Zero real-device failures have ever been recorded.**")
        lines.append("")
        if summary["total"] == 0:
            lines.append("The tracker is empty, so there is nothing to "
                         "attribute to the VM or to a phone: no failure "
                         "has been recorded anywhere yet. The APK has "
                         "never been installed or run on a real device "
                         "(P1 item 19 never happened), so no failure "
                         "could have been observed on one. This section "
                         "only stops reading 0 when a failure row names "
                         "a real-device run in its source.")
        else:
            lines.append("That zero is honest, not a clean bill of health: "
                         "the APK has never been installed or run on a real "
                         "device (P1 item 19 never happened), so no failure "
                         "could have been observed on one. The "
                         f"{summary['total']} failure(s) in the tracker above "
                         "were recorded in the VM / from project documents, "
                         "not from a phone. This section only stops reading "
                         "0 when a failure row names a real-device run in "
                         "its source.")
    else:
        lines.append(f"{real_device} failure(s) in the tracker came from "
                     "a real device. See the rows in section 2 whose "
                     "source names the device run.")
    return "\n".join(lines) + "\n"

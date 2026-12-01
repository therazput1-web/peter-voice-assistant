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

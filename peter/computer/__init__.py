"""Computer automation package (PETER 4.0, Phase 3, items 3B.6-3B.12).

Groundwork only: the interfaces and the sandboxed pieces are real and
tested here; anything that needs a real desktop, a real browser, or a
real GUI is an interface plus a mock, and says so honestly. Nothing in
this package claims a desktop action worked when it did not run.

Modules:

- :mod:`peter.computer.desktop` — window listing/focus and
  keyboard/mouse actions through guarded, optional platform backends.
- :mod:`peter.computer.browser` — driver-agnostic browser automation
  (open URL, find element, click, fill, read text) with a mock driver
  for tests and a real headless Playwright/Chromium driver.
- :mod:`peter.computer.files` — file intelligence scoped to the
  user's files dir (search, index, summarise, duplicate detection,
  persistent ranked index).
- :mod:`peter.computer.coding` — coding-agent scaffolding: generate
  a file (or a whole project) from a spec, patch-style edits, run a
  test command and report pass/fail, and hooks onto the existing
  HTML/PDF generation in :mod:`peter.coding`.
- :mod:`peter.computer.vision` — visual understanding: screenshot
  → described state → proposed actions, with stated limits.
- :mod:`peter.computer.verify` — self-verification: prove a
  computer action actually changed state before claiming success.
- :mod:`peter.computer.automation` — task automation builder:
  record a multi-step task, save it, replay it with per-step
  confirmation for write steps and idempotent replays.

Multi-user note: no personal data is hardcoded anywhere here. The
fictional sample user used in examples and tests is "Alex".
"""

from __future__ import annotations

__all__ = ["automation", "browser", "coding", "desktop", "files",
           "verify", "vision"]

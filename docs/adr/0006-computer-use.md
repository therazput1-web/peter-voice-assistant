# ADR 0006: Computer use goes through the same tool/sandbox layer

- Status: Accepted (Phase 3, Computer Automation)
- Date: 2026-12-01

## Context

Phase 3 added desktop control, browser automation, file
intelligence, a coding agent and task automation (`peter/computer/`:
`desktop.py`, `browser.py`, `files.py`, `coding.py`,
`automation.py`, `vision.py`, `verify.py`). These are the most
powerful tools Peter has — they move the mouse, type, click and
run shell commands — so the question was whether they get their
own privileged path or live under the same rules as everything
else.

## Decision

- No privileged path. Computer tools are ordinary tools in the
  registry: they are routed, sandboxed (`peter/sandbox.py`
  filesystem/network/shell permissions per tool), PIN-gated where
  sensitive, and audited exactly like the rest. The `execute`
  permission is distinct from `write` and enforced at all three
  enforcement points.
- The browser driver is real but optional: `PlaywrightDriver` is
  a real headless Chromium driver, and Playwright is an optional
  dependency — without it, browser automation degrades honestly
  instead of pretending to work.
- Self-verification (`peter/computer/verify.py`): an automation
  run checks its own result (files, screen state) and reports
  what it observed. A run that cannot verify says so; it never
  reports success on an unchecked claim. This is the same rule as
  the rest of the project (no untested claims), applied to the
  agent's own work.

## Consequences

- A computer-use failure is a tool failure with the usual
  contract (typed error, audit row, user-visible message), not a
  separate crash path.
- Screen understanding reads OCR text + the node tree through the
  existing text brain; there is no on-device VLM, and the brain
  reads text, NOT image pixels. That limit is documented where
  the feature is described.

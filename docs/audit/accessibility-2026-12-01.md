# Accessibility and Usability Audit — Peter 4.1 (P9, item 190)

**Date:** 1 December 2026
**Auditor:** P9 worker (rollback + accessibility slice) — automated checks and
code inspection only. **No real users, screen-reader users, or test
participants were involved; none are claimed.**
**Scope:** the actual product as it exists in this repo on 1 Dec 2026:

- the command-line / text interface (`main.py`, `peter/update.py`,
  `peter/assistant.py`, `peter/hinglish.py`)
- the local web dashboard HTML (`peter/dashboard.py` — `render_dashboard`
  and `WORKFLOWS_PAGE`; the file is owned by another P9 worker, so
  findings there are reported here, not fixed here)
- the Tkinter HUD (`peter/hud.py`, read-only inspection)

**This is NOT the Android Accessibility Service app-control feature.**
That feature (using Android's Accessibility Service to control other
apps) exists and is tested; this audit is about Peter's own
usability and accessibility, which is a different thing.

## What this audit does NOT claim

- **No WCAG conformance level (A / AA / AAA) is claimed.** Contrast
  ratios below were computed from the actual CSS values with the
  standard WCAG relative-luminance formula, and those two numbers
  are the only conformance-style measurements in this document.
- **No browser testing was done.** Keyboard navigation and focus
  behaviour of the dashboard were assessed from the HTML/CSS source
  and from the rendered HTML string, not by driving a browser. A
  live-server probe in this VM failed to return a response
  (`RemoteDisconnected` / timeout on `serve_in_background`), so
  dashboard behaviour over HTTP was **not** verified live; the
  rendered HTML was checked directly via `render_dashboard()`
  instead. That gap is recorded as finding A-21.
- **No screen-reader test was done.** No NVDA / TalkBack / VoiceOver
  run exists for Peter.
- **No user testing was done.** No participants were recruited and
  no usability sessions happened.

## Method

Each checklist item was checked against the real code or real output
and given a verdict of PASS / PARTIAL / FAIL with the evidence
(file:line or observed behaviour). Contrast ratios were computed, not
estimated. Commands actually run during the audit:

- `python main.py --help` (observed full output, exit 0)
- `python main.py frobnicate` (observed argparse error listing choices)
- `python main.py memory` (observed usage line)
- `python -m peter.update frobnicate` (observed usage lines)
- `render_dashboard({...})` and `WORKFLOWS_PAGE` inspected as rendered
  strings (bytes, presence/absence of `lang`, `<th>`, `<label>`,
  `:focus`, `viewport`, `<caption>`, `scope`, `aria-*`)

## Results summary

| Verdict | Count |
|---|---|
| PASS | 13 |
| PARTIAL | 5 |
| FAIL | 5 |
| **Total** | **23** |

## Checklist

### A. CLI / text interface

| # | Item | Verdict | Evidence |
|---|---|---|---|
| A-01 | Keyboard-only operation: the whole assistant is usable without a mouse | PASS | `--text` mode types every command (`main.py:27-31`); all 30+ subcommands are text commands. No mouse-only step exists in the CLI path. |
| A-02 | `--help` lists every flag and subcommand readably | PASS | Observed `python main.py --help`: full usage line plus one help line per flag, exit 0. |
| A-03 | Unknown command produces an error that names the valid choices | PASS | Observed: `peter: error: argument command: invalid choice: 'frobnicate' (choose from 'sync', 'setup', …)` — the full choice list is printed. |
| A-04 | Missing arguments print a usage line instead of a traceback | PASS | Observed: `python main.py memory` → `Usage: python main.py memory list \| export [file] \| …`; `python -m peter.update frobnicate` → usage lines. Same pattern in `main.py:1497` (`sync`) and the `backup` branch. |
| A-05 | Error text says what to do next, not just what went wrong | PARTIAL | Usage lines state the correct syntax (A-04), and the new rollback CLI requires the literal word `confirm` and prints the exact retry command (`peter/update.py`, `rollback` branch). But exit-code consistency across handlers was not verified for every subcommand (e.g. the `memory` usage print's exit code was not established in this audit), and some errors are still bare argparse text. |
| A-06 | Hindi / Bhojpuri language option; Roman-Hindi commands understood | PASS | `--lang {hi,en,bho}` (`main.py:96-101`); `config.language` accepts `hi-IN` / `bho-IN` (`peter/assistant.py:147`); Roman-Hindi words ("samay", "mausam", "kholo") are normalised before routing (`peter/assistant.py:1288-1296`, `peter/hinglish.py`). |
| A-07 | Interface chrome (help text, prompts, dashboard language) follows the chosen language | PARTIAL | Help text, prompts and usage lines are English-only; the dashboard hardcodes `<html lang="en">` even when the profile language is `hi-IN` (`peter/dashboard.py:202`, verified in rendered output with `language: 'hi-IN'` in the data). Hindi replies exist, but the chrome around them does not switch. |
| A-08 | No time limits, flashing, or auto-advancing content in text output | PASS | CLI output is static printed text; no auto-advance, no blinking, no timed dismissal in `main.py` / `peter/update.py`. |
| A-09 | No information conveyed by colour alone | PASS | No ANSI escape sequences and no colour library (`colorama`/`rich`/`termcolor`) in `main.py`, `peter/update.py`, `peter/dashboard.py`, `peter/hud.py`, `peter/assistant.py` (grep, 1 Dec 2026). Output is plain text. |
| A-10 | Destructive CLI actions require confirmation and say what they will do | PASS | New in this slice: `update rollback` requires the literal word `confirm` and prints what it replaces first (`peter/update.py`); `backup restore` already required `confirm` (`main.py:612-619`). The rollback CLI also prints what it does *not* do (it does not delete files an update added). |

### B. Dashboard HTML (local web dashboard)

| # | Item | Verdict | Evidence |
|---|---|---|---|
| A-11 | `lang` attribute present on pages | PASS | Both pages render `<html lang="en">` (`peter/dashboard.py:202`, `:385`; verified in rendered output). Caveat is A-07: the value never follows the profile language. |
| A-12 | Each page has a `<title>` | PASS | `Peter — dashboard` (`peter/dashboard.py:203`), `Peter — workflows` (`:386`). |
| A-13 | Heading structure: one `h1`, sections under `h2` | PASS | Rendered main page: 1 `<h1>`, 6 `<h2>` (Reminders / Expenses / Deadlines / Memories / Privacy / Recent commands). |
| A-14 | Data tables use `<th>` header cells | PASS | Every table on the main page renders `<th>` headers (`render_dashboard`, verified in output). |
| A-15 | Table headers have `<caption>` / `scope` so a screen reader can announce them | FAIL — low | No `<caption>` and no `scope=` attribute in either page (verified in rendered output). The `<h2>` above each table partly mitigates this, but the tables themselves are unlabelled. |
| A-16 | Text contrast meets WCAG AA for normal text (4.5:1) — **measured** | PASS | Computed with the WCAG relative-luminance formula from the actual CSS (`peter/dashboard.py:205-207`): body text (browser default black) on white = **21.0:1**; `.muted` `#666` on white = **5.74:1** — both above 4.5:1. (This is a measurement of two colour pairs only, not a conformance claim for the product.) |
| A-17 | Every form control has a programmatically associated label | FAIL — medium | The workflows page token field is `<input type="password" id="token" size="40" placeholder="paste the dashboard token">` (`peter/dashboard.py:397-398`) with **no** `<label>`; the text "Dashboard token:" is a plain `<p>`, not associated. There is no `<label>` anywhere in either page (verified in rendered output). A screen reader announces this field only by its placeholder, which disappears once text is typed. |
| A-18 | Visible keyboard-focus indicator | FAIL — medium | No `:focus` (or `outline`) rule in either page's CSS (verified in rendered output and by grep of `peter/dashboard.py`). Keyboard users get only the browser's default outline, which Peter never confirms survives — and it was not tested in a real browser (see A-21). |
| A-19 | All controls keyboard-operable | PARTIAL | All interactive elements are native `<button>`, `<a>`, `<input>` (keyboard-focusable by construction); the dynamically created "Run" buttons are real `<button>` elements (`WORKFLOWS_PAGE` JS). But no keyboard walk-through was done in a real browser, and the workflows page is JavaScript-only (no non-JS fallback for listing/running workflows). |
| A-20 | Viewport meta / usable on a small (phone) screen | FAIL — low | Neither dashboard page has a `<meta name="viewport">` (verified in rendered output). The pattern exists elsewhere in the repo — `website/index.html:5` has one — but the dashboard does not. Tables are `width:100%` inside a 720px container, so on a phone they squeeze and long memory text can overflow. |
| A-21 | Dashboard behaviour verified over live HTTP | PARTIAL | The rendered HTML was verified directly (`render_dashboard`, `WORKFLOWS_PAGE`), but a live-server probe in this VM failed (`serve_in_background` then `urlopen` → `RemoteDisconnected` / timeout). HTTP status codes, the token-gated JSON pages, and real-browser rendering were **not** verified live. The JSON error strings in code are human-readable (e.g. `401 "unauthorised — X-Peter-Token header missing or wrong"`, `peter/dashboard.py:808-814`), which is why this is PARTIAL rather than FAIL — but the live behaviour is unproven. |

### C. HUD (Tkinter desktop window)

| # | Item | Verdict | Evidence |
|---|---|---|---|
| A-22 | HUD controls keyboard-operable | PARTIAL | Buttons are native `tk.Button` ("Time", "Joke", "Stop Peter", `peter/hud.py:62-70`) — focusable and activatable with Space/Enter by construction. No mnemonics or accelerators. The HUD was **not run** in this audit (it needs a display); live keyboard behaviour is unverified. |
| A-23 | Screen-reader / real-user usability testing exists | FAIL — process gap | No screen-reader run and no user testing exist for Peter (zero hits for an audit before this document). No participants were recruited for this audit and none are claimed. This is a gap in evidence, not a product defect — but it means findings A-18/A-19/A-22 rest on code inspection, not on observed assistive-technology use. |

## Fixes made in this slice

Cheap, real fixes inside the files this slice owns (`peter/update.py`,
`main.py` rollback subcommand only):

- **A-10 (new):** the rollback CLI refuses to run without the literal
  word `confirm`, prints what it will replace before doing it, and
  prints what it will *not* do (it does not delete files an update
  added). Verified by `tests/test_p9_rollback.py`
  (`test_cli_snapshot_list_verify_rollback_roundtrip`,
  `test_cli_rollback_newest_when_no_name`).
- **A-05 (partial fix):** the new `update` subcommands print a usage
  line for unknown actions and a specific retry command when
  `confirm` is missing, instead of a bare error.

No dashboard fixes were made here: `peter/dashboard.py` is owned by
another P9 worker. Findings A-15, A-17, A-18 and A-20 are filed
below for that owner.

## Open findings (for the dashboard owner / next pass)

| # | Severity | Finding | Suggested fix (not yet done) |
|---|---|---|---|
| A-17 | Medium | Workflows-page token `<input>` has no `<label>` | Add `<label for="token">Dashboard token</label>` in `WORKFLOWS_PAGE` (`peter/dashboard.py:397`). One line. |
| A-18 | Medium | No visible `:focus` style on either dashboard page | Add a `:focus-visible { outline: 2px solid … }` rule to both pages' `<style>` blocks. |
| A-15 | Low | Tables have no `<caption>` / `scope` | Add `<caption>` or `scope="col"` to the `<th>` cells in `render_dashboard`. |
| A-20 | Low | No viewport meta on dashboard pages | Add `<meta name="viewport" content="width=device-width, initial-scale=1">` (same line `website/index.html:5` already uses). |
| A-07 | Low | Dashboard `lang` never follows the profile language | Render `lang="hi"` when the profile language is Hindi (data already carries `language`). |
| A-21 | Process | Live HTTP + real-browser check never done | Run the dashboard in a real browser, walk it keyboard-only, and re-check A-18/A-19 live. |
| A-23 | Process | No screen-reader or user testing | Recruit real testers (including a screen-reader user) before claiming anything beyond this document. |
| — | — | No skip link / landmarks (`<main>`, `<nav>`) on dashboard pages | Add a skip link and landmarks when the pages are next touched. Low priority on two short pages, recorded for completeness. |

## Re-check

Re-run the contrast computation and the rendered-HTML checks after
any dashboard change:

```python
from peter.dashboard import render_dashboard, WORKFLOWS_PAGE
html = render_dashboard({...})  # real data dict
assert 'lang="en"' in html and '<th>' in html
assert '<label' in WORKFLOWS_PAGE  # after the A-17 fix
assert ':focus' in html and 'viewport' in html  # after A-18 / A-20
```

Related tracker item: PETER 4.1 P9 item 190. The Android
Accessibility Service app-control feature is out of scope here
(see header).

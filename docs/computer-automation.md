# Computer Automation — Phase 3 (items 3B.6–3B.12)

Phase 3 wires the prep interfaces into the agent loop as real
tools (`peter/tools/`, 43 → 50 tools) and adds the pieces the prep
stream left open: a real Playwright driver, visual understanding,
self-verification, a task automation builder, a persistent ranked
file index, and multi-file/patch coding. Nothing here claims a
desktop action, a browser run, or a GUI interaction worked when it
did not run. Anything that needs a real desktop or a real browser
is marked **untested-here** below.

Package: `peter/computer/` — new files only; no existing file was
edited for this stream.

## Modules

### `peter/computer/desktop.py` — desktop control (3B.6)

Window listing/focus and keyboard/mouse actions through guarded,
optional platform backends (`pyautogui` for keyboard/mouse,
`pygetwindow` for windows). Both are imported lazily, inside the
function that needs them, and a backend that fails to import is
treated as absent.

- `desktop_status()` — always succeeds; reports `available`,
  platform, whether a display exists, which backends were found, and
  the reasons when unavailable.
- `list_windows()`, `focus_window(title)` — substring match on title,
  case-insensitive; no match is `ok: False`, not a crash.
- `type_text(text)`, `press_key(key)`, `click(x, y)`, `move_mouse(x, y)`,
  `screenshot(path=None)` — coordinates must be non-negative integers;
  bad input is rejected before any backend is touched.
- `close_window(title, confirm=False)` — **destructive, gated**: without
  an explicit `confirm=True` it does nothing and returns an error
  explaining that confirmation is required.
- Phase 3 additions: `launch_app(name)` (executable resolved on
  `PATH`, no shell, detached), `list_processes()` (read-only,
  `psutil`), `kill_process(pid, confirm=False)` — same confirmation
  gate as `close_window`, and it refuses to kill Peter itself.

**Status: interface + guarded backends, untested-here on a real
desktop.** This VM is headless (no `DISPLAY`, neither backend
installed), so every action here returns
`{"ok": False, "available": False, "error": "not available in this
environment: ..."}`. Verified live only through a fake backend
injected in tests (see below). Wired as tools `desktop` (read) and
`desktop_control` (write, confirmation-gated by the agent loop);
the 10 specialised agents gained the tools in their specs
(`system` gets `desktop`/`desktop_control`/`vision`).

### `peter/computer/vision.py` — visual understanding (3B.7)

- `describe_screen(ocr=False)` — screenshot (when a backend
  exists) + open window titles → a plain-text description of the
  visible state. OCR runs only through the existing `peter.ocr`
  (Tesseract, when installed); without it the description falls
  back to window titles and says so.
- `propose_actions(goal, windows)` — safe next steps naming real
  tools (`desktop_control` focus/press, `desktop` list). It never
  proposes closing/killing windows, clicking coordinates, or
  entering credentials — goals asking for those get no proposal
  and an explanation instead.
- Every result carries `limits`: window titles only, secure
  windows (password prompts, banking apps, DRM content) are never
  read, nothing bypasses app protections.

**Status: implemented and tested headless** (honest "no desktop"
results + proposal rules). Reading a real screen needs a real
desktop — see "What honestly needs a real desktop" below.

### `peter/computer/verify.py` — self-verification (3B.12)

- `verify_file_exists` / `verify_file_content` — the generated
  file is really on disk (path from the tool's reply or given
  explicitly) and contains the expected marker.
- `verify_window_state` / `verify_process_state` — a window with a
  title is (or is no longer) listed; a PID is (or is no longer)
  alive. Headless / no backend returns "could not verify", never
  a pass.
- `verify_after(tool, reply, before)` + `computer_verifiers()` —
  the `{tool: verifier}` mapping the agent loop installs by
  default, so a computer step is verified, retried once on
  mismatch, and only then clarified to the user (the Phase 2
  retry/clarify flow, A2.3). A step is never reported done on an
  unverified claim.

**Status: implemented and tested** (real files, fake window
backend, real PIDs). The agent loop's default verifier for
non-computer tools is unchanged.

### `peter/computer/automation.py` — task automation builder (3B.11)

- `record_task(name, steps)` — validates every step (the tool
  must exist in `peter.tools`) and saves the task to
  `~/.peter/automations.json` (env override for tests). A task is
  data (`{"tool", "query"}` pairs), not code.
- `replay_task(name, runner, confirm, run_id)` — runs the steps
  through a caller-supplied runner. Write steps need
  confirmation: `True` (confirm all), a callable (per-step), or
  `None` (skipped and reported, never executed). A replay with a
  `run_id` seen before returns the cached receipt without
  re-running — idempotent replay.
- `list_tasks` / `get_task` / `delete_task`.

**Status: implemented and tested** (injected runner, no real tool
runs in tests). Wired as tool `automation`; the `planning` agent
gained it in its spec.

### `peter/computer/browser.py` — browser automation (3B.7)

Driver-agnostic. `BrowserAutomation` speaks to a `BrowserDriver`
protocol: `open_url`, `find_element`, `click`, `fill`, `read_text`,
`current_url`, `close`. Only `http`/`https` URLs are navigated to
(`file://`, `javascript:` and scheme-less URLs are rejected).

- `MockBrowserDriver` — the in-memory driver: pages are registered
  with `add_page(url, text, elements)`, `#id` selects by element id,
  any other selector matches an element whose text contains it.
  Clicks are recorded, fills set the element value. No network, no
  real browser.
- `PlaywrightDriver` (Phase 3, 3B.8) — a real headless Chromium
  driver behind the same protocol: full CSS/XPath selectors,
  `wait_for_selector` (visible) before click/fill, `read_text`
  from the live page. `create_playwright_driver()` returns it when
  the `playwright` package is installed; the Chromium binary is
  needed on first use (`python -m playwright install chromium`) —
  a missing binary raises `BrowserUnavailableError` with the
  install hint, never a fake page. `create_selenium_driver()` is
  still not wired up and raises the same error.
- The tool (`browser_automation`, `write` + `network`) keeps one
  driver for the whole process (`PETER_BROWSER_DRIVER=mock` forces
  the mock; otherwise Playwright when installed, mock as fallback)
  and "close browser" drops it.

**Status: real driver implemented; headless integration test
against a local page in `tests/test_computer_browser_playwright.py`
(served by `http.server` in the VM, no live sites).** The Chromium
binary download failed twice in this VM (Playwright 1.65.2,
Chrome for Testing 159.0.8154.6, download error code 1 — see
"Known limits" below), so the 4 Playwright tests skip here until
the binary lands; the driver code itself is covered by unit tests
that fail the launch cleanly.

### `peter/computer/files.py` — file intelligence (3B.9–3B.10)

Search, index, summarise and duplicate-detect files under the user's
files dir (`~/peter-files/`, overridable with `PETER_FILES_DIR`).
The path guard is implemented **locally in this module** (it does not
import `peter.sandbox`, so this package stands alone while other
streams edit that module), mirroring the Phase 1 sandbox concept:
every path is symlink-resolved and must stay inside the allowed root;
anything outside is refused (`PermissionError` / `ok: False`), never
silently allowed.

- `FileIntelligence.index_files(extensions=...)` — name, relative
  path, size, mtime, suffix, `is_text`. A missing root is an empty
  index, not an error.
- `search_files(query)` — filename/relative-path match.
- `content_search(needle, max_results=50)` — case-insensitive content
  search over text files only, with matching line numbers. Binary
  files are skipped, never decoded.
- `summarize_file(path)` — size, line/word counts, first 5 lines for
  text files; metadata only for non-text files. Reads are capped at
  1 MiB.
- `find_duplicates()` — groups files with identical content, found by
  size first, then SHA-256 (large unique files are never hashed
  needlessly).
- Phase 3: persistent ranked index — `build_index()` saves
  metadata + term frequencies to `~/.peter/file-index.json`
  (`PETER_FILE_INDEX_PATH` overrides), `load_index()` reports
  fresh/stale (any changed/added/deleted file makes it stale),
  `ranked_content_search(query)` scores by term frequency with a
  filename bonus, rebuilds a stale index first, and only re-reads
  the top matches for line numbers.

**Status: genuinely implemented and tested** (real filesystem, tmp
dirs only). Writes, deletes and execution are out of scope for this
module. Wired as tool `file_intelligence` (read-only).

### `peter/computer/coding.py` — coding-agent scaffolding (3B.8, 3B.11–3B.12)

- `generate_file_from_spec(spec)` — writes one real file into the
  files dir from `{"kind", "name", "title", "content"|"sections"}`.
  Kinds: `python`, `html`, `text`, `markdown`, `json`. File names are
  validated (no traversal, no absolute paths, allow-listed
  extensions); the path goes through the local sandbox guard.
  Generated code is **written, never executed** by this function.
- `run_test_command(program, args)` — runs one allow-listed test
  command with no shell, a 60 s timeout and capped output, and
  reports pass/fail from the exit code. Allowed: `python[3] -m
  pytest [path]`, `python[3] -m unittest [path]`, `python[3]
  --version`, `pytest --version`. A path argument must be inside the
  files dir and must exist. No network, no package installs, no
  arbitrary commands.
- Phase 3: `generate_project_from_spec(spec)` — multi-file specs;
  every name is validated before anything is written, so a bad name
  fails the whole project instead of leaving a half-written one.
  `apply_patch(path, old_text, new_text)` — patch-style edit:
  `old_text` must occur exactly once (zero or 2+ matches are both
  refused), text files only, sandbox-guarded.
- `create_html_page(...)` / `generate_pdf(...)` — **hooks, not
  re-implementations**: they lazily delegate to the existing, tested
  `peter.coding.create_html_page` / `generate_pdf` (real HTML page,
  real stdlib-written PDF). If `peter.coding` cannot be imported the
  hook returns an honest error instead of a fake file.

**Status: genuinely implemented and tested** for generation and the
allow-listed test runner; the HTML/PDF hooks delegate to existing
tested code. Wired as tool `coding_agent` (write, confirmation-
gated); the `coding` agent gained it (and the existing `coding`
tool) in its spec.

## What is tested here

`tests/test_computer_desktop.py`, `tests/test_computer_browser.py`,
`tests/test_computer_files.py`, `tests/test_computer_coding.py`,
`tests/test_computer_vision.py`, `tests/test_computer_verify.py`,
`tests/test_computer_automation.py`,
`tests/test_computer_files_index.py`,
`tests/test_computer_coding_phase3.py`,
`tests/test_computer_desktop_phase3.py`,
`tests/test_computer_browser_playwright.py`,
`tests/tools/test_tools_phase3.py`
(run with `~/workspace/peter-test-venv`, Python 3.12.3):

- Desktop: headless behaviour (clean "not available" results, never a
  crash), input validation before any backend, `close_window` refusing
  without `confirm=True`, and the happy path through fake
  `pyautogui`/`pygetwindow` modules injected into `sys.modules`.
  Phase 3: `launch_app` (real `true` binary), `list_processes`
  (includes this process), `kill_process` (confirm gate, real
  spawned process, self-kill refused).
- Browser: URL validation, open/find/click/fill/read round-trip on the
  mock driver, errors before any page is open and after close, and
  the real-driver factories. Phase 3: the Playwright driver against
  a local page served by `http.server` (CSS + XPath selectors,
  fill/click round-trip, waits) — skipped here until the Chromium
  binary downloads (see below).
- Files: indexing/filtering, name and content search, text vs binary
  summaries, duplicate groups, and refusal of out-of-root paths and
  symlink escapes — all in tmp dirs. Phase 3: persistent index
  build/load fresh/stale, ranked search ordering and filename bonus.
- Coding: spec-to-file generation (including defaults and unsafe-name
  rejection), generated code not executed, `pytest` pass/fail
  reporting, refusal of non-allow-listed commands and out-of-root
  test paths, and real HTML/PDF output through the hooks. Phase 3:
  multi-file projects (bad name fails the whole project before any
  write) and patch edits (exact-once, ambiguous/missing refused).
- Vision: headless description is honest, close/kill/password/click
  goals get no proposal, window-title and key-press proposals.
- Verify: file existence/content (including path parsed from the
  reply), window state through a fake backend, process state for
  real PIDs; a check that cannot run fails, never passes.
- Automation: record/list/get/delete, unknown-tool refusal, replay
  runs read steps, skips write steps without confirmation, confirms
  per step, and the same run id never re-runs.
- Tools + agent loop: 50 tools registered, each new tool routes
  from its natural query, write tools are gated (proposal first),
  a verified coding-agent step reports `verified=True`, and a
  headless desktop step ends in clarification, not a false success.

Run: `~/workspace/peter-test-venv/bin/python -m pytest
tests/test_computer_*.py tests/tools/test_tools_phase3.py -v`

Lint: `ruff check peter/computer/ peter/tools/ tests/test_computer_*.py`

Eval: `scripts/probe_computer_tools.py` probes the 7 new tools on
the real on-device Qwen2.5-1.5B (14 prompts, value-exact scoring);
report in `evals/reports/computer-tools-YYYY-MM-DD.json`. The
computer tools are NOT in the shipped multi-tool set — the shipped
set stays the 6 tools that cleared the ≥90% bar in Phase 2.

## What honestly needs a real desktop / browser (Phase 3 follow-ups)

1. **Real desktop verification** — install `pyautogui` +
   `pygetwindow` on a Windows/Linux machine with a display and run
   `list_windows`, `focus_window`, `type_text`, `click` and
   `screenshot` there. Nothing in this VM proves any of those work
   on a real GUI; the mocked tests prove only the wiring and the
   failure modes. Checklist: `docs/phone-test-v1.md` style — the
   user's job, not claimed here.
2. **Real browser run** — the Playwright driver is wired, but its
   headless test skips in this VM: `python -m playwright install
   chromium` failed twice (1 Dec 2026, Playwright 1.65.2, Chrome
   for Testing 159.0.8154.6, "Download failure, code=1" after
   ~5 minutes each time). A real machine with working network
   should install the binary and run
   `tests/test_computer_browser_playwright.py` unskipped.
3. **Selenium driver** — not wired up; `create_selenium_driver()`
   still raises `BrowserUnavailableError`. Only needed if a user
   wants Selenium instead of Playwright.
4. **Visual understanding on a real screen** — `describe_screen`
   with OCR (Tesseract) and `propose_actions` against real window
   titles need a real desktop; the headless tests only prove the
   description/proposal rules.

## Design notes

- General multi-user product: no personal data is hardcoded. The
  sample user in examples and tests is the fictional "Alex".
- No fake functionality: every unavailable capability returns a
  result that says so, with the reason.
- No network and no package installs anywhere in this package,
  except through the browser driver itself: it only ever navigates
  to a URL the user (or a confirmed automation) asked for, and
  only over http/https.
- No destructive desktop action without explicit `confirm=True`.
- No file access outside the user's files dir.

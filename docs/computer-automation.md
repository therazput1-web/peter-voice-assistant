# Computer Automation — Phase 3 prep (items 3B.6–3B.12)

Groundwork for Phase 3 (Computer Automation) of PETER 4.0. This package
is **interfaces plus the sandboxed pieces that are real today**. Nothing
here claims a desktop action, a browser run, or a GUI interaction
worked when it did not run. Anything that needs a real desktop or a
real browser is marked **untested-here** below.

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

**Status: interface + guarded backends, untested-here on a real
desktop.** This VM is headless (no `DISPLAY`, neither backend
installed), so every action here returns
`{"ok": False, "available": False, "error": "not available in this
environment: ..."}`. Verified live only through a fake backend
injected in tests (see below).

### `peter/computer/browser.py` — browser automation (3B.7)

Driver-agnostic. `BrowserAutomation` speaks to a `BrowserDriver`
protocol: `open_url`, `find_element`, `click`, `fill`, `read_text`,
`current_url`, `close`. Only `http`/`https` URLs are navigated to
(`file://`, `javascript:` and scheme-less URLs are rejected).

- `MockBrowserDriver` — the only driver shipped and tested here. An
  in-memory driver: pages are registered with `add_page(url, text,
  elements)`, `#id` selects by element id, any other selector matches
  an element whose text contains it. Clicks are recorded, fills set
  the element value. No network, no real browser.
- `create_playwright_driver()` / `create_selenium_driver()` — factory
  stubs for the real backends. They raise `BrowserUnavailableError`
  when the library is not installed (the case in this VM); if the
  library *is* installed they still raise, because the real driver is
  not wired up yet — that is a Phase 3 follow-up, not a silent fake.

**Status: interface + mock driver, untested-here against a real
browser.** No live browser use happened in this VM beyond the
interface and mocked tests.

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

**Status: genuinely implemented and tested** (real filesystem, tmp
dirs only). Writes, deletes and execution are out of scope for this
module.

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
- `create_html_page(...)` / `generate_pdf(...)` — **hooks, not
  re-implementations**: they lazily delegate to the existing, tested
  `peter.coding.create_html_page` / `generate_pdf` (real HTML page,
  real stdlib-written PDF). If `peter.coding` cannot be imported the
  hook returns an honest error instead of a fake file.

**Status: genuinely implemented and tested** for generation and the
allow-listed test runner; the HTML/PDF hooks delegate to existing
tested code.

## What is tested here

`tests/test_computer_desktop.py`, `tests/test_computer_browser.py`,
`tests/test_computer_files.py`, `tests/test_computer_coding.py`
(run with `~/workspace/peter-test-venv`, Python 3.12.3):

- Desktop: headless behaviour (clean "not available" results, never a
  crash), input validation before any backend, `close_window` refusing
  without `confirm=True`, and the happy path through fake
  `pyautogui`/`pygetwindow` modules injected into `sys.modules`.
- Browser: URL validation, open/find/click/fill/read round-trip on the
  mock driver, errors before any page is open and after close, and
  the real-driver factories raising `BrowserUnavailableError`.
- Files: indexing/filtering, name and content search, text vs binary
  summaries, duplicate groups, and refusal of out-of-root paths and
  symlink escapes — all in tmp dirs.
- Coding: spec-to-file generation (including defaults and unsafe-name
  rejection), generated code not executed, `pytest` pass/fail
  reporting, refusal of non-allow-listed commands and out-of-root
  test paths, and real HTML/PDF output through the hooks.

Run: `~/workspace/peter-test-venv/bin/python -m pytest
tests/test_computer_desktop.py tests/test_computer_browser.py
tests/test_computer_files.py tests/test_computer_coding.py -v`

Lint: `ruff check peter/computer/ tests/test_computer_*.py`

## What honestly needs a real desktop / browser (Phase 3 follow-ups)

1. **Real desktop verification** — install `pyautogui` +
   `pygetwindow` on a Windows/Linux machine with a display and run
   `list_windows`, `focus_window`, `type_text`, `click` and
   `screenshot` there. Nothing in this VM proves any of those work
   on a real GUI; the mocked tests prove only the wiring and the
   failure modes.
2. **Real browser driver** — wire `create_playwright_driver()` (or
   Selenium) behind the `BrowserDriver` protocol, with full CSS/XPath
   selectors (the mock only does `#id` and text-substring), waits,
   and navigation to real pages. Then add an integration test that
   opens a local test page in a real headless browser.
3. **Agent wiring** — expose these as Peter tools / agent actions
   (with the existing confirmation flow for destructive steps), which
   is Phase 3 work, not this prep stream.
4. **File intelligence growth** — ranking/relevance for content
   search, and an index that persists across runs, if Phase 3 wants
   it; the current index is rebuilt on every call.
5. **Coding agent growth** — multi-file specs, running a generated
   project's own test suite end-to-end, and diff/patch-style edits
   instead of whole-file writes.

## Design notes

- General multi-user product: no personal data is hardcoded. The
  sample user in examples and tests is the fictional "Alex".
- No fake functionality: every unavailable capability returns a
  result that says so, with the reason.
- No network and no package installs anywhere in this package.
- No destructive desktop action without explicit `confirm=True`.
- No file access outside the user's files dir.

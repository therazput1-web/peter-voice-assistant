# WebArena setup — PETER 5.0 Section 11, item 11.2

Status on 2026-12-02: **BLOCKED on environment — no run has happened,
no score exists.** The adapter in `peter/external_benchmarks/webarena.py`
(62 tests across the Section 11 files, all passing) is ready; the
environment is not. This doc is the complete record of what the harness
needs, what this VM has, and exactly what unblocks a run.

## 1. Harness identity (pinned)

| Field | Value |
|---|---|
| Repository | https://github.com/web-arena-x/webarena |
| Commit checked | `dce04686a56253aefba7b18a4fa0937cf1dc987b` (main, crawled 2026-12-02) |
| Version | v0.2.0 (2023-10-21; annotation re-check 2023-10-24) |
| License | Apache-2.0 |
| Paper | https://arxiv.org/abs/2307.13854 (ICLR 2024) |
| Tasks | 812, across self-hosted Shopping, Shopping-Admin (Magento), Reddit, GitLab, Map, Wikipedia |
| Task file (verified) | `config_files/test.raw.json` — schema confirmed by reading the file at the pinned commit |
| Score | Task success rate from the harness's own `evaluation_harness` evaluators |

Task schema (read from `test.raw.json`, task 0): `{"sites":
["shopping_admin"], "task_id": 0, "require_login": true,
"storage_state": "./.auth/shopping_admin_state.json", "start_url":
"__SHOPPING_ADMIN__", "intent": "What is the top-1 best-selling
product in 2022", "eval": {"eval_types": ["string_match"],
"reference_answers": {"exact_match": "..."} | {"must_include":
[...]} | {"fuzzy_match": [...]}, "reference_url": "",
"program_html": []}}`. Per-task configs from
`scripts/generate_test_data.py` use `"id"` and an `"evaluators"`
list; the adapter accepts both spellings.

The maintainers recommend AgentLab/BrowserGym for new experiments
(README update 2024-12-05). For a comparable Peter score, run the
canonical repo above, not a wrapper, and record the choice in the
report. WebArena-Verified (ServiceNow) is a separate, audited
variant — do not mix its numbers with canonical WebArena numbers.

## 2. What a run needs

- Python 3.10+ (this VM's test venv: Python 3.12.3 — OK).
- `pip install -r requirements.txt`, `playwright install`,
  `pip install -e .` (README "Install").
- **Docker** running the self-hosted sites. The README's
  environment setup hosts six sites as containers (Shopping :7770,
  Shopping-Admin :7780/admin, Reddit :9999, GitLab :8023, Map :3000,
  Wikipedia :8888). Image tars total ~5–10 GB; the full run resets
  the environment to its initial state afterwards.
- Site URLs exported as environment variables before the run:
  `SHOPPING`, `SHOPPING_ADMIN`, `REDDIT`, `GITLAB`, `MAP`,
  `WIKIPEDIA`, `HOMEPAGE` (see README "End-to-end Evaluation").
- `python scripts/generate_test_data.py` (writes `config_files/*.json`),
  then `python browser_env/auto_login.py` (writes `.auth/*` cookies).
- A model endpoint for the agent (Peter runs local models; record
  the exact model file + backend in the report — no model, no run).
- RAM/CPU: the site stack is heavy — GitLab alone wants ~4 GB RAM.
  A full 812-task run takes hours to days depending on the model.

## 3. Environment check on THIS VM (2026-12-02, verified)

| Requirement | Result | Evidence (exact command) |
|---|---|---|
| Docker / Podman | **MISSING** | `which docker` → not found; `which podman` → not found |
| Docker installable via apt? | Yes, in principle | `apt-get update` succeeded 2026-12-02 (azure.archive.ubuntu.com reachable); `docker.io` is an apt package. Installing it was NOT done — see §5 |
| Playwright (Python) | Present | test venv: `playwright 1.65.2` (`importlib.metadata`) |
| Playwright Chromium browser | Not checked | `python -m playwright install chromium` downloads ~150 MB; not run without Docker/sites to drive |
| Python | 3.12.3 | test venv — meets the 3.10+ requirement |
| Free disk on `$HOME` | 122 GiB | `df -h /home/hatch` — enough for the images **if** Docker's data-root is moved to `$HOME` |
| Free disk on `/` (overlay) | 7.2 GiB | `df -h /` — Docker's default `/var/lib/docker` would NOT fit the 5–10 GB of images |
| CPUs / RAM (cell limit) | 1.5 shared CPU, 6 GiB shared memory | runtime envelope; host-visible 4 CPUs / ~7.8 GiB RAM. The site stack (GitLab ~4 GB alone) does not fit this cell |

Re-run the checks any time with:

```bash
/home/hatch/workspace/peter-test-venv/bin/python -c \
  "import sys; sys.path.insert(0, '.'); \
   from peter.external_benchmarks.environment import probe_all, benchmark_readiness; \
   r = probe_all(); print({k: v.available for k, v in r.items()}); \
   print(benchmark_readiness(r)['webarena'])"
```

## 4. Adapter — what Peter needs, what exists

Module: `peter/external_benchmarks/webarena.py`
Tests: `tests/test_section11_webarena.py`

- `parse_task(data)` — parses a raw task dict or a generated
  config (`task_id`/`id`, `intent`/`instruction`, `start_url`,
  `eval.eval_types` / `evaluators[].func`). Raises `WebArenaError`
  on a missing id/intent/start URL. Unknown fields are kept verbatim.
- `resolve_start_url(task, env)` — resolves `__SHOPPING_ADMIN__`
  etc. from the exported variables; a literal URL passes through;
  the result must be http(s) with a host
  (`peter.computer.browser.validate_url`).
- `parse_action("click [12]")` / `map_action_to_driver(action,
  driver, resolve_element)` — WebArena's id-based actions onto
  `peter.computer.browser.BrowserDriver` (`open_url`, `click`,
  `fill`). The runner supplies `resolve_element`, which maps an
  accessibility-tree element id to a driver selector — the harness's
  ids are tree positions, not DOM ids, so no fixed mapping can exist
  in the adapter. `stop [answer]` returns the final answer.
- `evaluate_string_match(answer, reference_answers)` — a local
  re-implementation of the `exact_match` / `must_include` /
  `fuzzy_match` reference checks, for unit tests only. The official
  score comes only from the harness's own evaluators.
- `summarize_results(rows)` — success rate over
  `{"task_id", "passed"}` rows; refuses an empty list.

### Adapter gaps (to close at run time, not faked now)

| WebArena action | Status |
|---|---|
| `click [id]`, `type [id] [text]`, `goto [url]`, `stop [answer]` | Mapped |
| `scroll [up/down]`, `hover [id]`, `press [key]`, `go_back`, `go_forward`, `new_tab`, `tab_focus`, `close_tab` | **Not mapped** — `BrowserDriver` has no counterpart. `map_action_to_driver` returns `{"ok": False, "unsupported": ...}` so a trajectory records the gap instead of pretending the action happened. Closing the gap means extending `PlaywrightDriver` (scroll via `page.mouse.wheel`, key press, tab handling) and re-testing here first. |

## 5. Why BLOCKED, and why Docker was not just installed

Docker is installable from apt, so "no Docker binary" alone is not
the whole story. The run is blocked because this VM is a small
shared cell (1.5 CPU, 6 GiB RAM) and the WebArena site stack needs
substantially more than that (GitLab alone ~4 GB), plus 5–10 GB of
images that do not fit Docker's default data-root on the 7.2 GiB
overlay. Installing Docker here would produce a host that can start
containers but cannot run the benchmark — and installing system
packages + pulling gigabytes of images is environment construction,
not the preparatory work this task covers. The correct unblock is a
bigger machine (below), not a forced install in this cell.

## 6. Unblock condition

**Whose action:** the user (or an operator with a suitable host).
**What:** a Linux host or cloud VM with Docker Engine, ≥16 GB RAM,
≥4 CPUs, ≥30 GB free disk (images + trajectories + reset state),
and the WebArena repo checked out at the pinned commit above.
Then, on that host:

```bash
git clone https://github.com/web-arena-x/webarena.git
cd webarena
git checkout dce04686a56253aefba7b18a4fa0937cf1dc987b
conda create -n webarena python=3.10 && conda activate webarena
pip install -r requirements.txt
playwright install
pip install -e .
# Host the sites per environment_docker/ (README "setup your own
# WebArena websites"), then export SHOPPING / SHOPPING_ADMIN /
# REDDIT / GITLAB / MAP / WIKIPEDIA / HOMEPAGE as the README shows.
python scripts/generate_test_data.py
mkdir -p ./.auth && python browser_env/auto_login.py
```

Then wire Peter in as the agent (adapter §4 + a runner that feeds
`Assistant.handle` / `AgentLoop` observations from
`ScriptBrowserEnv` and returns `map_action_to_driver` results),
and run a documented subset first (below). A run is only valid if
the sites were self-hosted fresh for it and the environment was
reset afterwards per the README.

## 7. Run protocol (when unblocked)

1. Smoke subset first: `--test_start_idx 0 --test_end_idx 5` with
   the paper's reasoning prompt
   (`agent/prompts/jsons/p_cot_id_actree_2s.json`), one site family
   at a time.
2. Full run only after the smoke subset scores and the trajectories
   look sane. Never run the full 812 tasks blind.
3. Report to `evals/reports/webarena-YYYY-MM-DD.json` with full
   protocol metadata: harness repo + commit, site-hosting method,
   task index range, model (exact file + backend), observation type
   (`accessibility_tree`), action space, max steps, date, host
   specs, and the per-task pass/fail rows. No report file is created
   until a real run produces rows — there is no placeholder score.
4. Compare only against the same canonical harness + commit. Never
   present a WebArena number next to a different benchmark's number
   as if they were the same thing.

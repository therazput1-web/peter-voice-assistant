# OSWorld setup — PETER 5.0 Section 11, item 11.3

Status on 2026-12-02: **BLOCKED on environment — no run has happened,
no score exists.** The adapter in `peter/external_benchmarks/osworld.py`
(62 tests across the Section 11 files, all passing) is ready; the
environment is not. This doc is the complete record of what the harness
needs, what this VM has, and exactly what unblocks a run.

## 1. Harness identity (pinned)

| Field | Value |
|---|---|
| Repository | https://github.com/xlang-ai/OSWorld |
| Commit checked | `98c0c7082d428ab7c713446b7e740b9c502374d9` (main, crawled 2026-12-02) |
| License | Apache-2.0 |
| Paper | https://arxiv.org/abs/2404.07972 (NeurIPS 2024) |
| Tasks | 369 Ubuntu tasks (268 single-app + 101 multi-app workflows), scored by execution-based checks on final system state |
| Score | Task success rate; human baseline ~72% (paper) |
| Current variant | **OSWorld-Verified** (2025-07-28) — fixed tasks, AWS-parallel support; compare Peter only against OSWorld-Verified numbers when running the verified set, and say which set was run |

Note: OSWorld 2.0 (June/August 2026, 108 longer workflows) is a
separate successor benchmark in its own repo. This item is the
original OSWorld above; if the coordinator wants 2.0, that is a new
pinning + setup task, not a silent substitution.

## 2. What a run needs

- Python >= 3.10 (this VM's test venv: Python 3.12.3 — OK).
- `git clone https://github.com/xlang-ai/OSWorld && pip install -r
  requirements.txt` (or `pip install desktop-env` for the
  environment without the benchmark tasks).
- **A virtualization provider, exactly one of:**
  - **VMware Workstation Pro** (`vmrun -T ws list` must work) or
    **VirtualBox** on a bare-metal desktop/laptop, plus the OSWorld
    Ubuntu VM image (the setup script downloads it), or
  - **Docker with KVM** on a server: Docker Engine + `/dev/kvm`
    (the README's own prerequisite check is
    `egrep -c '(vmx|svm)' /proc/cpuinfo` returning > 0), then
    `DesktopEnv(provider_name="docker", os_type="Ubuntu")`, or
  - **Modal** (`pip install 'modal>=1.6.0'`, `modal setup`, stage
    the disk image) or **Daytona** (`pip install 'daytona<1'`,
    `DAYTONA_API_KEY`, snapshot `osworld-debian-v1`) or **AWS**
    (Host-Client parallel setup) — cloud providers that need an
    account + API key + (for AWS) spend.
- A guest Ubuntu VM with Chromium/Chrome, LibreOffice, Thunderbird,
  VLC, VS Code, GIMP, terminal, file manager (in the image).
- Observation: `screenshot` and/or accessibility tree.
  Action space: PyAutoGUI mouse/keyboard actions.
- Optional per-task config: Google account + OAuth2 for Google
  tasks, proxy settings where sites defend against the network
  location. Tasks without that config fail and drag the score down
  — record which config was present in the report.
- Run command (single-task example from the README):
  `python run.py --provider_name vmware --path_to_vm Ubuntu/Ubuntu.vmx
  --headless --observation_type screenshot --model gpt-4o
  --sleep_after_execution 3 --max_steps 15 --result_dir ./results`
  (Peter would replace the model/agent part; the provider,
  observation, and step budget stay as documented.)

## 3. Environment check on THIS VM (2026-12-02, verified)

| Requirement | Result | Evidence (exact command) |
|---|---|---|
| KVM (`vmx`/`svm` flags) | **0 — MISSING** | `egrep -c '(vmx|svm)' /proc/cpuinfo` → `0` (OSWorld's own check) |
| `/dev/kvm` | **MISSING** | `ls /dev/kvm` → No such file or directory |
| Docker / Podman | **MISSING** | `which docker` → not found; `which podman` → not found |
| Hypervisor binaries | **MISSING** | `which qemu-system-x86_64 VBoxManage vmrun vmware` → none found; `/usr/bin` contains no qemu/virtualbox/docker binaries |
| Display session | **MISSING** | `DISPLAY` and `WAYLAND_DISPLAY` unset (Xvfb exists at `/usr/bin/Xvfb`, but a framebuffer binary is not a desktop session or a VM) |
| PyAutoGUI (action-space backend) | **MISSING in test venv** | `import pyautogui` → `ModuleNotFoundError` (it is a declared Peter dependency in `pyproject.toml`, but not installed in the test venv) |
| Python | 3.12.3 | test venv — meets the >= 3.10 requirement |
| CPUs / RAM (cell limit) | 1.5 shared CPU, 6 GiB shared memory | runtime envelope; host-visible 4 CPUs / ~7.8 GiB RAM. A desktop VM wants several GB of its own — it does not fit this cell |

This VM is itself virtualized (`hypervisor` CPU flag, no
`vmx`/`svm`): nested virtualization is not available, so no
hypervisor installed here could ever get KVM acceleration. The
Docker path is closed for the same reason (Docker without KVM
cannot run the OSWorld VM image), and the VMware/VirtualBox path
needs bare metal. There is no local path to a run in this VM.

Re-run the checks any time with:

```bash
/home/hatch/workspace/peter-test-venv/bin/python -c \
  "import sys; sys.path.insert(0, '.'); \
   from peter.external_benchmarks.environment import probe_all, benchmark_readiness; \
   r = probe_all(); print({k: v.available for k, v in r.items()}); \
   print(benchmark_readiness(r)['osworld'])"
```

## 4. Adapter — what Peter needs, what exists

Module: `peter/external_benchmarks/osworld.py`
Tests: `tests/test_section11_osworld.py`

- `OSWorldAction` (frozen dataclass) + `.validate()` — one action
  with `kind`, `x`/`y`, `text`, `keys`, `button`, `direction`,
  `amount`, `duration_ms`, `reason`. Coordinates are validated
  against the guest screen (default 1920x1080, OSWorld's Ubuntu VM
  size; pass another size explicitly — never silently rescale).
  Out-of-bounds, empty `type` text, single-key `hotkey`, and
  reason-less `fail` all raise `OSWorldError`.
- `parse_action(data)` — accepts the harness shape
  (`{"action": "click", "x": ..., "y": ...}`) and Peter's
  desktop-call shape (`{"function": "click", ...}`).
- `desktop_call_to_action(function, args)` — maps
  `peter.computer.desktop` calls onto OSWorld:
  `click(x, y)` → `click`; `move_mouse` → `mouse_move`;
  `type_text` → `type`; `press_key` → `press`; `screenshot` /
  `list_windows` → `screenshot` (window titles come from the
  accessibility tree instead). `focus_window` / `launch_app` have no
  coordinate-free counterpart and raise, naming the gap — only the
  runner, which sees the screen, can choose the icon to click.
- `observation_request(type)` — `screenshot`,
  `accessibility_tree`, or `screenshot+accessibility_tree` (default).
  Peter grounds from the screenshot (`peter.computer.vision`) and
  the tree (window titles, element labels).
- `observation_to_peter_input(obs)` — pulls `screenshot` +
  `accessibility_tree` out of a `DesktopEnv` observation; an
  observation with neither is an error, not an empty screen.
- `validate_trajectory(actions, max_steps=15)` — every action
  validates and the step count fits the harness budget (default 15,
  the README's `--max_steps`).
- `summarize_results(rows)` — success rate over
  `{"task_id", "passed"}` rows; refuses an empty list.

### Adapter gaps (to close at run time, not faked now)

- Peter's `AgentLoop` plans `(tool, confidence)` steps with text
  replies, not screen coordinates. Turning a plan into OSWorld
  actions needs a grounding step (screenshot + accessibility tree →
  coordinates) that does not exist yet in Peter — the runner must
  build it from `observation_to_peter_input` + a grounding model,
  and the mapping must be tested against the mocked VM first.
- `peter.computer.vision.propose_actions` never proposes blind
  coordinate clicks (`NEVER_PROPOSE` includes `click`); that
  safety rule stands — OSWorld clicks must come from grounded
  element positions, never from guessed coordinates.
- Destructive desktop calls (`close_window`, `kill_process`) are
  out of the mapping entirely: OSWorld tasks that need them must go
  through Peter's confirmation path, and the report must say so.

## 5. Unblock condition

**Whose action:** the user (or an operator with a suitable host /
cloud account). **What:** one of the following — there is no local
fix in this VM:

1. **Bare-metal host with KVM** (or a cloud VM with nested
   virtualization enabled): install Docker Engine, confirm
   `egrep -c '(vmx|svm)' /proc/cpuinfo` returns > 0 and `/dev/kvm`
   exists, then follow the README's Docker section; or install
   VMware Workstation Pro / VirtualBox and the OSWorld VM image.
2. **Cloud provider**: a Modal account (`modal setup` + stage the
   disk image) or a Daytona API key + snapshot, or the AWS
   Host-Client setup. These need the user's account/keys and (for
   AWS) spend approval — never use credentials that were not
   explicitly provided for this run.

Then, on that host:

```bash
git clone https://github.com/xlang-ai/OSWorld
cd OSWorld
git checkout 98c0c7082d428ab7c713446b7e740b9c502374d9
pip install -r requirements.txt
python quickstart.py --provider_name docker --headless true
# (or --provider_name vmware --path_to_vm 'path/to/vm.vmx')
```

## 6. Run protocol (when unblocked)

1. `quickstart.py` first: it ends with a successful right-click on
   the screen, which proves the provider + VM + action path work.
2. Smoke subset first (a handful of single-app tasks), then expand.
   Record the provider, VM image version, observation type, action
   space, model, and step budget.
3. Report to `evals/reports/osworld-YYYY-MM-DD.json` with full
   protocol metadata: harness repo + commit, OSWorld vs
   OSWorld-Verified set, provider + image, task list, model (exact
   file + backend), observation type, max steps, date, host specs,
   Google/proxy config present or absent, and the per-task pass/fail
   rows. No report file is created until a real run produces rows —
   there is no placeholder score.
4. Never present an OSWorld number next to a WebArena/AndroidWorld
   number as if they measured the same thing.

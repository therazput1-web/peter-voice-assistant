# AndroidWorld setup — PETER 5.0 Section 11, item 11.4

Status on 2026-12-02: **BLOCKED on environment — no run has happened,
no score exists.** The adapter in `peter/external_benchmarks/androidworld.py`
(62 tests across the Section 11 files, all passing) is ready; the
environment is not. This doc is the complete record of what the harness
needs, what this VM has, and exactly what unblocks a run.

## 1. Harness identity (pinned)

| Field | Value |
|---|---|
| Repository | https://github.com/google-research/android_world |
| Commit checked | `55ddaf5edc6f6c25673aed343907d5b9dca66f84` (main, crawled 2026-12-02) |
| License | Apache-2.0 |
| Paper | https://arxiv.org/abs/2405.14573 |
| Tasks | 116 hand-crafted tasks across 20 real apps, dynamically instantiated with random parameters |
| Score | Task success rate; step budget per task ≈ 2× the human average completion time (updated 2024-11-18) |
| Verified task names (README) | `ContactsAddContact`, `ClockStopWatchRunning` |

The README also documents experimental Docker support
(`docker build -t android_world:latest .`, then `docker run
--privileged -p 5000:5000`) and MiniWoB++ web tasks
(`--suite_family=miniwob`). The Docker path is experimental and
still needs Docker — see §3.

## 2. What a run needs

- Python 3.11+ (this VM's test venv: Python 3.12.3 — OK).
- Android SDK + **an Android Virtual Device with exactly**: hardware
  **Pixel 6**, system image **Tiramisu, API Level 33**, AVD name
  **AndroidWorldAvd** (the API level is enforced by the harness:
  `_ANDROID_WORLD_API_LEVEL = 33`).
- The emulator launched **from the command line, not the Android
  Studio UI**, with the `-grpc 8554` flag (accessibility forwarding):
  `~/Android/sdk/emulator/emulator -avd AndroidWorldAvd -no-snapshot
  -grpc 8554`. Ports: console 5554, ADB 5555, gRPC 8554.
- `git clone https://github.com/google-research/android_world.git`,
  `pip install -r requirements.txt`, `python setup.py install`.
- `ffmpeg` (`sudo apt update && sudo apt install ffmpeg` on Ubuntu).
- Model provider keys as environment variables (Peter runs local
  models; record the exact model file + backend in the report).
- First run needs `--perform_emulator_setup` (installs the 23 apps
  and permissions — one-time, several minutes).
- Run command (README): `python run.py
  --suite_family=android_world --agent_name=<peter-agent>
  --perform_emulator_setup --tasks=ContactsAddContact,ClockStopWatchRunning`
  (subset) — full suite by omitting `--tasks`.
- Footprint per the README: ~2 GB memory, ~8 GB disk for the
  emulator + APKs. An x86 emulator without KVM acceleration runs
  unaccelerated and is effectively unusable for a timed benchmark —
  see §5.

## 3. Environment check on THIS VM (2026-12-02, verified)

| Requirement | Result | Evidence (exact command) |
|---|---|---|
| Android SDK present | **PARTIAL** | `~/Android/sdk` exists: `platform-tools` (adb 1.0.41, v37.0.3), `build-tools/34.0.0`, `platforms/android-34`, `cmdline-tools/latest` (sdkmanager, avdmanager present) |
| sdkmanager usable | Yes, with a workaround | Needs `JAVA_HOME=~/Android/jdk17` (a JDK exists at `~/Android/jdk17/bin/java`, but no `java` on PATH). `sdkmanager --list_installed` then lists: `build-tools;34.0.0`, `platform-tools 37.0.3`, `platforms;android-34-ext12`. Note: it also prints `package.xml` parsing warnings (corrupted package.xml for build-tools/platforms, inconsistent location `android-34` vs `android-34-ext12`) — the SDK install is not clean and may need repair before it can install new packages |
| Emulator package | **MISSING** | `ls ~/Android/sdk/emulator` → No such file or directory |
| System images | **MISSING** | `ls ~/Android/sdk/system-images` → No such file or directory |
| AVDs | **MISSING** | `ls ~/.android/avd` → No such file or directory (no `AndroidWorldAvd`) |
| Attached device | **NONE** | `adb devices` → `List of devices attached` (empty). (Running that once started the adb daemon; the probe itself never runs it — see `environment.check_adb_devices_hint`.) |
| KVM (x86 emulator acceleration) | **MISSING** | `egrep -c '(vmx|svm)' /proc/cpuinfo` → `0`; `/dev/kvm` absent |
| Docker (experimental Docker path) | **MISSING** | `which docker` → not found |
| ffmpeg | Present | `/usr/bin/ffmpeg` |
| Python | 3.12.3 | test venv — meets the 3.11+ requirement |

So the SDK *command-line tools* are here, but the three things
AndroidWorld actually runs on — emulator, system image, AVD — are
all absent, and no physical device is attached. ADB alone cannot run
a single task.

Re-run the checks any time with:

```bash
/home/hatch/workspace/peter-test-venv/bin/python -c \
  "import sys; sys.path.insert(0, '.'); \
   from peter.external_benchmarks.environment import probe_all, benchmark_readiness; \
   r = probe_all(); print({k: v.available for k, v in r.items()}); \
   print(benchmark_readiness(r)['androidworld'])"
JAVA_HOME=$HOME/Android/jdk17 $HOME/Android/sdk/cmdline-tools/latest/bin/sdkmanager --list_installed
```

## 4. Adapter — what Peter needs, what exists

Module: `peter/external_benchmarks/androidworld.py`
Tests: `tests/test_section11_androidworld.py`

- `build_tap / build_long_press / build_double_tap / build_type /
  build_scroll / build_key / build_open_app` — each returns an
  **argv vector list** (`AdbScript`, e.g. `[["adb", "shell",
  "input", "tap", "100", "200"]]`), never a shell string, so typed
  text can never be interpreted as a shell command. Coordinates are
  validated against the Pixel 6 screen (1080x2400).
- `encode_input_text` — `adb shell input text` turns `%s` into a
  space; a literal `%` or a control character (e.g. newline) is
  **refused with a clear error** instead of being mangled. Enter is
  a separate `KEYCODE_ENTER`.
- `build_long_press` is the standard ADB idiom: a zero-distance
  `input swipe x y x y <duration_ms>`.
- `build_json_action(action)` — one AndroidWorld `JSONAction` dict
  (`click`, `long_press`, `double_tap`, `type`, `scroll`,
  `navigate_home`, `navigate_back`, `open_app`, `status`, `answer`,
  `wait`) to `{"script", "terminal", "answer", "note"}`. `status` /
  `wait` carry no ADB command — the runner reads state through the
  controller. `answer` is terminal.
- `emulator_launch_command(emulator_binary, avd, grpc_port)` — the
  README's exact launch (`emulator -avd AndroidWorldAvd
  -no-snapshot -grpc 8554`). The binary path is a parameter, never
  guessed.
- `parse_task_state(data)` / `parse_task_result(data)` — defensive
  parsers for task descriptors and outcomes (field-name aliases;
  a result without a boolean verdict is an error, not a failure).
- `peter_command_to_task_family(command)` — see the policy note
  below.
- `summarize_results(rows)` — success rate over
  `{"task", "is_successful"}` rows; refuses an empty list.

### Policy bound — read before any run

Peter may drive only the apps in
`peter.android.policy.PERMITTED_APPS` — **WhatsApp, Google Maps,
YouTube** (`com.whatsapp`, `com.google.android.apps.maps`,
`com.google.android.youtube`). `build_open_app` **refuses any other
package**. AndroidWorld's 20 apps mostly fall outside that list, so
a real run needs an explicit user decision first: opt in per app
(the user adds packages to the permitted set) or run only the tasks
whose apps are already permitted. That decision is the user's, not
this adapter's, and the report must record which apps were
permitted for the run.

### Peter-command mapping — deliberately tiny

Only one mapping is grounded in a task name the harness README
itself prints: Peter's `"set a timer"` trigger
(`android/pa_commands.py`) → **Clock** family (verified example
task `ClockStopWatchRunning` — a stopwatch, not a timer, so the
family is Clock and the exact timer task must be confirmed from the
suite at run time). Everything else returns `{"mapped": False,
"reason": ...}` — for example Peter's link check never opens the
link, so it cannot become a browser task. Do not extend this table
from guesses; extend it from the suite's task list at run time.

## 5. Unblock condition

**Whose action:** the user / operator (SDK install + AVD creation),
plus a host decision (below). **What:**

```bash
export JAVA_HOME=$HOME/Android/jdk17
export ANDROID_HOME=$HOME/Android/sdk
# Repair the SDK package metadata first if the package.xml warnings persist:
sdkmanager --install "emulator" "system-images;android-33;google_apis;x86_64"
sdkmanager --licenses   # accept, by hand
avdmanager create avd -n AndroidWorldAvd -k "system-images;android-33;google_apis;x86_64" -d "pixel_6"
$ANDROID_HOME/emulator/emulator -avd AndroidWorldAvd -no-snapshot -grpc 8554
adb devices   # the emulator must show as emulator-5554
```

**Host decision — the part that matters:** this VM has no KVM
(`egrep` → 0), so an x86_64 emulator here would run without
hardware acceleration — extremely slow, and AndroidWorld's
per-task step budgets (≈2× human time) would expire before the
emulator responds. The realistic unblocks are:

1. **A KVM-capable host** (bare metal or a cloud VM with nested
   virtualization): run the commands above there, or
2. **A physical Android device** attached via ADB (USB debugging)
   with the same apps/permissions setup — the user's Galaxy A15
   would need to be physically connected to the run host, which
   this VM cannot do, or
3. **The experimental Docker path** on a Docker-capable host
   (`docker run --privileged`), which still needs Docker + KVM for
   usable speed.

Installing the emulator package alone in this VM is not an unblock
— it would produce an emulator that cannot run the benchmark in
time. Record which of the three paths was taken in the report.

## 6. Run protocol (when unblocked)

1. `python minimal_task_runner.py --task=ContactsAddContact`
   first (the README quickstart, default agent M3A) — it proves the
   emulator + gRPC + controller path before Peter is involved.
2. Then the Peter agent on the same single task, then the two-task
   subset (`ContactsAddContact,ClockStopWatchRunning`), then the
   full suite. Never run the full suite blind.
3. Report to `evals/reports/androidworld-YYYY-MM-DD.json` with full
   protocol metadata: harness repo + commit, AVD (Pixel 6 / API 33 /
   `AndroidWorldAvd`), emulator launch flags, task list, model
   (exact file + backend), permitted-apps set for the run, date,
   host specs, and the per-task pass/fail + step-count rows. No
   report file is created until a real run produces rows — there is
   no placeholder score.
4. Never present an AndroidWorld number next to a WebArena/OSWorld
   number as if they measured the same thing.

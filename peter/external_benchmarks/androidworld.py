"""AndroidWorld adapter (PETER 5.0 Section 11, item 11.4).

Maps Peter's Android automation to AndroidWorld's task format and
builds the exact ``adb`` command lines that carry actions out.
Pure interface/mapping code: there is no emulator here (no
``emulator`` package, no system image, no AVD, no attached device),
so nothing here runs ``adb`` — it only builds argument vectors.
A vector is a list of strings passed to ``subprocess`` WITHOUT a
shell, so no typed text can ever be interpreted as a shell command.

Action vocabulary follows the AndroidWorld ``JSONAction`` types
(``click``, ``long_press``, ``double_tap``, ``type``, ``scroll``,
``navigate_home``, ``navigate_back``, ``open_app``, ``status``,
``answer``, ``wait``) and the ``adb_utils`` helpers
(``tap_screen``, ``type_text``, ``long_press``, ``double_tap``).
Re-verify the exact vocabulary against the pinned commit at run
time — see ``docs/external-benchmarks/androidworld-setup.md``.

Policy bound: Peter may drive only the apps in
:data:`peter.android.policy.PERMITTED_APPS` (WhatsApp, Google Maps,
YouTube). ``open_app`` refuses any other package — an AndroidWorld
task in another app needs an explicit user opt-in first, recorded
in the setup doc, not silently assumed here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..android.policy import PERMITTED_APPS

#: Official harness. Apache-2.0.
ANDROIDWORLD_REPO = "https://github.com/google-research/android_world"
ANDROIDWORLD_COMMIT = "55ddaf5edc6f6c25673aed343907d5b9dca66f84"
ANDROIDWORLD_LICENSE = "Apache-2.0"
ANDROIDWORLD_TASK_COUNT = 116
ANDROIDWORLD_APP_COUNT = 20
ANDROIDWORLD_PAPER = "https://arxiv.org/abs/2405.14573"

#: The exact AVD the harness README requires.
ANDROIDWORLD_AVD = "AndroidWorldAvd"
ANDROIDWORLD_HARDWARE = "Pixel 6"
ANDROIDWORLD_SYSTEM_IMAGE = "Tiramisu"
ANDROIDWORLD_API_LEVEL = 33

#: Ports the harness uses (README + env launcher).
ANDROIDWORLD_CONSOLE_PORT = 5554
ANDROIDWORLD_ADB_PORT = 5555
ANDROIDWORLD_GRPC_PORT = 8554

#: Pixel 6 screen (pixels) — the AVD's resolution.
ANDROIDWORLD_SCREEN_WIDTH = 1080
ANDROIDWORLD_SCREEN_HEIGHT = 2400

#: AndroidWorld JSONAction types.
ACTION_TYPES = (
    "click",
    "long_press",
    "double_tap",
    "type",
    "scroll",
    "navigate_home",
    "navigate_back",
    "open_app",
    "status",
    "answer",
    "wait",
)

#: Key names ``adb shell input keyevent`` accepts, as used here.
#: Only the keys AndroidWorld tasks need; anything else is refused
#: rather than passed through unchecked.
KEY_NAMES = {
    "HOME": "KEYCODE_HOME",
    "BACK": "KEYCODE_BACK",
    "ENTER": "KEYCODE_ENTER",
    "TAB": "KEYCODE_TAB",
    "ESCAPE": "KEYCODE_ESCAPE",
    "MENU": "KEYCODE_MENU",
    "SEARCH": "KEYCODE_SEARCH",
    "VOLUME_UP": "KEYCODE_VOLUME_UP",
    "VOLUME_DOWN": "KEYCODE_VOLUME_DOWN",
    "POWER": "KEYCODE_POWER",
}

#: ``package/activity`` — no spaces, no shell metacharacters.
_COMPONENT_RE = re.compile(r"^[A-Za-z0-9_.]+/[A-Za-z0-9_.$]+$")

#: One argv vector, e.g. ``["adb", "shell", "input", "tap", "100", "200"]``.
AdbArgv = list[str]
#: A script: one or more argv vectors, run in order.
AdbScript = list[AdbArgv]


class AndroidWorldError(ValueError):
    """Bad task descriptor, out-of-bounds coordinate, or refused action."""


def validate_coordinates(
    x: int,
    y: int,
    screen_width: int = ANDROIDWORLD_SCREEN_WIDTH,
    screen_height: int = ANDROIDWORLD_SCREEN_HEIGHT,
) -> None:
    """Raise :class:`AndroidWorldError` for an off-screen tap point."""
    if isinstance(x, bool) or isinstance(y, bool):
        raise AndroidWorldError("coordinates must be integers, not booleans")
    if not isinstance(x, int) or not isinstance(y, int):
        raise AndroidWorldError(
            f"coordinates must be integers, got x={x!r} y={y!r}"
        )
    if not (0 <= x < screen_width and 0 <= y < screen_height):
        raise AndroidWorldError(
            f"({x}, {y}) is outside the "
            f"{screen_width}x{screen_height} Pixel 6 screen"
        )


def _adb(*args: str) -> AdbArgv:
    """One ``adb`` argv vector (never a shell string)."""
    return ["adb", *args]


def build_tap(x: int, y: int) -> AdbScript:
    """``adb shell input tap x y``."""
    validate_coordinates(x, y)
    return [_adb("shell", "input", "tap", str(x), str(y))]


def build_long_press(x: int, y: int, duration_ms: int = 1000) -> AdbScript:
    """Long press as a zero-distance swipe held for ``duration_ms``.

    ``adb shell input`` has no long-press verb; the standard idiom
    is ``input swipe x y x y <duration>`` with identical endpoints.
    """
    validate_coordinates(x, y)
    if duration_ms <= 0:
        raise AndroidWorldError("long-press duration_ms must be positive")
    return [_adb("shell", "input", "swipe",
                 str(x), str(y), str(x), str(y), str(duration_ms))]


def build_double_tap(x: int, y: int) -> AdbScript:
    """Double tap as two quick ``input tap`` commands, in order."""
    validate_coordinates(x, y)
    tap = _adb("shell", "input", "tap", str(x), str(y))
    return [list(tap), list(tap)]


def encode_input_text(text: str) -> str:
    """Encode text for ``adb shell input text``.

    The ``input`` command turns ``%s`` into a space. A literal
    percent sign or a newline cannot be typed reliably through it,
    so both are refused with a clear error instead of being mangled
    into something else. Control characters are refused too.
    """
    if not isinstance(text, str) or not text:
        raise AndroidWorldError("type needs non-empty text")
    if "%" in text:
        raise AndroidWorldError(
            "text containing '%' cannot be typed via `adb shell input text` "
            "(%s means space there); use the accessibility service instead"
        )
    if any(ord(char) < 32 and char not in ("\t",) for char in text):
        raise AndroidWorldError(
            "text with control characters (e.g. newline) cannot be typed "
            "via `adb shell input text`; send KEYCODE_ENTER separately"
        )
    return text.replace(" ", "%s")


def build_type(text: str) -> AdbScript:
    """``adb shell input text <encoded>``."""
    return [_adb("shell", "input", "text", encode_input_text(text))]


def build_scroll(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    duration_ms: int = 300,
) -> AdbScript:
    """``adb shell input swipe x1 y1 x2 y2 [duration]``."""
    validate_coordinates(x1, y1)
    validate_coordinates(x2, y2)
    if duration_ms <= 0:
        raise AndroidWorldError("scroll duration_ms must be positive")
    return [_adb("shell", "input", "swipe",
                 str(x1), str(y1), str(x2), str(y2), str(duration_ms))]


def build_key(key: str) -> AdbScript:
    """``adb shell input keyevent KEYCODE_*`` for an allowlisted key."""
    code = KEY_NAMES.get(str(key).strip().upper())
    if code is None:
        raise AndroidWorldError(
            f"key {key!r} is not allowlisted (allowed: {sorted(KEY_NAMES)})"
        )
    return [_adb("shell", "input", "keyevent", code)]


def build_open_app(component: str) -> AdbScript:
    """``adb shell am start -n package/activity`` — permitted apps only.

    ``component`` must look like ``package/activity``. The package
    must be one Peter is allowed to drive
    (:data:`peter.android.policy.PERMITTED_APPS`); anything else is
    refused, because driving an app the user never permitted is a
    policy decision for the user, not for this adapter.
    """
    if not isinstance(component, str) or not _COMPONENT_RE.match(component):
        raise AndroidWorldError(
            f"component must look like 'package/activity', got {component!r}"
        )
    package = component.split("/", 1)[0]
    if package not in PERMITTED_APPS:
        raise AndroidWorldError(
            f"package {package!r} is not one Peter may drive "
            f"(permitted: {sorted(PERMITTED_APPS)}); an AndroidWorld "
            "task in another app needs an explicit user opt-in first"
        )
    return [_adb("shell", "am", "start", "-n", component)]


def emulator_launch_command(
    emulator_binary: str,
    avd: str = ANDROIDWORLD_AVD,
    grpc_port: int = ANDROIDWORLD_GRPC_PORT,
) -> AdbArgv:
    """The exact emulator launch from the harness README.

    ``emulator -avd AndroidWorldAvd -no-snapshot -grpc 8554``.
    The binary path is a parameter (on Linux it is
    ``~/Android/sdk/emulator/emulator``); it is never guessed.
    Launched from the command line, never from the Android Studio
    UI — the ``-grpc`` flag is what forwards the accessibility tree.
    """
    if not emulator_binary:
        raise AndroidWorldError("an emulator binary path is required")
    if not avd:
        raise AndroidWorldError("an AVD name is required")
    if not (1 <= grpc_port <= 65535):
        raise AndroidWorldError(f"bad gRPC port: {grpc_port}")
    return [emulator_binary, "-avd", avd, "-no-snapshot", "-grpc", str(grpc_port)]


def build_json_action(action: dict) -> dict:
    """Translate one AndroidWorld ``JSONAction`` dict to ADB.

    Returns ``{"action_type", "script", "terminal", "answer",
    "note"}``. ``script`` is the argv vectors to run in order;
    ``terminal`` marks actions that end the episode (``answer``);
    ``status`` / ``wait`` carry no ADB command — the runner reads
    state through the controller instead. Raises
    :class:`AndroidWorldError` on an unknown type or bad arguments.
    """
    if not isinstance(action, dict):
        raise AndroidWorldError(
            f"a JSONAction must be a dict, got {type(action).__name__}"
        )
    action_type = str(action.get("action_type", action.get("type", ""))).strip()
    if action_type not in ACTION_TYPES:
        raise AndroidWorldError(
            f"unknown AndroidWorld action type: {action_type!r} "
            f"(known: {ACTION_TYPES})"
        )
    result: dict = {
        "action_type": action_type,
        "script": [],
        "terminal": False,
        "answer": None,
        "note": "",
    }
    if action_type == "click":
        result["script"] = build_tap(int(action["x"]), int(action["y"]))
    elif action_type == "long_press":
        result["script"] = build_long_press(
            int(action["x"]), int(action["y"]),
            int(action.get("duration_ms", 1000)),
        )
    elif action_type == "double_tap":
        result["script"] = build_double_tap(int(action["x"]), int(action["y"]))
    elif action_type == "type":
        result["script"] = build_type(str(action.get("text", "")))
    elif action_type == "scroll":
        result["script"] = build_scroll(
            int(action["x1"]), int(action["y1"]),
            int(action["x2"]), int(action["y2"]),
            int(action.get("duration_ms", 300)),
        )
    elif action_type == "navigate_home":
        result["script"] = build_key("HOME")
    elif action_type == "navigate_back":
        result["script"] = build_key("BACK")
    elif action_type == "open_app":
        result["script"] = build_open_app(str(action.get("component", "")))
    elif action_type == "status":
        result["note"] = ("state query — no ADB command; the runner reads "
                          "state through the AndroidWorld controller")
    elif action_type == "answer":
        result["terminal"] = True
        result["answer"] = str(action.get("text", ""))
        result["note"] = "terminal action: the agent's final answer"
    elif action_type == "wait":
        result["note"] = (
            f"wait {int(action.get('duration_ms', 0))} ms — no ADB command"
        )
    return result


@dataclass(frozen=True)
class AndroidTaskState:
    """One parsed AndroidWorld task descriptor."""

    task: str
    params: dict = field(default_factory=dict)
    app: str = ""
    raw: dict = field(default_factory=dict, repr=False)


def parse_task_state(data: dict) -> AndroidTaskState:
    """Parse an AndroidWorld task descriptor (name + params + app).

    Field names are read defensively (``task`` / ``task_name`` /
    ``name``; ``params`` / ``parameters``; ``app`` / ``package``)
    because the harness's on-disk task files are Python task
    classes, not JSON — the runner must confirm the exact shape
    against the pinned commit before a real run.
    """
    if not isinstance(data, dict):
        raise AndroidWorldError(
            f"an AndroidWorld task must be a dict, got {type(data).__name__}"
        )
    task = data.get("task", data.get("task_name", data.get("name", "")))
    if not isinstance(task, str) or not task.strip():
        raise AndroidWorldError(f"task descriptor needs a task name: {data!r:.120}")
    params = data.get("params", data.get("parameters", {}))
    if not isinstance(params, dict):
        raise AndroidWorldError(f"task {task}: 'params' must be a dict")
    app = data.get("app", data.get("package", ""))
    return AndroidTaskState(
        task=task.strip(),
        params=dict(params),
        app=str(app or ""),
        raw=dict(data),
    )


def parse_task_result(data: dict) -> dict:
    """Parse one AndroidWorld task outcome defensively.

    Accepts ``is_successful`` / ``successful`` / ``success`` for the
    verdict and ``steps`` / ``n_steps`` for the step count. A row
    without any verdict field is an error, not a failure — the
    runner must not guess whether the task passed.
    """
    if not isinstance(data, dict):
        raise AndroidWorldError(
            f"an AndroidWorld result must be a dict, got {type(data).__name__}"
        )
    verdict = data.get("is_successful", data.get("successful", data.get("success")))
    if not isinstance(verdict, bool):
        raise AndroidWorldError(f"result needs a boolean success verdict: {data!r:.120}")
    task = data.get("task", data.get("task_name", ""))
    steps = data.get("steps", data.get("n_steps", 0))
    return {
        "task": str(task or ""),
        "is_successful": verdict,
        "steps": int(steps) if isinstance(steps, int) else 0,
    }


#: Peter Android voice commands (trigger phrases in
#: ``android/pa_commands.py``) mapped to AndroidWorld task
#: families. Deliberately tiny: only the mapping that can be
#: grounded in a task name the harness README itself prints.
#: ``"set a timer"`` is a real Peter trigger; the README's verified
#: Clock example is ``ClockStopWatchRunning`` — a stopwatch, not a
#: timer — so the family is Clock and the exact timer task must be
#: confirmed from the suite at run time. Every other Peter Android
#: command is unmapped: Peter's link check, for example, never
#: opens the link, so it cannot become a browser task.
PETER_COMMAND_TO_TASK_FAMILY = {
    "set a timer": {
        "family": "Clock",
        "verified_example_task": "ClockStopWatchRunning",
        "note": "family only — confirm the exact timer task from the suite",
    },
}


def peter_command_to_task_family(command: str) -> dict:
    """Map a Peter Android voice command to an AndroidWorld family.

    Returns ``{"mapped": True, "family": ..., ...}`` for the
    commands in :data:`PETER_COMMAND_TO_TASK_FAMILY`, else
    ``{"mapped": False, "reason": ...}`` — never a guessed family.
    """
    key = (command or "").strip().lower()
    entry = PETER_COMMAND_TO_TASK_FAMILY.get(key)
    if entry is None:
        return {
            "mapped": False,
            "reason": (
                f"Peter Android command {command!r} has no verified "
                "AndroidWorld task family mapping"
            ),
        }
    return {"mapped": True, "command": key, **entry}


def summarize_results(results: list[dict]) -> dict:
    """Success rate over per-task ``{"task": ..., "is_successful": bool}`` rows.

    Pure arithmetic over caller-supplied rows — it never invents
    rows. Raises :class:`AndroidWorldError` on an empty list or a
    row without a boolean verdict.
    """
    if not results:
        raise AndroidWorldError("cannot summarize zero AndroidWorld results")
    passed = 0
    for row in results:
        parsed = parse_task_result(row)
        passed += 1 if parsed["is_successful"] else 0
    total = len(results)
    return {
        "benchmark": "androidworld",
        "tasks_run": total,
        "passed": passed,
        "failed": total - passed,
        "success_rate": passed / total,
    }

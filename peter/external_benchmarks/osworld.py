"""OSWorld adapter (PETER 5.0 Section 11, item 11.3).

Maps Peter's desktop automation (:mod:`peter.computer.desktop`)
and agent-loop steps (:class:`peter.agent.AgentStep`) onto
OSWorld's action space, and validates every action before it could
reach a VM. Pure interface/mapping code: the VM is mocked — there
is no desktop VM in this environment (no KVM, no hypervisor, no
Docker), so nothing here executes an action anywhere.

Action vocabulary follows the OSWorld paper and the harness
``desktop_env`` README (PyAutoGUI mouse/keyboard actions plus the
``screenshot`` / ``wait`` / ``done`` / ``fail`` meta-actions).
Re-verify the exact vocabulary against the pinned commit at run
time — see ``docs/external-benchmarks/osworld-setup.md``.

Coordinates are absolute pixels on the guest screen. OSWorld's
default Ubuntu VM is 1920x1080; any other guest resolution must be
passed explicitly — an action is never silently rescaled.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Official harness (NeurIPS 2024). Apache-2.0.
OSWORLD_REPO = "https://github.com/xlang-ai/OSWorld"
OSWORLD_COMMIT = "98c0c7082d428ab7c713446b7e740b9c502374d9"
OSWORLD_LICENSE = "Apache-2.0"
OSWORLD_TASK_COUNT = 369
OSWORLD_PAPER = "https://arxiv.org/abs/2404.07972"

#: Default guest screen of the OSWorld Ubuntu VM (pixels).
DEFAULT_SCREEN_WIDTH = 1920
DEFAULT_SCREEN_HEIGHT = 1080

#: Longest a single task may run in the harness (steps).
DEFAULT_MAX_STEPS = 15

#: OSWorld action vocabulary (paper §3 + desktop_env README).
ACTION_TYPES = (
    "mouse_move",
    "click",
    "right_click",
    "double_click",
    "middle_click",
    "scroll",
    "type",
    "press",
    "hotkey",
    "key_down",
    "key_up",
    "screenshot",
    "wait",
    "done",
    "fail",
)

#: Actions that need a screen coordinate.
_COORD_ACTIONS = (
    "mouse_move", "click", "right_click", "double_click", "middle_click",
)

#: Mouse buttons the harness accepts for ``click``.
MOUSE_BUTTONS = ("left", "right", "middle")

#: Scroll directions.
SCROLL_DIRECTIONS = ("up", "down", "left", "right")

#: Observation types ``DesktopEnv`` accepts (README quickstart).
OBSERVATION_TYPES = ("screenshot", "accessibility_tree", "screenshot+accessibility_tree")


class OSWorldError(ValueError):
    """Bad action dict, out-of-bounds coordinate, or bad observation."""


@dataclass(frozen=True)
class OSWorldAction:
    """One validated OSWorld action, ready to send to ``DesktopEnv``."""

    kind: str
    x: int | None = None
    y: int | None = None
    text: str | None = None
    keys: tuple[str, ...] = ()
    button: str = "left"
    scroll_direction: str | None = None
    scroll_amount: int | None = None
    duration_ms: int | None = None
    reason: str = ""

    def validate(
        self,
        screen_width: int = DEFAULT_SCREEN_WIDTH,
        screen_height: int = DEFAULT_SCREEN_HEIGHT,
    ) -> None:
        """Raise :class:`OSWorldError` when the action is not sendable."""
        if self.kind not in ACTION_TYPES:
            raise OSWorldError(f"unknown OSWorld action: {self.kind!r}")
        if self.kind in _COORD_ACTIONS:
            if self.x is None or self.y is None:
                raise OSWorldError(f"{self.kind} needs x and y coordinates")
            if not isinstance(self.x, int) or not isinstance(self.y, int):
                raise OSWorldError(f"{self.kind} coordinates must be integers")
            if isinstance(self.x, bool) or isinstance(self.y, bool):
                raise OSWorldError(f"{self.kind} coordinates must be integers")
            if not (0 <= self.x < screen_width and 0 <= self.y < screen_height):
                raise OSWorldError(
                    f"{self.kind} ({self.x}, {self.y}) is outside the "
                    f"{screen_width}x{screen_height} guest screen"
                )
        if self.kind == "click" and self.button not in MOUSE_BUTTONS:
            raise OSWorldError(f"click button must be one of {MOUSE_BUTTONS}")
        if self.kind == "type" and not (self.text or "").strip():
            raise OSWorldError("type needs non-empty text")
        if self.kind in ("press", "key_down", "key_up") and not self.keys:
            raise OSWorldError(f"{self.kind} needs at least one key")
        if self.kind == "hotkey" and len(self.keys) < 2:
            raise OSWorldError("hotkey needs at least two keys (e.g. ctrl+l)")
        if self.kind == "scroll":
            if self.scroll_direction not in SCROLL_DIRECTIONS:
                raise OSWorldError(
                    f"scroll direction must be one of {SCROLL_DIRECTIONS}"
                )
            if self.scroll_amount is None or self.scroll_amount <= 0:
                raise OSWorldError("scroll needs a positive scroll_amount")
        if self.kind == "wait":
            if self.duration_ms is None or self.duration_ms < 0:
                raise OSWorldError("wait needs a non-negative duration_ms")
        if self.kind == "fail" and not self.reason.strip():
            raise OSWorldError("fail needs a reason")

    def to_dict(self) -> dict:
        """Plain dict form, as handed to the harness."""
        data: dict = {"action": self.kind}
        if self.x is not None:
            data["x"] = self.x
        if self.y is not None:
            data["y"] = self.y
        if self.text is not None:
            data["text"] = self.text
        if self.keys:
            data["keys"] = list(self.keys)
        if self.kind == "click":
            data["button"] = self.button
        if self.scroll_direction is not None:
            data["direction"] = self.scroll_direction
        if self.scroll_amount is not None:
            data["amount"] = self.scroll_amount
        if self.duration_ms is not None:
            data["duration_ms"] = self.duration_ms
        if self.reason:
            data["reason"] = self.reason
        return data


def parse_action(data: dict) -> OSWorldAction:
    """Parse and validate one action dict.

    Accepts the harness's own shape (``{"action": "click", "x":..,
    "y":..}``) and Peter's desktop-call shape
    (``{"function": "click", ...}``). Raises
    :class:`OSWorldError` on anything malformed or out of bounds.
    """
    if not isinstance(data, dict):
        raise OSWorldError(f"an OSWorld action must be a dict, got {type(data).__name__}")
    kind = str(data.get("action", data.get("function", ""))).strip()
    if not kind:
        raise OSWorldError(f"action dict needs 'action' or 'function': {data!r:.120}")
    keys = data.get("keys", data.get("key", []))
    if isinstance(keys, str):
        keys = [keys]
    action = OSWorldAction(
        kind=kind,
        x=data.get("x"),
        y=data.get("y"),
        text=data.get("text"),
        keys=tuple(str(key) for key in (keys or [])),
        button=str(data.get("button", "left")),
        scroll_direction=data.get("direction", data.get("scroll_direction")),
        scroll_amount=data.get("amount", data.get("scroll_amount")),
        duration_ms=data.get("duration_ms", data.get("duration")),
        reason=str(data.get("reason", "") or ""),
    )
    action.validate(
        screen_width=int(data.get("screen_width", DEFAULT_SCREEN_WIDTH)),
        screen_height=int(data.get("screen_height", DEFAULT_SCREEN_HEIGHT)),
    )
    return action


#: Peter desktop functions -> OSWorld action kinds. The mapping is
#: by function name only; arguments are translated by
#: :func:`desktop_call_to_action`.
DESKTOP_FUNCTION_MAP = {
    "click": "click",
    "move_mouse": "mouse_move",
    "type_text": "type",
    "press_key": "press",
    "screenshot": "screenshot",
    "list_windows": "screenshot",
    "focus_window": "click",
    "launch_app": "hotkey",
}


def desktop_call_to_action(function: str, args: dict | None = None) -> OSWorldAction:
    """Translate one :mod:`peter.computer.desktop` call to OSWorld.

    Only the calls with a real counterpart are mapped; the rest
    raise :class:`OSWorldError` naming the gap instead of guessing:

    - ``click(x, y)`` -> ``click`` at the same coordinates.
    - ``move_mouse(x, y)`` -> ``mouse_move``.
    - ``type_text(text)`` -> ``type`` (text only — Peter never
      types a password through this path; see ``vision.NEVER_PROPOSE``).
    - ``press_key(key)`` -> ``press``.
    - ``screenshot()`` -> ``screenshot`` (observation request).
    - ``list_windows()`` -> ``screenshot`` (the runner reads window
      titles from the accessibility tree instead; there is no
      list-windows action in OSWorld).
    - ``focus_window(title)`` / ``launch_app(name)`` have no
      coordinate-free counterpart: they need a click on a launcher
      icon or a hotkey, which only the runner — which sees the
      screen — can choose. They raise, with the reason.
    """
    args = dict(args or {})
    if function == "click":
        action = OSWorldAction(kind="click", x=args.get("x"), y=args.get("y"),
                               button=str(args.get("button", "left")))
    elif function == "move_mouse":
        action = OSWorldAction(kind="mouse_move", x=args.get("x"), y=args.get("y"))
    elif function == "type_text":
        action = OSWorldAction(kind="type", text=args.get("text"))
    elif function == "press_key":
        key = args.get("key", "")
        action = OSWorldAction(kind="press", keys=(str(key),) if key else ())
    elif function == "screenshot":
        action = OSWorldAction(kind="screenshot")
    elif function == "list_windows":
        action = OSWorldAction(kind="screenshot")
    elif function in ("focus_window", "launch_app"):
        raise OSWorldError(
            f"peter.computer.desktop.{function} has no coordinate-free "
            "OSWorld counterpart: the runner must click the window or "
            "launcher icon it sees on screen (see "
            "docs/external-benchmarks/osworld-setup.md §adapter gaps)"
        )
    else:
        raise OSWorldError(
            f"peter.computer.desktop.{function} is not mapped to OSWorld "
            f"(mapped: {sorted(DESKTOP_FUNCTION_MAP)})"
        )
    action.validate(
        screen_width=int(args.get("screen_width", DEFAULT_SCREEN_WIDTH)),
        screen_height=int(args.get("screen_height", DEFAULT_SCREEN_HEIGHT)),
    )
    return action


def observation_request(
    observation_type: str = "screenshot+accessibility_tree",
) -> dict:
    """The observation a Peter run asks ``DesktopEnv`` for.

    Peter grounds from the screenshot (via
    :mod:`peter.computer.vision`) and the accessibility tree
    (window titles, element labels). Either half alone is allowed,
    but the combined observation is the default.
    """
    if observation_type not in OBSERVATION_TYPES:
        raise OSWorldError(
            f"observation_type must be one of {OBSERVATION_TYPES}"
        )
    return {"observation_type": observation_type}


def observation_to_peter_input(obs: dict) -> dict:
    """Pull the pieces Peter needs out of a ``DesktopEnv`` observation.

    Returns ``{"screenshot": <path or bytes-ref>, "accessibility_tree":
    <text>}`` — either key may be absent, but an observation with
    neither is an error, not an empty screen.
    """
    if not isinstance(obs, dict):
        raise OSWorldError(f"an OSWorld observation must be a dict, got {type(obs).__name__}")
    screenshot = obs.get("screenshot", obs.get("screenshot_path"))
    tree = obs.get("accessibility_tree", obs.get("a11y_tree", ""))
    if screenshot is None and not (isinstance(tree, str) and tree.strip()):
        raise OSWorldError(
            "observation has neither a screenshot nor an accessibility tree"
        )
    return {"screenshot": screenshot, "accessibility_tree": tree or ""}


def validate_trajectory(
    actions: list[OSWorldAction],
    max_steps: int = DEFAULT_MAX_STEPS,
) -> dict:
    """Check a whole planned trajectory before it runs.

    Every action must validate, and the step count must fit the
    harness budget. Returns a summary; raises
    :class:`OSWorldError` on the first problem.
    """
    if max_steps <= 0:
        raise OSWorldError("max_steps must be positive")
    if len(actions) > max_steps:
        raise OSWorldError(
            f"trajectory has {len(actions)} steps, over the {max_steps}-step budget"
        )
    kinds = [action.kind for action in actions]
    for action in actions:
        action.validate()
    return {
        "steps": len(actions),
        "max_steps": max_steps,
        "kinds": kinds,
        "ends_with_done_or_fail": bool(kinds) and kinds[-1] in ("done", "fail"),
    }


def summarize_results(results: list[dict]) -> dict:
    """Success rate over per-task ``{"task_id": ..., "passed": bool}`` rows.

    Pure arithmetic over caller-supplied rows — it never invents
    rows. Raises :class:`OSWorldError` on an empty list or a row
    without a boolean ``passed``.
    """
    if not results:
        raise OSWorldError("cannot summarize zero OSWorld results")
    passed = 0
    for row in results:
        if not isinstance(row, dict) or not isinstance(row.get("passed"), bool):
            raise OSWorldError(f"each result needs a boolean 'passed': {row!r:.120}")
        passed += 1 if row["passed"] else 0
    total = len(results)
    return {
        "benchmark": "osworld",
        "tasks_run": total,
        "passed": passed,
        "failed": total - passed,
        "success_rate": passed / total,
    }

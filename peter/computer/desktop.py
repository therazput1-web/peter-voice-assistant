"""Desktop control interface (PETER 4.0, Phase 3, item 3B.6).

Window listing/focus and keyboard/mouse actions, through platform
backends that are imported only if they are installed. This VM is
headless (no ``DISPLAY``), so every
function here returns a clean ``{"ok": False, "available": False,
"error": "not available in this environment: ..."}`` result there
instead of crashing or pretending an action happened.

On a real desktop the same calls go through the backend:

- Windows / macOS / Linux with a display: ``pyautogui`` for
  keyboard/mouse, ``pygetwindow`` for window listing/focus.
- Linux without a display server, or any machine without those
  packages: every action reports unavailable with the reason.

No destructive action (close/kill a window) runs without an explicit
``confirm=True`` argument — calling it without confirmation returns an
error and does nothing. Nothing here is tested against a real GUI in
this VM; see ``docs/computer-automation.md`` and
``tests/test_computer_desktop.py`` (mocked backend only).
"""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import subprocess
import sys

#: Result returned when no desktop backend can run here.
NOT_AVAILABLE = "not available in this environment"

#: Backends tried, in order, for keyboard/mouse actions.
KEYBOARD_BACKENDS = ("pyautogui",)

#: Backends tried, in order, for window listing/focus.
WINDOW_BACKENDS = ("pygetwindow",)


def _has_display() -> bool:
    """True when the platform plausibly has a GUI session."""
    system = platform.system()
    if system == "Windows":
        return True
    if system == "Darwin":
        return True
    # Linux / other Unix: a display server must be advertised.
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _find_backend(names: tuple[str, ...]) -> str | None:
    """First importable backend name, or ``None``."""
    for name in names:
        if importlib.util.find_spec(name) is not None:
            return name
    return None


def desktop_status() -> dict:
    """Report what desktop control can do in this environment.

    Always succeeds (``ok`` is True) — it describes capability, it
    does not perform an action. ``available`` is True only when a
    display is present *and* at least one backend is installed.
    """
    keyboard = _find_backend(KEYBOARD_BACKENDS)
    windows = _find_backend(WINDOW_BACKENDS)
    display = _has_display()
    available = bool(display and (keyboard or windows))
    reasons: list[str] = []
    if not display:
        reasons.append("no display (DISPLAY/WAYLAND_DISPLAY unset)")
    if keyboard is None:
        reasons.append("pyautogui is not installed")
    if windows is None:
        reasons.append("pygetwindow is not installed")
    return {
        "ok": True,
        "available": available,
        "platform": platform.system(),
        "has_display": display,
        "keyboard_backend": keyboard,
        "window_backend": windows,
        "reasons": reasons,
    }


def _unavailable(action: str) -> dict:
    """Standard failure result for an action that cannot run here."""
    status = desktop_status()
    detail = "; ".join(status["reasons"]) or "no backend available"
    return {
        "ok": False,
        "available": False,
        "action": action,
        "error": f"{NOT_AVAILABLE}: {detail}",
    }


def _keyboard() -> object | None:
    """The keyboard/mouse backend module, or ``None``.

    The import is guarded and local: importing this module never
    fails just because ``pyautogui`` is missing, and a backend that
    raises at import time (e.g. no X server) is treated as absent.
    """
    if not _has_display():
        return None
    name = _find_backend(KEYBOARD_BACKENDS)
    if name is None:
        return None
    try:
        import pyautogui  # noqa: F401  (guarded optional import)

        return pyautogui
    except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
        # Import-time backend failure = unavailable.
        return None


def _windows() -> object | None:
    """The window backend module, or ``None`` (same guarding as above)."""
    if not _has_display():
        return None
    name = _find_backend(WINDOW_BACKENDS)
    if name is None:
        return None
    try:
        import pygetwindow  # noqa: F401  (guarded optional import)

        return pygetwindow
    except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
        # Import-time backend failure = unavailable.
        return None


def list_windows() -> dict:
    """List open window titles.

    Returns ``{"ok": True, "windows": [{"title": ...}, ...]}`` on a
    real desktop, or the standard unavailable result headless.
    """
    backend = _windows()
    if backend is None:
        return _unavailable("list_windows")
    try:
        titles = backend.getAllTitles()  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "list_windows",
                "error": f"window backend failed: {exc}"}
    return {"ok": True, "available": True,
            "windows": [{"title": t} for t in titles if t]}


def focus_window(title: str) -> dict:
    """Bring the window whose title contains ``title`` to the front.

    Matching is case-insensitive substring matching on the title.
    Returns ``ok: False`` (not a crash) when no window matches.
    """
    if not title or not title.strip():
        return {"ok": False, "available": True, "action": "focus_window",
                "error": "a window title is required"}
    backend = _windows()
    if backend is None:
        return _unavailable("focus_window")
    try:
        matches = backend.getWindowsWithTitle(title)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "focus_window",
                "error": f"window backend failed: {exc}"}
    if not matches:
        return {"ok": False, "available": True, "action": "focus_window",
                "error": f"no window matching {title!r}"}
    try:
        matches[0].activate()
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "focus_window",
                "error": f"could not focus window: {exc}"}
    return {"ok": True, "available": True, "title": matches[0].title}


def close_window(title: str, confirm: bool = False) -> dict:
    """Close the window whose title contains ``title``.

    Destructive: refuses to act unless ``confirm=True`` is passed
    explicitly. Without confirmation nothing is closed and the
    result explains that confirmation is required.
    """
    if not confirm:
        return {"ok": False, "available": True, "action": "close_window",
                "error": "confirmation required: pass confirm=True to "
                f"close a window matching {title!r}"}
    if not title or not title.strip():
        return {"ok": False, "available": True, "action": "close_window",
                "error": "a window title is required"}
    backend = _windows()
    if backend is None:
        return _unavailable("close_window")
    try:
        matches = backend.getWindowsWithTitle(title)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "close_window",
                "error": f"window backend failed: {exc}"}
    if not matches:
        return {"ok": False, "available": True, "action": "close_window",
                "error": f"no window matching {title!r}"}
    try:
        matches[0].close()
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "close_window",
                "error": f"could not close window: {exc}"}
    return {"ok": True, "available": True, "title": matches[0].title}


def type_text(text: str, interval: float = 0.0) -> dict:
    """Type ``text`` at the current focus (keyboard backend).

    ``interval`` is the per-character delay in seconds; negative
    values are rejected. Nothing is typed when no backend exists.
    """
    if interval < 0:
        return {"ok": False, "available": True, "action": "type_text",
                "error": "interval must not be negative"}
    backend = _keyboard()
    if backend is None:
        return _unavailable("type_text")
    try:
        backend.typewrite(text, interval=interval)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "type_text",
                "error": f"keyboard backend failed: {exc}"}
    return {"ok": True, "available": True, "typed_chars": len(text)}


def press_key(key: str) -> dict:
    """Press a single key (e.g. ``"enter"``, ``"tab"``, ``"esc"``)."""
    if not key or not key.strip():
        return {"ok": False, "available": True, "action": "press_key",
                "error": "a key name is required"}
    backend = _keyboard()
    if backend is None:
        return _unavailable("press_key")
    try:
        backend.press(key.strip().lower())  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "press_key",
                "error": f"keyboard backend failed: {exc}"}
    return {"ok": True, "available": True, "key": key.strip().lower()}


def _valid_coord(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def click(x: int, y: int, button: str = "left") -> dict:
    """Click at screen coordinates ``(x, y)``.

    Coordinates must be non-negative integers; ``button`` is
    ``"left"``, ``"right"`` or ``"middle"``. Out-of-range or
    negative coordinates are rejected before touching any backend.
    """
    if not _valid_coord(x) or not _valid_coord(y):
        return {"ok": False, "available": True, "action": "click",
                "error": "x and y must be non-negative integers"}
    if button not in ("left", "right", "middle"):
        return {"ok": False, "available": True, "action": "click",
                "error": "button must be left, right or middle"}
    backend = _keyboard()
    if backend is None:
        return _unavailable("click")
    try:
        backend.click(x, y, button=button)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "click",
                "error": f"mouse backend failed: {exc}"}
    return {"ok": True, "available": True, "x": x, "y": y, "button": button}


def move_mouse(x: int, y: int) -> dict:
    """Move the pointer to ``(x, y)`` without clicking."""
    if not _valid_coord(x) or not _valid_coord(y):
        return {"ok": False, "available": True, "action": "move_mouse",
                "error": "x and y must be non-negative integers"}
    backend = _keyboard()
    if backend is None:
        return _unavailable("move_mouse")
    try:
        backend.moveTo(x, y)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "move_mouse",
                "error": f"mouse backend failed: {exc}"}
    return {"ok": True, "available": True, "x": x, "y": y}


def screenshot(path: str | None = None) -> dict:
    """Take a screenshot (backend only; headless = unavailable).

    ``path`` is where to save the image when a backend exists; it is
    ignored when no backend exists. Returns the path on success.
    """
    backend = _keyboard()
    if backend is None:
        return _unavailable("screenshot")
    try:
        image = backend.screenshot()  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the backend is an optional third-party module (pyautogui/pygetwindow, may not be installed); its exception taxonomy is external, so ANY backend failure is a result dict
        return {"ok": False, "available": False, "action": "screenshot",
                "error": f"screenshot failed: {exc}"}
    if path:
        try:
            image.save(path)
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            return {"ok": False, "available": True, "action": "screenshot",
                    "error": f"could not save screenshot: {exc}"}
        return {"ok": True, "available": True, "path": path}
    return {"ok": True, "available": True, "path": None}


def python_version() -> str:
    """Python version, for diagnostics (always available)."""
    return sys.version.split()[0]


def launch_app(name: str) -> dict:
    """Launch an application by executable name (Phase 3, 3B.6/G20).

    ``name`` must be an executable on ``PATH`` (e.g. ``"notepad"``,
    ``"code"``, ``"firefox"``) — it is resolved with
    :func:`shutil.which` and started with :func:`subprocess.Popen`
    and no shell, so no shell metacharacters can smuggle a command
    in. The process is detached (``start_new_session=True``) so it
    outlives Peter. Returns the PID on success.
    """
    if not name or not name.strip():
        return {"ok": False, "available": True, "action": "launch_app",
                "error": "an application name is required"}
    target = shutil.which(name.strip())
    if target is None:
        return {"ok": False, "available": True, "action": "launch_app",
                "error": f"no application named {name.strip()!r} on PATH"}
    try:
        proc = subprocess.Popen([target],  # noqa: S603 — resolved path, no shell
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except OSError as exc:
        return {"ok": False, "available": True, "action": "launch_app",
                "error": f"could not launch {name.strip()!r}: {exc}"}
    return {"ok": True, "available": True, "app": name.strip(),
            "path": target, "pid": proc.pid}


def list_processes() -> dict:
    """List running processes (name + PID) via ``psutil``.

    Always available when ``psutil`` is installed (it is a shipped
    dependency); otherwise an honest unavailable result. No process
    is touched — this is read-only.
    """
    try:
        import psutil
    except ImportError:
        return {"ok": False, "available": False, "action": "list_processes",
                "error": "psutil is not installed"}
    processes = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            info = proc.info
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            # A process may exit mid-scan.
            continue
        processes.append({"pid": info["pid"], "name": info.get("name") or ""})
    processes.sort(key=lambda p: (p["name"].lower(), p["pid"]))
    return {"ok": True, "available": True, "processes": processes}


def kill_process(pid: int, confirm: bool = False) -> dict:
    """Terminate a process by PID (Phase 3, 3B.6; destructive).

    Refuses without an explicit ``confirm=True`` — same gate as
    :func:`close_window`. ``pid`` must be a positive integer, and
    Peter never kills its own process. Returns ``ok: False`` (not a
    crash) when the PID does not exist.
    """
    if not confirm:
        return {"ok": False, "available": True, "action": "kill_process",
                "error": "confirmation required: pass confirm=True to "
                f"terminate process {pid}"}
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return {"ok": False, "available": True, "action": "kill_process",
                "error": "pid must be a positive integer"}
    if pid == os.getpid():
        return {"ok": False, "available": True, "action": "kill_process",
                "error": "refusing to terminate Peter itself"}
    try:
        import psutil
    except ImportError:
        return {"ok": False, "available": False, "action": "kill_process",
                "error": "psutil is not installed"}
    try:
        proc = psutil.Process(pid)
        name = proc.name()
        proc.terminate()
        proc.wait(timeout=5)
    except psutil.NoSuchProcess:
        return {"ok": False, "available": True, "action": "kill_process",
                "error": f"no process with pid {pid}"}
    except psutil.TimeoutExpired:
        return {"ok": False, "available": True, "action": "kill_process",
                "error": f"process {pid} did not terminate in time"}
    except psutil.AccessDenied:
        return {"ok": False, "available": True, "action": "kill_process",
                "error": f"permission denied terminating process {pid}"}
    return {"ok": True, "available": True, "pid": pid, "name": name}

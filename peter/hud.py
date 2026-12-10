"""Tkinter HUD dashboard (laptop only, standard library only).

A small window showing Peter's status, the last command heard, and the
time, with quick buttons. The window runs its mainloop in a daemon thread
so the voice loop keeps working. Returns False when no display is
available (e.g. a headless machine) instead of crashing.
"""

from __future__ import annotations

import datetime
import logging
import threading
import time

log = logging.getLogger(__name__)


def build_hud_text(status: str, last_command: str) -> dict:
    """The lines the HUD shows (pure, so it is easy to test)."""
    now = datetime.datetime.now().strftime("%I:%M %p, %A %d %B %Y")
    return {
        "title": "Peter — voice assistant",
        "status": f"Status: {status}",
        "last_command": f"Last command: {last_command or '—'}",
        "time": f"Time: {now}",
    }


def show_hud(assistant) -> bool:
    """Open the HUD window in a background thread. False when impossible."""
    try:
        import tkinter as tk
    except ImportError:
        log.warning("tkinter is not available; HUD disabled.")
        return False

    started = threading.Event()
    failed = threading.Event()

    def _run() -> None:
        try:
            root = tk.Tk()
        except (tk.TclError, RuntimeError, OSError):
            log.warning("Could not open a window (no display); HUD disabled.")
            failed.set()
            return
        root.title("Peter")
        root.geometry("360x220")
        root.resizable(False, False)

        status_var = tk.StringVar(value="Status: Running")
        command_var = tk.StringVar(value="Last command: —")
        time_var = tk.StringVar(value="")

        tk.Label(root, text="Peter — voice assistant", font=("Segoe UI", 13, "bold")).pack(pady=8)
        tk.Label(root, textvariable=status_var).pack(anchor="w", padx=16)
        tk.Label(root, textvariable=command_var).pack(anchor="w", padx=16)
        tk.Label(root, textvariable=time_var).pack(anchor="w", padx=16)

        buttons = tk.Frame(root)
        buttons.pack(pady=12)
        tk.Button(
            buttons, text="Time",
            command=lambda: assistant.handle("what is the time"),
        ).pack(side="left", padx=4)
        tk.Button(
            buttons, text="Joke",
            command=lambda: assistant.handle("tell me a joke"),
        ).pack(side="left", padx=4)
        tk.Button(
            buttons, text="Stop Peter",
            command=lambda: _stop(assistant, root),
        ).pack(side="left", padx=4)

        def _refresh() -> None:
            text = build_hud_text("Running", getattr(assistant, "last_command", ""))
            status_var.set(text["status"])
            command_var.set(text["last_command"])
            time_var.set(text["time"])
            root.after(1000, _refresh)

        _refresh()
        started.set()
        root.mainloop()

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    # Poll both events: the old started.wait(timeout=5) waited the
    # full 5 s even after the thread had already failed (headless
    # machine), so "show dashboard" took 5 s to answer. Stop as
    # soon as either event fires; the 5 s cap is preserved.
    deadline = time.monotonic() + 5
    while not started.is_set() and not failed.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        started.wait(timeout=min(remaining, 0.05))
    return started.is_set() and not failed.is_set()


def _stop(assistant, root) -> None:
    assistant.stop_requested = True
    try:
        root.destroy()
    except Exception:  # noqa: BLE001 - DELIBERATE broad: window cleanup must never raise
        pass

"""Emergency stop (Phase 1, S5.11 / 3F.45).

A big red button for the assistant itself: while engaged, Peter
refuses to start any new action ("Emergency stop is on — say
'emergency resume' to turn it back on"). The flag is a file under
``~/.peter/`` so it survives restarts and works even when the
assistant is not running (``python main.py emergency-stop``).

Engaging never deletes anything and never cancels anything already
running — it only blocks NEW actions.
"""

from __future__ import annotations

import os
import time

STOP_FILENAME = "emergency_stop"


def stop_path() -> str:
    override = os.environ.get("PETER_EMERGENCY_STOP_FILE")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), ".peter", STOP_FILENAME)


def is_engaged() -> bool:
    return os.path.exists(stop_path())


def engage(reason: str = "") -> str:
    """Engage the emergency stop; returns the flag path."""
    path = stop_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"engaged at {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        if reason:
            f.write(f"reason: {reason}\n")
    return path


def disengage() -> bool:
    """Disengage; True when a stop was actually in place."""
    path = stop_path()
    if os.path.exists(path):
        os.remove(path)
        return True
    return False

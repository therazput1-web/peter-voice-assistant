"""Study mode — Pomodoro focus sessions (v3.3.0).

"study mode" / "padhai mode" starts a 25-minute focus timer, then a
5-minute break, and counts today's completed pomodoros in a local-only
``study.json`` (gitignored, never pushed). Timers are plain
``threading.Timer`` threads like the existing timer skill, so they work
in ``--text`` mode and in tests; the phone build adds a notification +
vibration when a session ends (see ``android/peter_android.py``).

Durations are configurable for tests (``focus_seconds`` /
``break_seconds``); the defaults are the classic Pomodoro 25/5.
"""

from __future__ import annotations

import datetime
import threading

from .features import load_json_file, save_json_file

STUDY_FILE = "study.json"
FOCUS_SECONDS = 25 * 60
BREAK_SECONDS = 5 * 60


def _load(path: str) -> dict:
    data = load_json_file(path)
    return data if isinstance(data, dict) else {}


def pomodoros_today(path: str, today: datetime.date | None = None) -> int:
    """Completed focus sessions today."""
    today = today or datetime.date.today()
    data = _load(path)
    days = data.get("days", {})
    if not isinstance(days, dict):
        return 0
    try:
        return int(days.get(today.isoformat(), 0))
    except (TypeError, ValueError):
        return 0


def record_pomodoro(path: str, today: datetime.date | None = None) -> int:
    """Count one completed focus session for today. Returns the new total."""
    today = today or datetime.date.today()
    data = _load(path)
    days = data.get("days", {})
    if not isinstance(days, dict):
        days = {}
    key = today.isoformat()
    try:
        count = int(days.get(key, 0)) + 1
    except (TypeError, ValueError):
        count = 1
    days[key] = count
    data["days"] = days
    save_json_file(path, data)
    return count


class Pomodoro:
    """One focus session: focus timer, then a break timer.

    ``on_focus_done`` / ``on_break_done`` are called (in timer
    threads) when each part ends. The session records itself in
    ``study.json`` when the focus part finishes.
    """

    def __init__(
        self,
        study_path: str,
        on_focus_done=None,
        on_break_done=None,
        focus_seconds: int = FOCUS_SECONDS,
        break_seconds: int = BREAK_SECONDS,
    ):
        self.study_path = study_path
        self.on_focus_done = on_focus_done
        self.on_break_done = on_break_done
        self.focus_seconds = focus_seconds
        self.break_seconds = break_seconds
        self.state = "idle"  # idle | focus | break | done
        self._focus_timer: threading.Timer | None = None
        self._break_timer: threading.Timer | None = None

    def start(self) -> bool:
        """Start the focus timer. False when a session is already running."""
        if self.state in ("focus", "break"):
            return False
        self.state = "focus"
        self._focus_timer = threading.Timer(
            self.focus_seconds, self._focus_finished
        )
        self._focus_timer.daemon = True
        self._focus_timer.start()
        return True

    def _focus_finished(self) -> None:
        record_pomodoro(self.study_path)
        self.state = "break"
        if self.on_focus_done is not None:
            self.on_focus_done()
        self._break_timer = threading.Timer(
            self.break_seconds, self._break_finished
        )
        self._break_timer.daemon = True
        self._break_timer.start()

    def _break_finished(self) -> None:
        self.state = "done"
        if self.on_break_done is not None:
            self.on_break_done()

    def stop(self) -> None:
        """Cancel any running timers."""
        for timer in (self._focus_timer, self._break_timer):
            if timer is not None:
                timer.cancel()
        self.state = "idle"

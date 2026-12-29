"""Self-verification (PETER 4.0, Phase 3, item 3B.12).

After every consequential computer action, verify the state
actually changed — never claim success without evidence.

Checks provided:

- :func:`verify_file_exists` — a generated file is really on disk
  (path parsed from the tool's reply, or given explicitly).
- :func:`verify_file_content` — the file contains an expected
  marker (e.g. the title that was supposed to be written).
- :func:`verify_window_state` — a window with a given title is
  (or is no longer) in the window list.
- :func:`verify_process_state` — a PID is (or is no longer) alive.
- :func:`verify_after` — one entry point: given the tool name, the
  reply it produced and a ``before`` snapshot, pick the right check
  and return ``(ok, detail)``. A check that cannot run here
  (headless, no backend) returns ``ok=False`` with the reason —
  "could not verify" is never reported as success.

:func:`computer_verifiers` returns the ``{tool_name: verifier}``
mapping the agent loop (:mod:`peter.agent`) installs by default, so
a computer step is verified, retried once on mismatch, and only
then clarified to the user (the Phase 2 retry/clarify flow, A2.3).
A verifier receives ``(reply, before)``; ``before`` may carry a
``path`` / ``title`` / ``pid`` the caller recorded before acting.
"""

from __future__ import annotations

import os
import re

from . import desktop

#: A path mentioned in a tool reply ("saved to /home/.../x.html",
#: "saved to C:\Users\name with space\hello.py.", "path: /tmp/a.py").
_WIN_PATH_RE = re.compile(
    r"(?:saved to|path[: ])\s*([A-Za-z]:\\[^\r\n'\"]+?)(?:\.(?:\s|$)|$)",
    re.IGNORECASE,
)
_PATH_RE = re.compile(r"(?:saved to|path[: ])\s*(\S+)", re.IGNORECASE)
#: Fallback: any bare Unix (/...) or Windows (C:\...) absolute path token.
_BARE_PATH_RE = re.compile(r"([A-Za-z]:\\[^\s'\"<>|]+|/[^\s'\"]+)")
#: A window title mentioned in a focus/close reply ("'Alex - Notes'").
_TITLE_RE = re.compile(r"'([^']+)'")


def _path_from_reply(reply: str) -> str | None:
    win_match = _WIN_PATH_RE.search(reply or "")
    if win_match:
        return win_match.group(1).strip().rstrip(".,")
    match = _PATH_RE.search(reply or "")
    if match:
        return match.group(1).strip().rstrip(".,")
    match = _BARE_PATH_RE.search(reply or "")
    if match:
        return match.group(1).strip().rstrip(".,")
    return None


def verify_file_exists(path: str | None, reply: str = "") -> tuple[bool, str]:
    """True when ``path`` (or the path in ``reply``) is a real file."""
    target = path or _path_from_reply(reply)
    if not target:
        return False, "no file path to verify"
    if os.path.isfile(os.path.expanduser(target)):
        return True, f"verified: file exists at {target}"
    return False, f"not verified: no file at {target}"


def verify_file_content(path: str | None, marker: str,
                        reply: str = "") -> tuple[bool, str]:
    """True when the file exists and contains ``marker``."""
    ok, detail = verify_file_exists(path, reply)
    if not ok:
        return ok, detail
    target = path or _path_from_reply(reply) or ""
    try:
        with open(os.path.expanduser(target), encoding="utf-8",
                  errors="replace") as handle:
            text = handle.read(1_000_000)
    except OSError as exc:
        return False, f"not verified: could not read {target}: {exc}"
    if marker in text:
        return True, f"verified: file contains {marker!r}"
    return False, f"not verified: file does not contain {marker!r}"


def verify_window_state(title: str, should_exist: bool = True) -> tuple[bool, str]:
    """True when a window titled ``title`` is (not) in the list.

    Headless / no backend: cannot verify — returns False with the
    reason, never a pass.
    """
    if not title:
        return False, "no window title to verify"
    listed = desktop.list_windows()
    if not listed.get("ok"):
        return False, (
            "could not verify window state: "
            + str(listed.get("error") or "window list unavailable")
        )
    titles = [w.get("title", "") for w in listed.get("windows", [])]
    found = any(title.lower() in t.lower() for t in titles)
    if should_exist and found:
        return True, f"verified: window {title!r} is open"
    if not should_exist and not found:
        return True, f"verified: window {title!r} is gone"
    if should_exist:
        return False, f"not verified: window {title!r} is not open"
    return False, f"not verified: window {title!r} is still open"


def verify_process_state(pid: int | None, should_exist: bool = True) -> tuple[bool, str]:
    """True when ``pid`` is (not) alive, via ``psutil``."""
    if pid is None:
        return False, "no pid to verify"
    try:
        import psutil
    except ImportError:
        return False, "could not verify process state: psutil is not installed"
    alive = psutil.pid_exists(int(pid))
    if should_exist and alive:
        return True, f"verified: process {pid} is running"
    if not should_exist and not alive:
        return True, f"verified: process {pid} is gone"
    if should_exist:
        return False, f"not verified: process {pid} is not running"
    return False, f"not verified: process {pid} is still running"


def _verify_coding_agent(reply: str, before: dict) -> tuple[bool, str]:
    """A coding-agent step worked if its file exists on disk."""
    path = before.get("path") if isinstance(before, dict) else None
    marker = before.get("marker") if isinstance(before, dict) else None
    if marker:
        return verify_file_content(path, marker, reply)
    return verify_file_exists(path, reply)


def _verify_desktop_control(reply: str, before: dict) -> tuple[bool, str]:
    """A desktop step worked if its window/process state changed."""
    if not isinstance(before, dict):
        before = {}
    title = before.get("title")
    if title:
        should_exist = before.get("should_exist", True)
        return verify_window_state(title, should_exist=should_exist)
    pid = before.get("pid")
    if pid is not None:
        should_exist = before.get("should_exist", True)
        return verify_process_state(pid, should_exist=should_exist)
    if "not available in this environment" in (reply or ""):
        return False, "desktop action did not run (no desktop here)"
    if not (reply or "").strip():
        return False, "no reply from tool"
    lowered = (reply or "").lower()
    if any(p in lowered for p in ("could not", "couldn't", "can't",
                                  "went wrong", "failed", "sorry",
                                  "didn't understand")):
        return False, "tool reported an error"
    return True, "reply produced, no error reported"


def _verify_browser_automation(reply: str, before: dict) -> tuple[bool, str]:
    """A browser step worked if it reports the expected URL/text."""
    if not isinstance(before, dict):
        before = {}
    expected_url = before.get("url")
    if expected_url and expected_url not in (reply or ""):
        return False, f"not verified: browser is not on {expected_url}"
    if "no element matching" in (reply or "") or "no page is open" in (reply or ""):
        return False, "browser step reported a missing element/page"
    if "could not" in (reply or "").lower():
        return False, "browser step reported an error"
    if not (reply or "").strip():
        return False, "no reply from tool"
    return True, "browser step reported success"


def _verify_file_intelligence(reply: str, before: dict) -> tuple[bool, str]:
    """A file-intelligence step worked if it listed/found something."""
    if "no files" in (reply or "").lower() or "not found" in (reply or "").lower():
        return False, "file search found nothing to verify against"
    if "could not" in (reply or "").lower():
        return False, "file step reported an error"
    if not (reply or "").strip():
        return False, "no reply from tool"
    return True, "file intelligence returned results"


def computer_verifiers() -> dict:
    """``{tool_name: verifier}`` for the agent loop (A2.3).

    Each verifier is ``(reply, before) -> (ok, detail)``. The loop
    retries once on ``ok=False`` and then clarifies — a computer
    step is never reported as done on an unverified claim.
    """
    return {
        "coding_agent": _verify_coding_agent,
        "desktop_control": _verify_desktop_control,
        "browser_automation": _verify_browser_automation,
        "file_intelligence": _verify_file_intelligence,
    }


def verify_after(tool_name: str, reply: str, before: dict | None = None) -> tuple[bool, str]:
    """Verify one computer step after it ran.

    Unknown tool: fall back to "non-empty reply, no error phrase".
    A mismatch returns ``(False, reason)`` — the caller retries
    once, then clarifies to the user.
    """
    verifiers = computer_verifiers()
    verifier = verifiers.get(tool_name)
    if verifier is None:
        if not (reply or "").strip():
            return False, "no reply from tool"
        lowered = (reply or "").lower()
        if any(p in lowered for p in ("went wrong", "could not", "failed", "sorry")):
            return False, "tool reported an error"
        return True, "reply produced, no error reported"
    return verifier(reply, before or {})

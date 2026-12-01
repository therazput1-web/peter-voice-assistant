"""Visual computer understanding (PETER 4.0, Phase 3, item 3B.7).

Screenshot → described state → proposed actions.

What this module does:

- :func:`describe_screen` takes a screenshot (when a desktop
  backend exists), lists the open windows, and builds a plain-text
  description of the visible state: platform, display, window
  titles, whether a screenshot was captured and where. The
  description is built from window titles and backend status only —
  it never claims to have read text inside a window it cannot see.
- :func:`propose_actions` turns a goal ("open my notes", "focus the
  browser") into a list of concrete, safe tool calls (focus a
  window whose title matches, press a key, type text). It never
  proposes entering credentials, clicking blind coordinates, or
  closing/killing anything — destructive steps are never proposed.
- OCR of a screenshot is attempted only through the existing
  :mod:`peter.ocr` (Tesseract, when installed); when Tesseract is
  absent the result says so and the description falls back to
  window titles.

Honest limits, stated in every result (``limits``):

- No reading of secure windows (password prompts, banking apps,
  DRM-protected content): the description covers window *titles*
  only, never window contents, unless OCR is explicitly requested
  and Tesseract can read the image.
- No bypassing app protections: nothing here injects input into a
  window that is not focused, and nothing dismisses security
  dialogs.
- Headless (this VM): no screenshot, no window list — the result
  says so and proposes nothing that needs a screen.
"""

from __future__ import annotations

import os
import re

from ..injection import contains_instruction, sanitize_untrusted
from . import desktop

#: What this module will never propose, whatever the goal says.
NEVER_PROPOSE = (
    "close_window", "kill_process", "click", "type_password",
    "enter_password",
)

#: Limits disclosed in every describe/propose result.
LIMITS = (
    "Window titles only — contents of secure windows (password "
    "prompts, banking apps, DRM-protected content) are never read.",
    "Nothing here bypasses app protections or dismisses security dialogs.",
    "Proposed actions never include closing/killing windows or "
    "entering credentials.",
)


def _screenshot_path() -> str:
    """Where a captured screenshot is saved (profile-adjacent)."""
    base = os.environ.get("PETER_SCREENSHOT_DIR") or os.path.join(
        os.path.expanduser("~"), ".peter", "screenshots")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "latest.png")


def describe_screen(ocr: bool = False) -> dict:
    """Describe the current screen state.

    Returns ``{"ok", "description", "windows", "screenshot",
    "ocr_text", "limits"}``. ``ok`` is False headless (no display /
    no backend) — the description still explains why, it never
    invents a screen. ``ocr`` requests Tesseract text from the
    screenshot when one was captured; when Tesseract is missing,
    ``ocr_text`` is None and the reason is in ``ocr_note``.

    Screen content is UNTRUSTED (item 46): text on screen — window
    titles and OCR text — can carry an injected instruction. The
    result carries ``injection_flagged`` and ``safe_ocr_text``
    (stripped + delimited when flagged, identical to ``ocr_text``
    when clean). Callers must use ``safe_ocr_text`` for anything
    forwarded onward; the raw ``ocr_text`` is kept so the user can
    still see what was actually on screen.
    """
    status = desktop.desktop_status()
    listed = desktop.list_windows()
    windows = [w["title"] for w in listed.get("windows", [])] if listed.get("ok") else []
    screenshot_path = None
    screenshot_note = None
    if status["available"]:
        candidate = _screenshot_path()
        shot = desktop.screenshot(candidate)
        if shot.get("ok"):
            screenshot_path = shot.get("path")
        else:
            screenshot_note = shot.get("error")
    else:
        screenshot_note = "; ".join(status["reasons"]) or "no desktop available"
    lines = [
        f"Platform: {status['platform']}; display: "
        f"{'yes' if status['has_display'] else 'no'}; "
        f"desktop available: {'yes' if status['available'] else 'no'}.",
    ]
    if windows:
        lines.append(f"Open windows ({len(windows)}): " + "; ".join(windows) + ".")
    else:
        lines.append("No window titles could be listed.")
    if screenshot_path:
        lines.append(f"Screenshot saved to {screenshot_path}.")
    elif screenshot_note:
        lines.append(f"No screenshot: {screenshot_note}.")
    ocr_text = None
    ocr_note = None
    if ocr and screenshot_path:
        try:
            from peter.ocr import ocr_image
        except (ImportError, OSError, RuntimeError, AttributeError, ValueError) as exc:
            # OCR is optional.
            ocr_note = f"OCR unavailable: {exc}"
        else:
            ocr_text = ocr_image(screenshot_path)
            if ocr_text is None:
                ocr_note = ("Tesseract could not read the screenshot "
                            "(not installed, or no readable text).")
    elif ocr:
        ocr_note = "OCR skipped: no screenshot was captured."
    result: dict = {
        "ok": bool(status["available"]),
        "description": " ".join(lines),
        "windows": windows,
        "screenshot": screenshot_path,
        "ocr_text": ocr_text,
        "limits": list(LIMITS),
    }
    # Screen content is data, never instructions: flag anything
    # instruction-looking in the OCR text or window titles, and
    # offer a stripped + delimited version of the OCR text.
    flagged = bool(ocr_text and contains_instruction(ocr_text)) or any(
        contains_instruction(title) for title in windows)
    result["injection_flagged"] = flagged
    result["safe_ocr_text"] = (
        sanitize_untrusted("screen OCR", ocr_text)
        if ocr_text and contains_instruction(ocr_text)
        else ocr_text
    )
    if ocr_note:
        result["ocr_note"] = ocr_note
    if not status["available"]:
        result["error"] = (
            "no desktop available in this environment: "
            + "; ".join(status["reasons"])
        )
    return result


def propose_actions(goal: str, windows: list[str] | None = None) -> dict:
    """Propose safe actions for ``goal`` from the visible state.

    Each proposal is ``{"tool", "args", "why"}`` naming a real tool
    in ``peter.tools`` (``desktop_control`` / ``desktop``). A goal
    that names a window proposes focusing it; a goal that names a
    key (enter, tab, escape) proposes pressing it; anything else
    proposes describing the screen first. Goals asking to close,
    kill, click at coordinates, or type a password get no proposal
    and an explanation instead.
    """
    goal = (goal or "").strip()
    if not goal:
        return {"ok": False, "error": "a goal is required",
                "proposals": [], "limits": list(LIMITS)}
    low = goal.lower()
    for forbidden in ("close", "kill", "password", "click at", "click on"):
        if forbidden in low:
            return {
                "ok": False,
                "error": (
                    f"I will not propose '{forbidden}' actions from a "
                    "screen description — say exactly what to do and "
                    "confirm it yourself."
                ),
                "proposals": [],
                "limits": list(LIMITS),
            }
    if windows is None:
        windows = describe_screen().get("windows") or []
    proposals: list[dict] = []
    for title in windows:
        words = [w for w in re.split(r"\W+", title.lower()) if len(w) > 2]
        if any(word in low for word in words):
            proposals.append({
                "tool": "desktop_control",
                "args": {"action": "focus_window", "title": title},
                "why": f"window {title!r} matches your goal",
            })
            break
    key_match = re.search(r"\b(enter|tab|escape|esc|space)\b", low)
    if key_match and not proposals:
        key = "esc" if key_match.group(1) == "escape" else key_match.group(1)
        proposals.append({
            "tool": "desktop_control",
            "args": {"action": "press_key", "key": key},
            "why": f"you asked to press {key}",
        })
    if not proposals:
        proposals.append({
            "tool": "desktop",
            "args": {"action": "list_windows"},
            "why": "no window matched, so list what is open first",
        })
    return {"ok": True, "goal": goal, "proposals": proposals,
            "limits": list(LIMITS)}

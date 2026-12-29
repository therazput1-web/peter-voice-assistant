"""Autonomous Android Phone Agent planner (overlay + Accessibility loop).

Provides the Python/Termux/laptop backend planner behind
``POST /phone-agent/plan`` in :mod:`peter.dashboard`. The Android app
sends the current Accessibility screen context (labels and bounds only,
never passwords or field contents), optional compressed screenshot JPEG
(when opted in and not on a payment screen), and step history.

When the user has enabled Gemini (``gemini_key.txt`` or
``PETER_GEMINI_API_KEY``), this module sends a multimodal request to the
Gemini REST API and returns a validated single-step action plan. When
no API key is configured or the request fails, it falls back cleanly
to deterministic offline rules for simple actions (back, home, scroll,
open app, search, fullscreen, or clicking a named button).

Security rules (aligned with :mod:`peter.android.policy`):
- Payment screens and sensitive banking/UPI packages are refused.
- Password fields are never targeted.
- Only ``http://`` and ``https://`` URLs are permitted for ``OPEN_URL``.
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import urllib.request
from typing import Any

from ..gemini import API_URL, DEFAULT_MODEL
from . import policy

log = logging.getLogger(__name__)

MAX_PLAN_BODY = 512 * 1024

VALID_ACTIONS = frozenset({
    "OPEN_APP",
    "OPEN_URL",
    "WEB_SEARCH",
    "SHARE_FILE",
    "CLICK_NODE",
    "TAP_XY",
    "TYPE_TEXT",
    "SCROLL_DOWN",
    "SCROLL_UP",
    "SWIPE",
    "BACK",
    "HOME",
    "WAIT",
    "PAUSE_FOR_USER",
    "ASK_CONFIRM",
    "DONE",
    "FAIL",
})

CAPTCHA_HINTS = (
    "enter captcha",
    "captcha",
    "verify you are human",
    "i'm not a robot",
    "not a robot",
    "recaptcha",
    "hcaptcha",
    "enter security code",
)

OTP_HINTS = (
    "enter otp",
    "enter the otp",
    "otp validation",
    "verify otp",
    "resend otp",
    "otp expires",
    "one time password",
    "send otp",
)

LOADING_HINTS = (
    "loading",
    "please wait",
    "fetching",
    "processing",
    "redirecting",
)

WAITING_STATUS_CYCLE = (
    "थोड़ा load हो रहा है…",
    "बस लोड होने का इंतज़ार है…",
    "Slow app. Tea break?",
    "Taking a bit longer…",
    "अभी भी इसी पर लगा हूँ…",
)

SENSITIVE_PACKAGE_HINTS = (
    "phonepe",
    "paytm",
    "google.android.apps.nbu.paisa",
    "bhim",
    "npci",
    "sbi",
    "hdfc",
    "icici",
    "axis",
    "kotak",
    "cred",
    "razorpay",
    "authenticator",
    "keyguard",
)

APP_ALIASES: dict[str, str] = {
    "chrome": "com.android.chrome",
    "browser": "com.android.chrome",
    "google": "com.android.googlequicksearchbox",
    "youtube": "com.android.youtube",
    "whatsapp": "com.whatsapp",
    "maps": "com.google.android.apps.maps",
    "google maps": "com.google.android.apps.maps",
    "settings": "com.android.settings",
    "gmail": "com.google.android.gm",
    "telegram": "org.telegram.messenger",
    "hotstar": "in.startv.hotstar",
    "jiohotstar": "in.startv.hotstar",
    "netflix": "com.netflix.mediaclient",
}


def is_sensitive_package(package_name: str | None) -> bool:
    """True when ``package_name`` belongs to a banking, UPI, or lock app."""
    pkg = (package_name or "").strip().lower()
    if not pkg:
        return False
    return any(hint in pkg for hint in SENSITIVE_PACKAGE_HINTS)


def _clamp_norm(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return max(0, min(1000, int(value)))
    return None


def _detect_captcha_or_otp(screen: dict[str, Any]) -> tuple[str, str] | None:
    elements = screen.get("elements") or []
    joined = " | ".join(
        str(el.get("label") or "").lower()
        for el in elements
        if isinstance(el, dict) and el.get("label")
    )
    if not joined:
        return None
    for hint in CAPTCHA_HINTS:
        if hint in joined:
            return (
                "Captcha खुद भरें",
                f"स्क्रीन पर Captcha ({hint}) है — इसे खुद भरें, फिर Continue दबाएं।",
            )
    for hint in OTP_HINTS:
        if hint in joined:
            return (
                "OTP खुद डालें",
                f"स्क्रीन पर OTP स्टेप ({hint}) है — इसे खुद पूरा करें, फिर Continue दबाएं।",
            )
    return None


def _detect_loading_screen(screen: dict[str, Any]) -> bool:
    elements = screen.get("elements") or []
    has_progress = any(
        isinstance(el, dict) and str(el.get("class_name") or "").endswith("ProgressBar")
        for el in elements
    )
    labels = [
        str(el.get("label") or "").strip().lower()
        for el in elements
        if isinstance(el, dict) and el.get("label")
    ]
    has_loading = any(h in lbl for lbl in labels for h in LOADING_HINTS)
    if not has_progress and not has_loading:
        return False
    clickables = sum(
        1
        for el in elements
        if isinstance(el, dict) and el.get("clickable") and str(el.get("label") or "").strip()
    )
    return clickables <= 4


def _build_prompt(payload: dict[str, Any]) -> str:
    goal = str(payload.get("goal") or "").strip()
    history = payload.get("conversation_history") or []
    artifacts = payload.get("session_artifacts") or []
    screen = payload.get("screen") or {}
    pkg = str(screen.get("package_name") or "unknown")
    width = int(screen.get("screen_width") or 1080)
    height = int(screen.get("screen_height") or 2400)
    elements = screen.get("elements") or []
    step_history = payload.get("step_history") or []
    stuck_hint = str(payload.get("stuck_hint") or "").strip()

    lines = [
        "You are Peter, an autonomous Android voice & UI agent replying in Hindi/Hinglish.",
        f'User goal: "{goal}"',
    ]
    if isinstance(history, list) and history:
        lines.append("Recent conversation:")
        for item in history[-6:]:
            lines.append(f"- {item}")
    if isinstance(artifacts, list) and artifacts:
        lines.append("Recently downloaded files in this session:")
        for item in artifacts[-6:]:
            lines.append(f"- {item}")
    lines.extend([
        "",
        f"Screen: package={pkg}, available={bool(screen.get('available', True))}, "
        f"size={width}x{height}px",
        "Visible elements:",
    ])
    if not elements:
        lines.append(
            "(No nodes exposed — use screenshot if attached, or OPEN_APP/WEB_SEARCH/BACK.)"
        )
    else:
        for el in elements[:85]:
            if not isinstance(el, dict):
                continue
            eid = str(el.get("id") or "")
            cls = str(el.get("class_name") or "View").split(".")[-1]
            lbl = el.get("label")
            lbl_str = f'"{str(lbl)[:80]}"' if lbl else "(no label)"
            flags = []
            if el.get("clickable"):
                flags.append("click")
            if el.get("editable"):
                flags.append("edit")
            if el.get("is_password"):
                flags.append("PASSWORD")
            bounds = el.get("bounds")
            loc = ""
            if isinstance(bounds, list) and len(bounds) == 4 and width > 0 and height > 0:
                cx = ((int(bounds[0]) + int(bounds[2])) // 2) * 1000 // width
                cy = ((int(bounds[1]) + int(bounds[3])) // 2) * 1000 // height
                loc = f" @({max(0, min(1000, cx))},{max(0, min(1000, cy))})"
            lines.append(f"[{eid}] {cls} {lbl_str} [{','.join(flags)}]{loc}")

    if isinstance(step_history, list) and step_history:
        lines.append("")
        lines.append("Recent steps:")
        for step in step_history[-6:]:
            if not isinstance(step, dict):
                continue
            ok_tag = "OK" if step.get("ok") else "FAIL"
            lines.append(
                f"- Step {step.get('step')}: {step.get('action')} "
                f"({step.get('target')}) -> {ok_tag}: {step.get('result')}"
            )
    if stuck_hint:
        lines.extend(["", f"RECOVERY HINT: {stuck_hint}"])

    lines.extend([
        "",
        "Rules:",
        "- Complete every part of multi-task requests before DONE.",
        "- NEVER solve CAPTCHAs or type passwords/OTPs; return PAUSE_FOR_USER instead.",
        "- On loading spinners return WAIT; on 'Download file again?' click 'Download again'.",
        "- For WhatsApp document sharing, ask ASK_CONFIRM once, then use SHARE_FILE or",
        "  WhatsApp Attach -> Document -> Recent file -> Send for each requested document.",
        "Return ONLY valid JSON for the single next action:",
        '{"action":"OPEN_APP|OPEN_URL|WEB_SEARCH|SHARE_FILE|CLICK_NODE|TAP_XY|TYPE_TEXT|'
        'SCROLL_DOWN|SCROLL_UP|SWIPE|BACK|HOME|WAIT|PAUSE_FOR_USER|ASK_CONFIRM|DONE|FAIL",'
        '"status_hi":"short Hindi/Hinglish status <=55 chars",'
        '"target_id":"...","x":500,"y":500,"x2":500,"y2":200,'
        '"text":"...","submit":true,"app":"chrome","url":"https://...",'
        '"wait_ms":1200,"confirm_prompt_hi":"...","reply_hi":"..."}',
    ])
    return "\n".join(lines)


def _normalise_plan(raw: dict[str, Any]) -> dict[str, Any]:
    action = str(raw.get("action") or "FAIL").strip().upper()
    if action not in VALID_ACTIONS:
        action = "FAIL"
    status_hi = str(raw.get("status_hi") or "").strip()[:80] or action.lower()

    plan: dict[str, Any] = {"action": action, "status_hi": status_hi}
    if isinstance(raw.get("target_id"), str) and raw["target_id"].strip():
        plan["target_id"] = raw["target_id"].strip()
    for coord in ("x", "y", "x2", "y2"):
        clamped = _clamp_norm(raw.get(coord))
        if clamped is not None:
            plan[coord] = clamped
    if isinstance(raw.get("text"), str) and raw["text"]:
        plan["text"] = raw["text"]
    if isinstance(raw.get("submit"), bool):
        plan["submit"] = raw["submit"]
    if isinstance(raw.get("app"), str) and raw["app"].strip():
        plan["app"] = raw["app"].strip()
    if isinstance(raw.get("url"), str) and raw["url"].strip():
        url = raw["url"].strip()
        if url.startswith(("https://", "http://")):
            plan["url"] = url
        elif action == "OPEN_URL":
            plan["action"] = "FAIL"
            plan["reply_hi"] = "Only http/https URLs are allowed."
    if isinstance(raw.get("wait_ms"), (int, float)) and not isinstance(raw["wait_ms"], bool):
        plan["wait_ms"] = max(300, min(5000, int(raw["wait_ms"])))
    if isinstance(raw.get("confirm_prompt_hi"), str) and raw["confirm_prompt_hi"].strip():
        plan["confirm_prompt_hi"] = raw["confirm_prompt_hi"].strip()
    if isinstance(raw.get("reply_hi"), str) and raw["reply_hi"].strip():
        plan["reply_hi"] = raw["reply_hi"].strip()
    return plan


def _extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _offline_fallback_plan(payload: dict[str, Any]) -> dict[str, Any]:
    goal = str(payload.get("goal") or "").strip()
    low = goal.lower()
    screen = payload.get("screen") or {}
    pkg = str(screen.get("package_name") or "")
    elements = screen.get("elements") or []
    step_history = payload.get("step_history") or []

    handoff = _detect_captcha_or_otp(screen)
    if handoff is not None:
        return {
            "action": "PAUSE_FOR_USER",
            "status_hi": handoff[0],
            "confirm_prompt_hi": handoff[1],
        }

    if _detect_loading_screen(screen):
        waits = 0
        if isinstance(step_history, list):
            for s in reversed(step_history):
                if isinstance(s, dict) and s.get("action") == "WAIT":
                    waits += 1
                else:
                    break
        idx = min(waits, len(WAITING_STATUS_CYCLE) - 1)
        return {
            "action": "WAIT",
            "status_hi": WAITING_STATUS_CYCLE[idx],
            "wait_ms": 2000,
        }

    if isinstance(step_history, list) and step_history:
        last = step_history[-1]
        if (
            isinstance(last, dict)
            and last.get("ok")
            and last.get("action") != "WAIT"
            and last.get("target") != "@(500,260)"
        ):
            return {
                "action": "DONE",
                "status_hi": "हो गया",
                "reply_hi": f"मैंने आपका काम कर दिया है ({last.get('target') or 'done'})।",
            }

    if "back" in low or "peeche" in low or "piche" in low:
        return {"action": "BACK", "status_hi": "पीछे जा रहा हूँ…"}
    if "home" in low:
        return {"action": "HOME", "status_hi": "होम स्क्रीन पर जा रहा हूँ…"}
    if "scroll up" in low or "upar" in low:
        return {"action": "SCROLL_UP", "status_hi": "ऊपर स्क्रॉल कर रहा हूँ…"}
    if "scroll" in low or "neeche" in low or "niche" in low:
        return {"action": "SCROLL_DOWN", "status_hi": "नीचे स्क्रॉल कर रहा हूँ…"}

    if any(k in low for k in ("full screen", "fullscreen", "full-screen", "bada kar", "maximize")):
        for el in elements:
            if not isinstance(el, dict) or el.get("is_password"):
                continue
            lbl = str(el.get("label") or "").lower()
            if any(
                hint in lbl
                for hint in (
                    "full screen",
                    "fullscreen",
                    "full_screen",
                    "enter full",
                    "maximize",
                    "expand",
                )
            ):
                return {
                    "action": "CLICK_NODE",
                    "status_hi": "फुल स्क्रीन कर रहा हूँ…",
                    "target_id": str(el.get("id") or ""),
                    "reply_hi": "मैंने वीडियो प्लेयर को फुल स्क्रीन मोड में डाल दिया है।",
                }
        is_media = (
            "chrome" in pkg
            or "youtube" in pkg
            or "browser" in pkg
            or "player" in pkg
            or "hotstar" in pkg
        )
        already_woke = any(
            isinstance(s, dict) and s.get("target") == "@(500,260)"
            for s in step_history
        )
        if is_media and not already_woke:
            return {
                "action": "TAP_XY",
                "status_hi": "प्लेयर कंट्रोल खोल रहा हूँ…",
                "x": 500,
                "y": 260,
            }

    for alias, target_pkg in APP_ALIASES.items():
        if (f"open {alias}" in low or f"{alias} khol" in low) and pkg != target_pkg:
            return {
                "action": "OPEN_APP",
                "status_hi": f"{alias} खोल रहा हूँ…",
                "app": target_pkg,
            }

    if "search " in low or "google par" in low or "dhund" in low:
        cleaned = re.sub(
            r"^(?:search|google par|dhundo|dhundho)\s*", "", goal, flags=re.IGNORECASE
        ).strip()
        if cleaned:
            return {
                "action": "WEB_SEARCH",
                "status_hi": f"Google पर '{cleaned[:25]}' search कर रहा हूँ…",
                "text": cleaned,
            }

    words = [w for w in low.split() if len(w) > 2]
    for el in elements:
        if not isinstance(el, dict):
            continue
        if not el.get("clickable") or el.get("is_password"):
            continue
        lbl = str(el.get("label") or "").lower()
        if lbl and any(w in lbl for w in words):
            return {
                "action": "CLICK_NODE",
                "status_hi": f"'{str(el.get('label'))[:24]}' खोल रहा हूँ…",
                "target_id": str(el.get("id") or ""),
            }

    return {
        "action": "FAIL",
        "status_hi": "Gemini key चाहिए",
        "reply_hi": (
            "इस मल्टी-स्टेप काम के लिए Gemini API key (gemini_key.txt ya App Settings) set करें।"
        ),
    }


def plan_phone_step(
    payload: dict[str, Any],
    api_key: str | None = None,
    model: str = DEFAULT_MODEL,
    timeout: int = 20,
    opener=None,
) -> dict[str, Any]:
    """Plan one next phone-agent action from screen context + optional screenshot.

    Returns ``{"action", "status_hi", ...}``. Refuses payment screens and
    banking/UPI apps unconditionally.
    """
    if not isinstance(payload, dict):
        return {
            "action": "FAIL",
            "status_hi": "Invalid request",
            "reply_hi": "Request invalid hai.",
        }
    goal = str(payload.get("goal") or "").strip()
    if not goal:
        return {
            "action": "FAIL",
            "status_hi": "Goal missing",
            "reply_hi": "Kya karna hai batayein.",
        }

    screen = payload.get("screen") or {}
    if not isinstance(screen, dict):
        screen = {}
    pkg = str(screen.get("package_name") or "")
    if (
        screen.get("is_payment_screen")
        or policy.looks_like_payment(pkg)
        or is_sensitive_package(pkg)
    ):
        return {
            "action": "FAIL",
            "status_hi": "Security block",
            "reply_hi": (
                "Ye payment ya banking screen hai — security ke liye main yahan tap nahi karunga."
            ),
        }

    handoff = _detect_captcha_or_otp(screen)
    if handoff is not None:
        return {
            "action": "PAUSE_FOR_USER",
            "status_hi": handoff[0],
            "confirm_prompt_hi": handoff[1],
        }

    key = (api_key or "").strip()
    if key:
        parts: list[dict[str, Any]] = [{"text": _build_prompt(payload)}]
        screenshot_b64 = payload.get("screenshot_b64")
        if isinstance(screenshot_b64, str) and screenshot_b64.strip():
            parts.append({
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": screenshot_b64.strip(),
                }
            })
        body = json.dumps({
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 512,
                "responseMimeType": "application/json",
            },
        }).encode("utf-8")
        url = API_URL.format(model=model) + "?key=" + key
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}
        )
        open_url = opener or urllib.request.urlopen
        try:
            with open_url(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            candidates = data.get("candidates") or []
            part_list = candidates[0]["content"]["parts"]
            text = "".join(
                p.get("text", "") for p in part_list if isinstance(p, dict)
            ).strip()
            parsed = _extract_json_object(text)
            if parsed is not None:
                return _normalise_plan(parsed)
        except (
            OSError,
            ValueError,
            AttributeError,
            IndexError,
            KeyError,
            TypeError,
            http.client.HTTPException,
        ):
            log.warning("phone_agent: Gemini planning failed; falling back to offline planner.")

    return _offline_fallback_plan(payload)

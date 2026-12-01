"""Tool: browser_automation — drive a browser (Phase 3, 3B.8).

Open pages, find/click/fill elements, read page text. This tool
is ``write`` + ``network``: the agent loop only runs it after the
user's explicit confirmation (Phase 2, A2.4), because filling and
clicking change state on a website.

The driver is chosen by ``PETER_BROWSER_DRIVER``: ``"playwright"``
(real headless Chromium — the default when Playwright is
installed), ``"mock"`` (in-memory driver for tests and dry-runs;
pages must be registered first, so it never touches the network).
One driver is kept for the whole process, so "open" in one turn
and "click" in the next share the same page; "close browser"
drops it. Only ``http``/``https`` URLs are ever opened.
"""

from __future__ import annotations

import os
import re

from ..computer.browser import (
    BrowserAutomation,
    BrowserUnavailableError,
    MockBrowserDriver,
    create_playwright_driver,
)
from .registry import Tool, register

_DRIVER: BrowserAutomation | None = None


def _get_driver() -> BrowserAutomation:
    """The process-wide driver (created once, reused across turns)."""
    global _DRIVER
    if _DRIVER is not None:
        return _DRIVER
    wanted = os.environ.get("PETER_BROWSER_DRIVER", "").strip().lower()
    if wanted == "mock":
        _DRIVER = BrowserAutomation(MockBrowserDriver())
        return _DRIVER
    try:
        _DRIVER = BrowserAutomation(create_playwright_driver())
    except BrowserUnavailableError:
        _DRIVER = BrowserAutomation(MockBrowserDriver())
    return _DRIVER


def _reset_driver() -> None:
    global _DRIVER
    if _DRIVER is not None:
        try:
            _DRIVER.close()
        except (OSError, RuntimeError, ValueError, AttributeError, TypeError):
            # Close must not break the tool.
            pass
    _DRIVER = None


def _driver_name() -> str:
    driver = _get_driver().driver
    return type(driver).__name__


def _page_text(result: dict) -> str:
    """Page text safe to repeat to the user (item 46).

    Flagged pages are untrusted data: the instruction-looking lines
    are stripped and the rest is delimited, and the user is warned
    — a smuggled instruction is never read out as if Peter said it.
    Clean pages pass through unchanged.
    """
    text = (result.get("safe_text") or result.get("text") or "")
    if result.get("injection_flagged"):
        return (
            "Warning: this page contains text that looks like an "
            "injected instruction, shown as data only, not followed. "
            + text
        )
    return text


def _browser_handler(ctx, query):
    low = (query or "").strip().lower()
    if "close browser" in low:
        _reset_driver()
        ctx.say("Browser closed.")
        return
    if "which browser" in low or "browser driver" in low:
        ctx.say(f"Browser driver: {_driver_name()}.")
        return
    match = re.search(r"(?:browser\s+)?open\s+(?:website\s+)?(\S+)", low)
    if match and ("open" in low or "browse" in low):
        url = match.group(1)
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        result = _get_driver().open_url(url)
        ctx.say(
            f"Opened {result.get('url')}. "
            + (f"Page says: {_page_text(result)[:200]}"
               if result.get("text") else "The page has no readable text.")
            if result.get("ok")
            else f"Could not open {url}: {result.get('error')}"
        )
        return
    match = re.search(r"browser\s+fill\s+(\S+)\s+with\s+(.+)", low)
    if match:
        result = _get_driver().fill(match.group(1), match.group(2).strip())
        ctx.say(
            f"Filled {match.group(1)}."
            if result.get("ok")
            else f"Could not fill it: {result.get('error')}"
        )
        return
    match = re.search(r"browser\s+click\s+(.+)", low)
    if match:
        result = _get_driver().click(match.group(1).strip())
        ctx.say(
            f"Clicked {match.group(1).strip()}."
            if result.get("ok")
            else f"Could not click it: {result.get('error')}"
        )
        return
    match = re.search(r"browser\s+find\s+(.+)", low)
    if match:
        result = _get_driver().find_element(match.group(1).strip())
        if not result.get("ok"):
            ctx.say(f"Could not find it: {result.get('error')}")
            return
        element = result["element"]
        text = (element.get("text") or "")[:200]
        if result.get("injection_flagged"):
            text = ("Warning: this element looks like an injected "
                    "instruction, shown as data only. ") + text
        ctx.say(
            f"Found {element.get('tag', 'element')}: {text}"
        )
        return
    if "browser read" in low or "read page" in low or "read the page" in low:
        result = _get_driver().read_text()
        ctx.say(
            f"Page says: {_page_text(result)[:500]}"
            if result.get("ok") and result.get("text")
            else f"Could not read the page: {result.get('error', 'no text')}"
        )
        return
    if "current url" in low or "what page" in low:
        ctx.say(f"Current page: {_get_driver().current_url() or 'none'}.")
        return
    ctx.say("Say 'browser open' with a URL, 'browser find', 'browser "
            "click', 'browser fill' with a selector, 'browser read', or "
            "'close browser'.")


TOOL = register(
    Tool(
        name="browser_automation",
        description="Browser automation: open pages, find/click/fill elements, read text",
        keywords=("browser open", "open website", "browse to",
                  "browser click", "browser fill", "browser find",
                  "browser read", "read page", "close browser"),
        examples=("browser open example.com", "browser read",
                  "close browser"),
        permissions=("read", "write", "network", "execute"),
        handler=_browser_handler,
    )
)

__all__ = ["TOOL"]

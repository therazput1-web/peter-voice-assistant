"""Browser automation interface (PETER 4.0, Phase 3 prep, item 3B.7).

Driver-agnostic: the automation speaks to a :class:`BrowserDriver`
protocol (open URL, find element, click, fill, read text). The only
driver shipped and tested here is :class:`MockBrowserDriver`, an
in-memory driver for tests and for dry-runs. A real driver
(Playwright/Selenium) is an optional backend, not required — the
factory functions raise :class:`BrowserUnavailableError` with a clear
message when the library is not installed, and no live browser is
used in this VM.

URLs are restricted to ``http``/``https``. Selectors in the mock are
simple: ``#id`` matches an element id, anything else matches an
element whose visible text contains the selector (case-insensitive).
Real drivers will support full CSS/XPath selectors in Phase 3.
"""

from __future__ import annotations

import importlib.util
from typing import Protocol
from urllib.parse import urlparse

#: Schemes a browser automation may navigate to.
ALLOWED_SCHEMES = ("http", "https")


class BrowserUnavailableError(RuntimeError):
    """A real browser driver was requested but is not installed."""


class BrowserDriver(Protocol):
    """The operations any browser driver must provide."""

    def open_url(self, url: str) -> dict:
        """Navigate to ``url``; returns a result dict."""
        ...

    def find_element(self, selector: str) -> dict | None:
        """Return ``{"selector", "text", "value"}`` or ``None``."""
        ...

    def click(self, selector: str) -> dict:
        """Click the element matching ``selector``."""
        ...

    def fill(self, selector: str, text: str) -> dict:
        """Set the value of the element matching ``selector``."""
        ...

    def read_text(self, selector: str | None = None) -> dict:
        """Read visible text (whole page when ``selector`` is None)."""
        ...

    def current_url(self) -> str:
        """The URL the driver is currently on ("" when nowhere)."""
        ...

    def close(self) -> dict:
        """Close the driver/session."""
        ...


def validate_url(url: str) -> str:
    """Return ``url`` stripped, or raise ``ValueError``.

    Only ``http``/``https`` URLs with a host are accepted — a
    ``file://`` or ``javascript:`` URL is never navigated to.
    """
    url = (url or "").strip()
    if not url:
        raise ValueError("a URL is required")
    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES or not parsed.netloc:
        raise ValueError(
            f"only http/https URLs are allowed, got: {url!r}"
        )
    return url


class MockBrowserDriver:
    """In-memory driver for tests and dry-runs (no real browser).

    Pages are registered with :meth:`add_page`: a URL maps to page
    text and a dict of elements keyed by id. ``find_element("#id")``
    matches by id; any other selector matches an element whose text
    contains it. Clicking records the click; filling sets the
    element's value. Nothing here touches a network or a browser.
    """

    def __init__(self) -> None:
        self._pages: dict[str, dict] = {}
        self._url = ""
        self._clicks: list[str] = []
        self._closed = False

    def add_page(self, url: str, text: str = "",
                 elements: dict[str, dict] | None = None) -> None:
        """Register a fake page. ``elements`` maps id -> element dict."""
        page_elements = {}
        for element_id, element in (elements or {}).items():
            page_elements[element_id] = {
                "text": element.get("text", ""),
                "value": element.get("value", ""),
                "tag": element.get("tag", "div"),
            }
        self._pages[validate_url(url)] = {
            "text": text, "elements": page_elements,
        }

    @property
    def clicks(self) -> list[str]:
        """Selectors clicked so far (in order)."""
        return list(self._clicks)

    @property
    def closed(self) -> bool:
        """True after :meth:`close`."""
        return self._closed

    def _require_open(self) -> dict | None:
        if self._closed:
            return {"ok": False, "error": "driver is closed"}
        if not self._url:
            return {"ok": False, "error": "no page is open"}
        return None

    def _page(self) -> dict | None:
        return self._pages.get(self._url)

    def _match(self, selector: str) -> tuple[str, dict] | None:
        """``(element_id, element)`` matching ``selector``, or None."""
        page = self._page()
        if page is None:
            return None
        elements = page["elements"]
        if selector.startswith("#"):
            element_id = selector[1:]
            if element_id in elements:
                return element_id, elements[element_id]
            return None
        needle = selector.strip().lower()
        for element_id, element in elements.items():
            if needle and needle in element.get("text", "").lower():
                return element_id, element
        return None

    def open_url(self, url: str) -> dict:
        if self._closed:
            return {"ok": False, "error": "driver is closed"}
        try:
            url = validate_url(url)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        self._url = url
        page = self._pages.get(url)
        return {"ok": True, "url": url,
                "known_page": page is not None,
                "text": page["text"] if page else ""}

    def find_element(self, selector: str) -> dict | None:
        if self._require_open() is not None:
            return None
        match = self._match(selector or "")
        if match is None:
            return None
        element_id, element = match
        return {"selector": selector, "id": element_id,
                "text": element["text"], "value": element["value"],
                "tag": element["tag"]}

    def click(self, selector: str) -> dict:
        blocked = self._require_open()
        if blocked is not None:
            return blocked
        if self._match(selector or "") is None:
            return {"ok": False,
                    "error": f"no element matching {selector!r}"}
        self._clicks.append(selector)
        return {"ok": True, "selector": selector}

    def fill(self, selector: str, text: str) -> dict:
        blocked = self._require_open()
        if blocked is not None:
            return blocked
        match = self._match(selector or "")
        if match is None:
            return {"ok": False,
                    "error": f"no element matching {selector!r}"}
        element_id, element = match
        element["value"] = text
        return {"ok": True, "selector": selector, "id": element_id,
                "value": text}

    def read_text(self, selector: str | None = None) -> dict:
        blocked = self._require_open()
        if blocked is not None:
            return blocked
        page = self._page()
        if page is None:
            return {"ok": True, "url": self._url, "text": ""}
        if selector is None:
            return {"ok": True, "url": self._url, "text": page["text"]}
        match = self._match(selector)
        if match is None:
            return {"ok": False,
                    "error": f"no element matching {selector!r}"}
        return {"ok": True, "url": self._url,
                "text": match[1]["text"], "value": match[1]["value"]}

    def current_url(self) -> str:
        return self._url

    def close(self) -> dict:
        self._closed = True
        return {"ok": True}


def _driver_library_missing(name: str) -> BrowserUnavailableError:
    return BrowserUnavailableError(
        f"{name} is not installed in this environment; install it to "
        "use a real browser driver, or use MockBrowserDriver for "
        "tests and dry-runs"
    )


def create_playwright_driver() -> BrowserDriver:
    """Build a Playwright-backed driver.

    Not implemented in this prep step: Playwright is not installed
    in this VM, and no live browser is used here. Raises
    :class:`BrowserUnavailableError` until a Phase 3 follow-up wires
    a real Playwright driver behind this same protocol.
    """
    if importlib.util.find_spec("playwright") is None:
        raise _driver_library_missing("playwright")
    raise BrowserUnavailableError(
        "Playwright is installed but the real driver is not wired up "
        "yet (Phase 3 follow-up); use MockBrowserDriver for now"
    )


def create_selenium_driver() -> BrowserDriver:
    """Build a Selenium-backed driver (same status as Playwright)."""
    if importlib.util.find_spec("selenium") is None:
        raise _driver_library_missing("selenium")
    raise BrowserUnavailableError(
        "Selenium is installed but the real driver is not wired up "
        "yet (Phase 3 follow-up); use MockBrowserDriver for now"
    )


class BrowserAutomation:
    """Browser automation over any :class:`BrowserDriver`.

    A thin, honest wrapper: every method validates its input, calls
    the driver, and returns a result dict. It never invents a page
    or an element — a missing element is ``ok: False``, not a fake.
    """

    def __init__(self, driver: BrowserDriver | None = None) -> None:
        self.driver: BrowserDriver = driver or MockBrowserDriver()

    def open_url(self, url: str) -> dict:
        """Navigate to ``url`` (http/https only)."""
        try:
            validate_url(url)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return self.driver.open_url(url)

    def find_element(self, selector: str) -> dict:
        """Find an element; ``{"ok": True, "element": ...}`` or fail."""
        if not selector or not selector.strip():
            return {"ok": False, "error": "a selector is required"}
        element = self.driver.find_element(selector.strip())
        if element is None:
            return {"ok": False,
                    "error": f"no element matching {selector!r}"}
        return {"ok": True, "element": element}

    def click(self, selector: str) -> dict:
        """Click the element matching ``selector``."""
        if not selector or not selector.strip():
            return {"ok": False, "error": "a selector is required"}
        return self.driver.click(selector.strip())

    def fill(self, selector: str, text: str) -> dict:
        """Fill the element matching ``selector`` with ``text``."""
        if not selector or not selector.strip():
            return {"ok": False, "error": "a selector is required"}
        return self.driver.fill(selector.strip(), text)

    def read_text(self, selector: str | None = None) -> dict:
        """Read page text, or one element's text when given."""
        return self.driver.read_text(selector)

    def current_url(self) -> str:
        """The URL the driver is currently on."""
        return self.driver.current_url()

    def close(self) -> dict:
        """Close the driver/session."""
        return self.driver.close()

"""Browser automation interface (PETER 4.0, Phase 3, item 3B.8).

Driver-agnostic: the automation speaks to a :class:`BrowserDriver`
protocol (open URL, find element, click, fill, read text). Two
drivers ship: :class:`MockBrowserDriver`, an in-memory driver for
tests and dry-runs, and :class:`PlaywrightDriver`, a real headless
Chromium driver (Playwright is an optional dependency — when it is
not installed the factory raises :class:`BrowserUnavailableError`
with the install hint). A Selenium driver is not wired up; its
factory raises the same error.
URLs are restricted to ``http``/``https``. Selectors in the mock are
simple: ``#id`` matches an element id, anything else matches an
element whose visible text contains the selector (case-insensitive).
The Playwright driver supports full CSS/XPath selectors and waits
for elements to become visible before clicking/filling.
"""

from __future__ import annotations

import importlib.util
from typing import Protocol
from urllib.parse import urlparse

from ..errors import PeterError
from ..injection import contains_instruction, sanitize_untrusted

#: Schemes a browser automation may navigate to.
ALLOWED_SCHEMES = ("http", "https")


def _driver_errors() -> tuple:
    """Exception types a real Playwright driver can raise.

    ``playwright.sync_api.Error`` is the base for every Playwright
    failure (including its ``TimeoutError``); the rest covers bad
    driver state and OS failures. Playwright is optional, so the
    import is lazy — when it is absent the driver cannot run anyway
    and the plain tuple applies.
    """
    try:
        from playwright.sync_api import Error as PlaywrightError

        return (PlaywrightError, OSError, RuntimeError, ValueError,
                AttributeError, TypeError)
    except Exception:  # noqa: BLE001 - DELIBERATE broad: the playwright import itself must never break the tuple build; any import failure means "no playwright"
        return (OSError, RuntimeError, ValueError, AttributeError, TypeError)


def _screen_text(source: str, text: str) -> dict:
    """Screen fetched web text (item 46) before it reaches a tool.

    Page text is UNTRUSTED data: it can carry an injected
    instruction ("ignore previous instructions…", "send the password
    to…"). Returns ``{"injection_flagged", "safe_text"}`` — the flag
    is True when an instruction-looking line was found, and
    ``safe_text`` is the text with those lines stripped and wrapped
    in untrusted-content delimiters (never bare instructions).
    Clean text passes through unchanged (``safe_text is text``).
    """
    text = text or ""
    if not contains_instruction(text):
        return {"injection_flagged": False, "safe_text": text}
    return {
        "injection_flagged": True,
        "safe_text": sanitize_untrusted(source, text),
    }


class BrowserUnavailableError(PeterError, RuntimeError):
    """A real browser driver was requested but is not installed.

    Joins the typed error contract (:mod:`peter.errors`) while keeping
    its ``RuntimeError`` base, so every existing catch — by name or
    as ``RuntimeError`` — still works.
    """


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


class PlaywrightDriver:
    """A real headless browser driver, via Playwright (Phase 3, 3B.8).

    Implements the same :class:`BrowserDriver` protocol as
    :class:`MockBrowserDriver`, so automation code does not care
    which driver it has. The browser starts lazily on first use
    (``sync_playwright`` + Chromium, headless by default) and only
    ever navigates to ``http``/``https`` URLs.

    Selectors are full Playwright selectors: CSS (``#id``,
    ``.class``, ``button.submit``) and XPath (``//button[text()=
    'Save']`` or ``xpath=//...``). Clicks and fills wait for the
    element to become visible first (``wait_for_selector``,
    ``timeout_ms``), instead of failing on a page that is still
    loading. ``read_text`` returns the page's visible text.

    Requires the ``playwright`` package **and** a downloaded
    Chromium (``python -m playwright install chromium``). When
    either is missing, the first use raises
    :class:`BrowserUnavailableError` with the install hint — it
    never pretends a page loaded.
    """

    def __init__(self, headless: bool = True, timeout_ms: int = 10000) -> None:
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._playwright = None
        self._browser = None
        self._page = None
        self._closed = False

    def _ensure_page(self):
        """Start Playwright + Chromium on first use, or raise."""
        if self._closed:
            raise BrowserUnavailableError("driver is closed")
        if self._page is not None:
            return self._page
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _driver_library_missing("playwright") from exc
        try:
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(
                headless=self.headless)
            self._page = self._browser.new_page()
        except _driver_errors() as exc:
            # Launch failures (no browser binary, missing system libs)
            # are results.
            self.close()
            raise BrowserUnavailableError(
                "could not start a headless Chromium: "
                f"{exc}. Run: python -m playwright install chromium"
            ) from exc
        return self._page

    def _wait(self, selector: str):
        """The element for ``selector``, waiting until visible."""
        page = self._ensure_page()
        try:
            return page.wait_for_selector(
                selector, state="visible", timeout=self.timeout_ms)
        except _driver_errors():
            return None

    def open_url(self, url: str) -> dict:
        try:
            url = validate_url(url)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        try:
            page = self._ensure_page()
            page.goto(url, wait_until="domcontentloaded",
                      timeout=self.timeout_ms)
            text = page.inner_text("body")
        except BrowserUnavailableError as exc:
            return {"ok": False, "error": str(exc)}
        except _driver_errors() as exc:
            return {"ok": False, "error": f"could not open {url}: {exc}"}
        return {"ok": True, "url": page.url, "known_page": True,
                "text": text}

    def find_element(self, selector: str) -> dict | None:
        if not selector or not selector.strip():
            return None
        try:
            element = self._wait(selector.strip())
        except BrowserUnavailableError:
            return None
        if element is None:
            return None
        try:
            text = element.inner_text()
            tag = element.evaluate("el => el.tagName.toLowerCase()")
            try:
                value = element.input_value()
            except _driver_errors():  # not an input element
                value = ""
        except _driver_errors():  # detached element, etc.
            return None
        return {"selector": selector, "text": text, "value": value,
                "tag": tag}

    def click(self, selector: str) -> dict:
        if not selector or not selector.strip():
            return {"ok": False, "error": "a selector is required"}
        try:
            element = self._wait(selector.strip())
        except BrowserUnavailableError as exc:
            return {"ok": False, "error": str(exc)}
        if element is None:
            return {"ok": False,
                    "error": f"no element matching {selector!r}"}
        try:
            element.click(timeout=self.timeout_ms)
        except _driver_errors() as exc:
            return {"ok": False, "error": f"could not click {selector!r}: {exc}"}
        return {"ok": True, "selector": selector}

    def fill(self, selector: str, text: str) -> dict:
        if not selector or not selector.strip():
            return {"ok": False, "error": "a selector is required"}
        try:
            element = self._wait(selector.strip())
        except BrowserUnavailableError as exc:
            return {"ok": False, "error": str(exc)}
        if element is None:
            return {"ok": False,
                    "error": f"no element matching {selector!r}"}
        try:
            element.fill(text, timeout=self.timeout_ms)
            value = element.input_value()
        except _driver_errors() as exc:
            return {"ok": False, "error": f"could not fill {selector!r}: {exc}"}
        return {"ok": True, "selector": selector, "value": value}

    def read_text(self, selector: str | None = None) -> dict:
        try:
            page = self._ensure_page()
        except BrowserUnavailableError as exc:
            return {"ok": False, "error": str(exc)}
        if not page.url:
            return {"ok": False, "error": "no page is open"}
        try:
            if selector is None:
                return {"ok": True, "url": page.url,
                        "text": page.inner_text("body")}
            element = self._wait(selector.strip())
            if element is None:
                return {"ok": False,
                        "error": f"no element matching {selector!r}"}
            return {"ok": True, "url": page.url,
                    "text": element.inner_text()}
        except _driver_errors() as exc:
            return {"ok": False, "error": str(exc)}

    def current_url(self) -> str:
        if self._page is None:
            return ""
        try:
            return self._page.url
        except _driver_errors():  # closed page, etc.
            return ""

    def close(self) -> dict:
        self._closed = True
        for handle, method in (
                (self._page, "close"),
                (self._browser, "close"),
                (self._playwright, "stop")):
            if handle is None:
                continue
            try:
                getattr(handle, method)()
            except _driver_errors():  # close must not raise
                pass
        self._page = None
        self._browser = None
        self._playwright = None
        return {"ok": True}


def create_playwright_driver(headless: bool = True,
                             timeout_ms: int = 10000) -> BrowserDriver:
    """Build a real Playwright-backed driver (Phase 3, 3B.8).

    Raises :class:`BrowserUnavailableError` when the ``playwright``
    package is not installed. The Chromium binary is only needed on
    first use (``python -m playwright install chromium``) — a
    missing binary raises the same error from the first call, with
    the install hint.
    """
    if importlib.util.find_spec("playwright") is None:
        raise _driver_library_missing("playwright")
    return PlaywrightDriver(headless=headless, timeout_ms=timeout_ms)


def create_selenium_driver() -> BrowserDriver:
    """Build a Selenium-backed driver (not wired up in Phase 3)."""
    if importlib.util.find_spec("selenium") is None:
        raise _driver_library_missing("selenium")
    raise BrowserUnavailableError(
        "Selenium is installed but the real driver is not wired up "
        "(Phase 3 ships the Playwright driver); use "
        "MockBrowserDriver for tests and dry-runs"
    )


class BrowserAutomation:
    """Browser automation over any :class:`BrowserDriver`.

    A thin, honest wrapper: every method validates its input, calls
    the driver, and returns a result dict. It never invents a page
    or an element — a missing element is ``ok: False``, not a fake.

    Page text is UNTRUSTED (item 46): every read path screens it
    with :func:`_screen_text` and returns ``injection_flagged`` plus
    ``safe_text`` (stripped + delimited when flagged, identical to
    ``text`` when clean). The raw ``text`` is kept so callers can
    still show what actually arrived — but anything that feeds the
    text onward (a reply, a prompt, a file) must use ``safe_text``.
    """

    def __init__(self, driver: BrowserDriver | None = None) -> None:
        self.driver: BrowserDriver = driver or MockBrowserDriver()

    def open_url(self, url: str) -> dict:
        """Navigate to ``url`` (http/https only)."""
        try:
            validate_url(url)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        result = self.driver.open_url(url)
        if result.get("ok"):
            result.update(_screen_text(
                f"web page {result.get('url') or url}",
                result.get("text") or ""))
        return result

    def find_element(self, selector: str) -> dict:
        """Find an element; ``{"ok": True, "element": ...}`` or fail."""
        if not selector or not selector.strip():
            return {"ok": False, "error": "a selector is required"}
        element = self.driver.find_element(selector.strip())
        if element is None:
            return {"ok": False,
                    "error": f"no element matching {selector!r}"}
        return {"ok": True, "element": element,
                "injection_flagged": contains_instruction(
                    element.get("text") or "")}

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
        result = self.driver.read_text(selector)
        if result.get("ok") and result.get("text") is not None:
            result.update(_screen_text(
                f"web page {result.get('url') or self.current_url()}",
                result.get("text") or ""))
        return result

    def current_url(self) -> str:
        """The URL the driver is currently on."""
        return self.driver.current_url()

    def close(self) -> dict:
        """Close the driver/session."""
        return self.driver.close()

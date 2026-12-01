"""Browser automation tests (Phase 3 prep, item 3B.7).

Everything runs against MockBrowserDriver — no real browser, no
network. The fictional sample site belongs to "Alex".
"""

from __future__ import annotations

import pytest

from peter.computer.browser import (
    BrowserAutomation,
    BrowserUnavailableError,
    MockBrowserDriver,
    create_playwright_driver,
    create_selenium_driver,
    validate_url,
)

SITE = "https://example.test/alex-notes"


@pytest.fixture
def driver():
    mock = MockBrowserDriver()
    mock.add_page(
        SITE,
        text="Alex notes\nShopping list",
        elements={
            "search": {"text": "Search notes", "tag": "input"},
            "save": {"text": "Save note", "tag": "button"},
        },
    )
    return mock


@pytest.fixture
def browser(driver):
    return BrowserAutomation(driver)


def test_validate_url_accepts_http_and_https() -> None:
    assert validate_url("https://example.test/x") == "https://example.test/x"
    assert validate_url("  http://example.test/  ") == "http://example.test/"


def test_validate_url_rejects_non_http() -> None:
    for bad in ("", "file:///etc/passwd", "javascript:alert(1)",
                "https://", "example.test/no-scheme"):
        with pytest.raises(ValueError):
            validate_url(bad)


def test_open_known_and_unknown_pages(browser, driver) -> None:
    result = browser.open_url(SITE)
    assert result["ok"] is True
    assert result["known_page"] is True
    assert browser.current_url() == SITE
    assert driver.current_url() == SITE
    other = browser.open_url("https://example.test/unregistered")
    assert other["ok"] is True
    assert other["known_page"] is False
    assert other["text"] == ""


def test_open_rejects_bad_url(browser) -> None:
    result = browser.open_url("file:///etc/passwd")
    assert result["ok"] is False
    assert "only http/https" in result["error"]
    assert browser.current_url() == ""


def test_find_click_fill_read_round_trip(browser, driver) -> None:
    browser.open_url(SITE)
    found = browser.find_element("#search")
    assert found["ok"] is True
    assert found["element"]["text"] == "Search notes"
    # Text-substring selector also matches.
    assert browser.find_element("save note")["ok"] is True
    assert browser.find_element("#missing")["ok"] is False
    assert browser.find_element("  ")["ok"] is False

    filled = browser.fill("#search", "Alex shopping")
    assert filled["ok"] is True
    assert filled["value"] == "Alex shopping"
    assert driver.find_element("#search")["value"] == "Alex shopping"

    clicked = browser.click("#save")
    assert clicked["ok"] is True
    assert driver.clicks == ["#save"]
    assert browser.click("#missing")["ok"] is False

    page = browser.read_text()
    assert page["ok"] is True
    assert "Alex notes" in page["text"]
    element = browser.read_text("#search")
    assert element["ok"] is True
    assert element["text"] == "Search notes"
    assert element["value"] == "Alex shopping"
    assert browser.read_text("#missing")["ok"] is False


def test_actions_before_any_page_are_errors() -> None:
    browser = BrowserAutomation(MockBrowserDriver())
    assert browser.find_element("#x")["ok"] is False
    assert browser.click("#x")["ok"] is False
    assert browser.fill("#x", "y")["ok"] is False
    assert browser.read_text()["ok"] is False


def test_close_marks_driver_closed(browser, driver) -> None:
    browser.open_url(SITE)
    assert browser.close()["ok"] is True
    assert driver.closed is True
    assert browser.open_url(SITE)["ok"] is False
    assert browser.click("#save")["ok"] is False


def test_real_driver_factories() -> None:
    # Phase 3 (3B.8): the Playwright factory returns a real driver
    # when the package is installed, and reports "not installed"
    # when it is not. Selenium is still not wired up.
    import importlib.util

    if importlib.util.find_spec("playwright") is None:
        with pytest.raises(BrowserUnavailableError, match="not installed"):
            create_playwright_driver()
    else:
        from peter.computer.browser import PlaywrightDriver

        assert isinstance(create_playwright_driver(), PlaywrightDriver)
    with pytest.raises(BrowserUnavailableError, match="not installed"):
        create_selenium_driver()


def test_default_driver_is_the_mock() -> None:
    browser = BrowserAutomation()
    assert isinstance(browser.driver, MockBrowserDriver)
    assert browser.current_url() == ""

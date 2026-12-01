"""Real Playwright browser tests (Phase 3, item 3B.8).

A headless Chromium drives a LOCAL test page served by
``http.server`` in this VM — no live browsing of real sites.
Skipped when Playwright or the Chromium binary is unavailable
(the driver reports that honestly instead of faking a page).
"""

from __future__ import annotations

import http.server
import threading

import pytest

from peter.computer.browser import (
    BrowserAutomation,
    BrowserUnavailableError,
    PlaywrightDriver,
    create_playwright_driver,
)

PAGE_HTML = """<!DOCTYPE html><html><head><title>Peter Test Page</title>
</head><body>
<h1 id="heading">Hello Alex</h1>
<p class="intro">Welcome to the test page.</p>
<form>
<input id="name" type="text" value="">
<button id="save" type="button"
  onclick="document.getElementById('done').textContent='saved ' +
  document.getElementById('name').value">Save</button>
</form>
<p id="done"></p>
</body></html>
"""


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE_HTML.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()
    server.server_close()


@pytest.fixture
def driver(site):
    try:
        browser = BrowserAutomation(create_playwright_driver())
        opened = browser.open_url(site)  # forces the lazy launch now
        if not opened.get("ok"):
            raise BrowserUnavailableError(
                str(opened.get("error") or "could not open local page"))
    except BrowserUnavailableError as exc:
        pytest.skip(f"no real browser here: {exc}")
    except Exception as exc:  # noqa: BLE001 — launch failure = skip
        pytest.skip(f"no real browser here: {exc}")
    yield browser
    browser.close()


def test_playwright_opens_local_page_and_reads_text(driver, site) -> None:
    result = driver.open_url(site)
    assert result["ok"] is True
    assert "Hello Alex" in result["text"]
    assert driver.current_url() == site


def test_playwright_css_and_xpath_selectors(driver, site) -> None:
    driver.open_url(site)
    found = driver.find_element("#heading")
    assert found["ok"] is True
    assert found["element"]["text"] == "Hello Alex"
    assert found["element"]["tag"] == "h1"
    found = driver.find_element("//p[@class='intro']")
    assert found["ok"] is True
    assert "Welcome to the test page" in found["element"]["text"]
    found = driver.find_element(".intro")
    assert found["ok"] is True
    assert driver.find_element("#missing")["ok"] is False


def test_playwright_fill_and_click_round_trip(driver, site) -> None:
    driver.open_url(site)
    assert driver.fill("#name", "Alex")["ok"] is True
    assert driver.find_element("#name")["element"]["value"] == "Alex"
    assert driver.click("#save")["ok"] is True
    read = driver.read_text("#done")
    assert read["ok"] is True
    assert "saved Alex" in read["text"]


def test_playwright_waits_for_missing_element(driver, site) -> None:
    driver.open_url(site)
    assert driver.click("#never-appears")["ok"] is False
    assert "no element matching" in driver.click("#never-appears")["error"]


def test_playwright_driver_is_a_browser_driver() -> None:
    driver = PlaywrightDriver(timeout_ms=1000)
    assert driver.current_url() == ""
    assert driver.close()["ok"] is True

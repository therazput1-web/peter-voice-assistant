"""Tests for the Peter project website (item 154).

Checks that every site file exists, every internal link resolves to a
file that exists, no external resource is required for the pages to
render, the HTML parses, and no personal values appear in the site
files. Forbidden values are built at runtime from split parts so this
test file itself never contains them as literals.
"""

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = REPO_ROOT / "website"

EXPECTED_FILES = ["index.html", "style.css", "peter-logo.svg"]


def _forbidden_values():
    # Personal values that must never appear in the public site.
    # Each is assembled from parts so the literal never occurs here.
    phone = "8294" + "763722"
    email_local = "alexsingh" + "07771"
    given_name = "go" + "lu"
    return [phone, email_local, given_name]


class _LinkCollector(HTMLParser):
    """Collects href/src attributes and id anchors from an HTML file."""

    def __init__(self):
        super().__init__()
        self.links = []  # (attr, value)
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        for attr in ("href", "src"):
            if attr in attrs:
                self.links.append((attr, attrs[attr]))


def _site_html_files():
    return sorted(SITE_DIR.glob("*.html"))


def test_site_files_exist() -> None:
    for name in EXPECTED_FILES:
        path = SITE_DIR / name
        assert path.is_file(), f"missing site file: {path}"
        assert path.stat().st_size > 0, f"empty site file: {path}"


def test_html_parses() -> None:
    for html_file in _site_html_files():
        parser = _LinkCollector()
        parser.feed(html_file.read_text(encoding="utf-8"))
        parser.close()
        assert parser.links, f"no links found in {html_file}"
        assert "install" in parser.ids, f"missing #install anchor in {html_file}"
        assert "faq" in parser.ids, f"missing #faq anchor in {html_file}"
        assert "privacy" in parser.ids, f"missing #privacy anchor in {html_file}"
        assert "honest-limits" in parser.ids, (
            f"missing #honest-limits anchor in {html_file}"
        )


def test_internal_links_resolve() -> None:
    for html_file in _site_html_files():
        parser = _LinkCollector()
        parser.feed(html_file.read_text(encoding="utf-8"))
        parser.close()
        for attr, value in parser.links:
            parsed = urlparse(value)
            # External links, mailto, and pure anchors are not local files.
            if parsed.scheme in ("http", "https", "mailto"):
                continue
            if not parsed.path:
                # Pure fragment link, e.g. href="#install".
                assert parsed.fragment in parser.ids, (
                    f"{html_file.name}: fragment #{parsed.fragment} has no "
                    f"matching id"
                )
                continue
            target = (html_file.parent / parsed.path).resolve()
            assert target.is_file(), (
                f"{html_file.name}: {attr}={value!r} resolves to missing "
                f"file {target}"
            )
            if parsed.fragment:
                target_parser = _LinkCollector()
                target_parser.feed(target.read_text(encoding="utf-8"))
                target_parser.close()
                assert parsed.fragment in target_parser.ids, (
                    f"{html_file.name}: fragment #{parsed.fragment} in "
                    f"{value!r} has no matching id in {target.name}"
                )


def test_no_external_resources_required() -> None:
    """No stylesheet, script, image, or font may be loaded from the web."""
    for html_file in _site_html_files():
        parser = _LinkCollector()
        parser.feed(html_file.read_text(encoding="utf-8"))
        parser.close()
        for attr, value in parser.links:
            parsed = urlparse(value)
            if attr == "src":
                assert parsed.scheme not in ("http", "https"), (
                    f"{html_file.name}: external resource {value!r}"
                )
            if attr == "href" and parsed.path.endswith(
                (".css", ".js", ".png", ".jpg", ".jpeg", ".svg", ".ico", ".woff2")
            ):
                assert parsed.scheme not in ("http", "https"), (
                    f"{html_file.name}: external resource {value!r}"
                )
    for css_file in SITE_DIR.glob("*.css"):
        text = css_file.read_text(encoding="utf-8")
        assert "@import" not in text, f"{css_file.name}: @import found"
        for match in re.findall(r"url\(\s*['\"]?([^)'\"]+)", text):
            assert urlparse(match).scheme not in ("http", "https"), (
                f"{css_file.name}: external url() {match!r}"
            )


def test_no_forbidden_personal_values() -> None:
    site_texts = {}
    for path in SITE_DIR.iterdir():
        if path.is_file():
            site_texts[path.name] = path.read_text(
                encoding="utf-8", errors="ignore"
            )
    for value in _forbidden_values():
        for name, text in site_texts.items():
            assert value.lower() not in text.lower(), (
                f"forbidden personal value present in website/{name}"
            )
    # Safety net: no run of 10 consecutive digits (e.g. a phone number)
    # anywhere in the site files.
    for name, text in site_texts.items():
        assert not re.search(r"\d{10}", text), (
            f"10-digit number found in website/{name}"
        )

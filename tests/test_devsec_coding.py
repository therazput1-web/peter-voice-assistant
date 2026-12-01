"""Tests for peter.devsec.coding (Phase 7, items 46-48).

Template generation only — no LLM, no execution of generated code.
The sample user in fixtures is the fictional "Alex".
"""

from __future__ import annotations

import pytest

from peter.devsec import coding as devsec_coding


@pytest.mark.parametrize("language,kind", [
    ("python", "hello"), ("python", "function"), ("python", "class"),
    ("python", "cli"), ("python", "test"),
    ("java", "hello"), ("java", "function"), ("java", "class"),
    ("cpp", "hello"), ("cpp", "function"), ("cpp", "class"),
    ("javascript", "hello"), ("javascript", "function"), ("javascript", "class"),
])
def test_generate_snippet_all_languages_and_kinds(language, kind) -> None:
    result = devsec_coding.generate_snippet(language, kind, name="Alex")
    assert result["ok"] is True, result
    assert result["language"] == language
    assert result["kind"] == kind
    assert "Alex" in result["code"]
    assert "TODO(Alex)" in result["code"] or "Hello, Alex" in result["code"] \
        or 'default="Alex"' in result["code"]  # CLI scaffold uses an argparse default


def test_python_snippets_compile() -> None:
    for kind in ("hello", "function", "class", "cli", "test"):
        result = devsec_coding.generate_snippet("python", kind, name="Alex")
        assert result["ok"] is True
        compile(result["code"], f"<{kind}>", "exec")


def test_generate_snippet_rejects_bad_input() -> None:
    assert devsec_coding.generate_snippet("rust", "hello")["ok"] is False
    assert devsec_coding.generate_snippet("python", "wizard")["ok"] is False
    assert devsec_coding.generate_snippet("python", "hello", name="")["ok"] is False
    assert devsec_coding.generate_snippet("python", "hello", name=123)["ok"] is False
    assert devsec_coding.generate_snippet("PYTHON", "hello")["ok"] is True


def test_generate_html_page_escapes_input() -> None:
    result = devsec_coding.generate_html_page(
        "Alex <b>Page</b>",
        [("Intro", "Hello <script>alert(1)</script>")],
        author="Alex",
    )
    assert result["ok"] is True
    assert "<script>" not in result["html"]
    assert "&lt;script&gt;" in result["html"]
    assert "<h1>Alex &lt;b&gt;Page&lt;/b&gt;</h1>" in result["html"]


def test_generate_html_page_rejects_bad_input() -> None:
    assert devsec_coding.generate_html_page("")["ok"] is False
    assert devsec_coding.generate_html_page("T", sections="nope")["ok"] is False
    assert devsec_coding.generate_html_page("T", sections=[("only-one",)])["ok"] is False
    assert devsec_coding.generate_html_page("T", sections=[("H", "B")])["ok"] is True


def test_generate_css_themes() -> None:
    light = devsec_coding.generate_css("light")
    dark = devsec_coding.generate_css("dark")
    assert light["ok"] is True and dark["ok"] is True
    assert light["css"] != dark["css"]
    assert "#ffffff" in light["css"]
    assert devsec_coding.generate_css("neon")["ok"] is False


def test_generate_pdf_report_with_reportlab(tmp_path) -> None:
    # reportlab is an optional backend (the text fallback is by
    # design); skip — do not fail — on a checkout without it.
    pytest.importorskip(
        "reportlab",
        reason="reportlab not installed; PDF backend is optional",
    )
    out = tmp_path / "alex-report.pdf"
    result = devsec_coding.generate_pdf_report(
        "Alex Report", [("Summary", "Everything is fine.")], out
    )
    assert result["ok"] is True, result
    assert result["backend"] == "reportlab"
    data = out.read_bytes()
    assert data.startswith(b"%PDF")


def test_generate_pdf_report_text_fallback_helper(tmp_path) -> None:
    out = tmp_path / "alex-report.pdf"
    target = devsec_coding._write_text_report(
        out, "Alex Report", [("Summary", "Fallback text.")]
    )
    assert target.suffix == ".txt"
    text = target.read_text(encoding="utf-8")
    assert "Alex Report" in text and "Fallback text." in text
    assert "reportlab" in text


def test_generate_pdf_report_rejects_bad_input(tmp_path) -> None:
    assert devsec_coding.generate_pdf_report("", [], tmp_path / "x.pdf")["ok"] is False
    assert devsec_coding.generate_pdf_report("T", "nope", tmp_path / "x.pdf")["ok"] is False
    assert devsec_coding.generate_pdf_report(
        "T", [], tmp_path / "x.docx")["ok"] is False

"""Tests for the accessibility / usability audit (PETER 4.1 P9 item 190).

These tests pin down what the audit actually measured — they do not
claim WCAG conformance. See ``docs/audit/accessibility-2026-12-01.md``:

* the dashboard pages' structural properties (``lang``, title,
  headings, ``<th>``) as rendered by ``render_dashboard``;
* the two text-contrast ratios the audit measured, recomputed here
  from the same CSS values (``#666`` muted text and default body
  text on white, both >= 4.5:1 for normal text);
* the CLI error/confirmation wording the audit verified;
* that the audit document exists and carries its honest limits
  (no WCAG level claimed, no real users).

Known FAIL findings (A-17 unlabeled token input, A-18 no focus
style, A-20 no viewport meta) are recorded in the audit document,
not hidden: ``test_audit_document_records_open_findings`` guards
that record. When a finding is fixed, update both the document and
the matching test — do not delete the test silently.
"""

import os

import pytest

from peter.dashboard import WORKFLOWS_PAGE, render_dashboard
from peter.update import main as update_main

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT_DOC = os.path.join(
    REPO_ROOT, "docs", "audit", "accessibility-2026-12-01.md")


def _sample_data():
    return {
        "version": "4.0.0", "language": "hi-IN", "battery": "--",
        "month_total": 0, "reminders": [], "expenses": [],
        "deadlines": [], "history": [], "memories": [], "privacy": {},
    }


def _relative_luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
              for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground: str, background: str) -> float:
    lighter = max(_relative_luminance(foreground),
                  _relative_luminance(background))
    darker = min(_relative_luminance(foreground),
                 _relative_luminance(background))
    return (lighter + 0.05) / (darker + 0.05)


# -- dashboard structure (audit items A-11..A-14) ------------------------------

def test_dashboard_renders_lang_title_headings_and_table_headers():
    html = render_dashboard(_sample_data())
    assert '<html lang="en">' in html  # A-11 (see A-07 caveat in doc)
    assert "<title>Peter — dashboard</title>" in html  # A-12
    assert html.count("<h1>") == 1  # A-13
    assert html.count("<h2>") == 6  # A-13
    assert "<th>" in html  # A-14
    assert "<title>Peter — workflows</title>" in WORKFLOWS_PAGE  # A-12


# -- measured contrast (audit item A-16) ---------------------------------------

def test_dashboard_text_contrast_meets_aa_normal_text():
    # Values taken from the actual CSS in peter/dashboard.py
    # (body default text; p.muted{color:#666}) on a white page.
    assert _contrast_ratio("000000", "ffffff") >= 4.5
    assert _contrast_ratio("666666", "ffffff") >= 4.5
    # The measured muted-text ratio the audit records.
    assert _contrast_ratio("666666", "ffffff") == pytest.approx(5.74, abs=0.01)


# -- known open findings are recorded, not hidden ------------------------------

def test_audit_document_exists_and_states_its_limits():
    assert os.path.isfile(AUDIT_DOC)
    with open(AUDIT_DOC, encoding="utf-8") as handle:
        text = handle.read()
    assert "No WCAG conformance level" in text
    assert "No real users" in text
    assert "No screen-reader test was done" in text
    assert "Android Accessibility Service" in text  # scope distinction


def test_audit_document_records_open_findings():
    with open(AUDIT_DOC, encoding="utf-8") as handle:
        text = handle.read()
    for finding in ("A-17", "A-18", "A-20", "A-21", "A-23"):
        assert finding in text
    # A-17 as it stands today: the workflows token input has no label.
    # If that is fixed, update this test and the audit document together.
    assert "<label" not in WORKFLOWS_PAGE
    assert 'id="token"' in WORKFLOWS_PAGE


# -- CLI wording the audit verified (A-05, A-10) -------------------------------

def test_update_cli_unknown_action_prints_usage(capsys):
    assert update_main(["frobnicate"]) == 2
    out = capsys.readouterr().out
    assert "Usage:" in out
    assert "never downloads or installs anything" in out


def test_rollback_without_confirm_prints_retry_command(capsys):
    assert update_main(["rollback"]) == 2
    out = capsys.readouterr().out
    assert "confirm" in out
    assert "Stop Peter first" in out


def test_cli_output_uses_no_ansi_colour():
    # A-09: no information conveyed by colour alone — there is no
    # colour at all in the CLI output paths the audit checked.
    for rel in ("main.py", "peter/update.py"):
        with open(os.path.join(REPO_ROOT, rel), encoding="utf-8") as handle:
            assert "\x1b[" not in handle.read(), rel

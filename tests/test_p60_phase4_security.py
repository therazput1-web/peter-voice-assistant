"""PETER 6.0 Phase 4 — Bandit MEDIUM triage: tests for the real fixes.

- B307 (``peter/core.py``): ``safe_calculate`` no longer uses ``eval``;
  a small AST evaluator handles arithmetic only.
- B314 (``peter/secondbrain.py``): ``_read_docx_file`` refuses any
  ``word/document.xml`` carrying a DOCTYPE / ENTITY declaration, so a
  crafted .docx cannot smuggle a billion-laughs payload into the index.

The remaining 24 MEDIUM findings were triaged as false positives or
accepted risks and are documented in
``~/workspace/peter-phase60-4/security/progress.md`` (the ``# nosec``
comments at each site carry the short reason).
"""

import time
import zipfile

import pytest

from peter.core import safe_calculate
from peter.secondbrain import SecondBrain, _read_docx_file


# ------------------------------------------------------------- B307: calculator


@pytest.mark.parametrize(
    "expr, expected",
    [
        ("45 * 12", 540),
        ("2+3*4", 14),
        ("(2+3)*4", 20),
        ("5/2", 2.5),
        ("10%3", 1),
        ("-5+3", -2),
        ("5.5+1", 6.5),
        (" 3 + 4 ", 7),
        ("5.", 5.0),
        (".5+1", 1.5),
        ("2 plus 3", 5),
        ("10 minus 4", 6),
        ("6 times 7", 42),
        ("8 divided by 2", 4.0),
        ("५+३", 8),
        ("-(2+3)", -5),
        ("+5", 5),
    ],
)
def test_safe_calculate_arithmetic_unchanged(expr, expected):
    """The AST evaluator answers exactly like the old eval did."""
    assert safe_calculate(expr) == expected


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('x')",
        "[1, 2]",
        "{'a': 1}",
        "1; import os",
        "(lambda: 1)()",
        "().__class__.__base__",
        "open('/etc/passwd').read()",
        "1/0",
        "9**9",
        "1e5",
        "True",
        "()",
        "(5",
        "",
        "2..3",
        "a+b",
        "5 if True else 6",
        "sum([1, 2])",
    ],
)
def test_safe_calculate_rejects_non_arithmetic(expr):
    """No names, calls, attributes, subscripts or syntax tricks evaluate."""
    with pytest.raises(ValueError):
        safe_calculate(expr)


def test_safe_calculate_length_cap():
    """The 100-char cap holds; a 100-digit integer still computes exactly."""
    assert safe_calculate("9" * 100) == int("9" * 100)
    with pytest.raises(ValueError):
        safe_calculate("9" * 101)


# ------------------------------------------------------------- B314: docx XML


def _make_docx(path, document_xml):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("_rels/.rels", "<Relationships/>")


def _normal_docx_xml(text):
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>" + text + "</w:t></w:r></w:p></w:body></w:document>"
    )


def _billion_laughs_xml():
    """Classic entity-expansion bomb: 9 levels, 10x each (~1 GB from ~1 KB)."""
    parts = [
        '<?xml version="1.0"?>',
        "<!DOCTYPE w:document [",
        '<!ENTITY a "0123456789">',
    ]
    prev = "a"
    for i, letter in enumerate("bcdefghij"):
        parts.append(
            f'<!ENTITY {letter} "' + "".join(f"&{prev};" for _ in range(10)) + '">'
        )
        prev = letter
    parts.append("]>")
    parts.append(
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>&j;</w:t></w:r></w:p></w:body></w:document>"
    )
    return "".join(parts)


def test_read_docx_normal_file_still_parses(tmp_path):
    path = tmp_path / "notes.docx"
    _make_docx(path, _normal_docx_xml("DBMS normalisation removes duplicate data."))
    assert _read_docx_file(str(path)) == "DBMS normalisation removes duplicate data."


def test_read_docx_refuses_billion_laughs(tmp_path):
    """A DOCTYPE/ENTITY document.xml is refused, never expanded."""
    path = tmp_path / "evil.docx"
    _make_docx(path, _billion_laughs_xml())
    start = time.monotonic()
    assert _read_docx_file(str(path)) == ""
    assert time.monotonic() - start < 5.0


def test_read_docx_refuses_entity_without_doctype(tmp_path):
    """An ENTITY declaration on its own is refused too."""
    xml = (
        '<?xml version="1.0"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main">'
        "<!ENTITY x 'boom'>"
        "<w:body><w:p><w:r><w:t>hello</w:t></w:r></w:p></w:body></w:document>"
    )
    path = tmp_path / "entity.docx"
    _make_docx(path, xml)
    assert _read_docx_file(str(path)) == ""


def test_read_docx_refuses_doctype_without_entity(tmp_path):
    """Any DOCTYPE is refused, even one with no ENTITY declarations."""
    xml = (
        '<?xml version="1.0"?>'
        "<!DOCTYPE w:document>"
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>hello</w:t></w:r></w:p></w:body></w:document>"
    )
    path = tmp_path / "doctype.docx"
    _make_docx(path, xml)
    assert _read_docx_file(str(path)) == ""


def test_second_brain_does_not_index_hostile_docx(tmp_path):
    """End to end: a hostile .docx contributes no chunks to the index."""
    files_dir = tmp_path / "peter-files"
    files_dir.mkdir()
    brain = SecondBrain(
        files_dir=str(files_dir),
        index_path=str(tmp_path / "secondbrain.db"),
        project_root=str(tmp_path),
    )
    _make_docx(files_dir / "evil.docx", _billion_laughs_xml())
    _make_docx(
        files_dir / "good.docx",
        _normal_docx_xml("DBMS normalisation removes duplicate data."),
    )
    stats = brain.build()
    assert stats["files"] == 2
    assert brain.search("0123456789") == []
    hits = brain.search("normalisation duplicate data")
    assert hits and "normalisation" in hits[0]["text"]

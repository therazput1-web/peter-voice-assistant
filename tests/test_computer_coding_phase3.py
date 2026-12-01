"""Coding agent Phase 3 tests (item 3B.10): multi-file specs and
patch-style edits, all inside the files-dir sandbox.
"""

from __future__ import annotations

import pytest

from peter.computer import coding as ccoding


@pytest.fixture
def root(tmp_path, monkeypatch):
    files = tmp_path / "files"
    files.mkdir()
    monkeypatch.setenv("PETER_FILES_DIR", str(files))
    return files


def test_generate_project_writes_every_file(root) -> None:
    result = ccoding.generate_project_from_spec({
        "files": [
            {"kind": "python", "name": "main.py",
             "content": "print('hello Alex')\n"},
            {"kind": "markdown", "name": "notes.md",
             "title": "Notes", "sections": ["One", "Two"]},
            {"kind": "html", "name": "page.html",
             "title": "Page", "sections": ["Hi"]},
        ]}, root=str(root))
    assert result["ok"] is True
    assert result["count"] == 3
    assert (root / "main.py").read_text() == "print('hello Alex')\n"
    assert "# Notes" in (root / "notes.md").read_text()
    assert "<h1>Page</h1>" in (root / "page.html").read_text()


def test_generate_project_validates_all_names_first(root) -> None:
    result = ccoding.generate_project_from_spec({
        "files": [
            {"kind": "python", "name": "good.py", "content": "x = 1\n"},
            {"kind": "python", "name": "../evil.py", "content": "x = 2\n"},
        ]}, root=str(root))
    assert result["ok"] is False
    assert not (root / "good.py").exists()  # nothing was written
    assert not (root / "evil.py").exists()


def test_generate_project_needs_a_files_list(root) -> None:
    assert ccoding.generate_project_from_spec({}, root=str(root))["ok"] is False
    assert ccoding.generate_project_from_spec(
        {"files": []}, root=str(root))["ok"] is False


def test_apply_patch_replaces_exactly_once(root) -> None:
    target = root / "notes.txt"
    target.write_text("Hello Alex\nGoodbye Alex\n", encoding="utf-8")
    result = ccoding.apply_patch(
        str(target), "Goodbye Alex", "See you Alex", root=str(root))
    assert result["ok"] is True
    assert result["path"] == str(target)
    assert target.read_text() == "Hello Alex\nSee you Alex\n"


def test_apply_patch_refuses_ambiguous_and_missing(root) -> None:
    target = root / "notes.txt"
    target.write_text("Alex and Alex\n", encoding="utf-8")
    result = ccoding.apply_patch(str(target), "Alex", "Bob", root=str(root))
    assert result["ok"] is False
    assert "2 times" in result["error"]
    assert target.read_text() == "Alex and Alex\n"  # unchanged
    result = ccoding.apply_patch(
        str(target), "nobody here", "Bob", root=str(root))
    assert result["ok"] is False
    assert "not found" in result["error"]


def test_apply_patch_refuses_outside_root_and_missing_file(tmp_path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("hello\n", encoding="utf-8")
    result = ccoding.apply_patch(str(outside), "hello", "hi",
                                 root=str(tmp_path / "files"))
    assert result["ok"] is False
    assert "blocked" in result["error"]
    result = ccoding.apply_patch(str(tmp_path / "files" / "nope.txt"),
                                 "a", "b", root=str(tmp_path / "files"))
    assert result["ok"] is False
    assert "no such file" in result["error"]


def test_apply_patch_refuses_binary_files(root) -> None:
    target = root / "photo.png"
    target.write_bytes(b"\x89PNG\r\n\x1a\n")
    result = ccoding.apply_patch(str(target), "x", "y", root=str(root))
    assert result["ok"] is False
    assert "only text files" in result["error"]

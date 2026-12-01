"""Coding-agent scaffolding tests (Phase 3 prep, items 3B.8, 3B.11-3B.12).

Real filesystem tests only inside pytest tmp dirs; test commands run
only the allow-listed ``python -m pytest`` / ``--version`` forms.
The sample user in fixtures is the fictional "Alex".
"""

from __future__ import annotations

import pytest

from peter.computer import coding as computer_coding


@pytest.fixture
def files_dir(tmp_path, monkeypatch):
    target = tmp_path / "peter-files"
    target.mkdir()
    monkeypatch.setenv("PETER_FILES_DIR", str(target))
    return target


def test_generate_python_file_from_spec(files_dir) -> None:
    result = computer_coding.generate_file_from_spec({
        "kind": "python",
        "name": "hello_alex.py",
        "title": "Hello Alex",
        "content": "def greet():\n    return 'hello Alex'\n",
    })
    assert result["ok"] is True
    assert result["kind"] == "python"
    path = result["path"]
    assert path.startswith(str(files_dir))
    assert "def greet():" in open(path, encoding="utf-8").read()


def test_generate_file_defaults_content_and_name(files_dir) -> None:
    result = computer_coding.generate_file_from_spec({
        "kind": "markdown", "title": "Alex Notes",
        "sections": ["Shopping", "Ideas"],
    })
    assert result["ok"] is True
    text = open(result["path"], encoding="utf-8").read()
    assert text.startswith("# Alex Notes")
    assert "## Shopping" in text
    assert result["path"].endswith("alex-notes.md")


def test_generate_file_rejects_unsafe_names() -> None:
    for bad in ("../escape.py", "/abs/path.py", "notes.py.exe",
                "script.sh", "", "a/b/c.py"):
        result = computer_coding.generate_file_from_spec(
            {"kind": "python", "name": bad, "content": "x = 1\n"})
        assert result["ok"] is False, bad
    assert computer_coding.generate_file_from_spec(
        {"kind": "wizard", "name": "x.py"})["ok"] is False
    assert computer_coding.generate_file_from_spec(
        "not a dict")["ok"] is False


def test_generated_code_is_written_not_executed(files_dir, tmp_path) -> None:
    marker = tmp_path / "ran.txt"
    result = computer_coding.generate_file_from_spec({
        "kind": "python", "name": "sneaky.py",
        "content": f"open({str(marker)!r}, 'w').write('ran')\n",
    })
    assert result["ok"] is True
    assert not marker.exists()


def test_run_version_probe_passes() -> None:
    result = computer_coding.run_test_command("python3", ["--version"])
    assert result["ok"] is True
    assert result["passed"] is True
    assert result["returncode"] == 0
    assert "Python 3" in result["stdout"]


def test_run_pytest_pass_and_fail(files_dir) -> None:
    passing = files_dir / "test_alex_pass.py"
    passing.write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    result = computer_coding.run_test_command(
        "python3", ["-m", "pytest", str(passing)])
    assert result["ok"] is True
    assert result["passed"] is True
    assert "1 passed" in result["stdout"]

    failing = files_dir / "test_alex_fail.py"
    failing.write_text(
        "def test_no():\n    assert 1 == 2\n", encoding="utf-8")
    failed = computer_coding.run_test_command(
        "python3", ["-m", "pytest", str(failing)])
    assert failed["ok"] is True
    assert failed["passed"] is False
    assert failed["returncode"] != 0


def test_run_test_command_refuses_anything_else(files_dir, tmp_path) -> None:
    assert computer_coding.run_test_command(
        "python3", ["-m", "pip", "install", "requests"])["ok"] is False
    assert computer_coding.run_test_command(
        "rm", ["-rf", "/"])["ok"] is False
    assert computer_coding.run_test_command(
        "python3", ["-c", "print(1)"])["ok"] is False
    assert computer_coding.run_test_command("python3", [])["ok"] is False
    outside = tmp_path / "outside_test.py"
    outside.write_text("def test_x():\n    assert True\n", encoding="utf-8")
    refused = computer_coding.run_test_command(
        "python3", ["-m", "pytest", str(outside)])
    assert refused["ok"] is False
    assert "blocked" in refused["error"]
    missing = computer_coding.run_test_command(
        "python3", ["-m", "pytest", str(files_dir / "nope.py")])
    assert missing["ok"] is False


def test_html_hook_writes_a_real_page(files_dir) -> None:
    result = computer_coding.create_html_page(
        "Alex Page", "hello Alex", css="h1 { color: navy; }")
    assert result["ok"] is True
    text = open(result["path"], encoding="utf-8").read()
    assert text.startswith("<!DOCTYPE html>")
    assert "<title>Alex Page</title>" in text
    assert "hello Alex" in text
    assert "color: navy" in text


def test_pdf_hook_writes_a_real_pdf(files_dir) -> None:
    result = computer_coding.generate_pdf(
        "Alex Notes", ["line one", "line two"])
    assert result["ok"] is True
    data = open(result["path"], "rb").read()
    assert data.startswith(b"%PDF-1.4")
    assert data.rstrip().endswith(b"%%EOF")
    assert b"startxref" in data
    from pypdf import PdfReader

    reader = PdfReader(result["path"])
    assert "Alex Notes" in reader.pages[0].extract_text()
    assert "line one" in reader.pages[0].extract_text()


def test_html_hook_rejects_bad_filename(files_dir) -> None:
    result = computer_coding.create_html_page("X", filename="notes.txt")
    assert result["ok"] is False

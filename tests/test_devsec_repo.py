"""Tests for peter.devsec.repo (Phase 7, items 51-52).

Read-only analysis of fixture repos built in pytest tmp dirs. No
network, no API calls. The sample user in fixtures is fictional.
"""

from __future__ import annotations

import pytest

from peter.devsec import repo as devsec_repo


@pytest.fixture
def sample_repo(tmp_path):
    (tmp_path / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    (tmp_path / "main.js").write_text("console.log('hi');\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Alex Project\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("requests==2.34.2\n# comment\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = [\n    "pytest==8.3.4",\n]\n', encoding="utf-8"
    )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_app.py").write_text("def test_greet():\n    assert True\n", encoding="utf-8")
    (tmp_path / ".coveragerc").write_text("[run]\n", encoding="utf-8")
    return tmp_path


def test_analyse_repo_counts_files_and_languages(sample_repo) -> None:
    result = devsec_repo.analyse_repo(sample_repo)
    assert result["ok"] is True
    assert result["total_files"] == 7
    assert result["by_language"]["Python"] == 2  # app.py + test_app.py
    assert result["by_language"]["JavaScript"] == 1
    assert result["total_lines"] == 10  # app.py 2 + main.js 1 + README 1 + pyproject 4 + test 2
    assert result["test_files"] == 1
    assert result["has_tests"] is True
    assert result["has_tests_dir"] is True
    assert result["has_readme"] is True
    assert result["has_license"] is False
    assert "requirements.txt" in result["dependency_files"]
    assert "requests" in result["dependencies"]
    assert "pytest" in result["dependencies"]
    assert ".coveragerc" in result["coverage_markers"]


def test_analyse_repo_skips_cache_dirs(tmp_path) -> None:
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    (cache / "junk.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "real.py").write_text("y = 2\n", encoding="utf-8")
    result = devsec_repo.analyse_repo(tmp_path)
    assert result["ok"] is True
    assert result["total_files"] == 1
    assert result["by_language"] == {"Python": 1}


def test_analyse_repo_rejects_bad_paths(tmp_path) -> None:
    assert devsec_repo.analyse_repo(tmp_path / "missing")["ok"] is False
    target = tmp_path / "file.txt"
    target.write_text("hi", encoding="utf-8")
    assert devsec_repo.analyse_repo(target)["ok"] is False


def test_review_checklist_flags_missing_pieces(tmp_path) -> None:
    (tmp_path / "only.py").write_text("x = 1\n", encoding="utf-8")
    analysis = devsec_repo.analyse_repo(tmp_path)
    checklist = devsec_repo.review_checklist(analysis)
    assert checklist["ok"] is True
    by_item = {item["item"]: item for item in checklist["items"]}
    assert by_item["Tests present"]["status"] == "warn"
    assert by_item["README present"]["status"] == "warn"
    assert by_item["Licence present"]["status"] == "warn"
    assert by_item["Primary language identified"]["status"] == "pass"


def test_review_checklist_passes_complete_repo(sample_repo) -> None:
    analysis = devsec_repo.analyse_repo(sample_repo)
    checklist = devsec_repo.review_checklist(analysis)
    by_item = {item["item"]: item for item in checklist["items"]}
    assert by_item["Tests present"]["status"] == "pass"
    assert by_item["Coverage config present"]["status"] == "pass"
    assert by_item["Dependencies declared"]["status"] == "pass"
    assert by_item["README present"]["status"] == "pass"


def test_review_checklist_rejects_bad_analysis() -> None:
    assert devsec_repo.review_checklist({"ok": False})["ok"] is False
    assert devsec_repo.review_checklist("nope")["ok"] is False

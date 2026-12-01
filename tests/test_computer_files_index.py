"""Persistent ranked file index tests (Phase 3, item 3B.9).

build_index saves metadata + term frequencies; load_index reports
fresh/stale honestly; ranked_content_search scores by term
frequency with a filename bonus and rebuilds a stale index.
"""

from __future__ import annotations

import time

import pytest

from peter.computer.files import FileIntelligence


@pytest.fixture
def root(tmp_path, monkeypatch):
    files = tmp_path / "files"
    files.mkdir()
    (files / "notes.txt").write_text(
        "Alex loves mangoes. Mangoes are sweet. Mangoes every day.\n",
        encoding="utf-8")
    (files / "mango-recipe.md").write_text(
        "A mango recipe with one mango.\n", encoding="utf-8")
    (files / "other.txt").write_text(
        "Nothing about fruit here.\n", encoding="utf-8")
    index = tmp_path / "file-index.json"
    monkeypatch.setenv("PETER_FILE_INDEX_PATH", str(index))
    return files


def test_build_and_load_index_is_fresh(root) -> None:
    intel = FileIntelligence(str(root))
    built = intel.build_index()
    assert built["ok"] is True
    assert built["files_indexed"] == 3
    loaded = intel.load_index()
    assert loaded["ok"] is True
    assert loaded["fresh"] is True
    assert len(loaded["files"]) == 3
    notes = next(f for f in loaded["files"]
                 if f["relative"] == "notes.txt")
    assert notes["terms"]["mangoes"] == 3


def test_index_goes_stale_after_a_change(root) -> None:
    intel = FileIntelligence(str(root))
    intel.build_index()
    time.sleep(0.01)
    (root / "notes.txt").write_text("Changed completely.\n",
                                    encoding="utf-8")
    loaded = intel.load_index()
    assert loaded["ok"] is True
    assert loaded["fresh"] is False


def test_ranked_search_orders_by_term_frequency(root) -> None:
    intel = FileIntelligence(str(root))
    result = intel.ranked_content_search("mangoes")
    assert result["ok"] is True
    files = result["files"]
    assert len(files) == 1
    assert files[0]["relative"] == "notes.txt"
    assert files[0]["score"] == 3
    assert files[0]["match_count"] >= 1
    assert files[0]["lines"]


def test_ranked_search_filename_bonus(root) -> None:
    intel = FileIntelligence(str(root))
    result = intel.ranked_content_search("mango recipe")
    assert result["ok"] is True
    # mango-recipe.md wins on the filename bonus even though
    # notes.txt mentions mangoes more often.
    assert result["files"][0]["relative"] == "mango-recipe.md"


def test_ranked_search_rebuilds_when_no_index_exists(root) -> None:
    intel = FileIntelligence(str(root))
    result = intel.ranked_content_search("mangoes")
    assert result["ok"] is True
    assert result["files"][0]["relative"] == "notes.txt"


def test_ranked_search_validates_input(root) -> None:
    intel = FileIntelligence(str(root))
    assert intel.ranked_content_search("  ")["ok"] is False
    assert intel.ranked_content_search("mango", max_results=0)["ok"] is False
    assert intel.ranked_content_search("zzzznope")["files"] == []

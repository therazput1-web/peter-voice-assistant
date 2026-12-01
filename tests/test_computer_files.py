"""File intelligence tests (Phase 3 prep, items 3B.9-3B.10).

Real filesystem tests only inside pytest tmp dirs. The sample files
belong to the fictional user "Alex".
"""

from __future__ import annotations

import pytest

from peter.computer.files import FileIntelligence, FileSandbox


@pytest.fixture
def root(tmp_path):
    files = tmp_path / "peter-files"
    (files / "notes").mkdir(parents=True)
    (files / "notes" / "alex-todo.md").write_text(
        "# Alex todo\nBuy milk\nCall Sam\n", encoding="utf-8")
    (files / "notes" / "shopping.txt").write_text(
        "milk\neggs\nmilk\n", encoding="utf-8")
    (files / "notes" / "shopping-copy.txt").write_text(
        "milk\neggs\nmilk\n", encoding="utf-8")
    (files / "diary.txt").write_text("Alex went running.\n", encoding="utf-8")
    (files / "photo.png").write_bytes(b"\x89PNG-not-really-a-photo")
    return files


@pytest.fixture
def intel(root):
    return FileIntelligence(str(root))


def test_index_lists_files_with_metadata(intel) -> None:
    index = intel.index_files()
    assert index["ok"] is True
    names = sorted(f["name"] for f in index["files"])
    assert names == ["alex-todo.md", "diary.txt", "photo.png",
                     "shopping-copy.txt", "shopping.txt"]
    todo = next(f for f in index["files"] if f["name"] == "alex-todo.md")
    assert todo["is_text"] is True
    assert todo["relative"] == "notes/alex-todo.md"
    photo = next(f for f in index["files"] if f["name"] == "photo.png")
    assert photo["is_text"] is False


def test_index_filters_by_extension(intel) -> None:
    index = intel.index_files(extensions=(".md",))
    assert [f["name"] for f in index["files"]] == ["alex-todo.md"]


def test_index_of_missing_root_is_empty(tmp_path) -> None:
    intel = FileIntelligence(str(tmp_path / "does-not-exist"))
    assert intel.index_files() == {
        "ok": True, "root": intel.root, "files": []}


def test_search_files_by_name(intel) -> None:
    result = intel.search_files("shop")
    assert result["ok"] is True
    assert sorted(f["name"] for f in result["files"]) == [
        "shopping-copy.txt", "shopping.txt"]
    assert intel.search_files("  ")["ok"] is False


def test_content_search_finds_lines(intel) -> None:
    result = intel.content_search("milk")
    assert result["ok"] is True
    by_name = {f["relative"]: f for f in result["files"]}
    assert by_name["notes/shopping.txt"]["lines"] == [1, 3]
    assert by_name["notes/shopping.txt"]["match_count"] == 2
    assert by_name["notes/alex-todo.md"]["lines"] == [2]
    # The binary-looking file is never content-searched.
    assert "photo.png" not in str(result["files"])
    assert intel.content_search("  ")["ok"] is False
    assert intel.content_search("milk", max_results=0)["ok"] is False


def test_summarize_text_and_binary_files(intel, root) -> None:
    summary = intel.summarize_file(str(root / "notes" / "alex-todo.md"))
    assert summary["ok"] is True
    assert summary["lines"] == 3
    assert summary["words"] == 7
    assert summary["preview"][0] == "# Alex todo"
    assert summary["truncated"] is False
    photo = intel.summarize_file(str(root / "photo.png"))
    assert photo["ok"] is True
    assert photo["is_text"] is False
    assert photo["lines"] is None
    assert photo["preview"] == []
    assert intel.summarize_file(str(root / "nope.txt"))["ok"] is False


def test_find_duplicates_groups_identical_content(intel) -> None:
    result = intel.find_duplicates()
    assert result["ok"] is True
    assert len(result["groups"]) == 1
    group = result["groups"][0]
    assert group["files"] == [
        "notes/shopping-copy.txt", "notes/shopping.txt"]
    assert group["size_bytes"] == len("milk\neggs\nmilk\n")


def test_paths_outside_root_are_refused(intel, tmp_path) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_text("do not read", encoding="utf-8")
    assert intel.summarize_file(str(outside))["ok"] is False
    assert "blocked" in intel.summarize_file(str(outside))["error"]
    sandbox = FileSandbox(str(tmp_path / "peter-files"))
    with pytest.raises(PermissionError):
        sandbox.resolve(str(outside))


def test_symlink_escape_is_refused(intel, tmp_path, root) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("do not read", encoding="utf-8")
    link = root / "sneaky.txt"
    link.symlink_to(secret)
    assert intel.summarize_file(str(link))["ok"] is False


def test_resolve_inside_rejects_traversal(intel) -> None:
    sandbox = intel.sandbox
    with pytest.raises((PermissionError, ValueError)):
        sandbox.resolve_inside("../escape.txt")
    with pytest.raises((PermissionError, ValueError)):
        sandbox.resolve_inside("notes/../../escape.txt")
    ok = sandbox.resolve_inside("notes/alex-todo.md")
    assert ok.endswith("notes/alex-todo.md")

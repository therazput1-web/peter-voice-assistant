"""Per-tool sandbox (Phase 2, A2.6 / 2C.19)."""

import pytest

from peter import sandbox


def test_peter_files_is_allowed(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path / "peter-files"))
    target = str(tmp_path / "peter-files" / "notes.txt")
    assert sandbox.is_path_allowed(target) is True
    assert sandbox.guard_read(target).endswith("notes.txt")


def test_outside_is_blocked(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path / "peter-files"))
    assert sandbox.is_path_allowed("/etc/passwd") is False
    assert sandbox.is_path_allowed(str(tmp_path / "elsewhere.txt")) is False
    with pytest.raises(PermissionError):
        sandbox.guard_read("/etc/passwd")


def test_symlink_escape_is_blocked(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path / "peter-files"))
    allowed = tmp_path / "peter-files"
    allowed.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    link = allowed / "link.txt"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("symlinks unavailable")
    assert sandbox.is_path_allowed(str(link)) is False


def test_empty_path_is_blocked() -> None:
    assert sandbox.is_path_allowed("") is False


def test_network_permission() -> None:
    from peter.tools.registry import Tool

    read_only = Tool(name="a", description="a", keywords=("a",),
                     permissions=("read",))
    net = Tool(name="b", description="b", keywords=("b",),
               permissions=("read", "network"))
    assert sandbox.tool_may_use_network(read_only) is False
    assert sandbox.tool_may_use_network(net) is True

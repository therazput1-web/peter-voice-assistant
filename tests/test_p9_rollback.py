"""Tests for secure update rollback (PETER 4.1 P9 item 188).

Covers the real mechanism in ``peter.update``: pre-update snapshot
(app files + ``peter.db`` with a SHA-256 manifest), verification,
and restore. The core proof is byte-exact: snapshot, then corrupt /
modify / delete the live files, then restore and compare hashes
with the originals.

No network, no real ``~/.peter`` store: every test points the
snapshot root, app root and database at ``tmp_path``.
"""

import hashlib
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from peter.update import (
    create_snapshot,
    find_snapshot,
    list_snapshots,
    main,
    restore_snapshot,
    verify_snapshot,
)

APP_FILES = {
    "peter/__init__.py": b'__version__ = "4.0.0"\n',
    "peter/foo.py": b"def answer():\n    return 42\n",
    "peter/sub/bar.py": b"# nested module\n",
    "main.py": b"print('peter')\n",
    "peter.py": b"print('legacy entry')\n",
    "pyproject.toml": b"[project]\nname = \"peter\"\n",
    "requirements.txt": b"requests\n",
}

DB_BYTES = b"SQLite format 3\x00fake-db-bytes-v1"
DB_WAL_BYTES = b"fake-wal-bytes"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture()
def app_root(tmp_path):
    """A fake app tree (source files + database) to snapshot."""
    root = tmp_path / "app"
    for rel, data in APP_FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (root / "peter" / "__pycache__").mkdir(exist_ok=True)
    (root / "peter" / "__pycache__" / "foo.cpython-312.pyc").write_bytes(
        b"compiled")
    db = tmp_path / "peter.db"
    db.write_bytes(DB_BYTES)
    (tmp_path / "peter.db-wal").write_bytes(DB_WAL_BYTES)
    return root


@pytest.fixture()
def store_root(tmp_path):
    return tmp_path / "snapshots"


def _db_path(app_root):
    return str(app_root.parent / "peter.db")


# -- snapshot creation -------------------------------------------------------

def test_create_snapshot_copies_app_files_and_db(app_root, store_root):
    result = create_snapshot(str(app_root), str(store_root),
                             db_path=_db_path(app_root))
    assert result["db_included"] is True
    assert len(result["files"]) == len(APP_FILES) + 2  # + db + wal
    assert os.path.isfile(
        os.path.join(result["path"], "manifest.json"))
    # __pycache__ / .pyc are regenerated, never snapshotted.
    assert not any("__pycache__" in rel or rel.endswith(".pyc")
                   for rel in result["files"])
    # Manifest hashes match the live bytes.
    for rel, data in APP_FILES.items():
        assert result["files"][rel] == _sha256(data)
    assert result["files"]["peter.db"] == _sha256(DB_BYTES)
    assert result["files"]["peter.db-wal"] == _sha256(DB_WAL_BYTES)


def test_create_snapshot_without_db(app_root, store_root):
    result = create_snapshot(str(app_root), str(store_root))
    assert result["db_included"] is False
    assert "peter.db" not in result["files"]
    assert len(result["files"]) == len(APP_FILES)


def test_create_snapshot_missing_app_root(store_root):
    with pytest.raises(FileNotFoundError):
        create_snapshot("/no/such/app/root", str(store_root))


def test_create_snapshot_empty_app_root(tmp_path, store_root):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="nothing to snapshot"):
        create_snapshot(str(empty), str(store_root))


def test_create_snapshot_skips_missing_top_level_files(tmp_path,
                                                       store_root):
    # A checkout without peter.py still snapshots what exists.
    root = tmp_path / "app"
    (root / "peter").mkdir(parents=True)
    (root / "peter" / "__init__.py").write_bytes(b"x = 1\n")
    (root / "main.py").write_bytes(b"print(1)\n")
    result = create_snapshot(str(root), str(store_root))
    assert set(result["files"]) == {"peter/__init__.py", "main.py"}


# -- verification ------------------------------------------------------------

def test_verify_snapshot_ok_and_tampered(app_root, store_root):
    result = create_snapshot(str(app_root), str(store_root),
                             db_path=_db_path(app_root))
    assert verify_snapshot(result["path"])["ok"] is True
    # Corrupt one file inside the snapshot: verification must fail.
    victim = os.path.join(result["path"], "peter", "foo.py")
    with open(victim, "ab") as handle:
        handle.write(b"# tampered\n")
    check = verify_snapshot(result["path"])
    assert check["ok"] is False
    assert any("peter/foo.py" in p for p in check["problems"])
    # Delete a snapshotted file: also a failure, not a crash.
    os.remove(os.path.join(result["path"], "main.py"))
    check = verify_snapshot(result["path"])
    assert check["ok"] is False
    assert any("missing file" in p and "main.py" in p
               for p in check["problems"])


def test_verify_snapshot_not_a_snapshot(tmp_path):
    check = verify_snapshot(str(tmp_path))
    assert check["ok"] is False
    assert check["problems"]


# -- restore: the byte-exact proof -------------------------------------------

def test_snapshot_corrupt_restore_returns_exact_bytes(app_root, store_root):
    db_path = _db_path(app_root)
    originals = {rel: _sha256(data) for rel, data in APP_FILES.items()}
    originals["peter.db"] = _sha256(DB_BYTES)
    originals["peter.db-wal"] = _sha256(DB_WAL_BYTES)
    result = create_snapshot(str(app_root), str(store_root),
                             db_path=db_path)
    # Simulate a bad update: rewrite, delete and add files.
    (app_root / "peter" / "foo.py").write_bytes(b"def answer():\n    return 0\n")
    (app_root / "main.py").write_bytes(b"print('broken update')\n")
    os.remove(app_root / "peter" / "sub" / "bar.py")
    (app_root / "peter" / "new_in_update.py").write_bytes(b"# added\n")
    (app_root / "peter.db").write_bytes(b"corrupted-db-bytes")
    os.remove(app_root.parent / "peter.db-wal")

    restored = restore_snapshot(result["path"], str(app_root),
                                db_path=db_path)
    assert restored["db_restored"] is True
    for rel, digest in originals.items():
        path = (app_root / rel) if rel != "peter.db" and \
            rel != "peter.db-wal" else \
            (app_root.parent / rel)
        assert _sha256(path.read_bytes()) == digest, rel
    # Documented limit: restore puts back what was snapshotted; it
    # does NOT delete files the update added.
    assert (app_root / "peter" / "new_in_update.py").exists()


def test_restore_refuses_tampered_snapshot(app_root, store_root):
    db_path = _db_path(app_root)
    result = create_snapshot(str(app_root), str(store_root),
                             db_path=db_path)
    (app_root / "peter" / "foo.py").write_bytes(b"def answer():\n    return 0\n")
    before = (app_root / "peter" / "foo.py").read_bytes()
    # Tamper with the snapshot itself, then try to restore.
    with open(os.path.join(result["path"], "peter", "foo.py"), "ab") as h:
        h.write(b"# tampered\n")
    with pytest.raises(ValueError, match="FAILED verification"):
        restore_snapshot(result["path"], str(app_root), db_path=db_path)
    # Nothing was touched: the live (bad) file is unchanged.
    assert (app_root / "peter" / "foo.py").read_bytes() == before


def test_restore_without_db_path_skips_database(app_root, store_root):
    result = create_snapshot(str(app_root), str(store_root),
                             db_path=_db_path(app_root))
    (app_root / "peter.db").write_bytes(b"new-db-bytes")
    restored = restore_snapshot(result["path"], str(app_root))
    assert restored["db_restored"] is False
    assert (app_root / "peter.db").read_bytes() == b"new-db-bytes"
    # App files were still restored.
    assert (app_root / "main.py").read_bytes() == APP_FILES["main.py"]


def test_restore_missing_app_root(app_root, store_root):
    result = create_snapshot(str(app_root), str(store_root))
    with pytest.raises(FileNotFoundError):
        restore_snapshot(result["path"], "/no/such/app/root")


# -- listing / lookup ----------------------------------------------------------

def test_list_and_find_snapshots(app_root, store_root):
    assert list_snapshots(str(store_root)) == []
    first = create_snapshot(str(app_root), str(store_root))
    second = create_snapshot(str(app_root), str(store_root), label="v2")
    rows = list_snapshots(str(store_root))
    assert [r["name"] for r in rows] == [second["name"], first["name"]]
    assert all(r["ok"] for r in rows)
    assert find_snapshot(str(store_root)) == second["path"]
    assert find_snapshot(str(store_root),
                         name=first["name"]) == first["path"]
    with pytest.raises(FileNotFoundError):
        find_snapshot(str(store_root), name="no-such-snapshot")
    with pytest.raises(FileNotFoundError):
        find_snapshot(str(store_root / "empty"))


def test_list_marks_tampered_snapshot(app_root, store_root):
    result = create_snapshot(str(app_root), str(store_root))
    with open(os.path.join(result["path"], "main.py"), "ab") as handle:
        handle.write(b"# tampered\n")
    rows = list_snapshots(str(store_root))
    assert rows[0]["ok"] is False
    assert rows[0]["problems"]


# -- CLI (python -m peter.update ...) ------------------------------------------

def _patch_cli(monkeypatch, app_root, store_root):
    monkeypatch.setattr("peter.update.default_snapshot_root",
                        lambda: str(store_root))
    monkeypatch.setattr("peter.update.default_app_root",
                        lambda: str(app_root))
    monkeypatch.setattr("peter.update._resolve_db_path",
                        lambda: _db_path(app_root))


def test_cli_snapshot_list_verify_rollback_roundtrip(app_root, store_root,
                                                    monkeypatch, capsys):
    _patch_cli(monkeypatch, app_root, store_root)
    assert main(["snapshot"]) == 0
    out = capsys.readouterr().out
    assert "Snapshot created" in out
    assert "peter.db is included" in out

    assert main(["list"]) == 0
    assert "verified" in capsys.readouterr().out

    name = list_snapshots(str(store_root))[0]["name"]
    assert main(["verify", name]) == 0
    assert "verified" in capsys.readouterr().out
    assert main(["verify", "no-such-snapshot"]) == 1

    # Corrupt the live tree, then roll back through the CLI.
    (app_root / "main.py").write_bytes(b"print('broken')\n")
    assert main(["rollback"]) == 2  # confirm word required
    assert (app_root / "main.py").read_bytes() == b"print('broken')\n"
    assert main(["rollback", name, "confirm"]) == 0
    assert (app_root / "main.py").read_bytes() == APP_FILES["main.py"]
    assert (app_root.parent / "peter.db").read_bytes() == DB_BYTES


def test_cli_rollback_newest_when_no_name(app_root, store_root,
                                          monkeypatch, capsys):
    _patch_cli(monkeypatch, app_root, store_root)
    assert main(["snapshot"]) == 0
    capsys.readouterr()
    (app_root / "peter" / "foo.py").write_bytes(b"bad\n")
    assert main(["rollback", "confirm"]) == 0
    assert (app_root / "peter" / "foo.py").read_bytes() == \
        APP_FILES["peter/foo.py"]


def test_cli_snapshot_no_db_note(app_root, store_root, monkeypatch, capsys):
    monkeypatch.setattr("peter.update.default_snapshot_root",
                        lambda: str(store_root))
    monkeypatch.setattr("peter.update.default_app_root",
                        lambda: str(app_root))
    monkeypatch.setattr("peter.update._resolve_db_path", lambda: None)
    assert main(["snapshot"]) == 0
    assert "rolls back app files only" in capsys.readouterr().out


def test_cli_unknown_action_returns_usage(monkeypatch, capsys):
    assert main(["frobnicate"]) == 2
    assert "Usage" in capsys.readouterr().out


def test_cli_no_args_still_only_checks(monkeypatch):
    """No-arg behaviour is unchanged: a check, never a snapshot."""
    response = Mock()
    response.json.return_value = {"tag_name": "v4.0.0",
                                  "html_url": "https://example.invalid/r"}
    response.raise_for_status.return_value = None
    with patch("peter.update.requests.get",
               return_value=response) as get:
        assert main([]) == 0
    get.assert_called_once()


# -- main.py wiring ------------------------------------------------------------

def test_main_py_update_subcommand_lists_snapshots(app_root, store_root,
                                                   monkeypatch, capsys):
    import sys

    repo_root = os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    import main as main_module

    _patch_cli(monkeypatch, app_root, store_root)
    args = SimpleNamespace(sync_action="snapshot", sync_file=None,
                           sync_extra=None)
    assert main_module.run_phase8("update", args) == 0
    assert "Snapshot created" in capsys.readouterr().out
    parser = main_module.build_parser()
    parsed = parser.parse_args(["update", "list"])
    assert parsed.command == "update"
    assert parsed.sync_action == "list"

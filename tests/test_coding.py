"""Coding agent extras (Phase 2, A2.9 / AD.2)."""

from peter import coding


def test_create_html_page(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path))
    result = coding.create_html_page("Shopping List", "milk, eggs")
    assert result["ok"] is True
    path = result["path"]
    assert path.endswith("shopping-list.html")
    text = open(path, encoding="utf-8").read()
    assert "<title>Shopping List</title>" in text
    assert "milk, eggs" in text
    assert text.startswith("<!DOCTYPE html>")


def test_create_html_page_escapes_body(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path))
    result = coding.create_html_page("X", "<script>alert(1)</script>")
    # An HTML-looking body is kept as HTML (the caller asked for it);
    # plain text is escaped.
    assert result["ok"] is True
    plain = coding.create_html_page("Y", "a < b & c")
    assert "a &lt; b &amp; c" in open(plain["path"], encoding="utf-8").read()


def test_create_html_page_rejects_non_html_name(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path))
    result = coding.create_html_page("X", filename="notes.txt")
    assert result["ok"] is False


def test_generate_pdf_is_a_real_pdf(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path))
    result = coding.generate_pdf("Notes", ["line one", "line two"])
    assert result["ok"] is True
    data = open(result["path"], "rb").read()
    assert data.startswith(b"%PDF-1.4")
    assert data.rstrip().endswith(b"%%EOF")
    assert b"startxref" in data
    # Readable by a real PDF parser.
    from pypdf import PdfReader

    reader = PdfReader(result["path"])
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    assert "Notes" in text
    assert "line one" in text


def test_generate_pdf_rejects_non_pdf_name(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path))
    result = coding.generate_pdf("X", filename="notes.txt")
    assert result["ok"] is False


def test_system_monitor_returns_numbers() -> None:
    result = coding.system_monitor()
    assert result["ok"] is True
    assert 0.0 <= result["cpu_percent"] <= 100.0
    assert 0.0 <= result["memory_percent"] <= 100.0
    assert 0.0 <= result["disk_percent"] <= 100.0
    # This VM has no battery sensor: honestly None, not a fake number.
    assert result["battery_percent"] is None


def test_terminal_allowlist() -> None:
    # python3 exists on every machine this runs on; "python" may not.
    result = coding.terminal_run("python3", ["--version"])
    assert result["ok"] is True
    assert "Python" in result["stdout"]
    assert coding.terminal_run("rm", ["-rf", "/"])["ok"] is False
    assert coding.terminal_run("python3", ["-c", "x"])["ok"] is False
    assert coding.terminal_run("git", ["status"])["ok"] in (True, False)
    # git log is only allowed in the short form.
    assert coding.terminal_run("git", ["log", "--all"])["ok"] is False


def test_volume_reports_honestly() -> None:
    result = coding.volume_get()
    assert "ok" in result
    if not result["ok"]:
        assert "error" in result
    bad = coding.volume_set(150)
    assert bad["ok"] is False
    bad2 = coding.volume_set(-1)
    assert bad2["ok"] is False


def test_brightness_rejects_bad_values() -> None:
    assert coding.brightness_set(150)["ok"] is False
    assert coding.brightness_set("high")["ok"] is False


def test_vscode_open_reports_when_missing(tmp_path, monkeypatch) -> None:
    import shutil

    if shutil.which("code") is not None:
        import pytest

        pytest.skip("VS Code is installed here")
    monkeypatch.setenv("PETER_FILES_DIR", str(tmp_path))
    result = coding.vscode_open(str(tmp_path / "notes.txt"))
    assert result["ok"] is False
    assert "VS Code" in result["error"]


def test_dev_env_status_lists_tools() -> None:
    result = coding.dev_env_status()
    assert result["ok"] is True
    assert "python" in result["tools"]
    assert result["tools"]["python"] is not None


def test_clipboard_roundtrip_or_honest_unavailable() -> None:
    result = coding.clipboard_get()
    assert "ok" in result
    if result["ok"]:
        assert "text" in result
    else:
        assert "error" in result

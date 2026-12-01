"""Tests for the Termux:Widget shortcut installer (v3.2.0 home-screen icon).

Run:  python -m pytest tests/android/test_shortcuts.py -q
Runs the real install script with a fake $HOME — no Termux needed.
"""

import base64
import os
import stat
import struct
import subprocess

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHORTCUTS_DIR = os.path.join(REPO_ROOT, "android", "shortcuts")
INSTALL_SCRIPT = os.path.join(SHORTCUTS_DIR, "install-shortcuts.sh")


def _png_size(path: str) -> tuple[int, int]:
    """(width, height) from a PNG header. Raises when not a real PNG."""
    with open(path, "rb") as f:
        header = f.read(33)
    assert header[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG file"
    width, height = struct.unpack(">II", header[16:24])
    return width, height


def _run_install(home: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, HOME=home)
    return subprocess.run(
        ["bash", INSTALL_SCRIPT],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_install_shortcuts(tmp_path) -> None:
    """One run installs scripts + icons with the right names and perms."""
    home = tmp_path / "home"
    home.mkdir()
    result = _run_install(str(home))
    assert result.returncode == 0, result.stderr

    shortcuts = home / ".shortcuts"
    icons = shortcuts / "icons"
    for name in ("peter.sh", "peter-text.sh"):
        script = shortcuts / name
        assert script.is_file(), f"{name} was not installed"
        assert script.stat().st_mode & stat.S_IXUSR, f"{name} is not executable"
        # The launcher must still call peter_android.py the same way.
        text = script.read_text(encoding="utf-8")
        assert "peter_android.py" in text
    for name in ("peter.sh.png", "peter-text.sh.png"):
        icon = icons / name
        assert icon.is_file(), f"{name} was not installed"
        assert _png_size(str(icon)) == (192, 192)
        # The installed PNG must decode byte-identical from the bundled .b64.
        b64_path = os.path.join(SHORTCUTS_DIR, "icons", name + ".b64")
        assert base64.b64decode(open(b64_path, "rb").read()) == icon.read_bytes()
        assert stat.S_IMODE(icon.stat().st_mode) == 0o600
    assert stat.S_IMODE(shortcuts.stat().st_mode) == 0o700
    assert stat.S_IMODE(icons.stat().st_mode) == 0o700


def test_install_shortcuts_idempotent(tmp_path) -> None:
    """Running the installer twice keeps the same layout (safe re-runs)."""
    home = tmp_path / "home"
    home.mkdir()
    assert _run_install(str(home)).returncode == 0
    first = {
        p.name: p.read_bytes()
        for p in (home / ".shortcuts" / "icons").iterdir()
    }
    assert _run_install(str(home)).returncode == 0
    second = {
        p.name: p.read_bytes()
        for p in (home / ".shortcuts" / "icons").iterdir()
    }
    assert first == second


def test_shortcut_scripts_unchanged_invocation() -> None:
    """v3.2.0 must not break the existing widget shortcuts.

    Same script names, same paths, same flags: peter.sh runs voice mode,
    peter-text.sh runs --text mode, and neither passes --lang (the reply
    language comes from peter_config.json, see load_lang_preference).
    """
    voice = open(os.path.join(SHORTCUTS_DIR, "peter.sh"), encoding="utf-8").read()
    text = open(
        os.path.join(SHORTCUTS_DIR, "peter-text.sh"), encoding="utf-8"
    ).read()
    assert "python peter_android.py\n" in voice
    assert "python peter_android.py --text" in text
    assert "--lang" not in voice and "--lang" not in text
    # The old (wrong) claim that Termux:Widget has no custom icon is gone.
    assert "does not support one" not in voice
    assert "does not support one" not in text

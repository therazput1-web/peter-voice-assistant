"""PETER 4.1 P2 item 60 tests: the Windows installer build script.

The installer itself can only be built on Windows (Inno Setup),
so these tests verify the build script's staging logic on Linux:
the webrtcvad skip is done by filtering the requirement line out
of a staged copy (the old `--ignore-installed webrtcvad` did NOT
skip it — the flag takes no value, so webrtcvad was installed),
and the generated install_deps.bat installs from that staged
copy with the PyAudio wheel guarded.
"""

import importlib.util
import os

import pytest

INSTALLER_DIR = os.path.join(
    os.path.dirname(__file__), "..", "installer", "windows")
BUILD_SCRIPT = os.path.join(INSTALLER_DIR, "build_installer.py")


@pytest.fixture()
def builder(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "build_installer_under_test", BUILD_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "requirements.txt").write_text(
        "requests==2.34.2\n"
        "# webrtcvad 2.0.10 is unmaintained; the one-click installer skips it\n"
        "webrtcvad==2.0.10\n"
        "psutil==7.2.2\n"
        "# a comment mentioning webrtcvad is harmless\n")
    staging = tmp_path / "staging"
    staging.mkdir()
    monkeypatch.setattr(module, "REPO_ROOT", str(repo))
    monkeypatch.setattr(module, "STAGING", str(staging))
    return module, staging


def test_filtered_requirements_drops_webrtcvad_requirement(builder) -> None:
    module, staging = builder
    dst = module.write_filtered_requirements()
    assert dst == os.path.join(str(staging), "requirements-install.txt")
    lines = (staging / "requirements-install.txt").read_text().splitlines()
    requirement_lines = [line for line in lines
                         if line.strip() and not line.strip().startswith("#")]
    assert "requests==2.34.2" in requirement_lines
    assert "psutil==7.2.2" in requirement_lines
    assert not any(line.strip().startswith("webrtcvad")
                   for line in requirement_lines)
    # The original requirements.txt is untouched.
    original = os.path.join(module.REPO_ROOT, "requirements.txt")
    assert "webrtcvad==2.0.10" in open(original, encoding="utf-8").read()


def test_filtered_requirements_keeps_other_specifiers(builder) -> None:
    module, staging = builder
    repo_req = os.path.join(module.REPO_ROOT, "requirements.txt")
    with open(repo_req, "a", encoding="utf-8") as handle:
        handle.write("webrtcvad>=2.0\nsetuptools<81\n")
    module.write_filtered_requirements()
    requirement_lines = [
        line for line in
        (staging / "requirements-install.txt").read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")]
    assert "setuptools<81" in requirement_lines
    assert not any("webrtcvad" in line for line in requirement_lines)


def test_install_deps_bat_uses_filtered_requirements(builder) -> None:
    module, staging = builder
    module.write_launchers()
    bat = (staging / "install_deps.bat").read_text()
    assert "pip install -r requirements-install.txt" in bat
    # The old broken invocation must be gone as a command (it may
    # still be mentioned in the REM comment explaining the fix).
    command_lines = [line for line in bat.splitlines()
                     if line.strip()
                     and not line.strip().upper().startswith("REM")]
    assert not any("pip install -r requirements.txt" in line
                   for line in command_lines)
    # The PyAudio wheel install is guarded: a failed download must
    # not abort the batch.
    assert "if exist vendor\\PyAudio-*.whl" in bat

"""Tests for peter.devsec.env (Phase 7, item 46).

Detection only — nothing is installed or changed. Assertions are
about result shape, plus the guaranteed-present running Python.
"""

from __future__ import annotations

import sys

from peter.devsec import env as devsec_env


def test_detect_tool_python_is_installed() -> None:
    result = devsec_env.detect_tool("python")
    assert result["installed"] is True
    assert result["tool"] == "python"
    assert sys.version.split()[0] in result["version"]


def test_detect_tool_rejects_unknown_tool() -> None:
    result = devsec_env.detect_tool("definitely-not-a-tool")
    assert result["installed"] is False
    assert "unsupported tool" in result["reason"]


def test_detect_tool_missing_binary_reports_cleanly(monkeypatch) -> None:
    monkeypatch.setattr(devsec_env.shutil, "which", lambda _: None)
    result = devsec_env.detect_tool("node")
    assert result["installed"] is False
    assert "not found on PATH" in result["reason"]


def test_detect_toolchains_shape() -> None:
    result = devsec_env.detect_toolchains()
    assert result["ok"] is True
    assert result["python_version"] == sys.version.split()[0]
    assert set(result["tools"]) == {"python", "node", "java", "git", "docker", "npm", "pip"}
    for name, info in result["tools"].items():
        assert info["tool"] == name
        assert isinstance(info["installed"], bool)
        assert ("version" in info) or ("reason" in info)


def test_report_lists_every_tool() -> None:
    result = devsec_env.report()
    assert result["ok"] is True
    assert any(line.startswith("Python (running):") for line in result["lines"])
    assert len(result["lines"]) == 1 + len(result["tools"])
    assert any("python:" in line for line in result["lines"])

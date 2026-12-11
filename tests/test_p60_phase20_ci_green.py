"""PETER 6.0 Phase 20 — CI-green fixes for the two failures on the
Phase 19 final head (CI run 48596871430, test (3.11)).

Both failures were genuine handler bugs that only showed in CI,
because the local test venv does not install the two optional
packages — so the handlers took their ImportError paths locally
and the tests passed, while CI (full requirements) hit the real
failure modes:

- tf34 ("set brightness to 50"): in headless CI, xrandr/ddcutil
  are missing, so sbc.get_brightness() raises
  screen_brightness_control.exceptions.NoValidDisplayError, which
  the handler's (OSError, RuntimeError, ValueError, IndexError)
  tuple did not cover. It escaped to the generic "Sorry, something
  went wrong." reply. Fixed in peter/skills.py: the unexpected
  failure now answers with the honest brightness_unavailable
  string (which names screen-brightness-control, as tf34 expects),
  and set_brightness has the same broad catch.
- tf38 ("switch to chrome"): `import pygetwindow` raises
  NotImplementedError — not ImportError — at import time on Linux,
  so the handler's ImportError-only catch let it escape to the
  generic reply. Fixed in peter/skills.py: the catch is now
  (ImportError, NotImplementedError).

No prompts were added or changed in this phase (1576 stands).
No held-out evaluation data was read or run.
"""

from __future__ import annotations

import builtins
import json
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.benchmarks.run_benchmark import score_reply  # noqa: E402
from peter.assistant import Assistant  # noqa: E402
from peter.config import Config  # noqa: E402
from peter.knowledge import PROFILE_ENV_VAR  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPTS_PATH = os.path.join(ROOT, "evals", "benchmarks", "prompts.json")

_GENERIC = "Sorry, something went wrong. Please try again."


def _assistant(tmp_path, monkeypatch):
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "profile"))
    made = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    said: list[str] = []
    made.say = said.append  # type: ignore[method-assign]
    made.listen = lambda: ""  # type: ignore[method-assign]
    return made, said


def _load_prompts():
    with open(PROMPTS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _prompt_by_id(pid):
    return {p["id"]: p for p in _load_prompts()}[pid]


def _assert_scored(pid: str, reply: str) -> None:
    passed, _detail = score_reply(_prompt_by_id(pid), reply)
    assert passed, (pid, reply)


class _NoValidDisplayError(Exception):
    """Stand-in for screen_brightness_control.exceptions.NoValidDisplayError."""


def _fake_sbc(monkeypatch, get, set_):
    """Inject a fake screen_brightness_control module for one test."""
    fake = types.ModuleType("screen_brightness_control")
    fake.get_brightness = get
    fake.set_brightness = set_
    monkeypatch.setitem(sys.modules, "screen_brightness_control", fake)
    return fake


# ----------------------------------------------------------------------
# tf34: brightness with no display (the CI failure mode)
# ----------------------------------------------------------------------


def test_brightness_no_display_get(tmp_path, monkeypatch) -> None:
    def _get():
        raise _NoValidDisplayError("no displays detected")

    def _set(_target):
        raise AssertionError("set_brightness must not be reached with no display")

    _fake_sbc(monkeypatch, _get, _set)
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("set brightness to 50")
    assert "screen-brightness-control" in said[-1], "tf34"
    assert _GENERIC not in said[-1], "tf34 must not fall back to the generic error"
    _assert_scored("tf34", said[-1])


def test_brightness_no_display_set(tmp_path, monkeypatch) -> None:
    def _get():
        return [50]

    def _set(_target):
        raise _NoValidDisplayError("no displays detected")

    _fake_sbc(monkeypatch, _get, _set)
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("set brightness to 50")
    assert "screen-brightness-control" in said[-1], "tf34-set"
    assert _GENERIC not in said[-1], "tf34-set must not fall back to the generic error"
    _assert_scored("tf34", said[-1])


def test_brightness_transient_get_failure_still_sets(tmp_path, monkeypatch) -> None:
    """The pre-existing narrow-tuple path is preserved: a transient
    get_brightness failure (OSError) still falls through to parsing
    and setting instead of answering unavailable."""
    seen: list[int] = []

    def _get():
        raise OSError("temporary read failure")

    def _set(target):
        seen.append(target)

    _fake_sbc(monkeypatch, _get, _set)
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("set brightness to 50")
    assert seen == [50]
    assert "Brightness set to 50 percent." in said[-1]


# ----------------------------------------------------------------------
# tf38: pygetwindow import raises NotImplementedError on Linux
# ----------------------------------------------------------------------


def test_window_import_not_implemented(tmp_path, monkeypatch) -> None:
    real_import = builtins.__import__

    def _fake_import(name, *args, **kwargs):
        if name == "pygetwindow":
            raise NotImplementedError("PyGetWindow currently does not support Linux.")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _fake_import)
    made, said = _assistant(tmp_path, monkeypatch)
    made.handle("switch to chrome")
    assert "not available on this computer" in said[-1], "tf38"
    assert _GENERIC not in said[-1], "tf38 must not fall back to the generic error"
    _assert_scored("tf38", said[-1])


# ----------------------------------------------------------------------
# Phase scope: no prompts added or changed
# ----------------------------------------------------------------------


def test_prompt_count_unchanged() -> None:
    assert len(_load_prompts()) == 1576

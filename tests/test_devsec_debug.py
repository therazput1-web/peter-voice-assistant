"""Tests for peter.devsec.debug (Phase 7, items 49-50).

Deterministic traceback parsing only — no fixes are invented and no
code is executed. The sample user in fixtures is the fictional "Alex".
"""

from __future__ import annotations

from peter.devsec import debug as devsec_debug

SAMPLE_TRACEBACK = """Traceback (most recent call last):
  File "/home/alex/project/app.py", line 10, in <module>
    main()
  File "/home/alex/project/app.py", line 6, in main
    greet(None)
  File "/home/alex/project/app.py", line 3, in greet
    return name.upper()
AttributeError: 'NoneType' object has no attribute 'upper'
"""

SAMPLE_SOURCE = '''"""Sample source for Alex."""


def greet(name):
    return name.upper()


def main():
    greet(None)
'''


def test_parse_traceback_extracts_frames_and_exception() -> None:
    result = devsec_debug.parse_traceback(SAMPLE_TRACEBACK)
    assert result["ok"] is True
    assert result["exception_type"] == "AttributeError"
    assert "'NoneType'" in result["exception_message"]
    assert len(result["frames"]) == 3
    assert result["frames"][0]["function"] == "<module>"
    assert result["failing_frame"]["function"] == "greet"
    assert result["failing_frame"]["line"] == 3
    assert result["failing_frame"]["file"] == "/home/alex/project/app.py"


def test_parse_traceback_rejects_non_traceback() -> None:
    assert devsec_debug.parse_traceback("")["ok"] is False
    assert devsec_debug.parse_traceback("just some log text")["ok"] is False
    assert devsec_debug.parse_traceback(123)["ok"] is False


def test_extract_failing_function() -> None:
    result = devsec_debug.extract_failing_function(SAMPLE_TRACEBACK)
    assert result == {
        "ok": True,
        "function": "greet",
        "file": "/home/alex/project/app.py",
        "line": 3,
        "exception_type": "AttributeError",
        "exception_message": "'NoneType' object has no attribute 'upper'",
    }


def test_suggest_test_skeleton_names_failing_function() -> None:
    result = devsec_debug.suggest_test_skeleton(SAMPLE_SOURCE, SAMPLE_TRACEBACK)
    assert result["ok"] is True
    assert result["function"] == "greet"
    assert result["found_in_source"] is True
    assert result["exception_type"] == "AttributeError"
    assert "def test_greet_regression():" in result["skeleton"]
    assert "greet(...)" in result["skeleton"]
    # No invented fix: the skeleton must not claim a solution.
    assert "fix" not in result["skeleton"].lower() or "TODO" in result["skeleton"]
    assert any("None" in check for check in result["checks"])


def test_suggest_test_skeleton_unknown_function_warns() -> None:
    other_source = "def unrelated():\n    return 1\n"
    result = devsec_debug.suggest_test_skeleton(other_source, SAMPLE_TRACEBACK)
    assert result["ok"] is True
    assert result["found_in_source"] is False
    assert "NOT found in the supplied source" in result["skeleton"]


def test_suggest_test_skeleton_rejects_bad_input() -> None:
    assert devsec_debug.suggest_test_skeleton("", SAMPLE_TRACEBACK)["ok"] is False
    assert devsec_debug.suggest_test_skeleton(SAMPLE_SOURCE, "nope")["ok"] is False


def test_checklist_is_specific_to_exception_type() -> None:
    value_error_tb = (
        "Traceback (most recent call last):\n"
        '  File "x.py", line 1, in <module>\n    int("a")\n'
        "ValueError: invalid literal for int()\n"
    )
    result = devsec_debug.suggest_test_skeleton("x = 1\n", value_error_tb)
    assert result["ok"] is True
    assert any("value ranges" in check for check in result["checks"])

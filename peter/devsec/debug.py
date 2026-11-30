"""Auto-debugging and test-generation scaffolding (PETER 4.0, Phase 7,
Part 3 section G, items 49-50).

Given a Python traceback and the failing source (both passed in as
data by the caller), this module deterministically extracts the failing
frame / function and suggests a minimal test-case skeleton.

What this is NOT: it never invents a fix, never guesses the cause, and
never edits source. The "suggestions" are a checklist of things a
developer should check and a skeleton test the user fills in. The
failing code is never executed here.

Authorised use only: analyse tracebacks from the user's own projects,
with the user's approval for that use.
"""

from __future__ import annotations

import ast
import re

_FRAME_RE = re.compile(
    r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<function>\S+)\s*$'
)
_EXCEPTION_RE = re.compile(r"^(?P<type>[A-Za-z_][\w.]*)(?:: (?P<message>.*))?$")
_MAX_TRACEBACK_CHARS = 200_000
_MAX_SOURCE_CHARS = 1_000_000


def parse_traceback(traceback_text: str) -> dict:
    """Parse a Python traceback string into structured data.

    Returns ``{"ok": True, "exception_type": ..., "exception_message": ...,
    "frames": [...], "failing_frame": {...} | None}``. Each frame is
    ``{"file": ..., "line": int, "function": ...}`` in traceback order
    (outermost first); ``failing_frame`` is the last frame, i.e. where
    the exception was raised. Returns ``{"ok": False, "error": ...}``
    when the text is not a recognisable traceback.
    """
    if not isinstance(traceback_text, str) or not traceback_text.strip():
        return {"ok": False, "error": "traceback_text must be a non-empty string"}
    text = traceback_text[:_MAX_TRACEBACK_CHARS]
    lines = text.strip().splitlines()
    if not lines or not lines[0].strip().startswith("Traceback"):
        return {"ok": False, "error": "text does not start with a Python traceback header"}
    frames: list[dict] = []
    exception_type: str | None = None
    exception_message = ""
    for line in lines[1:]:
        match = _FRAME_RE.match(line)
        if match:
            frames.append({
                "file": match.group("file"),
                "line": int(match.group("line")),
                "function": match.group("function"),
            })
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("Traceback"):
            continue
        exc_match = _EXCEPTION_RE.match(stripped)
        if exc_match and not line.startswith((" ", "\t")):
            exception_type = exc_match.group("type")
            exception_message = exc_match.group("message") or ""
    if not frames and exception_type is None:
        return {"ok": False, "error": "no frames or exception line found in traceback"}
    return {
        "ok": True,
        "exception_type": exception_type,
        "exception_message": exception_message,
        "frames": frames,
        "failing_frame": frames[-1] if frames else None,
    }


def extract_failing_function(traceback_text: str) -> dict:
    """Return just the failing function name and frame from a traceback.

    Returns ``{"ok": True, "function": ..., "file": ..., "line": ...}``
    or ``{"ok": False, "error": ...}`` when no frame can be found.
    """
    parsed = parse_traceback(traceback_text)
    if not parsed["ok"]:
        return parsed
    frame = parsed["failing_frame"]
    if frame is None:
        return {"ok": False, "error": "traceback has no frames"}
    return {
        "ok": True,
        "function": frame["function"],
        "file": frame["file"],
        "line": frame["line"],
        "exception_type": parsed["exception_type"],
        "exception_message": parsed["exception_message"],
    }


def _function_names(source_text: str) -> list[str]:
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return []
    return [node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]


def _checklist_for(exception_type: str | None) -> list[str]:
    generic = [
        "Reproduce the failure with the smallest possible input first.",
        "Check the values of the arguments at the failing line (add a print or use a debugger).",
        "Check for None / empty input reaching the failing function.",
        "Re-run the existing test suite for this module before changing anything.",
    ]
    specific = {
        "TypeError": ["Check the type of each argument — is a str passed where an int is expected, or vice versa?"],
        "ValueError": ["Check the value ranges the function accepts — is the input outside them?"],
        "KeyError": ["Check whether the key exists before indexing the dict (use .get() while investigating)."],
        "IndexError": ["Check the length of the sequence before indexing it."],
        "AttributeError": ["Check whether the object is None or of a different type than expected."],
        "ZeroDivisionError": ["Check for a zero divisor, including values computed just before the failing line."],
        "FileNotFoundError": ["Check the path is correct and the file exists in the working directory used at runtime."],
        "ImportError": ["Check the module name spelling and that the package is installed in this environment."],
        "ModuleNotFoundError": ["Check the module name spelling and that the package is installed in this environment."],
    }
    base = list(specific.get(exception_type or "", []))
    return base + generic


def suggest_test_skeleton(source_text: str, traceback_text: str) -> dict:
    """Build a minimal pytest skeleton for the failing function.

    The skeleton names the failing function (when it can be found in
    ``source_text``) and asserts a placeholder the user must replace
    with a real expectation. No fix is suggested and no code is run.
    Returns ``{"ok": True, "function": ..., "skeleton": ...,
    "checks": [...]}`` or ``{"ok": False, "error": ...}``.
    """
    if not isinstance(source_text, str) or not source_text.strip():
        return {"ok": False, "error": "source_text must be a non-empty string"}
    failing = extract_failing_function(traceback_text)
    if not failing["ok"]:
        return failing
    function = failing["function"]
    source = source_text[:_MAX_SOURCE_CHARS]
    known = _function_names(source)
    found_in_source = function in known
    if function == "<module>":
        test_name = "test_module_regression"
        call = "# TODO(Alex): call the module-level code path that failed, in a function."
    else:
        safe = re.sub(r"[^A-Za-z0-9_]", "_", function)
        test_name = f"test_{safe}_regression"
        call = f"# TODO(Alex): result = {function}(...)  # smallest input that failed"
    note = (
        "# Failing function WAS found in the supplied source."
        if found_in_source
        else "# NOTE: failing function was NOT found in the supplied source — "
        "check that the right file was passed in."
    )
    skeleton = (
        '"""Regression-test skeleton generated by Peter (devsec).\n\n'
        f"Failing function: {function}\n"
        f"Exception: {failing['exception_type'] or 'unknown'}\n"
        f"{note}\n"
        "TODO(Alex): fill in the real failing input and the real expected\n"
        "result. This skeleton asserts nothing meaningful until you do.\n"
        '"""\n\n'
        "from __future__ import annotations\n\n\n"
        f"def {test_name}():\n"
        f"    {call}\n"
        "    # TODO(Alex): replace this placeholder with a real assertion.\n"
        "    assert True\n"
    )
    return {
        "ok": True,
        "function": function,
        "found_in_source": found_in_source,
        "exception_type": failing["exception_type"],
        "skeleton": skeleton,
        "checks": _checklist_for(failing["exception_type"]),
    }

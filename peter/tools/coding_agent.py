"""Tool: coding_agent — generate and patch code (Phase 3, 3B.10).

Generate a file (or a whole project) from a spec, apply a
patch-style edit to a text file, and run the allow-listed test
runner. This tool is ``write``: the agent loop only runs it after
the user's explicit confirmation (Phase 2, A2.4). Generated code
is written, never executed; tests run only through the
allow-listed runner (``python -m pytest`` / ``unittest``), with no
shell and no installs. Everything stays inside ``~/peter-files/``.
"""

from __future__ import annotations

import re

from ..computer import coding as _ccoding
from .registry import Tool, register


def _coding_agent_handler(ctx, query):
    low = (query or "").strip().lower()
    match = re.search(r"generate project\s+(.+)", low)
    if match:
        ctx.say("To generate a project, give the file list as "
                "'generate project' followed by file names — for now, "
                "generate one file at a time with 'generate file'.")
        return
    match = re.search(r"generate (?:python )?file\s+(\S+)(?:\s+about\s+(.+))?", low)
    if match:
        name = match.group(1)
        title = (match.group(2) or name).strip()
        kind = "python" if name.endswith(".py") else (
            "html" if name.endswith((".html", ".htm")) else (
                "markdown" if name.endswith(".md") else (
                    "json" if name.endswith(".json") else "text")))
        result = _ccoding.generate_file_from_spec(
            {"kind": kind, "name": name, "title": title})
        ctx.say(
            f"Generated file saved to {result['path']}."
            if result.get("ok")
            else f"Could not generate it: {result.get('error')}"
        )
        return
    match = re.search(
        r"patch file\s+(\S+)\s+replace\s+(.+?)\s+with\s+(.+)", low)
    if match:
        result = _ccoding.apply_patch(
            match.group(1), match.group(2).strip(), match.group(3).strip())
        ctx.say(
            f"Patched {result['path']}."
            if result.get("ok")
            else f"Could not patch it: {result.get('error')}"
        )
        return
    match = re.search(r"run tests?(?:\s+in\s+(\S+))?", low)
    if match:
        target = match.group(1)
        args = ["-m", "pytest"] + ([target] if target else [])
        result = _ccoding.run_test_command("python", args)
        if not result.get("ok"):
            ctx.say(f"Could not run tests: {result.get('error')}")
            return
        ctx.say(
            "Tests passed."
            if result.get("passed")
            else f"Tests failed (exit {result.get('returncode')}). "
                 f"{(result.get('stdout') or '')[-300:]}"
        )
        return
    ctx.say("Say 'generate file' with a name, 'patch file' with a path "
            "and 'replace ... with ...', or 'run tests'.")


TOOL = register(
    Tool(
        name="coding_agent",
        description="Coding agent: generate files/projects, patch edits, run tests",
        keywords=("generate file", "generate python file",
                  "generate project", "patch file", "run tests",
                  "run pytest"),
        examples=("generate file hello.py", "run tests",
                  "patch file notes.txt replace old with new"),
        permissions=("read", "write"),
        handler=_coding_agent_handler,
    )
)

__all__ = ["TOOL"]

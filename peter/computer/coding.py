"""Coding-agent scaffolding (PETER 4.0, Phase 3, items 3B.10-3B.12).

What this module does — and does not do:

- **Generate a file from a spec** (:func:`generate_file_from_spec`):
  writes a real file into the user's files dir from a small spec
  dict (``kind`` + ``name`` + ``content``/``sections``). File names
  are validated (no traversal, allow-listed extensions) and the
  path goes through the local sandbox guard in
  :mod:`peter.computer.files`. Generated code is written, never
  executed by this function.
- **Run a test command** (:func:`run_test_command`): runs one
  allow-listed, read-only test command (``python -m pytest`` /
  ``python -m unittest`` / ``--version`` probes) with no shell, a
  timeout, and capped output, and reports pass/fail from the exit
  code. ``python``/``python3`` run as this interpreter
  (``sys.executable``) so the test runner matches Peter's own
  environment. No network, no package installs, no arbitrary commands.
- **HTML/CSS and PDF hooks** (:func:`create_html_page`,
  :func:`generate_pdf`): thin wrappers that delegate — lazily, at
  call time — to the existing, tested implementations in
  :mod:`peter.coding`. The capability is not duplicated here; if
  that module is unavailable the hook returns an honest error
  instead of a fake file.

The fictional sample user in examples is "Alex".
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from .files import MAX_READ_BYTES, FileSandbox, peter_files_dir

#: Extensions a generated file may have.
GENERATED_EXTENSIONS = frozenset({
    ".py", ".html", ".htm", ".css", ".txt", ".md", ".json",
})

#: Test commands the coding agent may run: (program, allowed args).
#: The argument list is fixed by this table — no shell, no pipes,
#: no extra flags. ``<path>`` must be inside the files dir.
TEST_ALLOWLIST: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("python", ("-m", "--version")),
    ("python3", ("-m", "--version")),
    ("pytest", ("--version",)),
)

#: Second argument allowed after ``-m`` for python/python3.
TEST_MODULES = ("pytest", "unittest")

#: Maximum test-command runtime (seconds) and captured output (chars).
TEST_TIMEOUT_SECONDS = 60
TEST_OUTPUT_CAP = 4000


def _safe_filename(name: str) -> str:
    """Validate a generated file name; return its basename.

    Rejects empty names, directory traversal, absolute paths and
    extensions outside :data:`GENERATED_EXTENSIONS`.
    """
    if not name or not name.strip():
        raise ValueError("a file name is required")
    name = name.strip().replace("\\", "/")
    if "/" in name or name in (".", "..") or name.startswith("."):
        raise ValueError(f"unsafe file name: {name!r}")
    suffix = os.path.splitext(name)[1].lower()
    if suffix not in GENERATED_EXTENSIONS:
        raise ValueError(
            f"unsupported extension {suffix!r}; allowed: "
            + ", ".join(sorted(GENERATED_EXTENSIONS))
        )
    return name


def generate_file_from_spec(spec: dict, root: str | None = None) -> dict:
    """Generate one file from a spec dict, inside the files dir.

    Spec shape::

        {"kind": "python" | "html" | "text" | "markdown" | "json",
         "name": "hello.py",               # required, safe file name
         "title": "Hello",                 # optional, used as a header
         "content": "...",                 # file body (kind python/text/...)
         "sections": ["One", "Two"]}       # html/markdown: body sections

    ``kind`` only picks the header/comment style and a default
    extension when ``name`` omits one; the *content* is the caller's.
    Nothing is executed, fetched, or installed. Returns
    ``{"ok": True, "path": ...}`` or ``{"ok": False, "error": ...}``.
    """
    if not isinstance(spec, dict):
        return {"ok": False, "error": "spec must be a dict"}
    kind = str(spec.get("kind") or "text").strip().lower()
    if kind not in ("python", "html", "text", "markdown", "json"):
        return {"ok": False,
                "error": f"unknown kind {kind!r}; use python, html, "
                "text, markdown or json"}
    name = str(spec.get("name") or "").strip()
    if not name and spec.get("title"):
        slug = "".join(
            ch if ch.isalnum() else "-" for ch in str(spec["title"]).lower()
        ).strip("-") or "generated"
        defaults = {"python": ".py", "html": ".html", "text": ".txt",
                    "markdown": ".md", "json": ".json"}
        name = f"{slug}{defaults[kind]}"
    try:
        filename = _safe_filename(name)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    title = str(spec.get("title") or "Generated file").strip()
    content = spec.get("content")
    sections = spec.get("sections") or []
    if content is None:
        if kind == "python":
            content = f"# {title}\n\n\ndef main():\n    pass\n"
        elif kind == "html":
            body = "\n".join(f"<p>{s}</p>" for s in sections)
            content = ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
                       f"<meta charset=\"utf-8\">\n<title>{title}</title>\n"
                       f"</head>\n<body>\n<h1>{title}</h1>\n{body}\n"
                       "</body>\n</html>\n")
        elif kind == "markdown":
            lines = [f"# {title}", ""]
            lines += [f"## {s}" for s in sections]
            content = "\n".join(lines) + "\n"
        elif kind == "json":
            content = "{}\n"
        else:
            content = f"{title}\n"
    if not isinstance(content, str):
        return {"ok": False, "error": "spec content must be text"}

    sandbox = FileSandbox(root or peter_files_dir())
    try:
        path = sandbox.resolve_inside(filename)
    except (PermissionError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "path": path, "kind": kind,
            "size_bytes": len(content.encode("utf-8"))}


def run_test_command(program: str, args: list[str] | None = None,
                     root: str | None = None) -> dict:
    """Run one allow-listed test command; report pass/fail.

    Allowed forms (no shell, fixed argument list)::

        python -m pytest [path-inside-files-dir]
        python -m unittest [path-inside-files-dir]
        python --version | python3 --version | pytest --version

    A ``path`` argument, when given, must resolve inside the files
    dir (the local sandbox guard) and must exist. Anything else is
    refused. Returns ``{"ok", "passed", "returncode", "stdout",
    "stderr"}`` — ``passed`` is simply ``returncode == 0``.
    """
    args = list(args or [])
    allowed_first = None
    for name, first_args in TEST_ALLOWLIST:
        if program == name and (not args or args[0] in first_args):
            allowed_first = first_args
            break
    if allowed_first is None:
        return {"ok": False, "passed": False,
                "error": f"command not allowed: {program} "
                f"{' '.join(args)}"}
    if not args:
        return {"ok": False, "passed": False,
                "error": "a test command needs an argument "
                "(-m pytest, -m unittest or --version)"}
    if args and args[0] == "-m":
        if len(args) < 2 or args[1] not in TEST_MODULES:
            return {"ok": False, "passed": False,
                    "error": "only -m pytest / -m unittest are allowed"}
        target = args[2] if len(args) > 2 else None
        if len(args) > 3:
            return {"ok": False, "passed": False,
                    "error": "at most one test path may be given"}
    elif args and args[0] == "--version":
        if len(args) > 1:
            return {"ok": False, "passed": False,
                    "error": "--version takes no further arguments"}
        target = None
    else:
        target = None
    if target is not None:
        sandbox = FileSandbox(root or peter_files_dir())
        try:
            resolved = sandbox.resolve(target)
        except PermissionError as exc:
            return {"ok": False, "passed": False, "error": str(exc)}
        if not os.path.exists(resolved):
            return {"ok": False, "passed": False,
                    "error": f"no such test path: {target}"}
        args = [*args[:2], resolved]
    if shutil.which(program) is None:
        return {"ok": False, "passed": False,
                "error": f"{program} is not installed"}
    # Run python/python3 as this interpreter: a bare "python3" on
    # PATH may be a system Python without pytest installed, while
    # Peter's own environment has it.
    executable = sys.executable if program in ("python", "python3") \
        else program
    try:
        result = subprocess.run([executable, *args], capture_output=True,
                                text=True, timeout=TEST_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "passed": False, "error": str(exc)}
    return {
        "ok": True,
        "passed": result.returncode == 0,
        "returncode": result.returncode,
        "stdout": (result.stdout or "")[:TEST_OUTPUT_CAP],
        "stderr": (result.stderr or "")[:TEST_OUTPUT_CAP],
    }


def generate_project_from_spec(spec: dict, root: str | None = None) -> dict:
    """Generate several files from one spec (multi-file, 3B.10).

    Spec shape::

        {"files": [{"kind": ..., "name": ..., "title": ...,
                    "content": ... | "sections": [...]}, ...]}

    Every file name is validated *before* anything is written, so
    a bad name fails the whole project instead of leaving a half
    written one. Files are then written one by one with
    :func:`generate_file_from_spec`; a write error stops the run
    and reports which files already landed.
    """
    if not isinstance(spec, dict):
        return {"ok": False, "error": "spec must be a dict"}
    files = spec.get("files")
    if not isinstance(files, list) or not files:
        return {"ok": False,
                "error": "spec needs a non-empty \"files\" list"}
    for entry in files:
        if not isinstance(entry, dict) or not entry.get("name"):
            return {"ok": False,
                    "error": "each file needs a name"}
        try:
            _safe_filename(str(entry["name"]))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
    written: list[dict] = []
    for entry in files:
        result = generate_file_from_spec(entry, root=root)
        if not result.get("ok"):
            return {"ok": False, "error": result.get("error"),
                    "written": written}
        written.append({"path": result["path"], "kind": result["kind"]})
    return {"ok": True, "files": written, "count": len(written)}


def apply_patch(path: str, old_text: str, new_text: str,
                root: str | None = None) -> dict:
    """Patch-style edit: replace one exact block in a text file.

    ``path`` must be inside the files dir (sandbox guard) and the
    file must be a text file. ``old_text`` must occur **exactly
    once** — zero matches and ambiguous (2+) matches are both
    refused with an explanation, so a patch can never silently
    edit the wrong occurrence. Returns ``{"ok", "path",
    "lines_changed"}``; the file is rewritten in place.
    """
    if not old_text:
        return {"ok": False, "error": "the text to replace is required"}
    if new_text is None:
        return {"ok": False, "error": "replacement text is required"}
    sandbox = FileSandbox(root or peter_files_dir())
    try:
        resolved = sandbox.resolve(path)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}
    if not os.path.isfile(resolved):
        return {"ok": False, "error": f"no such file: {path}"}
    if not resolved.lower().endswith(tuple(
            e for e in (".txt", ".md", ".py", ".json", ".csv", ".html",
                       ".htm", ".css", ".js", ".yaml", ".yml", ".toml",
                       ".ini", ".log", ".rst"))):
        return {"ok": False,
                "error": "only text files can be patched"}
    try:
        with open(resolved, encoding="utf-8") as handle:
            content = handle.read(MAX_READ_BYTES + 1)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    count = content.count(old_text)
    if count == 0:
        return {"ok": False,
                "error": "the text to replace was not found in the file"}
    if count > 1:
        return {"ok": False,
                "error": f"the text to replace occurs {count} times — "
                         "give a longer, unique block"}
    updated = content.replace(old_text, new_text, 1)
    try:
        with open(resolved, "w", encoding="utf-8") as handle:
            handle.write(updated)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    changed = abs(updated.count("\n") - content.count("\n")) or 1
    return {"ok": True, "path": resolved, "lines_changed": changed}


def create_html_page(title: str, body: str = "", filename: str | None = None,
                     css: str = "") -> dict:
    """Hook onto :func:`peter.coding.create_html_page` (lazy import).

    Writes a complete HTML page into the files dir. The
    implementation lives in :mod:`peter.coding` and is not duplicated
    here; if that module cannot be imported, the result says so.
    """
    try:
        from peter import coding as _coding
    except (ImportError, OSError, RuntimeError, AttributeError, ValueError) as exc:
        # Import failure is a result.
        return {"ok": False,
                "error": f"peter.coding is unavailable: {exc}"}
    return _coding.create_html_page(title, body=body, filename=filename,
                                    css=css)


def generate_pdf(title: str, lines: list[str] | None = None,
                 filename: str | None = None) -> dict:
    """Hook onto :func:`peter.coding.generate_pdf` (lazy import).

    Writes a real one-page PDF (stdlib writer) into the files dir.
    The implementation lives in :mod:`peter.coding` and is not
    duplicated here; if that module cannot be imported, the result
    says so.
    """
    try:
        from peter import coding as _coding
    except (ImportError, OSError, RuntimeError, AttributeError, ValueError) as exc:
        # Import failure is a result.
        return {"ok": False,
                "error": f"peter.coding is unavailable: {exc}"}
    return _coding.generate_pdf(title, lines=lines, filename=filename)

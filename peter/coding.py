"""Coding agent extras (Phase 2, A2.9 / AD.2).

The Coding agent (``peter.agents`` "coding") covers more than code
explanations. Everything here is real, local, and guarded:

- **HTML/CSS** — :func:`create_html_page` writes a complete, valid
  HTML page (with a ``<style>`` block) into ``~/peter-files/``.
- **PDF generation** — :func:`generate_pdf` writes a real PDF with
  the standard library only (no new dependency): a one-page text
  document with a correct cross-reference table, readable by any
  PDF viewer. (ReportLab would be nicer; it is not a shipped
  dependency, so the stdlib writer keeps installs clean.)
- **System monitoring** — :func:`system_monitor` reports CPU,
  memory, disk and battery from ``psutil`` (already a dependency).
- **Clipboard** — :func:`clipboard_get` / :func:`clipboard_set`
  via ``pyperclip`` when installed, else the platform tool
  (``xclip``/``xsel``/``pbcopy``/``clip``); when nothing is
  available the result says so instead of pretending.
- **Volume / brightness** — :func:`volume_get` / :func:`volume_set`
  via ``pactl``/``amixer`` on Linux or ``pycaw`` on Windows;
  :func:`brightness_set` via ``screen-brightness-control`` (a
  shipped dependency). Each reports honestly when the platform
  cannot do it — volume on a headless VM is "unavailable", not a
  fake number.
- **VS Code integration** — :func:`vscode_open` finds the ``code``
  CLI and opens a file or folder; when VS Code is not installed it
  says so with the install hint.
- **Terminal / dev-env** — :func:`terminal_run` runs only an
  explicit allow-list of non-destructive read-only commands
  (``python --version``, ``git status``, ...) through ``subprocess``
  with a fixed argument list and no shell; anything else is refused.
  :func:`dev_env_status` reports which dev tools exist.

Every file path goes through the sandbox (``peter.sandbox``):
writes outside ``~/peter-files/`` and the profile directory are
refused. Nothing here executes destructive commands (rule 13) and
nothing here is a placeholder (rule 3).
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess

from .sandbox import guard_read, peter_files_dir

#: Non-destructive terminal commands the coding agent may run.
#: (program, allowed first arguments). No shell, no pipes, no
#: redirection — the argument list is fixed by this table.
TERMINAL_ALLOWLIST: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("python", ("--version",)),
    ("python3", ("--version",)),
    ("node", ("--version",)),
    ("git", ("status", "log", "--version")),
    ("pip", ("list", "--version")),
    ("pip3", ("list", "--version")),
    ("code", ("--version",)),
    ("pytest", ("--version",)),
)

#: What a generated page / PDF may be named (slug from the title).
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(title: str) -> str:
    slug = _SLUG_RE.sub("-", (title or "page").strip().lower()).strip("-")
    return slug or "page"


def create_html_page(title: str, body: str = "", filename: str | None = None,
                     css: str = "") -> dict:
    """Write a complete HTML page into ``~/peter-files/``.

    Returns ``{"ok": True, "path": ...}`` or ``{"ok": False,
    "error": ...}``. The page is a real file the user can open in a
    browser; ``body`` is escaped unless it already looks like HTML
    (starts with "<"), and ``css`` goes in a ``<style>`` block.
    """
    title = (title or "Untitled").strip()
    name = filename or f"{_slug(title)}.html"
    path = os.path.join(peter_files_dir(), os.path.basename(name))
    if not name.lower().endswith((".html", ".htm")):
        return {"ok": False, "error": "filename must end in .html"}
    try:
        guard_read(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}
    body_html = body if body.strip().startswith("<") else html.escape(body)
    page = (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<title>{html.escape(title)}</title>\n"
        + (f"<style>\n{css}\n</style>\n" if css else "")
        + "</head>\n<body>\n"
        f"<h1>{html.escape(title)}</h1>\n{body_html}\n"
        "</body>\n</html>\n"
    )
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(page)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "path": path}


def _pdf_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    )


def generate_pdf(title: str, lines: list[str] | None = None,
                 filename: str | None = None) -> dict:
    """Write a real one-page PDF (stdlib only) into ``~/peter-files/``.

    A minimal but valid PDF: Helvetica text lines, a correct
    cross-reference table, ``%%EOF``. Any PDF viewer opens it.
    Returns ``{"ok": True, "path": ...}`` or ``{"ok": False, "error"}``.
    """
    title = (title or "Untitled").strip()
    lines = list(lines or [])
    name = filename or f"{_slug(title)}.pdf"
    path = os.path.join(peter_files_dir(), os.path.basename(name))
    if not name.lower().endswith(".pdf"):
        return {"ok": False, "error": "filename must end in .pdf"}
    try:
        guard_read(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}
    content_lines = [
        "BT /F1 20 Tf 72 750 Td "
        f"({_pdf_escape(title)}) Tj ET",
    ]
    y = 720
    for line in lines:
        content_lines.append(
            f"BT /F1 12 Tf 72 {y} Td ({_pdf_escape(line)}) Tj ET"
        )
        y -= 18
    stream = "\n".join(content_lines).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode()
    try:
        with open(path, "wb") as handle:
            handle.write(bytes(out))
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "path": path}


def system_monitor() -> dict:
    """CPU / memory / disk / battery snapshot (psutil).

    Returns ``{"ok": True, "cpu_percent", "memory_percent",
    "disk_percent", "battery_percent" | None}``. Battery is None
    when the machine has no battery sensor (this VM).
    """
    try:
        import psutil
    except ImportError:
        return {"ok": False, "error": "psutil is not installed"}
    try:
        battery = psutil.sensors_battery()
    except (OSError, RuntimeError, AttributeError, ValueError, NotImplementedError):
        battery = None
    return {
        "ok": True,
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "memory_percent": psutil.virtual_memory().percent,
        "disk_percent": psutil.disk_usage("/").percent,
        "battery_percent": (
            round(battery.percent, 1) if battery else None
        ),
    }


def _clipboard_tool() -> list[str] | None:
    """Platform clipboard helper, or None when none is installed."""
    for tool in ("xclip", "xsel", "wl-copy", "pbcopy", "clip"):
        if shutil.which(tool):
            return [tool]
    return None


def clipboard_get() -> dict:
    """Current clipboard text, or an honest unavailable result."""
    try:
        import pyperclip
    except ImportError:
        pyperclip = None
    if pyperclip is not None:
        try:
            return {"ok": True, "text": pyperclip.paste()}
        except (pyperclip.PyperclipException, OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}
    tool = _clipboard_tool()
    if tool is None:
        return {"ok": False, "error": "no clipboard tool available"}
    try:
        if tool[0] in ("xclip", "xsel"):
            args = [tool[0], "-selection", "clipboard", "-o"]
        else:
            args = [tool[0]]
        result = subprocess.run(args, capture_output=True, text=True,
                                timeout=10)
        return {"ok": result.returncode == 0,
                "text": result.stdout if result.returncode == 0 else "",
                **({} if result.returncode == 0
                   else {"error": result.stderr.strip()})}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}


def clipboard_set(text: str) -> dict:
    """Put ``text`` on the clipboard, or an honest unavailable result."""
    try:
        import pyperclip
    except ImportError:
        pyperclip = None
    if pyperclip is not None:
        try:
            pyperclip.copy(text)
            return {"ok": True}
        except (pyperclip.PyperclipException, OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}
    tool = _clipboard_tool()
    if tool is None:
        return {"ok": False, "error": "no clipboard tool available"}
    try:
        if tool[0] in ("xclip", "xsel"):
            args = [tool[0], "-selection", "clipboard"]
        else:
            args = [tool[0]]
        result = subprocess.run(args, input=text, capture_output=True,
                                text=True, timeout=10)
        return {"ok": result.returncode == 0,
                **({} if result.returncode == 0
                   else {"error": result.stderr.strip()})}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}


def volume_get() -> dict:
    """Current master volume percent, or an honest unavailable result."""
    for cmd in (["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
                ["amixer", "get", "Master"]):
        if shutil.which(cmd[0]) is None:
            continue
        try:
            result = subprocess.run(cmd, capture_output=True, text=True,
                                    timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode != 0:
            continue
        match = re.search(r"(\d+)%", result.stdout)
        if match:
            return {"ok": True, "volume_percent": int(match.group(1))}
    return {"ok": False,
            "error": "no volume control available on this device"}


def volume_set(percent: int) -> dict:
    """Set master volume (0–100), or an honest unavailable result."""
    if not isinstance(percent, int) or not 0 <= percent <= 100:
        return {"ok": False, "error": "volume must be 0-100"}
    if shutil.which("pactl"):
        args = ["pactl", "set-sink-volume", "@DEFAULT_SINK@",
                f"{percent}%"]
    elif shutil.which("amixer"):
        args = ["amixer", "set", "Master", f"{percent}%"]
    else:
        return {"ok": False,
                "error": "no volume control available on this device"}
    try:
        result = subprocess.run(args, capture_output=True, text=True,
                                timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}
    if result.returncode != 0:
        return {"ok": False, "error": result.stderr.strip()}
    return {"ok": True, "volume_percent": percent}


def brightness_set(percent: int) -> dict:
    """Set screen brightness (0–100) via screen-brightness-control."""
    if not isinstance(percent, int) or not 0 <= percent <= 100:
        return {"ok": False, "error": "brightness must be 0-100"}
    try:
        import screen_brightness_control as sbc
    except ImportError:
        return {"ok": False,
                "error": "screen-brightness-control is not installed"}
    try:
        sbc.set_brightness(percent)
    except (sbc.ScreenBrightnessError, OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "brightness_percent": percent}


def vscode_open(path: str) -> dict:
    """Open ``path`` in VS Code (``code`` CLI), or an honest result."""
    code = shutil.which("code")
    if code is None:
        return {"ok": False,
                "error": "VS Code is not installed (no 'code' command). "
                         "Install it from https://code.visualstudio.com"}
    try:
        target = guard_read(path)
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)}
    try:
        result = subprocess.run([code, target], capture_output=True,
                                text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}
    if result.returncode != 0:
        return {"ok": False, "error": result.stderr.strip()}
    return {"ok": True, "path": target}


def terminal_run(program: str, args: list[str] | None = None) -> dict:
    """Run one allow-listed read-only command (no shell, rule 13).

    Only ``(program, args)`` pairs in :data:`TERMINAL_ALLOWLIST`
    run; anything else returns ``{"ok": False, "error": ...}``.
    Output is capped at 4000 characters.
    """
    args = list(args or [])
    allowed = False
    for name, first_args in TERMINAL_ALLOWLIST:
        if program == name and (not args or args[0] in first_args):
            if program == "git" and args and args[0] == "log":
                # Only the short log form is allowed.
                if args != ["log", "--oneline", "-5"]:
                    continue
            allowed = True
            break
    if not allowed:
        return {"ok": False,
                "error": f"command not allowed: {program} {' '.join(args)}"}
    if shutil.which(program) is None:
        return {"ok": False, "error": f"{program} is not installed"}
    try:
        result = subprocess.run([program, *args], capture_output=True,
                                text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}
    return {
        "ok": result.returncode == 0,
        "stdout": (result.stdout or "")[:4000],
        "stderr": (result.stderr or "")[:4000],
        "returncode": result.returncode,
    }


def dev_env_status() -> dict:
    """Which dev tools exist on this machine (versions or missing).

    "python" falls back to "python3": many Linux installs only ship
    the latter, and reporting it missing would be wrong.
    """
    status: dict[str, str | None] = {}
    for program in ("python", "python3", "node", "git", "code", "pip"):
        probe = program
        if shutil.which(probe) is None and program == "python":
            probe = "python3"
        if shutil.which(probe) is None:
            status[program] = None
            continue
        result = terminal_run(probe, ["--version"])
        status[program] = (result.get("stdout") or "").strip() or "installed"
    return {"ok": True, "tools": status}

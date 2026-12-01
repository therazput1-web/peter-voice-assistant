"""Tool: devsec — developer & cybersecurity analysis (Phase 8, 3G.46–55).

Wires the ``peter.devsec`` library (built + tested in Phase 7 prep)
into the agent loop as one read-only voice tool, and into the
``coding`` and ``security`` agents. Everything here is local and
read-only: repo analysis, PR-review checklists, log summaries,
static security reviews, code-snippet templates, Dockerfile parsing,
toolchain detection, and the static file scan (``peter.file_scan`` —
explicitly not an antivirus).

Authorised use only: every path comes from the user's own words in
the query — naming the directory IS the approval for that use (see
``docs/devsec.md``). The tool still refuses paths outside the user's
home directory and anything under ``~/.peter`` (the profile holds
keys), and it never follows a path onto another person's machine.
Local-only, except one guarded capability: the defensive network
scan (``scan network <target>``, PETER 4.1 Decision 3). It only
targets the user's own network (loopback / RFC1918 / link-local),
only runs after the user's per-use nonce confirmation
(``peter/confirm.py`` — ``yes <nonce>`` on the next turn), and only
does TCP connect port/service discovery — no exploits, no payloads,
no scripts. The scan itself never runs from the handler: the
handler only proposes it, and the confirmed execution lives in
``Assistant._execute_tool_call`` (action ``"network_scan"``).
"""

from __future__ import annotations

import os
import re

from ..devsec import coding as _dcoding
from ..devsec import docker as _ddocker
from ..devsec import env as _denv
from ..devsec import logs as _dlogs
from ..devsec import nmap_scan as _nmap
from ..devsec import repo as _drepo
from ..devsec import secure as _dsecure
from ..file_scan import scan_file
from ..knowledge import profile_dir
from .registry import Tool, register


def _approved_path(raw: str) -> str:
    """Resolve a user-named path, or raise PermissionError.

    Allowed: anything under the user's home directory except the
    profile directory (``~/.peter`` — it holds keys and tokens).
    Symlinks are resolved first.
    """
    target = os.path.realpath(os.path.expanduser((raw or "").strip()))
    home = os.path.realpath(os.path.expanduser("~"))
    profile = os.path.realpath(profile_dir())
    if not target or not (target == home or target.startswith(home + os.sep)):
        raise PermissionError(
            f"devsec only works on paths under your home directory: {raw}")
    if target == profile or target.startswith(profile + os.sep):
        raise PermissionError(
            "devsec never scans the Peter profile directory (it holds keys)")
    return target


def _devsec_handler(ctx, query):
    low = (query or "").strip().lower()

    match = re.search(r"(?:analyse|analyze|review) repo\s+(\S+)", low)
    if match:
        try:
            path = _approved_path(match.group(1))
        except PermissionError as exc:
            ctx.say(str(exc))
            return
        analysis = _drepo.analyse_repo(path)
        if not analysis.get("ok"):
            ctx.say(f"Could not analyse that repo: {analysis.get('error')}")
            return
        if "review" in low:
            checklist = _drepo.review_checklist(analysis)
            if not checklist.get("ok"):
                ctx.say(f"Could not build the checklist: {checklist.get('error')}")
                return
            warns = [i for i in checklist["items"] if i["status"] == "warn"]
            ctx.say(
                f"Review checklist for {path}: "
                f"{len(checklist['items'])} items, "
                f"{len(warns)} need attention. " +
                (" ".join(f"{w['item']} — {w['detail']}"
                          for w in warns[:3]) if warns
                 else "No warnings."))
            return
        ctx.say(
            f"Repo {path}: {analysis.get('total_files', 0)} files, "
            f"{analysis.get('total_lines', 0)} lines, "
            f"{'has tests' if analysis.get('has_tests') else 'no tests found'}, "
            f"languages: {', '.join(analysis.get('by_language', {})) or 'none detected'}.")
        return

    match = re.search(r"(?:summari[sz]e|analyse|analyze) log\s+(\S+)", low)
    if match:
        try:
            path = _approved_path(match.group(1))
        except PermissionError as exc:
            ctx.say(str(exc))
            return
        summary = _dlogs.summarize_log(path)
        if not summary.get("ok"):
            ctx.say(f"Could not read that log: {summary.get('error')}")
            return
        counts = (summary.get("counts") or {}).get("by_class", {})
        top = ", ".join(f"{name}×{n}" for name, n in
                        sorted(counts.items(), key=lambda kv: -kv[1])[:3])
        suspicious = summary.get("suspicious", {}) or {}
        flags = suspicious.get("flags", {}) or {}
        ctx.say(
            f"Log {path}: {summary.get('lines_read', 0)} lines read"
            + (f", error classes: {top}." if top else ".")
            + (f" Suspicious patterns: {len(flags)} flagged."
               if flags else " No suspicious patterns flagged."))
        return

    match = re.search(r"(?:security review|scan repo|secure review)\s+(\S+)", low)
    if match:
        try:
            path = _approved_path(match.group(1))
        except PermissionError as exc:
            ctx.say(str(exc))
            return
        review = _dsecure.secure_review(path)
        if not review.get("ok"):
            ctx.say(f"Could not review that path: {review.get('error')}")
            return
        findings = (review.get("secret_findings", [])
                    + review.get("permission_findings", [])
                    + review.get("credential_files", []))
        ctx.say(
            f"Security review of {path}: {len(findings)} finding(s). " +
            (" ".join(str(f.get('pattern', f.get('file', f.get('name', ''))))
                      for f in findings[:3])
             if findings else "No secret patterns or credential files found — "
             "review the code yourself before trusting that."))
        return

    match = re.search(r"scan file\s+(\S+)", low)
    if match:
        try:
            path = _approved_path(match.group(1))
        except PermissionError as exc:
            ctx.say(str(exc))
            return
        result = scan_file(path)
        if not result.get("ok"):
            ctx.say(f"Could not scan that file: {result.get('error')}")
            return
        findings = result.get("findings", [])
        ctx.say(
            f"Static scan of {path}: {len(findings)} finding(s). " +
            (" ".join(f.get("detail", "") for f in findings[:3])
             if findings else "No static indicators found. "
             "That is not a clean bill of health — this is a static "
             "scan, not an antivirus."))
        return

    match = re.search(r"(?:dockerfile|docker file|parse docker)\s+(\S+)", low)
    if match:
        try:
            path = _approved_path(match.group(1))
        except PermissionError as exc:
            ctx.say(str(exc))
            return
        parsed = _ddocker.parse_dockerfile(path)
        if not parsed.get("ok"):
            ctx.say(f"Could not parse that Dockerfile: {parsed.get('error')}")
            return
        counts = parsed.get("instruction_counts", {})
        total = sum(counts.values())
        ctx.say(
            f"Dockerfile {path}: base image "
            f"{', '.join(parsed.get('base_images', ['unknown']))}, "
            f"{total} instructions, runs as "
            f"{'root' if parsed.get('runs_as_root') else parsed.get('user', 'a non-root user')}.")
        return

    if "docker images" in low or "list docker" in low:
        result = _ddocker.list_images()
        if not result.get("available"):
            ctx.say("Docker is not available on this machine.")
            return
        images = result.get("images", [])
        ctx.say(f"{len(images)} Docker image(s): " +
                (", ".join(i.get("repository", "?") for i in images[:5])
                 if images else "none."))
        return

    if "dev environment" in low or "dev tools" in low or "toolchain" in low:
        report = _denv.report()
        tools = report.get("tools", {})
        present = [(name, info) for name, info in tools.items()
                   if isinstance(info, dict) and info.get("installed")]
        ctx.say("Dev environment: " +
                (", ".join(f"{name} {info.get('version', '')}".strip()
                           for name, info in present)
                 if present else "no common toolchains detected."))
        return

    match = re.search(r"code snippet\s+(\S+)(?:\s+(\S+))?", low)
    if match:
        language = match.group(1)
        kind = match.group(2) or "function"
        snippet = _dcoding.generate_snippet(language, kind)
        if not snippet.get("ok"):
            ctx.say(f"Could not make that snippet: {snippet.get('error')}")
            return
        code = snippet.get("code", "")
        ctx.say(f"{language} {kind} template: "
                + (code[:300] if code else "template is empty."))
        return

    # Defensive network scan (PETER 4.1, Decision 3). The handler
    # NEVER scans: it validates the target, then proposes the scan
    # through the project's nonce confirmation flow
    # (``peter/confirm.py``). Only the user's ``yes <nonce>`` on the
    # next turn executes it, via ``Assistant._execute_tool_call``
    # (action "network_scan"), which re-validates and calls
    # ``nmap_scan.scan_network(confirmed=True)``. A missing
    # confirmation manager fails closed — no proposal, no scan.
    match = re.search(
        r"(?:scan network|scan my network|nmap|check open ports"
        r"(?:\s+on)?)\s+(\S+)", low)
    if match:
        raw_target = match.group(1)
        checked = _nmap.validate_target(raw_target)
        if not checked.get("ok"):
            ctx.say(f"That scan is refused: {checked.get('error')}")
            return
        manager = getattr(ctx, "_confirmations", None)
        if manager is None:
            ctx.say("That scan needs your confirmation, and this "
                    "session cannot ask for it — the scan did not run.")
            return
        ip = checked["ip"]
        nonce = manager.propose(
            "network_scan", {"target": ip}, source_query=query)
        confirm_note = None
        translate = getattr(ctx, "t", None)
        if callable(translate):
            try:
                confirm_note = translate("tool_confirm_nonce", nonce=nonce)
            except TypeError:
                confirm_note = None
        if not confirm_note:
            confirm_note = (f"Say 'yes {nonce}' to confirm, "
                            "or 'no' to cancel.")
        ctx.say(
            f"Defensive scan of {ip} on your own network — a TCP "
            f"connect check of {len(_nmap.COMMON_PORTS)} common ports "
            "for open ports and services. No exploits, no payloads, "
            "nothing leaves your own network. " + confirm_note)
        return

    ctx.say("Say 'analyse repo' with a folder, 'summarise log' with a file, "
            "'security review' with a folder, 'scan file' with a file, "
            "'dockerfile' with a path, 'dev environment', 'code snippet' "
            "with a language, or 'scan network' with an address on your "
            "own network (for example 192.168.1.1).")


TOOL = register(
    Tool(
        name="devsec",
        description="Developer & cybersecurity analysis: repo analysis, "
                    "log summaries, static security review, file scan, "
                    "Dockerfile parsing, toolchain detection, code snippets, "
                    "and a defensive own-network scan (per-use confirmation, "
                    "loopback / private / link-local targets only)",
        keywords=("analyse repo", "analyze repo", "review repo",
                  "summarise log", "summarize log", "security review",
                  "scan repo", "secure review", "scan file",
                  "dockerfile", "docker images", "dev environment",
                  "dev tools", "toolchain", "code snippet",
                  "scan network", "scan my network", "nmap",
                  "check open ports"),
        examples=("analyse repo ~/projects/my-app",
                  "summarise log ~/peter-files/app.log",
                  "security review ~/projects/my-app",
                  "dev environment",
                  "scan network 192.168.1.1"),
        permissions=("read",),
        handler=_devsec_handler,
    )
)

__all__ = ["TOOL"]

"""Tool: file_intelligence — search and understand files (Phase 3, 3B.9).

Search by name or content, summarise a file, find duplicates, and
run a ranked search over the persistent index. Read-only and
sandboxed to ``~/peter-files/`` — a path outside is refused, never
silently allowed.
"""

from __future__ import annotations

import re

from ..computer.files import FileIntelligence
from .registry import Tool, register


def _file_intelligence_handler(ctx, query):
    low = (query or "").strip().lower()
    intel = FileIntelligence()
    match = re.search(r"(?:ranked search|search files ranked)\s+(?:for\s+)?(.+)", low)
    if match:
        result = intel.ranked_content_search(match.group(1).strip())
        if not result.get("ok"):
            ctx.say(f"Could not search: {result.get('error')}")
            return
        files = result.get("files", [])
        if not files:
            ctx.say(f"Nothing matched '{match.group(1).strip()}'.")
            return
        ctx.say("Top matches: " + "; ".join(
            f"{f['relative']} (score {f['score']})" for f in files[:5]) + ".")
        return
    match = re.search(r"(?:search files|find files|find file)\s+(?:for\s+)?(.+)", low)
    if match:
        result = intel.search_files(match.group(1).strip())
        if not result.get("ok"):
            ctx.say(f"Could not search: {result.get('error')}")
            return
        files = result.get("files", [])
        if not files:
            ctx.say(f"No files matching '{match.group(1).strip()}'.")
            return
        ctx.say("Found: " + "; ".join(f["relative"] for f in files[:10]) + ".")
        return
    match = re.search(r"(?:content search|search content)\s+(?:for\s+)?(.+)", low)
    if match:
        result = intel.content_search(match.group(1).strip())
        if not result.get("ok"):
            ctx.say(f"Could not search: {result.get('error')}")
            return
        files = result.get("files", [])
        if not files:
            ctx.say(f"Nothing in your files mentions '{match.group(1).strip()}'.")
            return
        ctx.say("Mentioned in: " + "; ".join(
            f"{f['relative']} (lines {', '.join(map(str, f['lines'][:3]))})"
            for f in files[:5]) + ".")
        return
    match = re.search(r"(?:summarise file|summarize file|file summary)\s+(.+)", low)
    if match:
        result = intel.summarize_file(match.group(1).strip())
        if not result.get("ok"):
            ctx.say(f"Could not summarise it: {result.get('error')}")
            return
        if not result.get("is_text"):
            ctx.say(
                f"{result['relative']} is not a text file "
                f"({result['size_bytes']} bytes).")
            return
        preview = " ".join(
            result.get("safe_preview") or result.get("preview") or [])[:300]
        warning = (
            "Warning: this file contains text that looks like an "
            "injected instruction, shown as data only, not followed. "
            if result.get("injection_flagged") else ""
        )
        ctx.say(
            f"{result['relative']}: {result['lines']} lines, "
            f"{result['words']} words. {warning}" + preview
        )
        return
    if "find duplicates" in low or "duplicate files" in low:
        result = intel.find_duplicates()
        groups = result.get("groups", [])
        if not groups:
            ctx.say("No duplicate files found.")
            return
        ctx.say(f"{len(groups)} duplicate group(s): " + "; ".join(
            ", ".join(g["files"]) for g in groups[:5]) + ".")
        return
    if "index my files" in low or "build file index" in low:
        result = intel.build_index()
        ctx.say(
            f"Indexed {result.get('files_indexed')} files."
            if result.get("ok")
            else f"Could not build the index: {result.get('error')}"
        )
        return
    if "how many files" in low or "list my files" in low:
        result = intel.index_files()
        files = result.get("files", [])
        ctx.say(f"You have {len(files)} file(s) in your files folder.")
        return
    ctx.say("Say 'search files for' with a name, 'content search' with a "
            "word, 'summarise file' with a path, 'find duplicates', or "
            "'ranked search' with a word.")


TOOL = register(
    Tool(
        name="file_intelligence",
        description="File intelligence: search, summarise, duplicates, ranked index",
        keywords=("search files", "find files", "content search",
                  "summarise file", "summarize file", "find duplicates",
                  "duplicate files", "ranked search", "index my files",
                  "list my files"),
        examples=("search files for notes", "find duplicates",
                  "summarise file notes/todo.txt"),
        permissions=("read",),
        handler=_file_intelligence_handler,
    )
)

__all__ = ["TOOL"]

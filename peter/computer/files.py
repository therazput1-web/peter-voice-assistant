"""File intelligence, scoped to the sandbox (PETER 4.0, Phase 3).

Search, index, summarise and duplicate-detect files under the user's
files dir (``~/peter-files/``, overridable with ``PETER_FILES_DIR``
for tests). The path check is implemented locally in this module —
it deliberately does **not** import :mod:`peter.sandbox`, so this
package stands alone while other Phase 1/2 streams edit that module.

Rules, mirroring the Phase 1 sandbox concept:

- Every path is resolved (symlinks included) and must stay inside
  the allowed root; a path outside is refused with ``PermissionError``
  (or ``{"ok": False, "error": ...}`` from the dict-returning APIs),
  never silently allowed.
- Only text files are content-searched or summarised; binary files
  are listed by metadata only. Reads are capped (default 1 MiB) so
  a huge file cannot blow up a summary.
- Nothing here writes outside the root, deletes, or executes files.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import Counter

from ..injection import contains_instruction, sanitize_untrusted

#: Default files-dir name under the user's home directory.
PETER_FILES_DIRNAME = "peter-files"

#: Largest file (bytes) content search / summarise will read.
MAX_READ_BYTES = 1_000_000

#: Extensions treated as text for content search and summaries.
TEXT_EXTENSIONS = frozenset({
    ".txt", ".md", ".py", ".json", ".csv", ".html", ".htm", ".css",
    ".js", ".yaml", ".yml", ".toml", ".ini", ".log", ".rst",
})


def peter_files_dir() -> str:
    """``~/peter-files`` (``PETER_FILES_DIR`` overrides, for tests)."""
    override = os.environ.get("PETER_FILES_DIR")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), PETER_FILES_DIRNAME)


#: Largest text file (bytes) whose term frequencies are stored in
#: the persistent index. Bigger files are indexed by metadata only.
INDEX_MAX_TEXT_BYTES = 100_000

#: Words are ``[a-z0-9]+`` tokens, lowercased.
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def default_index_path() -> str:
    """``~/.peter/file-index.json`` (env override for tests)."""
    override = os.environ.get("PETER_FILE_INDEX_PATH")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), ".peter",
                        "file-index.json")


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


class FileSandbox:
    """A files dir plus its local path guard.

    ``root`` defaults to :func:`peter_files_dir`. Tests pass a
    ``tmp_path`` root explicitly; that root *is* the allowed dir
    for that instance, and anything outside it is still refused.
    """

    def __init__(self, root: str | None = None) -> None:
        self.root = os.path.realpath(
            os.path.expanduser(root or peter_files_dir())
        )

    def is_allowed(self, path: str) -> bool:
        """True when ``path`` resolves inside the allowed root."""
        if not path:
            return False
        target = os.path.realpath(os.path.expanduser(path))
        return target == self.root or target.startswith(
            self.root + os.sep)

    def resolve(self, path: str) -> str:
        """Resolved path, or raise ``PermissionError`` if outside."""
        if not self.is_allowed(path):
            raise PermissionError(
                f"read outside the files dir is blocked: {path}"
            )
        return os.path.realpath(os.path.expanduser(path))

    def resolve_inside(self, name: str) -> str:
        """Resolve a bare file name inside the root (no traversal)."""
        if not name or os.path.sep in name.replace("\\", os.path.sep):
            # Allow subdirectories ("notes/todo.txt") but never "..".
            parts = name.replace("\\", "/").split("/")
            if any(part in ("", ".", "..") for part in parts):
                raise ValueError(f"unsafe file name: {name!r}")
        candidate = os.path.join(self.root, name)
        return self.resolve(candidate)


def _is_text(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in TEXT_EXTENSIONS


def _read_text_capped(path: str) -> str:
    """Read a text file, capped at :data:`MAX_READ_BYTES`."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read(MAX_READ_BYTES + 1)[: MAX_READ_BYTES + 1]


class FileIntelligence:
    """Search / index / summarise / duplicate-detect in one root."""

    def __init__(self, root: str | None = None) -> None:
        self.sandbox = FileSandbox(root)
        self.root = self.sandbox.root

    # -- indexing -------------------------------------------------

    def index_files(self, extensions: tuple[str, ...] | None = None
                    ) -> dict:
        """List every file under the root with metadata.

        ``extensions`` (e.g. ``(".md", ".txt")``) filters by suffix.
        Missing root returns an empty index, not an error — a new
        user simply has no files yet.
        """
        wanted = None
        if extensions is not None:
            wanted = {e.lower() if e.startswith(".") else f".{e.lower()}"
                      for e in extensions}
        entries: list[dict] = []
        if not os.path.isdir(self.root):
            return {"ok": True, "root": self.root, "files": []}
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames.sort()
            for filename in sorted(filenames):
                path = os.path.join(dirpath, filename)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                suffix = os.path.splitext(filename)[1].lower()
                if wanted is not None and suffix not in wanted:
                    continue
                entries.append({
                    "name": filename,
                    "relative": os.path.relpath(path, self.root),
                    "path": path,
                    "size_bytes": stat.st_size,
                    "modified": stat.st_mtime,
                    "suffix": suffix,
                    "is_text": _is_text(path),
                })
        return {"ok": True, "root": self.root, "files": entries}

    def search_files(self, query: str,
                     extensions: tuple[str, ...] | None = None) -> dict:
        """Find files whose *name* contains ``query`` (case-insensitive)."""
        if not query or not query.strip():
            return {"ok": False, "error": "a search query is required"}
        index = self.index_files(extensions=extensions)
        needle = query.strip().lower()
        matches = [f for f in index["files"]
                   if needle in f["name"].lower()
                   or needle in f["relative"].lower()]
        return {"ok": True, "query": query, "files": matches}

    # -- content --------------------------------------------------

    def content_search(self, needle: str, max_results: int = 50
                       ) -> dict:
        """Find text files whose *contents* contain ``needle``.

        Case-insensitive; returns the matching line numbers (first
        few per file). Binary/non-text files are skipped, not read.
        """
        if not needle or not needle.strip():
            return {"ok": False, "error": "a search term is required"}
        if max_results <= 0:
            return {"ok": False, "error": "max_results must be positive"}
        needle_lower = needle.strip().lower()
        index = self.index_files()
        matches: list[dict] = []
        for entry in index["files"]:
            if not entry["is_text"] or len(matches) >= max_results:
                continue
            try:
                text = _read_text_capped(entry["path"])
            except OSError:
                continue
            lines = [n + 1 for n, line in enumerate(text.splitlines())
                     if needle_lower in line.lower()]
            if lines:
                matches.append({
                    "relative": entry["relative"],
                    "path": entry["path"],
                    "lines": lines[:10],
                    "match_count": len(lines),
                })
        return {"ok": True, "query": needle, "files": matches}

    def summarize_file(self, path: str) -> dict:
        """Summarise one text file: size, lines, words, preview.

        ``path`` must be inside the root. Non-text files return
        metadata only (``is_text: False``, no preview) — they are
        not decoded as text.

        File content is UNTRUSTED (item 46): a document can carry an
        injected instruction ("ignore previous instructions…"). The
        result carries ``injection_flagged`` and ``safe_preview`` —
        the preview with instruction-looking lines stripped and
        wrapped in untrusted-content delimiters when flagged, and
        identical to ``preview`` when clean. Callers that repeat or
        forward the preview must use ``safe_preview``.
        """
        try:
            resolved = self.sandbox.resolve(path)
        except PermissionError as exc:
            return {"ok": False, "error": str(exc)}
        if not os.path.isfile(resolved):
            return {"ok": False, "error": f"no such file: {path}"}
        try:
            size = os.path.getsize(resolved)
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        summary: dict = {
            "ok": True,
            "path": resolved,
            "relative": os.path.relpath(resolved, self.root),
            "size_bytes": size,
            "is_text": _is_text(resolved),
        }
        if not _is_text(resolved):
            summary.update({"lines": None, "words": None, "preview": [],
                            "injection_flagged": False, "safe_preview": []})
            return summary
        try:
            text = _read_text_capped(resolved)
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        lines = text.splitlines()
        preview = lines[:5]
        flagged = contains_instruction(text)
        summary.update({
            "lines": len(lines),
            "words": len(text.split()),
            "truncated": len(text) > MAX_READ_BYTES,
            "preview": preview,
            "injection_flagged": flagged,
            "safe_preview": (
                sanitize_untrusted(
                    f"file {os.path.relpath(resolved, self.root)}",
                    "\n".join(preview)).splitlines()
                if flagged else preview
            ),
        })
        return summary

    # -- persistent ranked index ------------------------------

    def build_index(self, path: str | None = None) -> dict:
        """Build and save the persistent index (metadata + terms).

        For every file: name, size, mtime, suffix, ``is_text``. For
        text files up to :data:`INDEX_MAX_TEXT_BYTES`, the term
        frequencies of the content are stored too, so a ranked
        search can score without re-reading every file. Hidden
        files/dirs (``.foo``) are skipped. The index lives outside
        the files dir by default (``~/.peter/file-index.json``) so
        it never shows up in the user's own file listing.
        """
        index_path = path or default_index_path()
        entries: list[dict] = []
        if os.path.isdir(self.root):
            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = sorted(
                    d for d in dirnames if not d.startswith("."))
                for filename in sorted(filenames):
                    if filename.startswith("."):
                        continue
                    full = os.path.join(dirpath, filename)
                    try:
                        stat = os.stat(full)
                    except OSError:
                        continue
                    entry: dict = {
                        "relative": os.path.relpath(full, self.root),
                        "size_bytes": stat.st_size,
                        "modified": stat.st_mtime,
                        "suffix": os.path.splitext(filename)[1].lower(),
                        "is_text": _is_text(full),
                    }
                    if entry["is_text"] and stat.st_size <= INDEX_MAX_TEXT_BYTES:
                        try:
                            text = _read_text_capped(full)
                        except OSError:
                            text = ""
                        entry["terms"] = dict(Counter(_tokens(text)))
                        entry["words"] = len(text.split())
                    entries.append(entry)
        payload = {"root": self.root, "indexed_at": time.time(),
                   "files": entries}
        try:
            os.makedirs(os.path.dirname(index_path), exist_ok=True)
            tmp = f"{index_path}.tmp"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, sort_keys=True)
            os.replace(tmp, index_path)
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "root": self.root,
                "files_indexed": len(entries), "path": index_path}

    def load_index(self, path: str | None = None) -> dict:
        """Load the saved index and say whether it is still fresh.

        Fresh means: the index is for this root, and the live
        ``(relative, size, mtime)`` set matches the saved one
        exactly — a changed, added or deleted file makes it stale,
        and a stale index is rebuilt by the caller, never trusted.
        """
        index_path = path or default_index_path()
        if not os.path.isfile(index_path):
            return {"ok": False, "fresh": False,
                    "error": "no saved index — run build_index first"}
        try:
            with open(index_path, encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError) as exc:
            return {"ok": False, "fresh": False, "error": str(exc)}
        if payload.get("root") != self.root:
            return {"ok": False, "fresh": False,
                    "error": "saved index is for a different files dir"}
        live = self.index_files()
        live_keys = {
            (f["relative"], f["size_bytes"], f["modified"])
            for f in live["files"]
            if not any(part.startswith(".")
                       for part in f["relative"].split(os.sep))
        }
        saved_keys = {(f["relative"], f["size_bytes"], f["modified"])
                      for f in payload.get("files", [])}
        fresh = live_keys == saved_keys
        return {"ok": True, "fresh": fresh,
                "files": payload.get("files", []),
                "indexed_at": payload.get("indexed_at")}

    def ranked_content_search(self, query: str, max_results: int = 10,
                              path: str | None = None) -> dict:
        """Ranked content search over the persistent index.

        Scores each text file by term frequency of the query terms
        (plus a filename bonus), highest first. A missing or stale
        index is rebuilt first; only the top matches are re-read
        for matching line numbers. Returns ``{"ok", "query",
        "files": [{"relative", "score", "lines", "match_count"}]}``.
        """
        if not query or not query.strip():
            return {"ok": False, "error": "a search query is required"}
        if max_results <= 0:
            return {"ok": False, "error": "max_results must be positive"}
        loaded = self.load_index(path)
        if not loaded.get("ok") or not loaded.get("fresh"):
            built = self.build_index(path)
            if not built.get("ok"):
                return {"ok": False, "error": built.get("error", "index failed")}
            loaded = self.load_index(path)
        terms = _tokens(query)
        if not terms:
            return {"ok": False, "error": "a search query is required"}
        scored: list[dict] = []
        for entry in loaded.get("files", []):
            if not entry.get("is_text"):
                continue
            freqs = entry.get("terms") or {}
            score = sum(freqs.get(term, 0) for term in terms)
            name_lower = entry["relative"].lower()
            if any(term in name_lower for term in terms):
                score += 20
            if score > 0:
                scored.append({**entry, "score": score})
        scored.sort(key=lambda e: (-e["score"], e["relative"]))
        results: list[dict] = []
        for entry in scored[:max_results]:
            full = os.path.join(self.root, entry["relative"])
            try:
                text = _read_text_capped(full)
            except OSError:
                text = ""
            lines = [n + 1 for n, line in enumerate(text.splitlines())
                     if any(term in line.lower() for term in terms)]
            results.append({
                "relative": entry["relative"],
                "path": full,
                "score": entry["score"],
                "lines": lines[:10],
                "match_count": len(lines),
            })
        return {"ok": True, "query": query, "files": results}

    # -- duplicates -----------------------------------------------

    def find_duplicates(self) -> dict:
        """Group files with identical content (size + SHA-256).

        Files are only hashed when another file shares their size,
        so a large unique file is never hashed needlessly. Returns
        groups of two or more files with the same hash.
        """
        index = self.index_files()
        by_size: dict[int, list[dict]] = {}
        for entry in index["files"]:
            by_size.setdefault(entry["size_bytes"], []).append(entry)
        groups: list[dict] = []
        for size, entries in sorted(by_size.items()):
            if len(entries) < 2:
                continue
            by_hash: dict[str, list[dict]] = {}
            for entry in entries:
                try:
                    digest = _sha256(entry["path"])
                except OSError:
                    continue
                by_hash.setdefault(digest, []).append(entry)
            for digest, dupes in sorted(by_hash.items()):
                if len(dupes) < 2:
                    continue
                groups.append({
                    "sha256": digest,
                    "size_bytes": size,
                    "files": [d["relative"] for d in dupes],
                })
        return {"ok": True, "groups": groups}


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()

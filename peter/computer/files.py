"""File intelligence, scoped to the sandbox (PETER 4.0, Phase 3 prep).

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
import os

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
            summary.update({"lines": None, "words": None, "preview": []})
            return summary
        try:
            text = _read_text_capped(resolved)
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        lines = text.splitlines()
        summary.update({
            "lines": len(lines),
            "words": len(text.split()),
            "truncated": len(text) > MAX_READ_BYTES,
            "preview": lines[:5],
        })
        return summary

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

"""Second brain (v3.5.0): a local index over the user's own files.

"mere notes me DBMS kya hai" — Peter searches his own notes, quiz
banks and files and answers from them, instead of the web. Everything
is local-only:

- The index is a SQLite FTS5 database (BM25 ranking, stdlib only) at
  ``~/.peter/secondbrain.db`` — never in the repo, never uploaded.
- The files live in a folder the user chooses (default ``~/peter-files/``,
  on the laptop AND on the phone) plus the files Peter already ships
  with: ``notes.txt`` (project root), taught memory (``memory.json``)
  and the quiz banks (``quiz/*.json``).
- PDFs are read with ``pypdf`` when installed; without it a PDF is
  skipped and reported, never silently pretended to be read.
- ``my_info_private.json`` is NEVER indexed: phone numbers, dates of
  birth and emails stay out of the second brain entirely.

The index is built on first use and rebuilt on demand ("rebuild my
notes"). Answers come from the on-device LLM when one is available,
otherwise extractive: the best matching chunks, quoted with the file
they came from.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import time
from typing import Any

log = logging.getLogger(__name__)

# Default folder for his own files, on the laptop and on the phone
# (Termux home). Override with the PETER_FILES_DIR env var.
DEFAULT_FILES_DIR = os.path.join(os.path.expanduser("~"), "peter-files")
# Default index location: home folder, never the repo.
DEFAULT_INDEX_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "secondbrain.db"
)

TEXT_EXTENSIONS = (".txt", ".md", ".markdown")
CHUNK_CHARS = 600
CHUNK_OVERLAP = 100
DEFAULT_LIMIT = 3

# Words too common to search on their own (FTS5 would match everything).
# Roman + Devanagari: the Devanagari stopwords matter because FTS5's
# unicode61 tokenizer does split Devanagari words (v3.6.0 A11).
_STOPWORDS = {
    "kya", "hai", "hain", "ka", "ki", "ke", "me", "mein", "se", "ko",
    "aur", "ya", "the", "a", "an", "is", "are", "what", "which", "who",
    "how", "in", "on", "of", "to", "for", "batao", "bataiye", "tell",
    "mujhe", "mere", "meri", "mera", "notes", "note",
    "क्या", "है", "हैं", "का", "की", "के", "को", "से", "में", "और",
    "या", "यह", "वह", "जो", "तो", "भी", "ही", "मुझे", "मेरे", "मेरी",
    "मेरा", "बताओ", "बताइए", "नोट्स", "नोट",
}

# Unicode words (not just ASCII): Devanagari notes must tokenise.
#: Words are \w runs plus Devanagari runs. A plain [\w]+ splits
#: Devanagari words at their combining vowel signs (े, ा, ो are
#: category Mn, not \w), so "डेटाबेस" tokenised as single letters
#: and the Devanagari stopwords never matched. Including the
#: Devanagari block (U+0900-U+097F: letters + vowel signs + anusvara)
#: keeps "डेटाबेस" one word (v3.6.0 A11 fix).
_WORD_RE = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)


def _read_text_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read()
    except OSError:
        return ""


def _read_docx_file(path: str) -> str:
    """Text of a .docx, with the stdlib only (v3.6.0 A11).

    A .docx is a zip; the words live in ``word/document.xml`` as
    ``<w:t>`` runs. No new dependency. Returns "" when the file is
    not a readable .docx.
    """
    import xml.etree.ElementTree as ET
    import zipfile

    try:
        with zipfile.ZipFile(path) as zf:
            xml_bytes = zf.read("word/document.xml")
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""
    # PETER 6.0 Phase 4, Bandit B314: stdlib ElementTree expands
    # internal DTD entities, so a crafted .docx could smuggle a
    # billion-laughs payload into the index (external entities are
    # never fetched, but internal expansion is a local DoS). A real
    # Word document.xml never carries a DOCTYPE, so refuse any
    # document that declares one instead of parsing it — stdlib
    # only, no new dependency.
    if b"<!DOCTYPE" in xml_bytes or b"<!ENTITY" in xml_bytes:
        return ""
    try:
        root = ET.fromstring(xml_bytes)  # nosec B314 -- DTD/ENTITY rejected above; ElementTree never resolves external entities
    except ET.ParseError:
        return ""
    parts = []
    for node in root.iter():
        if node.tag.endswith("}t") or node.tag == "t":
            parts.append(node.text or "")
        elif node.tag.endswith("}p") or node.tag == "p":
            parts.append("\n")
    return " ".join("".join(parts).split())


def _read_pdf_file(path: str) -> str | None:
    """Text of a PDF, or None when no PDF reader is installed.

    Returns "" (not None) when the file is readable but has no text.
    """
    reader_cls = None
    pdf_error = None
    try:
        from pypdf import PdfReader as _PypdfReader
        from pypdf.errors import PdfReadError as _PypdfReadError

        reader_cls = _PypdfReader
        pdf_error = _PypdfReadError
    except ImportError:
        try:
            from PyPDF2 import PdfReader as _PyPDF2Reader
            from PyPDF2.errors import PdfReadError as _PyPDF2ReadError

            reader_cls = _PyPDF2Reader
            pdf_error = _PyPDF2ReadError
        except ImportError:
            return None
    try:
        reader = reader_cls(path)
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except (OSError, RuntimeError, ValueError, AttributeError, TypeError, pdf_error):
        log.warning("Could not read PDF: %s", path)
        return ""


def _chunk_text(text: str, source: str) -> list[dict]:
    """Split ``text`` into ~600-char chunks on paragraph boundaries."""
    text = re.sub(r"[ \t]+", " ", (text or "").strip())
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[dict] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 1 <= CHUNK_CHARS:
            current = f"{current}\n{para}".strip()
            continue
        if current:
            chunks.append({"source": source, "text": current})
        # A single over-long paragraph is hard-split with overlap.
        while len(para) > CHUNK_CHARS:
            chunks.append({"source": source, "text": para[:CHUNK_CHARS]})
            para = para[CHUNK_CHARS - CHUNK_OVERLAP :]
        current = para
    if current:
        chunks.append({"source": source, "text": current})
    return chunks


def _fts5_available(connection: sqlite3.Connection) -> bool:
    try:
        connection.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(x)")
        connection.execute("DROP TABLE _fts5_probe")
        return True
    except sqlite3.Error:
        return False


def _query_terms(query: str) -> list[str]:
    """Search terms from a question: lowercase words minus stopwords."""
    terms = []
    for word in _WORD_RE.findall((query or "").lower()):
        if word not in _STOPWORDS and word not in terms:
            terms.append(word)
    return terms


class SecondBrain:
    """Local BM25 (SQLite FTS5) index over the user's own files."""

    def __init__(
        self,
        files_dir: str | None = None,
        index_path: str | None = None,
        project_root: str | None = None,
    ):
        self.files_dir = files_dir or os.environ.get(
            "PETER_FILES_DIR", ""
        ) or DEFAULT_FILES_DIR
        self.index_path = index_path or os.environ.get(
            "PETER_SECONDBRAIN_DB", ""
        ) or DEFAULT_INDEX_PATH
        self.project_root = project_root or ""
        self._fts5: bool | None = None
        #: Milliseconds spent in the on-device LLM call of the most
        #: recent :meth:`answer` (0.0 when the extractive path ran).
        #: PETER 6.0 Phase 17 (rw14): the benchmark's ``llm_ms``
        #: metric is only set inside ``Assistant._ask_llm``, so a
        #: notes question the model answers looked like a slow
        #: "local" prompt (5.4 s with ``llm_ms`` 0.0). The skill
        #: copies this onto the context so the cost is attributed
        #: to the LLM. Observability only.
        self.last_llm_ms: float = 0.0

    # -- sources ---------------------------------------------------------
    def _collect_chunks(self) -> tuple[list[dict], dict]:
        """All chunks + a stats dict (files, skipped PDFs, ...)."""
        chunks: list[dict] = []
        stats: dict[str, Any] = {
            "files": 0,
            "skipped_pdf": [],
            "skipped_pdf_no_reader": False,
            "scanned_pdf": [],
        }
        # 1. His chosen folder: .txt/.md/.docx/.pdf, any subfolder.
        if os.path.isdir(self.files_dir):
            for root, _dirs, names in os.walk(self.files_dir):
                for name in sorted(names):
                    path = os.path.join(root, name)
                    rel = os.path.relpath(path, self.files_dir)
                    lower = name.lower()
                    if lower.endswith(TEXT_EXTENSIONS):
                        text = _read_text_file(path)
                        chunks.extend(_chunk_text(text, rel))
                        stats["files"] += 1
                    elif lower.endswith(".docx"):
                        text = _read_docx_file(path)
                        chunks.extend(_chunk_text(text, rel))
                        stats["files"] += 1
                    elif lower.endswith(".pdf"):
                        pdf_text = _read_pdf_file(path)
                        if pdf_text is None:
                            stats["skipped_pdf"].append(rel)
                            stats["skipped_pdf_no_reader"] = True
                        elif not pdf_text.strip():
                            # Readable PDF, no text: a scanned/image
                            # PDF. Reported honestly, never faked.
                            stats["scanned_pdf"].append(rel)
                            stats["files"] += 1
                        else:
                            chunks.extend(_chunk_text(pdf_text, rel))
                            stats["files"] += 1
        # 2. notes.txt next to the project root.
        if self.project_root:
            notes_path = os.path.join(self.project_root, "notes.txt")
            if os.path.isfile(notes_path):
                chunks.extend(
                    _chunk_text(_read_text_file(notes_path), "notes.txt")
                )
                stats["files"] += 1
            # 3. Taught memory ("remember that ...") — facts only.
            # my_info_private.json is deliberately NOT indexed.
            memory_path = os.path.join(self.project_root, "memory.json")
            try:
                with open(memory_path, encoding="utf-8") as f:
                    memory = json.load(f)
            except (OSError, ValueError):
                memory = {}
            if isinstance(memory, dict) and memory:
                lines = [
                    f"{label}: {value}"
                    for label, value in memory.items()
                    if isinstance(value, str) and value.strip()
                ]
                if lines:
                    chunks.extend(
                        _chunk_text("\n".join(lines), "memory (taught facts)")
                    )
                    stats["files"] += 1
            # 4. Quiz banks: each question + answer is one chunk.
            quiz_dir = os.path.join(self.project_root, "quiz")
            try:
                names = sorted(os.listdir(quiz_dir))
            except OSError:
                names = []
            for name in names:
                if not name.endswith(".json"):
                    continue
                try:
                    with open(
                        os.path.join(quiz_dir, name), encoding="utf-8"
                    ) as f:
                        questions = json.load(f)
                except (OSError, ValueError):
                    continue
                if not isinstance(questions, list):
                    continue
                subject = name[:-5]
                for entry in questions:
                    if not isinstance(entry, dict) or not entry.get("q"):
                        continue
                    options = entry.get("options") or []
                    answer_no = entry.get("answer")
                    parts = [f"Q: {entry['q']}"]
                    if options:
                        parts.append("Options: " + "; ".join(str(o) for o in options))
                    if isinstance(answer_no, int) and 0 <= answer_no < len(options):
                        parts.append(f"Answer: {options[answer_no]}")
                    if entry.get("explain"):
                        parts.append(f"Note: {entry['explain']}")
                    chunks.append(
                        {"source": f"quiz/{subject}", "text": " ".join(parts)}
                    )
                stats["files"] += 1
        stats["chunks"] = len(chunks)
        return chunks, stats

    # -- index -----------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        parent = os.path.dirname(self.index_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(self.index_path)
        if self._fts5 is None:
            self._fts5 = _fts5_available(conn)
        if self._fts5:
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunks "
                "USING fts5(source, text)"
            )
        else:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS chunks "
                "(source TEXT, text TEXT)"
            )
        return conn

    def build(self) -> dict:
        """(Re)build the whole index from the current files. Returns stats."""
        chunks, stats = self._collect_chunks()
        conn = self._connect()
        try:
            conn.execute("DELETE FROM chunks")
            conn.executemany(
                "INSERT INTO chunks (source, text) VALUES (?, ?)",
                [(c["source"], c["text"]) for c in chunks],
            )
            conn.commit()
        finally:
            conn.close()
        return stats

    def rebuild(self) -> dict:
        """Rebuild after the user adds files. Same as :meth:`build`."""
        return self.build()

    def is_indexed(self) -> bool:
        """True when an index file exists with at least one chunk."""
        if not os.path.isfile(self.index_path):
            return False
        try:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM chunks"
                ).fetchone()
                return bool(row and row[0] > 0)
            finally:
                conn.close()
        except sqlite3.Error:
            return False

    def count(self) -> int:
        """Chunks in the index (0 when not built)."""
        if not os.path.isfile(self.index_path):
            return 0
        try:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM chunks"
                ).fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()
        except sqlite3.Error:
            return 0

    # -- search ----------------------------------------------------------
    def search(self, query: str, limit: int = DEFAULT_LIMIT) -> list[dict]:
        """Best matching chunks: [{"source": ..., "text": ...}].

        BM25-ranked FTS5 search; falls back to a plain LIKE search on
        SQLite builds without FTS5. Empty when nothing matches.
        """
        terms = _query_terms(query)
        if not terms or not os.path.isfile(self.index_path):
            return []
        conn = self._connect()
        try:
            if self._fts5:
                match = " OR ".join(f'"{t}"' for t in terms)
                rows = conn.execute(
                    "SELECT source, text FROM chunks "
                    "WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?",
                    (match, limit),
                ).fetchall()
            else:
                like = " OR ".join("text LIKE ?" for _ in terms)
                rows = conn.execute(
                    f"SELECT source, text FROM chunks WHERE {like} LIMIT ?",  # nosec B608 -- LIKE fragments are fixed literals; terms are bound params
                    tuple(f"%{t}%" for t in terms) + (limit,),
                ).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()
        return [{"source": source, "text": text} for source, text in rows]

    def search_scored(self, query: str, limit: int = DEFAULT_LIMIT) -> list[dict]:
        """Best matching chunks WITH their FTS rank: [{"source", "text", "score"}].

        Same search as :meth:`search`, but each row also carries the
        BM25 rank (``score``; smaller is better — FTS5's ``bm25()``
        is negative, best match most negative). The hybrid retriever
        (``peter.embeddings.hybrid_retrieve``, P4.1 P3 items 78/81)
        needs the rank to blend FTS with vector similarity; plain
        :meth:`search` keeps the old shape for its existing callers.
        On SQLite builds without FTS5 every hit scores 0.0 (the LIKE
        fallback has no rank to report).
        """
        terms = _query_terms(query)
        if not terms or not os.path.isfile(self.index_path):
            return []
        conn = self._connect()
        try:
            if self._fts5:
                match = " OR ".join(f'"{t}"' for t in terms)
                rows = conn.execute(
                    "SELECT source, text, bm25(chunks) FROM chunks "
                    "WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?",
                    (match, limit),
                ).fetchall()
            else:
                like = " OR ".join("text LIKE ?" for _ in terms)
                rows = conn.execute(
                    f"SELECT source, text FROM chunks WHERE {like} LIMIT ?",  # nosec B608 -- LIKE fragments are fixed literals; terms are bound params
                    tuple(f"%{t}%" for t in terms) + (limit,),
                ).fetchall()
                rows = [(source, text, 0.0) for source, text in rows]
        except sqlite3.Error:
            return []
        finally:
            conn.close()
        return [
            {"source": source, "text": text, "score": float(score)}
            for source, text, score in rows
        ]

    def answer(self, query: str, llm=None) -> tuple[str | None, list[str]]:
        """Answer ``query`` from the index.

        Returns (answer, [source names]). With a working on-device LLM
        the answer is generated from the retrieved chunks; otherwise
        the best chunks are quoted directly (extractive). (None, [])
        when nothing in the index matches.
        """
        self.last_llm_ms = 0.0
        hits = self.search(query)
        if not hits:
            return None, []
        sources = []
        for hit in hits:
            if hit["source"] not in sources:
                sources.append(hit["source"])
        if llm is not None:
            try:
                available = llm.available()
            except (OSError, RuntimeError, ValueError, AttributeError, TypeError):
                available = False
            if available:
                # PETER 6.0 Phase 1, G8: the LLM prompt goes through
                # the same prompt-safety consumer as the assistant
                # (peter/prompt_safety.py, grounding_from_results).
                # Clean hits format byte-identically to the old manual
                # join ("[source] text" joined with "\n---\n"); a hit
                # flagged as an injected instruction contributes its
                # safe variant (or the stripped text), never the raw
                # instruction. The notes are the grounding, so the
                # same consumer output is passed as ``grounding=``.
                from .prompt_safety import grounding_from_results

                context = grounding_from_results(hits)
                # Time the model call itself (not the retrieval):
                # recorded whether or not the model returns text,
                # because the call is the cost. The caller
                # (peter.skills.search_second_brain) surfaces this
                # as ctx._last_llm_ms for the benchmark.
                _llm_started = time.monotonic()
                reply = llm.ask(
                    f"Answer this question using ONLY the notes below. "
                    f"If the notes do not contain the answer, say so.\n\n"
                    f"Question: {query}\n\nNotes:\n{context}",
                    system=(
                        "You answer questions using only the user's own "
                        "notes given to you. Keep it to 2-3 short "
                        "sentences, in the question's language. Never add "
                        "facts that are not in the notes."
                    ),
                    # v3.7.0: the notes are the grounding, so the
                    # personal-fact guard can allow answers the notes
                    # actually support (and block the rest).
                    grounding=context,
                )
                self.last_llm_ms = (
                    time.monotonic() - _llm_started
                ) * 1000.0
                if reply:
                    return reply, sources
        # Extractive fallback: quote the best chunks, trimmed for speech.
        parts = []
        for hit in hits:
            text = " ".join(hit["text"].split())
            if len(text) > 400:
                text = text[:400].rsplit(" ", 1)[0] + "…"
            parts.append(text)
        return " ".join(parts), sources

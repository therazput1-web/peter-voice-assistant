"""Embedding + FTS hybrid retrieval (Phase 1, F1.19; real model in Phase 2, A2.3).

Two layers:

- **Hashed TF baseline** (:func:`embed`, :func:`hybrid_search`) —
  deterministic, no model needed, kept for offline use and for the
  tests. It catches word-overlap the FTS ranker misses but does NOT
  understand synonyms — "dog" and "canine" are unrelated to it.
  This is the honest lexical baseline, and it stays the fallback
  when no embedding model is available.
- **Real embedding model** (:class:`RealEmbedder`, :class:`VectorMemory`) —
  Phase 2. The model is ``sentence-transformers/all-MiniLM-L6-v2``
  (80 MB, 384 dimensions, Apache 2.0), downloaded once to
  ``~/.peter/models/embeddings/`` and never in the repo. When that
  package is not installed, the fallback is the on-device Qwen
  model's own embeddings via ``llama-cpp-python`` (``embedding=True``)
  — also a real learned model, just a worse embedder than MiniLM.
  When neither is available, :class:`RealEmbedder` reports itself
  unavailable instead of pretending — the caller keeps the hashed
  baseline and says so.

:class:`VectorMemory` is vector-search long-term memory over the
Phase 1 memory schema (source, confidence, TTL, supersede/conflict,
top-k): each memory gets one embedding row (``memory_embeddings``:
memory id, model name, dimension, float32 vector blob), and
:meth:`VectorMemory.search` ranks live memories by cosine similarity
against the query embedding, blended 50/50 with the FTS-style
recency/confidence signal the store already carries. Embeddings are
recomputed lazily (missing rows only) so indexing is incremental.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import sqlite3
import struct
from typing import Any

DIM = 128
_WORD_RE = re.compile(r"[a-z0-9]+")

#: Real embedding model: small, fast, honest quality for retrieval.
REAL_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
REAL_MODEL_DIM = 384


def _tokens(text: str) -> list[str]:
    return _WORD_RE.findall((text or "").lower())


def _bucket(token: str) -> int:
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % DIM


def embed(text: str) -> list[float]:
    """Deterministic hashed TF vector (L2-normalized) — the baseline."""
    vec = [0.0] * DIM
    for token in _tokens(text):
        vec[_bucket(token)] += 1.0
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two (already normalized) vectors."""
    return sum(x * y for x, y in zip(a, b))


def hybrid_search(notes: list[dict], query: str, top_k: int = 5) -> list[dict]:
    """Blend FTS rank and embedding similarity over ``notes``.

    ``notes`` are the second-brain rows (``{"path", "title",
    "snippet", "score"}`` from ``secondbrain.search_notes`` — the
    FTS ``score`` is a rank where smaller is better). Returns the
    top_k rows with a ``hybrid_score`` (higher is better).
    """
    if not notes:
        return []
    query_vec = embed(query)
    best_fts = min(row.get("score", 0.0) for row in notes)
    worst_fts = max(row.get("score", 0.0) for row in notes)
    span = (worst_fts - best_fts) or 1.0
    scored = []
    for row in notes:
        text = f"{row.get('title', '')} {row.get('snippet', '')}"
        sim = cosine(query_vec, embed(text))
        fts_norm = 1.0 - (row.get("score", 0.0) - best_fts) / span
        hybrid = 0.5 * fts_norm + 0.5 * sim
        scored.append({**row, "hybrid_score": round(hybrid, 4)})
    scored.sort(key=lambda r: r["hybrid_score"], reverse=True)
    return scored[:top_k]


def hybrid_retrieve(second_brain, query: str, top_k: int = 3,
                    embedder: "RealEmbedder | None" = None,
                    candidate_limit: int = 10,
                    vector_weight: float = 0.5) -> list[dict]:
    """Unified hybrid retrieval (P4.1 P3 items 78/81): FTS5 + vectors.

    This is the ONE hybrid path the assistant uses for grounding
    (:meth:`peter.assistant.Assistant._ask_llm`). It replaces the two
    separate halves that used to exist side by side:

    1. FTS5 first (:meth:`peter.secondbrain.SecondBrain.search_scored`)
       — cheap, exact-word matches, with the BM25 rank. When FTS
       finds nothing, this returns [] WITHOUT loading any embedding
       model: there is nothing to re-rank, and a voice question must
       never pay a model-load stall for zero candidates.
    2. Vectors second — the query and each FTS candidate are embedded
       with ``embedder`` (a :class:`RealEmbedder` by default: MiniLM
       when it loads, else the on-device Qwen fallback — item 80
       means MiniLM is BLOCKED, so the Qwen fallback is the only
       real vector source here). When no real model is available the
       hashed-TF baseline (:func:`embed`) is used instead and the
       rows say so (``vector_source="hashed-baseline"``) — the
       caller never mistakes baseline scores for model scores.

    Each returned row carries the FTS ``score``, the blended
    ``hybrid_score`` (higher is better) and ``vector_source``
    (``"minilm"`` / ``"llama-cpp"`` / ``"hashed-baseline"``), on top
    of the ``source`` / ``text`` shape the assistant's grounding
    already consumes. ``vector_weight`` blends the two signals
    (0.5/0.5 by default); 0.0 is pure FTS, 1.0 pure vectors.
    """
    if not query or not (query or "").strip():
        return []
    if second_brain is None:
        return []
    try:
        search_scored = getattr(second_brain, "search_scored", None)
        if search_scored is None:
            # A second brain without scores (old shape): fall back to
            # plain search and treat every hit as equally ranked.
            hits = second_brain.search(query, limit=candidate_limit)
            candidates = [{**h, "score": 0.0} for h in hits]
        else:
            candidates = search_scored(query, limit=candidate_limit)
    except (sqlite3.Error, AttributeError, TypeError, ValueError):
        # Retrieval must never break the answer: a broken index or a
        # malformed query degrades to no grounding, not a crash.
        return []
    if not candidates:
        return []
    emb = embedder if embedder is not None else RealEmbedder()
    query_vec = None
    vector_source = "hashed-baseline"
    try:
        query_vec = emb.embed_one(query)
    except (OSError, ValueError, RuntimeError, ImportError, TypeError):
        # Model unavailable or failed on this input: fall through to
        # the hashed baseline below (rows say so via vector_source).
        query_vec = None
    if query_vec is not None:
        vector_source = (
            getattr(emb, "backend", None)
            or getattr(emb, "model_name", None)
            or "real-embedder"
        )
        try:
            texts = [f"{c.get('source', '')} {c.get('text', '')}"
                     for c in candidates]
            if hasattr(emb, "embed_many"):
                hit_vecs = emb.embed_many(texts)
            else:
                hit_vecs = [emb.embed_one(t) for t in texts]
        except (OSError, ValueError, RuntimeError, ImportError, TypeError):
            # One bad candidate batch must not lose the FTS ranking:
            # fall back to zero vector similarity for every hit.
            hit_vecs = [None] * len(candidates)
    else:
        query_vec = embed(query)
        hit_vecs = [embed(f"{c.get('source', '')} {c.get('text', '')}")
                    for c in candidates]
    scores = [float(c.get("score", 0.0)) for c in candidates]
    best_fts, worst_fts = min(scores), max(scores)
    span = (worst_fts - best_fts) or 1.0
    scored = []
    for row, hit_vec in zip(candidates, hit_vecs):
        if hit_vec is None or len(hit_vec) != len(query_vec):
            sim = 0.0
        else:
            sim = cosine(query_vec, hit_vec)
        fts_norm = 1.0 - (float(row.get("score", 0.0)) - best_fts) / span
        hybrid = (1.0 - vector_weight) * fts_norm + vector_weight * sim
        scored.append({
            **row,
            "hybrid_score": round(hybrid, 4),
            "vector_similarity": round(sim, 4),
            "vector_source": vector_source,
        })
    scored.sort(key=lambda r: r["hybrid_score"], reverse=True)
    return scored[:top_k]


# ---------------------------------------------------------------------------
# Real embedding model (Phase 2, A2.3)
# ---------------------------------------------------------------------------

class RealEmbedder:
    """A real learned embedding model, lazily loaded.

    Backend order: (1) sentence-transformers MiniLM-L6-v2 when the
    package is installed; (2) the on-device Qwen model through
    llama-cpp-python embeddings when a GGUF is downloaded. Either
    backend is a real model; the MiniLM one is the better embedder
    and the default. ``available()`` is False when neither exists —
    the caller must fall back to the hashed baseline and say so.
    """

    def __init__(self, model_name: str = REAL_MODEL_NAME,
                 cache_dir: str | None = None, llama_cls=None):
        self.model_name = model_name
        self.cache_dir = cache_dir or os.path.join(
            os.path.expanduser("~"), ".peter", "models", "embeddings")
        self._llama_cls = llama_cls
        # Either a SentenceTransformer or the llama-cpp class: both are
        # used duck-typed (encode / embed), so Any is the honest type.
        self._model: Any = None
        self._backend: str | None = None
        self.dim = REAL_MODEL_DIM

    @property
    def backend(self) -> str | None:
        """Which backend loaded ("minilm" / "llama-cpp" / None)."""
        return self._backend

    def available(self) -> bool:
        """True when a real embedding backend can be loaded."""
        if self._model is not None:
            return True
        try:
            import sentence_transformers  # noqa: F401

            return True
        except ImportError:
            pass
        if self._llama_cls is not None:
            return True
        try:
            import llama_cpp  # noqa: F401

            from .llm import find_model

            return find_model() is not None
        except ImportError:
            return False

    def _local_snapshot_dir(self) -> str | None:
        """Local snapshot dir for the default model, when fully present.

        The model is fetched with ``huggingface_hub.snapshot_download``
        into ``<cache_dir>/all-MiniLM-L6-v2/`` (a flat snapshot layout:
        ``config.json`` + ``model.safetensors`` + ``tokenizer.json`` +
        ``modules.json`` + ``1_Pooling/config.json`` at the top level).
        ``SentenceTransformer`` given the repo id + ``cache_folder``
        instead looks for the hub-cache layout
        (``models--sentence-transformers--all-MiniLM-L6-v2/snapshots/…``)
        and does NOT find this flat snapshot — with
        ``local_files_only=True`` that fails even though every file
        is on disk (item 80: the download retry landed the tokenizer
        files, yet ``load()`` still fell through to the llama-cpp
        fallback). Passing the snapshot directory itself makes the
        load use the files that are actually there. Returns None when
        the snapshot is absent or incomplete, so the caller falls back
        to the repo-id load (and then to llama-cpp) as before.
        """
        if self.model_name != REAL_MODEL_NAME:
            return None
        local = os.path.join(self.cache_dir, "all-MiniLM-L6-v2")
        needed = ("config.json", "model.safetensors", "tokenizer.json",
                  "tokenizer_config.json", "modules.json",
                  os.path.join("1_Pooling", "config.json"))
        if all(os.path.exists(os.path.join(local, name))
               for name in needed):
            return local
        return None

    def load(self) -> bool:
        """Load the model (once). Returns success."""
        if self._model is not None:
            return True
        try:
            from sentence_transformers import SentenceTransformer

            # local_files_only: a voice query must never trigger a
            # silent ~80 MB model download (that stall is what made a
            # notes question take ~30 s when the weights were missing).
            # The model is a setup-time download; when it is not on
            # disk yet, the llama-cpp fallback below is used instead.
            # Prefer the flat snapshot dir (see _local_snapshot_dir):
            # the repo-id + cache_folder form never finds it.
            model_arg = self._local_snapshot_dir() or self.model_name
            self._model = SentenceTransformer(
                model_arg, cache_folder=self.cache_dir,
                local_files_only=True)
            dim = self._model.get_embedding_dimension()
            if dim is None:  # pragma: no cover - MiniLM always reports one
                raise RuntimeError("embedding model reports no dimension")
            self.dim = int(dim)
            self._backend = "minilm"
            return True
        except ImportError:
            pass
        except (OSError, ValueError, RuntimeError):
            # A broken download / corrupt cache must not crash the
            # caller; the llama-cpp fallback is tried next. (Typed on
            # purpose: tests/test_wave6.py forbids bare `except
            # Exception` in this module.)
            self._model = None
        try:
            from .llm import find_model

            path = find_model()
            if path is None:
                return False
            cls = self._llama_cls
            if cls is None:
                from llama_cpp import Llama

                cls = Llama
            self._model = cls(model_path=path, n_ctx=512, embedding=True,
                              verbose=False)
            self.dim = 1536  # Qwen2.5-1.5B hidden size
            self._backend = "llama-cpp"
            return True
        except (OSError, ValueError, RuntimeError):
            # Bad model path / unloadable GGUF: report unavailable
            # instead of crashing the caller. Typed on purpose (see
            # above); anything else propagates as a real bug.
            self._model = None
            return False

    def embed_one(self, text: str) -> list[float] | None:
        """One L2-normalized embedding, or None when unavailable."""
        if not self.load():
            return None
        if self._backend == "minilm":
            vec = self._model.encode(
                [text or ""], normalize_embeddings=True)[0]
            return [float(v) for v in vec]
        result = self._model.embed(text or "")
        # llama-cpp's embed() returns one vector for a string input
        # when the model pools (MEAN/CLS) — but one vector PER TOKEN
        # when it does not pool, and Qwen is a causal LM (pooling
        # NONE), so the usual return is [[token vectors...]]. Mean-pool
        # the token vectors into one; a single vector is used as-is.
        # (The first measurement run crashed here with TypeError:
        # float() on a list, because the code read the token-vector
        # list as the vector itself.)
        if result and isinstance(result[0], (list, tuple)):
            vec = [sum(tok[i] for tok in result) / len(result)
                   for i in range(len(result[0]))]
        else:
            vec = [float(v) for v in result]
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return vec
        return [v / norm for v in vec]

    def embed_many(self, texts: list[str]) -> list[list[float] | None]:
        """Embeddings for a batch (None entries when unavailable)."""
        if not self.load():
            return [None] * len(texts)
        if self._backend == "minilm":
            vecs = self._model.encode(
                [t or "" for t in texts], normalize_embeddings=True)
            return [[float(v) for v in vec] for vec in vecs]
        return [self.embed_one(t) for t in texts]


def _pack(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack(blob: bytes) -> list[float]:
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob[: count * 4]))


class VectorMemory:
    """Vector-search long-term memory over the store (A2.3).

    Embeddings live in ``memory_embeddings`` (one row per memory,
    keyed by memory id + model name). :meth:`search` ranks live
    memories by cosine similarity to the query embedding; memories
    without an embedding are indexed lazily on first search.
    """

    def __init__(self, store, embedder: RealEmbedder | None = None):
        self.store = store
        self.embedder = embedder or RealEmbedder()
        self.store.conn.execute(
            "CREATE TABLE IF NOT EXISTS memory_embeddings ("
            " memory_id INTEGER PRIMARY KEY, model TEXT NOT NULL,"
            " dim INTEGER NOT NULL, vector BLOB NOT NULL,"
            " FOREIGN KEY(memory_id) REFERENCES memories(id))"
        )
        self.store.conn.commit()

    @property
    def model(self) -> str:
        return self.embedder.model_name

    def index(self, memory_id: int, text: str) -> bool:
        """Embed one memory now. False when no model is available."""
        vec = self.embedder.embed_one(text)
        if vec is None:
            return False
        self.store.conn.execute(
            "INSERT INTO memory_embeddings(memory_id, model, dim, vector)"
            " VALUES (?, ?, ?, ?) ON CONFLICT(memory_id) DO UPDATE SET"
            " model = excluded.model, dim = excluded.dim,"
            " vector = excluded.vector",
            (memory_id, self.model, len(vec), _pack(vec)),
        )
        self.store.conn.commit()
        return True

    def index_all(self) -> int:
        """Embed every live memory missing an embedding. Returns count."""
        rows = self.store.conn.execute(
            "SELECT m.id, m.text FROM memories m"
            " LEFT JOIN memory_embeddings e ON e.memory_id = m.id"
            " WHERE m.superseded_by IS NULL AND e.memory_id IS NULL"
        ).fetchall()
        indexed = 0
        for row in rows:
            if self.index(row["id"], row["text"]):
                indexed += 1
        return indexed

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """Top-k live memories by embedding similarity to ``query``.

        Returns ``[]`` when no model is available (the caller falls
        back to the hashed baseline and says so). Each row carries
        ``similarity`` (cosine, higher is better).
        """
        query_vec = self.embedder.embed_one(query)
        if query_vec is None:
            return []
        self.index_all()
        rows = self.store.conn.execute(
            "SELECT m.id, m.category, m.text, m.source, m.confidence,"
            " e.vector FROM memories m"
            " JOIN memory_embeddings e ON e.memory_id = m.id"
            " WHERE m.superseded_by IS NULL"
        ).fetchall()
        scored = []
        for row in rows:
            vec = _unpack(row["vector"])
            if len(vec) != len(query_vec):
                continue
            scored.append({
                "id": row["id"], "category": row["category"],
                "text": row["text"], "source": row["source"],
                "confidence": row["confidence"],
                "similarity": round(cosine(query_vec, vec), 4),
            })
        scored.sort(key=lambda r: r["similarity"], reverse=True)
        return scored[:top_k]

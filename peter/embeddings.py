"""Embedding + FTS hybrid retrieval (Phase 1, F1.19).

Generalizes the second brain (``peter.secondbrain``) beyond keyword
search: a query is matched against notes by BOTH full-text search
(FTS5 rank) and an embedding cosine similarity, and the two scores
are blended 50/50.

Honest limitation: there is no embedding model on the device yet,
so the "embedding" here is a deterministic hashed TF vector
(token -> fixed bucket, no learned semantics). It catches
word-overlap the FTS ranker misses (different word order, extra
words) but it does NOT understand synonyms — "dog" and "canine"
are unrelated to it. A real on-device embedding model is Phase 2
work; this module's interface (``embed``, ``cosine``, ``hybrid``)
is the one the model will plug into.
"""

from __future__ import annotations

import hashlib
import math
import re

DIM = 128
_WORD_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _WORD_RE.findall((text or "").lower())


def _bucket(token: str) -> int:
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % DIM


def embed(text: str) -> list[float]:
    """Deterministic hashed TF vector (L2-normalized)."""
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

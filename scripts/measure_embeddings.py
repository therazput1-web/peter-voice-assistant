"""Measure retrieval quality: real MiniLM vs hashed-TF baseline (A2.3).

Fixed benchmark: 12 query/memory pairs — synonyms and paraphrases
the baseline cannot match, plus unrelated pairs that must stay low.
Reports mean cosine for related vs unrelated pairs, per model, and
the top-1 retrieval accuracy over a small memory set.

Usage: python scripts/measure_embeddings.py
Writes evals/reports/embeddings-YYYY-MM-DD.json.
"""

from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from peter.embeddings import (  # noqa: E402
    RealEmbedder, VectorMemory, cosine, embed)
from peter.store import PeterStore  # noqa: E402

#: (query, related memory, unrelated memory)
PAIRS = [
    ("my canine", "my dog likes long walks", "my cat sleeps all day"),
    ("feline pet", "my cat sleeps all day", "I bought a new bicycle"),
    ("exam date", "DBMS exam is on Friday", "my dog likes long walks"),
    ("money spent on food", "lunch cost 250 rupees",
     "my cat sleeps all day"),
    ("how to study", "study for two hours every morning",
     "I bought a new bicycle"),
    ("bicycle ride", "I bought a new bicycle", "DBMS exam is on Friday"),
    ("pet walks", "my dog likes long walks", "lunch cost 250 rupees"),
    ("morning routine", "study for two hours every morning",
     "my cat sleeps all day"),
    ("food cost", "lunch cost 250 rupees", "I bought a new bicycle"),
    ("database test", "DBMS exam is on Friday", "my dog likes long walks"),
    ("animal companion", "my dog likes long walks",
     "lunch cost 250 rupees"),
    ("sleepy animal", "my cat sleeps all day", "DBMS exam is on Friday"),
]


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def main() -> int:
    embedder = RealEmbedder()
    if not embedder.available():
        print("Real embedding model unavailable (sentence-transformers "
              "not installed and no Qwen GGUF found).")
        print("Install: pip install sentence-transformers")
        return 2
    if not embedder.load():
        print("Real embedding model failed to load.")
        return 2
    print(f"Backend: {embedder.backend} ({embedder.model_name}, "
          f"dim {embedder.dim})")

    related_real, unrelated_real = [], []
    related_base, unrelated_base = [], []
    for query, related, unrelated in PAIRS:
        qv = embedder.embed_one(query)
        related_real.append(cosine(qv, embedder.embed_one(related)))
        unrelated_real.append(cosine(qv, embedder.embed_one(unrelated)))
        qb = embed(query)
        related_base.append(cosine(qb, embed(related)))
        unrelated_base.append(cosine(qb, embed(unrelated)))

    # Top-1 retrieval accuracy over the memory set.
    store = PeterStore(db_path=":memory:")
    memories = sorted({text for _, text, _ in PAIRS})
    for text in memories:
        store.add_memory(text=text, category="general", source="user",
                         confidence=1.0)
    vm = VectorMemory(store, embedder=embedder)
    vm.index_all()
    hits = 0
    for query, related, _ in PAIRS:
        results = vm.search(query, top_k=1)
        if results and results[0]["text"] == related:
            hits += 1
    # Baseline top-1 with the hashed embedder over the same set.
    base_hits = 0
    for query, related, _ in PAIRS:
        qv = embed(query)
        best = max(memories, key=lambda m: cosine(qv, embed(m)))
        if best == related:
            base_hits += 1

    report = {
        "date": time.strftime("%Y-%m-%d"),
        "model": embedder.model_name,
        "backend": embedder.backend,
        "dim": embedder.dim,
        "pairs": len(PAIRS),
        "real": {
            "related_mean_cosine": round(_mean(related_real), 4),
            "unrelated_mean_cosine": round(_mean(unrelated_real), 4),
            "top1_accuracy": round(hits / len(PAIRS), 4),
        },
        "hashed_baseline": {
            "related_mean_cosine": round(_mean(related_base), 4),
            "unrelated_mean_cosine": round(_mean(unrelated_base), 4),
            "top1_accuracy": round(base_hits / len(PAIRS), 4),
        },
    }
    print(f"Real model: related {report['real']['related_mean_cosine']:.3f} "
          f"vs unrelated {report['real']['unrelated_mean_cosine']:.3f}; "
          f"top-1 {hits}/{len(PAIRS)}")
    print(f"Hashed baseline: related "
          f"{report['hashed_baseline']['related_mean_cosine']:.3f} vs "
          f"unrelated {report['hashed_baseline']['unrelated_mean_cosine']:.3f}; "
          f"top-1 {base_hits}/{len(PAIRS)}")
    out_dir = os.path.join(ROOT, "evals", "reports")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"embeddings-{report['date']}.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(f"Report: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

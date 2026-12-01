"""Retry the MiniLM-L6-v2 download (PETER 4.1 item 80).

Original download (30 Nov 2026): ``huggingface_hub.snapshot_download``
into ``~/.peter/models/embeddings/all-MiniLM-L6-v2/`` — the weights
(``model.safetensors``, 90,868,376 bytes) landed but the tokenizer
files (``tokenizer.json``, ``tokenizer_config.json``, ``vocab.txt``,
``special_tokens_map.json``) never did: the retry hit a CAS error and
the user's download-approval request timed out, so it was never
re-requested. The user has now APPROVED the retry.

This script re-runs the SAME mechanism (``snapshot_download`` with
the same repo id and ``local_dir``) — huggingface_hub resumes and
only fetches the missing files. It then verifies, with the repo's
own :class:`peter.embeddings.RealEmbedder`, that a real 384-dim
MiniLM embedding is generated for a real sentence.

Usage: python scripts/retry_minilm_download.py
Exit 0 only when the MiniLM backend loads AND embeds a real sentence
(384-dim, finite, non-zero, distinct from a different sentence).
Exit 2 when the download/load still fails (item stays BLOCKED).
"""

from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

REPO_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "models", "embeddings",
    "all-MiniLM-L6-v2")

#: Files the tokenizer needs (what was missing after the 30 Nov run).
TOKENIZER_FILES = (
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
    "special_tokens_map.json",
)


def _sizes() -> dict[str, int]:
    out = {}
    for name in sorted(os.listdir(MODEL_DIR)):
        path = os.path.join(MODEL_DIR, name)
        if os.path.isfile(path):
            out[name] = os.path.getsize(path)
    return out


def main() -> int:
    print(f"Model dir: {MODEL_DIR}")
    print("Before:", _sizes())
    missing = [f for f in TOKENIZER_FILES
               if not os.path.exists(os.path.join(MODEL_DIR, f))]
    print("Missing tokenizer files:", missing or "none")

    from huggingface_hub import snapshot_download

    try:
        snapshot_download(repo_id=REPO_ID, local_dir=MODEL_DIR)
    except Exception as exc:  # noqa: BLE001 - report the exact error
        print(f"DOWNLOAD FAILED: {type(exc).__name__}: {exc}")
        return 2
    print("After:", _sizes())
    still_missing = [f for f in TOKENIZER_FILES
                     if not os.path.exists(os.path.join(MODEL_DIR, f))]
    if still_missing:
        print(f"STILL MISSING after download: {still_missing}")
        return 2

    from peter.embeddings import RealEmbedder, cosine

    emb = RealEmbedder()
    if not emb.load() or emb.backend != "minilm":
        print(f"LOAD FAILED: backend={emb.backend!r} (want 'minilm')")
        return 2
    print(f"Backend: {emb.backend}, dim: {emb.dim}")
    a = emb.embed_one("my dog likes long walks in the park")
    b = emb.embed_one("quantum chromodynamics describes quarks")
    c = emb.embed_one("my canine enjoys long strolls in the park")
    if a is None or b is None or c is None:
        print("EMBED FAILED: embed_one returned None")
        return 2
    print(f"dim(a)={len(a)} dim(b)={len(b)}")
    print(f"finite(a)={all(math.isfinite(v) for v in a)} "
          f"finite(b)={all(math.isfinite(v) for v in b)}")
    print(f"norm(a)={math.sqrt(sum(v * v for v in a)):.6f} "
          f"norm(b)={math.sqrt(sum(v * v for v in b)):.6f}")
    print(f"nonzero(a)={any(v != 0.0 for v in a)} "
          f"nonzero(b)={any(v != 0.0 for v in b)}")
    print(f"cosine(a, b)={cosine(a, b):.4f} "
          f"(different sentences must not be ~1.0)")
    print(f"cosine(a, c)={cosine(a, c):.4f} "
          f"(related paraphrase must beat unrelated b)")
    print(f"first5(a)={[round(v, 4) for v in a[:5]]}")
    ok = (len(a) == 384 and len(b) == 384
          and all(math.isfinite(v) for v in a + b)
          and any(v != 0.0 for v in a)
          and cosine(a, b) < 0.99
          and cosine(a, c) > cosine(a, b))
    print("VERIFIED" if ok else "NOT VERIFIED")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

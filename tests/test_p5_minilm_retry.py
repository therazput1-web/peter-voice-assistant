"""P4.1 item 80 — MiniLM tokenizer/download retry, verified.

30 Nov 2026 the MiniLM weights (``model.safetensors``) were on disk
but the tokenizer files never landed (CAS error on the retry; the
user's download-approval request timed out). The user has now
APPROVED the retry: ``scripts/retry_minilm_download.py`` re-ran the
same ``huggingface_hub.snapshot_download`` and all four tokenizer
files landed (``tokenizer.json`` 466,247 B, ``vocab.txt`` 231,508 B,
``tokenizer_config.json`` 350 B, ``special_tokens_map.json`` 112 B).

The download alone did NOT fix the load: ``RealEmbedder.load()``
passed the repo id + ``cache_folder`` to ``SentenceTransformer``,
which looks for the hub-cache layout
(``models--sentence-transformers--all-MiniLM-L6-v2/snapshots/…``)
and never finds the flat ``snapshot_download`` layout in
``~/.peter/models/embeddings/all-MiniLM-L6-v2/`` — with
``local_files_only=True`` it failed (``OSError``: couldn't connect
to huggingface.co / not in cached files) and fell through to the
llama-cpp Qwen fallback. The fix (``peter/embeddings.py``:
``RealEmbedder._local_snapshot_dir``) passes the snapshot
directory itself when it is fully present.

These tests prove, with the REAL model (no fakes, no hashed
baseline relabelled), that MiniLM loads and embeds: 384-dim,
L2-normalized, finite, non-zero, and semantically discriminating
(measured 1 Dec 2026: related paraphrase 0.9171 vs unrelated
0.0774). They skip — never fake-pass — when the model is not on
disk or sentence-transformers is not installed.
"""

import math
import os

import pytest

from peter.embeddings import (
    REAL_MODEL_DIM,
    RealEmbedder,
    cosine,
)

MODEL_DIR = os.path.join(
    os.path.expanduser("~"), ".peter", "models", "embeddings",
    "all-MiniLM-L6-v2")

TOKENIZER_FILES = (
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
    "special_tokens_map.json",
)

DOG = "my dog likes long walks in the park"
DOG_PARAPHRASE = "my canine enjoys long strolls in the park"
PHYSICS = "quantum chromodynamics describes quarks"


def _snapshot_complete(cache_dir: str) -> bool:
    """All files _local_snapshot_dir requires, in a given cache dir."""
    local = os.path.join(cache_dir, "all-MiniLM-L6-v2")
    needed = ("config.json", "model.safetensors", "tokenizer.json",
              "tokenizer_config.json", "modules.json",
              os.path.join("1_Pooling", "config.json"))
    return all(os.path.exists(os.path.join(local, name))
               for name in needed)


def test_local_snapshot_dir_found_when_complete(tmp_path) -> None:
    """_local_snapshot_dir returns the flat snapshot dir, or None."""
    cache = tmp_path / "embeddings"
    snap = cache / "all-MiniLM-L6-v2"
    (snap / "1_Pooling").mkdir(parents=True)
    for name in ("config.json", "model.safetensors", "tokenizer.json",
                 "tokenizer_config.json", "modules.json"):
        (snap / name).write_text("{}")
    (snap / "1_Pooling" / "config.json").write_text("{}")
    embedder = RealEmbedder(cache_dir=str(cache))
    assert embedder._local_snapshot_dir() == str(snap)
    # One file missing -> None (repo-id load / llama-cpp fallback).
    os.remove(snap / "tokenizer.json")
    assert embedder._local_snapshot_dir() is None


def test_local_snapshot_dir_ignores_other_model_names(tmp_path) -> None:
    """A non-default model_name never resolves to the MiniLM snapshot."""
    embedder = RealEmbedder(model_name="other/model",
                            cache_dir=str(tmp_path))
    assert embedder._local_snapshot_dir() is None


def test_minilm_tokenizer_files_on_disk() -> None:
    """The 1 Dec 2026 retry landed all four tokenizer files."""
    missing = [f for f in TOKENIZER_FILES
               if not os.path.exists(os.path.join(MODEL_DIR, f))]
    if not os.path.isdir(MODEL_DIR):
        pytest.skip("MiniLM snapshot not downloaded on this machine")
    assert not missing, f"tokenizer files still missing: {missing}"
    assert os.path.getsize(
        os.path.join(MODEL_DIR, "tokenizer.json")) == 466247
    assert os.path.getsize(os.path.join(MODEL_DIR, "vocab.txt")) == 231508


@pytest.fixture(scope="module")
def minilm_embedder():
    """One shared real MiniLM load for the module (slow: ~minutes)."""
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        pytest.skip("sentence-transformers not installed")
    if not _snapshot_complete(os.path.dirname(MODEL_DIR)):
        pytest.skip("MiniLM snapshot incomplete on this machine")
    embedder = RealEmbedder()
    assert embedder.load() is True, "RealEmbedder failed to load"
    assert embedder.backend == "minilm", (
        f"expected MiniLM backend, got {embedder.backend!r} "
        "(still falling through to llama-cpp?)")
    assert embedder.dim == REAL_MODEL_DIM == 384
    return embedder


def test_real_embedder_loads_minilm_backend(minilm_embedder) -> None:
    """The load path now finds the flat snapshot (item 80's real bug)."""
    assert minilm_embedder.backend == "minilm"
    assert minilm_embedder.dim == 384


def test_minilm_embedding_is_real(minilm_embedder) -> None:
    """A real 384-dim MiniLM embedding: finite, normalized, semantic.

    Measured 1 Dec 2026 via scripts/retry_minilm_download.py:
    related paraphrase cosine 0.9171, unrelated 0.0774. Thresholds
    below keep a wide margin around those measured numbers.
    """
    vec = minilm_embedder.embed_one(DOG)
    assert vec is not None
    assert len(vec) == 384
    assert all(math.isfinite(v) for v in vec)
    assert any(v != 0.0 for v in vec)
    assert math.sqrt(sum(v * v for v in vec)) == pytest.approx(1.0)
    related = minilm_embedder.embed_one(DOG_PARAPHRASE)
    unrelated = minilm_embedder.embed_one(PHYSICS)
    assert len(related) == 384 and len(unrelated) == 384
    assert cosine(vec, related) > 0.7
    assert cosine(vec, unrelated) < 0.3
    assert cosine(vec, related) > cosine(vec, unrelated)


def test_minilm_embed_many(minilm_embedder) -> None:
    """Batch embedding returns one 384-dim vector per input."""
    vecs = minilm_embedder.embed_many([DOG, PHYSICS])
    assert len(vecs) == 2
    for vec in vecs:
        assert vec is not None
        assert len(vec) == 384
        assert all(math.isfinite(v) for v in vec)


class _FakeTransformer:
    """Stand-in for SentenceTransformer: new API only, no real load."""

    def __init__(self, *args, **kwargs):
        pass

    def get_embedding_dimension(self):
        return 384

    def get_sentence_embedding_dimension(self):  # pragma: no cover
        raise AssertionError(
            "deprecated get_sentence_embedding_dimension must not be called")


def test_load_uses_renamed_dimension_api(monkeypatch, tmp_path) -> None:
    """Phase 12 robustness: load() must not call the deprecated
    ``get_sentence_embedding_dimension`` (removed in a future
    sentence-transformers release; it already emits a FutureWarning
    on 6.3.0). The fake raises if the old name is ever touched, so
    this fails loudly instead of passing on a warning.
    """
    st = pytest.importorskip(
        "sentence_transformers",
        reason="sentence-transformers not installed")

    monkeypatch.setattr(st, "SentenceTransformer", _FakeTransformer)
    embedder = RealEmbedder(cache_dir=str(tmp_path))
    assert embedder.load() is True
    assert embedder.backend == "minilm"
    assert embedder.dim == 384


def test_load_reports_unavailable_when_dimension_is_none(
        monkeypatch, tmp_path) -> None:
    """A model that reports no dimension must fall through to the
    llama-cpp fallback (and report unavailable when that is absent)
    instead of crashing on ``int(None)``.
    """
    st = pytest.importorskip(
        "sentence_transformers",
        reason="sentence-transformers not installed")

    import peter.llm

    class _NoDimTransformer(_FakeTransformer):
        def get_embedding_dimension(self):
            return None

    monkeypatch.setattr(st, "SentenceTransformer", _NoDimTransformer)
    monkeypatch.setattr(peter.llm, "find_model", lambda *a, **k: None)
    embedder = RealEmbedder(cache_dir=str(tmp_path))
    assert embedder.load() is False
    assert embedder.backend is None

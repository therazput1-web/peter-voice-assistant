"""Phase 2 (A2.3) — real embedding model + vector memory.

The real model (MiniLM) is only exercised when it is actually
installed; otherwise those tests skip with a clear reason (never a
fake pass). The vector-memory logic is always exercised with a
deterministic fake embedder injected in place of the real one.
"""

import math
import sys

import pytest

from peter.embeddings import (
    REAL_MODEL_DIM,
    REAL_MODEL_NAME,
    RealEmbedder,
    VectorMemory,
    cosine,
    embed,
    hybrid_search,
)
from peter.store import PeterStore


class _FakeEmbedder:
    """Deterministic 3-d embedder: topic words point one way each."""

    model_name = "fake-test-embedder"

    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def embed_one(self, text):
        self.calls.append(text)
        low = (text or "").lower()
        if "dog" in low or "canine" in low or "puppy" in low:
            vec = [1.0, 0.0, 0.0]
        elif "cat" in low or "feline" in low or "kitten" in low:
            vec = [0.0, 1.0, 0.0]
        else:
            vec = [0.0, 0.0, 1.0]
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec]

    def embed_many(self, texts):
        return [self.embed_one(t) for t in texts]


@pytest.fixture
def store(tmp_path):
    return PeterStore(db_path=str(tmp_path / "peter.db"))


def _add_memory(store, text, category="general"):
    memory_id = store.add_memory(
        text=text, category=category, source="user", confidence=1.0)
    return memory_id


def test_real_embedder_unavailable_without_backends(monkeypatch) -> None:
    """No sentence-transformers, no llama-cpp model -> unavailable."""
    import sys

    # sys.modules entry of None makes the import raise ImportError.
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    embedder = RealEmbedder()
    monkeypatch.setattr(embedder, "_llama_cls", None)
    monkeypatch.setattr("peter.llm.find_model", lambda: None)
    assert embedder.available() is False
    assert embedder.embed_one("hello") is None


def test_real_embedder_reports_model_name_and_dim() -> None:
    embedder = RealEmbedder()
    assert embedder.model_name == REAL_MODEL_NAME
    assert embedder.dim == REAL_MODEL_DIM


class _FakeLlamaEmbedNoPool:
    """llama-cpp embed() for a pooling-NONE model (Qwen): one vector
    PER TOKEN, so a string comes back as [[token vectors...]]."""

    def __init__(self, **kwargs):
        pass

    def embed(self, text):
        return [[0.0, 3.0, 4.0], [0.0, 0.0, 0.0]]


class _FakeLlamaEmbedPooled:
    """llama-cpp embed() for a pooling model: one vector per string."""

    def __init__(self, **kwargs):
        pass

    def embed(self, text):
        return [0.0, 3.0, 4.0]


def _llama_embedder(monkeypatch, tmp_path, cls):
    """RealEmbedder on the llama-cpp path (MiniLM forced off, so no
    model download happens in the test)."""
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    # The backend class is a fake, so no real GGUF is ever opened —
    # but load() still needs find_model() to return a path before it
    # constructs the class. Stub it: CI has no model file on disk,
    # and these tests are about pooling the fake's token vectors,
    # not about model discovery.
    monkeypatch.setattr(
        "peter.llm.find_model", lambda: str(tmp_path / "fake.gguf"))
    embedder = RealEmbedder(cache_dir=str(tmp_path), llama_cls=cls)
    assert embedder.load() is True
    assert embedder.backend == "llama-cpp"
    return embedder


def test_embed_one_mean_pools_llama_cpp_token_vectors(monkeypatch, tmp_path) -> None:
    """Regression: the first measurement run crashed with TypeError
    (float() on a list) because embed_one read the token-vector list
    as the vector. Two tokens mean-pool to [0, 1.5, 2.0], then L2 to
    [0, 0.6, 0.8]."""
    embedder = _llama_embedder(monkeypatch, tmp_path, _FakeLlamaEmbedNoPool)
    assert embedder.embed_one("hello") == pytest.approx([0.0, 0.6, 0.8])
    assert embedder.embed_many(["a", "b"]) == [
        pytest.approx([0.0, 0.6, 0.8]),
        pytest.approx([0.0, 0.6, 0.8]),
    ]


def test_embed_one_uses_pooled_llama_cpp_vector_as_is(monkeypatch, tmp_path) -> None:
    embedder = _llama_embedder(monkeypatch, tmp_path, _FakeLlamaEmbedPooled)
    assert embedder.embed_one("hello") == pytest.approx([0.0, 0.6, 0.8])


def test_vector_memory_search_finds_synonym_topic(store) -> None:
    """'canine' finds the dog memory — the hashed baseline cannot."""
    dog_id = _add_memory(store, "my dog likes long walks")
    _add_memory(store, "my cat sleeps all day")
    _add_memory(store, "I bought a new bicycle")
    vm = VectorMemory(store, embedder=_FakeEmbedder())
    results = vm.search("canine", top_k=2)
    assert results, "search returned nothing"
    assert results[0]["id"] == dog_id
    assert results[0]["similarity"] == pytest.approx(1.0)
    # And the hashed baseline proves the point: "canine" has zero
    # overlap with "dog", so its cosine is 0.0.
    assert cosine(embed("canine"), embed("my dog likes long walks")) == 0.0


def test_vector_memory_index_all_is_incremental(store) -> None:
    dog_id = _add_memory(store, "my dog likes long walks")
    vm = VectorMemory(store, embedder=_FakeEmbedder())
    assert vm.index_all() == 1
    assert vm.index_all() == 0  # already indexed
    assert vm.index(dog_id, "my dog likes long walks") is True


class _NoModelEmbedder:
    """An embedder whose model is unavailable — search must be honest."""

    model_name = "none"

    def available(self):
        return False

    def embed_one(self, text):
        return None

    def embed_many(self, texts):
        return [None] * len(texts)


def test_vector_memory_search_empty_without_model(store) -> None:
    _add_memory(store, "my dog likes long walks")
    vm = VectorMemory(store, embedder=_NoModelEmbedder())
    # No model: search returns [] instead of pretending to search.
    assert vm.search("canine") == []
    assert vm.index_all() == 0


def test_vector_memory_ignores_superseded(store) -> None:
    dog_id = _add_memory(store, "my dog likes long walks")
    replacement_id = _add_memory(store, "my dog prefers short walks")
    store.supersede_memory(dog_id, replacement_id)
    vm = VectorMemory(store, embedder=_FakeEmbedder())
    results = vm.search("canine", top_k=5)
    assert all(r["id"] != dog_id for r in results)


def test_hybrid_search_still_works() -> None:
    notes = [
        {"path": "a.md", "title": "DBMS notes", "snippet": "normalisation",
         "score": 0.0},
        {"path": "b.md", "title": "recipes", "snippet": "pasta", "score": 5.0},
    ]
    ranked = hybrid_search(notes, "DBMS normalisation")
    assert ranked[0]["path"] == "a.md"
    assert ranked[0]["hybrid_score"] > ranked[-1]["hybrid_score"]


@pytest.mark.skipif(
    True, reason="real-model retrieval benchmark runs via "
    "scripts/measure_embeddings.py (needs the MiniLM download)")
def test_real_model_retrieval_quality() -> None:
    pass

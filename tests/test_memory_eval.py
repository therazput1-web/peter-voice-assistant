"""Tests for the memory quality evaluation harness (PETER 5.0,
Section 10, items 10.8 + 10.13).

The harness itself is exercised end to end with ``use_model=False``
(fast, deterministic — keyword + hashed-TF baselines only). The
real-model numbers come from running
``python3 -m peter.memory_eval`` in the report, not from these
tests: a test that loaded the Qwen model would be slow and would
fail on machines without the model file. Vector retrieval logic
is measured here with the same deterministic fake embedder the
existing embedding tests use — topic words share one direction,
so a synonym query ("canine") must retrieve the dog memory.
"""

import math

import pytest

from peter.embeddings import VectorMemory
from peter.memory_eval import (
    FIXTURE_MEMORIES,
    SEMANTIC_QUERIES,
    _precision_recall_mrr,
    hashed_rank,
    keyword_rank,
    run_evaluation,
)
from peter.store import PeterStore


class _FakeEmbedder:
    """Deterministic 3-d embedder: topic words point one way each."""

    model_name = "fake-test-embedder"

    def embed_one(self, text):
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
    db = PeterStore(db_path=str(tmp_path / "peter.db"))
    yield db
    db.close()


def _fixture_store(store):
    ids = []
    for category, text in FIXTURE_MEMORIES:
        ids.append(store.add_memory(text=text, category=category,
                                    source="user", confidence=1.0))
    return ids


def test_precision_recall_mrr_math() -> None:
    # Relevant at rank 1: perfect recall, P@3 = 1/3, MRR = 1.0.
    metrics = _precision_recall_mrr([7, 3, 9], {7})
    assert metrics["precision@3"] == pytest.approx(1 / 3, abs=1e-4)
    assert metrics["recall@3"] == 1.0
    assert metrics["mrr"] == 1.0
    # Relevant at rank 3 only.
    metrics = _precision_recall_mrr([3, 9, 7], {7})
    assert metrics["recall@3"] == 1.0
    assert metrics["mrr"] == pytest.approx(1 / 3, abs=1e-4)
    # Nothing relevant in the top 3.
    metrics = _precision_recall_mrr([3, 9, 11], {7})
    assert metrics == {"precision@3": 0.0, "recall@3": 0.0, "mrr": 0.0}


def test_keyword_baseline_finds_paraphrases_not_synonyms(store) -> None:
    """Measured 10.8 property: keyword search cannot do synonyms."""
    ids = _fixture_store(store)
    by_id = {mid: idx for idx, mid in enumerate(ids)}
    paraphrase_recall = []
    synonym_precision = []
    for query, relevant, kind in SEMANTIC_QUERIES:
        ranked = [by_id[mid] for mid in keyword_rank(store, query)
                  if mid in by_id]
        metrics = _precision_recall_mrr(ranked, relevant)
        if kind == "paraphrase":
            paraphrase_recall.append(metrics["recall@3"])
        else:
            synonym_precision.append(metrics["precision@3"])
    assert paraphrase_recall == [1.0] * 6
    assert synonym_precision == [0.0] * 5


def test_hashed_tf_baseline_mostly_misses_synonyms(store) -> None:
    """The hashed baseline is lexical too — synonyms score ~0.

    One synonym query ("feline companion") does retrieve the cat
    memory at rank 2 — that is a 128-dim hash collision ("feline" /
    "companion" share buckets with tokens in the cat memory), not
    semantics: the same query's top hit is an unrelated memory.
    The measured mean synonym P@3 is therefore 0.0667 (one lucky
    hit in five queries), not 0.0, and the test pins that measured
    value instead of pretending the baseline is clean.
    """
    ids = _fixture_store(store)
    by_id = {mid: idx for idx, mid in enumerate(ids)}
    synonym_precision = []
    for query, relevant, kind in SEMANTIC_QUERIES:
        ranked = [by_id[mid] for mid in hashed_rank(store, query)
                  if mid in by_id]
        metrics = _precision_recall_mrr(ranked, relevant)
        if kind == "synonym":
            synonym_precision.append(metrics["precision@3"])
        else:
            assert metrics["recall@3"] == 1.0
    assert synonym_precision == [0.0, 0.0, pytest.approx(1 / 3, abs=1e-4),
                                 0.0, 0.0]
    assert sum(synonym_precision) / len(synonym_precision) == pytest.approx(
        0.0667, abs=1e-4)


def test_vector_search_retrieves_by_meaning_not_keywords(store) -> None:
    """With a real semantic direction, 'canine' finds the dog."""
    ids = _fixture_store(store)
    vector = VectorMemory(store, embedder=_FakeEmbedder())
    dog_id = ids[0]
    cat_id = ids[1]
    hits = vector.search("canine pet", top_k=3)
    assert hits[0]["id"] == dog_id
    assert hits[0]["similarity"] == pytest.approx(1.0)
    hits = vector.search("feline companion", top_k=3)
    assert hits[0]["id"] == cat_id
    # And a paraphrase still works: "dog Bruno" finds the dog.
    hits = vector.search("dog Bruno", top_k=3)
    assert hits[0]["id"] == dog_id


def test_harness_no_model_run_reports_measured_sections() -> None:
    report = run_evaluation(use_model=False)
    sem = report["semantic_retrieval"]
    assert sem["vector_source"].startswith("unavailable")
    assert sem["retrievers"]["vector"]["status"] == "unavailable"
    keyword = sem["retrievers"]["keyword"]
    assert keyword["n_queries"] == len(SEMANTIC_QUERIES)
    assert keyword["paraphrase"]["recall@3"] == 1.0
    assert keyword["synonym"]["precision@3"] == 0.0
    hashed = sem["retrievers"]["hashed_tf"]
    assert hashed["paraphrase"]["recall@3"] == 1.0
    # One synonym hit is a hash collision (see
    # test_hashed_tf_baseline_mostly_misses_synonyms), not semantics.
    assert hashed["synonym"]["precision@3"] == pytest.approx(0.0667, abs=1e-4)

    stale = report["staleness"]
    assert stale["expired_but_live"] == 2
    assert stale["superseded"] == 1

    contra = report["contradictions"]
    assert contra["facts_checked"] == 3
    assert contra["conflicts_found"] == 1
    assert contra["current_answer"] == "green"
    assert contra["current_answer_flags_conflict"] is True
    assert contra["previous_values_kept"] == ["blue"]

    pref = report["preferences"]
    assert pref["repeated_choice_learned"] is True
    assert pref["learned_option"] == "tea"
    assert pref["split_vote_learned"] is False

    time_aware = report["time_aware"]
    assert time_aware["yesterday_correct"] is True
    assert time_aware["last_week_correct"] is True
    assert time_aware["most_recent_cricket_first"] is True

    episodic = report["episodic"]
    assert episodic["episodes_stored"] == 4
    assert episodic["by_person_correct"] is True

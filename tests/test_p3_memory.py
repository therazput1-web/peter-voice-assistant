"""P4.1 P3 items 78/81 (hybrid retrieval) + 82 (bare "delete that").

Items 78/81: the unified hybrid path (``peter.embeddings.
hybrid_retrieve``: FTS5 candidates re-ranked with embedder vectors)
wired into the assistant's retrieval (``Assistant._ask_llm``).
The vector side is exercised with a deterministic fake embedder
(same pattern as ``tests/test_embeddings_real.py``): the fake maps
topic words to axes, so the tests prove the MECHANISM (vectors
re-rank FTS candidates; a synonym query finds the right note) —
not the quality of any real model. Real-model numbers come from
the measurement run, not from these tests.

Item 82: bare follow-ups with no object noun ("usko hata do",
"wahi wala", "delete that") resolved against the last mentioned
entity in the conversation window. The rule is strict on purpose:
one clear last entity resolves (and only ever proposes — the
assistant confirms with a nonce before deleting anything);
anything ambiguous, undeletable, or absent clarifies instead.
"""

import math

import pytest

from peter.conversation import ConversationContext
from peter.embeddings import hybrid_retrieve
from peter.reference import (
    RecentState,
    is_bare_delete,
    resolve,
    resolve_bare_delete,
)
from peter.secondbrain import SecondBrain
from peter.store import PeterStore


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

class _FakeEmbedder:
    """Deterministic 3-d embedder: topic words point one way each."""

    model_name = "fake-test-embedder"

    def available(self):
        return True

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


class _NoModelEmbedder:
    """An embedder whose model is unavailable — honest fallback."""

    model_name = "none"

    def available(self):
        return False

    def embed_one(self, text):
        return None

    def embed_many(self, texts):
        return [None] * len(texts)


def _brain_with_notes(tmp_path, notes):
    """A SecondBrain indexed over one temp notes file per note."""
    files_dir = tmp_path / "files"
    files_dir.mkdir()
    for i, note in enumerate(notes):
        (files_dir / f"note{i}.txt").write_text(note, encoding="utf-8")
    index_path = str(tmp_path / "secondbrain.db")
    brain = SecondBrain(files_dir=str(files_dir),
                        project_root=str(tmp_path),
                        index_path=index_path)
    brain.build()
    return brain


@pytest.fixture
def store(tmp_path):
    return PeterStore(db_path=str(tmp_path / "peter.db"))


# ---------------------------------------------------------------------------
# item 78/81 — hybrid retrieval
# ---------------------------------------------------------------------------

def test_search_scored_returns_bm25_ranks(tmp_path) -> None:
    brain = _brain_with_notes(tmp_path, [
        "my dog likes long walks",
        "my cat sleeps all day",
        "I bought a new bicycle",
    ])
    scored = brain.search_scored("my dog", limit=5)
    assert scored, "FTS found nothing"
    assert all("score" in row for row in scored)
    # Best rank first (FTS5 bm25: smaller is better).
    scores = [row["score"] for row in scored]
    assert scores == sorted(scores)
    assert scored[0]["text"] == "my dog likes long walks"
    # Plain search keeps its old shape (no score key).
    plain = brain.search("my dog", limit=5)
    assert all("score" not in row for row in plain)


def test_hybrid_retrieve_synonym_beats_fts_order(tmp_path) -> None:
    """'my canine' — FTS can only match the shared word 'my', so all
    three notes tie on FTS; the vectors must put the dog note first
    (the hashed baseline cannot: 'canine' shares no word with 'dog')."""
    brain = _brain_with_notes(tmp_path, [
        "my dog likes long walks",
        "my cat sleeps all day",
        "my bike is quite new",
    ])
    ranked = hybrid_retrieve(brain, "my canine", top_k=3,
                             embedder=_FakeEmbedder())
    assert ranked, "hybrid returned nothing"
    assert ranked[0]["text"] == "my dog likes long walks"
    assert ranked[0]["vector_source"] == "fake-test-embedder"
    assert ranked[0]["hybrid_score"] > ranked[-1]["hybrid_score"]
    # And the feline query mirrors it.
    ranked = hybrid_retrieve(brain, "my feline", top_k=3,
                             embedder=_FakeEmbedder())
    assert ranked[0]["text"] == "my cat sleeps all day"


def test_hybrid_retrieve_reports_vector_source(tmp_path) -> None:
    brain = _brain_with_notes(tmp_path, ["my dog likes long walks"])
    ranked = hybrid_retrieve(brain, "my canine", top_k=1,
                             embedder=_FakeEmbedder())
    assert ranked[0]["vector_source"] == "fake-test-embedder"
    # No model: the hashed baseline is used and SAYs so.
    ranked = hybrid_retrieve(brain, "my canine", top_k=1,
                             embedder=_NoModelEmbedder())
    assert ranked[0]["vector_source"] == "hashed-baseline"


def test_hybrid_retrieve_empty_without_fts_hits(tmp_path):
    """No FTS hit means no model load at all — the embedder is never
    even asked (a spy embedder would record the call)."""
    brain = _brain_with_notes(tmp_path, ["my dog likes long walks"])

    class _SpyEmbedder(_FakeEmbedder):
        def __init__(self):
            self.calls = 0

        def embed_one(self, text):
            self.calls += 1
            return super().embed_one(text)

    spy = _SpyEmbedder()
    assert hybrid_retrieve(brain, "zzzqqq", top_k=3, embedder=spy) == []
    assert spy.calls == 0


def test_hybrid_retrieve_keeps_assistant_grounding_shape(tmp_path) -> None:
    """Rows still carry source/text, so grounding_from_results and
    the assistant's _ask_llm consume them unchanged."""
    from peter.prompt_safety import grounding_from_results

    brain = _brain_with_notes(tmp_path, ["my dog likes long walks"])
    ranked = hybrid_retrieve(brain, "my canine", top_k=1,
                             embedder=_FakeEmbedder())
    text = grounding_from_results(ranked)
    assert "my dog likes long walks" in text


def test_hybrid_retrieve_discrimination_fake_embedder(tmp_path) -> None:
    """Measured separation with the fake embedder: related pairs
    score 1.0, unrelated 0.0 — the mechanism separates perfectly
    when the vectors do. (Real-model numbers are measured
    separately; see the tracker row.)"""
    brain = _brain_with_notes(tmp_path, [
        "my dog likes long walks",
        "my cat sleeps all day",
        "I bought a new bicycle",
    ])
    embedder = _FakeEmbedder()
    related = hybrid_retrieve(brain, "my canine", top_k=1,
                              embedder=embedder)[0]
    unrelated = [r for r in hybrid_retrieve(
        brain, "my canine", top_k=3, embedder=embedder)
        if r["text"] != "my dog likes long walks"]
    assert related["vector_similarity"] == pytest.approx(1.0)
    assert all(r["vector_similarity"] == pytest.approx(0.0)
               for r in unrelated)


# ---------------------------------------------------------------------------
# item 82 — bare "delete that": resolver unit tests
# ---------------------------------------------------------------------------

def _expense(amount=100.0, note="chai"):
    return {"id": 3, "amount": amount, "note": note}


def _deadline(title="DBMS"):
    return {"id": 2, "title": title, "due": "2026-12-10"}


def _context_with(kind, target, label=""):
    ctx = ConversationContext()
    ctx.add("user", "100 rupay chai kharcha")
    ctx.note_entity(kind, target, label=label)
    return ctx


def test_bare_delete_clear_last_expense() -> None:
    ctx = _context_with("expense", _expense())
    result = resolve_bare_delete("usko hata do", context=ctx)
    assert result is not None
    assert result["action"] == "delete_expense"
    assert result["target"]["id"] == 3
    assert "100" in result["note"] and "chai" in result["note"]


def test_bare_delete_variants() -> None:
    ctx = _context_with("expense", _expense())
    for query in ("wahi wala delete karo", "delete that",
                  "remove it", "isko mita do", "use delete karo"):
        result = resolve_bare_delete(query, context=ctx)
        assert result is not None, query
        assert result["action"] == "delete_expense"


def test_bare_delete_clear_last_deadline() -> None:
    ctx = _context_with("deadline", _deadline())
    result = resolve_bare_delete("usko hata do", context=ctx)
    assert result is not None
    assert result["action"] == "delete_deadline"
    assert result["target"]["title"] == "DBMS"


def test_bare_delete_ambiguous_two_entities_must_clarify() -> None:
    """Two things mentioned in the latest turn: 'that' could be
    either — resolve to None, never guess."""
    ctx = ConversationContext()
    ctx.add("user", "100 rupay chai kharcha and DBMS deadline")
    ctx.note_entity("expense", _expense())
    ctx.note_entity("deadline", _deadline())
    assert resolve_bare_delete("usko hata do", context=ctx) is None
    assert resolve_bare_delete("delete that", context=ctx) is None


def test_bare_delete_no_prior_entity_must_clarify() -> None:
    ctx = ConversationContext()
    assert resolve_bare_delete("usko hata do", context=ctx) is None
    assert resolve_bare_delete("usko hata do",
                               state=RecentState()) is None
    assert resolve_bare_delete("usko hata do") is None


def test_bare_delete_undeletable_kind_must_clarify() -> None:
    """'That' meaning the last contact has no voice-delete path —
    clarify, do not delete the expense instead."""
    ctx = _context_with("contact", {"name": "Mom", "number": "1"})
    assert resolve_bare_delete("usko hata do", context=ctx) is None


def test_bare_delete_stale_entity_must_clarify() -> None:
    """An entity from more than a window ago is not a referent."""
    ctx = ConversationContext()
    ctx.add("user", "100 rupay chai kharcha")
    ctx.note_entity("expense", _expense())
    for i in range(7):
        ctx.add("user", f"filler turn {i}")
    assert resolve_bare_delete("usko hata do", context=ctx) is None


def test_bare_delete_store_fallback_single_kind(store) -> None:
    """No conversation entity, but the store holds exactly one
    deletable kind: resolve to it."""
    store.conn.execute(
        "INSERT INTO expenses(amount, note, date, created_at) "
        "VALUES (250, 'books', '2026-11-30', '2026-11-30 10:00:00')")
    store.conn.commit()
    state = RecentState.from_store(store)
    result = resolve_bare_delete("usko hata do", state=state)
    assert result is not None
    assert result["action"] == "delete_expense"
    assert result["target"]["note"] == "books"


def test_bare_delete_store_fallback_two_kinds_must_clarify(store) -> None:
    """Store holds both an expense and a deadline: recency across
    different tables is not a referent — clarify."""
    store.conn.execute(
        "INSERT INTO expenses(amount, note, date, created_at) "
        "VALUES (250, 'books', '2026-11-30', '2026-11-30 10:00:00')")
    store.conn.execute(
        "INSERT INTO deadlines(title, due, created_at) "
        "VALUES ('DBMS', '2026-12-10', '2026-11-30 10:00:00')")
    store.conn.commit()
    state = RecentState.from_store(store)
    assert resolve_bare_delete("usko hata do", state=state) is None


def test_bare_delete_typed_form_is_not_bare() -> None:
    """An object noun makes it a typed form — resolve() owns it, and
    the bare path stays out of the way."""
    assert is_bare_delete("wahi wala kharcha delete karo") is False
    assert is_bare_delete("usko hata do") is True
    assert is_bare_delete("delete that") is True
    assert is_bare_delete("what is the time") is False
    assert is_bare_delete("usko call karo") is False
    state = RecentState(last_expense=_expense())
    assert resolve("wahi wala kharcha delete karo", state) is not None


def test_conversation_entity_window() -> None:
    ctx = ConversationContext()
    assert ctx.last_mentioned_entities() == []
    ctx.add("user", "first")
    ctx.note_entity("expense", _expense())
    assert len(ctx.last_mentioned_entities()) == 1
    ctx.add("user", "second")
    ctx.note_entity("deadline", _deadline())
    assert len(ctx.last_mentioned_entities()) == 1
    assert ctx.last_mentioned_entities()[0]["kind"] == "deadline"


# ---------------------------------------------------------------------------
# item 82 — assistant entry point (propose + nonce + confirmed delete)
# ---------------------------------------------------------------------------

def _assistant(monkeypatch, tmp_path):
    from peter.assistant import Assistant
    from peter.config import Config

    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant._store = PeterStore(db_path=str(tmp_path / "peter.db"))
    return assistant


def test_assistant_bare_delete_proposes_then_deletes(monkeypatch, tmp_path,
                                                     capsys) -> None:
    """End to end: 'usko hata do' proposes the last expense with a
    nonce; 'yes <nonce>' deletes exactly that expense."""
    assistant = _assistant(monkeypatch, tmp_path)
    store = assistant.store
    store.conn.execute(
        "INSERT INTO expenses(amount, note, date, created_at) "
        "VALUES (100, 'chai', '2026-12-01', '2026-12-01 10:00:00')")
    store.conn.commit()
    assistant.context.add("user", "100 rupay chai kharcha")
    assistant.context.note_entity(
        "expense", {"id": 1, "amount": 100.0, "note": "chai"})

    assistant._handle_inner("usko hata do")
    out = capsys.readouterr().out
    assert "100" in out and "chai" in out  # the confirmation note
    pending = assistant._confirmations.pending
    assert pending is not None
    assert pending.action == "delete_expense"
    # Nothing deleted yet — the proposal only arms it.
    assert store.conn.execute(
        "SELECT COUNT(*) FROM expenses").fetchone()[0] == 1

    assistant._handle_inner(f"yes {pending.nonce}")
    out = capsys.readouterr().out
    assert "Deleted" in out
    assert store.conn.execute(
        "SELECT COUNT(*) FROM expenses").fetchone()[0] == 0


def test_assistant_bare_delete_wrong_nonce_deletes_nothing(monkeypatch,
                                                           tmp_path, capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    store = assistant.store
    store.conn.execute(
        "INSERT INTO expenses(amount, note, date, created_at) "
        "VALUES (100, 'chai', '2026-12-01', '2026-12-01 10:00:00')")
    store.conn.commit()
    assistant.context.add("user", "100 rupay chai kharcha")
    assistant.context.note_entity(
        "expense", {"id": 1, "amount": 100.0, "note": "chai"})
    assistant._handle_inner("usko hata do")
    pending = assistant._confirmations.pending
    assert pending is not None
    wrong = "0000" if pending.nonce != "0000" else "0001"
    assistant._handle_inner(f"yes {wrong}")
    assert store.conn.execute(
        "SELECT COUNT(*) FROM expenses").fetchone()[0] == 1


def test_assistant_bare_delete_ambiguous_clarifies(monkeypatch, tmp_path,
                                                   capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant.context.add("user", "100 rupay chai kharcha")
    assistant.context.note_entity(
        "expense", {"id": 1, "amount": 100.0, "note": "chai"})
    assistant.context.note_entity(
        "deadline", {"id": 1, "title": "DBMS", "due": "2026-12-10"})
    assistant._handle_inner("usko hata do")
    out = capsys.readouterr().out
    assert "Which one do you mean" in out
    assert assistant._confirmations.pending is None


def test_assistant_bare_delete_no_entity_clarifies(monkeypatch, tmp_path,
                                                   capsys) -> None:
    assistant = _assistant(monkeypatch, tmp_path)
    assistant._handle_inner("usko hata do")
    out = capsys.readouterr().out
    assert "Which one do you mean" in out
    assert assistant._confirmations.pending is None


# ---------------------------------------------------------------------------
# items 78/81 — assistant retrieval uses the hybrid path
# ---------------------------------------------------------------------------

class _FakeLLM:
    """On-device LLM stand-in: records the grounding it was given."""

    def __init__(self):
        self.grounding_seen = None

    def available(self):
        return True

    def ask(self, prompt, max_tokens=150, grounding=None, history=None):
        self.grounding_seen = grounding
        return "an answer from the notes"


def test_assistant_ask_llm_uses_hybrid_retrieval(monkeypatch, tmp_path,
                                                 capsys) -> None:
    """_ask_llm grounds on the hybrid top hit (vector re-ranked),
    not the FTS order — and the hit's text reaches the LLM."""
    from peter.assistant import Assistant
    from peter.config import Config
    from peter.tokens import TokenLedger

    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path / "profile"))
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    brain = _brain_with_notes(tmp_path, [
        "my dog likes long walks",
        "my cat sleeps all day",
        "my bike is quite new",
    ])
    assistant._second_brain = brain
    assistant._retrieval_embedder = _FakeEmbedder()
    assistant._token_ledger = TokenLedger(
        db_path=str(tmp_path / "tokens.db"))
    llm = _FakeLLM()
    assistant._llm = llm

    assert assistant._ask_llm("my canine") is True
    assert llm.grounding_seen is not None
    assert "my dog likes long walks" in llm.grounding_seen
    # The LLM call was recorded in the ledger (item 88 hook).
    totals = assistant._token_ledger.monthly_totals()
    assert totals["calls"] == 1
    assert totals["calls_with_unknown_tokens"] == 1

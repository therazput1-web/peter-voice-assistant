"""Performance budgets (Phase 1, F1.28) — generous on purpose.

These are guardrails, not benchmarks: they catch a quadratic
regression in routing/memory/embedding, not a 2x slowdown on a
loaded machine. Budgets are per-call wall time on this VM's class
of hardware; CI runs the same numbers.
"""

import time

from peter.embeddings import embed, hybrid_search
from peter.router import route
from peter.store import PeterStore


def _budget(fn, calls, limit_s):
    started = time.monotonic()
    for _ in range(calls):
        fn()
    elapsed = time.monotonic() - started
    assert elapsed < limit_s, f"{elapsed:.2f}s for {calls} calls (limit {limit_s}s)"
    return elapsed


def test_route_budget() -> None:
    # 200 routed queries in under 1s (measured ~0.01s on this VM).
    queries = ["what is the time", "weather in Delhi", "tell me a joke",
               "who are you", "what is photosynthesis", "hello"] * 34
    _budget(lambda: [route(q) for q in queries], 1, 1.0)


def test_store_memory_budget(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    _budget(lambda: store.add_memory("I like chai", category="preference"),
            100, 2.0)
    _budget(lambda: store.list_memories(limit=100), 20, 1.0)
    store.close()


def test_embedding_budget() -> None:
    notes = [{"path": f"n{i}.md", "title": "train",
              "snippet": "train leaves six morning", "score": float(i)}
             for i in range(50)]
    _budget(lambda: hybrid_search(notes, "when does my train leave"), 20, 2.0)
    _budget(lambda: embed("my train leaves at six in the morning"), 100, 1.0)

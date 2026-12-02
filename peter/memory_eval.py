"""Memory quality evaluation harness (PETER 5.0, Section 10, item 10.13).

Measures, on a FIXED fixture set with a fictional user (Aarav —
no real personal data anywhere in this file):

- **Retrieval accuracy** (item 10.8, semantic memory): precision@3,
  recall@3 and MRR for three retrievers — keyword overlap, the
  hashed-TF baseline (:mod:`peter.embeddings`), and the real vector
  model (:class:`peter.embeddings.VectorMemory` with the on-device
  Qwen embeddings when they load). Split by query kind: paraphrase
  (words overlap the memory) vs synonym (no shared words — only a
  real semantic model can answer these).
- **Staleness**: live memories past their ``expires_at``, and the
  share of memories already superseded.
- **Contradiction rate**: conflicts found per fact checked
  (:mod:`peter.contradictions`).
- **Preference learning** (item 10.10): whether repeated choices
  produce a learned preference, and whether a split vote does not.
- **Time-aware retrieval** (item 10.12): whether time-qualified
  queries return events from the right window and the most recent
  note first.

Run it: ``python3 -m peter.memory_eval [--json] [--out PATH]
[--no-model]``. ``--no-model`` skips the real embedding model
(keyword + hashed baseline only) for a fast run. Every number in
the report was measured by this run — nothing is invented, and a
retriever that could not run is reported as ``"unavailable"``,
never as a zero.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
import tempfile
from collections.abc import Callable

from .contradictions import current_answer, record_fact
from .embeddings import RealEmbedder, VectorMemory, cosine, embed
from .episodic import EpisodicMemory
from .preferences import PreferenceLearner
from .store import PeterStore
from .time_retrieval import time_aware_search_episodes, time_aware_search_memories

# ---------------------------------------------------------------------------
# Fixed fixture (fictional user Aarav; nothing here is real personal data)
# ---------------------------------------------------------------------------

#: (category, text) — the index of each entry is its fixture id.
FIXTURE_MEMORIES: list[tuple[str, str]] = [
    ("general", "Aarav's dog Bruno is a golden retriever"),
    ("general", "Aarav's cat Mimi is a tabby"),
    ("general", "Aarav drives a red hatchback car to college"),
    ("general", "Aarav's favourite food is biryani"),
    ("general", "Aarav plays cricket every Sunday morning"),
    ("general", "Aarav's favourite book is Dune"),
    ("general", "Aarav's guitar is in the living room"),
    ("general", "Aarav takes the metro to Noida every weekday"),
    ("general", "Aarav's sister Anaya studies medicine in Delhi"),
    ("general", "Aarav bought new running shoes last month"),
    ("general", "Aarav's bicycle has a flat tyre"),
    ("general", "Aarav likes to cook pasta on weekends"),
    ("general", "The library closes at 8 pm on Sundays"),
    ("general", "Monsoon rain flooded the main road"),
    ("general", "The college canteen serves thali for lunch"),
    ("general", "Aarav's phone battery drains fast in winter"),
    ("general", "The nearest pharmacy is two streets away"),
    ("general", "Aarav's neighbour owns a parrot that talks"),
]

#: (query, {fixture ids that answer it}, kind)
SEMANTIC_QUERIES: list[tuple[str, set[int], str]] = [
    ("Aarav's dog Bruno", {0}, "paraphrase"),
    ("red hatchback car", {2}, "paraphrase"),
    ("favourite food biryani", {3}, "paraphrase"),
    ("cricket Sunday morning", {4}, "paraphrase"),
    ("guitar living room", {6}, "paraphrase"),
    ("metro to Noida", {7}, "paraphrase"),
    ("canine pet", {0}, "synonym"),
    ("automobile", {2}, "synonym"),
    ("feline companion", {1}, "synonym"),
    ("beloved novel", {5}, "synonym"),
    ("pedal bike repair", {10}, "synonym"),
]

#: Fixed "now" for the time-aware section, so the report is
#: reproducible instead of depending on the day it is run.
EVAL_NOW = _dt.datetime(2026, 12, 2, 12, 0, 0)

#: (occurred_at, what, who, where) — fictional events for Aarav.
FIXTURE_EPISODES: list[tuple[str, str, str, str]] = [
    ("2026-12-01 10:00:00", "met Priya at the library", "Priya", "library"),
    ("2026-11-28 16:00:00", "played cricket with Rohan", "Rohan", "college ground"),
    ("2026-11-20 11:00:00", "visited the museum with Anaya", "Anaya", "museum"),
    ("2026-10-15 14:00:00", "attended a coding workshop", "", "college"),
]

#: (created_at, text) — backdated memories for the recency check.
FIXTURE_DATED_MEMORIES: list[tuple[str, str]] = [
    ("2026-11-28 09:00:00", "note about cricket practice drills"),
    ("2026-11-20 09:00:00", "note about cricket bat grip"),
    ("2026-11-25 09:00:00", "note about football training schedule"),
]


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------

def _tokens(text: str) -> list[str]:
    import re

    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _precision_recall_mrr(ranked_ids: list[int], relevant: set[int],
                         k: int = 3) -> dict:
    """Precision@k, recall@k and reciprocal rank for one query."""
    top = ranked_ids[:k]
    hits = [mid for mid in top if mid in relevant]
    precision = len(hits) / k if k else 0.0
    recall = len(hits) / len(relevant) if relevant else 0.0
    reciprocal = 0.0
    for rank, mid in enumerate(ranked_ids, start=1):
        if mid in relevant:
            reciprocal = 1.0 / rank
            break
    return {"precision@3": round(precision, 4),
            "recall@3": round(recall, 4),
            "mrr": round(reciprocal, 4)}


def _mean(rows: list[dict], key: str) -> float:
    if not rows:
        return 0.0
    return round(sum(r[key] for r in rows) / len(rows), 4)


def keyword_rank(store: PeterStore, query: str) -> list[int]:
    """Baseline: rank live memories by query-token overlap, then id."""
    tokens = _tokens(query)
    scored = []
    for row in store.list_memories(limit=10000):
        text_tokens = set(_tokens(row["text"]))
        overlap = sum(1 for t in tokens if t in text_tokens)
        scored.append((overlap, row["id"]))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [mid for overlap, mid in scored if overlap > 0]


def hashed_rank(store: PeterStore, query: str) -> list[int]:
    """Hashed-TF baseline (:func:`peter.embeddings.embed`)."""
    query_vec = embed(query)
    scored = []
    for row in store.list_memories(limit=10000):
        sim = cosine(query_vec, embed(row["text"]))
        scored.append((sim, row["id"]))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [mid for _, mid in scored]


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

def _section_semantic(store: PeterStore, fixture_ids: list[int],
                      use_model: bool) -> dict:
    """Retrieval accuracy per retriever, overall and by query kind."""
    by_id = {mid: idx for idx, mid in enumerate(fixture_ids)}
    vector = None
    vector_source = "unavailable"
    if use_model:
        embedder = RealEmbedder()
        if embedder.load():
            vector_source = embedder.backend or "real-embedder"
            vector = VectorMemory(store, embedder=embedder)
        else:
            vector_source = "unavailable (no model loaded)"
    results: dict = {"vector_source": vector_source, "retrievers": {}}
    retrievers: dict[str, Callable[[str], list[int]]] = {
        "keyword": lambda q: keyword_rank(store, q),
        "hashed_tf": lambda q: hashed_rank(store, q),
    }
    if vector is not None:
        vm = vector

        def _vector_rank(query: str, _vm: VectorMemory = vm) -> list[int]:
            return [int(r["id"]) for r in _vm.search(query, top_k=10)]

        retrievers["vector"] = _vector_rank
    for name, rank_fn in retrievers.items():
        per_query = []
        for query, relevant_idx, kind in SEMANTIC_QUERIES:
            ranked = [by_id[mid] for mid in rank_fn(query)
                      if mid in by_id]
            relevant = set(relevant_idx)
            metrics = _precision_recall_mrr(ranked, relevant)
            per_query.append({**metrics, "kind": kind, "query": query})
        summary = {
            "n_queries": len(per_query),
            "precision@3": _mean(per_query, "precision@3"),
            "recall@3": _mean(per_query, "recall@3"),
            "mrr": _mean(per_query, "mrr"),
            "paraphrase": {
                "precision@3": _mean(
                    [r for r in per_query if r["kind"] == "paraphrase"],
                    "precision@3"),
                "recall@3": _mean(
                    [r for r in per_query if r["kind"] == "paraphrase"],
                    "recall@3"),
            },
            "synonym": {
                "precision@3": _mean(
                    [r for r in per_query if r["kind"] == "synonym"],
                    "precision@3"),
                "recall@3": _mean(
                    [r for r in per_query if r["kind"] == "synonym"],
                    "recall@3"),
            },
            "per_query": per_query,
        }
        results["retrievers"][name] = summary
    if vector is None:
        results["retrievers"]["vector"] = {
            "status": "unavailable",
            "reason": vector_source,
        }
    return results


def _section_staleness(store: PeterStore) -> dict:
    """Expired-but-live memories, superseded share, age spread."""
    now = EVAL_NOW.strftime("%Y-%m-%d %H:%M:%S")
    live = store.list_memories(limit=10000)
    expired_live = [r for r in live
                    if r.get("expires_at") and r["expires_at"] < now]
    total_rows = store.conn.execute(
        "SELECT COUNT(*) FROM memories").fetchone()[0]
    superseded = total_rows - len(live)
    ages = []
    for row in live:
        try:
            created = _dt.datetime.strptime(row["created_at"],
                                            "%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError):
            continue
        ages.append((EVAL_NOW - created).days)
    ages.sort()
    median_age = ages[len(ages) // 2] if ages else 0
    return {
        "live_memories": len(live),
        "total_memories": int(total_rows),
        "expired_but_live": len(expired_live),
        "expired_but_live_share": round(
            len(expired_live) / len(live), 4) if live else 0.0,
        "superseded": superseded,
        "superseded_share": round(
            superseded / total_rows, 4) if total_rows else 0.0,
        "median_age_days": median_age,
    }


def _section_contradictions(store: PeterStore) -> dict:
    """Contradiction rate on a fixed pair of conflicting facts."""
    first = record_fact(store, "my favourite colour is blue")
    second = record_fact(store, "my favourite colour is green")
    third = record_fact(store, "my favourite food is biryani")
    answer = current_answer(store, "favorite_color")
    facts_checked = 3
    conflicts = 1 if second["conflict"] is not None else 0
    return {
        "facts_checked": facts_checked,
        "conflicts_found": conflicts,
        "contradiction_rate": round(conflicts / facts_checked, 4),
        "first_fact_conflict": first["conflict"] is not None,
        "second_fact_conflict": second["conflict"] is not None,
        "unrelated_fact_conflict": third["conflict"] is not None,
        "current_answer": (answer or {}).get("value"),
        "current_answer_flags_conflict": bool(
            answer and answer.get("has_conflict")),
        "previous_values_kept": (answer or {}).get("previous_values", []),
    }


def _section_preferences(store: PeterStore) -> dict:
    """Does repeated choice produce a preference (and a split not)?"""
    learner = PreferenceLearner(store)
    for _ in range(4):
        learner.record_choice("morning drink", "tea",
                              ["tea", "coffee"])
    learner.record_choice("morning drink", "coffee", ["tea", "coffee"])
    learner.record_choice("evening snack", "samosa", ["samosa", "biscuits"])
    learner.record_choice("evening snack", "biscuits", ["samosa", "biscuits"])
    drink = learner.get_preference("morning drink")
    snack = learner.get_preference("evening snack")
    return {
        "repeated_choice_learned": drink is not None,
        "learned_option": (drink or {}).get("option"),
        "learned_share": (drink or {}).get("share"),
        "learned_confidence": (drink or {}).get("confidence"),
        "split_vote_learned": snack is not None,
    }


def _section_time_aware(store: PeterStore,
                        episodic: EpisodicMemory) -> dict:
    """Time-qualified queries return the right window, newest first."""
    yesterday = time_aware_search_episodes(
        episodic, "what did I do yesterday?", top_k=5, now=EVAL_NOW)
    last_week = time_aware_search_episodes(
        episodic, "what did I do last week?", top_k=10, now=EVAL_NOW)
    recent_cricket = time_aware_search_memories(
        store, "my most recent note about cricket", top_k=5, now=EVAL_NOW)
    yesterday_whats = {r["what"] for r in yesterday}
    last_week_whats = {r["what"] for r in last_week}
    return {
        "yesterday_correct": yesterday_whats == {"met Priya at the library"},
        "yesterday_returned": sorted(yesterday_whats),
        "last_week_correct": last_week_whats == {
            "met Priya at the library", "played cricket with Rohan"},
        "last_week_returned": sorted(last_week_whats),
        "most_recent_cricket_first": (
            bool(recent_cricket)
            and "practice drills" in recent_cricket[0]["text"]),
        "most_recent_cricket_top": (
            recent_cricket[0]["text"] if recent_cricket else None),
    }


def _section_episodic(episodic: EpisodicMemory) -> dict:
    """Episodic store basics: count, person filter, day summary."""
    priya = episodic.by_person("Priya")
    summary = episodic.summarize_day("2026-12-01")
    return {
        "episodes_stored": episodic.count(),
        "by_person_priya": len(priya),
        "by_person_correct": len(priya) == 1 and
        priya[0]["what"] == "met Priya at the library",
        "day_summary_nonempty": bool(summary),
        "day_summary": summary,
    }


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def _build_fixture_store(db_path: str) -> tuple[PeterStore, list[int],
                                                EpisodicMemory]:
    """Fresh temp store with the fixed fixture loaded into it."""
    store = PeterStore(db_path=db_path)
    fixture_ids = []
    # Fixture memories are backdated (1–18 Nov 2026) via direct
    # insert so their created_at is fixed, not "today": the
    # time-aware section needs known dates, and a fixture memory
    # created "today" would otherwise outrank the backdated
    # cricket notes and break the recency check.
    for idx, (category, text) in enumerate(FIXTURE_MEMORIES):
        created_at = f"2026-11-{1 + idx:02d} 09:00:00"
        cur = store.conn.execute(
            "INSERT INTO memories(category, text, source, confidence,"
            " created_at, data) VALUES (?, ?, ?, ?, ?, ?)",
            (category, text, "user", 1.0, created_at, "{}"))
        fixture_ids.append(int(cur.lastrowid))
    store.conn.commit()
    # Staleness fixture: two memories already past their expiry are
    # still live (the store never expires them on its own), plus one
    # superseded pair. All backdated like the fixture above.
    def _insert(text: str, created_at: str,
                expires_at: str | None = None) -> int:
        cur = store.conn.execute(
            "INSERT INTO memories(category, text, source, confidence,"
            " created_at, expires_at, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("general", text, "user", 1.0, created_at, expires_at, "{}"))
        return int(cur.lastrowid)

    _insert("Aarav's old bus pass number is 4417", "2026-10-01 09:00:00",
            "2026-01-01 00:00:00")
    _insert("Aarav's temporary locker code is 9021", "2026-10-02 09:00:00",
            "2026-06-01 00:00:00")
    old_id = _insert("Aarav's favourite sport is football",
                     "2026-11-10 09:00:00")
    new_id = _insert("Aarav's favourite sport is cricket",
                     "2026-11-12 09:00:00")
    store.supersede_memory(old_id, new_id)
    store.conn.commit()
    # Backdated memories for the recency check (inserted directly so
    # created_at is the fixture date, not today).
    for created_at, text in FIXTURE_DATED_MEMORIES:
        store.conn.execute(
            "INSERT INTO memories(category, text, source, confidence,"
            " created_at, data) VALUES (?, ?, ?, ?, ?, ?)",
            ("general", text, "user", 1.0, created_at, "{}"))
    store.conn.commit()
    episodic = EpisodicMemory(store)
    for occurred_at, what, who, where in FIXTURE_EPISODES:
        episodic.record(what, occurred_at, who=who, where=where)
    return store, fixture_ids, episodic


def run_evaluation(use_model: bool = True) -> dict:
    """Run every section on a fresh temp store; returns the report."""
    tmp = tempfile.mkdtemp(prefix="peter-memory-eval-")
    db_path = os.path.join(tmp, "peter.db")
    store, fixture_ids, episodic = _build_fixture_store(db_path)
    try:
        report = {
            "fixture": "fictional user Aarav; "
                       f"{len(FIXTURE_MEMORIES)} memories, "
                       f"{len(SEMANTIC_QUERIES)} semantic queries, "
                       f"{len(FIXTURE_EPISODES)} episodes",
            "evaluated_at": EVAL_NOW.strftime("%Y-%m-%d %H:%M:%S"),
            "semantic_retrieval": _section_semantic(
                store, fixture_ids, use_model),
            "staleness": _section_staleness(store),
            "contradictions": _section_contradictions(store),
            "preferences": _section_preferences(store),
            "time_aware": _section_time_aware(store, episodic),
            "episodic": _section_episodic(episodic),
        }
    finally:
        store.close()
    return report


def _print_report(report: dict) -> None:
    sem = report["semantic_retrieval"]
    print("Memory quality evaluation — fictional fixture (Aarav)")
    print(f"Vector source: {sem['vector_source']}")
    for name, summary in sem["retrievers"].items():
        if summary.get("status") == "unavailable":
            print(f"  {name}: UNAVAILABLE ({summary.get('reason')})")
            continue
        print(f"  {name}: P@3={summary['precision@3']} "
              f"R@3={summary['recall@3']} MRR={summary['mrr']} "
              f"(paraphrase P@3={summary['paraphrase']['precision@3']}, "
              f"synonym P@3={summary['synonym']['precision@3']})")
    stale = report["staleness"]
    print(f"Staleness: {stale['expired_but_live']}/"
          f"{stale['live_memories']} live memories past expiry "
          f"({stale['expired_but_live_share']}); "
          f"superseded share {stale['superseded_share']}")
    contra = report["contradictions"]
    print(f"Contradictions: {contra['conflicts_found']}/"
          f"{contra['facts_checked']} facts conflicted "
          f"(rate {contra['contradiction_rate']}); current answer "
          f"'{contra['current_answer']}' flags conflict: "
          f"{contra['current_answer_flags_conflict']}")
    pref = report["preferences"]
    print(f"Preferences: repeated choice learned: "
          f"{pref['repeated_choice_learned']} "
          f"({pref['learned_option']}, share {pref['learned_share']}, "
          f"confidence {pref['learned_confidence']}); split vote "
          f"learned: {pref['split_vote_learned']}")
    time_aware = report["time_aware"]
    print(f"Time-aware: yesterday correct: "
          f"{time_aware['yesterday_correct']}; last week correct: "
          f"{time_aware['last_week_correct']}; most recent cricket "
          f"first: {time_aware['most_recent_cricket_first']}")
    episodic = report["episodic"]
    print(f"Episodic: {episodic['episodes_stored']} stored; "
          f"by-person correct: {episodic['by_person_correct']}")


def main(argv: list[str] | None = None) -> int:
    """CLI: ``python3 -m peter.memory_eval [--json] [--out PATH]``."""
    parser = argparse.ArgumentParser(
        description="Evaluate Peter's memory quality on a fixed "
                    "fictional fixture.")
    parser.add_argument("--json", action="store_true",
                        help="print the full report as JSON")
    parser.add_argument("--out", default=None,
                        help="write the JSON report to this path")
    parser.add_argument("--no-model", action="store_true",
                        help="skip the real embedding model (fast run)")
    args = parser.parse_args(argv)
    report = run_evaluation(use_model=not args.no_model)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        _print_report(report)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
        print(f"Report written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

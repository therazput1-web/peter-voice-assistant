"""Phase 7 store thread-safety test.

The dashboard serves requests on handler threads and the scheduler
runs on its own thread, so the store must work from any thread —
a single sqlite3 connection refuses cross-thread use.
"""

import sqlite3
import threading

from peter.store import PeterStore


def test_store_usable_from_another_thread(tmp_path) -> None:
    store = PeterStore(str(tmp_path / "peter.db"))
    store.add_memory("Alex likes tea", category="preferences")
    errors = []

    def worker():
        try:
            store.add_memory("Alex likes coffee", category="preferences")
            assert len(store.list_memories()) == 2
            assert store.delete_memory(1) is True
        except (AssertionError, OSError, sqlite3.Error) as exc:
            errors.append(exc)

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert errors == []
    assert [m["text"] for m in store.list_memories()] == ["Alex likes coffee"]
    store.close()

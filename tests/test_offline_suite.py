"""Offline tests (Phase 1, F1.27) — the core must work with no network.

These tests block socket creation entirely and then exercise the
paths that must not need it: routing, the guard, the store, PIN,
injection defence, grounding, and a full text-mode assistant turn.
A regression here means a feature silently grew a network dependency.
"""

import socket

import pytest

from peter.assistant import Assistant
from peter.config import Config
from peter.grounding import is_personal_question
from peter.injection import contains_instruction
from peter.router import route
from peter.store import PeterStore


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Block every socket — nothing in these tests may touch the net."""

    def _blocked(*args, **kwargs):
        raise OSError("network disabled for offline tests")

    monkeypatch.setattr(socket, "socket", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)


def test_routing_guard_store_pin_offline(tmp_path, monkeypatch) -> None:
    assert route("what is the time").tool.name == "time"
    assert is_personal_question("What is my phone number?")
    assert not contains_instruction("please call me back")
    store = PeterStore(str(tmp_path / "peter.db"))
    store.add_memory("I like chai", category="preference")
    assert store.list_memories()[0]["text"] == "I like chai"
    from peter.pin import hash_pin, verify_pin

    hashed = hash_pin("1234")
    assert verify_pin("1234", hashed)
    assert not verify_pin("0000", hashed)
    store.close()


def test_assistant_turn_offline(tmp_path, monkeypatch, capsys) -> None:
    """A text-mode turn answers locally with the network blocked."""
    monkeypatch.setenv("PETER_DB_PATH", str(tmp_path / "peter.db"))
    assistant = Assistant(Config.load(None), project_root=str(tmp_path),
                          text_mode=True)
    assistant.handle("what is the time")
    out = capsys.readouterr().out
    assert "Peter:" in out

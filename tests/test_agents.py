"""Multi-agent structure (Phase 2, A2.7 / A2.11, AD.1)."""

import pytest

from peter.agents import (
    COORDINATORS,
    build_agent,
    list_agents,
)


def test_ten_agents_exist() -> None:
    names = list_agents()
    assert len(names) == 10
    for expected in ("personal", "research", "coding", "security",
                     "browser", "files", "productivity", "android",
                     "system", "planning"):
        assert expected in names


def test_five_coordinators_are_subset() -> None:
    assert set(COORDINATORS) <= set(list_agents())
    assert len(COORDINATORS) == 5


def test_unknown_agent_rejected() -> None:
    with pytest.raises(ValueError):
        build_agent("nope")


def test_agent_tool_subsets_are_disjoint_where_expected() -> None:
    research = build_agent("research")
    coding = build_agent("coding")
    assert research.can_use("wiki") is True
    assert research.can_use("call") is False
    assert coding.can_use("call") is False
    assert coding.can_use("open_file") is True


def test_agent_routes_within_its_subset() -> None:
    research = build_agent("research")
    result = research.route("what is photosynthesis")
    assert result.tool is not None
    assert result.tool.name == "wiki"
    # A research agent must never route to a tool outside its subset,
    # even when the query names one.
    assert research.route("call mom").tool is None


def test_memory_category_enforcement(tmp_path) -> None:
    from peter.store import PeterStore

    store = PeterStore(str(tmp_path / "peter.db"))
    research = build_agent("research", store=store)
    # research may write "documents" but not "preferences".
    mid = research.memory.remember("DBMS notes", category="documents")
    assert mid > 0
    with pytest.raises(PermissionError):
        research.memory.remember("likes blue", category="preferences")
    with pytest.raises(PermissionError):
        research.memory.read("preferences")
    assert research.memory.read("documents")[0]["text"] == "DBMS notes"
    store.close()


def test_memory_handoff_is_explicit_and_audited(tmp_path) -> None:
    from peter.store import PeterStore

    store = PeterStore(str(tmp_path / "peter.db"))
    research = build_agent("research", store=store)
    mid = research.memory.remember("DBMS notes", category="documents")
    new_id = research.memory.handoff(mid, "projects", "planning")
    assert new_id != mid
    planning = build_agent("planning", store=store)
    texts = [m["text"] for m in planning.memory.read("projects")]
    assert "DBMS notes" in texts
    audit = store.audit_list()
    assert any(a["action"] == "memory.handoff" for a in audit)
    store.close()


def test_agent_memory_without_store_reads_empty() -> None:
    research = build_agent("research", store=None)
    assert research.memory.read("documents") == []
    with pytest.raises(RuntimeError):
        research.memory.remember("x", category="documents")


def test_every_agent_spec_names_registered_tools() -> None:
    for name in list_agents():
        agent = build_agent(name)  # raises on unregistered tools
        assert agent.spec.tools
        assert agent.spec.purpose

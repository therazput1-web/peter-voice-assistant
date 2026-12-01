"""Phase 7 custom agents + multi-agent collaboration tests (3H.59).

Definitions are validated at creation (unknown tools, built-in name
clash, unknown categories all refused); a custom agent routes only
within its tool subset; collaborate() chains built-in agents over
the same registry.
"""

import pytest

from peter.agents import build_agent, collaborate, list_agents
from peter.custom_agents import (
    build_custom_agent,
    create_definition,
    delete_definition,
    get_definition,
    list_all_agent_names,
    list_definitions,
    validate_definition,
)


@pytest.fixture()
def agents_file(tmp_path, monkeypatch):
    path = tmp_path / "custom-agents.json"
    monkeypatch.setenv("PETER_CUSTOM_AGENTS_FILE", str(path))
    return path


def _definition(**overrides):
    data = {
        "name": "study-buddy",
        "purpose": "Help Alex study: time, reminders, notes.",
        "tools": ["time", "remember", "recall"],
        "read_categories": ["general", "tasks"],
        "write_categories": ["general"],
    }
    data.update(overrides)
    return data


def test_validate_rejects_unknown_tool_builtin_clash_bad_category() -> None:
    assert "unknown tools" in " ".join(
        validate_definition(_definition(tools=["time", "nope"])))
    assert any("built-in" in e for e in
               validate_definition(_definition(name="research")))
    assert any("categories" in e for e in
               validate_definition(_definition(read_categories=["nope"])))
    assert any("name" in e for e in
               validate_definition(_definition(name="Bad Name")))
    assert validate_definition(_definition()) == []


def test_create_list_delete_roundtrip(agents_file) -> None:
    stored = create_definition(_definition())
    assert stored["name"] == "study-buddy"
    assert get_definition("study-buddy")["purpose"].startswith("Help Alex")
    assert [d["name"] for d in list_definitions()] == ["study-buddy"]
    assert "study-buddy" in list_all_agent_names()
    assert "research" in list_all_agent_names()
    with pytest.raises(ValueError):
        create_definition(_definition())
    assert delete_definition("study-buddy") is True
    assert delete_definition("study-buddy") is False
    assert list_definitions() == []


def test_custom_agent_routes_within_its_subset(agents_file) -> None:
    create_definition(_definition())
    agent = build_custom_agent("study-buddy")
    assert agent.can_use("time") is True
    assert agent.can_use("call") is False
    assert agent.route("what is the time").tool.name == "time"
    assert agent.route("call mom").tool is None
    with pytest.raises(ValueError):
        build_custom_agent("missing-agent")


def test_custom_agent_memory_categories_enforced(agents_file, tmp_path) -> None:
    from peter.store import PeterStore

    create_definition(_definition())
    store = PeterStore(str(tmp_path / "peter.db"))
    agent = build_custom_agent("study-buddy", store=store)
    assert agent.memory.remember("Alex likes tea", category="general") > 0
    with pytest.raises(PermissionError):
        agent.memory.remember("x", category="preferences")


def test_builtin_agents_unchanged(agents_file) -> None:
    assert len(list_agents()) == 10
    assert build_agent("research").can_use("wiki") is True


class _FakeCtx:
    def __init__(self):
        self.said = []
        self.config = None
        self.project_root = "/tmp"
        self.store = None
        self.lang = "en"

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key


def test_collaborate_chains_two_agents(tmp_path) -> None:
    from peter.store import PeterStore

    store = PeterStore(str(tmp_path / "peter.db"))
    ctx = _FakeCtx()
    result = collaborate("what is the time", ["personal", "research"],
                         store=store, ctx=ctx)
    assert [t["agent"] for t in result["turns"]] == ["personal", "research"]
    assert result["turns"][0]["status"] == "done"
    assert result["turns"][0]["reply"]  # the time answer
    # The second agent ran too (confined to its own subset — it may
    # legitimately have no tool for this query); the chain records it
    # instead of failing.
    assert result["turns"][1]["status"] in (
        "done", "no_tool", "needs_clarification", "failed")


def test_collaborate_rejects_unknown_and_empty() -> None:
    with pytest.raises(ValueError):
        collaborate("hi", ["nope"])
    with pytest.raises(ValueError):
        collaborate("hi", [])

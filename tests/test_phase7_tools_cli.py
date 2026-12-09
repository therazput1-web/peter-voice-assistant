"""Phase 7 tool registration + CLI smoke tests.

The six new tools register, the registry grows 70 -> 76, and the
`main.py` Phase 7 subcommands dispatch (plugin / workflow /
agent-custom / model / analytics / collaborate).
"""

from peter.tools import all_tools, get_tool


class _Ctx:
    def __init__(self):
        self.said = []
        self.config = None
        self.project_root = "/tmp"
        self.store = None

    def say(self, text):
        self.said.append(str(text))

    def t(self, key, **kwargs):
        return key


def test_new_tools_registered() -> None:
    names = {t.name for t in all_tools()}
    for expected in ("plugins", "plugin_manage", "custom_agents",
                     "model_selector", "workflow", "analytics"):
        assert expected in names, f"missing tool {expected}"
    assert len(all_tools()) == 79
    # Plugin management is write (confirm-gated); listing is read.
    assert get_tool("plugins").read_only is True
    assert get_tool("plugin_manage").read_only is False
    assert get_tool("analytics").read_only is True


def test_plugins_tool_lists_empty_state(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_PLUGINS_STATE_FILE",
                       str(tmp_path / "state.json"))
    ctx = _Ctx()
    get_tool("plugins").handler(ctx, "list plugins")
    assert ctx.said and "No plugins installed" in ctx.said[0]


def test_custom_agents_tool_lists_empty_state(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_CUSTOM_AGENTS_FILE",
                       str(tmp_path / "agents.json"))
    ctx = _Ctx()
    get_tool("custom_agents").handler(ctx, "list my agents")
    assert ctx.said and "No custom agents" in ctx.said[0]


def test_workflow_tool_lists_empty_state(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path / "workflows"))
    ctx = _Ctx()
    get_tool("workflow").handler(ctx, "list workflows")
    assert ctx.said and "No workflows" in ctx.said[0]


def test_analytics_tool_reports_empty_trace(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_TRACE_FILE", str(tmp_path / "traces.jsonl"))
    ctx = _Ctx()
    get_tool("analytics").handler(ctx, "performance analytics")
    assert ctx.said and "Turns recorded: 0" in ctx.said[0]


def test_model_selector_tool_lists_models(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PETER_MODEL_SELECTION_FILE",
                       str(tmp_path / "selection.json"))
    monkeypatch.setenv("PETER_MODELS_DIR", str(tmp_path / "models"))
    ctx = _Ctx()
    get_tool("model_selector").handler(ctx, "list models")
    assert ctx.said and "Selected: local" in ctx.said[0]
    assert "No local model downloaded" in ctx.said[0]


def test_main_analytics_command(capsys) -> None:
    import main as _main

    assert _main.main(["analytics"]) == 0
    assert "Turns recorded" in capsys.readouterr().out


def test_main_workflow_list_empty(tmp_path, monkeypatch, capsys) -> None:
    import main as _main

    monkeypatch.setenv("PETER_WORKFLOWS_DIR", str(tmp_path / "workflows"))
    assert _main.main(["workflow", "list"]) == 0
    assert "No workflows" in capsys.readouterr().out


def test_main_model_list(tmp_path, monkeypatch, capsys) -> None:
    import main as _main

    monkeypatch.setenv("PETER_MODEL_SELECTION_FILE",
                       str(tmp_path / "selection.json"))
    monkeypatch.setenv("PETER_MODELS_DIR", str(tmp_path / "models"))
    assert _main.main(["model", "list"]) == 0
    assert "Selected: local" in capsys.readouterr().out


def test_main_collaborate_rejects_unknown_agent(capsys) -> None:
    import main as _main

    assert _main.main(["collaborate", "what is the time", "nope"]) == 1
    assert "unknown agents" in capsys.readouterr().out

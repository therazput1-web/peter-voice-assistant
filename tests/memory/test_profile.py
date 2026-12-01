"""Tests for v3.8.1 (Phase 0): per-user local profiles + example fallback.

The repo is public, so personal data lives only in the user's own
local profile (``~/.peter/profile/``, ``PETER_PROFILE_DIR`` override)
and never in the repo. The shipped ``knowledge.example.json`` /
``config.example.json`` hold placeholders only.

The sample user in every test here is the fictional "Alex" (D6) —
never a real person.

Run:  python -m pytest tests/test_profile.py -q
No microphone, speaker or internet is needed.
"""

import json
import os

import pytest

from peter.assistant import Assistant
from peter.config import Config
from peter.knowledge import (
    PROFILE_ENV_VAR,
    load_knowledge,
    load_private_info,
    profile_dir,
)

PROJECT_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")

#: Fictional sample user (D6). All values are invented.
ALEX_KNOWLEDGE = {
    "career_goal": "Build a successful career in robotics",
    "college": "Example University",
    "course": "BSc Computer Science",
    "gemini_ambassador_gid": "00000",
    "github_daily_repo": "alex/example-repo",
    "hometown": "Example Town",
    "interests": ["Robotics", "music"],
    "name": "Alex Sharma",
    "section": "Section-B",
    "semester": "II Sem",
    "telegram_bot": "@alex_bot",
    "training": {
        "dates": "1 Feb 2027 - 28 Feb 2027",
        "name": "Example robotics training",
        "time": "6:00-7:00 PM daily",
    },
    "youtube_channel": {"handle": "@alex-plays", "name": "alex-plays"},
}

ALEX_CONFIG = {
    "assistant_name": "Peter",
    "default_city": "Example City",
    "language": "en-IN",
    "user_name": "Alex",
    "voice_rate": 175,
}

ALEX_PRIVATE = {
    "phone": "9000000001",
    "date_of_birth": "2 February 2001",
    "emails": ["alex@example.com"],
}


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def _repo_with_example(tmp_path):
    """A fake repo root holding only the real shipped example files."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("knowledge.example.json", "config.example.json"):
        src = os.path.join(PROJECT_ROOT, name)
        with open(src, encoding="utf-8") as f:
            (repo / name).write_text(f.read(), encoding="utf-8")
    return repo


def _profile_with(tmp_path, knowledge=None, config=None, private=None):
    """A fake per-user profile dir (outside the repo)."""
    profile = tmp_path / "profile"
    profile.mkdir(exist_ok=True)
    if knowledge is not None:
        _write_json(str(profile / "knowledge.json"), knowledge)
    if config is not None:
        _write_json(str(profile / "config.json"), config)
    if private is not None:
        _write_json(str(profile / "my_info_private.json"), private)
    return profile


# ------------------------------------------------------------- loader order


def test_loader_prefers_local_profile_over_example(tmp_path, monkeypatch) -> None:
    repo = _repo_with_example(tmp_path)
    profile = _profile_with(tmp_path, knowledge=ALEX_KNOWLEDGE)
    monkeypatch.setenv(PROFILE_ENV_VAR, str(profile))
    knowledge = load_knowledge(str(repo))
    assert knowledge["name"] == "Alex Sharma"
    assert knowledge["college"] == "Example University"


def test_loader_falls_back_to_example_when_local_absent(tmp_path, monkeypatch) -> None:
    repo = _repo_with_example(tmp_path)
    empty_profile = tmp_path / "empty-profile"
    empty_profile.mkdir()
    monkeypatch.setenv(PROFILE_ENV_VAR, str(empty_profile))
    knowledge = load_knowledge(str(repo))
    assert knowledge["name"] == "Your Name"
    assert knowledge["college"] == "Your College"


def test_loader_prefers_repo_local_file_over_example(tmp_path, monkeypatch) -> None:
    repo = _repo_with_example(tmp_path)
    _write_json(str(repo / "knowledge.json"), ALEX_KNOWLEDGE)
    empty_profile = tmp_path / "empty-profile"
    empty_profile.mkdir()
    monkeypatch.setenv(PROFILE_ENV_VAR, str(empty_profile))
    knowledge = load_knowledge(str(repo))
    assert knowledge["name"] == "Alex Sharma"


def test_loader_returns_empty_when_nothing_present(tmp_path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    empty_profile = tmp_path / "empty-profile"
    empty_profile.mkdir()
    monkeypatch.setenv(PROFILE_ENV_VAR, str(empty_profile))
    assert load_knowledge(str(repo)) == {}


def test_loader_skips_unreadable_profile_file(tmp_path, monkeypatch) -> None:
    repo = _repo_with_example(tmp_path)
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "knowledge.json").write_text("{not valid json", encoding="utf-8")
    monkeypatch.setenv(PROFILE_ENV_VAR, str(profile))
    knowledge = load_knowledge(str(repo))
    assert knowledge["name"] == "Your Name"


def test_private_info_prefers_profile_over_repo(tmp_path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _write_json(str(repo / "my_info_private.json"), {"phone": "9111111111"})
    profile = _profile_with(tmp_path, private=ALEX_PRIVATE)
    monkeypatch.setenv(PROFILE_ENV_VAR, str(profile))
    assert load_private_info(str(repo))["phone"] == "9000000001"


def test_profile_dir_honours_env_override(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(PROFILE_ENV_VAR, str(tmp_path / "custom"))
    assert profile_dir() == str(tmp_path / "custom")


def test_profile_dir_default_is_outside_repo(monkeypatch) -> None:
    monkeypatch.delenv(PROFILE_ENV_VAR, raising=False)
    assert profile_dir().endswith(os.path.join(".peter", "profile"))
    assert PROJECT_ROOT not in profile_dir()


# ------------------------------------------------------------- config order


def test_config_resolver_prefers_profile_over_repo_and_example(
    tmp_path, monkeypatch
) -> None:
    repo = _repo_with_example(tmp_path)
    _write_json(str(repo / "config.json"), {"user_name": "RepoUser"})
    profile = _profile_with(tmp_path, config=ALEX_CONFIG)
    monkeypatch.setenv(PROFILE_ENV_VAR, str(profile))
    resolved = Config.resolve_config_path(None, str(repo))
    assert resolved == os.path.join(str(profile), "config.json")
    assert Config.load(None, project_root=str(repo)).user_name == "Alex"


def test_config_resolver_falls_back_to_example(tmp_path, monkeypatch) -> None:
    repo = _repo_with_example(tmp_path)
    empty_profile = tmp_path / "empty-profile"
    empty_profile.mkdir()
    monkeypatch.setenv(PROFILE_ENV_VAR, str(empty_profile))
    resolved = Config.resolve_config_path(None, str(repo))
    assert resolved == os.path.join(str(repo), "config.example.json")
    assert Config.load(None, project_root=str(repo)).user_name == "Your Name"


def test_config_resolver_prefers_repo_file_over_example(tmp_path, monkeypatch) -> None:
    repo = _repo_with_example(tmp_path)
    _write_json(str(repo / "config.json"), {"user_name": "RepoUser"})
    empty_profile = tmp_path / "empty-profile"
    empty_profile.mkdir()
    monkeypatch.setenv(PROFILE_ENV_VAR, str(empty_profile))
    assert Config.load(None, project_root=str(repo)).user_name == "RepoUser"


def test_config_resolver_explicit_path_wins(tmp_path, monkeypatch) -> None:
    repo = _repo_with_example(tmp_path)
    profile = _profile_with(tmp_path, config=ALEX_CONFIG)
    monkeypatch.setenv(PROFILE_ENV_VAR, str(profile))
    explicit = tmp_path / "explicit.json"
    _write_json(str(explicit), {"user_name": "Explicit"})
    resolved = Config.resolve_config_path(str(explicit), str(repo))
    assert resolved == str(explicit)
    assert Config.load(str(explicit)).user_name == "Explicit"


def test_config_resolver_returns_none_when_nothing_present(tmp_path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    empty_profile = tmp_path / "empty-profile"
    empty_profile.mkdir()
    monkeypatch.setenv(PROFILE_ENV_VAR, str(empty_profile))
    assert Config.resolve_config_path(None, str(repo)) is None
    # No file anywhere: plain built-in defaults, whatever they are.
    assert Config.load(None, project_root=str(repo)).user_name == Config().user_name


# ------------------------------------------------------------- examples


def _example_knowledge():
    with open(
        os.path.join(PROJECT_ROOT, "knowledge.example.json"), encoding="utf-8"
    ) as f:
        return json.load(f)


def _example_config():
    with open(
        os.path.join(PROJECT_ROOT, "config.example.json"), encoding="utf-8"
    ) as f:
        return json.load(f)


def test_example_files_hold_placeholders_only() -> None:
    knowledge = _example_knowledge()
    assert knowledge["name"] == "Your Name"
    assert knowledge["college"] == "Your College"
    assert knowledge["course"] == "Your Course"
    assert knowledge["hometown"] == "Your Hometown"
    assert knowledge["semester"] == "Your Semester"
    assert knowledge["section"] == "Your Section"
    assert knowledge["career_goal"].startswith("Build a successful career")
    assert knowledge["interests"] == ["Your Interests"]
    config = _example_config()
    assert config["user_name"] == "Your Name"
    assert config["default_city"] == "Your City"
    assert config["assistant_name"] == "Peter"


def _profile_values():
    """All string values from the real local profile on this machine.

    The forbidden list is derived from the profile itself, so no real
    personal value is ever written into this test file.
    """
    values = []
    for filename in ("knowledge.json", "config.json"):
        path = os.path.join(profile_dir(), filename)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        def collect(value):
            if isinstance(value, str):
                values.append(value)
            elif isinstance(value, dict):
                for item in value.values():
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)

        collect(data)
    # Generic shared settings, not personal values: the example
    # legitimately uses the same language and assistant name.
    generic = {"en-IN", "Peter"}
    return [v for v in values if len(v) >= 3 and v not in generic]


def test_example_files_contain_no_local_profile_values(monkeypatch) -> None:
    monkeypatch.delenv(PROFILE_ENV_VAR, raising=False)
    forbidden = _profile_values()
    if not forbidden:
        pytest.skip("no local profile on this machine to check against")
    knowledge_text = open(
        os.path.join(PROJECT_ROOT, "knowledge.example.json"), encoding="utf-8"
    ).read()
    config_text = open(
        os.path.join(PROJECT_ROOT, "config.example.json"), encoding="utf-8"
    ).read()
    for value in forbidden:
        assert value not in knowledge_text, f"profile value in example: {value!r}"
        assert value not in config_text, f"profile value in example: {value!r}"


def test_shipped_profile_files_are_placeholders_only() -> None:
    """The knowledge.json / config.json in the working copy (what the
    push ships) must be the placeholder template, not personal data.

    Both files are local-only by design (gitignored): a fresh clone
    has neither, so there is nothing to check — skip instead of
    failing on an absent file. Never create fake profile files here.
    """
    for filename in ("knowledge.json", "config.json"):
        if not os.path.exists(os.path.join(PROJECT_ROOT, filename)):
            pytest.skip(
                f"{filename} is local-only (gitignored) and absent in "
                "a fresh clone — nothing shipped to check"
            )
        with open(os.path.join(PROJECT_ROOT, filename), encoding="utf-8") as f:
            shipped = f.read()
        with open(
            os.path.join(PROJECT_ROOT, filename.replace(".json", ".example.json")),
            encoding="utf-8",
        ) as f:
            example = f.read()
        assert shipped == example, f"{filename} differs from its example template"


def test_profile_files_are_gitignored() -> None:
    with open(os.path.join(PROJECT_ROOT, ".gitignore"), encoding="utf-8") as f:
        text = f.read()
    assert "knowledge.json" in text
    assert "config.json" in text


# ------------------------------------------------------------- end to end


def test_assistant_answers_from_local_profile(tmp_path, monkeypatch, capsys) -> None:
    repo = _repo_with_example(tmp_path)
    profile = _profile_with(tmp_path, knowledge=ALEX_KNOWLEDGE)
    monkeypatch.setenv(PROFILE_ENV_VAR, str(profile))
    assistant = Assistant(
        Config(user_name="Alex"), project_root=str(repo), text_mode=True
    )
    assistant.handle("mera naam kya hai")
    out = capsys.readouterr().out
    assert "Alex Sharma" in out


def test_assistant_falls_back_to_example_without_profile(
    tmp_path, monkeypatch, capsys
) -> None:
    repo = _repo_with_example(tmp_path)
    empty_profile = tmp_path / "empty-profile"
    empty_profile.mkdir()
    monkeypatch.setenv(PROFILE_ENV_VAR, str(empty_profile))
    assistant = Assistant(
        Config(user_name="Your Name"), project_root=str(repo), text_mode=True
    )
    assistant.handle("mera naam kya hai")
    out = capsys.readouterr().out
    assert "Your Name" in out

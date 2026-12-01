"""Integration tests for the v3.2.0 laptop features.

Run:  python -m pytest tests/test_v32.py -q
No microphone, speaker or internet needed (news/weather are mocked).
"""

import json


import main as main_module
from peter import skills
from peter.assistant import Assistant
from peter.config import Config
from peter.speech import Speaker


class _Ctx:
    """Minimal handler context (say/t/lang/project_root/config)."""

    lang = "en"

    def __init__(self, project_root="."):
        self.project_root = project_root
        self.config = Config.load(None)
        self.said = []
        self.offline = False
        self.gemini_enabled = False

    def t(self, key, **kwargs):
        from peter.strings import get

        return get(key, "en", **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        return ""

    def offline_recognizer(self):
        return None


def test_set_alarm_handler() -> None:
    ctx = _Ctx()
    skills.set_alarm(ctx, "set alarm 7 am")
    assert any("Alarm set for 07:00" in line for line in ctx.said)


def test_set_alarm_handler_needs_a_time() -> None:
    ctx = _Ctx()
    skills.set_alarm(ctx, "set alarm")
    assert any("At what time" in line for line in ctx.said)


def test_good_morning_routine(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(skills, "_fetch_news_titles", lambda limit=3: ["Headline one", "Headline two"])
    monkeypatch.setattr(skills, "_fetch_weather_text", lambda city: "Sunny +28°C")
    # A city must be configured: _briefing_parts only calls
    # _fetch_weather_text when config.default_city is set
    # (peter/skills.py: _fetch_weather_text(city) if city else None),
    # and the default is "" — with no city the mocked fetch never runs.
    config = Config.load(None)
    config.default_city = "Delhi"
    assistant = Assistant(config, project_root=str(tmp_path), text_mode=True)
    assistant.handle("good morning")
    out = capsys.readouterr().out
    assert "Good morning" in out
    assert "Sunny +28°C" in out
    assert "Headline one" in out
    assert "Your timetable is empty" in out


def test_briefing_command(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(skills, "_fetch_news_titles", lambda limit=3: [])
    monkeypatch.setattr(skills, "_fetch_weather_text", lambda city: None)
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("morning briefing")
    out = capsys.readouterr().out
    assert "briefing" in out.lower()
    assert "No news right now" in out
    assert "You have no reminders today" in out


def test_gemini_on_without_key_warns(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.delenv("PETER_GEMINI_API_KEY", raising=False)
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("gemini on")
    out = capsys.readouterr().out
    assert "no API key" in out
    assistant.handle("gemini off")
    out = capsys.readouterr().out
    assert "Gemini AI is off" in out


def test_offline_mode_on_without_model(monkeypatch, tmp_path, capsys) -> None:
    import peter.offline

    monkeypatch.setattr(peter.offline, "MODEL_BASE", str(tmp_path / "no-models"))
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("offline mode on")
    out = capsys.readouterr().out
    assert "Vosk model" in out


def test_assistant_hindi_replies(monkeypatch, tmp_path, capsys) -> None:
    config = Config.load(None)
    config.language = "hi-IN"
    assistant = Assistant(config, project_root=str(tmp_path), text_mode=True)
    assistant.handle("what is the time")
    out = capsys.readouterr().out
    assert "अभी" in out and "बजे हैं" in out


def test_speaker_fallback_chain() -> None:
    speaker = Speaker(Config.load(None))
    speaker._fallback_speakers = [("fake", lambda text: True)]
    speaker._ensure_engine = lambda: (_ for _ in ()).throw(RuntimeError("no engine"))
    speaker.speak("hello")
    assert speaker.last_engine_used == "fake"

    speaker2 = Speaker(Config.load(None))
    speaker2._fallback_speakers = [("bad", lambda text: False)]
    speaker2._ensure_engine = lambda: (_ for _ in ()).throw(RuntimeError("no engine"))
    speaker2.speak("hello")
    assert speaker2.last_engine_used == "none"


def test_config_env_flags(monkeypatch) -> None:
    monkeypatch.setenv("PETER_OFFLINE", "1")
    monkeypatch.setenv("PETER_GEMINI", "true")
    monkeypatch.setenv("PETER_VAD", "0")
    config = Config.load(None)
    assert config.offline is True
    assert config.gemini_enabled is True
    assert config.vad_enabled is False


def test_main_parser_flags() -> None:
    args = main_module.build_parser().parse_args(
        ["--offline", "--gemini", "--lang", "hi", "--wake-word"]
    )
    assert args.offline is True
    assert args.gemini is True
    assert args.lang == "hi"
    assert args.wake_word is True


def test_main_sync_cli_round_trip(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(main_module, "PROJECT_ROOT", str(tmp_path))
    memory_path = tmp_path / "memory.json"
    memory_path.write_text(json.dumps({"my colour": "blue"}), encoding="utf-8")
    assert main_module.main(["sync", "export"]) == 0
    sync_file = tmp_path / "peter-sync.json"
    assert sync_file.exists()
    assert json.loads(sync_file.read_text(encoding="utf-8"))["app"] == "peter-sync"
    memory_path.write_text(json.dumps({}), encoding="utf-8")
    assert main_module.main(["sync", "import"]) == 0
    assert json.loads(memory_path.read_text(encoding="utf-8"))["my colour"] == "blue"
    assert main_module.main(["sync"]) == 2
    assert main_module.main(["sync", "import", str(tmp_path / "missing.json")]) == 1

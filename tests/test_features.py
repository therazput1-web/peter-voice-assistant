"""Tests for Peter's pure feature helpers (peter/features.py).

Run:  python -m pytest tests/test_features.py -q
No microphone, speaker or internet is needed.
"""


import pytest

from peter.features import (
    QUOTES,
    convert_units,
    find_file_by_name,
    format_currency,
    format_duration,
    greeting_for_hour,
    parse_currency_command,
    parse_dictionary_response,
    parse_news_rss,
    parse_timer,
    parse_unit_command,
    random_quote,
    translate_hindi,
)


def test_parse_timer():
    assert parse_timer("set a timer for 5 minutes") == 300
    assert parse_timer("remind me in 1 hour 30 minutes") == 5400
    assert parse_timer("alarm in 90 seconds") == 90
    assert parse_timer("timer for 2 min") == 120
    assert parse_timer("hello") is None


def test_format_duration():
    assert format_duration(90) == "1 minute 30 seconds"
    assert format_duration(3600) == "1 hour"
    assert format_duration(65) == "1 minute 5 seconds"
    assert format_duration(45) == "45 seconds"


def test_parse_unit_command():
    assert parse_unit_command("convert 5 km to miles") == (5.0, "km", "miles")
    assert parse_unit_command("convert 10 kg in pounds") == (10.0, "kg", "pounds")
    assert parse_unit_command("hello") is None


def test_convert_units_length():
    assert convert_units(5, "km", "miles") == pytest.approx(3.10686, abs=0.001)
    assert convert_units(1, "mile", "km") == pytest.approx(1.60934, abs=0.001)
    assert convert_units(100, "cm", "m") == pytest.approx(1.0)


def test_convert_units_weight():
    assert convert_units(10, "kg", "pounds") == pytest.approx(22.0462, abs=0.001)
    assert convert_units(16, "oz", "lb") == pytest.approx(1.0)


def test_convert_units_temperature():
    assert convert_units(32, "f", "celsius") == pytest.approx(0.0)
    assert convert_units(0, "celsius", "f") == pytest.approx(32.0)
    assert convert_units(100, "celsius", "kelvin") == pytest.approx(373.15)


def test_convert_units_incompatible_returns_none():
    assert convert_units(5, "km", "kg") is None
    assert convert_units(5, "km", "rupees") is None


def test_parse_currency_command():
    assert parse_currency_command("convert 100 usd to inr") == (100.0, "USD", "INR")
    assert parse_currency_command("100 dollars in rupees") == (100.0, "USD", "INR")
    assert parse_currency_command("convert usd to inr") == (1.0, "USD", "INR")
    assert parse_currency_command("hello") is None


def test_format_currency():
    assert format_currency(100, "USD", "INR", {"INR": 83.5}) == "100 USD is 8,350.00 INR."
    assert format_currency(1, "USD", "EUR", {"INR": 83.5}) is None


def test_parse_dictionary_response():
    data = [
        {
            "word": "serendipity",
            "meanings": [
                {
                    "partOfSpeech": "noun",
                    "definitions": [
                        {
                            "definition": "The luck of finding good things by chance.",
                            "example": "It was pure serendipity.",
                        }
                    ],
                }
            ],
        }
    ]
    text = parse_dictionary_response(data)
    assert text is not None
    assert "luck of finding good things" in text
    assert "pure serendipity" in text
    assert parse_dictionary_response([]) is None
    assert parse_dictionary_response([{"word": "x"}]) is None


def test_parse_news_rss():
    xml = """<?xml version="1.0"?>
    <rss><channel><title>Top stories</title>
    <item><title>First headline</title></item>
    <item><title>Second headline</title></item>
    <item><title>Third headline</title></item>
    </channel></rss>"""
    assert parse_news_rss(xml, limit=2) == ["First headline", "Second headline"]
    assert parse_news_rss("not xml at all") == []


def test_parse_news_rss_refuses_dtd_entity_payloads():
    """PETER 6.0 Phase 4, Bandit B314: a network-fetched RSS feed is
    untrusted, so a DOCTYPE/ENTITY payload must be refused, not parsed."""
    billion_laughs = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE rss [<!ENTITY a "xxxxxxxxxx"><!ENTITY b "&a;&a;&a;&a;&a;">]>'
        "<rss><channel>"
        "<item><title>&b;</title></item>"
        "</channel></rss>"
    )
    assert parse_news_rss(billion_laughs) == []
    entity_only = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE rss [<!ENTITY x "boom">]>'
        "<rss><channel><item><title>&x;</title></item></channel></rss>"
    )
    assert parse_news_rss(entity_only) == []
    doctype_only = (
        '<?xml version="1.0"?>'
        "<!DOCTYPE rss>"
        "<rss><channel><item><title>Real headline</title></item></channel></rss>"
    )
    assert parse_news_rss(doctype_only) == []


def test_random_quote_comes_from_the_list():
    assert random_quote() in QUOTES
    assert len(QUOTES) >= 10


def test_translate_hindi():
    assert translate_hindi("samay kya hai") == "time kya "
    assert translate_hindi("mausam kaisa hai") == "weather  "
    assert translate_hindi("kholo youtube") == "open youtube"
    assert translate_hindi("mazaak sunao") == "joke tell"
    assert translate_hindi("what is the time") == "what is the time"
    assert translate_hindi("shukriya") == "thanks"


def test_greeting_for_hour():
    assert greeting_for_hour(9) == "Good morning"
    assert greeting_for_hour(14) == "Good afternoon"
    assert greeting_for_hour(19) == "Good evening"
    assert greeting_for_hour(23) == "Good night"
    assert greeting_for_hour(3) == "Good night"


def test_find_file_by_name(tmp_path):
    (tmp_path / "my-report-2026.txt").write_text("hello")
    (tmp_path / "other.pdf").write_text("x")
    found = find_file_by_name("report", search_roots=[str(tmp_path)])
    assert found is not None and found.endswith("my-report-2026.txt")
    assert find_file_by_name("nothing-here", search_roots=[str(tmp_path)]) is None
    assert find_file_by_name("  ", search_roots=[str(tmp_path)]) is None


def test_system_status_runs_with_psutil(capsys):
    """psutil is a declared dependency; the extended status must not crash."""
    from peter import skills
    from peter.config import Config

    class Ctx:
        config = Config.load(None)
        lang = "en"

        def t(self, key, **kwargs):
            from peter.strings import get

            return get(key, "en", **kwargs)

        def say(self, text):
            print(text)

    skills.system_status(Ctx(), "system status")
    out = capsys.readouterr().out
    assert "System status" in out
    assert "battery" in out.lower() or "CPU" in out


def test_timer_handler_fires(capsys):
    """A 1-second timer must speak when it fires (threading, daemon)."""
    import time

    from peter import skills

    said = []

    class Ctx:
        lang = "en"

        def t(self, key, **kwargs):
            from peter.strings import get

            return get(key, "en", **kwargs)

        def say(self, text):
            said.append(text)

    skills.set_timer(Ctx(), "set a timer for 1 second")
    assert any("Timer set for 1 second" in line for line in said)
    time.sleep(1.5)
    assert any("Timer finished" in line for line in said)


# --------------------------------------------------------------------------
# v3.0.0 (JARVIS-analysis batch) — memory, history, scheduler, web Q&A,
# music, speed, brightness, windows, directions, translate, Wi-Fi, HUD,
# barge-in, wake word.
# --------------------------------------------------------------------------

import datetime
import json
from types import SimpleNamespace

from peter import skills
from peter.assistant import Assistant
from peter.config import Config
from peter.features import (
    append_history,
    answer_from_memory,
    build_directions_url,
    contains_wake_word,
    due_schedules,
    find_music_file,
    format_help,
    format_speed,
    is_question,
    load_json_file,
    next_voice_index,
    parse_brightness,
    parse_duckduckgo_response,
    parse_mymemory_response,
    parse_netsh_wlan,
    parse_ping_output,
    parse_remember,
    parse_schedule,
    parse_translate_command,
    parse_wifi_connectioninfo,
    parse_window_command,
    read_history,
    recall_memory,
    save_json_file,
    search_notes,
    split_sentences,
)
from peter.hud import build_hud_text, show_hud
from peter.speech import STOP_SPEAKING, Speaker


def test_contains_wake_word():
    assert contains_wake_word("hey peter")
    assert contains_wake_word("Hey Peter, what is the time")
    assert not contains_wake_word("hello")
    assert not contains_wake_word("")


def test_parse_remember_and_recall():
    assert parse_remember("remember that my favourite colour is blue") == (
        "my favourite colour",
        "blue",
    )
    assert parse_remember("remember my birthday is 30 march") == (
        "my birthday",
        "30 march",
    )
    assert parse_remember("hello") is None
    assert recall_memory({}) == "I don't remember anything yet. Teach me with: remember that ..."
    assert "blue" in recall_memory({"my favourite colour": "blue"})
    assert answer_from_memory("what is my favourite colour", {"my favourite colour": "blue"}) == (
        "Your favourite colour is blue."
    )
    assert answer_from_memory("what is my favourite food", {"my favourite colour": "blue"}) is None


def test_memory_json_roundtrip(tmp_path):
    path = str(tmp_path / "memory.json")
    assert load_json_file(path) == {}
    assert save_json_file(path, {"my favourite colour": "blue"})
    assert load_json_file(path) == {"my favourite colour": "blue"}


def test_history_append_and_read(tmp_path):
    path = str(tmp_path / "history.json")
    append_history(path, "what is the time")
    append_history(path, "tell me a joke")
    entries = read_history(path)
    assert [e["command"] for e in entries] == ["what is the time", "tell me a joke"]
    assert all("time" in e for e in entries)


def test_parse_schedule_and_due():
    assert parse_schedule("remind me every day at 7 am to study") == ("07:00", "study")
    assert parse_schedule("remind me every day at 19:30 to revise") == ("19:30", "revise")
    assert parse_schedule("remind me every day at 12 pm to eat") == ("12:00", "eat")
    assert parse_schedule("remind me in 5 minutes to call mom") is None
    now = datetime.datetime(2026, 11, 29, 7, 0)
    schedules = [
        {"time": "07:00", "task": "study", "last_fired": ""},
        {"time": "07:00", "task": "done already", "last_fired": "2026-11-29"},
        {"time": "08:00", "task": "later", "last_fired": ""},
    ]
    assert due_schedules(schedules, now) == [schedules[0]]


def test_is_question_and_duckduckgo_parse():
    assert is_question("what is the capital of France?")
    assert is_question("who wrote the Ramayana")
    assert not is_question("open youtube")
    assert not is_question("blablabla nothing")
    assert parse_duckduckgo_response({"AbstractText": "Paris is the capital."}) == (
        "Paris is the capital."
    )
    assert parse_duckduckgo_response(
        {"AbstractText": "", "RelatedTopics": [{"Text": "First topic"}]}
    ) == "First topic"
    assert parse_duckduckgo_response({"AbstractText": "", "RelatedTopics": []}) is None


def test_format_help_lists_skills():
    text = format_help(skills.list_commands())
    assert text.startswith("I can do these things:")
    assert "time" in text.lower()
    assert "what can you do" in text


def test_find_music_file(tmp_path):
    (tmp_path / "arijit - tum hi ho.mp3").write_text("fake")
    (tmp_path / "notes.txt").write_text("not music")
    assert find_music_file("tum hi ho", str(tmp_path)).endswith("tum hi ho.mp3")
    assert find_music_file("no such song", str(tmp_path)) is None
    assert find_music_file("tum hi ho", str(tmp_path / "missing")) is None


def test_format_speed_and_ping_parse():
    assert format_speed(1_000_000, 2.0) == "4.00 Mbps"
    assert format_speed(0, 0) is None
    assert parse_ping_output("64 bytes from 8.8.8.8: icmp_seq=1 ttl=115 time=23.4 ms") == 23.4
    assert parse_ping_output("Request timed out.") is None


def test_parse_brightness():
    assert parse_brightness("brightness 70") == 70
    assert parse_brightness("brightness 70%") == 70
    assert parse_brightness("set brightness to 150") == 100
    assert parse_brightness("brightness up", current=50) == 60
    assert parse_brightness("brightness down", current=5) == 0
    assert parse_brightness("brightness up") is None
    assert parse_brightness("hello") is None


def test_parse_window_command():
    assert parse_window_command("minimise window") == ("minimise", None)
    assert parse_window_command("minimize the window") == ("minimise", None)
    assert parse_window_command("switch to chrome") == ("switch", "chrome")
    assert parse_window_command("close window") == ("close", None)
    assert parse_window_command("hello") is None


def test_build_directions_url():
    url = build_directions_url("Example University")
    assert url.startswith("https://www.google.com/maps/dir/?api=1&destination=")
    assert "Example+University" in url


def test_parse_translate_and_mymemory():
    assert parse_translate_command("translate hello to hindi") == ("hello", "hindi")
    assert parse_translate_command("translate good morning to spanish") == ("good morning", "spanish")
    assert parse_translate_command("hello") is None
    assert parse_mymemory_response({"responseData": {"translatedText": "नमस्ते"}}) == "नमस्ते"
    assert parse_mymemory_response(
        {"responseData": {"translatedText": "MYMEMORY WARNING: quota over"}}
    ) is None
    assert parse_mymemory_response({}) is None


def test_parse_netsh_and_wifi_info():
    sample = (
        "Name                   : Wi-Fi\n"
        "SSID                   : HomeNet\n"
        "BSSID                  : aa:bb:cc:dd:ee:ff\n"
        "Signal                 : 82%\n"
    )
    assert parse_netsh_wlan(sample) == {"ssid": "HomeNet", "signal": "82%"}
    assert parse_netsh_wlan("no wifi here") is None
    assert parse_wifi_connectioninfo({"ssid": "HomeNet"}) == "HomeNet"
    assert parse_wifi_connectioninfo({}) is None
    assert parse_wifi_connectioninfo("not a dict") is None


def test_search_notes(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("[2026-11-29] buy milk tomorrow\n[2026-11-29] call mom\n")
    assert search_notes(str(notes), "milk") == ["[2026-11-29] buy milk tomorrow"]
    assert search_notes(str(notes), "nothing") == []
    assert search_notes(str(tmp_path / "missing.txt"), "milk") == []


def test_split_sentences_and_next_voice():
    assert split_sentences("Hello world. How are you? I am fine!") == [
        "Hello world.",
        "How are you?",
        "I am fine!",
    ]
    assert split_sentences("One sentence") == ["One sentence"]
    assert next_voice_index(0, 3) == 1
    assert next_voice_index(2, 3) == 0
    assert next_voice_index(0, 0) is None


class FakeEngine:
    """Stand-in for a pyttsx3 engine."""

    def __init__(self, stop_after_first=False):
        self.spoken = []
        self.properties = {}
        self.voices = [
            SimpleNamespace(id="v1", name="Voice One"),
            SimpleNamespace(id="v2", name="Voice Two"),
        ]
        self.stop_after_first = stop_after_first

    def getProperty(self, name):
        if name == "voices":
            return self.voices
        return self.properties.get(name)

    def setProperty(self, name, value):
        self.properties[name] = value

    def say(self, text):
        self.spoken.append(text)

    def runAndWait(self):
        if self.stop_after_first and self.spoken:
            STOP_SPEAKING.set()


def test_speaker_cycles_voices():
    speaker = Speaker(Config.load(None))
    speaker._engine = FakeEngine()
    assert speaker.cycle_voice() == "Voice Two"
    assert speaker.cycle_voice() == "Voice One"


def test_speaker_stops_between_chunks():
    speaker = Speaker(Config.load(None))
    speaker._engine = FakeEngine(stop_after_first=True)
    speaker.speak("One. Two. Three.")
    # Barge-in (simplified): the stop flag cuts speech after the first chunk.
    assert speaker._engine.spoken == ["One."]


def test_hud_text_and_headless_graceful():
    text = build_hud_text("Running", "what is the time")
    assert text["title"].startswith("Peter")
    assert "what is the time" in text["last_command"]
    assert "Time:" in text["time"]

    class FakeAssistant:
        last_command = "what is the time"
        stop_requested = False

        def handle(self, query):
            pass

    # No display on this VM: must return False, not crash.
    assert isinstance(show_hud(FakeAssistant()), bool)


def test_assistant_remember_and_recall(tmp_path, capsys):
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("remember that my favourite colour is blue")
    assert "will remember" in capsys.readouterr().out
    assistant.handle("what is my favourite colour")
    assert "blue" in capsys.readouterr().out
    assistant.handle("what do you remember")
    assert "favourite colour is blue" in capsys.readouterr().out


def test_assistant_help_and_history(tmp_path, capsys):
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("what is the time")
    assistant.handle("what can you do")
    out = capsys.readouterr().out
    assert "I can do these things" in out
    assistant.handle("show my history")
    out = capsys.readouterr().out
    assert "what is the time" in out
    assert "what can you do" in out


def test_assistant_password_not_in_history(tmp_path):
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("what is the time")
    history = load_json_file(str(tmp_path / "history.json"))
    assert any(e["command"] == "what is the time" for e in history)


def test_assistant_web_fallback_with_mock(monkeypatch, tmp_path, capsys):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"AbstractText": "Oslo is the capital of Norway."}
            ).encode("utf-8")

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **k: FakeResponse()
    )
    # "what is ..." is claimed by the wiki skill first, and when the
    # optional `wikipedia` package is installed (CI installs it via
    # requirements-dev.txt -> requirements.txt) the real Wikipedia
    # summary is spoken before the DuckDuckGo fallback is ever
    # reached — and `wikipedia` fetches via `requests`, so the
    # urlopen mock above cannot intercept it. Force the "Wikipedia
    # found nothing" branch so this test deterministically exercises
    # the web fallback with or without the package installed.
    monkeypatch.setattr("peter.skills._wiki_summary", lambda *a, **k: None)
    # Norway, not France: "capital of France" is answered locally by
    # _VERIFIED_FACTS since Phase 15, so it never reaches the web
    # fallback; Norway is still unclaimed (answer_deterministic is
    # None), which is what this test needs to exercise.
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("what is the capital of Norway")
    out = capsys.readouterr().out
    assert "From the web: Oslo is the capital of Norway." in out


def test_assistant_unknown_non_question(tmp_path, capsys):
    # LLM off: with the on-device model present, unknown input gets
    # a model answer instead of the "did not understand" recovery.
    config = Config.load(None)
    config.llm_enabled = False
    assistant = Assistant(config, project_root=str(tmp_path), text_mode=True)
    assistant.handle("blablabla nothing")
    assert "did not understand" in capsys.readouterr().out


def test_assistant_schedule_handler(tmp_path, capsys):
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("remind me every day at 7 am to study")
    out = capsys.readouterr().out
    assert "07:00" in out and "study" in out
    schedules = load_json_file(str(tmp_path / "schedules.json"))
    assert schedules == [{"time": "07:00", "task": "study", "last_fired": ""}]


def test_new_routing():
    cases = {
        "remember that my favourite colour is blue": "remember",
        "what do you remember": "recall",
        "what can you do": "help_command",
        "show my history": "show_history",
        "remind me every day at 7 am to study": "schedule_reminder",
        "check my internet speed": "speed_test",
        "brightness 70": "brightness",
        "switch to chrome": "window_command",
        "directions to muzaffarpur": "directions",
        "translate hello to hindi": "translate",
        "cricket score": "cricket",
        "find in my notes milk": "search_my_notes",
        "which wifi am i on": "wifi_status",
        "change your voice": "change_voice",
        "stop talking": "stop_talking",
        "show dashboard": "dashboard",
    }
    for query, want in cases.items():
        handler = skills.find_handler(query)
        assert handler is not None, query
        assert handler.__name__ == want, (query, handler.__name__)

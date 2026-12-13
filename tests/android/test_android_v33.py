"""Tests for the Android (Termux) Peter v3.3.0 features.

Run:  python -m pytest tests/android/test_android_v33.py -q
No Termux, microphone, internet or downloaded models needed: the
hotword, Piper and voiceprint tests use stub backends or skip when a
model is absent. The real Piper voice, WeSpeaker model and hotword
model are validated live by the builder, not here.

Phone numbers in these tests are fake patterns (11111/22222), never
real numbers, and SMS bodies are fake text, never real messages.
"""

import base64
import datetime
import io
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import wave

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "android"))

import peter_android as ja

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


class FakeCtx:
    """Minimal handler context (say/ask/check_pin/check_speaker/lang)."""

    def __init__(self, lang="en", answers=None, pin_ok=True, speaker_ok=True):
        self.lang = lang
        self.tts_lang = "hi-IN" if lang in ("hi", "bho") else "en-IN"
        self.tts_choice = "auto"
        self.said = []
        self.said_private = []
        self.asked = []
        self.answers = list(answers or [])
        self._pin_ok = pin_ok
        self._speaker_ok = speaker_ok
        self._last_sms_number = ""
        self._last_sms_sender = ""
        self._pomodoro = None
        self.wake_word = False
        self.text_mode = False

    def _msg(self, key, **kwargs):
        return ja.msg(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def say_private(self, text):
        self.said_private.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def check_pin(self):
        return self._pin_ok

    def check_speaker(self):
        return self._speaker_ok

    def hotword_detector(self):
        return None

    def start_web_dashboard(self):
        return "http://127.0.0.1:8765/"


FAKE_CONTACTS = [
    {"name": "Mom", "number": "+91 11111 11111"},
    {"name": "Papa", "number": "+91 22222 22222"},
]


# ------------------------------------------------------------- version


def test_version_is_3_8_0() -> None:
    assert ja.__version__ == "3.8.1"


# ------------------------------------------------------------- strings: bho


def test_android_strings_parity_bho() -> None:
    """Every reply key exists in Hindi, English and Bhojpuri alike."""
    placeholder = re.compile(r"\{([a-z_]+)\}")
    assert set(ja.STRINGS["hi"]) == set(ja.STRINGS["en"]) == set(ja.STRINGS["bho"])
    for key in ja.STRINGS["en"]:
        assert set(placeholder.findall(ja.STRINGS["en"][key])) == set(
            placeholder.findall(ja.STRINGS["hi"][key])
        ) == set(placeholder.findall(ja.STRINGS["bho"][key])), key
        # Bhojpuri replies are Roman script (the Hindi TTS reads them).
        assert not re.search(r"[\u0900-\u097F]", ja.STRINGS["bho"][key]), key


def test_msg_bho_and_fallback() -> None:
    assert "Hum Peter hain" in ja.msg("greeting", "bho", part="Suprabhat", name="Alex")
    assert "rupiya" in ja.msg("expense_saved", "bho", amount=100, note="chai")
    # Unknown language falls back to Hindi, the phone default.
    assert "समझ नहीं" in ja.msg("unknown", "xx")


def test_greeting_bho_and_quotes() -> None:
    assert ja.greeting_for_hour(9, "bho") == "Suprabhat"
    assert ja.greeting_for_hour(19, "bho") == "Shubh sandhya"
    assert ja.random_quote("bho") in ja.BHOJPURI_QUOTES
    assert ja.recognition_languages("bho") == ("hi-IN", "en-IN")


def test_load_lang_preference_bho(tmp_path, monkeypatch) -> None:
    cfg = tmp_path / "peter_config.json"
    cfg.write_text(json.dumps({"lang": "bho"}))
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(cfg))
    assert ja.load_lang_preference() == "bho"


# ------------------------------------------------------------- did-you-mean


def test_suggest_typo_time() -> None:
    commands = [("time", "Tell the time"), ("weather", "Tell the weather")]
    assert ja.suggest_command("tine", commands) == "time"


def test_suggest_typo_weather() -> None:
    commands = [("time", "Tell the time"), ("weather", "Tell the weather")]
    assert ja.suggest_command("wether", commands) == "weather"


def test_suggest_phrase_typo() -> None:
    commands = [("set a timer", "Set a timer"), ("time", "Tell the time")]
    assert ja.suggest_command("set a timr", commands) == "set a timer"


def test_suggest_nothing_close() -> None:
    commands = [("time", "Tell the time"), ("weather", "Tell the weather")]
    assert ja.suggest_command("xqzwkj", commands) is None
    assert ja.suggest_command("", commands) is None


def test_assistant_suggests_instead_of_unknown(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.handle("tine")
    out = capsys.readouterr().out
    assert "time" in out.lower()
    assert "did not understand" not in out.lower()


def test_assistant_unknown_when_nothing_close(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.handle("xqzwkj")
    out = capsys.readouterr().out
    assert "did not understand" in out.lower()


# ------------------------------------------------------------- contacts


def test_parse_contact_call() -> None:
    assert ja.parse_contact_call("call mom") == "mom"
    assert ja.parse_contact_call("mom ko call karo") == "mom"
    assert ja.parse_contact_call("call") is None
    assert ja.parse_contact_call("call 9876543210") is None


def test_find_contacts_fuzzy(tmp_path) -> None:
    path = tmp_path / "contacts.json"
    path.write_text(json.dumps(FAKE_CONTACTS))
    contacts = ja.load_contacts(str(path))
    assert len(ja.find_contacts("mom", contacts)) == 1
    assert ja.find_contacts("mummy", contacts) == []
    assert ja.find_contacts("momm", contacts)[0]["name"] == "Mom"


def test_load_termux_contacts(monkeypatch):
    def fake_run_cmd(args, timeout=15):
        assert args == ["termux-contact-list"]
        return True, json.dumps(FAKE_CONTACTS)

    monkeypatch.setattr(ja, "run_cmd", fake_run_cmd)
    assert ja.load_termux_contacts() == FAKE_CONTACTS


def _stub_dial(monkeypatch, seen):
    def fake_run_cmd(args, timeout=15):
        seen["args"] = args
        return True, ""

    monkeypatch.setattr(ja, "run_cmd", fake_run_cmd)


def test_call_contact_by_name_dials(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "CONTACTS_PATH", str(tmp_path / "contacts.json"))
    monkeypatch.setattr(ja, "load_termux_contacts", lambda: [])
    (tmp_path / "contacts.json").write_text(json.dumps(FAKE_CONTACTS))
    seen = {}
    _stub_dial(monkeypatch, seen)
    ctx = FakeCtx()
    ja.call_contact_by_name(ctx, "mom")
    assert seen["args"][:3] == ["am", "start", "-a"]
    assert "tel:+91 11111 11111" in " ".join(seen["args"])
    assert any("dialler" in line.lower() for line in ctx.said)


def test_call_contact_no_match(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "CONTACTS_PATH", str(tmp_path / "contacts.json"))
    monkeypatch.setattr(ja, "load_termux_contacts", lambda: [])
    (tmp_path / "contacts.json").write_text(json.dumps(FAKE_CONTACTS))
    ctx = FakeCtx()
    ja.call_contact_by_name(ctx, "raju")
    assert any("could not find" in line.lower() or "not find" in line.lower() for line in ctx.said)


def test_call_contact_multiple_asks_which(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "CONTACTS_PATH", str(tmp_path / "contacts.json"))
    monkeypatch.setattr(ja, "load_termux_contacts", lambda: [])
    (tmp_path / "contacts.json").write_text(json.dumps([
        {"name": "Mom", "number": "+91 11111 11111"},
        {"name": "Mommy", "number": "+91 33333 33333"},
    ]))
    ctx = FakeCtx()
    ja.call_contact_by_name(ctx, "mom")
    assert any("more than one" in line.lower() for line in ctx.said)


def test_call_contact_voice_gate_blocks(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "CONTACTS_PATH", str(tmp_path / "contacts.json"))
    monkeypatch.setattr(ja, "load_termux_contacts", lambda: [])
    (tmp_path / "contacts.json").write_text(json.dumps(FAKE_CONTACTS))
    seen = {}
    _stub_dial(monkeypatch, seen)
    ctx = FakeCtx(speaker_ok=False)
    ja.call_contact_by_name(ctx, "mom")
    assert "args" not in seen  # dialler never opened


def test_call_number_routes_name_and_number(monkeypatch) -> None:
    seen = {}
    _stub_dial(monkeypatch, seen)
    ctx = FakeCtx()
    ja.call_number(ctx, "call 9876543210")
    assert "tel:9876543210" in " ".join(seen["args"])


# ------------------------------------------------------------- SMS


def _inbox_json():
    return json.dumps([
        {"address": "+91 11111 11111", "date": 1793000000000, "read": 0,
         "body": "fake test message one"},
        {"address": "+91 22222 22222", "date": 1792000000000, "read": 1,
         "body": "fake old message"},
    ])


def test_parse_sms_inbox_latest_unread() -> None:
    messages = ja.parse_sms_inbox(_inbox_json())
    assert len(messages) == 2
    assert messages[0]["address"] == "+91 11111 11111"
    unread = ja.latest_unread_sms(messages)
    assert unread["body"] == "fake test message one"
    assert ja.latest_unread_sms([messages[1]]) is None
    assert ja.parse_sms_inbox("not json") == []


def test_read_sms_handler_keeps_body_private(monkeypatch) -> None:
    monkeypatch.setattr(ja, "run_cmd", lambda args, timeout=15: (True, _inbox_json()))
    ctx = FakeCtx()
    ja.read_sms(ctx, "read my messages")
    assert ctx._last_sms_number == "+91 11111 11111"
    # The body is spoken through the private channel only — never in
    # the normal (logged) replies.
    assert ctx.said_private == ["fake test message one"]
    assert not any("fake test message" in line for line in ctx.said)
    assert any("11111" in line for line in ctx.said)  # sender is named


def test_read_sms_none(monkeypatch) -> None:
    monkeypatch.setattr(ja, "run_cmd", lambda args, timeout=15: (True, "[]"))
    ctx = FakeCtx()
    ja.read_sms(ctx, "read my messages")
    assert any("no new messages" in line.lower() for line in ctx.said)


def test_reply_sms_sends_to_last_sender(monkeypatch):
    seen = {}

    def fake_run_cmd(args, timeout=15):
        seen["args"] = args
        return True, ""

    monkeypatch.setattr(ja, "run_cmd", fake_run_cmd)
    ctx = FakeCtx()
    ctx._last_sms_number = "+91 11111 11111"
    ja.reply_sms(ctx, "reply hello, coming home soon")
    assert seen["args"][:3] == ["termux-sms-send", "-n", "+91 11111 11111"]
    assert "hello, coming home soon" in " ".join(seen["args"])
    assert any("sent" in line.lower() for line in ctx.said)


def test_reply_sms_without_previous_message() -> None:
    ctx = FakeCtx()
    ja.reply_sms(ctx, "reply hello")
    assert any("read a message first" in line.lower() for line in ctx.said)


def test_handle_never_logs_sms_text(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    monkeypatch.setattr(ja, "run_cmd", lambda args, timeout=15: (True, ""))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant._last_sms_number = "+91 11111 11111"
    assistant.handle("reply secret words here")
    history = (tmp_path / "history.json").read_text() if (tmp_path / "history.json").exists() else ""
    assert "secret words here" not in history


# ------------------------------------------------------------- expenses


def test_parse_expense() -> None:
    assert ja.parse_expense("kharcha 100 chai") == (100.0, "chai")
    assert ja.parse_expense("100 rupay kharcha likh lo") == (100.0, "")
    assert ja.parse_expense("aaj ka kharcha") is None


def test_expense_add_today_month_summary(tmp_path, monkeypatch) -> None:
    path = tmp_path / "expenses.json"
    monkeypatch.setattr(ja, "EXPENSES_PATH", str(path))
    assert ja.add_expense(str(path), 100, "chai") is not None
    assert ja.add_expense(str(path), 50, "bus") is not None
    assert ja.total_expenses(ja.expenses_on(str(path))) == 150.0
    assert ja.total_expenses(ja.expenses_month(str(path))) == 150.0
    summary = ja.expense_summary(str(path))
    assert summary["today"] == 150.0
    assert summary["month_count"] == 2
    assert summary["by_note"]["chai"] == 100.0


def test_expense_handler_flow(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "EXPENSES_PATH", str(tmp_path / "expenses.json"))
    ctx = FakeCtx()
    ja.expenses_handler(ctx, "kharcha 100 chai")
    assert any("100" in line and "chai" in line for line in ctx.said)
    ja.expenses_handler(ctx, "aaj ka kharcha")
    assert "100" in ctx.said[-1]  # today's total is 100, not 150
    ja.expenses_handler(ctx, "kharcha summary")
    assert any("chai" in line for line in ctx.said)


def test_expense_delete_by_amount_and_voice_gate(tmp_path, monkeypatch) -> None:
    path = tmp_path / "expenses.json"
    monkeypatch.setattr(ja, "EXPENSES_PATH", str(path))
    ja.add_expense(str(path), 100, "chai")
    ja.add_expense(str(path), 50, "bus")
    ctx = FakeCtx(speaker_ok=False)
    ja.expenses_handler(ctx, "delete expense 100")
    assert len(ja.expenses_on(str(path))) == 2  # voice gate refused
    ctx = FakeCtx()
    ja.expenses_handler(ctx, "delete expense 100")
    remaining = ja.expenses_on(str(path))
    assert len(remaining) == 1 and remaining[0]["note"] == "bus"
    assert any("deleted" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- deadlines


def test_parse_date() -> None:
    today = datetime.date(2026, 11, 30)
    assert ja.parse_date("10 december", today) == datetime.date(2026, 12, 10)
    assert ja.parse_date("10 dec", today) == datetime.date(2026, 12, 10)
    assert ja.parse_date("2026-12-10", today) == datetime.date(2026, 12, 10)
    assert ja.parse_date("10/12/2026", today) == datetime.date(2026, 12, 10)
    assert ja.parse_date("tomorrow", today) == datetime.date(2026, 12, 1)
    assert ja.parse_date("kal", today) == datetime.date(2026, 12, 1)
    assert ja.parse_date("no date here", today) is None


def test_parse_deadline() -> None:
    # Phase 21: pin ``today`` — a bare day means its next occurrence,
    # so asserting a fixed year against the real clock broke CI the
    # day after 10 Dec 2026 (the date rolled to 2027-12-10).
    assert ja.parse_deadline(
        "assignment dbms 10 december yaad rakhna",
        today=datetime.date(2026, 11, 30),
    ) == (
        "dbms",
        datetime.date(2026, 12, 10),
    )
    assert ja.parse_deadline(
        "assignment dbms 10 december yaad rakhna",
        today=datetime.date(2026, 12, 11),
    ) == (
        "dbms",
        datetime.date(2027, 12, 10),
    )
    assert ja.parse_deadline("assignment dbms") is None


def test_deadline_handlers(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "DEADLINES_PATH", str(tmp_path / "deadlines.json"))
    # Phase 21: pin the handlers' clock. Bare dates mean their next
    # occurrence, so against the real calendar "10 december" rolled
    # to 2027 on 11 Dec 2026 and this test broke in CI. The wrappers
    # call the real functions with a fixed reference day.
    today = datetime.date(2026, 11, 30)
    monkeypatch.setattr(
        ja, "parse_deadline",
        lambda text, _real=ja.parse_deadline: _real(text, today=today),
    )
    monkeypatch.setattr(
        ja, "parse_date",
        lambda text, _real=ja.parse_date: _real(text, today),
    )
    monkeypatch.setattr(
        ja, "upcoming_deadlines",
        lambda path, _real=ja.upcoming_deadlines: _real(path, today=today),
    )
    monkeypatch.setattr(
        ja, "exam_countdown",
        lambda path, _real=ja.exam_countdown: _real(path, today=today),
    )
    ctx = FakeCtx()
    ja.deadline_add(ctx, "assignment dbms 10 december yaad rakhna")
    assert any("dbms" in line and "2026-12-10" in line for line in ctx.said)
    ja.deadline_list(ctx, "my deadlines")
    assert any("dbms" in line for line in ctx.said)
    ja.exam_set(ctx, "exam on 15 january")
    assert any("2027-01-15" in line for line in ctx.said)
    ja.exam_countdown_handler(ctx, "exam countdown")
    assert any("days" in line for line in ctx.said)


def test_exam_countdown_none(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "DEADLINES_PATH", str(tmp_path / "deadlines.json"))
    ctx = FakeCtx()
    ja.exam_countdown_handler(ctx, "exam countdown")
    assert any("no exam" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- study mode


def test_pomodoro_records_a_session(tmp_path) -> None:
    path = str(tmp_path / "study.json")
    done = threading.Event()
    pomodoro = ja.Pomodoro(path, on_focus_done=done.set, focus_seconds=0.05, break_seconds=0.05)
    assert pomodoro.start() is True
    assert done.wait(timeout=5)
    time.sleep(0.2)
    assert ja.pomodoros_today(path) == 1


def test_study_handlers(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "STUDY_PATH", str(tmp_path / "study.json"))
    monkeypatch.setattr(ja, "run_cmd", lambda args, timeout=10: (True, ""))
    ctx = FakeCtx()
    ja.study_mode(ctx, "study mode")
    assert any("study mode on" in line.lower() for line in ctx.said)
    ja.study_mode(ctx, "study mode")
    assert any("already running" in line.lower() for line in ctx.said)
    ja.study_stop(ctx, "study stop")
    assert any("stopped" in line.lower() for line in ctx.said)
    ja.study_today(ctx, "kitne pomodoro")
    assert any("0 focus" in line for line in ctx.said)


# ------------------------------------------------------------- Bhojpuri


def test_translate_bhojpuri() -> None:
    assert ja.translate_bhojpuri("ka ba") == "what is"
    assert ja.translate_bhojpuri("ka haal ba") == "hello"
    assert ja.translate_bhojpuri("samay ka ba") == "time what is"
    assert ja.translate_bhojpuri("kharcha 100 chai") == "expense 100 chai"


def test_bhojpuri_time_and_date() -> None:
    assert ja.format_time_bhojpuri(datetime.datetime(2026, 11, 30, 17, 21)) == "shaam 5:21"
    assert ja.format_date_bhojpuri(datetime.datetime(2026, 11, 30)) == "Somvaar, 30 November 2026"


def test_language_switch_handler() -> None:
    ctx = FakeCtx()
    ja.switch_bhojpuri(ctx, "bhojpuri")
    assert ctx.lang == "bho"
    assert ctx.tts_lang == "hi-IN"
    assert any("bho-IN" in line for line in ctx.said)
    ja.switch_hindi(ctx, "speak hindi")
    assert ctx.lang == "hi"


def test_assistant_bhojpuri_mode(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="bho")
    assistant.handle("samay batawa")
    out = capsys.readouterr().out
    assert "bajal" in out  # Bhojpuri time reply


# ------------------------------------------------------------- hotword


def test_hotword_find_model(tmp_path, monkeypatch) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    model = models_dir / "hey-peter.onnx"
    model.write_bytes(b"fake")
    assert ja.find_hotword_model(project_root=str(tmp_path)) == str(model)
    monkeypatch.setenv("PETER_HOTWORD_MODEL", str(model))
    assert ja.find_hotword_model(project_root="/nonexistent") == str(model)


def test_hotword_detector_without_model(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PETER_HOTWORD_MODEL", raising=False)
    monkeypatch.delenv("PETER_HOTWORD_THRESHOLD", raising=False)
    monkeypatch.setattr(ja, "PETER_HOME", str(tmp_path))
    detector = ja.HotwordDetector(project_root=str(tmp_path))
    assert detector.available() is False
    assert detector.score(b"\x00\x00" * 16000) == 0.0
    assert detector.is_wake_word(b"\x00\x00" * 16000) is False


def test_hotword_b64_roundtrip() -> None:
    """The shipped .b64 decodes to the same bytes as the local binary."""
    b64_path = os.path.join(REPO_ROOT, "models", "hey-peter.onnx.b64")
    bin_path = os.path.join(REPO_ROOT, "models", "hey-peter.onnx")
    if not os.path.isfile(b64_path):
        pytest.skip("models/hey-peter.onnx.b64 not present")
    if not os.path.isfile(bin_path):
        pytest.skip("local models/hey-peter.onnx not present (testing only)")
    with open(b64_path, "rb") as f:
        decoded = base64.b64decode(f.read())
    with open(bin_path, "rb") as f:
        original = f.read()
    assert decoded == original
    assert len(decoded) > 100_000


def test_hotword_real_model_scores_silence_low() -> None:
    """The shipped model loads and scores silence far below threshold."""
    pytest.importorskip("openwakeword")
    model = os.path.join(REPO_ROOT, "models", "hey-peter.onnx")
    if not os.path.isfile(model):
        pytest.skip("local models/hey-peter.onnx not present (testing only)")
    detector = ja.HotwordDetector(model_path=model)
    assert detector.available() is True
    assert detector.threshold == 0.7
    silence = struct.pack("<16000h", *([0] * 16000))
    assert detector.score(silence) < 0.3
    assert detector.is_wake_word(silence) is False


# ------------------------------------------------------------- Piper


def test_piper_unavailable_without_model(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "PIPER_VOICE_DIR", str(tmp_path))
    monkeypatch.delenv("PETER_PIPER_VOICE", raising=False)
    speaker = ja.PiperSpeaker(lang="hi", project_root=str(tmp_path))
    assert speaker.available() is False
    assert speaker.synthesize_wav("hello") is None


def test_piper_synthesize_wav_writes_chunks():
    """Chunk writing: synthesize() yields AudioChunks, no wav argument."""

    class _Chunk:
        def __init__(self, data):
            self.audio_int16_bytes = data

    class _Voice:
        class config:
            sample_rate = 22050

        def synthesize(self, text):
            yield _Chunk(struct.pack("<4h", 100, -100, 200, -200))
            yield _Chunk(struct.pack("<2h", 50, -50))

    speaker = ja.PiperSpeaker.__new__(ja.PiperSpeaker)
    speaker._voice = _Voice()
    speaker.lang = "hi"
    data = speaker.synthesize_wav("hello")
    assert data is not None
    wav = wave.open(io.BytesIO(data))
    assert wav.getnchannels() == 1
    assert wav.getsampwidth() == 2
    assert wav.getframerate() == 22050
    assert wav.getnframes() == 6


def test_piper_on_off_handlers(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "PIPER_VOICE_DIR", str(tmp_path))
    monkeypatch.delenv("PETER_PIPER_VOICE", raising=False)
    ctx = FakeCtx()
    ja.piper_on(ctx, "piper voice")
    assert ctx.tts_choice == "auto"  # no model: stays on the default voice
    assert any("piper" in line.lower() for line in ctx.said)
    ja.piper_off(ctx, "normal voice")
    assert ctx.tts_choice == "auto"


# ------------------------------------------------------------- dashboard


def test_dashboard_renders_and_serves() -> None:
    data = {
        "version": "3.3.0",
        "language": "hi",
        "battery": "80%",
        "reminders": [{"time": "07:00", "task": "study"}],
        "expenses": [{"date": "2026-11-30", "note": "chai", "amount": 100}],
        "deadlines": [{"subject": "dbms", "date": "2026-12-10", "days_left": 10}],
        "history": [{"time": "09:00", "command": "what is the time"}],
        "month_total": 100,
    }
    page = ja.render_dashboard(data)
    assert "3.3.0" in page
    assert "chai" in page
    assert "dbms" in page
    assert "study" in page
    server, url = ja.serve_dashboard_in_background(lambda key: data.get(key), port=0)
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            assert resp.status == 200
            assert "Peter" in resp.read().decode("utf-8")
        with pytest.raises(Exception):
            urllib.request.urlopen(url + "nope", timeout=5)
    finally:
        server.shutdown()
        server.server_close()


def test_start_web_dashboard() -> None:
    assistant = ja.AndroidAssistant(text_mode=True)
    url = assistant.start_web_dashboard()
    assert url.startswith("http://127.0.0.1:")
    assert assistant.start_web_dashboard() == url  # second call reuses it
    assistant._dashboard_server.shutdown()
    assistant._dashboard_server.server_close()


def test_web_dashboard_handler() -> None:
    ctx = FakeCtx()
    ja.web_dashboard(ctx, "dashboard on")
    assert any("127.0.0.1" in line for line in ctx.said)


# ------------------------------------------------------------- voice check


def test_fbank_shape() -> None:
    pcm = struct.pack("<16000h", *([1000] * 16000))
    feats = ja.compute_fbank(pcm)
    assert feats.shape[1] == 80
    assert feats.shape[0] > 0


def test_cosine_similarity() -> None:
    assert ja.cosine_similarity([1, 0, 0], [1, 0, 0]) == pytest.approx(1.0)
    assert ja.cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)


def _stub_voiceprint(monkeypatch, vector):
    """Voiceprint whose embed_fn always returns ``vector``."""

    def embed_fn(pcm):
        return list(vector)

    monkeypatch.setattr(ja, "Voiceprint", lambda *a, **k: ja.Voiceprint(embed_fn=embed_fn))


def test_voiceprint_stub_enroll_and_verify() -> None:
    same = [1.0] + [0.0] * 255
    other = [0.0, 1.0] + [0.0] * 254
    vp = ja.Voiceprint(embed_fn=lambda pcm: list(same))
    embedding = vp.enroll([b"\x00\x00" * 100] * 3)
    assert embedding is not None and len(embedding) == 256
    matched, score = vp.verify(b"\x00\x00" * 100, embedding)
    assert matched is True and score == pytest.approx(1.0)
    vp_other = ja.Voiceprint(embed_fn=lambda pcm: list(other))
    matched, score = vp_other.verify(b"\x00\x00" * 100, embedding)
    assert matched is False and score == pytest.approx(0.0)


def test_check_speaker_allows_when_not_enrolled(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "VOICEPRINT_PATH", str(tmp_path / "voiceprint.json"))
    assistant = ja.AndroidAssistant(text_mode=True)
    assert assistant.check_speaker() is True


def test_check_speaker_fails_closed_when_enrolled_no_model(tmp_path, monkeypatch, capsys) -> None:
    path = tmp_path / "voiceprint.json"
    path.write_text(json.dumps({"embedding": [1.0] + [0.0] * 255, "samples": 3}))
    monkeypatch.setattr(ja, "VOICEPRINT_PATH", str(path))
    monkeypatch.setattr(ja, "PETER_HOME", str(tmp_path))
    monkeypatch.delenv("PETER_VOICEPRINT_MODEL", raising=False)
    assistant = ja.AndroidAssistant(text_mode=True)
    assert assistant.check_speaker() is False
    out = capsys.readouterr().out
    assert "PIN" in out  # falls back to the PIN gate message


def test_voice_enroll_needs_voice_mode() -> None:
    ctx = FakeCtx()
    ctx.text_mode = True
    ja.voice_enroll(ctx, "learn my voice")
    assert any("voice mode" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- CLI flags


def test_parser_v33_flags() -> None:
    args = ja.build_parser().parse_args(
        ["--lang", "bho", "--tts", "piper", "--dashboard"]
    )
    assert args.lang == "bho"
    assert args.tts == "piper"
    assert args.dashboard is True
    defaults = ja.build_parser().parse_args([])
    assert defaults.lang is None
    assert defaults.tts == "auto"
    assert defaults.dashboard is False


# ------------------------------------------------------------- new files


def test_boot_script() -> None:
    path = os.path.join(REPO_ROOT, "android", "boot", "peter-boot.sh")
    assert os.path.isfile(path)
    # NOTE (P6 follow-up): no os.access(X_OK) assertion — see
    # test_shortcut_scripts_exist_and_parse: git tracks these
    # scripts as 100644, so the exec bit fails in every fresh clone.
    # A Termux bash shebang plus a clean `bash -n` parse is what
    # makes the script runnable where it runs.
    text = open(path, encoding="utf-8").read()
    assert text.startswith("#!/data/data/com.termux/files/usr/bin/bash")
    result = subprocess.run(["bash", "-n", path], capture_output=True)
    assert result.returncode == 0
    assert "~/.termux/boot/" in text
    assert "--wake-word" not in text.split("Add --wake-word")[0]  # off by default
    assert "termux-notification" in text  # he knows Peter is listening
    assert "rm ~/.termux/boot/peter-boot.sh" in text  # disable step


def test_record_hotword_samples_script() -> None:
    path = os.path.join(
        REPO_ROOT, "android", "scripts", "record_hotword_samples.sh"
    )
    assert os.path.isfile(path)
    # NOTE (P6 follow-up): no os.access(X_OK) assertion — see
    # test_boot_script above for why.
    text = open(path, encoding="utf-8").read()
    assert text.startswith("#!/data/data/com.termux/files/usr/bin/bash")
    result = subprocess.run(["bash", "-n", path], capture_output=True)
    assert result.returncode == 0
    assert "termux-microphone-record" in text
    assert "peter-hotword-samples" in text
    assert "train_hotword.py" in text

"""Tests for the v3.3.0 laptop features.

Run:  python -m pytest tests/test_v33.py -q
No microphone, speaker, internet or downloaded models needed: the
hotword and voiceprint tests use synthetic audio and stub embeddings.
The real Piper voice and WeSpeaker model are validated live by the
builder, not here.
"""

import datetime
import json
import os
import time
import urllib.request

import pytest

import main as main_module
from peter import skills, skills_study
from peter.assistant import Assistant
from peter.config import Config
from peter.contacts import find_contacts, load_contacts, parse_contact_call
from peter.dashboard import collect_dashboard, render_dashboard, serve_in_background
from peter.deadlines import (
    add_deadline,
    exam_countdown,
    parse_date,
    parse_deadline,
    set_exam,
    upcoming_deadlines,
)
from peter.expenses import (
    add_expense,
    delete_expense,
    expense_summary,
    expenses_month,
    expenses_on,
    parse_expense,
    total,
)
from peter.features import format_date_bhojpuri, format_time_bhojpuri, translate_bhojpuri
from peter.hotword import HotwordDetector, save_hotword_onnx, train_hotword_model
from peter.piper_tts import PiperSpeaker, find_voice_model
from peter.strings import STRINGS, get
from peter.study import Pomodoro, pomodoros_today, record_pomodoro
from peter.suggest import suggest_command
from peter.sync import build_sync_data, merge_deadline_lists, merge_expense_lists
from peter.voiceprint import Voiceprint, compute_fbank, cosine_similarity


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
        return get(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        return ""

    def offline_recognizer(self):
        return None


# ------------------------------------------------------------- did-you-mean


def test_suggest_typo_time() -> None:
    commands = [("time", "Tell the time"), ("weather", "Tell the weather")]
    assert suggest_command("tine", commands) == "time"


def test_suggest_typo_weather() -> None:
    commands = [("time", "Tell the time"), ("weather", "Tell the weather")]
    assert suggest_command("wether", commands) == "weather"


def test_suggest_phrase_typo() -> None:
    commands = [("set a timer", "Set a timer"), ("time", "Tell the time")]
    assert suggest_command("set a timr", commands) == "set a timer"


def test_suggest_nothing_close() -> None:
    commands = [("time", "Tell the time"), ("weather", "Tell the weather")]
    assert suggest_command("xqzwkj", commands) is None
    assert suggest_command("", commands) is None


def test_suggest_no_generic_word_misfire() -> None:
    # b24/b26 (30 Nov 2026): a lone "tell"/"how" exactly matched a
    # token in a command phrase ("tell me about me", "how many
    # words") and suggested it confidently. Generic function words
    # must not drive the word-level match; typo correction still
    # works on content words.
    commands = [("tell me about me", "About me"),
                ("how many words", "Count words"),
                ("time", "Tell the time"),
                ("weather", "Tell the weather")]
    assert suggest_command("today ki date tell", commands) is None
    assert suggest_command("5 plus 3 how much", commands) is None
    assert suggest_command("tine", commands) == "time"
    assert suggest_command("wether", commands) == "weather"


def test_assistant_executes_corrected_typo(tmp_path, capsys) -> None:
    # PETER 5.0 Phase 3, task 3.3: a high-confidence fuzzy match
    # now EXECUTES the skill instead of suggesting it, so "tine"
    # runs the time skill (the old test asserted a "did you mean"
    # suggestion). The suggestion path itself is still covered by
    # test_three_step_recovery_escalates (gibberish -> unknown).
    import re

    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    assistant.handle("tine")
    out = capsys.readouterr().out
    assert re.search(r"\d{1,2}:\d{2}\s*(am|pm)", out.lower())
    assert "did not understand" not in out.lower()


def test_assistant_unknown_when_nothing_close(tmp_path, capsys) -> None:
    # The LLM is off on purpose: this test is about the unknown-input
    # recovery path ("did not understand"), not about the model. With
    # a model present (downloaded in Phase 2, ~/.peter/models/), the
    # same input reaches the real LLM instead and the reply text is
    # whatever the model generates — the test would then depend on
    # the machine, not on the code.
    config = Config.load(None)
    config.llm_enabled = False
    assistant = Assistant(config, str(tmp_path), text_mode=True)
    assistant.handle("xqzwkj")
    out = capsys.readouterr().out
    assert "did not understand" in out.lower()


# ------------------------------------------------------------- contacts


def test_parse_contact_call() -> None:
    assert parse_contact_call("call mom") == "mom"
    assert parse_contact_call("mom ko call karo") == "mom"
    assert parse_contact_call("call") is None
    assert parse_contact_call("call 9876543210") is None


def test_find_contacts_fuzzy(tmp_path) -> None:
    path = tmp_path / "contacts.json"
    path.write_text(json.dumps([
        {"name": "Mom", "number": "+91 11111 11111"},
        {"name": "Papa", "number": "+91 22222 22222"},
    ]))
    contacts = load_contacts(str(path))
    assert len(find_contacts("mom", contacts)) == 1
    assert find_contacts("mummy", contacts) == []
    assert find_contacts("momm", contacts)[0]["name"] == "Mom"


def test_call_contact_handler(tmp_path) -> None:
    (tmp_path / "contacts.json").write_text(json.dumps([
        {"name": "Mom", "number": "+91 11111 11111"},
    ]))
    ctx = _Ctx(str(tmp_path))
    skills.call_contact(ctx, "call mom")
    assert any("11111" in line for line in ctx.said)


def test_call_contact_no_match(tmp_path) -> None:
    (tmp_path / "contacts.json").write_text(json.dumps([
        {"name": "Mom", "number": "+91 11111 11111"},
    ]))
    ctx = _Ctx(str(tmp_path))
    skills.call_contact(ctx, "call raju")
    assert any("couldn't find" in line.lower() or "not find" in line.lower() for line in ctx.said)


def test_call_contact_empty_file(tmp_path) -> None:
    ctx = _Ctx(str(tmp_path))
    skills.call_contact(ctx, "call mom")
    assert any("contacts file is empty" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- SMS (laptop)


def test_sms_not_on_laptop(tmp_path) -> None:
    ctx = _Ctx(str(tmp_path))
    skills.sms_laptop(ctx, "read my messages")
    assert any("phone" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- expenses


def test_parse_expense() -> None:
    assert parse_expense("kharcha 100 chai") == (100.0, "chai")
    assert parse_expense("100 rupay kharcha likh lo") == (100.0, "")
    assert parse_expense("aaj ka kharcha") is None


def test_expense_add_today_month_summary(tmp_path) -> None:
    path = str(tmp_path / "expenses.json")
    assert add_expense(path, 100, "chai") is not None
    assert add_expense(path, 50, "samosa") is not None
    assert total(expenses_on(path)) == 150.0
    assert total(expenses_month(path)) == 150.0
    summary = expense_summary(path)
    assert summary["today"] == 150.0
    assert summary["by_note"] == {"chai": 100.0, "samosa": 50.0}


def test_expense_delete_by_index(tmp_path) -> None:
    path = str(tmp_path / "expenses.json")
    add_expense(path, 100, "chai")
    add_expense(path, 50, "samosa")
    assert delete_expense(path, 0) is not None
    assert total(expenses_on(path)) == 50.0
    assert delete_expense(path, 99) is None


def test_expense_handler_flow(tmp_path) -> None:
    ctx = _Ctx(str(tmp_path))
    skills.expenses_handler(ctx, "kharcha 100 chai")
    assert any("100" in line and "chai" in line for line in ctx.said)
    skills.expenses_handler(ctx, "aaj ka kharcha")
    assert any("150" not in line for line in ctx.said)  # today total is 100
    assert any("100" in line for line in ctx.said)
    skills.expenses_handler(ctx, "kharcha summary")
    assert any("chai" in line for line in ctx.said)
    skills.expenses_handler(ctx, "kharcha delete 100")
    assert any("deleted" in line.lower() for line in ctx.said)
    skills.expenses_handler(ctx, "aaj ka kharcha")
    assert any("0" in line for line in ctx.said)


# ------------------------------------------------------------- deadlines + exam


def test_parse_date() -> None:
    today = datetime.date(2026, 11, 29)
    assert parse_date("10 december", today) == datetime.date(2026, 12, 10)
    assert parse_date("10 dec", today) == datetime.date(2026, 12, 10)
    assert parse_date("2026-12-10", today) == datetime.date(2026, 12, 10)
    assert parse_date("10/12/2026", today) == datetime.date(2026, 12, 10)
    assert parse_date("tomorrow", today) == datetime.date(2026, 11, 30)
    assert parse_date("kal", today) == datetime.date(2026, 11, 30)
    assert parse_date("no date here", today) is None


def test_parse_date_past_day_without_year_rolls_to_next_year() -> None:
    # Phase 6: ``parse_date("5 december")`` with today 10 Dec 2026 used to
    # raise UnboundLocalError (``month`` vs ``month_num``) when rolling the
    # already-passed day into next year. It must return 5 Dec 2027.
    today = datetime.date(2026, 12, 10)
    assert parse_date("5 december", today) == datetime.date(2027, 12, 5)
    assert parse_date("1 january", today) == datetime.date(2027, 1, 1)


def test_parse_deadline() -> None:
    # Phase 21: pin ``today`` — a bare day means its next occurrence,
    # so asserting a fixed year against the real clock broke CI the
    # day after 10 Dec 2026 (the date rolled to 2027-12-10).
    subject, date = parse_deadline(
        "assignment dbms 10 december note rakhna",
        today=datetime.date(2026, 11, 29),
    )
    assert subject == "dbms"
    assert date == datetime.date(2026, 12, 10)
    subject, date = parse_deadline(
        "assignment dbms 10 december note rakhna",
        today=datetime.date(2026, 12, 11),
    )
    assert date == datetime.date(2027, 12, 10)
    assert parse_deadline("assignment") is None


def test_deadline_add_and_upcoming(tmp_path) -> None:
    path = str(tmp_path / "deadlines.json")
    add_deadline(path, "dbms", datetime.date(2026, 12, 10))
    upcoming = upcoming_deadlines(path, today=datetime.date(2026, 11, 29))
    assert len(upcoming) == 1
    assert upcoming[0]["subject"] == "dbms"
    assert upcoming[0]["days_left"] == 11


def test_exam_countdown(tmp_path) -> None:
    path = str(tmp_path / "deadlines.json")
    assert exam_countdown(path) is None
    set_exam(path, datetime.date(2026, 12, 15))
    result = exam_countdown(path, today=datetime.date(2026, 11, 29))
    assert result["days_left"] == 16
    assert result["subject"] == "exam"


def test_deadline_handlers(tmp_path, monkeypatch) -> None:
    # Phase 21: pin the handlers' clock. Bare dates mean their next
    # occurrence, so against the real calendar "10 december" rolled
    # to 2027 on 11 Dec 2026, fell outside the 14-day upcoming
    # window, and the list came back empty in CI. The wrappers call
    # the real functions with a fixed reference day.
    today = datetime.date(2026, 11, 29)
    monkeypatch.setattr(
        skills_study, "parse_deadline",
        lambda text, _real=parse_deadline: _real(text, today=today),
    )
    monkeypatch.setattr(
        skills_study, "parse_date",
        lambda text, _real=parse_date: _real(text, today),
    )
    monkeypatch.setattr(
        skills_study, "upcoming_deadlines",
        lambda path, store=None, _real=upcoming_deadlines: _real(
            path, today=today, store=store
        ),
    )
    monkeypatch.setattr(
        skills_study, "exam_countdown",
        lambda path, store=None, _real=exam_countdown: _real(
            path, today=today, store=store
        ),
    )
    ctx = _Ctx(str(tmp_path))
    skills.deadline_add(ctx, "assignment dbms 10 december note rakhna")
    assert any("dbms" in line for line in ctx.said)
    skills.deadline_list(ctx, "my deadlines")
    assert any("dbms" in line for line in ctx.said)
    # "my deadlines" must LIST, not try to add a deadline (it contains
    # the "deadline" keyword too, and deadline_add is registered first).
    skills.deadline_add(ctx, "my deadlines")
    assert any("dbms" in line for line in ctx.said[-1:])
    skills.deadline_add(ctx, "deadlines")
    assert any("dbms" in line for line in ctx.said[-1:])
    skills.exam_set(ctx, "mera exam 15 december")
    assert any("2026-12-15" in line for line in ctx.said)
    # "exam on <date>" must reach exam_set, not fall through to unknown.
    assert skills.find_handler("exam on 15 january") is skills.exam_set
    assert skills.find_handler("exam countdown") is skills.exam_countdown_handler
    skills.exam_countdown_handler(ctx, "exam countdown")
    assert any("exam" in line.lower() for line in ctx.said)


def test_hotword_detector_finds_repo_model(tmp_path) -> None:
    # The shipped model lives in models/ next to the code; the
    # Assistant must pass project_root or it is never found.
    # The decoded models/hey-peter.onnx is a gitignored build
    # artefact — only the base64 text (models/hey-peter.onnx.b64)
    # ships in a clone — so a fresh clone has no decoded model to
    # find. Skip there instead of failing; never commit a decoded
    # .onnx into the repo to satisfy this test.
    from peter.hotword import find_model

    if not os.path.isfile(os.path.join(".", "models", "hey-peter.onnx")):
        pytest.skip(
            "decoded models/hey-peter.onnx is a gitignored build "
            "artefact, absent in a fresh clone"
        )
    assert find_model(project_root=".") is not None
    assert find_model(project_root=".").endswith("hey-peter.onnx")


# ------------------------------------------------------------- study mode


def test_pomodoro_records_a_session(tmp_path) -> None:
    path = str(tmp_path / "study.json")
    done = []
    pom = Pomodoro(path, on_focus_done=lambda: done.append("focus"),
                   on_break_done=lambda: done.append("break"),
                   focus_seconds=1, break_seconds=1)
    assert pom.start() is True
    assert pom.start() is False  # already running
    time.sleep(1.5)
    assert pomodoros_today(path) == 1
    assert done == ["focus"]
    time.sleep(1.2)
    assert done == ["focus", "break"]
    assert pom.state == "done"


def test_pomodoro_stop(tmp_path) -> None:
    path = str(tmp_path / "study.json")
    pom = Pomodoro(path, focus_seconds=60, break_seconds=60)
    pom.start()
    pom.stop()
    assert pom.state == "idle"
    assert pomodoros_today(path) == 0


def test_record_pomodoro_counts_today(tmp_path) -> None:
    path = str(tmp_path / "study.json")
    assert record_pomodoro(path) == 1
    assert record_pomodoro(path) == 2
    assert pomodoros_today(path) == 2


def test_study_handlers(tmp_path) -> None:
    ctx = _Ctx(str(tmp_path))
    skills.study_mode(ctx, "study mode")
    assert any("25" in line for line in ctx.said)
    assert ctx._pomodoro.state == "focus"
    skills.study_mode(ctx, "study mode")
    assert any("already" in line.lower() for line in ctx.said)
    ctx._pomodoro.stop()
    skills.study_today(ctx, "pomodoro")
    assert any("0" in line for line in ctx.said)


# ------------------------------------------------------------- Bhojpuri


def test_translate_bhojpuri() -> None:
    assert "time" in translate_bhojpuri("time ka ba")
    assert "hello" in translate_bhojpuri("ka haal ba")
    assert "expense" in translate_bhojpuri("kharcha 100")


def test_bhojpuri_time_and_date() -> None:
    moment = datetime.datetime(2026, 11, 29, 17, 21)  # a Sunday evening
    assert format_time_bhojpuri(moment) == "shaam 5:21"
    assert format_date_bhojpuri(moment) == "Ravivaar, 29 November 2026"


def test_bhojpuri_strings_parity() -> None:
    assert set(STRINGS["en"]) == set(STRINGS["hi"]) == set(STRINGS["bho"])
    assert get("did_you_mean", "bho", suggestion="time").startswith("Ka tohar matlab")
    assert get("greet", "bho", part="Suprabhat", name="Alex", assistant="Peter")


def test_language_switch_handler(tmp_path) -> None:
    ctx = _Ctx(str(tmp_path))
    skills.switch_bhojpuri(ctx, "bhojpuri")
    assert ctx.lang == "bho"
    assert ctx.config.language == "bho-IN"
    assert ctx.config.recognition_language == "hi-IN"
    skills.switch_hindi(ctx, "speak hindi")
    assert ctx.lang == "hi"
    assert ctx.config.recognition_language == ""


def test_assistant_bhojpuri_mode(tmp_path, capsys) -> None:
    config = Config.load(None)
    config.language = "bho-IN"
    assistant = Assistant(config, str(tmp_path), text_mode=True)
    assert assistant.lang == "bho"
    assert assistant.config.recognition_language == "hi-IN"
    assistant.handle("time ka ba")
    out = capsys.readouterr().out
    assert "bajal ba" in out or "shaam" in out or "subah" in out or "dopahar" in out or "raat" in out


# ------------------------------------------------------------- hotword


def _sine_clip(freq=440.0, seconds=1.0):
    import numpy as np

    t = np.linspace(0, seconds, int(16000 * seconds), endpoint=False)
    return (0.5 * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)


def test_hotword_detector_without_model(tmp_path) -> None:
    detector = HotwordDetector(project_root=str(tmp_path))
    assert detector.available() is False
    assert detector.score(b"\x00" * 3200) == 0.0
    assert detector.is_wake_word(b"\x00" * 3200) is False


def test_hotword_train_save_and_load(tmp_path) -> None:
    pytest.importorskip("openwakeword")
    pytest.importorskip("sklearn")
    # save_hotword_onnx writes the model with the `onnx` package —
    # without it the save step cannot run. A half-broken `onnx`
    # install raises AttributeError on import (ml_dtypes ABI), not
    # ImportError, so the gate skips on both.
    try:
        import onnx  # noqa: F401
    except (ImportError, AttributeError):
        pytest.skip("the 'onnx' package is missing or unusable here")
    positives = [_sine_clip(440.0), _sine_clip(523.0), _sine_clip(392.0)]
    negatives = [_sine_clip(120.0), _sine_clip(180.0), _sine_clip(90.0)]
    weights = train_hotword_model(positives, negatives)
    assert weights is not None
    assert "coefs" in weights and "intercepts" in weights
    out_path = str(tmp_path / "hey-peter.onnx")
    assert save_hotword_onnx(weights, out_path) is True
    detector = HotwordDetector(model_path=out_path)
    assert detector.available() is True
    # A 2-second clip scores a real float in [0, 1]; silence scores low.
    score = detector.score(_sine_clip(440.0, seconds=2).tobytes())
    assert 0.0 <= score <= 1.0
    assert isinstance(detector.is_wake_word(_sine_clip(440.0, seconds=2).tobytes()), bool)


# ------------------------------------------------------------- Piper


def test_piper_unavailable_without_model(monkeypatch, tmp_path) -> None:
    # Hermetic: the fallback searches ~/.peter/piper, where the real
    # Hindi voice now lives (Phase 4). Point it at the empty tmp dir
    # and clear any env override so "no model" really means no model.
    monkeypatch.setattr("peter.piper_tts.VOICE_DIR", str(tmp_path))
    monkeypatch.delenv("PETER_PIPER_VOICE", raising=False)
    assert find_voice_model("hi", project_root=str(tmp_path)) is None
    speaker = PiperSpeaker(lang="hi", project_root=str(tmp_path))
    assert speaker.available() is False
    assert speaker.synthesize_wav("namaste") is None


# ------------------------------------------------------------- dashboard


def test_dashboard_renders_and_serves(tmp_path):
    def getter(key):
        return {
            "language": "en",
            "battery": "82%",
            "reminders": [{"time": "07:00", "task": "study"}],
            "expenses": [{"date": "2026-11-29", "note": "chai", "amount": 100}],
            "deadlines": [{"subject": "dbms", "date": "2026-12-10", "days_left": 11}],
            "history": [{"time": "2026-11-29 07:00", "command": "time"}],
            "month_total": 100,
        }.get(key)

    data = collect_dashboard(getter)
    page = render_dashboard(data)
    assert "Peter" in page and "chai" in page and "dbms" in page
    server, url = serve_in_background(getter, port=0)
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            assert resp.status == 200
            assert "Peter" in resp.read().decode("utf-8")
        with pytest.raises(Exception):
            urllib.request.urlopen(url + "nope", timeout=5)
    finally:
        server.shutdown()
        server.server_close()


def test_assistant_dashboard_url(tmp_path) -> None:
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    url = assistant.start_web_dashboard()
    assert url.startswith("http://127.0.0.1:")
    assert assistant.start_web_dashboard() == url  # second call reuses it
    with urllib.request.urlopen(url, timeout=5) as resp:
        assert resp.status == 200
    assistant._dashboard_server.shutdown()
    assistant._dashboard_server.server_close()


def test_web_dashboard_handler(tmp_path) -> None:
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    skills.web_dashboard(assistant, "web dashboard")
    assistant._dashboard_server.shutdown()
    assistant._dashboard_server.server_close()


# ------------------------------------------------------------- voiceprint


def test_fbank_shape() -> None:
    import numpy as np

    pcm = (np.random.default_rng(0).normal(0, 1000, 16000).astype(np.int16)).tobytes()
    features = compute_fbank(pcm)
    assert features.ndim == 2
    assert features.shape[1] == 80
    assert features.shape[0] > 10


def test_cosine_similarity() -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


def test_voiceprint_stub_enroll_and_verify():
    def embed_fn(pcm):
        # Same "speaker" for every sample: a fixed unit vector.
        return [1.0, 0.0, 0.0]

    vp = Voiceprint(embed_fn=embed_fn)
    assert vp.available() is True
    assert vp.backend == "stub"
    embedding = vp.enroll([b"\x00" * 3200] * 3)
    assert embedding is not None
    matched, score = vp.verify(b"\x00" * 3200, embedding)
    assert matched is True
    assert score == pytest.approx(1.0)
    # A different stored voice does not match.
    matched, _ = vp.verify(b"\x00" * 3200, [0.0, 1.0, 0.0])
    assert matched is False


def test_voiceprint_without_model() -> None:
    vp = Voiceprint(model_path="/nonexistent/model.onnx")
    assert vp.available() is False
    assert vp.enroll([b"\x00" * 3200]) is None


def test_check_speaker_allows_when_not_enrolled(tmp_path) -> None:
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    assert assistant.check_speaker() is True


def test_check_speaker_fails_closed_when_enrolled_no_model(tmp_path) -> None:
    import json as _json

    (tmp_path / "voiceprint.json").write_text(
        _json.dumps({"embedding": [1.0] + [0.0] * 255, "samples": 3})
    )
    assistant = Assistant(Config.load(None), str(tmp_path), text_mode=True)
    assert assistant.check_speaker() is False


# ------------------------------------------------------------- sync (v3.3.0)


def test_sync_build_includes_expenses_and_deadlines() -> None:
    payload = build_sync_data(
        {}, [], [], expenses=[{"amount": 100}], deadlines=[{"subject": "dbms"}]
    )
    assert payload["expenses"] == [{"amount": 100}]
    assert payload["deadlines"] == [{"subject": "dbms"}]


def test_sync_merge_lists_dedupes() -> None:
    local = [{"date": "2026-11-29", "time": "07:00", "amount": 100, "note": "chai"}]
    merged, added = merge_expense_lists(
        local, [{"date": "2026-11-29", "time": "07:00", "amount": 100, "note": "chai"},
                {"date": "2026-11-29", "time": "08:00", "amount": 50, "note": "samosa"}]
    )
    assert added == 1
    assert len(merged) == 2
    local_dl = [{"subject": "dbms", "date": "2026-12-10", "kind": "assignment"}]
    merged_dl, added_dl = merge_deadline_lists(
        local_dl, [{"subject": "dbms", "date": "2026-12-10", "kind": "assignment"}]
    )
    assert added_dl == 0
    assert len(merged_dl) == 1


# ------------------------------------------------------------- CLI + config


def test_main_parser_v33_flags() -> None:
    args = main_module.build_parser().parse_args(
        ["--lang", "bho", "--tts", "piper", "--dashboard"]
    )
    assert args.lang == "bho"
    assert args.tts == "piper"
    assert args.dashboard is True


def test_config_tts_engine_default() -> None:
    config = Config.load(None)
    assert config.tts_engine == "auto"
    assert config.recognition_language == ""

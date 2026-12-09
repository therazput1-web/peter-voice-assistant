"""Tests for the Android (Termux) Peter v3.4.0 features.

Run:  python -m pytest tests/test_android_v34.py -q
No Termux, microphone, internet or downloaded models needed: HTTP,
Termux commands, GPS/SMS and IMAP are all faked or stubbed. Anything
needing the real phone (live train data, real SMS sending, real GPS,
real Gmail login, real Telegram token) is stub-tested here and marked
as needing his setup on first run in android/README.md.

Phone numbers in these tests are fake patterns (11111/22222), never
real numbers; SMS bodies are fake text; the PNR used is the placeholder
1234567890, never a real PNR.
"""

import datetime
import imaplib
import json
import os
import sys
import time
import urllib.request

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
FAKE_PNR = "1234567890"
FAKE_NUMBER = "1111111111"


class FakeCtx:
    """Minimal handler context (say/ask/lang + v3.4.0 attributes)."""

    def __init__(self, lang="en", answers=None):
        self.lang = lang
        self.tts_lang = "hi-IN" if lang in ("hi", "bho") else "en-IN"
        self.tts_choice = "auto"
        self.said = []
        self.said_private = []
        self.asked = []
        self.answers = list(answers or [])
        self.text_mode = True
        self.wake_word = False
        self.nudges_enabled = True
        self.battery_saver = False
        self._last_fired = None
        self._last_ocr_text = None
        self._quiz = None
        self.context = None
        self.telegram_started = False
        self.telegram_stopped = False

    def _msg(self, key, **kwargs):
        return ja.msg(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def say_private(self, text):
        self.said_private.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def set_battery_saver(self, on):
        self.battery_saver = bool(on)
        if on:
            self.wake_word = False
            self.nudges_enabled = False

    def start_telegram(self):
        self.telegram_started = True
        return True

    def stop_telegram(self):
        self.telegram_stopped = True


def _bank(tmp_path):
    quiz_dir = tmp_path / "quiz"
    quiz_dir.mkdir()
    (quiz_dir / "dbms.json").write_text(json.dumps([
        {"q": "What does DBMS stand for?",
         "options": ["Database Management System",
                     "Data Backup Management Service",
                     "Database Machine System",
                     "Data Base Modern Software"],
         "answer": 0, "explain": "DBMS is Database Management System."},
        {"q": "Which SQL command fetches data?",
         "options": ["GET", "FETCH", "SELECT", "SHOW"],
         "answer": 2, "explain": "SELECT fetches data."},
    ]))
    return str(quiz_dir)


class _FakeResponse:
    """urlopen stub: returns canned JSON bytes."""

    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


# ------------------------------------------------------------- version + flags


def test_version_is_3_8_0():
    assert ja.__version__ == "3.8.1"


def test_parser_v34_flags():
    args = ja.build_parser().parse_args(["--telegram", "--battery-saver"])
    assert args.telegram is True
    assert args.battery_saver is True
    defaults = ja.build_parser().parse_args([])
    assert defaults.telegram is False
    assert defaults.battery_saver is False


def test_new_string_keys_in_all_languages():
    for key in ("train_no_key", "quiz_how", "ocr_no_tesseract", "sos_sent",
                "alarm_daily_set", "habit_added", "diary_empty", "nudges_off",
                "telegram_no_token", "youtube_no_key", "gmail_no_creds",
                "battery_saver_on", "followup_no_last", "snooze_set",
                "diary_expenses", "quiz_which_subject"):
        assert key in ja.STRINGS["en"]
        assert key in ja.STRINGS["hi"]
        assert key in ja.STRINGS["bho"]


# ------------------------------------------------------------- train


def test_parse_pnr_status():
    data = {
        "response_code": 200, "pnr": FAKE_PNR,
        "train": {"name": "Lichchivi Exp", "number": "14006"},
        "from_station": {"name": "Anand Vihar"},
        "to_station": {"name": "Muzaffarpur"},
        "doj": "18-12-2026", "chart_prepared": False,
        "passengers": [{"booking_status": "CNF", "current_status": "CNF"}],
    }
    status = ja.parse_pnr_status(data)
    assert status["train_name"] == "Lichchivi Exp"
    assert status["passengers"][0]["current"] == "CNF"
    lines = ja.pnr_reply_lines(status)
    assert any("Lichchivi" in line for line in lines)
    assert ja.parse_pnr_status({"response_code": 404, "pnr": FAKE_PNR}) is None
    assert ja.parse_pnr_status({"pnr": "123"}) is None


def test_parse_live_status():
    data = {"response_code": 200,
            "train": {"name": "Lichchivi Exp", "number": "14006"},
            "position": "Train is at Gorakhpur",
            "current_station": {"name": "Gorakhpur"}}
    status = ja.parse_live_status(data)
    assert status["position"] == "Train is at Gorakhpur"
    assert ja.parse_live_status({"train": {}}) is None


def test_fetch_pnr_status_fake_http(monkeypatch):
    payload = {"response_code": 200, "pnr": FAKE_PNR,
               "train": {"name": "Lichchivi Exp", "number": "14006"},
               "from_station": {"name": "Anand Vihar"},
               "to_station": {"name": "Muzaffarpur"},
               "doj": "18-12-2026", "chart_prepared": False,
               "passengers": [{"booking_status": "CNF",
                               "current_status": "CNF"}]}
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **k: _FakeResponse(payload)
    )
    status = ja.fetch_pnr_status(FAKE_PNR, "fake-key")
    assert status["train_no"] == "14006"
    assert ja.fetch_pnr_status(FAKE_PNR, "") is None


def test_my_train_save_load(tmp_path, monkeypatch):
    path = str(tmp_path / "my_train.json")
    monkeypatch.setattr(ja, "MY_TRAIN_PATH", path)
    saved = ja.save_my_train(path, pnr=FAKE_PNR)
    assert saved["pnr"] == FAKE_PNR
    assert ja.load_my_train(path)["pnr"] == FAKE_PNR
    assert ja.save_my_train(path, pnr="123") == {"pnr": FAKE_PNR}  # bad PNR ignored
    saved = ja.save_my_train(path, train_no="14006")
    assert saved["train_no"] == "14006"


def test_train_handler_saves_pnr(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "MY_TRAIN_PATH", str(tmp_path / "my_train.json"))
    ctx = FakeCtx()
    ja.train_status(ctx, f"my train pnr {FAKE_PNR}")
    assert any(FAKE_PNR in line for line in ctx.said)
    assert ja.load_my_train(str(tmp_path / "my_train.json"))["pnr"] == FAKE_PNR


def test_train_handler_needs_key(tmp_path, monkeypatch):
    monkeypatch.delenv("PETER_TRAIN_API_KEY", raising=False)
    monkeypatch.setattr(ja, "BASE_DIR", str(tmp_path))
    ctx = FakeCtx()
    ja.train_status(ctx, f"pnr status {FAKE_PNR}")
    assert any("API key" in line for line in ctx.said)


def test_train_handler_fetches_with_fake_http(monkeypatch):
    payload = {"response_code": 200, "pnr": FAKE_PNR,
               "train": {"name": "Lichchivi Exp", "number": "14006"},
               "from_station": {"name": "Anand Vihar"},
               "to_station": {"name": "Muzaffarpur"},
               "doj": "18-12-2026", "chart_prepared": True,
               "passengers": [{"booking_status": "CNF",
                               "current_status": "CNF"}]}
    monkeypatch.setenv("PETER_TRAIN_API_KEY", "fake-key")
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **k: _FakeResponse(payload)
    )
    ctx = FakeCtx()
    ja.train_status(ctx, f"pnr status {FAKE_PNR}")
    assert any("Lichchivi" in line for line in ctx.said)


# ------------------------------------------------------------- quiz


def test_quiz_bank_and_matching(tmp_path):
    quiz_dir = _bank(tmp_path)
    assert ja.list_subjects(quiz_dir) == ["dbms"]
    bank = ja.load_bank("dbms", quiz_dir)
    assert len(bank) == 2
    assert ja.load_bank("nope", quiz_dir) == []
    question = bank[0]
    assert ja.check_answer(question, "a") is True
    assert ja.check_answer(question, "1") is True
    assert ja.check_answer(question, "Database Management System") is True
    assert ja.check_answer(question, "database management") is True
    # "c" is neither the right letter nor in the correct answer text
    # (the laptop's loose matcher also accepts a substring, so "b"
    # would match "database" — same quirk as peter/quiz.py).
    assert ja.check_answer(question, "c") is False
    assert ja.check_answer(question, "2") is False
    assert ja.check_answer(bank[1], "c") is True
    assert ja.check_answer(bank[1], "3") is True
    assert ja.check_answer(bank[1], "select") is True
    assert ja.check_answer(question, "") is False


def test_quiz_session_flow(tmp_path):
    bank = ja.load_bank("dbms", _bank(tmp_path))
    session = ja.QuizSession("dbms", bank)
    assert session.total == 2
    assert session.finished is False
    assert session.answer("a")[0] is True
    assert session.answer("b")[0] is False
    assert session.finished is True
    assert session.score == 1
    assert session.score_line() == "1 out of 2"


def test_quiz_handler_full_run(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "QUIZ_DIR", _bank(tmp_path))
    ctx = FakeCtx(answers=["a", "c"])
    ja.quiz_mode(ctx, "quiz me on dbms")
    assert ctx.said.count("Correct!") == 2
    assert any("Quiz over" in line and "2" in line for line in ctx.said)


def test_quiz_handler_stop_and_banao(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "QUIZ_DIR", _bank(tmp_path))
    ctx = FakeCtx(answers=["stop"])
    ja.quiz_mode(ctx, "quiz me on dbms")
    assert any("Quiz stopped" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.quiz_mode(ctx, "quiz banao python")
    assert any("quiz/python.json" in line for line in ctx.said)


def test_quiz_handler_no_bank(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setattr(ja, "QUIZ_DIR", str(empty))
    ctx = FakeCtx(answers=["dbms"])
    ja.quiz_mode(ctx, "quiz")
    assert any("don't have questions" in line for line in ctx.said)


def test_quiz_not_exam_prep():
    assert ja.find_handler("exam prep") is not ja.quiz_mode
    assert ja.find_handler("quiz me on dbms") is ja.quiz_mode


# ------------------------------------------------------------- OCR


def test_ocr_image_fake_runner(tmp_path):
    path = tmp_path / "note.jpg"
    path.write_bytes(b"fake image")
    assert ja.ocr_image(
        str(path), runner=lambda args, timeout=60: (True, "  hello   world\n")
    ) == "hello world"
    assert ja.ocr_image(
        str(path), runner=lambda args, timeout=60: (False, "")
    ) is None
    assert ja.ocr_image(str(tmp_path / "missing.jpg")) is None


def test_latest_photo_and_find_image(tmp_path):
    camera = tmp_path / "camera"
    camera.mkdir()
    old = camera / "IMG_001.jpg"
    new = camera / "IMG_002.jpg"
    old.write_bytes(b"x")
    time.sleep(0.05)
    new.write_bytes(b"x")
    (camera / "notes.txt").write_text("not an image")
    assert ja.latest_photo([str(camera)]) == str(new)
    assert ja.find_image_file("IMG_001", [str(tmp_path)]) == str(old)
    assert ja.find_image_file("nope", [str(tmp_path)]) is None
    assert ja.latest_photo([str(tmp_path / "missing")]) is None


def test_ocr_handler_no_tesseract(monkeypatch):
    monkeypatch.setattr(ja, "tesseract_available", lambda: False)
    ctx = FakeCtx()
    ja.ocr_photo(ctx, "read this photo")
    assert any("pkg install tesseract" in line for line in ctx.said)


def test_ocr_handler_reads_latest_photo(tmp_path, monkeypatch):
    camera = tmp_path / "camera"
    camera.mkdir()
    (camera / "IMG_001.jpg").write_bytes(b"x")
    monkeypatch.setattr(ja, "tesseract_available", lambda: True)
    monkeypatch.setattr(
        ja, "ocr_image", lambda path, lang="eng+hin", runner=None: "hello world"
    )
    monkeypatch.setattr(ja, "_photo_search_folders", lambda: [str(camera)])
    ctx = FakeCtx()
    ja.ocr_photo(ctx, "read this photo")
    assert ctx._last_ocr_text == "hello world"
    assert any("hello world" in line for line in ctx.said)


def test_ocr_translate_via_translate(monkeypatch):
    monkeypatch.setattr(
        urllib.request, "urlopen",
        lambda *a, **k: _FakeResponse(
            {"responseData": {"translatedText": "namaste duniya"}}),
    )
    ctx = FakeCtx()
    ctx._last_ocr_text = "hello world"
    ja.translate(ctx, "translate karo")
    assert any("namaste duniya" in line for line in ctx.said)
    ctx = FakeCtx()  # no photo text yet -> normal translate help
    ja.translate(ctx, "translate karo")
    assert any("translate" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- SOS


def test_sos_parse_save_load(tmp_path):
    path = str(tmp_path / "emergency_contact.json")
    assert ja.parse_emergency_contact("emergency contact mom 1111111111") == (
        "mom", "1111111111")
    assert ja.parse_emergency_contact("emergency contact") is None
    assert ja.save_emergency_contact(path, "mom", "1111111111") == {
        "name": "mom", "number": "1111111111"}
    assert ja.load_emergency_contact(path) == {
        "name": "mom", "number": "1111111111"}
    assert ja.save_emergency_contact(path, "mom", "123") is None
    assert ja.load_emergency_contact(str(tmp_path / "missing.json")) is None


def test_sos_routing_order():
    assert ja.find_handler("emergency contact mom 1111111111") is ja.sos_set_contact
    assert ja.find_handler("emergency") is ja.sos_emergency
    assert ja.find_handler("sos") is ja.sos_emergency


def _sos_run_cmd(seen):
    def fake_run_cmd(args, timeout=15):
        seen.append(args)
        if args[0] == "termux-location":
            return True, json.dumps({"latitude": 26.1, "longitude": 85.4})
        if args[0] == "termux-sms-send":
            return True, ""
        return False, "nope"
    return fake_run_cmd


def test_sos_handler_sends_with_location(tmp_path, monkeypatch):
    path = str(tmp_path / "emergency_contact.json")
    monkeypatch.setattr(ja, "SOS_PATH", path)
    ja.save_emergency_contact(path, "mom", FAKE_NUMBER)
    seen = []
    monkeypatch.setattr(ja, "run_cmd", _sos_run_cmd(seen))
    ctx = FakeCtx(answers=["yes"])
    ja.sos_emergency(ctx, "emergency")
    sms = [a for a in seen if a[0] == "termux-sms-send"]
    assert len(sms) == 1
    assert sms[0][2] == FAKE_NUMBER
    assert "maps.google.com" in sms[0][3]  # live location in the text
    assert any("Emergency SMS sent" in line for line in ctx.said)
    # The SMS text itself is never spoken back or logged via say().
    assert not any("EMERGENCY SOS" in line for line in ctx.said)


def test_sos_handler_abhi_skips_confirm(tmp_path, monkeypatch):
    path = str(tmp_path / "emergency_contact.json")
    monkeypatch.setattr(ja, "SOS_PATH", path)
    ja.save_emergency_contact(path, "mom", FAKE_NUMBER)
    seen = []
    monkeypatch.setattr(ja, "run_cmd", _sos_run_cmd(seen))
    ctx = FakeCtx()  # no answers: must not ask
    ja.sos_emergency(ctx, "emergency abhi bhejo")
    assert ctx.asked == []
    assert any(a[0] == "termux-sms-send" for a in seen)


def test_sos_handler_cancel_and_no_contact(tmp_path, monkeypatch):
    path = str(tmp_path / "emergency_contact.json")
    monkeypatch.setattr(ja, "SOS_PATH", path)
    ja.save_emergency_contact(path, "mom", FAKE_NUMBER)
    seen = []
    monkeypatch.setattr(ja, "run_cmd", _sos_run_cmd(seen))
    ctx = FakeCtx(answers=["no"])
    ja.sos_emergency(ctx, "emergency")
    assert not any(a[0] == "termux-sms-send" for a in seen)
    assert any("did not send" in line for line in ctx.said)
    ctx = FakeCtx()
    monkeypatch.setattr(ja, "SOS_PATH", str(tmp_path / "missing.json"))
    ja.sos_emergency(ctx, "emergency")
    assert any("don't have an emergency contact" in line for line in ctx.said)


# ------------------------------------------------------------- alarms


def test_daily_alarms_pure(tmp_path):
    path = str(tmp_path / "alarms.json")
    entry = ja.add_daily_alarm(path, 7, 0, "subah")
    assert entry["time"] == "07:00"
    assert ja.add_daily_alarm(path, 25, 0) is None
    assert [a["time"] for a in ja.list_alarms(path)] == ["07:00"]
    now = datetime.datetime(2026, 11, 30, 7, 0)
    alarms = ja.list_alarms(path)
    due = ja.due_alarms(alarms, now)
    assert len(due) == 1
    ja.mark_fired(alarms, due[0], "2026-11-30")
    assert ja.due_alarms(alarms, now) == []  # once per day
    assert ja.cancel_alarm(path, 7, 0) is True
    assert ja.cancel_alarm(path, 7, 0) is False
    assert ja.next_alarm_time(7, 0, now) == datetime.datetime(2026, 12, 1, 7, 0)


def test_set_alarm_delegates_daily_list_cancel(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "ALARMS_PATH", str(tmp_path / "alarms.json"))
    ctx = FakeCtx()
    ja.set_alarm(ctx, "roz subah 7 baje alarm")
    assert any("Daily alarm set for 07:00" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.set_alarm(ctx, "mere alarm dikhao")
    assert any("07:00" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.set_alarm(ctx, "alarm stop karo 7 baje")
    assert any("cancelled" in line.lower() for line in ctx.said)
    ctx = FakeCtx()
    ja.set_alarm(ctx, "alarm stop karo 7 baje")
    assert any("no daily alarm" in line.lower() for line in ctx.said)


def test_fire_due_alarms(tmp_path, monkeypatch, capsys):
    now = datetime.datetime.now()
    entry = {"time": now.strftime("%H:%M"), "label": "test alarm",
             "last_fired": ""}
    path = tmp_path / "alarms.json"
    path.write_text(json.dumps([entry]))
    monkeypatch.setattr(ja, "ALARMS_PATH", str(path))
    monkeypatch.setattr(ja, "run_cmd", lambda args, timeout=15: (True, ""))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    said = []
    assistant.say = said.append
    assistant._fire_due_alarms()
    assert any("Alarm" in line for line in said)
    assert assistant._last_fired == {"kind": "alarm", "text": "test alarm"}
    saved = json.loads(path.read_text())
    assert saved[0]["last_fired"] == now.strftime("%Y-%m-%d")


# ------------------------------------------------------------- habits + diary


def test_habits_pure(tmp_path):
    path = str(tmp_path / "habits.json")
    assert ja.add_habit(path, "exercise") is True
    assert ja.add_habit(path, "exercise") is False  # already exists
    day = datetime.date(2026, 11, 30)
    assert ja.mark_done(path, "exercise", day) == 1
    assert ja.mark_done(path, "exercise", day) == 1  # same day twice
    assert ja.mark_done(path, "exercise", day + datetime.timedelta(days=1)) == 2
    assert ja.mark_done(path, "nope", day) is None
    assert ja.done_on(path, day) == ["exercise"]
    assert ja.streaks_all(path, day + datetime.timedelta(days=1)) == {"exercise": 2}
    assert ja.streak(path, "exercise", day) == 1


def test_habit_handlers_and_order(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "HABITS_PATH", str(tmp_path / "habits.json"))
    assert ja.find_handler("habit list") is ja.habits_list
    assert ja.find_handler("habit exercise add karo") is ja.habit_add
    ctx = FakeCtx()
    ja.habit_add(ctx, "habit exercise add karo")
    assert any("Habit added: exercise" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.habit_add(ctx, "habit exercise add karo")
    assert any("already" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.habit_done(ctx, "aaj exercise ho gaya")
    assert any("streak is 1" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.habit_done(ctx, "aaj running ho gaya")
    assert any("don't have a habit called running" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.habits_list(ctx, "habit list")
    assert any("exercise" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.habits_streaks(ctx, "meri streak dikhao")
    assert any("exercise: 1" in line for line in ctx.said)


def test_habit_add_strips_leading_article(tmp_path, monkeypatch):
    """PETER 6.0 Phase 8 (Android mirror): a leading article is
    command phrasing, not part of the habit's name — "habit a
    reading add karo" stores "reading" and answers "Habit added:
    reading.", and "aaj a reading ho gaya" marks the same habit
    done. Stored name and display must agree.
    """
    monkeypatch.setattr(ja, "HABITS_PATH", str(tmp_path / "habits.json"))
    path = str(tmp_path / "habits.json")
    # Storage boundary: the article is dropped on write.
    assert ja.add_habit(path, "a reading") is True
    assert ja.list_habits(path) == ["reading"]
    assert ja.add_habit(path, "reading") is False  # already exists
    assert ja.add_habit(path, "the reading") is False
    assert ja.add_habit(path, "an") is False
    # Inner articles and one-word lookalikes are untouched.
    assert ja.add_habit(path, "read a book") is True
    assert ja.add_habit(path, "anxiety") is True
    assert ja.normalize_habit_name("ek yoga") == "yoga"
    assert ja.normalize_habit_name("एक योग") == "योग"
    assert ja.normalize_habit_name("a an the reading") == "reading"
    # Handler display agrees with storage, and mark-done resolves
    # the same name through the article form.
    ctx = FakeCtx()
    ja.habit_add(ctx, "habit the gym add karo")
    assert any("Habit added: gym" in line for line in ctx.said)
    assert "gym" in ja.list_habits(path)
    ctx = FakeCtx()
    ja.habit_done(ctx, "aaj a reading ho gaya")
    assert any("streak is 1" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.habit_done(ctx, "aaj the gym ho gaya")
    assert any("streak is 1" in line for line in ctx.said)


def test_diary_build_and_handler(tmp_path, monkeypatch):
    today = datetime.date.today()
    expenses = tmp_path / "expenses.json"
    expenses.write_text(json.dumps([
        {"date": today.isoformat(), "time": "10:00", "amount": 100,
         "note": "chai"}]))
    study = tmp_path / "study.json"
    study.write_text(json.dumps({"days": {today.isoformat(): 2}}))
    habits = tmp_path / "habits.json"
    habits.write_text(json.dumps(
        {"habits": {"exercise": {"done": [today.isoformat()]}}}))
    deadlines = tmp_path / "deadlines.json"
    deadlines.write_text(json.dumps([
        {"subject": "dbms", "date": (today + datetime.timedelta(days=2)).isoformat(),
         "kind": "assignment"}]))
    schedules = tmp_path / "schedules.json"
    schedules.write_text(json.dumps([
        {"time": "07:00", "task": "study", "last_fired": today.isoformat()}]))
    monkeypatch.setattr(ja, "EXPENSES_PATH", str(expenses))
    monkeypatch.setattr(ja, "STUDY_PATH", str(study))
    monkeypatch.setattr(ja, "HABITS_PATH", str(habits))
    monkeypatch.setattr(ja, "DEADLINES_PATH", str(deadlines))
    monkeypatch.setattr(ja, "SCHEDULES_PATH", str(schedules))
    diary = ja.build_diary()
    assert diary["expenses_today"] == 100.0
    assert diary["expense_count"] == 1
    assert diary["pomodoros"] == 2
    assert diary["habits_done"] == ["exercise"]
    assert diary["reminders_fired"] == 1
    assert diary["deadlines_soon"][0]["subject"] == "dbms"
    ctx = FakeCtx()
    ja.diary_today(ctx, "aaj ka diary")
    assert any("100" in line and "chai" not in line for line in ctx.said)
    assert any("exercise" in line for line in ctx.said)


# ------------------------------------------------------------- nudges


def test_due_nudges():
    now = datetime.datetime(2026, 11, 30, 10, 0)
    # classes_today() uses the real current weekday, so key the
    # timetable by today, not by the fixed `now` above.
    weekday = datetime.date.today().strftime("%A").lower()
    timetable = {weekday: [{"time": "10:20", "subject": "DBMS"}]}
    deadlines = [
        {"subject": "networks", "date": "2026-11-30"},
        {"subject": "python", "date": "2026-12-02"},
    ]
    exam = {"subject": "DBMS", "date": "2026-12-01", "days_left": 1}
    nudges = ja.due_nudges(now, timetable, deadlines, exam)
    keys = [n["key"] for n in nudges]
    assert "nudge_exam_tomorrow" in keys
    assert "nudge_class_soon" in keys
    assert "nudge_deadline_today" in keys
    assert "nudge_deadline_soon" in keys
    assert ja.due_nudges(now, {}, [], None) == []
    exam_today = {"subject": "DBMS", "date": "2026-11-30", "days_left": 0}
    assert ja.due_nudges(now, {}, [], exam_today)[0]["key"] == "nudge_exam_today"


def test_fire_nudges_once_per_day(tmp_path, monkeypatch):
    deadlines = tmp_path / "deadlines.json"
    tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
    deadlines.write_text(json.dumps([
        {"subject": "dbms", "date": tomorrow, "kind": "exam"}]))
    monkeypatch.setattr(ja, "DEADLINES_PATH", str(deadlines))
    weekday = datetime.date.today().strftime("%A").lower()
    monkeypatch.setattr(ja, "load_timetable", lambda path=None: {weekday: []})
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.text_mode = False  # voice mode only
    said = []
    assistant.say = said.append
    assistant._fire_nudges()
    assert any("exam" in line.lower() for line in said)
    said.clear()
    assistant._fire_nudges()  # same day: no repeat
    assert said == []
    assistant.text_mode = True
    assistant._fire_nudges()  # text mode: never
    assert said == []


def test_nudges_toggle_via_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assert assistant.nudges_enabled is True
    assistant.handle("nudges band karo")
    assert assistant.nudges_enabled is False
    assert assistant.stop_requested is False  # did NOT exit Peter
    assistant.handle("nudges on")
    assert assistant.nudges_enabled is True
    with pytest.raises(ja.StopAssistant):
        assistant.handle("stop")


# ------------------------------------------------------------- Telegram


def test_load_telegram_token_env(monkeypatch, tmp_path):
    monkeypatch.setenv("PETER_TELEGRAM_TOKEN", "fake-token-123")
    assert ja.load_telegram_token(str(tmp_path)) == "fake-token-123"
    monkeypatch.delenv("PETER_TELEGRAM_TOKEN", raising=False)
    assert ja.load_telegram_token(str(tmp_path)) is None


def test_telegram_bridge_poll_once():
    sent = []
    updates = {"ok": True, "result": [
        {"update_id": 1000,
         "message": {"chat": {"id": 111}, "text": "what is the time"}},
        {"update_id": 1001,
         "message": {"chat": {"id": 111}, "voice": {"file_id": "abc"}}},
    ]}

    def fake_opener(req, timeout=35):
        return _FakeResponse(updates)

    bridge = ja.TelegramBridge(
        "fake-token", lambda text: f"echo: {text}",
        opener=fake_opener, send=lambda chat_id, text: sent.append((chat_id, text)),
    )
    assert bridge.poll_once() == 2
    assert bridge.offset == 1002
    assert (111, "echo: what is the time") in sent
    assert any("Voice notes" in text for _chat, text in sent)


def test_telegram_bridge_send_failure():
    bridge = ja.TelegramBridge(
        "fake-token", lambda text: "hi",
        opener=lambda req, timeout=35: _FakeResponse({"ok": False}),
        send=None,
    )
    assert bridge.poll_once() == 0


def test_start_stop_telegram(monkeypatch, tmp_path):
    created = {}

    class FakeBridge:
        def __init__(self, token, handler):
            created["token"] = token
            created["handler"] = handler
            self.stopped = False

        def run(self):
            pass

        def stop(self):
            self.stopped = True
            created["stopped"] = True

    monkeypatch.setattr(ja, "TelegramBridge", FakeBridge)
    monkeypatch.setenv("PETER_TELEGRAM_TOKEN", "fake-token-123")
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assert assistant.start_telegram() is True
    assert created["token"] == "fake-token-123"
    assistant.stop_telegram()
    assert created["stopped"] is True
    monkeypatch.delenv("PETER_TELEGRAM_TOKEN", raising=False)
    monkeypatch.setattr(ja, "BASE_DIR", str(tmp_path))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assert assistant.start_telegram() is False


def test_telegram_reply_collects_and_shortcircuits_ask(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    reply = assistant.telegram_reply("what is the time")
    assert reply and ("baje" in reply.lower() or ":" in reply)
    assert assistant._telegram_mode is False
    # A quiz on Telegram must not block waiting for a spoken answer.
    reply = assistant.telegram_reply("quiz")
    assert assistant._telegram_mode is False


# ------------------------------------------------------------- YouTube stats


def test_parse_channel_stats_hidden_subs():
    data = {"items": [{"snippet": {"title": "smg"},
                       "statistics": {"viewCount": "5000",
                                      "videoCount": "42"}}]}
    stats = ja.parse_channel_stats(data)
    assert stats["title"] == "smg"
    assert stats["subscribers"] is None
    assert stats["views"] == 5000
    assert ja.parse_channel_stats({"items": []}) is None
    assert ja.parse_channel_stats({}) is None


def test_youtube_handler_with_fake_http(monkeypatch):
    payload = {"items": [{"snippet": {"title": "smg"},
                          "statistics": {"subscriberCount": "1234",
                                         "viewCount": "5000",
                                         "videoCount": "42"}}]}
    monkeypatch.setenv("PETER_YOUTUBE_API_KEY", "fake-key")
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **k: _FakeResponse(payload)
    )
    ctx = FakeCtx()
    ja.youtube_stats(ctx, "mere kitne subscriber hain")
    assert any("1,234" in line for line in ctx.said)
    assert any("smg" in line for line in ctx.said)


def test_youtube_handler_no_key(tmp_path, monkeypatch):
    monkeypatch.delenv("PETER_YOUTUBE_API_KEY", raising=False)
    monkeypatch.setattr(ja, "BASE_DIR", str(tmp_path))
    ctx = FakeCtx()
    ja.youtube_stats(ctx, "channel stats")
    assert any("API key" in line for line in ctx.said)


# ------------------------------------------------------------- Gmail


class _FakeIMAP:
    """Minimal IMAP stub: 3 unread, headers for the latest two."""

    def __init__(self, host, port):
        self.logged_in = None

    def login(self, address, password):
        self.logged_in = (address, password)
        return "OK", []

    def select(self, box):
        return "OK", []

    def search(self, charset, criterion):
        return "OK", [b"1 2 3"]

    def fetch(self, message_id, parts):
        raw = (b"From: Test Sender <sender@example.com>\r\n"
               b"Subject: Hello test\r\n"
               b"Date: Mon, 30 Nov 2026 10:00:00 +0000\r\n\r\n")
        return "OK", [(message_id, raw)]

    def close(self):
        return "OK", []

    def logout(self):
        return "OK", []


def test_gmail_parse_headers():
    raw = (b"From: =?UTF-8?B?VGVzdA==?= <sender@example.com>\r\n"
           b"Subject: Hello test\r\n"
           b"Date: Mon, 30 Nov 2026 10:00:00 +0000\r\n\r\n")
    parsed = ja.parse_message_headers(raw)
    assert parsed["from"] == "sender@example.com"
    assert parsed["subject"] == "Hello test"


def test_gmail_client_fake_imap():
    client = ja.GmailClient("alex@example.com", "fake-app-password",
                            imap_factory=_FakeIMAP)
    assert client.unread_count() == 3
    latest = client.latest_unread(2)
    assert len(latest) == 2
    assert latest[0]["subject"] == "Hello test"
    client.close()


def test_gmail_handler_fake_imap(monkeypatch):
    monkeypatch.setenv("PETER_GMAIL_EMAIL", "alex@example.com")
    monkeypatch.setenv("PETER_GMAIL_APP_PASSWORD", "fake-app-password")
    monkeypatch.setattr(imaplib, "IMAP4_SSL", _FakeIMAP)
    ctx = FakeCtx()
    ja.gmail_unread(ctx, "kitne email aaye")
    assert any("3 unread" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.gmail_unread(ctx, "mere email dikhao")
    assert any("Hello test" in line for line in ctx.said)
    assert any("sender@example.com" in line for line in ctx.said)


def test_gmail_handler_no_creds(tmp_path, monkeypatch):
    monkeypatch.delenv("PETER_GMAIL_EMAIL", raising=False)
    monkeypatch.delenv("PETER_GMAIL_APP_PASSWORD", raising=False)
    monkeypatch.setattr(ja, "BASE_DIR", str(tmp_path))
    ctx = FakeCtx()
    ja.gmail_unread(ctx, "kitne email aaye")
    assert any("app password" in line.lower() for line in ctx.said)


def test_gmail_routing_no_collision_with_about_user():
    assert ja.find_handler("my email") is ja.about_user
    assert ja.find_handler("mere email") is ja.gmail_unread
    assert ja.find_handler("kitne email aaye") is ja.gmail_unread


# ------------------------------------------------------------- battery saver


def test_battery_saver_set_and_short_replies(capsys):
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.wake_word = True
    assistant.set_battery_saver(True)
    assert assistant.battery_saver is True
    assert assistant.wake_word is False
    assert assistant.nudges_enabled is False
    assistant.say("Hello world. Second sentence here.")
    out = capsys.readouterr().out
    assert "Hello world." in out
    assert "Second sentence" not in out
    assistant.set_battery_saver(False)
    assistant.say("Hello world. Second sentence here.")
    out = capsys.readouterr().out
    assert "Second sentence" in out
    # "100.5 rupees" is not cut in half.
    assistant.set_battery_saver(True)
    assistant.say("Spent 100.5 rupees today. That is all.")
    out = capsys.readouterr().out
    assert "100.5 rupees today." in out


def test_maybe_suggest_battery_saver(monkeypatch):
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.text_mode = False
    said = []
    assistant.say = said.append
    monkeypatch.setattr(ja, "read_battery_percent", lambda: 15)
    assistant.maybe_suggest_battery_saver()
    assert any("15" in line for line in said)
    said.clear()
    monkeypatch.setattr(ja, "read_battery_percent", lambda: 80)
    assistant.maybe_suggest_battery_saver()
    assert said == []
    assistant.text_mode = True
    monkeypatch.setattr(ja, "read_battery_percent", lambda: 15)
    assistant.maybe_suggest_battery_saver()
    assert said == []


def test_battery_handler_delegates_saver(monkeypatch):
    monkeypatch.setattr(
        ja, "run_cmd",
        lambda args, timeout=15: (_ for _ in ()).throw(AssertionError("must not run")),
    )
    ctx = FakeCtx()
    ja.battery(ctx, "battery saver on")
    assert ctx.battery_saver is True
    assert any("Battery saver is on" in line for line in ctx.said)
    ctx = FakeCtx()
    ctx.battery_saver = True
    ja.battery(ctx, "battery saver")
    assert any("on" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- snooze


def test_snooze_none():
    ctx = FakeCtx()
    ja._snooze(ctx, "snooze")
    assert any("nothing to snooze" in line.lower() for line in ctx.said)


def test_snooze_sets_and_fires():
    ctx = FakeCtx()
    ctx._last_fired = {"kind": "reminder", "text": "call mom"}
    ja._snooze(ctx, "snooze 1 second")
    assert any("1 second" in line for line in ctx.said)
    time.sleep(1.5)
    assert any("Reminder again: call mom" in line for line in ctx.said)
    assert ctx._last_fired == {"kind": "snooze", "text": "call mom"}


def test_take_note_delegates_snooze(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant._last_fired = {"kind": "reminder", "text": "call mom"}
    assistant.handle("5 minute baad phir yaad dilana")
    assert assistant._last_fired == {"kind": "reminder", "text": "call mom"}


# ------------------------------------------------------------- multi-turn


def test_conversation_resolve_exact_only():
    ctx = ja.ConversationContext()
    ctx.add("user", "what is the time")
    assert ctx.resolve("aur batao") == ("repeat", "what is the time")
    assert ctx.resolve("uske baad kya") == ("repeat", "what is the time")
    # Exact match only: a longer command is NOT a follow-up.
    assert ctx.resolve("remember that my favourite colour is blue") is None
    assert ctx.resolve("continue the quiz") is None
    # "aur batao" twice still repeats the original question.
    ctx.add("user", "aur batao")
    assert ctx.resolve("aur batao") == ("repeat", "what is the time")
    ctx.note_topic("python")
    assert ctx.resolve("usko yaad rakhna") == ("remember", "python")
    assert ctx.resolve("remember that") == ("remember", "python")
    ctx2 = ja.ConversationContext()
    assert ctx2.resolve("usko yaad rakhna") == ("remember", None)
    assert ctx2.resolve("aur batao") == ("repeat", None)
    ctx.note_city("Noida")
    assert ctx.resolve("wahan ka mausam") == ("weather", "Noida")
    assert ctx.resolve("uske baad kya?") == ("repeat", "what is the time")


def test_handle_repeats_last_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.handle("aur batao")
    out = capsys.readouterr().out
    assert "nothing" in out.lower() or "pehle" in out.lower()
    assistant.handle("what is the time")
    out = capsys.readouterr().out
    assert ":" in out
    assistant.handle("aur batao")
    out2 = capsys.readouterr().out
    assert ":" in out2  # the time was said again


def test_handle_remember_that_not_swallowed(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    memory_path = tmp_path / "memory.json"
    monkeypatch.setattr(ja, "MEMORY_PATH", str(memory_path))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.handle("remember that my favourite colour is blue")
    memory = json.loads(memory_path.read_text())
    assert memory.get("my favourite colour") == "blue"


def test_note_records_city_for_followup():
    ctx = FakeCtx()
    ctx.context = ja.ConversationContext()
    ja._note(ctx, topic="Noida", city="Noida")
    assert ctx.context.last_city == "Noida"
    assert ctx.context.last_topic == "Noida"
    ja._note(FakeCtx(), topic="x")  # no context: must not crash


# ------------------------------------------------------------- sync


def test_sync_habits_alarms_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    monkeypatch.setattr(ja, "SCHEDULES_PATH", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(ja, "REMINDERS_PATH", str(tmp_path / "reminders.txt"))
    monkeypatch.setattr(ja, "HABITS_PATH", str(tmp_path / "habits.json"))
    monkeypatch.setattr(ja, "ALARMS_PATH", str(tmp_path / "alarms.json"))
    (tmp_path / "memory.json").write_text(json.dumps({"my colour": "blue"}))
    (tmp_path / "schedules.json").write_text(json.dumps(
        [{"time": "07:00", "task": "study", "last_fired": ""}]))
    (tmp_path / "habits.json").write_text(json.dumps(
        {"habits": {"exercise": {"done": ["2026-11-30"]}}}))
    (tmp_path / "alarms.json").write_text(json.dumps(
        [{"time": "07:00", "label": "", "last_fired": ""}]))
    out = str(tmp_path / "peter-sync.json")
    assert ja.export_sync_file(out) == out
    payload = json.loads((tmp_path / "peter-sync.json").read_text())
    assert payload["habits"] == {"exercise": {"done": ["2026-11-30"]}}
    assert payload["alarms"][0]["time"] == "07:00"
    # Wipe and import: everything merges back.
    (tmp_path / "memory.json").write_text("{}")
    (tmp_path / "schedules.json").write_text("[]")
    (tmp_path / "habits.json").write_text(json.dumps({"habits": {}}))
    (tmp_path / "alarms.json").write_text("[]")
    counts = ja.import_sync_file(out)
    assert counts["memory"] == 1
    assert counts["habits"] == 1
    assert counts["alarms"] == 1
    assert json.loads((tmp_path / "habits.json").read_text())["habits"][
        "exercise"]["done"] == ["2026-11-30"]


def test_merge_habit_and_alarm_data():
    merged, added = ja.merge_habit_data(
        {"exercise": {"done": ["2026-11-29"]}},
        {"exercise": {"done": ["2026-11-29", "2026-11-30"]},
         "reading": {"done": ["2026-11-30"]}},
    )
    assert merged["exercise"]["done"] == ["2026-11-29", "2026-11-30"]
    assert added == 2
    merged, added = ja.merge_alarm_lists(
        [{"time": "07:00", "label": "", "last_fired": ""}],
        [{"time": "07:00", "label": "", "last_fired": ""},
         {"time": "08:00", "label": "", "last_fired": ""}],
    )
    assert len(merged) == 2
    assert added == 1


def test_build_sync_data_includes_habits_alarms():
    payload = ja.build_sync_data(
        {"a": "b"}, [], habits={"exercise": {"done": []}},
        alarms=[{"time": "07:00"}])
    assert payload["habits"] == {"exercise": {"done": []}}
    assert payload["alarms"] == [{"time": "07:00"}]
    old = ja.build_sync_data({"a": "b"}, [])
    assert old["habits"] == {}
    assert old["alarms"] == []

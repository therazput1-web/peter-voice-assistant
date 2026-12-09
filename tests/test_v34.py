"""Tests for the v3.4.0 laptop features.

Run:  python -m pytest tests/test_v34.py -q
No microphone, speaker or internet needed: HTTP providers are tested
with fake openers, Gmail with a fake IMAP server, Telegram with a
fake Bot API. The one live check is OCR: when Tesseract is installed
in this VM the test reads a generated image for real (skipped when
PIL or Tesseract is missing).

Placeholders only: PNR 1234567890 and fake phone patterns (11111),
never real numbers, PNRs, tokens or keys.
"""

import datetime
import json
import os
import time

import pytest

import main as main_module
from peter import skills
from peter.alarms import (
    add_daily_alarm,
    cancel_alarm,
    due_alarms,
    list_alarms,
    mark_fired,
    next_alarm_time,
)
from peter.assistant import Assistant
from peter.config import Config
from peter.conversation import ConversationContext
from peter.diary import build_diary
from peter.gmail import GmailClient, load_creds, parse_message_headers
from peter.habits import (
    add_habit,
    done_on,
    list_habits,
    mark_done,
    normalize_habit_name,
    streaks_all,
)
from peter.nudges import due_nudges
from peter.ocr import find_image_file, latest_photo, ocr_image, tesseract_available
from peter.quiz import (
    QuizSession,
    check_answer,
    format_question,
    list_subjects,
    load_bank,
)
from peter.sos import (
    build_sos_message,
    load_emergency_contact,
    parse_emergency_contact,
    save_emergency_contact,
)
from peter.strings import STRINGS, get
from peter.sync import build_sync_data, export_sync_file, import_sync_file
from peter.telegram_bot import TelegramBridge, load_token
from peter.train import (
    fetch_live_status,
    fetch_pnr_status,
    load_my_train,
    load_train_key,
    parse_live_status,
    parse_pnr_status,
    pnr_reply_lines,
    save_my_train,
)
from peter.youtube_stats import fetch_channel_stats, load_api_key, parse_channel_stats
from peter.deadlines import add_deadline
from peter.expenses import add_expense
from peter.features import save_json_file
from peter.study import record_pomodoro

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
QUIZ_DIR = os.path.join(REPO_ROOT, "quiz")


class _Ctx:
    """Minimal handler context (say/ask/t/lang/project_root/config)."""

    lang = "en"

    def __init__(self, project_root=".", answers=None):
        self.project_root = project_root
        self.config = Config.load(None)
        self.said = []
        self.asked = []
        self.answers = list(answers or [])
        self.nudges_enabled = True
        self.battery_saver = False
        self.wake_word = False
        self._last_fired = None
        self._last_ocr_text = None
        self._quiz = None
        self.context = ConversationContext()
        self._telegram_started = False

    def t(self, key, **kwargs):
        return get(key, self.lang, **kwargs)

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def set_battery_saver(self, on):
        self.battery_saver = bool(on)
        if on:
            self.wake_word = False
            self.nudges_enabled = False

    def start_telegram(self):
        self._telegram_started = True
        return True

    def stop_telegram(self):
        self._telegram_started = False


class _FakeResponse:
    """A urllib response stand-in (context manager with .read())."""

    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _fake_opener(payload: dict):
    def opener(request, timeout=None):
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    return opener


# ------------------------------------------------------------- strings


V34_KEYS = [
    "train_no_key", "train_my_train_empty", "train_pnr_saved",
    "train_no_saved", "train_set_how", "train_status", "train_live",
    "train_fail", "train_no_pnr", "train_no_train",
    "quiz_no_bank", "quiz_how", "quiz_question", "quiz_correct",
    "quiz_wrong", "quiz_done", "quiz_stopped", "quiz_make_how",
    "quiz_no_answer",
    "ocr_no_tesseract", "ocr_no_photo", "ocr_result", "ocr_empty",
    "ocr_translate_no_text", "ocr_translated",
    "sos_no_contact", "sos_contact_saved", "sos_contact_how", "sos_confirm",
    "sos_sent", "sos_cancelled", "sos_no_location", "sos_not_on_laptop",
    "sos_no_sms",
    "alarm_daily_set", "alarm_daily_list", "alarm_daily_empty",
    "alarm_daily_cancelled", "alarm_daily_none", "alarm_snoozed",
    "alarm_snooze_none", "alarm_daily_how",
    "habit_added", "habit_exists", "habit_how", "habit_done",
    "habit_unknown", "habit_streak", "habit_streaks", "habit_streaks_empty",
    "habit_list", "habit_list_empty",
    "diary_summary", "diary_empty",
    "nudge_exam_tomorrow", "nudge_exam_today", "nudge_class_soon",
    "nudge_deadline_today", "nudge_deadline_soon", "nudges_on", "nudges_off",
    "telegram_no_token", "telegram_started", "telegram_stopped",
    "youtube_no_key", "youtube_stats", "youtube_stats_hidden", "youtube_fail",
    "gmail_no_creds", "gmail_unread", "gmail_none", "gmail_latest",
    "gmail_fail",
    "battery_saver_on", "battery_saver_off", "battery_saver_status",
    "battery_saver_low",
    "followup_no_last", "followup_no_topic", "followup_remembered",
]


def test_v34_strings_exist_in_all_languages() -> None:
    for key in V34_KEYS:
        for lang in ("en", "hi", "bho"):
            assert key in STRINGS[lang], (key, lang)


# ------------------------------------------------------------- train


def test_train_key_from_env(monkeypatch) -> None:
    monkeypatch.setenv("PETER_TRAIN_API_KEY", "  secret-key  ")
    assert load_train_key(".") == "secret-key"


def test_train_key_missing(tmp_path) -> None:
    assert load_train_key(str(tmp_path)) is None


def test_my_train_round_trip(tmp_path) -> None:
    root = str(tmp_path)
    assert load_my_train(root) == {}
    saved = save_my_train(root, pnr="1234567890", train_no="14006")
    assert saved == {"pnr": "1234567890", "train_no": "14006"}
    assert load_my_train(root) == saved
    # An invalid PNR is never stored.
    save_my_train(root, pnr="123")
    assert load_my_train(root)["pnr"] == "1234567890"


def test_parse_pnr_status() -> None:
    data = {
        "response_code": 200,
        "pnr": "1234567890",
        "train": {"name": "Lichchivi Exp", "number": "14006"},
        "from_station": {"name": "Anand Vihar"},
        "to_station": {"name": "Delhi"},
        "doj": "18-12-2026",
        "chart_prepared": False,
        "passengers": [
            {"booking_status": "CNF/S4/42", "current_status": "CNF/S4/42"}
        ],
    }
    status = parse_pnr_status(data)
    assert status["train_name"] == "Lichchivi Exp"
    assert status["from"] == "Anand Vihar"
    assert status["passengers"][0]["current"] == "CNF/S4/42"
    assert parse_pnr_status({"response_code": 404, "pnr": "1234567890"}) is None
    assert parse_pnr_status({"response_code": 200, "pnr": "123"}) is None
    lines = pnr_reply_lines(status)
    assert any("Lichchivi" in line for line in lines)
    assert any("CNF" in line for line in lines)


def test_parse_live_status() -> None:
    data = {
        "response_code": 200,
        "train": {"name": "Lichchivi Exp", "number": "14006"},
        "position": "Train is running 10 mins late",
        "current_station": {"name": "Patna Jn"},
    }
    status = parse_live_status(data)
    assert status["train_no"] == "14006"
    assert "late" in status["position"]
    assert parse_live_status({"response_code": 200}) is None


def test_fetch_pnr_status_with_fake_opener() -> None:
    payload = {
        "response_code": 200,
        "pnr": "1234567890",
        "train": {"name": "Lichchivi Exp", "number": "14006"},
        "passengers": [],
    }
    status = fetch_pnr_status("1234567890", "key", opener=_fake_opener(payload))
    assert status is not None and status["pnr"] == "1234567890"

    def failing(request, timeout=None):
        raise ConnectionError("down")

    assert fetch_pnr_status("1234567890", "key", opener=failing) is None
    assert fetch_live_status("14006", "18-12-2026", "key", opener=failing) is None


def test_train_handler_no_key(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.train_status(ctx, "meri train kahan hai")
    assert any("API key" in line for line in ctx.said)


def test_train_handler_save_pnr(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.train_status(ctx, "my train pnr 1234567890")
    assert any("PNR" in line for line in ctx.said)
    assert load_my_train(str(tmp_path))["pnr"] == "1234567890"


def test_train_handler_fetch_with_mock(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_TRAIN_API_KEY", "test-key")
    payload = {
        "response_code": 200,
        "pnr": "1234567890",
        "train": {"name": "Lichchivi Exp", "number": "14006"},
        "passengers": [{"booking_status": "WL", "current_status": "CNF/S4/42"}],
    }
    monkeypatch.setattr(
        skills, "fetch_pnr_status",
        lambda pnr, key: parse_pnr_status(payload),
    )
    ctx = _Ctx(project_root=str(tmp_path))
    skills.train_status(ctx, "pnr status 1234567890")
    assert any("Lichchivi" in line for line in ctx.said)


# ------------------------------------------------------------- quiz


def test_quiz_banks_ship() -> None:
    subjects = list_subjects(QUIZ_DIR)
    # v3.8.0: 18 banks × 50 questions (5 original + 13 new).
    assert subjects == [
        "artificialintelligence", "businessmathematicsstatistics",
        "cloudcomputing", "communicationskills", "computerarchitecture",
        "cprogramming", "cybersecurityfundamentals", "datastructures",
        "dbms", "digitalelectronics", "discretemathematics",
        "environmentalscience", "java", "networks", "os", "python",
        "softwareengineering", "webtechnologies",
    ]
    for subject in subjects:
        bank = load_bank(subject, QUIZ_DIR)
        assert len(bank) == 50
        for question in bank:
            assert question["q"] and len(question["options"]) == 4
            assert 0 <= question["answer"] < 4


def test_quiz_check_answer() -> None:
    question = {
        "q": "What is a primary key?",
        "options": ["A unique identifier", "A foreign key", "An index", "A view"],
        "answer": 0,
    }
    assert check_answer(question, "a")
    assert check_answer(question, "1")
    assert check_answer(question, "a unique identifier")
    assert check_answer(question, "unique identifier")
    assert not check_answer(question, "b")
    assert not check_answer(question, "a foreign key")
    assert not check_answer(question, "")


def test_quiz_session_flow() -> None:
    bank = load_bank("python", QUIZ_DIR)[:2]
    session = QuizSession("python", bank)
    assert session.total == 2 and not session.finished
    question = session.current()
    assert "Question 1 of 2" in format_question(question, 1, 2)
    correct, answer_text = session.answer("qqq zzz")
    assert not correct and answer_text
    correct, _ = session.answer("a")
    assert session.finished
    assert session.score in (0, 1, 2)


def test_quiz_handler_how_and_subjects() -> None:
    ctx = _Ctx(project_root=REPO_ROOT)
    skills.quiz_mode(ctx, "quiz banao dbms")
    assert any("quiz" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=REPO_ROOT)
    skills.quiz_mode(ctx, "quiz subjects")
    assert any("dbms" in line for line in ctx.said)


def test_quiz_handler_full_run() -> None:
    bank = load_bank("dbms", QUIZ_DIR)
    letters = "abcd"
    answers = [letters[q["answer"]] for q in bank]
    ctx = _Ctx(project_root=REPO_ROOT, answers=answers)
    skills.quiz_mode(ctx, "mujhse dbms ke sawal poocho")
    assert any("50 out of 50" in line for line in ctx.said)


def test_quiz_handler_wrong_answer() -> None:
    ctx = _Ctx(project_root=REPO_ROOT, answers=["qqq zzz"] * 50)
    skills.quiz_mode(ctx, "quiz dbms")
    assert any("Wrong" in line for line in ctx.said)
    assert any("0 out of 50" in line for line in ctx.said)


def test_quiz_handler_unknown_subject() -> None:
    ctx = _Ctx(project_root=REPO_ROOT, answers=["astrology"])
    skills.quiz_mode(ctx, "quiz")
    assert any("astrology" in line for line in ctx.said)


# ------------------------------------------------------------- OCR


def test_ocr_with_fake_runner(tmp_path):
    image = tmp_path / "note.png"
    image.write_bytes(b"fake-image-bytes")

    def runner(args, timeout=30):
        assert args[0] == "tesseract"
        return 0, "Hello Peter  ", ""

    assert ocr_image(str(image), runner=runner) == "Hello Peter"
    assert ocr_image(str(tmp_path / "missing.png"), runner=runner) is None

    def failing(args, timeout=30):
        return 1, "", "error"

    assert ocr_image(str(image), runner=failing) is None


def test_ocr_latest_photo_and_find(tmp_path) -> None:
    folder = tmp_path / "cam"
    folder.mkdir()
    old = folder / "a.jpg"
    new = folder / "b.png"
    old.write_bytes(b"x")
    time.sleep(0.01)
    new.write_bytes(b"y")
    os.utime(new, (time.time() + 10, time.time() + 10))
    assert latest_photo([str(folder)]) == str(new)
    assert find_image_file("b", [str(tmp_path)]) == str(new)
    assert find_image_file("zzz", [str(tmp_path)]) is None
    assert latest_photo([str(tmp_path / "nope")]) is None


def test_ocr_real_tesseract_if_available() -> None:
    pytest.importorskip("PIL")
    if not tesseract_available():
        pytest.skip("tesseract is not installed here")
    from PIL import Image, ImageDraw

    path = "/tmp/peter_ocr_test.png"
    img = Image.new("RGB", (500, 120), "white")
    ImageDraw.Draw(img).text((20, 40), "Hello Peter", fill="black")
    img.save(path)
    assert "Hello Peter" in (ocr_image(path) or "")


def test_ocr_handler_no_tesseract(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(skills, "tesseract_available", lambda: False)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.ocr_photo(ctx, "is photo me kya likha hai")
    assert any("tesseract" in line.lower() for line in ctx.said)


def test_ocr_handler_no_photo(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(skills, "tesseract_available", lambda: True)
    monkeypatch.setattr(skills, "latest_photo", lambda folders: None)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.ocr_photo(ctx, "is photo me kya likha hai")
    assert any("could not find a photo" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- SOS


def test_sos_parse_and_round_trip(tmp_path) -> None:
    assert parse_emergency_contact("emergency contact mom 9876543210") == (
        "mom",
        "9876543210",
    )
    assert parse_emergency_contact("emergency contact mom") is None
    assert parse_emergency_contact("emergency contact mom 123") is None
    path = str(tmp_path / "emergency_contact.json")
    assert load_emergency_contact(path) is None
    saved = save_emergency_contact(path, "mom", "9876543210")
    assert saved == {"name": "mom", "number": "9876543210"}
    assert load_emergency_contact(path) == saved
    assert save_emergency_contact(path, "mom", "123") is None


def test_sos_message() -> None:
    text = build_sos_message("Alex", "28.6, 77.2")
    assert "EMERGENCY SOS" in text and "28.6" in text
    assert "location" not in build_sos_message("Alex", None).lower()


def test_sos_handlers(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.sos_set_contact(ctx, "emergency contact mom 9876543210")
    assert any("mom" in line for line in ctx.said)
    assert load_emergency_contact(
        str(tmp_path / "emergency_contact.json")
    ) == {"name": "mom", "number": "9876543210"}
    ctx = _Ctx(project_root=str(tmp_path))
    skills.sos_set_contact(ctx, "emergency contact mom")
    assert any("emergency contact" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.sos_emergency(ctx, "emergency")
    assert any("laptop" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- alarms


def test_alarms_round_trip(tmp_path) -> None:
    path = str(tmp_path / "alarms.json")
    assert list_alarms(path) == []
    entry = add_daily_alarm(path, 7, 0, "subah")
    assert entry["time"] == "07:00"
    add_daily_alarm(path, 21, 30, "raat")
    assert [a["time"] for a in list_alarms(path)] == ["07:00", "21:30"]
    assert cancel_alarm(path, 7, 0)
    assert not cancel_alarm(path, 7, 0)
    assert [a["time"] for a in list_alarms(path)] == ["21:30"]


def test_alarms_due_once_per_day() -> None:
    now = datetime.datetime(2026, 11, 30, 7, 0)
    alarms = [{"time": "07:00", "label": "", "last_fired": ""}]
    assert due_alarms(alarms, now) == alarms
    mark_fired(alarms, alarms[0], today="2026-11-30")
    assert due_alarms(alarms, now) == []
    assert due_alarms(alarms, datetime.datetime(2026, 11, 30, 7, 1)) == []
    assert due_alarms(alarms, datetime.datetime(2026, 12, 1, 7, 0)) == alarms
    assert next_alarm_time(7, 0, now) == datetime.datetime(2026, 12, 1, 7, 0)
    assert next_alarm_time(8, 0, now) == datetime.datetime(2026, 11, 30, 8, 0)


def test_alarm_handlers(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.set_alarm(ctx, "roz subah 7 baje alarm")
    assert any("07:00" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.set_alarm(ctx, "mere alarm dikhao")
    assert any("07:00" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.set_alarm(ctx, "alarm band karo 7 baje")
    assert any("cancelled" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.set_alarm(ctx, "alarm band karo 9 baje")
    assert any("no daily alarm" in line.lower() for line in ctx.said)


def test_snooze_none_and_fire(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.snooze(ctx, "snooze")
    assert any("nothing" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    ctx._last_fired = {"kind": "timer", "text": "5 minute timer"}
    skills.snooze(ctx, "snooze 1 second")
    assert any("again" in line.lower() for line in ctx.said)
    time.sleep(1.5)
    assert any("5 minute timer" in line for line in ctx.said)


def test_snooze_reply_names_the_action(tmp_path) -> None:
    """PETER 6.0 Phase 8 (workstream C): the snooze confirmation must
    name the action in BOTH branches.

    rw17 ("snooze", expected "snooze") failed in full benchmark runs
    and passed in subset runs: with ``_last_fired`` unset the reply
    was "There is nothing to snooze right now." (contains "snooze"),
    but once any timer/alarm had fired earlier in the run the reply
    became "Okay, I will remind you again in 5 minutes." (no
    "snooze") — the feature working was exactly what failed the
    prompt. Both branches must contain "snooze" so the outcome no
    longer depends on what fired earlier in the run.
    """
    ctx = _Ctx(project_root=str(tmp_path))
    skills.snooze(ctx, "snooze")
    assert any("snooze" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    ctx._last_fired = {"kind": "timer", "text": "5 minute timer"}
    skills.snooze(ctx, "snooze 1 second")
    assert any("snooze" in line.lower() for line in ctx.said)
    assert any("again" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- habits


def test_habits_flow(tmp_path) -> None:
    path = str(tmp_path / "habits.json")
    assert list_habits(path) == []
    assert add_habit(path, "exercise")
    assert not add_habit(path, "exercise")  # duplicate
    assert not add_habit(path, "  ")
    today = datetime.date(2026, 11, 30)
    yesterday = datetime.date(2026, 11, 29)
    assert mark_done(path, "exercise", yesterday) == 1
    assert mark_done(path, "exercise", today) == 2
    assert mark_done(path, "unknown", today) is None
    assert streaks_all(path, today) == {"exercise": 2}
    assert done_on(path, today) == ["exercise"]
    assert done_on(path, datetime.date(2026, 11, 28)) == []


def test_habit_handlers(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_add(ctx, "habit exercise add karo")
    assert any("exercise" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_add(ctx, "habit exercise add karo")
    assert any("already" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_done(ctx, "aaj exercise ho gaya")
    assert any("streak" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_done(ctx, "aaj yoga ho gaya")
    assert any("yoga" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habits_streaks(ctx, "meri streak dikhao")
    assert any("exercise" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habits_list(ctx, "habit list")
    assert any("exercise" in line for line in ctx.said)


def test_habit_name_drops_leading_article(tmp_path) -> None:
    """PETER 6.0 Phase 8: a leading article is command phrasing,
    not part of the habit's name — "habit a reading add karo"
    stores "reading" and answers "Habit added: reading.", and
    "aaj a reading ho gaya" marks the same habit done.
    """
    path = str(tmp_path / "habits.json")
    # Storage boundary: the article is dropped on write, so a
    # second add of the bare name is a duplicate.
    assert add_habit(path, "a reading")
    assert list_habits(path) == ["reading"]
    assert not add_habit(path, "reading")
    assert not add_habit(path, "the reading")
    assert not add_habit(path, "a")
    assert not add_habit(path, "the")
    # Inner articles and one-word lookalikes are untouched.
    assert add_habit(path, "read a book")
    assert add_habit(path, "anxiety")
    assert list_habits(path) == ["reading", "read a book", "anxiety"]
    assert normalize_habit_name("  An Early Morning Walk ") == (
        "early morning walk")
    assert normalize_habit_name("ek yoga") == "yoga"
    assert normalize_habit_name("एक योग") == "योग"
    assert normalize_habit_name(None) == ""
    assert normalize_habit_name("a an the reading") == "reading"
    # Handler display agrees with storage, in both languages of
    # the command phrasing, and mark-done resolves the same name.
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_add(ctx, "habit the gym add karo")
    assert any("Habit added: gym" in line for line in ctx.said)
    assert "gym" in list_habits(path)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_add(ctx, "habit ek meditation add karo")
    assert any("Habit added: meditation" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_done(ctx, "aaj a reading ho gaya")
    assert any("streak is 1" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.habit_done(ctx, "aaj the gym ho gaya")
    assert any("streak is 1" in line for line in ctx.said)


# ------------------------------------------------------------- diary


def _seed_diary(tmp_path):
    root = str(tmp_path)
    add_expense(os.path.join(root, "expenses.json"), 250, "lunch")
    add_expense(os.path.join(root, "expenses.json"), 50, "chai")
    record_pomodoro(os.path.join(root, "study.json"))
    record_pomodoro(os.path.join(root, "study.json"))
    habits_path = os.path.join(root, "habits.json")
    add_habit(habits_path, "exercise")
    mark_done(habits_path, "exercise")
    add_deadline(
        os.path.join(root, "deadlines.json"),
        "DBMS assignment",
        datetime.date.today() + datetime.timedelta(days=1),
    )
    save_json_file(
        os.path.join(root, "schedules.json"),
        [{"task": "call mom", "time": "18:00",
          "last_fired": datetime.date.today().isoformat()}],
    )
    return root


def test_diary_build(tmp_path) -> None:
    root = _seed_diary(tmp_path)
    diary = build_diary(root)
    assert diary["expenses_today"] == 300
    assert diary["expense_count"] == 2
    assert diary["pomodoros"] == 2
    assert diary["habits_done"] == ["exercise"]
    assert diary["reminders_fired"] == 1
    assert len(diary["deadlines_soon"]) == 1


def test_diary_handlers(tmp_path) -> None:
    root = _seed_diary(tmp_path)
    ctx = _Ctx(project_root=root)
    skills.diary_today(ctx, "aaj ka diary")
    out = " ".join(ctx.said)
    assert "300" in out and "2 pomodoro" in out and "exercise" in out
    empty_root = tmp_path / "empty"
    empty_root.mkdir()
    ctx = _Ctx(project_root=str(empty_root))
    skills.diary_today(ctx, "din ka summary")
    assert any("nothing" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- nudges


def test_nudges_due() -> None:
    now = datetime.datetime(2026, 11, 30, 9, 40)  # a Monday
    timetable = {"monday": [{"time": "10:00", "subject": "DBMS"}]}
    deadlines = [
        {"subject": "DBMS assignment", "date": "2026-11-30"},
        {"subject": "Networks lab", "date": "2026-12-02"},
    ]
    exam = {"subject": "DBMS", "date": "2026-12-01", "days_left": 1}
    keys = {n["key"] for n in due_nudges(now, timetable, deadlines, exam)}
    assert keys == {
        "nudge_exam_tomorrow",
        "nudge_class_soon",
        "nudge_deadline_today",
        "nudge_deadline_soon",
    }
    assert due_nudges(now, {}, [], None) == []
    exam_today = {"subject": "DBMS", "date": "2026-11-30", "days_left": 0}
    assert due_nudges(now, {}, [], exam_today)[0]["key"] == "nudge_exam_today"


def test_nudges_toggle() -> None:
    ctx = _Ctx()
    skills._nudges_toggle(ctx, "nudges off")
    assert ctx.nudges_enabled is False
    assert any("off" in line.lower() for line in ctx.said)
    skills._nudges_toggle(ctx, "nudges on")
    assert ctx.nudges_enabled is True


def test_assistant_fires_nudges_and_alarms(tmp_path, capsys) -> None:
    root = str(tmp_path)
    save_json_file(
        os.path.join(root, "deadlines.json"),
        [{"subject": "DBMS exam", "date": (datetime.date.today() + datetime.timedelta(days=1)).isoformat(), "kind": "exam"}],
    )
    save_json_file(os.path.join(root, "timetable.json"), {})
    now = datetime.datetime.now()
    save_json_file(
        os.path.join(root, "alarms.json"),
        [{"time": now.strftime("%H:%M"), "label": "test", "last_fired": ""}],
    )
    assistant = Assistant(Config.load(None), project_root=root, text_mode=True)
    assistant.text_mode = False  # _fire_nudges only runs in voice mode
    assistant._fire_nudges()
    assistant._fire_due_alarms()
    out = capsys.readouterr().out
    assert "exam" in out.lower()
    assert "Alarm" in out or "alarm" in out
    assert assistant._last_fired is not None


# ------------------------------------------------------------- Telegram


def test_telegram_token_env(monkeypatch) -> None:
    monkeypatch.setenv("PETER_TELEGRAM_TOKEN", "  tok123  ")
    assert load_token(".") == "tok123"


def test_telegram_token_missing(tmp_path) -> None:
    assert load_token(str(tmp_path)) is None


def test_telegram_bridge_poll_once():
    sent = []
    calls = {"n": 0}
    updates = {
        "ok": True,
        "result": [
            {"update_id": 41, "message": {"chat": {"id": 111}, "text": "what is the time"}},
            {"update_id": 42, "message": {"chat": {"id": 111}, "voice": {"file_id": "x"}}},
        ],
    }

    def opener(request, timeout=None):
        calls["n"] += 1
        payload = updates if calls["n"] == 1 else {"ok": True, "result": []}
        return _FakeResponse(json.dumps(payload).encode("utf-8"))

    bridge = TelegramBridge(
        "tok",
        lambda text: f"echo: {text}",
        opener=opener,
        send=lambda chat_id, text: sent.append((chat_id, text)) or True,
    )
    assert bridge.poll_once() == 2
    assert bridge.offset == 43
    assert sent[0] == (111, "echo: what is the time")
    assert "Voice notes" in sent[1][1]
    assert bridge.poll_once() == 0  # no new updates on the second poll


def test_telegram_bridge_bad_response() -> None:
    bridge = TelegramBridge("tok", lambda text: "x", opener=_fake_opener({"ok": False}))
    assert bridge.poll_once() == 0


def test_telegram_handler_no_token(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    ctx.start_telegram = None
    skills.telegram_toggle(ctx, "telegram on")
    assert any("token" in line.lower() for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.telegram_toggle(ctx, "telegram on")
    assert ctx._telegram_started is True


def test_assistant_telegram_reply(tmp_path) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    reply = assistant.telegram_reply("what is the time")
    assert reply and ":" in reply
    assert assistant.telegram_reply("blablabla nothing") is not None


# ------------------------------------------------------------- YouTube


def test_youtube_key_and_parse() -> None:
    assert load_api_key(".") is None
    payload = {
        "items": [{
            "snippet": {"title": "alex-plays"},
            "statistics": {
                "subscriberCount": "1234",
                "viewCount": "56789",
                "videoCount": "42",
            },
        }]
    }
    stats = parse_channel_stats(payload)
    assert stats == {
        "title": "alex-plays", "subscribers": 1234, "views": 56789, "videos": 42,
    }
    hidden = parse_channel_stats({
        "items": [{"snippet": {}, "statistics": {"viewCount": "10", "videoCount": "1"}}]
    })
    assert hidden["subscribers"] is None
    assert parse_channel_stats({"items": []}) is None
    assert fetch_channel_stats("UCX", "key", opener=_fake_opener(payload))["subscribers"] == 1234

    def failing(request, timeout=None):
        raise ConnectionError("down")

    assert fetch_channel_stats("UCX", "key", opener=failing) is None


def test_youtube_handler_no_key(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.youtube_stats(ctx, "mere kitne subscriber hain")
    assert any("API key" in line for line in ctx.said)


def test_youtube_handler_with_mock(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_YOUTUBE_API_KEY", "yt-key")
    monkeypatch.setattr(
        skills, "fetch_channel_stats",
        lambda channel_id, key: {
            "title": "alex-plays", "subscribers": 1234, "views": 56789, "videos": 42,
        },
    )
    ctx = _Ctx(project_root=str(tmp_path))
    skills.youtube_stats(ctx, "channel stats")
    assert any("1,234" in line for line in ctx.said)
    monkeypatch.setattr(
        skills, "fetch_channel_stats",
        lambda channel_id, key: {
            "title": "alex-plays", "subscribers": None, "views": 100, "videos": 5,
        },
    )
    ctx = _Ctx(project_root=str(tmp_path))
    skills.youtube_stats(ctx, "channel stats")
    assert any("hidden" in line.lower() for line in ctx.said)


# ------------------------------------------------------------- Gmail


class _FakeIMAP:
    """Minimal imaplib stand-in: 2 unread, latest first."""

    def __init__(self, *args):
        self.logged_in = False

    def login(self, address, password):
        assert address and password
        self.logged_in = True

    def select(self, box):
        return "OK", [b"2"]

    def search(self, charset, criterion):
        return "OK", [b"1 2"]

    def fetch(self, message_id, parts):
        raw = (
            b"From: Prof <prof@example.com>\r\n"
            b"Subject: Assignment due\r\n"
            b"Date: Mon, 30 Nov 2026 09:00:00 +0530\r\n\r\n"
        )
        return "OK", [(b"2 (BODY[HEADER] {120}", raw)]

    def close(self):
        pass

    def logout(self):
        pass


def test_gmail_creds_and_headers(tmp_path) -> None:
    assert load_creds(str(tmp_path)) is None
    creds_path = tmp_path / "gmail_creds.json"
    creds_path.write_text(json.dumps(
        {"email": "g@example.com", "app_password": "abcd efgh ijkl mnop"}
    ))
    assert load_creds(str(tmp_path)) == {
        "email": "g@example.com", "app_password": "abcd efgh ijkl mnop",
    }
    headers = parse_message_headers(
        b"From: Prof <prof@example.com>\r\n"
        b"Subject: =?UTF-8?B?QXNzaWdubWVudCBkdWU=?=\r\n\r\n"
    )
    assert headers["from"] == "prof@example.com"
    assert headers["subject"] == "Assignment due"


def test_gmail_client_fake_imap() -> None:
    client = GmailClient("g@example.com", "secret", imap_factory=_FakeIMAP)
    assert client.unread_count() == 2
    latest = client.latest_unread(3)
    assert len(latest) == 2  # the fake returns the same header for both ids
    assert latest[0]["subject"] == "Assignment due"
    client.close()


def test_gmail_client_login_failure() -> None:
    class _BadIMAP:
        def __init__(self, *args):
            raise ConnectionError("no network")

    client = GmailClient("g@example.com", "secret", imap_factory=_BadIMAP)
    assert client.unread_count() is None


def test_gmail_handler_no_creds(tmp_path) -> None:
    ctx = _Ctx(project_root=str(tmp_path))
    skills.gmail_unread(ctx, "mere kitne email aaye")
    assert any("app password" in line.lower() for line in ctx.said)


def test_gmail_handler_with_mock(monkeypatch, tmp_path):
    (tmp_path / "gmail_creds.json").write_text(json.dumps(
        {"email": "g@example.com", "app_password": "secret"}
    ))

    class _FakeClient:
        def __init__(self, *args):
            pass

        def unread_count(self):
            return 2

        def latest_unread(self, count=3):
            return [{"from": "prof@example.com", "subject": "Assignment due"}]

        def close(self):
            pass

    monkeypatch.setattr(skills, "GmailClient", _FakeClient)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.gmail_unread(ctx, "mere kitne email aaye")
    assert any("2 unread" in line for line in ctx.said)
    ctx = _Ctx(project_root=str(tmp_path))
    skills.gmail_unread(ctx, "email dikhao")
    assert any("Assignment due" in line for line in ctx.said)


# ------------------------------------------------------------- battery saver


def test_config_battery_saver(monkeypatch) -> None:
    assert Config.load(None).battery_saver is False
    monkeypatch.setenv("PETER_BATTERY_SAVER", "1")
    assert Config.load(None).battery_saver is True


def test_battery_saver_command() -> None:
    ctx = _Ctx()
    skills._battery_saver_command(ctx, "battery saver on")
    assert ctx.battery_saver is True
    assert ctx.nudges_enabled is False
    skills._battery_saver_command(ctx, "battery saver off")
    assert ctx.battery_saver is False
    skills._battery_saver_command(ctx, "battery saver")
    assert any("off" in line for line in ctx.said)


def test_assistant_battery_saver_shortens_replies(tmp_path, capsys) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.set_battery_saver(True)
    assert assistant.wake_word is False
    assert assistant.nudges_enabled is False
    assistant.say("First sentence. Second sentence here.")
    out = capsys.readouterr().out
    assert "First sentence." in out
    assert "Second sentence" not in out


def test_main_flags() -> None:
    args = main_module.build_parser().parse_args(
        ["--telegram", "--battery-saver", "--text"]
    )
    assert args.telegram and args.battery_saver and args.text


# ------------------------------------------------------------- conversation


def test_conversation_context_basics() -> None:
    context = ConversationContext()
    assert context.last_user() is None
    context.add("user", "what is the time")
    context.add("peter", "It is 9 am.")
    context.add("user", "aur batao")
    assert context.last_user() == "what is the time"
    assert context.last_peter() == "It is 9 am."
    for i in range(10):
        context.add("user", f"question {i}")
    assert len(context.turns) == 6  # only the last few turns are kept


def test_conversation_resolve_repeat_and_remember() -> None:
    context = ConversationContext()
    context.add("user", "what is the weather in delhi")
    context.note_city("delhi")
    context.note_topic("delhi")
    assert context.resolve("uske baad kya") == ("repeat", "what is the weather in delhi")
    assert context.resolve("wahan ka mausam kaisa hai") == ("weather", "delhi")
    assert context.resolve("usko yaad rakhna") == ("remember", "delhi")
    context.add("user", "aur batao")
    # A follow-up twice still repeats the original question.
    assert context.resolve("aur batao") == ("repeat", "what is the weather in delhi")


def test_conversation_resolve_does_not_swallow_commands() -> None:
    context = ConversationContext()
    context.add("user", "what is the time")
    assert context.resolve("remember that my favourite colour is blue") is None
    assert context.resolve("continue the quiz") is None
    assert context.resolve("what is the time") is None
    assert context.resolve("usko yaad rakhna") == ("remember", None)
    assert context.resolve("wahan ka mausam") is None  # no city noted yet


def test_assistant_followups(tmp_path, capsys) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("aur batao")
    assert "nothing to continue" in capsys.readouterr().out
    assistant.handle("what is the time")
    capsys.readouterr()  # clear the buffer (the repeat below re-runs it)
    assistant.handle("aur batao")
    second = capsys.readouterr().out
    assert "Peter:" in second  # the time question ran again
    assistant.handle("usko yaad rakhna")
    assert "anything to remember" in capsys.readouterr().out


def test_assistant_notes_weather_topic(monkeypatch, tmp_path) -> None:
    assistant = Assistant(Config.load(None), project_root=str(tmp_path), text_mode=True)
    assistant.handle("weather in delhi")
    assert assistant.context.last_city == "delhi"


# ------------------------------------------------------------- sync (v3.4.0)


def test_sync_habits_and_alarms_round_trip(tmp_path) -> None:
    root = str(tmp_path)
    memory_path = os.path.join(root, "memory.json")
    schedules_path = os.path.join(root, "schedules.json")
    habits_path = os.path.join(root, "habits.json")
    alarms_path = os.path.join(root, "alarms.json")
    save_json_file(memory_path, {"my favourite colour": "blue"})
    save_json_file(schedules_path, [])
    save_json_file(habits_path, {"habits": {"exercise": {"done": ["2026-11-30"]}}})
    save_json_file(alarms_path, [{"time": "07:00", "label": "", "last_fired": ""}])
    out_path = os.path.join(root, "peter-sync.json")
    assert export_sync_file(
        root, memory_path, schedules_path, None, out_path,
        habits_path=habits_path, alarms_path=alarms_path,
    )
    payload = json.loads(open(out_path, encoding="utf-8").read())
    assert payload["habits"] == {"exercise": {"done": ["2026-11-30"]}}
    assert payload["alarms"][0]["time"] == "07:00"
    # Import into an empty home: habits + alarms arrive.
    other = tmp_path / "other"
    other.mkdir()
    counts = import_sync_file(
        str(other / "memory.json"), str(other / "schedules.json"), None,
        out_path, habits_path=str(other / "habits.json"),
        alarms_path=str(other / "alarms.json"),
    )
    assert counts["habits"] == 1 and counts["alarms"] == 1
    assert json.loads(open(other / "habits.json", encoding="utf-8").read())[
        "habits"
    ]["exercise"]["done"] == ["2026-11-30"]


def test_sync_old_file_without_habits_still_imports(tmp_path) -> None:
    root = str(tmp_path)
    payload = {
        "app": "peter-sync", "version": 1, "exported_at": "2026-11-29T00:00:00",
        "memory": {"my favourite colour": {"value": "blue", "updated_at": "2026-11-29T00:00:00"}},
        "schedules": [], "reminders": [], "expenses": [], "deadlines": [],
    }
    in_path = os.path.join(root, "old-sync.json")
    save_json_file(in_path, payload)
    counts = import_sync_file(
        os.path.join(root, "memory.json"),
        os.path.join(root, "schedules.json"), None, in_path,
        habits_path=os.path.join(root, "habits.json"),
        alarms_path=os.path.join(root, "alarms.json"),
    )
    assert counts is not None
    assert counts.get("habits") == 0 and counts.get("alarms") == 0
    assert build_sync_data({}, [])["habits"] == {}
    assert build_sync_data({}, [])["alarms"] == []

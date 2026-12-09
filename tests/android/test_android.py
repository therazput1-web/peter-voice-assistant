"""Tests for the Android (Termux) Peter pure helpers.

Run:  python -m pytest tests/android/test_android.py -q
No Termux, microphone or internet needed.
"""

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "android"))

import peter_android as ja


def test_safe_calculate() -> None:
    assert ja.safe_calculate("45 * 12") == 540
    assert ja.safe_calculate("(10 + 5) / 3") == 5.0
    with pytest.raises(ValueError):
        ja.safe_calculate("__import__('os').system('x')")


def test_extract_topic() -> None:
    assert ja.extract_topic("play arijit singh", "play") == "arijit singh"
    assert (
        ja.extract_topic("weather in delhi", "weather in", "weather", "of")
        == "delhi"
    )


def test_parse_reminder() -> None:
    assert ja.parse_reminder("remind me in 5 minutes to call mom") == (5, "call mom")
    assert ja.parse_reminder("remind me in 2 hours to study") == (120, "study")
    assert ja.parse_reminder("remind me in ten minutes to drink water") == (
        10,
        "drink water",
    )
    assert ja.parse_reminder("what is the time") is None


def test_parse_phone_number() -> None:
    assert ja.parse_phone_number("call 9876543210") == "9876543210"
    assert ja.parse_phone_number("call mom") == ""


def test_find_handler_routes() -> None:
    assert ja.find_handler("what is the time") is ja.tell_time
    assert ja.find_handler("remind me in 5 minutes to call mom") is ja.remind
    assert ja.find_handler("blablabla nothing") is None


def test_all_commands_have_descriptions() -> None:
    for entry in ja.COMMANDS:
        assert entry["description"], entry["keywords"]


# --------------------------------------------------------------------------
# v3.0.0 additions: knowledge, security, malware, features, UPI, shortcuts
# --------------------------------------------------------------------------

import hashlib
import json
import subprocess
import time
import zipfile

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


class FakeCtx:
    """Minimal stand-in for AndroidAssistant (say/ask/check_pin/knowledge)."""

    def __init__(self, knowledge=None, private=None, answers=None, pin_ok=True):
        self.knowledge = knowledge if knowledge is not None else dict(ja.KNOWLEDGE)
        self.private_info = private if private is not None else {}
        self.answers = list(answers or [])
        self.asked = []
        self.said = []
        self._pin_ok = pin_ok
        self.tts_engine = None
        self.announce_battery = False
        self.announcement_started = False
        # Handlers speak through ctx._msg(); default to English here so
        # the older assertions keep working. Hindi is covered separately.
        self.lang = "en"
        self.offline = False
        self.gemini_enabled = False

    def _msg(self, key, **kwargs):
        return ja.msg(key, self.lang, **kwargs)

    def offline_recognizer(self):
        return None

    def start_announcement_thread(self):
        self.announcement_started = True

    def say(self, text):
        self.said.append(text)

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0) if self.answers else ""

    def check_pin(self):
        return self._pin_ok


# --- knowledge -------------------------------------------------------------
# The sample user in these tests is the fictional "Alex" (D6). The
# phone loader reads the per-user profile first (~/.peter/profile/),
# then a repo-local knowledge.json, then knowledge.example.json.

ALEX_KNOWLEDGE = {
    "career_goal": "Build a successful career in robotics",
    "college": "Example University",
    "course": "BSc Computer Science",
    "hometown": "Example Town",
    "interests": ["Robotics", "music"],
    "name": "Alex Sharma",
    "semester": "II Sem",
    "section": "Section-B",
    "telegram_bot": "@alex_bot",
    "youtube_channel": {"handle": "@alex-plays", "name": "alex-plays"},
}


def test_knowledge_loader_prefers_profile(tmp_path, monkeypatch) -> None:
    profile = tmp_path / "profile"
    profile.mkdir()
    with open(profile / "knowledge.json", "w", encoding="utf-8") as f:
        json.dump(ALEX_KNOWLEDGE, f)
    monkeypatch.setattr(ja, "PROFILE_DIR", str(profile))
    assert ja.load_knowledge()["name"] == "Alex Sharma"
    assert ja.load_knowledge()["college"] == "Example University"


def test_knowledge_loader_falls_back_to_example(monkeypatch) -> None:
    monkeypatch.setattr(ja, "PROFILE_DIR", "/nonexistent/profile-dir")
    monkeypatch.setattr(ja, "KNOWLEDGE_PATH", "/nonexistent/knowledge.json")
    knowledge = ja.load_knowledge()
    assert knowledge["name"] == "Your Name"
    assert knowledge["college"] == "Your College"


def test_knowledge_file_has_no_sensitive_data() -> None:
    path = os.path.join(REPO_ROOT, "knowledge.example.json")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # Patterns, not literals, so the sensitive values never appear in the
    # repo at all — not even in the tests.
    assert not re.search(r"\d{10}", text), "phone number in knowledge.example.json"
    assert not re.search(
        r"\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December) \d{4}",
        text,
    ), "date of birth in knowledge.example.json"
    assert not re.search(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text
    ), "email address in knowledge.example.json"


def test_answer_about_user_android() -> None:
    assert "Alex Sharma" in ja.answer_about_user("mera naam kya hai", ALEX_KNOWLEDGE)
    assert "Example University" in ja.answer_about_user(
        "main kahan padhta hoon", ALEX_KNOWLEDGE
    )
    assert ja.answer_about_user("what is my favourite food", ALEX_KNOWLEDGE) is None
    assert ja.load_knowledge_file("/nonexistent/path.json") == {}


def test_about_user_handler_uses_loaded_knowledge() -> None:
    ctx = FakeCtx(knowledge=dict(ALEX_KNOWLEDGE))
    ja.about_user(ctx, "mera naam kya hai")
    assert any("Alex Sharma" in line for line in ctx.said)


# --- link safety ------------------------------------------------------------

def test_link_check_safe_url() -> None:
    verdict, reasons = ja.check_link("https://www.google.com")
    assert verdict == "SAFE"
    assert reasons == []


def test_link_check_fake_lottery_otp_link_is_khatra() -> None:
    verdict, reasons = ja.check_link("http://bit.ly/win-lottery-otp-verify-now")
    assert verdict == "KHATRA"
    assert len(reasons) >= 3


def test_link_check_handler_says_verdict() -> None:
    ctx = FakeCtx()
    ja.check_link_command(ctx, "check this link https://www.google.com")
    assert any("SAFE" in line for line in ctx.said)


# --- password strength ------------------------------------------------------

def test_password_strength_ratings() -> None:
    score, label, _ = ja.password_strength("12345")
    assert label == "Weak" and score <= 1
    _, label, _ = ja.password_strength("AlexSharma2026")
    assert label in ("Medium", "Strong")
    score, label, tips = ja.password_strength("Alex@2026!Secure")
    assert label == "Strong" and score >= 4 and tips == []


def test_password_check_never_echoes_password() -> None:
    ctx = FakeCtx()
    ja.password_check(ctx, "check my password strength hunter2")
    joined = " ".join(ctx.said)
    assert "hunter2" not in joined
    assert "Weak" in joined
    assert "did not store or send" in joined


# --- PIN lock ---------------------------------------------------------------

def test_pin_hash_and_verify() -> None:
    expected = hashlib.sha256(b"1234").hexdigest()
    assert ja.verify_pin("1234", expected)
    assert not ja.verify_pin("0000", expected)
    assert not ja.verify_pin("1234", "")


def test_load_pin_hash_from_config(tmp_path, monkeypatch) -> None:
    cfg = tmp_path / "peter_config.json"
    cfg.write_text(json.dumps({"pin_sha256": "abc123"}))
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(cfg))
    assert ja.load_pin_hash() == "abc123"
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(tmp_path / "missing.json"))
    assert ja.load_pin_hash() == ""


def test_pin_gate_blocks_call_when_locked() -> None:
    ctx = FakeCtx(pin_ok=False)
    ja.call_number(ctx, "call 9876543210")
    assert ctx.said == []


# --- malware scan -----------------------------------------------------------

def _make_apk(path, manifest_text=None):
    with zipfile.ZipFile(path, "w") as zf:
        if manifest_text is not None:
            zf.writestr("AndroidManifest.xml", manifest_text)


def test_malware_scan_flags_dangerous_combo(tmp_path) -> None:
    apk = tmp_path / "evil.apk"
    _make_apk(
        apk,
        "com.evil.app\n"
        "android.permission.SEND_SMS\n"
        "android.permission.READ_CONTACTS\n"
        "android.permission.RECEIVE_BOOT_COMPLETED\n",
    )
    verdict, package, reasons = ja.scan_apk_file(str(apk))
    assert verdict == "SUSPICIOUS"
    assert any("SMS-fraud" in r for r in reasons)


def test_malware_scan_flags_fake_system_package(tmp_path) -> None:
    apk = tmp_path / "fake.apk"
    _make_apk(apk, "com.systemupdate.fake\nandroid.permission.INTERNET\n")
    verdict, package, reasons = ja.scan_apk_file(str(apk))
    assert verdict == "SUSPICIOUS"
    assert package == "com.systemupdate.fake"
    assert any("fake system app" in r for r in reasons)


def test_malware_scan_flags_space_separated_manifest(tmp_path) -> None:
    """Regression: permissions/package embedded in one long printable run
    (spaces/quotes instead of newlines) must still be found."""
    apk = tmp_path / "evil2.apk"
    _make_apk(
        apk,
        'package="com.evil.systemupdate" android.permission.SEND_SMS '
        "android.permission.READ_CONTACTS "
        "android.permission.RECEIVE_BOOT_COMPLETED",
    )
    verdict, package, reasons = ja.scan_apk_file(str(apk))
    assert verdict == "SUSPICIOUS"
    assert package == "com.evil.systemupdate"
    assert any("SMS-fraud" in r for r in reasons)
    assert any("fake system app" in r for r in reasons)


def test_malware_scan_passes_clean_apk(tmp_path) -> None:
    apk = tmp_path / "clean.apk"
    _make_apk(apk, "com.clean.app\nandroid.permission.INTERNET\n")
    verdict, package, reasons = ja.scan_apk_file(str(apk))
    assert verdict == "SAFE"
    assert reasons == []


def test_malware_scan_folder_and_missing_manifest(tmp_path) -> None:
    _make_apk(tmp_path / "a.apk", "com.clean.app\nandroid.permission.INTERNET\n")
    _make_apk(tmp_path / "b.apk", None)
    results = ja.scan_apks_in_folder(str(tmp_path))
    assert len(results) == 2
    by_name = {os.path.basename(p): v for p, v, _, _ in results}
    assert by_name["a.apk"] == "SAFE"
    assert by_name["b.apk"] == "SUSPICIOUS"


def test_malware_scan_handler_reports(tmp_path) -> None:
    _make_apk(tmp_path / "evil.apk", "com.evil.app\nandroid.permission.SEND_SMS\nandroid.permission.READ_SMS\n")
    ctx = FakeCtx()
    ja.malware_scan(ctx, f"check this file {tmp_path / 'evil.apk'}")
    joined = " ".join(ctx.said)
    assert "SUSPICIOUS" in joined
    assert "do not install them" in joined


# --- phone security status ---------------------------------------------------

def test_phone_security_status_is_honest_on_this_vm() -> None:
    facts = dict(ja.get_phone_security_status())
    assert "Could not determine" in facts["Encryption"]
    assert "Could not determine" in facts["Screen lock"]
    assert "Termux:API" in facts


# --- new pure features --------------------------------------------------------

def test_parse_timer_android() -> None:
    assert ja.parse_timer("set a timer for 5 minutes") == 300
    assert ja.parse_timer("remind me in 1 hour 30 minutes") == 5400
    assert ja.parse_timer("hello") is None
    assert ja.format_duration(90) == "1 minute 30 seconds"


def test_convert_units_android() -> None:
    assert ja.convert_units(5, "km", "miles") == pytest.approx(3.10686, abs=0.001)
    assert ja.convert_units(32, "f", "celsius") == pytest.approx(0.0)
    assert ja.convert_units(5, "km", "kg") is None
    assert ja.parse_unit_command("convert 5 km to miles") == (5.0, "km", "miles")


def test_translate_hindi_android() -> None:
    assert ja.translate_hindi("samay kya hai") == "time kya "
    assert ja.translate_hindi("mausam kaisa hai") == "weather  "
    assert ja.translate_hindi("kholo youtube") == "open youtube"
    assert ja.greeting_for_hour(9) == "Good morning"
    assert ja.greeting_for_hour(23) == "Good night"


def test_news_dictionary_currency_parsing_android() -> None:
    xml = """<rss><channel>
    <item><title>First headline</title></item>
    <item><title>Second headline</title></item>
    </channel></rss>"""
    assert ja.parse_news_rss(xml) == ["First headline", "Second headline"]
    data = [{"meanings": [{"definitions": [{"definition": "Joy.", "example": "Pure joy."}]}]}]
    assert "Joy." in ja.parse_dictionary_response(data)
    assert ja.parse_currency_command("convert 100 usd to inr") == (100.0, "USD", "INR")
    assert ja.format_currency(100, "USD", "INR", {"INR": 83.5}) == "100 USD is 8,350.00 INR."


def test_timer_handler_fires_android() -> None:
    ctx = FakeCtx()
    ja.set_timer(ctx, "set a timer for 1 second")
    assert any("Timer set for 1 second" in line for line in ctx.said)
    time.sleep(1.5)
    assert any("Timer finished" in line for line in ctx.said)


# --- UPI payments -----------------------------------------------------------

def test_upi_id_validation() -> None:
    assert ja.is_valid_upi_id("rahul@okhdfcbank")
    assert ja.is_valid_upi_id("mom@paytm")
    assert not ja.is_valid_upi_id("no-at-sign")
    assert not ja.is_valid_upi_id("has space@okhdfcbank")
    assert not ja.is_valid_upi_id("@okhdfcbank")
    assert not ja.is_valid_upi_id("rahul@")


def test_build_upi_link_params() -> None:
    link = ja.build_upi_link("rahul@okhdfcbank", "rahul", 500)
    assert link.startswith("upi://pay?")
    assert "pa=rahul%40okhdfcbank" in link
    assert "pn=rahul" in link
    assert "am=500" in link
    assert "cu=INR" in link
    assert ja.build_upi_link("a@b", "Ramesh Kumar", 250) .count("pn=Ramesh+Kumar") == 1


def test_parse_payment_command() -> None:
    assert ja.parse_payment_command("pay 500 to mom") == (500.0, "mom")
    assert ja.parse_payment_command("pay rs 1,250 to rahul@okhdfcbank") == (
        1250.0,
        "rahul@okhdfcbank",
    )
    assert ja.parse_payment_command("pay 500") == (None, None)
    assert ja.parse_payment_command("hello") == (None, None)


def test_confirmations_needed() -> None:
    assert ja.confirmations_needed(500) == 1
    assert ja.confirmations_needed(1000) == 1
    assert ja.confirmations_needed(1001) == 2
    assert ja.confirmations_needed(5000) == 2


def test_payee_save_load_resolve(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "PAYEES_PATH", str(tmp_path / "payees.json"))
    assert ja.load_payees() == {}
    assert ja.save_payee("mom", "mom@okhdfcbank")
    assert not ja.save_payee("bad", "not-a-upi-id")
    assert ja.load_payees() == {"mom": "mom@okhdfcbank"}
    payees = ja.load_payees()
    assert ja.resolve_payee("mom", payees) == "mom@okhdfcbank"
    assert ja.resolve_payee("Mom", payees) == "mom@okhdfcbank"
    assert ja.resolve_payee("rahul@okhdfcbank", payees) == "rahul@okhdfcbank"
    assert ja.resolve_payee("nobody", payees) is None


def test_upi_pay_builds_link_without_opening(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "PAYEES_PATH", str(tmp_path / "payees.json"))
    ja.save_payee("mom", "mom@okhdfcbank")
    ctx = FakeCtx(answers=["yes"])
    ja.upi_pay(ctx, "pay 500 to mom")
    joined = " ".join(ctx.said)
    # On this VM termux-open is missing, so nothing really opens — but the
    # prefilled link must be built correctly and shown, never sent.
    assert "upi://pay?pa=mom%40okhdfcbank" in joined
    assert "am=500" in joined
    assert "never ask for or handle your UPI PIN" in joined


def test_upi_pay_double_confirmation_above_1000(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "PAYEES_PATH", str(tmp_path / "payees.json"))
    ja.save_payee("mom", "mom@okhdfcbank")
    ctx = FakeCtx(answers=["yes", "no"])
    ja.upi_pay(ctx, "pay 1500 to mom")
    joined = " ".join(ctx.said)
    assert "cancelled" in joined.lower()
    assert "upi://pay?" not in joined
    ctx2 = FakeCtx(answers=["yes", "yes"])
    ja.upi_pay(ctx2, "pay 1500 to mom")
    assert "upi://pay?pa=mom%40okhdfcbank" in " ".join(ctx2.said)
    assert "am=1500" in " ".join(ctx2.said)


def test_upi_pay_unknown_payee_asks_to_save() -> None:
    ctx = FakeCtx()
    ja.upi_pay(ctx, "pay 500 to nobody")
    assert any("do not have a UPI ID" in line for line in ctx.said)


def test_upi_pay_pin_gate_blocks() -> None:
    ctx = FakeCtx(pin_ok=False)
    ja.upi_pay(ctx, "pay 500 to rahul@okhdfcbank")
    assert ctx.said == []


def test_save_payee_handler_validates() -> None:
    ctx = FakeCtx()
    ja.save_payee_command(ctx, "save payee mom not-a-upi-id")
    assert any("does not look like a UPI ID" in line for line in ctx.said)


# --- device handlers fail gracefully on this VM (no Termux) -----------------

def test_photo_location_clipboard_vibrate_whatsapp_graceful() -> None:
    ctx = FakeCtx()
    ja.take_photo(ctx, "take a photo")
    assert any("could not take a photo" in line.lower() for line in ctx.said)
    ctx = FakeCtx()
    ja.my_location(ctx, "where am i")
    assert any("could not get your location" in line.lower() for line in ctx.said)
    ctx = FakeCtx()
    ja.clipboard_set(ctx, "copy hello to clipboard")
    assert any("could not copy" in line.lower() for line in ctx.said)
    ctx = FakeCtx()
    ja.clipboard_get(ctx, "what is in my clipboard")
    assert any("could not read the clipboard" in line.lower() for line in ctx.said)
    ctx = FakeCtx()
    ja.vibrate_command(ctx, "vibrate")
    assert any("Termux:API" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.whatsapp_message(ctx, "whatsapp 9876543210 hello")
    assert any("could not open WhatsApp" in line for line in ctx.said)


# --- routing ----------------------------------------------------------------

def test_android_routing_v3() -> None:
    cases = {
        "set a timer for 5 minutes": "set_timer",
        "convert 5 km to miles": "convert",
        "meaning of serendipity": "dictionary",
        "motivate me": "quote",
        "open file report": "open_file_by_name",
        "take a photo": "take_photo",
        "where am i": "my_location",
        "copy hello to clipboard": "clipboard_set",
        "what is in my clipboard": "clipboard_get",
        "vibrate": "vibrate_command",
        "whatsapp 9876543210 hello": "whatsapp_message",
        "pay 500 to mom": "upi_pay",
        "save payee mom mom@okhdfcbank": "save_payee_command",
        "check this link https://example.com": "check_link_command",
        "phone security check": "phone_security",
        "scan for malware": "malware_scan",
        "mera naam kya hai": "about_user",
        "hello": "hello",
        "open whatsapp": "open_something",
        "play hello": "play",
    }
    for query, want in cases.items():
        handler = ja.find_handler(query)
        assert handler is not None, query
        assert handler.__name__ == want, (query, handler.__name__)


# --- home-screen shortcuts ----------------------------------------------------

def test_shortcut_scripts_exist_and_parse() -> None:
    # NOTE (P6 follow-up): the exec bit is deliberately NOT asserted.
    # Git tracks these scripts as mode 100644 and the snapshot push
    # does not preserve the working copy's 770, so os.access(X_OK)
    # fails in every fresh clone. What matters is that each script
    # is directly runnable where it runs (Termux): a Termux bash
    # shebang plus a clean `bash -n` parse.
    for name in ("peter.sh", "peter-text.sh"):
        path = os.path.join(REPO_ROOT, "android", "shortcuts", name)
        assert os.path.isfile(path), name
        with open(path, encoding="utf-8") as f:
            text = f.read()
        assert text.startswith(
            "#!/data/data/com.termux/files/usr/bin/bash"
        ), name
        result = subprocess.run(["bash", "-n", path], capture_output=True)
        assert result.returncode == 0, name
        assert "INSTALL_PATH" in text
        assert "peter_android.py" in text
    with open(os.path.join(REPO_ROOT, "android", "shortcuts", "peter-text.sh"), encoding="utf-8") as f:
        assert "--text" in f.read()


# --------------------------------------------------------------------------
# v3.0.0 (JARVIS-analysis batch) — memory, history, scheduler, web Q&A,
# directions, translate, cricket, Wi-Fi, speed, wallpaper, battery, voice
# --------------------------------------------------------------------------

import datetime


def test_parse_remember_android() -> None:
    assert ja.parse_remember("remember that my favourite colour is blue") == (
        "my favourite colour",
        "blue",
    )
    assert ja.parse_remember("hello") is None
    assert "blue" in ja.recall_memory({"my favourite colour": "blue"})
    assert ja.answer_from_memory(
        "what is my favourite colour", {"my favourite colour": "blue"}
    ) == "Your favourite colour is blue."


def test_history_android(tmp_path) -> None:
    path = str(tmp_path / "history.json")
    ja.append_history(path, "what is the time")
    ja.append_history(path, "tell me a joke")
    entries = ja.read_history(path)
    assert [e["command"] for e in entries] == ["what is the time", "tell me a joke"]


def test_schedule_android() -> None:
    assert ja.parse_schedule("remind me every day at 7 am to study") == ("07:00", "study")
    assert ja.parse_schedule("remind me every day at 19:30 to revise") == ("19:30", "revise")
    assert ja.parse_schedule("remind me in 5 minutes to call mom") is None
    now = datetime.datetime(2026, 11, 29, 7, 0)
    schedules = [{"time": "07:00", "task": "study", "last_fired": ""}]
    assert ja.due_schedules(schedules, now) == schedules


def test_web_qa_android() -> None:
    assert ja.is_question("who wrote the Ramayana")
    assert not ja.is_question("open youtube")
    assert ja.parse_duckduckgo_response({"AbstractText": "Paris is the capital."}) == (
        "Paris is the capital."
    )
    assert ja.parse_duckduckgo_response({"AbstractText": "", "RelatedTopics": []}) is None


def test_directions_translate_wifi_android() -> None:
    url = ja.build_directions_url("Delhi")
    assert url.startswith("https://www.google.com/maps/dir/?api=1&destination=")
    assert ja.parse_translate_command("translate hello to hindi") == ("hello", "hindi")
    assert ja.parse_mymemory_response({"responseData": {"translatedText": "नमस्ते"}}) == "नमस्ते"
    assert ja.parse_mymemory_response(
        {"responseData": {"translatedText": "MYMEMORY WARNING: quota over"}}
    ) is None
    assert ja.parse_wifi_connectioninfo({"ssid": "HomeNet"}) == "HomeNet"
    assert ja.parse_wifi_connectioninfo({}) is None


def test_search_notes_and_wallpaper_android(tmp_path) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("[2026-11-29] buy milk tomorrow\n[2026-11-29] call mom\n")
    assert ja.search_notes(str(notes), "milk") == ["[2026-11-29] buy milk tomorrow"]
    wallpapers = tmp_path / "Wallpapers"
    wallpapers.mkdir()
    (wallpapers / "a.jpg").write_bytes(b"fake")
    (wallpapers / "b.png").write_bytes(b"fake")
    assert ja.pick_wallpaper(str(wallpapers)) in (
        str(wallpapers / "a.jpg"),
        str(wallpapers / "b.png"),
    )
    assert ja.pick_wallpaper(str(tmp_path / "missing")) is None
    assert ja.battery_announcement_text(82, "07:00 PM") == (
        "It is 07:00 PM. Your battery is at 82 percent."
    )
    assert ja.next_voice_index(1, 2) == 0
    assert ja.next_voice_index(0, 0) is None


def test_remember_recall_handlers_android(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    ctx = FakeCtx()
    ja.remember(ctx, "remember that my favourite colour is blue")
    assert any("will remember" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.recall(ctx, "what do you remember")
    assert any("favourite colour is blue" in line for line in ctx.said)
    # about_user falls back to taught memory for unknown questions.
    ctx = FakeCtx()
    ja.about_user(ctx, "what is my favourite colour")
    assert any("blue" in line for line in ctx.said)


def test_history_and_schedule_handlers_android(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    monkeypatch.setattr(ja, "SCHEDULES_PATH", str(tmp_path / "schedules.json"))
    ja.append_history(ja.HISTORY_PATH, "what is the time")
    ctx = FakeCtx()
    ja.show_history(ctx, "show my history")
    assert any("what is the time" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.schedule_reminder(ctx, "remind me every day at 7 am to study")
    assert any("07:00" in line and "study" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.list_reminders(ctx, "show my reminders")
    assert any("07:00" in line for line in ctx.said)


def test_notes_search_handler_android(tmp_path, monkeypatch) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("[2026-11-29] buy milk tomorrow\n")
    monkeypatch.setattr(ja, "NOTES_PATH", str(notes))
    ctx = FakeCtx()
    ja.search_my_notes(ctx, "find in my notes milk")
    assert any("buy milk" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.search_my_notes(ctx, "find in my notes nothing")
    assert any("did not find" in line for line in ctx.said)


def test_help_handler_android() -> None:
    ctx = FakeCtx()
    ja.help_command(ctx, "what can you do")
    joined = " ".join(ctx.said)
    assert "I can do these things" in joined
    assert "time" in joined.lower()


def test_wallpaper_voice_wifi_graceful_android() -> None:
    ctx = FakeCtx()
    ja.change_wallpaper(ctx, "change my wallpaper")
    assert any("did not find any wallpaper" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.battery_announcements_on(ctx, "battery announcements on")
    assert ctx.announce_battery is True
    assert ctx.announcement_started is True
    assert any("Battery announcements on" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.change_voice(ctx, "change your voice")
    assert any("not available here" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.wifi_status(ctx, "which wifi am i on")
    assert any("could not check" in line.lower() for line in ctx.said)


# Live-network tests are gated behind PETER_LIVE_NETWORK (same
# pytest.mark.skipif convention as the openssl/agentdojo gates
# elsewhere in the suite): the default run must stay deterministic
# offline, and the mocked variant below covers the same handlers
# without the network.
@pytest.mark.skipif(
    not os.environ.get("PETER_LIVE_NETWORK"),
    reason="live-network test: set PETER_LIVE_NETWORK=1 to run "
    "(needs speed.cloudflare.com + static.cricinfo.com)",
)
def test_speed_and_cricket_live_android() -> None:
    ctx = FakeCtx()
    ja.speed_test(ctx, "check my internet speed")
    assert any("download speed" in line.lower() for line in ctx.said)
    ctx = FakeCtx()
    ja.cricket(ctx, "cricket score")
    assert any("cricket" in line.lower() for line in ctx.said)


def test_speed_and_cricket_mocked_android(monkeypatch) -> None:
    """Same handlers/assertions as the live test, with canned payloads.

    speed.cloudflare.com returned 403 in this VM (Phase 9), so the
    live test flakes here; the mock serves exactly the 1,000,000 bytes
    the handler requests plus a realistic Cricinfo RSS feed, and the
    ping step is stubbed with a realistic reply so the ping branch
    (only sometimes reached live) is exercised every run.
    """

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self._payload

    def _fake_urlopen(req, *args, **kwargs):
        url = getattr(req, "full_url", "")
        if "speed.cloudflare.com" in url:
            # Exactly the ?bytes=1000000 the handler requests.
            return FakeResponse(b"x" * 1_000_000)
        if "static.cricinfo.com" in url:
            return FakeResponse(
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<rss version="2.0"><channel>'
                b"<title>Live Cricket Scores</title>"
                b"<item><title>India 287/4 (48.2 overs) v Australia, 1st ODI</title></item>"
                b"<item><title>England 152/3 (20 overs) v Pakistan, 2nd T20I</title></item>"
                b"</channel></rss>"
            )
        raise AssertionError(f"unexpected urlopen call: {url!r}")

    def _fake_run_cmd(args, timeout=15):
        assert args[:2] == ["ping", "-c"], args
        return True, "64 bytes from 8.8.8.8: icmp_seq=1 ttl=117 time=12.3 ms\n"

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    monkeypatch.setattr(ja, "run_cmd", _fake_run_cmd)

    ctx = FakeCtx()
    ja.speed_test(ctx, "check my internet speed")
    # Same assertion as the live test, plus the formatted speed and the
    # parsed ping the live run only sometimes reaches.
    assert any("download speed" in line.lower() for line in ctx.said)
    spoken = " ".join(ctx.said)
    assert re.search(r"about \d+\.\d\d Mbps", spoken)
    assert "Ping is 12.3 milliseconds" in spoken
    ctx = FakeCtx()
    ja.cricket(ctx, "cricket score")
    assert any("cricket" in line.lower() for line in ctx.said)
    spoken = " ".join(ctx.said)
    assert "India 287/4" in spoken
    assert "England 152/3" in spoken


def test_translate_mocked_android(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"responseData": {"translatedText": "नमस्ते"}}
            ).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: FakeResponse())
    ctx = FakeCtx()
    ja.translate(ctx, "translate hello to hindi")
    assert any("In hindi: नमस्ते" in line for line in ctx.said)


def test_web_fallback_android(monkeypatch, tmp_path, capsys):
    # NOTE: the question must reach the DuckDuckGo fallback (_ask_web)
    # instead of a skill handler. "what is ..." is claimed by the
    # Wikipedia handler ("what is" keyword) whenever the `wikipedia`
    # package is installed — as it is in CI (requirements.txt) — and
    # that handler answers over `requests`, which this urlopen mock
    # never sees, so the mocked answer is never spoken. "why is the
    # sky blue" matches no handler, so the mocked instant answer is
    # the one spoken, in every environment.
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"AbstractText": "The sky is blue because air molecules scatter blue sunlight."}
            ).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: FakeResponse())
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.handle("why is the sky blue")
    out = capsys.readouterr().out
    assert "From the web: The sky is blue because air molecules scatter blue sunlight." in out
    # History is recorded, but a password check never is.
    assistant.handle("check my password strength hunter2")
    history = ja.load_json_file(str(tmp_path / "history.json"))
    assert not any("hunter2" in e["command"] for e in history)


def test_android_routing_batch2() -> None:
    cases = {
        "remember that my favourite colour is blue": "remember",
        "what do you remember": "recall",
        "what can you do": "help_command",
        "show my history": "show_history",
        "remind me every day at 7 am to study": "schedule_reminder",
        "show my reminders": "list_reminders",
        "find in my notes milk": "search_my_notes",
        "directions to delhi": "directions",
        "translate hello to hindi": "translate",
        "cricket score": "cricket",
        "which wifi am i on": "wifi_status",
        "check my internet speed": "speed_test",
        "change my wallpaper": "change_wallpaper",
        "battery announcements on": "battery_announcements_on",
        "change your voice": "change_voice",
    }
    for query, want in cases.items():
        handler = ja.find_handler(query)
        assert handler is not None, query
        assert handler.__name__ == want, (query, handler.__name__)


# --------------------------------------------------------------------------
# v3.1.0 — fast replies, continuous listening, Hindi default, FLAC
# --------------------------------------------------------------------------

import struct as _struct


def _make_wav_header(channels=1, bits=16):
    header = bytearray(44)
    header[0:4] = b"RIFF"
    header[8:12] = b"WAVE"
    header[12:16] = b"fmt "
    _struct.pack_into("<H", header, 20, 1)  # PCM
    _struct.pack_into("<H", header, 22, channels)
    _struct.pack_into("<H", header, 34, bits)
    return bytes(header)


def test_rms_int16() -> None:
    assert ja.rms_int16(b"") == 0.0
    assert ja.rms_int16(b"\x00\x00\x00\x00") == 0.0
    assert ja.rms_int16(_struct.pack("<4h", 1000, -1000, 1000, -1000)) == 1000.0
    assert ja.rms_of_pcm(bytes([128, 128, 128]), sample_width=1) == 0.0
    assert ja.rms_of_pcm(_struct.pack("<2h", 0, 3000)) == pytest.approx(2121.32, abs=0.01)


def test_wav_pcm_params() -> None:
    assert ja.wav_pcm_params(_make_wav_header(1, 16)) == (2, 1)
    assert ja.wav_pcm_params(_make_wav_header(2, 16)) == (2, 2)
    assert ja.wav_pcm_params(_make_wav_header(1, 8)) == (1, 1)
    assert ja.wav_pcm_params(b"not a wav file at all, far too short") is None
    assert ja.wav_pcm_params(b"") is None


def test_decide_listening_stop() -> None:
    # Time cap wins over everything.
    assert ja.decide_listening_stop(30.0, True, 0.0, 30)
    assert ja.decide_listening_stop(31.0, False, 0.0, 30)
    # No speech yet: keep waiting, then give up.
    assert not ja.decide_listening_stop(3.0, False, 0.0, 30)
    assert ja.decide_listening_stop(5.0, False, 0.0, 30)
    # Speech heard: stop only after 1.5s of silence.
    assert not ja.decide_listening_stop(10.0, True, 1.0, 30)
    assert ja.decide_listening_stop(10.0, True, 1.5, 30)
    assert ja.decide_listening_stop(10.0, True, 2.0, 30)


def test_recognition_languages() -> None:
    assert ja.recognition_languages("hi") == ("hi-IN", "en-IN")
    assert ja.recognition_languages("en") == ("en-IN", "hi-IN")
    assert ja.recognition_languages("xx") == ("hi-IN", "en-IN")


def test_hindi_core_strings() -> None:
    assert "पीटर" in ja.msg("greeting", "hi", part="शुभ रात्रि", name="Alex")
    assert "अलविदा" in ja.msg("goodbye", "hi", name="Alex")
    assert "समझ नहीं" in ja.msg("unknown", "hi")
    assert "बजे" in ja.msg("time_is", "hi", time="रात 9:15")
    assert "pkg install flac" in ja.msg("flac_missing", "hi")
    assert "did not understand" in ja.msg("unknown", "en")
    assert "pkg install flac" in ja.msg("flac_missing", "en")
    # Unknown language falls back to Hindi.
    assert "समझ नहीं" in ja.msg("unknown", "xx")


def test_greeting_for_hour_hindi() -> None:
    assert ja.greeting_for_hour(9, "hi") == "शुभ प्रभात"
    assert ja.greeting_for_hour(14, "hi") == "शुभ दोपहर"
    assert ja.greeting_for_hour(19, "hi") == "शुभ संध्या"
    assert ja.greeting_for_hour(23, "hi") == "शुभ रात्रि"
    assert ja.greeting_for_hour(9, "en") == "Good morning"


def test_format_time_date_hindi() -> None:
    assert ja.format_time_hindi(datetime.datetime(2026, 11, 29, 21, 15)) == "रात 9:15"
    assert ja.format_time_hindi(datetime.datetime(2026, 11, 29, 9, 5)) == "सुबह 9:05"
    assert ja.format_time_hindi(datetime.datetime(2026, 11, 29, 13, 30)) == "दोपहर 1:30"
    assert ja.format_date_hindi(datetime.datetime(2026, 11, 29)) == (
        "रविवार, 29 नवंबर 2026"
    )
    assert ja.battery_announcement_text(82, "07:00 PM", "hi") == (
        "अभी 07:00 PM बजे हैं। आपकी बैटरी 82 प्रतिशत है।"
    )


def test_transliterate_devanagari() -> None:
    assert ja.transliterate_devanagari("समय क्या है") == "samay kya hai"
    assert ja.transliterate_devanagari("मौसम कैसा है") == "mausam kaisa hai"
    assert ja.transliterate_devanagari("खोलो यूट्यूब") == "kholo यूट्यूब"
    assert ja.transliterate_devanagari("hello") == "hello"


def test_devanagari_command_routes_to_time(capsys) -> None:
    assistant = ja.AndroidAssistant(text_mode=True)
    assistant.handle("समय क्या है")
    out = capsys.readouterr().out
    assert "बजे" in out


def test_tell_time_date_hindi_and_english() -> None:
    ctx = FakeCtx()
    ctx.lang = "hi"
    ja.tell_time(ctx, "what is the time")
    assert any("बजे" in line for line in ctx.said)
    ctx = FakeCtx()
    ctx.lang = "hi"
    ja.tell_date(ctx, "what is the date")
    assert any("आज" in line for line in ctx.said)
    ctx = FakeCtx()
    ctx.lang = "en"
    ja.tell_time(ctx, "what is the time")
    assert any("It is" in line for line in ctx.said)


def test_weather_handler_hindi_template(monkeypatch):
    class FakeResponse:
        ok = True
        text = "Sunny 25°C"

    class FakeRequests:
        @staticmethod
        def get(url, timeout=10):
            return FakeResponse()

    import sys

    monkeypatch.setitem(sys.modules, "requests", FakeRequests())
    ctx = FakeCtx()
    ctx.lang = "hi"
    ja.weather(ctx, "weather in delhi")
    assert any("मौसम" in line and "Sunny" in line for line in ctx.said)


def test_android_assistant_defaults_hindi() -> None:
    assistant = ja.AndroidAssistant(text_mode=True)
    assert assistant.lang == "hi"
    assert assistant.tts_lang == "hi-IN"
    assert assistant.max_seconds == 30
    assert assistant.record_seconds == 15


def test_lang_and_max_seconds_flags() -> None:
    args = ja.build_parser().parse_args(["--lang", "en"])
    assert args.lang == "en"
    args = ja.build_parser().parse_args(["--max-seconds", "45"])
    assert args.max_seconds == 45
    args = ja.build_parser().parse_args([])
    assert args.lang is None
    assert args.max_seconds == 30
    assert args.seconds == 15


def test_load_lang_preference(tmp_path, monkeypatch) -> None:
    cfg = tmp_path / "peter_config.json"
    cfg.write_text(json.dumps({"lang": "en"}))
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(cfg))
    assert ja.load_lang_preference() == "en"
    cfg.write_text(json.dumps({"lang": "xx"}))
    assert ja.load_lang_preference() == "hi"
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(tmp_path / "missing.json"))
    assert ja.load_lang_preference() == "hi"


def test_say_never_blocks_and_disables_tts_after_failure(monkeypatch):
    """say() returns at once; after every engine fails, TTS stays off.

    The fallback chain tries termux-tts-speak, then espeak-ng, then gTTS
    (when installed). Whatever the chain tries, a second say() after the
    failure must not run any more TTS commands.
    """
    calls = []

    def slow_fail(args, timeout=15):
        time.sleep(1)
        calls.append(args)
        return False, "boom"

    monkeypatch.setattr(ja, "termux_cmd_available", lambda name: True)
    monkeypatch.setattr(ja, "run_cmd", slow_fail)
    assistant = ja.AndroidAssistant(text_mode=False)
    start = time.monotonic()
    assistant.say("hello")
    assert time.monotonic() - start < 2, "say() blocked on TTS"
    deadline = time.monotonic() + 15
    while not assistant._tts_disabled and time.monotonic() < deadline:
        time.sleep(0.2)
    assert assistant._tts_disabled
    assert [c[0] for c in calls[:2]] == ["termux-tts-speak", "espeak-ng"]
    tried = len(calls)
    assistant.say("hello again")
    time.sleep(0.3)
    assert len(calls) == tried, "say() retried TTS after a failure"


def test_listen_voice_falls_back_when_continuous_fails(monkeypatch) -> None:
    monkeypatch.setattr(ja, "termux_cmd_available", lambda name: True)

    def boom(*args, **kwargs):
        raise OSError("no recorder")

    monkeypatch.setattr(ja.subprocess, "Popen", boom)
    monkeypatch.setattr(ja, "run_cmd", lambda args, timeout=15: (True, ""))
    assistant = ja.AndroidAssistant(text_mode=False)
    monkeypatch.setattr(assistant, "_recognise", lambda path: "hello")
    assert assistant.listen_voice() == "hello"


def _fake_sr_module(monkeypatch, recognize):
    import sys
    import types

    class FakeAudioFile:
        def __init__(self, path):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeRecognizer:
        def record(self, source):
            return object()

        def recognize_google(self, audio, language=None):
            return recognize(language)

    fake = types.ModuleType("speech_recognition")
    fake.AudioFile = FakeAudioFile
    fake.Recognizer = FakeRecognizer
    fake.UnknownValueError = type("UnknownValueError", (Exception,), {})
    fake.RequestError = type("RequestError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "speech_recognition", fake)


def test_recognise_reports_missing_flac(monkeypatch, tmp_path) -> None:
    def recognize(language):
        raise OSError(
            "FLAC conversion utility not available - consider installing "
            "the FLAC command line application"
        )

    _fake_sr_module(monkeypatch, recognize)
    wav = tmp_path / "rec.wav"
    wav.write_bytes(_make_wav_header(1, 16) + b"\x00\x00" * 100)
    assistant = ja.AndroidAssistant(text_mode=True)
    said = []
    assistant.say = lambda text: said.append(text)
    assert assistant._recognise(str(wav)) == ""
    assert any("pkg install flac" in line for line in said)


def test_recognise_tries_hindi_then_english(monkeypatch, tmp_path):
    attempts = []

    def recognize(language):
        attempts.append(language)
        if language == "hi-IN":
            raise ja.sys.modules["speech_recognition"].UnknownValueError()
        return "What is the time"

    _fake_sr_module(monkeypatch, recognize)
    wav = tmp_path / "rec.wav"
    wav.write_bytes(_make_wav_header(1, 16) + b"\x00\x00" * 100)
    assistant = ja.AndroidAssistant(text_mode=True)  # Hindi by default
    assistant.say = lambda text: None
    assert assistant._recognise(str(wav)) == "what is the time"
    assert attempts == ["hi-IN", "en-IN"]


def test_recognise_english_first_when_lang_en(monkeypatch, tmp_path):
    attempts = []

    def recognize(language):
        attempts.append(language)
        return "What is the time"

    _fake_sr_module(monkeypatch, recognize)
    wav = tmp_path / "rec.wav"
    wav.write_bytes(_make_wav_header(1, 16) + b"\x00\x00" * 100)
    assistant = ja.AndroidAssistant(text_mode=True, lang="en")
    assistant.say = lambda text: None
    assert assistant._recognise(str(wav)) == "what is the time"
    assert attempts == ["en-IN"]


def test_startup_check_warns_when_flac_missing(monkeypatch, capsys) -> None:
    monkeypatch.setattr(ja, "termux_cmd_available", lambda name: True)
    monkeypatch.setattr(ja, "flac_available", lambda: False)
    assistant = ja.AndroidAssistant(text_mode=False)
    assistant._startup_checks()
    assert "pkg install flac" in capsys.readouterr().out
    monkeypatch.setattr(ja, "flac_available", lambda: True)
    assistant._startup_checks()
    assert "pkg install flac" not in capsys.readouterr().out


def test_listen_voice_drops_stale_recording(monkeypatch, tmp_path):
    """A previous recording must not look like fresh speech to the monitor."""
    stale = tmp_path / ".peter_rec.wav"
    stale.write_bytes(b"loud stale audio")
    monkeypatch.setattr(ja, "REC_PATH", str(stale))
    monkeypatch.setattr(ja, "termux_cmd_available", lambda name: True)
    assistant = ja.AndroidAssistant(text_mode=False)
    seen = {}

    def fake_continuous():
        seen["exists"] = os.path.exists(str(stale))
        return "hello"

    monkeypatch.setattr(assistant, "_listen_continuous", fake_continuous)
    assert assistant.listen_voice() == "hello"
    assert seen["exists"] is False

# --------------------------------------------------------------------------
# v3.2.0 — real VAD, full Hindi, alarm, TTS backup, offline, wake word,
# briefing + timetable, Gemini, sync.
# --------------------------------------------------------------------------

import math
import struct


def test_android_strings_parity() -> None:
    """Every reply key exists in Hindi, English and Bhojpuri with the same placeholders."""
    import re

    placeholder = re.compile(r"\{([a-z_]+)\}")
    assert set(ja.STRINGS["hi"]) == set(ja.STRINGS["en"]) == set(ja.STRINGS["bho"])
    for key in ja.STRINGS["en"]:
        assert set(placeholder.findall(ja.STRINGS["en"][key])) == set(
            placeholder.findall(ja.STRINGS["hi"][key])
        ) == set(placeholder.findall(ja.STRINGS["bho"][key])), key


def test_android_msg_hindi_default() -> None:
    assert ja.msg("time_is", "hi", time="शाम 5:21") == "अभी शाम 5:21 बजे हैं।"
    assert ja.msg("time_is", "en", time="05:21 PM") == "It is 05:21 PM."
    assert ja.msg("timer_set", "hi", label="5 मिनट").startswith("5 मिनट का टाइमर")


def _pcm_frame(samples):
    return struct.pack(
        f"<{len(samples)}h",
        *[max(-32768, min(32767, int(s))) for s in samples],
    )


def test_vad_silence_vs_tone() -> None:
    pytest.importorskip("webrtcvad")
    # Fresh detector: the module-level Vad carries filter state between
    # frames (a tone keeps the next ~4 silence frames classified as
    # speech), so a tone fed by an earlier test in the same process
    # would make this test's silence read as speech.
    ja.reset_vad()
    silence = _pcm_frame([0] * 320)
    tone = _pcm_frame(
        [12000 * math.sin(2 * math.pi * 440 * i / 16000) for i in range(320)]
    )
    assert ja.vad_backend() == "webrtcvad"
    assert ja.vad_is_speech(silence) is False
    assert ja.vad_is_speech(tone) is True


def test_resample_pcm_16k_length_and_tone() -> None:
    # 1 second of 44.1 kHz tone -> ~1 second (16000 samples) of 16 kHz.
    src = _pcm_frame(
        [12000 * math.sin(2 * math.pi * 440 * i / 44100) for i in range(44100)]
    )
    out = ja.resample_pcm_16k(src, 44100, 1, 2)
    assert len(out) == 16000 * 2
    assert ja.rms_int16(out) > 500
    # Same rate passes through unchanged.
    assert ja.resample_pcm_16k(_pcm_frame([1000] * 320), 16000, 1, 2) == _pcm_frame(
        [1000] * 320
    )
    assert ja.resample_pcm_16k(b"", 44100) == b""


def test_wav_header_info() -> None:
    header = (
        b"RIFF" + struct.pack("<I", 36 + 640) + b"WAVE" + b"fmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, 44100, 88200, 2, 16)
        + b"data" + struct.pack("<I", 640)
    )
    assert ja.wav_header_info(header) == (44100, 2, 1)
    assert ja.wav_header_info(b"not a wav") is None


def test_parse_alarm_time_android() -> None:
    assert ja.parse_alarm_time("set alarm 7 am") == (7, 0)
    assert ja.parse_alarm_time("alarm 7:30 pm") == (19, 30)
    assert ja.parse_alarm_time("subah 7 baje ka alarm lagao") == (7, 0)
    assert ja.parse_alarm_time("what is the time") is None


def test_seconds_until_alarm_android() -> None:
    now = datetime.datetime(2026, 11, 29, 18, 0)
    assert ja.seconds_until_alarm(19, 0, now) == 3600
    assert ja.seconds_until_alarm(7, 0, now) == 13 * 3600


def test_classes_today_android() -> None:
    timetable = {
        "monday": [
            {"time": "11:00", "subject": "Python"},
            {"time": "09:00", "subject": "DBMS"},
        ]
    }
    classes = ja.classes_today(timetable, "monday")
    assert [entry["subject"] for entry in classes] == ["DBMS", "Python"]
    assert ja.classes_today({}, "monday") == []
    assert ja.load_timetable("/nonexistent/timetable.json") == {}


def test_set_alarm_handler_android() -> None:
    ctx = FakeCtx()
    ja.set_alarm(ctx, "set alarm 7 am")
    assert any("Alarm set for 07:00" in line for line in ctx.said)


def test_hindi_skill_replies_android() -> None:
    ctx = FakeCtx()
    ctx.lang = "hi"
    ja.set_timer(ctx, "set a timer for 5 minutes")
    assert any("टाइमर लग गया" in line for line in ctx.said)
    ctx = FakeCtx()
    ctx.lang = "hi"
    ja.help_command(ctx, "what can you do")
    assert "मैं ये सब कर सकता हूँ" in " ".join(ctx.said)


def test_hindi_joke_android() -> None:
    ctx = FakeCtx()
    ctx.lang = "hi"
    ja.joke(ctx, "tell me a joke")
    assert ctx.said
    # The Hindi joke must actually be Hindi (Devanagari), not the English pyjokes.
    assert any("\u0900" <= ch <= "\u097f" for line in ctx.said for ch in line)


def test_good_morning_handler_android(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ja, "_fetch_news_titles", lambda limit=3: ["Headline one"])
    monkeypatch.setattr(ja, "_fetch_weather_text", lambda city: "Sunny +28°C")
    monkeypatch.setattr(ja, "TIMETABLE_PATH", str(tmp_path / "missing.json"))
    # Phase 6: the briefing only fetches weather when a default city is
    # configured (PETER_DEFAULT_CITY); set one so the mocked fetch runs.
    monkeypatch.setenv("PETER_DEFAULT_CITY", "Delhi")
    ctx = FakeCtx()
    ja.good_morning(ctx, "good morning")
    joined = " ".join(ctx.said)
    assert "Good morning" in joined
    assert "Sunny +28°C" in joined
    assert "Headline one" in joined
    assert "timetable is empty" in joined


def test_default_city_from_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_DEFAULT_CITY", "Delhi")
    assert ja.default_city() == "Delhi"


def test_default_city_from_profile_config(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    monkeypatch.delenv("PETER_DEFAULT_CITY", raising=False)
    (tmp_path / "config.json").write_text(
        '{"default_city": "Jaipur"}', encoding="utf-8"
    )
    assert ja.default_city() == "Jaipur"


def test_default_city_env_beats_profile_config(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_DEFAULT_CITY", "Patna")
    (tmp_path / "config.json").write_text(
        '{"default_city": "Jaipur"}', encoding="utf-8"
    )
    assert ja.default_city() == "Patna"


def test_default_city_unset_is_empty(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    monkeypatch.delenv("PETER_DEFAULT_CITY", raising=False)
    assert ja.default_city() == ""


def test_default_city_corrupt_profile_falls_back_to_env(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_DEFAULT_CITY", "Patna")
    (tmp_path / "config.json").write_text("{not json", encoding="utf-8")
    assert ja.default_city() == "Patna"


def test_good_morning_skips_weather_without_city(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    monkeypatch.delenv("PETER_DEFAULT_CITY", raising=False)
    calls = []

    def _record(city):
        calls.append(city)
        return "Sunny +28°C"

    monkeypatch.setattr(ja, "_fetch_weather_text", _record)
    monkeypatch.setattr(ja, "_fetch_news_titles", lambda limit=3: ["Headline one"])
    monkeypatch.setattr(ja, "TIMETABLE_PATH", str(tmp_path / "missing.json"))
    ctx = FakeCtx()
    ja.good_morning(ctx, "good morning")
    assert calls == []
    assert "Sunny +28°C" not in " ".join(ctx.said)


def test_weather_handler_uses_default_city(monkeypatch, tmp_path) -> None:
    class FakeResponse:
        ok = True
        text = "Sunny 25°C"

    seen = {}

    class FakeRequests:
        @staticmethod
        def get(url, timeout=10):
            seen["url"] = url
            return FakeResponse()

    import sys

    monkeypatch.setitem(sys.modules, "requests", FakeRequests())
    monkeypatch.setenv("PETER_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("PETER_DEFAULT_CITY", "Patna")
    ctx = FakeCtx()
    ctx.lang = "hi"
    ja.weather(ctx, "weather")
    assert "Patna" in seen["url"]
    assert any("मौसम" in line and "Sunny" in line for line in ctx.said)


def test_gemini_handlers_android(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("PETER_GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ja, "GEMINI_KEY_FILE", str(tmp_path / "no-key.txt"))
    ctx = FakeCtx()
    ja.gemini_on(ctx, "gemini on")
    assert any("no API key" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.gemini_off(ctx, "gemini off")
    assert any("Gemini AI is off" in line for line in ctx.said)


def test_offline_handler_without_model_android(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ja, "find_vosk_model", lambda model_dir=None: None)
    ctx = FakeCtx()
    ja.offline_on(ctx, "offline mode on")
    assert any("Vosk model" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.offline_off(ctx, "offline mode off")
    assert any("Offline mode is off" in line for line in ctx.said)


def test_sync_handlers_android(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(ja, "MEMORY_PATH", str(tmp_path / "memory.json"))
    monkeypatch.setattr(ja, "SCHEDULES_PATH", str(tmp_path / "schedules.json"))
    monkeypatch.setattr(ja, "REMINDERS_PATH", str(tmp_path / "reminders.txt"))
    monkeypatch.setattr(ja, "BASE_DIR", str(tmp_path))
    import json as _json

    (tmp_path / "memory.json").write_text(
        _json.dumps({"my colour": "blue"}), encoding="utf-8"
    )
    (tmp_path / "schedules.json").write_text(
        _json.dumps([{"time": "07:00", "task": "study", "last_fired": ""}]),
        encoding="utf-8",
    )
    ctx = FakeCtx()
    ja.sync_export(ctx, "sync export")
    sync_file = tmp_path / "peter-sync.json"
    assert sync_file.exists()
    assert _json.loads(sync_file.read_text(encoding="utf-8"))["app"] == "peter-sync"
    # Import on a fresh (empty) device merges the exported entries.
    (tmp_path / "memory.json").write_text("{}", encoding="utf-8")
    (tmp_path / "schedules.json").write_text("[]", encoding="utf-8")
    ctx2 = FakeCtx()
    ja.sync_import(ctx2, "sync import")
    assert any("1 memories" in line for line in ctx2.said)
    assert _json.loads((tmp_path / "memory.json").read_text(encoding="utf-8"))[
        "my colour"
    ] == "blue"


def test_sync_merge_android() -> None:
    incoming = ja.build_sync_data(
        {"my colour": "red"}, [{"time": "07:00", "task": "study", "last_fired": ""}]
    )
    memory, schedules, reminders, counts = ja.merge_sync_data(
        {"my colour": "blue"}, [], incoming
    )
    assert memory["my colour"] == "red"
    assert len(schedules) == 1
    assert counts["memory"] == 1


def test_gemini_ask_android(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {
                    "candidates": [
                        {"content": {"parts": [{"text": "Paris is the capital."}]}}
                    ]
                }
            ).encode("utf-8")

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **k: FakeResponse()
    )
    assert ja.ask_gemini("capital of france", "fake-key") == "Paris is the capital."
    assert ja.ask_gemini("hi", "") is None
    assert ja.load_gemini_key() is None


def test_offline_recognizer_fake_vosk_android(monkeypatch, tmp_path):
    import sys
    import types
    import wave

    model_dir = tmp_path / "vosk-model-small-hi-0.22"
    (model_dir / "conf").mkdir(parents=True)

    class FakeKaldi:
        def __init__(self, model, rate):
            pass

        def AcceptWaveform(self, data):
            return True

        def FinalResult(self):
            return json.dumps({"text": "good morning"})

    class FakeModel:
        def __init__(self, path):
            pass

    fake = types.ModuleType("vosk")
    fake.Model = FakeModel
    fake.KaldiRecognizer = FakeKaldi
    monkeypatch.setitem(sys.modules, "vosk", fake)
    # Hermetic: find_vosk_model falls back to ~/.peter, where the real
    # Vosk model now lives (Phase 4). Bypass the fallback so "nope"
    # really means no model — the explicit dir is honoured as-is.
    monkeypatch.setattr(
        ja, "find_vosk_model",
        lambda model_dir=None: (
            model_dir
            if model_dir and os.path.isdir(os.path.join(model_dir, "conf"))
            else None
        ),
    )
    recognizer = ja.OfflineRecognizer(model_dir=str(model_dir))
    assert recognizer.available()
    wav_path = tmp_path / "test.wav"
    with wave.open(str(wav_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 800)
    assert recognizer.recognize_wav(str(wav_path)) == "good morning"
    assert ja.OfflineRecognizer(model_dir=str(tmp_path / "nope")).available() is False


def test_android_parser_flags() -> None:
    args = ja.build_parser().parse_args(["--offline", "--gemini", "--wake-word"])
    assert args.offline is True
    assert args.gemini is True
    assert args.wake_word is True
    assert ja.build_parser().parse_args([]).wake_word is False
    assert ja.__version__ == "3.8.1"


def test_commands_order_matches_pristine() -> None:
    """7.1 split regression: COMMANDS must register in pristine order.

    The split moves @command handlers into pa_commands.py, which
    registers them as one block before the shim's own handlers; the
    shim restores the pristine order via reorder_commands() (see
    pa_registry.COMMANDS_ORDER). If this fails, dispatch priority
    between a moved and an unmoved handler has changed.
    """
    from pa_registry import COMMANDS_ORDER

    assert len(ja.COMMANDS) == 132
    assert [e["handler"].__name__ for e in ja.COMMANDS] == COMMANDS_ORDER


def test_find_handler_prefers_pristine_priority() -> None:
    """'find in my notes milk' must route to search_my_notes, not the
    moved search_second_brain (7.1 order regression)."""
    assert ja.find_handler("find in my notes milk").__name__ == "search_my_notes"
    assert ja.find_handler("hello").__name__ == "hello"
    assert ja.find_handler("what is the time").__name__ == "tell_time"

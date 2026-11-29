"""Tests for the Android (Termux) Peter pure helpers.

Run:  python -m pytest tests/test_android.py -q
No Termux, microphone or internet needed.
"""

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "android"))

import peter_android as ja


def test_safe_calculate():
    assert ja.safe_calculate("45 * 12") == 540
    assert ja.safe_calculate("(10 + 5) / 3") == 5.0
    with pytest.raises(ValueError):
        ja.safe_calculate("__import__('os').system('x')")


def test_extract_topic():
    assert ja.extract_topic("play arijit singh", "play") == "arijit singh"
    assert (
        ja.extract_topic("weather in example town", "weather in", "weather", "of")
        == "example town"
    )


def test_parse_reminder():
    assert ja.parse_reminder("remind me in 5 minutes to call mom") == (5, "call mom")
    assert ja.parse_reminder("remind me in 2 hours to study") == (120, "study")
    assert ja.parse_reminder("remind me in ten minutes to drink water") == (
        10,
        "drink water",
    )
    assert ja.parse_reminder("what is the time") is None


def test_parse_phone_number():
    assert ja.parse_phone_number("call 9876543210") == "9876543210"
    assert ja.parse_phone_number("call mom") == ""


def test_find_handler_routes():
    assert ja.find_handler("what is the time") is ja.tell_time
    assert ja.find_handler("remind me in 5 minutes to call mom") is ja.remind
    assert ja.find_handler("blablabla nothing") is None


def test_all_commands_have_descriptions():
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

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")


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

def test_knowledge_loaded_from_real_file():
    assert ja.KNOWLEDGE["name"] == "Alex Sharma"
    assert ja.KNOWLEDGE["college"] == "Example University"
    assert ja.KNOWLEDGE["youtube_channel"]["name"] == "alex-plays"
    assert ja.KNOWLEDGE["youtube_channel"]["handle"] == "@alex-plays"


def test_knowledge_file_has_no_sensitive_data():
    path = os.path.join(REPO_ROOT, "knowledge.json")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # Patterns, not literals, so the sensitive values never appear in the
    # repo at all — not even in the tests.
    assert not re.search(r"\d{10}", text), "phone number in knowledge.json"
    assert not re.search(
        r"\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December) \d{4}",
        text,
    ), "date of birth in knowledge.json"
    assert not re.search(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text
    ), "email address in knowledge.json"


def test_answer_about_user_android():
    assert "Alex Sharma" in ja.answer_about_user("mera naam kya hai", ja.KNOWLEDGE)
    assert "Example University" in ja.answer_about_user(
        "main kahan padhta hoon", ja.KNOWLEDGE
    )
    assert ja.answer_about_user("what is my favourite food", ja.KNOWLEDGE) is None
    assert ja.load_knowledge_file("/nonexistent/path.json") == {}


def test_about_user_handler_uses_loaded_knowledge():
    ctx = FakeCtx()
    ja.about_user(ctx, "mera naam kya hai")
    assert any("Alex Sharma" in line for line in ctx.said)


# --- link safety ------------------------------------------------------------

def test_link_check_safe_url():
    verdict, reasons = ja.check_link("https://www.google.com")
    assert verdict == "SAFE"
    assert reasons == []


def test_link_check_fake_lottery_otp_link_is_khatra():
    verdict, reasons = ja.check_link("http://bit.ly/win-lottery-otp-verify-now")
    assert verdict == "KHATRA"
    assert len(reasons) >= 3


def test_link_check_handler_says_verdict():
    ctx = FakeCtx()
    ja.check_link_command(ctx, "check this link https://www.google.com")
    assert any("SAFE" in line for line in ctx.said)


# --- password strength ------------------------------------------------------

def test_password_strength_ratings():
    score, label, _ = ja.password_strength("12345")
    assert label == "Weak" and score <= 1
    _, label, _ = ja.password_strength("AlexKumar2026")
    assert label in ("Medium", "Strong")
    score, label, tips = ja.password_strength("Alex@2026!Secure")
    assert label == "Strong" and score >= 4 and tips == []


def test_password_check_never_echoes_password():
    ctx = FakeCtx()
    ja.password_check(ctx, "check my password strength hunter2")
    joined = " ".join(ctx.said)
    assert "hunter2" not in joined
    assert "Weak" in joined
    assert "did not store or send" in joined


# --- PIN lock ---------------------------------------------------------------

def test_pin_hash_and_verify():
    expected = hashlib.sha256(b"1234").hexdigest()
    assert ja.verify_pin("1234", expected)
    assert not ja.verify_pin("0000", expected)
    assert not ja.verify_pin("1234", "")


def test_load_pin_hash_from_config(tmp_path, monkeypatch):
    cfg = tmp_path / "peter_config.json"
    cfg.write_text(json.dumps({"pin_sha256": "abc123"}))
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(cfg))
    assert ja.load_pin_hash() == "abc123"
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(tmp_path / "missing.json"))
    assert ja.load_pin_hash() == ""


def test_pin_gate_blocks_call_when_locked():
    ctx = FakeCtx(pin_ok=False)
    ja.call_number(ctx, "call 9876543210")
    assert ctx.said == []


# --- malware scan -----------------------------------------------------------

def _make_apk(path, manifest_text=None):
    with zipfile.ZipFile(path, "w") as zf:
        if manifest_text is not None:
            zf.writestr("AndroidManifest.xml", manifest_text)


def test_malware_scan_flags_dangerous_combo(tmp_path):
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


def test_malware_scan_flags_fake_system_package(tmp_path):
    apk = tmp_path / "fake.apk"
    _make_apk(apk, "com.systemupdate.fake\nandroid.permission.INTERNET\n")
    verdict, package, reasons = ja.scan_apk_file(str(apk))
    assert verdict == "SUSPICIOUS"
    assert package == "com.systemupdate.fake"
    assert any("fake system app" in r for r in reasons)


def test_malware_scan_flags_space_separated_manifest(tmp_path):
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


def test_malware_scan_passes_clean_apk(tmp_path):
    apk = tmp_path / "clean.apk"
    _make_apk(apk, "com.clean.app\nandroid.permission.INTERNET\n")
    verdict, package, reasons = ja.scan_apk_file(str(apk))
    assert verdict == "SAFE"
    assert reasons == []


def test_malware_scan_folder_and_missing_manifest(tmp_path):
    _make_apk(tmp_path / "a.apk", "com.clean.app\nandroid.permission.INTERNET\n")
    _make_apk(tmp_path / "b.apk", None)
    results = ja.scan_apks_in_folder(str(tmp_path))
    assert len(results) == 2
    by_name = {os.path.basename(p): v for p, v, _, _ in results}
    assert by_name["a.apk"] == "SAFE"
    assert by_name["b.apk"] == "SUSPICIOUS"


def test_malware_scan_handler_reports(tmp_path):
    _make_apk(tmp_path / "evil.apk", "com.evil.app\nandroid.permission.SEND_SMS\nandroid.permission.READ_SMS\n")
    ctx = FakeCtx()
    ja.malware_scan(ctx, f"check this file {tmp_path / 'evil.apk'}")
    joined = " ".join(ctx.said)
    assert "SUSPICIOUS" in joined
    assert "do not install them" in joined


# --- phone security status ---------------------------------------------------

def test_phone_security_status_is_honest_on_this_vm():
    facts = dict(ja.get_phone_security_status())
    assert "Could not determine" in facts["Encryption"]
    assert "Could not determine" in facts["Screen lock"]
    assert "Termux:API" in facts


# --- new pure features --------------------------------------------------------

def test_parse_timer_android():
    assert ja.parse_timer("set a timer for 5 minutes") == 300
    assert ja.parse_timer("remind me in 1 hour 30 minutes") == 5400
    assert ja.parse_timer("hello") is None
    assert ja.format_duration(90) == "1 minute 30 seconds"


def test_convert_units_android():
    assert ja.convert_units(5, "km", "miles") == pytest.approx(3.10686, abs=0.001)
    assert ja.convert_units(32, "f", "celsius") == pytest.approx(0.0)
    assert ja.convert_units(5, "km", "kg") is None
    assert ja.parse_unit_command("convert 5 km to miles") == (5.0, "km", "miles")


def test_translate_hindi_android():
    assert ja.translate_hindi("samay kya hai") == "time kya "
    assert ja.translate_hindi("mausam kaisa hai") == "weather  "
    assert ja.translate_hindi("kholo youtube") == "open youtube"
    assert ja.greeting_for_hour(9) == "Good morning"
    assert ja.greeting_for_hour(23) == "Good night"


def test_news_dictionary_currency_parsing_android():
    xml = """<rss><channel>
    <item><title>First headline</title></item>
    <item><title>Second headline</title></item>
    </channel></rss>"""
    assert ja.parse_news_rss(xml) == ["First headline", "Second headline"]
    data = [{"meanings": [{"definitions": [{"definition": "Joy.", "example": "Pure joy."}]}]}]
    assert "Joy." in ja.parse_dictionary_response(data)
    assert ja.parse_currency_command("convert 100 usd to inr") == (100.0, "USD", "INR")
    assert ja.format_currency(100, "USD", "INR", {"INR": 83.5}) == "100 USD is 8,350.00 INR."


def test_timer_handler_fires_android():
    ctx = FakeCtx()
    ja.set_timer(ctx, "set a timer for 1 second")
    assert any("Timer set for 1 second" in line for line in ctx.said)
    time.sleep(1.5)
    assert any("Timer finished" in line for line in ctx.said)


# --- UPI payments -----------------------------------------------------------

def test_upi_id_validation():
    assert ja.is_valid_upi_id("rahul@okhdfcbank")
    assert ja.is_valid_upi_id("mom@paytm")
    assert not ja.is_valid_upi_id("no-at-sign")
    assert not ja.is_valid_upi_id("has space@okhdfcbank")
    assert not ja.is_valid_upi_id("@okhdfcbank")
    assert not ja.is_valid_upi_id("rahul@")


def test_build_upi_link_params():
    link = ja.build_upi_link("rahul@okhdfcbank", "rahul", 500)
    assert link.startswith("upi://pay?")
    assert "pa=rahul%40okhdfcbank" in link
    assert "pn=rahul" in link
    assert "am=500" in link
    assert "cu=INR" in link
    assert ja.build_upi_link("a@b", "Ramesh Kumar", 250) .count("pn=Ramesh+Kumar") == 1


def test_parse_payment_command():
    assert ja.parse_payment_command("pay 500 to mom") == (500.0, "mom")
    assert ja.parse_payment_command("pay rs 1,250 to rahul@okhdfcbank") == (
        1250.0,
        "rahul@okhdfcbank",
    )
    assert ja.parse_payment_command("pay 500") == (None, None)
    assert ja.parse_payment_command("hello") == (None, None)


def test_confirmations_needed():
    assert ja.confirmations_needed(500) == 1
    assert ja.confirmations_needed(1000) == 1
    assert ja.confirmations_needed(1001) == 2
    assert ja.confirmations_needed(5000) == 2


def test_payee_save_load_resolve(tmp_path, monkeypatch):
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


def test_upi_pay_builds_link_without_opening(tmp_path, monkeypatch):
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


def test_upi_pay_double_confirmation_above_1000(tmp_path, monkeypatch):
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


def test_upi_pay_unknown_payee_asks_to_save():
    ctx = FakeCtx()
    ja.upi_pay(ctx, "pay 500 to nobody")
    assert any("do not have a UPI ID" in line for line in ctx.said)


def test_upi_pay_pin_gate_blocks():
    ctx = FakeCtx(pin_ok=False)
    ja.upi_pay(ctx, "pay 500 to rahul@okhdfcbank")
    assert ctx.said == []


def test_save_payee_handler_validates():
    ctx = FakeCtx()
    ja.save_payee_command(ctx, "save payee mom not-a-upi-id")
    assert any("does not look like a UPI ID" in line for line in ctx.said)


# --- device handlers fail gracefully on this VM (no Termux) -----------------

def test_photo_location_clipboard_vibrate_whatsapp_graceful():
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

def test_android_routing_v3():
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

def test_shortcut_scripts_exist_and_parse():
    for name in ("peter.sh", "peter-text.sh"):
        path = os.path.join(REPO_ROOT, "android", "shortcuts", name)
        assert os.path.isfile(path), name
        assert os.access(path, os.X_OK), name
        result = subprocess.run(["bash", "-n", path], capture_output=True)
        assert result.returncode == 0, name
        with open(path, encoding="utf-8") as f:
            text = f.read()
        assert "INSTALL_PATH" in text
        assert "peter_android.py" in text
    with open(os.path.join(REPO_ROOT, "android", "shortcuts", "peter-text.sh"), encoding="utf-8") as f:
        assert "--text" in f.read()


# --------------------------------------------------------------------------
# v3.0.0 (JARVIS-analysis batch) — memory, history, scheduler, web Q&A,
# directions, translate, cricket, Wi-Fi, speed, wallpaper, battery, voice
# --------------------------------------------------------------------------

import datetime


def test_parse_remember_android():
    assert ja.parse_remember("remember that my favourite colour is blue") == (
        "my favourite colour",
        "blue",
    )
    assert ja.parse_remember("hello") is None
    assert "blue" in ja.recall_memory({"my favourite colour": "blue"})
    assert ja.answer_from_memory(
        "what is my favourite colour", {"my favourite colour": "blue"}
    ) == "Your favourite colour is blue."


def test_history_android(tmp_path):
    path = str(tmp_path / "history.json")
    ja.append_history(path, "what is the time")
    ja.append_history(path, "tell me a joke")
    entries = ja.read_history(path)
    assert [e["command"] for e in entries] == ["what is the time", "tell me a joke"]


def test_schedule_android():
    assert ja.parse_schedule("remind me every day at 7 am to study") == ("07:00", "study")
    assert ja.parse_schedule("remind me every day at 19:30 to revise") == ("19:30", "revise")
    assert ja.parse_schedule("remind me in 5 minutes to call mom") is None
    now = datetime.datetime(2026, 11, 29, 7, 0)
    schedules = [{"time": "07:00", "task": "study", "last_fired": ""}]
    assert ja.due_schedules(schedules, now) == schedules


def test_web_qa_android():
    assert ja.is_question("who wrote the Ramayana")
    assert not ja.is_question("open youtube")
    assert ja.parse_duckduckgo_response({"AbstractText": "Paris is the capital."}) == (
        "Paris is the capital."
    )
    assert ja.parse_duckduckgo_response({"AbstractText": "", "RelatedTopics": []}) is None


def test_directions_translate_wifi_android():
    url = ja.build_directions_url("Example Town")
    assert url.startswith("https://www.google.com/maps/dir/?api=1&destination=")
    assert ja.parse_translate_command("translate hello to hindi") == ("hello", "hindi")
    assert ja.parse_mymemory_response({"responseData": {"translatedText": "नमस्ते"}}) == "नमस्ते"
    assert ja.parse_mymemory_response(
        {"responseData": {"translatedText": "MYMEMORY WARNING: quota over"}}
    ) is None
    assert ja.parse_wifi_connectioninfo({"ssid": "HomeNet"}) == "HomeNet"
    assert ja.parse_wifi_connectioninfo({}) is None


def test_search_notes_and_wallpaper_android(tmp_path):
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


def test_remember_recall_handlers_android(tmp_path, monkeypatch):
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


def test_history_and_schedule_handlers_android(tmp_path, monkeypatch):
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


def test_notes_search_handler_android(tmp_path, monkeypatch):
    notes = tmp_path / "notes.txt"
    notes.write_text("[2026-11-29] buy milk tomorrow\n")
    monkeypatch.setattr(ja, "NOTES_PATH", str(notes))
    ctx = FakeCtx()
    ja.search_my_notes(ctx, "find in my notes milk")
    assert any("buy milk" in line for line in ctx.said)
    ctx = FakeCtx()
    ja.search_my_notes(ctx, "find in my notes nothing")
    assert any("did not find" in line for line in ctx.said)


def test_help_handler_android():
    ctx = FakeCtx()
    ja.help_command(ctx, "what can you do")
    joined = " ".join(ctx.said)
    assert "I can do these things" in joined
    assert "time" in joined.lower()


def test_wallpaper_voice_wifi_graceful_android():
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


def test_speed_and_cricket_live_android():
    ctx = FakeCtx()
    ja.speed_test(ctx, "check my internet speed")
    assert any("download speed" in line.lower() for line in ctx.said)
    ctx = FakeCtx()
    ja.cricket(ctx, "cricket score")
    assert any("cricket" in line.lower() for line in ctx.said)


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
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"AbstractText": "Paris is the capital of France."}
            ).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: FakeResponse())
    monkeypatch.setattr(ja, "HISTORY_PATH", str(tmp_path / "history.json"))
    assistant = ja.AndroidAssistant(text_mode=True)
    assistant.handle("what is the capital of France")
    out = capsys.readouterr().out
    assert "From the web: Paris is the capital of France." in out
    # History is recorded, but a password check never is.
    assistant.handle("check my password strength hunter2")
    history = ja.load_json_file(str(tmp_path / "history.json"))
    assert not any("hunter2" in e["command"] for e in history)


def test_android_routing_batch2():
    cases = {
        "remember that my favourite colour is blue": "remember",
        "what do you remember": "recall",
        "what can you do": "help_command",
        "show my history": "show_history",
        "remind me every day at 7 am to study": "schedule_reminder",
        "show my reminders": "list_reminders",
        "find in my notes milk": "search_my_notes",
        "directions to example town": "directions",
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


def test_rms_int16():
    assert ja.rms_int16(b"") == 0.0
    assert ja.rms_int16(b"\x00\x00\x00\x00") == 0.0
    assert ja.rms_int16(_struct.pack("<4h", 1000, -1000, 1000, -1000)) == 1000.0
    assert ja.rms_of_pcm(bytes([128, 128, 128]), sample_width=1) == 0.0
    assert ja.rms_of_pcm(_struct.pack("<2h", 0, 3000)) == pytest.approx(2121.32, abs=0.01)


def test_wav_pcm_params():
    assert ja.wav_pcm_params(_make_wav_header(1, 16)) == (2, 1)
    assert ja.wav_pcm_params(_make_wav_header(2, 16)) == (2, 2)
    assert ja.wav_pcm_params(_make_wav_header(1, 8)) == (1, 1)
    assert ja.wav_pcm_params(b"not a wav file at all, far too short") is None
    assert ja.wav_pcm_params(b"") is None


def test_decide_listening_stop():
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


def test_recognition_languages():
    assert ja.recognition_languages("hi") == ("hi-IN", "en-IN")
    assert ja.recognition_languages("en") == ("en-IN", "hi-IN")
    assert ja.recognition_languages("xx") == ("hi-IN", "en-IN")


def test_hindi_core_strings():
    assert "पीटर" in ja.msg("greeting", "hi", part="शुभ रात्रि", name="Alex")
    assert "अलविदा" in ja.msg("goodbye", "hi", name="Alex")
    assert "समझ नहीं" in ja.msg("unknown", "hi")
    assert "बजे" in ja.msg("time_is", "hi", time="रात 9:15")
    assert "pkg install flac" in ja.msg("flac_missing", "hi")
    assert "did not understand" in ja.msg("unknown", "en")
    assert "pkg install flac" in ja.msg("flac_missing", "en")
    # Unknown language falls back to Hindi.
    assert "समझ नहीं" in ja.msg("unknown", "xx")


def test_greeting_for_hour_hindi():
    assert ja.greeting_for_hour(9, "hi") == "शुभ प्रभात"
    assert ja.greeting_for_hour(14, "hi") == "शुभ दोपहर"
    assert ja.greeting_for_hour(19, "hi") == "शुभ संध्या"
    assert ja.greeting_for_hour(23, "hi") == "शुभ रात्रि"
    assert ja.greeting_for_hour(9, "en") == "Good morning"


def test_format_time_date_hindi():
    assert ja.format_time_hindi(datetime.datetime(2026, 11, 29, 21, 15)) == "रात 9:15"
    assert ja.format_time_hindi(datetime.datetime(2026, 11, 29, 9, 5)) == "सुबह 9:05"
    assert ja.format_time_hindi(datetime.datetime(2026, 11, 29, 13, 30)) == "दोपहर 1:30"
    assert ja.format_date_hindi(datetime.datetime(2026, 11, 29)) == (
        "रविवार, 29 नवंबर 2026"
    )
    assert ja.battery_announcement_text(82, "07:00 PM", "hi") == (
        "अभी 07:00 PM बजे हैं। आपकी बैटरी 82 प्रतिशत है।"
    )


def test_transliterate_devanagari():
    assert ja.transliterate_devanagari("समय क्या है") == "samay kya hai"
    assert ja.transliterate_devanagari("मौसम कैसा है") == "mausam kaisa hai"
    assert ja.transliterate_devanagari("खोलो यूट्यूब") == "kholo यूट्यूब"
    assert ja.transliterate_devanagari("hello") == "hello"


def test_devanagari_command_routes_to_time(capsys):
    assistant = ja.AndroidAssistant(text_mode=True)
    assistant.handle("समय क्या है")
    out = capsys.readouterr().out
    assert "बजे" in out


def test_tell_time_date_hindi_and_english():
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
    ja.weather(ctx, "weather in example town")
    assert any("मौसम" in line and "Sunny" in line for line in ctx.said)


def test_android_assistant_defaults_hindi():
    assistant = ja.AndroidAssistant(text_mode=True)
    assert assistant.lang == "hi"
    assert assistant.tts_lang == "hi-IN"
    assert assistant.max_seconds == 30
    assert assistant.record_seconds == 15


def test_lang_and_max_seconds_flags():
    args = ja.build_parser().parse_args(["--lang", "en"])
    assert args.lang == "en"
    args = ja.build_parser().parse_args(["--max-seconds", "45"])
    assert args.max_seconds == 45
    args = ja.build_parser().parse_args([])
    assert args.lang is None
    assert args.max_seconds == 30
    assert args.seconds == 15


def test_load_lang_preference(tmp_path, monkeypatch):
    cfg = tmp_path / "peter_config.json"
    cfg.write_text(json.dumps({"lang": "en"}))
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(cfg))
    assert ja.load_lang_preference() == "en"
    cfg.write_text(json.dumps({"lang": "xx"}))
    assert ja.load_lang_preference() == "hi"
    monkeypatch.setattr(ja, "PIN_CONFIG_PATH", str(tmp_path / "missing.json"))
    assert ja.load_lang_preference() == "hi"


def test_say_never_blocks_and_disables_tts_after_failure(monkeypatch):
    calls = []

    def slow_fail(args, timeout=15):
        time.sleep(5)
        calls.append(args)
        return False, "boom"

    monkeypatch.setattr(ja, "termux_cmd_available", lambda name: True)
    monkeypatch.setattr(ja, "run_cmd", slow_fail)
    assistant = ja.AndroidAssistant(text_mode=False)
    start = time.monotonic()
    assistant.say("hello")
    assert time.monotonic() - start < 2, "say() blocked on TTS"
    deadline = time.monotonic() + 8
    while not assistant._tts_disabled and time.monotonic() < deadline:
        time.sleep(0.2)
    assert assistant._tts_disabled
    assert len(calls) == 1
    assistant.say("hello again")
    time.sleep(0.3)
    assert len(calls) == 1, "say() retried TTS after a failure"


def test_listen_voice_falls_back_when_continuous_fails(monkeypatch):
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


def test_recognise_reports_missing_flac(monkeypatch, tmp_path):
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


def test_startup_check_warns_when_flac_missing(monkeypatch, capsys):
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

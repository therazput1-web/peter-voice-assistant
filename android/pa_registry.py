"""Moved verbatim from android/peter_android.py (Phase 7.1).

Extracted with extract.py (AST source segments); behaviour
unchanged. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations



COMMANDS: list[dict] = []



def command(keywords, description=""):
    """Register a handler for the given trigger words."""
    def decorator(fn):
        COMMANDS.append(
            {"keywords": tuple(keywords), "description": description, "handler": fn}
        )
        return fn
    return decorator


def find_handler(query: str):
    """Return the first handler whose trigger words appear in the query."""
    for entry in COMMANDS:
        if any(word in query for word in entry["keywords"]):
            return entry["handler"]
    return None


class StopAssistant(Exception):
    """Raised by a handler when Peter should exit."""



# Canonical handler registration order, measured from the pristine
# android/peter_android.py before the 7.1 split (2 Dec 2026). The split
# moves @command handlers into pa_commands.py, which registers them as
# one block before the shim's own handlers; reorder_commands() below
# restores this order at the end of the shim so dispatch priority
# (find_handler returns the FIRST match) is unchanged. Do not reorder
# this list by hand; regenerate it from a pristine import if handlers
# are added, removed, or reordered upstream.
COMMANDS_ORDER: list[str] = [
    "random_choice_cmd",
    "stopwatch_cmd",
    "time_in_city_cmd",
    "palindrome_cmd",
    "word_count_cmd",
    "ascii_cmd",
    "introduce",
    "thanks",
    "about_user",
    "set_timer",
    "set_alarm",
    "news",
    "convert",
    "dictionary",
    "quote",
    "open_file_by_name",
    "clipboard_set",
    "clipboard_get",
    "remember",
    "recall",
    "help_command",
    "show_history",
    "schedule_reminder",
    "list_reminders",
    "search_my_notes",
    "rebuild_second_brain",
    "search_second_brain",
    "battery_announcements_on",
    "battery_announcements_off",
    "tell_time",
    "tell_date",
    "remind",
    "open_something",
    "search_web",
    "play",
    "wiki",
    "weather",
    "joke",
    "take_note",
    "call_number",
    "send_sms",
    "flashlight",
    "volume",
    "battery",
    "system_status",
    "public_ip",
    "draft_post",
    "check_link_command",
    "phone_security",
    "password_check",
    "malware_scan",
    "take_photo",
    "my_location",
    "vibrate_command",
    "whatsapp_message",
    "upi_pay",
    "save_payee_command",
    "directions",
    "translate",
    "cricket",
    "wifi_status",
    "speed_test",
    "change_wallpaper",
    "change_voice",
    "lock_explainer",
    "power_off_explainer",
    "good_morning",
    "morning_briefing",
    "gemini_on",
    "gemini_off",
    "llm_on",
    "llm_off",
    "llm_status",
    "offline_on",
    "offline_off",
    "sync_export",
    "sync_import",
    "switch_bhojpuri",
    "switch_hindi",
    "switch_english",
    "hotword_on",
    "hotword_off",
    "read_sms",
    "reply_sms",
    "expenses_handler",
    "study_mode",
    "study_stop",
    "study_today",
    "deadline_list",
    "deadline_add",
    "exam_countdown_handler",
    "exam_set",
    "piper_on",
    "piper_off",
    "web_dashboard",
    "voice_enroll",
    "hello",
    "sos_set_contact",
    "sos_emergency",
    "habits_list",
    "habits_streaks",
    "habit_done",
    "habit_add",
    "diary_today",
    "train_status",
    "quiz_mode",
    "ocr_photo",
    "snooze",
    "nudges_toggle",
    "telegram_toggle",
    "youtube_stats",
    "gmail_unread",
    "stop",
    "password_generator",
    "coin_flip",
    "dice_roll",
    "random_number_cmd",
    "random_fact_cmd",
    "days_until_cmd",
    "bmi_cmd",
    "even_odd_cmd",
    "prime_cmd",
    "interest_cmd",
    "emi_cmd",
    "percentage_cmd",
    "age_cmd",
    "temperature_cmd",
    "leap_year_cmd",
    "days_in_month_cmd",
    "power_cmd",
    "tip_cmd",
    "weekday_cmd",
]


def reorder_commands(commands: list[dict]) -> None:
    """Restore the pristine handler registration order, in place.

    Entries whose handler is not in COMMANDS_ORDER stay at the end, in
    current order (stable sort), so a future handler added without
    updating the list still registers and dispatches, just last.
    """
    order = {name: i for i, name in enumerate(COMMANDS_ORDER)}
    commands.sort(key=lambda e: order.get(e["handler"].__name__, len(order)))

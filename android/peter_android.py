"""Peter for Android (Termux) — voice assistant for your phone.

Runs in Termux on Android. Speak a command, Peter listens and acts.

Setup (see android/README.md for the full guide):
    1. Install Termux AND Termux:API from F-Droid (not the Play Store).
    2. In Termux:  pkg install python termux-api flac
                    pip install -r android/requirements.txt
    3. Run:  python android/peter_android.py
    4. No microphone handy?  python android/peter_android.py --text

How voice works here: the script records with ``termux-microphone-record``
(Termux:API) until you stop speaking — real voice-activity detection
(webrtcvad, on-device) decides when you finished, so a pause mid-sentence
does not cut you off (max 30 seconds per command). Speech is recognised
with Google speech recognition (Hindi first, then English), and Peter
answers out loud with ``termux-tts-speak``. Replies are in Hindi by
default; use ``--lang en`` for English. ``--offline`` uses on-device
Vosk recognition instead (needs a model, see README), and ``--wake-word``
waits for "Hey Peter" first (off by default, uses more battery).

Honest limits (also in android/README.md):
- No power-off: Android does not let any normal app switch the phone off
  without root. Peter tells you so instead of pretending.
- No screen lock: there is no reliable non-root way to lock the screen from
  Termux. Use the power button.
- No auto-posting: Peter can open Instagram/Facebook/WhatsApp and save a
  post draft for you, but only you can press Post inside those apps.
- Reminders only fire while this script is running.
- Voice replies need the phone's text-to-speech engine and the Termux:API
  app to respond; if termux-tts-speak fails, Peter falls back to espeak-ng
  and then gTTS automatically, and only goes text-only when all three fail.
- The wake word ("--wake-word") is an energy-gated spotter, not a
  dedicated hotword model: a loud TV can wake it, and it uses more
  battery than idle. It is off by default.
- Offline mode needs a Vosk model downloaded once (see README); without
  it Peter says so and uses Google recognition instead.
- Fetched content (news headlines, Wikipedia text, web answers, English
  jokes) stays in its source language; only Peter's own replies are
  translated.
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from logging.handlers import RotatingFileHandler
from urllib.parse import quote_plus, urlencode

__version__ = "3.2.0"
__author__ = "Alex Sharma"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NOTES_PATH = os.path.join(BASE_DIR, "notes.txt")
REMINDERS_PATH = os.path.join(BASE_DIR, "reminders.txt")
DRAFTS_PATH = os.path.join(BASE_DIR, "post-draft.txt")
REC_PATH = os.path.join(BASE_DIR, ".peter_rec.wav")
REC_PATH_16K = os.path.join(BASE_DIR, ".peter_rec_16k.wav")
LOG_PATH = os.path.join(BASE_DIR, "peter_android.log")

# Personal knowledge lives one level up (repo root), next to the laptop code.
KNOWLEDGE_PATH = os.path.normpath(os.path.join(BASE_DIR, "..", "knowledge.json"))
PRIVATE_PATH = os.path.normpath(os.path.join(BASE_DIR, "..", "my_info_private.json"))
# Optional local PIN config (phone only, gitignored, never in the repo).
PIN_CONFIG_PATH = os.path.join(BASE_DIR, "peter_config.json")
# Saved UPI payees (phone only, gitignored, never in the repo).
PAYEES_PATH = os.path.join(BASE_DIR, "payees.json")

USER_NAME = "Alex"
ASSISTANT_NAME = "Peter"
LANGUAGE = "en-IN"
# Speech recognition tries Hindi first, then English (see
# recognition_languages). TTS speaks the reply language.
RECOGNITION_LANGUAGES = {
    "hi": ("hi-IN", "en-IN"),
    "en": ("en-IN", "hi-IN"),
}
# Fixed-length recording (fallback when live monitoring cannot run).
RECORD_SECONDS = 15
# Continuous listening: stop this long after speech ends, wait this long
# for speech to start, and never record longer than this per command.
MAX_RECORD_SECONDS = 30
SPEECH_WAIT_SECONDS = 5.0
SILENCE_AFTER_SPEECH_SECONDS = 1.5
# RMS level (16-bit PCM scale, max 32768) above which a chunk counts as
# speech. Quiet-room noise is far below this; normal speech is far above.
SPEECH_RMS_THRESHOLD = 500
# termux-tts-speak runs in a background thread, so it can never block the
# main loop; a single call may take at most this long.
TTS_TIMEOUT = 10

log = logging.getLogger(__name__)


def setup_logging() -> None:
    handler = RotatingFileHandler(
        LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    console = logging.StreamHandler()
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler, console],
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


# --------------------------------------------------------------------------
# Pure helpers (covered by tests/test_android.py)
# --------------------------------------------------------------------------

# Core replies, Hindi by default. Only the listed core messages are
# translated — skill-specific replies (jokes, Wikipedia summaries, news,
# UPI, PIN, security) stay in their source language for now.
STRINGS = {
    "hi": {
        "greeting": "{part}, {name}. मैं पीटर हूँ, आपका फोन असिस्टेंट। मैं आपकी क्या मदद कर सकता हूँ?",
        "goodbye": "अलविदा, {name}। आपका दिन शुभ हो।",
        "goodbye_short": "अलविदा, {name}।",
        "unknown": "माफ़ कीजिए, मैं समझ नहीं पाया। समय पूछकर देखें, या कहें 'YouTube खोलो'।",
        "could_not_understand": "माफ़ कीजिए, मैं रिकॉर्डिंग समझ नहीं पाया। कृपया दोबारा कोशिश करें।",
        "could_not_record": "माफ़ कीजिए, मैं रिकॉर्ड नहीं कर पाया। माइक्रोफ़ोन की अनुमति जाँचें।",
        "no_internet": "माफ़ कीजिए, इंटरनेट नहीं मिल रहा। आवाज़ पहचानने के लिए इंटरनेट चाहिए।",
        "speech_not_installed": "Speech recognition इंस्टॉल नहीं है। पहले `pip install -r android/requirements.txt` चलाएँ।",
        "flac_missing": "FLAC नहीं मिला — Termux में `pkg install flac` चलाएँ, फिर दोबारा कोशिश करें।",
        "listening": "सुन रहा हूँ... बोलिए — जब तक आप बोलेंगे, मैं सुनता रहूँगा।",
        "listening_fixed": "सुन रहा हूँ... बोलिए, {seconds} सेकंड रिकॉर्ड हो रहा है।",
        "time_is": "अभी {time} बजे हैं।",
        "date_is": "आज {date} है।",
        "weather_is": "{city} में मौसम {condition} है।",
        "weather_fail": "माफ़ कीजिए, मुझे {city} का मौसम नहीं मिल पाया।",
        "weather_unreachable": "माफ़ कीजिए, मौसम सेवा से संपर्क नहीं हो पाया।",
        "voice_needs_api": "आवाज़ के लिए Termux:API चाहिए। F-Droid से इंस्टॉल करें और माइक्रोफ़ोन की अनुमति दें।",
        "went_wrong": "माफ़ कीजिए, कुछ गड़बड़ हो गई। कृपया दोबारा कोशिश करें।",
        "answer_is": "जवाब है {answer}।",
        "cannot_calculate": "माफ़ कीजिए, मैं इसका हिसाब नहीं लगा पाया।",
        "calculate_what": "किसका हिसाब लगाऊँ?",
        "from_web": "वेब से: {answer}",
        "from_gemini": "Gemini AI से: {answer}",
        "introduce": "मैं पीटर हूँ, इस फोन पर आपका पर्सनल वॉइस असिस्टेंट। मुझे {name} के लिए बनाया गया है।",
        "thanks": "आपका स्वागत है।",
        "dont_know_about_user": "माफ़ कीजिए, मैं Alex के बारे में ये नहीं जानता।",
        "timer_how_long": "कितनी देर के लिए? जैसे कहें, 5 मिनट का टाइमर लगाओ।",
        "timer_set": "{label} का टाइमर लग गया। पूरा होते ही बता दूँगा।",
        "timer_finished": "टाइमर पूरा हुआ — {label}।",
        "alarm_set": "{time} का अलार्म लग गया। उस समय जगा दूँगा।",
        "alarm_fired": "अलार्म — {time} बज गए हैं। उठने का समय है!",
        "alarm_how": "किस समय? जैसे कहें, सुबह 7 बजे का अलार्म लगाओ।",
        "news_fail": "माफ़ कीजिए, अभी खबरें नहीं मिल पाईं। इंटरनेट जाँचकर दोबारा कोशिश करें।",
        "news_empty": "माफ़ कीजिए, अभी खबरें नहीं मिल पाईं।",
        "news_headlines": "ताज़ा सुर्खियाँ: {titles}।",
        "convert_cannot": "माफ़ कीजिए, मैं {src} को {dst} में नहीं बदल सकता।",
        "convert_result": "{value} {src}, {result} {dst} के बराबर है।",
        "convert_how": "बताइए क्या बदलना है — जैसे, 5 km को miles में बदलो, या 100 usd को inr में बदलो।",
        "convert_unreachable": "माफ़ कीजिए, अभी करेंसी सेवा से संपर्क नहीं हो पाया।",
        "convert_no_rate": "माफ़ कीजिए, मुझे {dst} का रेट नहीं पता।",
        "dictionary_fail": "माफ़ कीजिए, अभी {word} का मतलब नहीं देख पाया।",
        "dictionary_none": "माफ़ कीजिए, मुझे {word} की परिभाषा नहीं मिली।",
        "dictionary_result": "{word}: {definition}",
        "jokes_not_installed": "चुटकुले वाली सुविधा इंस्टॉल नहीं है।",
        "open_file_not_found": "माफ़ कीजिए, मुझे Downloads, Documents या DCIM में {name} नाम की फाइल नहीं मिली।",
        "opening": "{name} खोल रहा हूँ।",
        "open_file_failed": "मुझे ये {path} पर मिली, लेकिन मैं यहाँ से खोल नहीं पाया ({error})।",
        "clipboard_copied": "क्लिपबोर्ड पर कॉपी हो गया।",
        "clipboard_copy_failed": "मैं ये कॉपी नहीं कर पाया ({error})।",
        "clipboard_read_failed": "मैं क्लिपबोर्ड पढ़ नहीं पाया ({error})।",
        "clipboard_is": "आपका क्लिपबोर्ड कहता है: {text}",
        "clipboard_empty": "आपका क्लिपबोर्ड खाली है।",
        "remember_how": "बताइए क्या याद रखूँ — जैसे, याद रखो मेरा पसंदीदा रंग नीला है।",
        "remember_saved": "ठीक है, याद रखूँगा कि आपका {label}, {value} है।",
        "remember_failed": "माफ़ कीजिए, मैं इसे सहेज नहीं पाया।",
        "history_empty": "अभी कोई history नहीं है। पहले कोई कमांड दीजिए।",
        "history_list": "आपके हाल के कमांड: {items}।",
        "reminder_how": "जैसे कहें: हर दिन सुबह 7 बजे मुझे पढ़ने की याद दिलाओ।",
        "reminder_saved": "ठीक है, हर दिन {when} बजे आपको {task} की याद दिलाऊँगा — जब तक मैं चल रहा हूँ।",
        "reminder_save_failed": "माफ़ कीजिए, मैं ये reminder सहेज नहीं पाया।",
        "reminders_empty": "आपका कोई daily reminder नहीं है।",
        "reminders_list": "आपके daily reminders: {items}।",
        "notes_not_found": "मुझे आपके नोट्स में {word} नहीं मिला।",
        "notes_found": "{word} वाले {count} नोट मिले: {items}।",
        "battery_ann_on": "बैटरी announcements चालू। जब तक मैं चल रहा हूँ, हर घंटे समय और बैटरी बताऊँगा।",
        "battery_ann_already": "बैटरी announcements पहले से चालू हैं।",
        "battery_ann_off": "बैटरी announcements बंद।",
        "remind_how": "ऐसे कहिए: 5 मिनट में मुझे माँ को कॉल करने की याद दिलाओ। कितनी देर, और क्या याद दिलाऊँ?",
        "remind_set": "ठीक है, {minutes} मिनट में आपको {text} की याद दिलाऊँगा। Peter खुला रखिए — reminders तभी काम करते हैं जब मैं खुला हूँ।",
        "reminder_fired": "याद दिलाना: {text}",
        "open_failed": "माफ़ कीजिए, मैं {name} नहीं खोल पाया: {error}",
        "open_unknown": "माफ़ कीजिए, मैं ये खोलना नहीं जानता।",
        "open_api_missing": "माफ़ कीजिए, मैं {name} नहीं खोल पाया। Termux:API इंस्टॉल नहीं है — ये F-Droid से मिलता है।",
        "search_ask": "क्या खोजूँ?",
        "play_ask": "क्या बजाऊँ?",
        "wiki_ask": "किसके बारे में देखूँ?",
        "wiki_not_found": "माफ़ कीजिए, मुझे {topic} के बारे में कुछ नहीं मिला।",
        "note_ask": "क्या लिखूँ?",
        "note_saved": "नोट सहेज लिया।",
        "file_ask": "कौन सी फाइल खोलूँ?",
        "copy_ask": "क्लिपबोर्ड पर क्या कॉपी करूँ?",
        "call_ask": "किस नंबर पर कॉल करूँ?",
        "call_no_number": "माफ़ कीजिए, मुझे कोई सही नंबर नहीं मिला।",
        "call_opening": "{number} के लिए डायलर खोल रहा हूँ। कॉल दबाकर बात कीजिए।",
        "call_failed": "माफ़ कीजिए, मैं डायलर नहीं खोल पाया: {error}",
        "sms_ask_number": "किस नंबर पर मैसेज भेजूँ?",
        "sms_no_number": "माफ़ कीजिए, मुझे कोई सही नंबर नहीं मिला।",
        "sms_ask_text": "मैसेज में क्या लिखूँ?",
        "sms_opening": "{number} के लिए मैसेज तैयार है। Messages ऐप में Send दबाइए।",
        "sms_failed": "माफ़ कीजिए, मैं Messages नहीं खोल पाया: {error}",
        "flashlight_ask": "फ्लैशलाइट ऑन करूँ या ऑफ?",
        "flashlight_same": "ठीक है, फ्लैशलाइट जैसी है वैसी ही रहेगी।",
        "flashlight_set": "फ्लैशलाइट {action}।",
        "flashlight_fail": "माफ़ कीजिए, फ्लैशलाइट काम नहीं की। Termux:API इंस्टॉल या अनुमति नहीं है: {error}",
        "volume_read_fail": "माफ़ कीजिए, वॉल्यूम पढ़ नहीं पाया। Termux:API इंस्टॉल या अनुमति नहीं है।",
        "volume_parse_fail": "माफ़ कीजिए, वॉल्यूम का स्तर समझ नहीं पाया।",
        "volume_how": "कहिए वॉल्यूम बढ़ाओ, वॉल्यूम घटाओ, या म्यूट।",
        "volume_set": "वॉल्यूम {level} कर दिया, कुल {maximum} में से।",
        "volume_set_fail": "माफ़ कीजिए, वॉल्यूम नहीं बदल पाया: {error}",
        "battery_read_fail": "माफ़ कीजिए, बैटरी पढ़ नहीं पाया। Termux:API इंस्टॉल या अनुमति नहीं है।",
        "battery_parse_fail": "माफ़ कीजिए, बैटरी की जानकारी समझ नहीं पाया।",
        "battery_no_level": "माफ़ कीजिए, बैटरी का स्तर पढ़ नहीं पाया।",
        "battery_is": "बैटरी {percent} प्रतिशत है{extra}।",
        "system_status": "सिस्टम स्थिति: {parts}।",
        "ip_is": "आपका पब्लिक IP पता {ip} है।",
        "ip_fail": "माफ़ कीजिए, आपका IP पता नहीं मिल पाया।",
        "draft_topic_ask": "पोस्ट किस बारे में है?",
        "draft_app_ask": "कौन सा ऐप — Instagram, Facebook या WhatsApp?",
        "draft_saved": "{app} के लिए ड्राफ्ट सहेज लिया। मैंने {app} खोल दिया है — post-draft.txt से ड्राफ्ट कॉपी करके खुद पोस्ट कीजिए। मैं आपके लिए Post नहीं दबा सकता।",
        "link_ask": "कौन सा लिंक जाँचूँ? पेस्ट कीजिए या बोलिए।",
        "link_no_link": "मुझे कोई लिंक नहीं मिला।",
        "link_verdict": "{verdict} — लिंक सुरक्षा जाँच (सिर्फ़ नियमों से, मैंने लिंक खोला नहीं)।",
        "link_reasons": "वजह: {reasons}।",
        "link_safe_note": "ठीक लगता है, फिर भी सावधान रहिए — ये जाँच 100 प्रतिशत गारंटी नहीं है।",
        "link_danger_note": "इसे मत खोलिए, और वहाँ कभी OTP या पासवर्ड शेयर मत कीजिए।",
        "phone_security_intro": "फोन सुरक्षा जाँच:",
        "phone_security_note": "जिन चीज़ों की जाँच नहीं कर पाया, उन्हें खुद Settings या Play Store में देखिए।",
        "password_ask": "पासवर्ड क्या है? मैं सिर्फ़ रेट करूँगा — इसे कभी स्टोर या भेजता नहीं हूँ।",
        "password_strength": "पासवर्ड मज़बूती: {label}, 5 में से {score}।",
        "password_tips": "सुझाव: {tips}।",
        "password_private": "मैंने आपका पासवर्ड कहीं स्टोर या भेजा नहीं है।",
        "malware_not_found": "मुझे {target} नहीं मिला। फोन पर कोई फाइल या फ़ोल्डर का रास्ता दीजिए।",
        "malware_no_apk": "{folder} में कोई APK फाइल नहीं मिली।",
        "malware_scanned": "{folder} में {count} ऐप फाइल जाँचीं।",
        "malware_suspicious": "{name}: शक्की — {reasons}।",
        "malware_safe": "{name}: सुरक्षित।",
        "malware_suspicious_note": "{count} शक्की फाइल — इन्हें इंस्टॉल मत कीजिए। ये सिर्फ़ एक बुनियादी जाँच है, पूरा एंटीवायरस नहीं: असली सुरक्षा Google Play Protect और सिर्फ़ Play Store से इंस्टॉल करना है।",
        "malware_safe_note": "कुछ शक्की नहीं मिला — लेकिन ये सिर्फ़ एक बुनियादी जाँच है, पूरा एंटीवायरस नहीं।",
        "photo_saved": "फोटो {path} में सहेज ली।",
        "photo_failed": "मैं फोटो नहीं ले पाया ({error})। Termux:API को कैमरा की अनुमति दीजिए और दोबारा कोशिश करें।",
        "location_failed": "मैं आपकी लोकेशन नहीं ले पाया ({error})। GPS चालू कीजिए और Termux:API को लोकेशन की अनुमति दीजिए।",
        "location_is": "आप {latitude} अक्षांश, {longitude} देशांतर पर हैं।",
        "location_parse_fail": "लोकेशन का जवाब मिला, लेकिन मैं समझ नहीं पाया।",
        "vibrate_needs_api": "वाइब्रेशन के लिए Termux:API चाहिए, जो यहाँ उपलब्ध नहीं है।",
        "vibrating": "वाइब्रेट कर रहा हूँ।",
        "whatsapp_no_number": "WhatsApp किस नंबर पर खोलूँ? जैसे कहें, whatsapp 9876543210 hello।",
        "whatsapp_opened": "{number} के साथ WhatsApp चैट खोल दी। मैसेज खुद लिखिए और Send दबाइए — मैं आपके लिए मैसेज नहीं भेजता।",
        "whatsapp_failed": "मैं WhatsApp नहीं खोल पाया ({error})।",
        "upi_how": "रकम और किसको देना है, बताइए — जैसे, pay 500 to mom।",
        "upi_no_payee": "मेरे पास {recipient} का UPI ID नहीं है। पहले सहेजिए: save payee {recipient} name@bank।",
        "upi_confirm": "{amount} रुपये {recipient} ({upi_id}) को दें? हाँ कहकर अपना UPI ऐप खोलिए।",
        "upi_confirm_big": "ये 1000 रुपये से ऊपर है — {amount} रुपये {recipient} को। क्या आप पक्का हैं? हाँ कहकर आगे बढ़िए।",
        "upi_cancelled": "ठीक है, पेमेंट रद्द। मैंने कुछ नहीं खोला।",
        "upi_opened": "{amount} रुपये {recipient} को देने के लिए आपका UPI ऐप खोल दिया। ऐप के अंदर अपने UPI PIN से पेमेंट पूरा कीजिए — मैं आपका UPI PIN कभी नहीं माँगता, और खुद पैसे नहीं भेज सकता।",
        "upi_open_failed": "मैं पेमेंट लिंक नहीं खोल पाया ({error})। लिंक ये था: {link} — मैं आपका UPI PIN कभी नहीं माँगता; अगर फिर भी देना है तो लिंक खुद अपने UPI ऐप में खोलिए।",
        "payee_how": "कहिए: save payee <name> <upi-id>। जैसे: save payee mom mom@okhdfcbank।",
        "payee_bad_id": "{upi_id} UPI ID जैसा नहीं लगता — इसमें @ होना चाहिए, जैसे name@okhdfcbank।",
        "payee_saved": "{name} को {upi_id} के रूप में सिर्फ़ इस फोन पर सहेज लिया। मैं payees कहीं अपलोड नहीं करता।",
        "payee_failed": "माफ़ कीजिए, मैं ये payee सहेज नहीं पाया।",
        "directions_ask": "कहाँ के रास्ते चाहिए?",
        "directions_opening": "{place} के रास्ते खोल रहा हूँ।",
        "directions_failed": "मैं रास्ते नहीं खोल पाया ({error})।",
        "translate_how": "जैसे कहें: hello को Hindi में translate करो।",
        "translate_unknown_lang": "माफ़ कीजिए, मुझे {language} भाषा नहीं आती। Hindi, Spanish या French आज़माएँ।",
        "translate_unreachable": "माफ़ कीजिए, अभी अनुवाद सेवा से संपर्क नहीं हो पाया।",
        "translate_busy": "माफ़ कीजिए, अनुवाद सेवा अभी व्यस्त है। थोड़ी देर बाद कोशिश करें।",
        "translate_result": "{language} में: {text}",
        "cricket_fail": "माफ़ कीजिए, अभी क्रिकेट स्कोर नहीं मिल पाया।",
        "cricket_empty": "माफ़ कीजिए, अभी कोई लाइव क्रिकेट स्कोर नहीं है।",
        "cricket_scores": "लाइव क्रिकेट स्कोर: {titles}।",
        "wifi_fail": "मैं Wi-Fi स्थिति नहीं जाँच पाया ({error})।",
        "wifi_not_connected": "लगता है आप Wi-Fi से जुड़े नहीं हैं।",
        "wifi_on": "आप Wi-Fi {ssid} पर हैं।",
        "speed_fail": "माफ़ कीजिए, इंटरनेट स्पीड नाप नहीं पाया। कनेक्शन जाँचिए।",
        "speed_result": "आपकी डाउनलोड स्पीड लगभग {speed} है।",
        "speed_ping": " Ping {ping} मिलीसेकंड है।",
        "wallpaper_changed": "वॉलपेपर बदल दिया: {name}।",
        "wallpaper_failed": "मैं वॉलपेपर नहीं बदल पाया ({error})।",
        "wallpaper_none": "मुझे कोई वॉलपेपर इमेज नहीं मिली। पहले DCIM या Pictures में Wallpapers फ़ोल्डर में कुछ JPG या PNG इमेज रखिए।",
        "voice_change_unavailable": "आवाज़ बदलना यहाँ उपलब्ध नहीं है — Termux:API कोई TTS इंजन नहीं बता पाया।",
        "voice_change_failed": "मैं {engine} वाली आवाज़ पर नहीं जा पाया। पुरानी आवाज़ ही रहेगी।",
        "voice_changed": "आवाज़ बदल दी: {engine}।",
        "lock_explain": "मैं Termux से स्क्रीन लॉक नहीं कर सकता — Android सिर्फ़ पावर बटन या डिवाइस-एडमिन ऐप को ही ये करने देता है। कृपया पावर बटन दबाइए।",
        "poweroff_explain": "मैं फोन बंद नहीं कर सकता — Android बिना root के किसी भी सामान्य ऐप को ये करने नहीं देता। कृपया पावर बटन दबाकर रखिए।",
        "pin_ask": "आगे बढ़ने के लिए अपना PIN बताइए।",
        "pin_wrong": "गलत PIN। दोबारा कोशिश कीजिए।",
        "pin_wrong_3x": "तीन बार गलत PIN। रद्द कर दिया।",
        "good_morning": "सुप्रभात, {name}। अभी {time} बजे हैं, {date} है। {weather} {news} {reminders} {classes}",
        "briefing": "ये रही आपकी ब्रीफ़िंग, {name}। अभी {time} बजे हैं, {date} है। {weather} {news} {reminders} {classes}",
        "briefing_weather": "{city} में मौसम {condition} है।",
        "briefing_weather_fail": "मौसम नहीं मिल पाया।",
        "briefing_news": "मुख्य सुर्खियाँ: {titles}।",
        "briefing_news_fail": "अभी कोई खबर नहीं है।",
        "briefing_reminders": "आज के आपके reminders: {items}।",
        "briefing_no_reminders": "आज आपका कोई reminder नहीं है।",
        "briefing_classes": "आज की आपकी क्लासें: {items}।",
        "briefing_no_classes": "आज timetable में कोई क्लास नहीं है — timetable.json में अपनी असली क्लास टाइमिंग भरिए।",
        "briefing_timetable_empty": "आपका timetable खाली है — timetable.json में अपनी असली क्लास टाइमिंग भरिए, फिर मैं यहाँ पढ़कर सुनाऊँगा।",
        "gemini_on": "Gemini AI चालू हो गया। जब मुझे जवाब नहीं पता होगा, मैं Gemini से पूछूँगा। आपकी key इसी डिवाइस पर रहती है।",
        "gemini_off": "Gemini AI बंद हो गया। अब मैं सिर्फ़ मुफ़्त वेब सर्च इस्तेमाल करूँगा।",
        "gemini_no_key": "Gemini चालू है, लेकिन इस डिवाइस पर कोई API key नहीं है। अपनी key PETER_GEMINI_API_KEY में या gemini_key.txt में डालिए (कभी शेयर नहीं होती)।",
        "offline_on": "ऑफ़लाइन मोड चालू हो गया। अब मैं बिना इंटरनेट के, डिवाइस पर ही सुनूँगा।",
        "offline_off": "ऑफ़लाइन मोड बंद हो गया। अब मैं Google speech recognition इस्तेमाल करूँगा।",
        "offline_no_model": "ऑफ़लाइन मोड के लिए पहले Vosk मॉडल चाहिए — एक बार के डाउनलोड के लिए README देखिए। अभी Google recognition पर वापस जा रहा हूँ।",
        "sync_exported": "Sync फाइल {path} में सहेज ली। इसे खुद अपने दूसरे डिवाइस पर ले जाइए (USB, केबल या फाइल भेजकर) और वहाँ sync import कहिए। कुछ भी कहीं अपलोड नहीं हुआ।",
        "sync_imported": "{path} से sync हो गया: {memory} यादें और {schedules} reminders मिल गए। कुछ भी कहीं अपलोड नहीं हुआ।",
        "sync_failed": "माफ़ कीजिए, मैं ये sync फाइल पढ़ नहीं पाया।",
        "sync_how": "कहिए: sync export — मैं एक फाइल सहेज दूँगा जिसे आप दूसरे डिवाइस पर ले जा सकते हैं। या: sync import <file>।",
        "vad_fallback": "नोट: असली voice detection यहाँ इंस्टॉल नहीं है, इसलिए मैं आवाज़ की ज़ोर से अंदाज़ा लगा रहा हूँ। सही detection के लिए pip install webrtcvad चलाएँ।",
    },
    "en": {
        "greeting": "{part}, {name}. I am Peter, your phone assistant. How can I help you?",
        "goodbye": "Goodbye, {name}. Have a great day.",
        "goodbye_short": "Goodbye, {name}.",
        "unknown": "Sorry, I did not understand that. Try asking for the time, or say open YouTube.",
        "could_not_understand": "Sorry, I could not understand the recording. Please try again.",
        "could_not_record": "Sorry, I could not record. Check the microphone permission.",
        "no_internet": "Sorry, I could not reach the internet. Voice recognition needs internet.",
        "speech_not_installed": "Speech recognition is not installed. Run pip install -r android/requirements.txt first.",
        "flac_missing": "FLAC is missing — run `pkg install flac` in Termux, then try again.",
        "listening": "Listening... speak — I will keep listening as long as you talk.",
        "listening_fixed": "Listening... (speak now, recording {seconds} seconds)",
        "time_is": "It is {time}.",
        "date_is": "Today is {date}.",
        "weather_is": "In {city}, the weather is {condition}.",
        "weather_fail": "Sorry, I could not get the weather for {city}.",
        "weather_unreachable": "Sorry, I could not reach the weather service.",
        "voice_needs_api": "Voice needs Termux:API. Please install it from F-Droid and allow the microphone permission.",
        "went_wrong": "Sorry, something went wrong. Please try again.",
        "answer_is": "The answer is {answer}.",
        "cannot_calculate": "Sorry, I could not calculate that.",
        "calculate_what": "What should I calculate?",
        "from_web": "From the web: {answer}",
        "from_gemini": "From Gemini AI: {answer}",
        "introduce": "I am Peter, your personal voice assistant on this phone. I was built for {name}.",
        "thanks": "You are welcome, sir.",
        "dont_know_about_user": "Sorry, I don't know that about Alex.",
        "timer_how_long": "For how long? Say, for example, set a timer for 5 minutes.",
        "timer_set": "Timer set for {label}. I will tell you when it finishes.",
        "timer_finished": "Timer finished — {label}.",
        "alarm_set": "Alarm set for {time}. I will wake you then.",
        "alarm_fired": "Alarm — it is {time}. Time to wake up!",
        "alarm_how": "At what time? Say, for example, set an alarm for 7 am.",
        "news_fail": "Sorry, I could not fetch the news right now. Check your internet and try again.",
        "news_empty": "Sorry, I could not fetch the news right now.",
        "news_headlines": "Here are the latest headlines: {titles}.",
        "convert_cannot": "Sorry, I cannot convert {src} to {dst}.",
        "convert_result": "{value} {src} is {result} {dst}.",
        "convert_how": "Tell me what to convert — for example, convert 5 km to miles, or convert 100 usd to inr.",
        "convert_unreachable": "Sorry, I could not reach the currency service right now.",
        "convert_no_rate": "Sorry, I do not know the rate for {dst}.",
        "dictionary_fail": "Sorry, I could not look up {word} right now.",
        "dictionary_none": "Sorry, I could not find a definition for {word}.",
        "dictionary_result": "{word}: {definition}",
        "jokes_not_installed": "The jokes feature is not installed.",
        "open_file_not_found": "Sorry, I could not find a file named {name} in Downloads, Documents or DCIM.",
        "opening": "Opening {name}.",
        "open_file_failed": "Found it at {path}, but I could not open it here ({error}).",
        "clipboard_copied": "Copied to the clipboard.",
        "clipboard_copy_failed": "I could not copy that ({error}).",
        "clipboard_read_failed": "I could not read the clipboard ({error}).",
        "clipboard_is": "Your clipboard says: {text}",
        "clipboard_empty": "Your clipboard is empty.",
        "remember_how": "Tell me what to remember — for example, remember that my favourite colour is blue.",
        "remember_saved": "Okay, I will remember that your {label} is {value}.",
        "remember_failed": "Sorry, I could not save that.",
        "history_empty": "No history yet. Give me a command first.",
        "history_list": "Your recent commands: {items}.",
        "reminder_how": "Say, for example: remind me every day at 7 am to study.",
        "reminder_saved": "Okay, I will remind you every day at {when} to {task} — while I am running.",
        "reminder_save_failed": "Sorry, I could not save that reminder.",
        "reminders_empty": "You have no daily reminders set.",
        "reminders_list": "Your daily reminders: {items}.",
        "notes_not_found": "I did not find {word} in your notes.",
        "notes_found": "Found {count} note(s) with {word}: {items}.",
        "battery_ann_on": "Battery announcements on. I will tell you the time and battery level every hour while I am running.",
        "battery_ann_already": "Battery announcements are already on.",
        "battery_ann_off": "Battery announcements off.",
        "remind_how": "Say it like this: remind me in 5 minutes to call mom. How long, and what should I remind you about?",
        "remind_set": "Okay, I will remind you in {minutes} minutes to {text}. Keep Peter running — reminders only work while I am open.",
        "reminder_fired": "Reminder: {text}",
        "open_failed": "Sorry, I could not open {name}: {error}",
        "open_unknown": "Sorry, I do not know how to open that yet.",
        "open_api_missing": "Sorry, I could not open {name}. Termux:API may not be installed — it comes from F-Droid.",
        "search_ask": "What should I search for?",
        "play_ask": "What should I play?",
        "wiki_ask": "What should I look up on Wikipedia?",
        "wiki_not_found": "Sorry, I could not find anything about {topic}.",
        "note_ask": "What should I write down?",
        "note_saved": "Note saved.",
        "file_ask": "Which file should I open?",
        "copy_ask": "What should I copy to the clipboard?",
        "call_ask": "What number should I call?",
        "call_no_number": "Sorry, I did not get a valid number.",
        "call_opening": "Opening the dialler for {number}. Press Call when ready.",
        "call_failed": "Sorry, I could not open the dialler: {error}",
        "sms_ask_number": "What number should I text?",
        "sms_no_number": "Sorry, I did not get a valid number.",
        "sms_ask_text": "What should the message say?",
        "sms_opening": "Message ready for {number}. Press Send in the Messages app.",
        "sms_failed": "Sorry, I could not open Messages: {error}",
        "flashlight_ask": "Should the flashlight be on or off?",
        "flashlight_same": "Okay, leaving the flashlight as it is.",
        "flashlight_set": "Flashlight {action}.",
        "flashlight_fail": "Sorry, the flashlight did not work. Termux:API may not be installed or allowed: {error}",
        "volume_read_fail": "Sorry, I could not read the volume. Termux:API may not be installed or allowed.",
        "volume_parse_fail": "Sorry, I could not understand the volume levels.",
        "volume_how": "Say volume up, volume down, or mute.",
        "volume_set": "Volume set to {level} out of {maximum}.",
        "volume_set_fail": "Sorry, I could not set the volume: {error}",
        "battery_read_fail": "Sorry, I could not read the battery. Termux:API may not be installed or allowed.",
        "battery_parse_fail": "Sorry, I could not understand the battery information.",
        "battery_no_level": "Sorry, I could not read the battery level.",
        "battery_is": "Battery is at {percent} percent{extra}.",
        "system_status": "System status: {parts}.",
        "ip_is": "Your public IP address is {ip}.",
        "ip_fail": "Sorry, I could not find your IP address.",
        "draft_topic_ask": "What is the post about?",
        "draft_app_ask": "Which app — Instagram, Facebook or WhatsApp?",
        "draft_saved": "Draft saved for {app}. I opened {app} — copy the draft from post-draft.txt and post it yourself. I cannot press Post for you.",
        "link_ask": "Which link should I check? Paste it or say it.",
        "link_no_link": "I did not get a link to check.",
        "link_verdict": "{verdict} — link safety check (rule-based only, I did not open the link).",
        "link_reasons": "Reasons: {reasons}.",
        "link_safe_note": "It looks okay, but stay careful — this check is not a 100 percent guarantee.",
        "link_danger_note": "Do not open it, and never share OTP or passwords there.",
        "phone_security_intro": "Phone security check:",
        "phone_security_note": "For the things I could not check, look in Settings or the Play Store yourself.",
        "password_ask": "What is the password? I will only rate it — I never store or send it.",
        "password_strength": "Password strength: {label}, {score} out of 5.",
        "password_tips": "Tips: {tips}.",
        "password_private": "I did not store or send your password anywhere.",
        "malware_not_found": "I could not find {target}. Give me a file or folder path on the phone.",
        "malware_no_apk": "No APK files found in {folder}.",
        "malware_scanned": "Scanned {count} app file(s) in {folder}.",
        "malware_suspicious": "{name}: SUSPICIOUS — {reasons}.",
        "malware_safe": "{name}: SAFE.",
        "malware_suspicious_note": "{count} suspicious file(s) — do not install them. This is a basic check, not a full antivirus: real protection is Google Play Protect plus installing only from the Play Store.",
        "malware_safe_note": "Nothing suspicious found — but this is only a basic check, not a full antivirus.",
        "photo_saved": "Photo saved to {path}.",
        "photo_failed": "I could not take a photo ({error}). Allow camera permission for Termux:API and try again.",
        "location_failed": "I could not get your location ({error}). Turn on GPS and allow location permission for Termux:API.",
        "location_is": "You are at latitude {latitude}, longitude {longitude}.",
        "location_parse_fail": "I got a location reply I could not understand.",
        "vibrate_needs_api": "Vibration needs Termux:API, which is not available here.",
        "vibrating": "Vibrating.",
        "whatsapp_no_number": "Which number should I open on WhatsApp? Say, for example, whatsapp 9876543210 hello.",
        "whatsapp_opened": "Opened a WhatsApp chat with {number}. Type your message and press send yourself — I never send messages for you.",
        "whatsapp_failed": "I could not open WhatsApp ({error}).",
        "upi_how": "Tell me the amount and who to pay — for example, pay 500 to mom.",
        "upi_no_payee": "I do not have a UPI ID for {recipient}. Save it first with: save payee {recipient} name@bank.",
        "upi_confirm": "Pay {amount} rupees to {recipient} ({upi_id})? Say yes to open your UPI app.",
        "upi_confirm_big": "This is above 1000 rupees — {amount} rupees to {recipient}. Are you sure? Say yes to continue.",
        "upi_cancelled": "Okay, payment cancelled. I did not open anything.",
        "upi_opened": "Opened your UPI app to pay {amount} rupees to {recipient}. Complete the payment inside the app with your own UPI PIN — I never ask for or handle your UPI PIN, and I cannot send money myself.",
        "upi_open_failed": "I could not open the payment link ({error}). The link was: {link} — I never ask for or handle your UPI PIN; open the link in your UPI app yourself if you still want to pay.",
        "payee_how": "Say: save payee <name> <upi-id>. For example: save payee mom mom@okhdfcbank.",
        "payee_bad_id": "{upi_id} does not look like a UPI ID — it must contain @, like name@okhdfcbank.",
        "payee_saved": "Saved {name} as {upi_id} on this phone only. I never upload payees anywhere.",
        "payee_failed": "Sorry, I could not save that payee.",
        "directions_ask": "Directions to where?",
        "directions_opening": "Opening directions to {place}.",
        "directions_failed": "I could not open directions ({error}).",
        "translate_how": "Say, for example: translate hello to Hindi.",
        "translate_unknown_lang": "Sorry, I do not know the language {language}. Try Hindi, Spanish or French.",
        "translate_unreachable": "Sorry, I could not reach the translation service right now.",
        "translate_busy": "Sorry, the translation service is busy right now. Try again later.",
        "translate_result": "In {language}: {text}",
        "cricket_fail": "Sorry, I could not fetch the cricket scores right now.",
        "cricket_empty": "Sorry, there are no live cricket scores right now.",
        "cricket_scores": "Live cricket scores: {titles}.",
        "wifi_fail": "I could not check the Wi-Fi status ({error}).",
        "wifi_not_connected": "You do not seem to be connected to Wi-Fi.",
        "wifi_on": "You are on Wi-Fi {ssid}.",
        "speed_fail": "Sorry, I could not measure your internet speed. Check your connection.",
        "speed_result": "Your download speed is about {speed}.",
        "speed_ping": " Ping is {ping} milliseconds.",
        "wallpaper_changed": "Wallpaper changed to {name}.",
        "wallpaper_failed": "I could not set the wallpaper ({error}).",
        "wallpaper_none": "I did not find any wallpaper images. Put some JPG or PNG images in the Wallpapers folder in your DCIM or Pictures folder first.",
        "voice_change_unavailable": "Voice changing is not available here — Termux:API could not list any TTS engines.",
        "voice_change_failed": "I could not switch to the voice {engine}. Keeping the current voice.",
        "voice_changed": "Voice changed to {engine}.",
        "lock_explain": "I cannot lock the screen from Termux — Android only allows the power button or a device-admin app to do that. Please press the power button.",
        "poweroff_explain": "I cannot switch the phone off — Android does not let any normal app do that without root. Please hold the power button.",
        "pin_ask": "Please tell me your PIN to continue.",
        "pin_wrong": "Wrong PIN. Please try again.",
        "pin_wrong_3x": "Wrong PIN three times. Cancelled.",
        "good_morning": "Good morning, {name}. It is {time} on {date}. {weather} {news} {reminders} {classes}",
        "briefing": "Here is your briefing, {name}. It is {time} on {date}. {weather} {news} {reminders} {classes}",
        "briefing_weather": "In {city}, the weather is {condition}.",
        "briefing_weather_fail": "I could not get the weather.",
        "briefing_news": "Top headlines: {titles}.",
        "briefing_news_fail": "No news right now.",
        "briefing_reminders": "Your reminders today: {items}.",
        "briefing_no_reminders": "You have no reminders today.",
        "briefing_classes": "Your classes today: {items}.",
        "briefing_no_classes": "No classes in your timetable today — fill timetable.json with your real class timings.",
        "briefing_timetable_empty": "Your timetable is empty — fill timetable.json with your real class timings and I will read them here.",
        "gemini_on": "Gemini AI is on. I will ask Gemini when I do not know an answer. Your key stays on this device.",
        "gemini_off": "Gemini AI is off. I will only use the free web search.",
        "gemini_no_key": "Gemini is on, but I have no API key on this device. Put your key in the PETER_GEMINI_API_KEY environment variable or in gemini_key.txt (never shared).",
        "offline_on": "Offline mode is on. I will use on-device speech recognition — no internet needed for listening.",
        "offline_off": "Offline mode is off. I will use Google speech recognition.",
        "offline_no_model": "Offline mode needs a Vosk model first — see the README for the one-time download. Falling back to Google recognition.",
        "sync_exported": "Sync file saved to {path}. Move it to your other device yourself (USB, cable or as a file) and say sync import there. Nothing was uploaded anywhere.",
        "sync_imported": "Sync imported from {path}: {memory} memories and {schedules} reminders merged. Nothing was uploaded anywhere.",
        "sync_failed": "Sorry, I could not read that sync file.",
        "sync_how": "Say: sync export, and I will save a file you can move to your other device. Or: sync import <file>.",
        "vad_fallback": "Note: real voice detection is not installed here, so I am using loudness instead. Install webrtcvad for proper voice detection.",
    },
}


def msg(key: str, lang: str = "hi", **kwargs) -> str:
    """A core reply in the given language (Hindi by default)."""
    table = STRINGS.get(lang) or STRINGS["hi"]
    template = table.get(key) or STRINGS["en"][key]
    return template.format(**kwargs)


def _lang_of(ctx) -> str:
    """Reply language of a handler context (FakeCtx in tests has none)."""
    lang = getattr(ctx, "lang", "hi")
    return lang if lang in ("hi", "en") else "hi"


def recognition_languages(lang: str) -> tuple[str, ...]:
    """Speech-recognition languages to try, in order. Hindi first."""
    return RECOGNITION_LANGUAGES.get(lang, RECOGNITION_LANGUAGES["hi"])


def flac_available() -> bool:
    """True when the `flac` binary is installed (needed by SpeechRecognition)."""
    return shutil.which("flac") is not None


def load_lang_preference() -> str:
    """Reply language: peter_config.json "lang" if set, else Hindi.

    The config file is phone-only (gitignored); a missing or broken file
    simply means Hindi.
    """
    try:
        with open(PIN_CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("lang") in ("hi", "en"):
            return data["lang"]
    except Exception:
        pass
    return "hi"


# --- continuous listening: audio energy (dependency-free) -------------------

def rms_int16(data: bytes) -> float:
    """RMS level of little-endian 16-bit PCM bytes. 0.0 for empty data."""
    if not data or len(data) < 2:
        return 0.0
    count = len(data) // 2
    samples = struct.unpack(f"<{count}h", data[: count * 2])
    return math.sqrt(sum(s * s for s in samples) / count)


def rms_of_pcm(data: bytes, sample_width: int = 2) -> float:
    """RMS level of raw PCM bytes (8- or 16-bit samples)."""
    if sample_width == 1:
        if not data:
            return 0.0
        return math.sqrt(sum((b - 128) ** 2 for b in data) / len(data))
    return rms_int16(data)


def wav_pcm_params(data: bytes) -> tuple[int, int] | None:
    """(bytes per sample, channels) from a WAV header, or None.

    Only the canonical 44-byte header is read; anything else returns None
    and the caller falls back to 16-bit mono.
    """
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    audio_format = struct.unpack_from("<H", data, 20)[0]
    channels = struct.unpack_from("<H", data, 22)[0]
    bits = struct.unpack_from("<H", data, 34)[0]
    if audio_format != 1 or channels < 1 or bits not in (8, 16):
        return None
    return (bits // 8, channels)


def decide_listening_stop(
    elapsed: float,
    speech_started: bool,
    silence_for: float,
    max_seconds: float,
    wait_for_speech: float = SPEECH_WAIT_SECONDS,
    silence_after: float = SILENCE_AFTER_SPEECH_SECONDS,
) -> bool:
    """True when a continuous recording should stop.

    Stops at the time cap, after ``wait_for_speech`` seconds with no speech
    at all, or after ``silence_after`` seconds of silence once speech was
    heard.
    """
    if elapsed >= max_seconds:
        return True
    if not speech_started:
        return elapsed >= wait_for_speech
    return silence_for >= silence_after


# --- real voice-activity detection (v3.2.0) ---------------------------------
# v3.1.0 decided speech vs silence by RMS loudness — a pause mid-sentence
# could cut a command short and steady noise could hold the mic open.
# webrtcvad (free, on-device, no key) decides per 20 ms frame instead.
# The recorder's WAV is usually 44.1 kHz, which webrtcvad does not accept
# (8000/16000/32000/48000 only), so new audio is resampled to 16 kHz in
# pure Python first (linear interpolation — good enough for detection).

def wav_header_info(data: bytes) -> tuple[int, int, int] | None:
    """(sample_rate, bytes_per_sample, channels) from a WAV header, or None."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    audio_format = struct.unpack_from("<H", data, 20)[0]
    channels = struct.unpack_from("<H", data, 22)[0]
    sample_rate = struct.unpack_from("<I", data, 24)[0]
    bits = struct.unpack_from("<H", data, 34)[0]
    if audio_format != 1 or channels < 1 or bits not in (8, 16):
        return None
    return (sample_rate, bits // 8, channels)


def resample_pcm_16k(pcm: bytes, src_rate: int, channels: int = 1, sample_width: int = 2) -> bytes:
    """Resample raw PCM to 16 kHz mono 16-bit (linear interpolation).

    Input may be 8- or 16-bit, mono or multi-channel (channels are
    averaged). Returns b"" for empty input or an unsupported rate.
    """
    if not pcm or src_rate <= 0:
        return b""
    if sample_width == 1:
        samples = [(b - 128) * 256 for b in pcm]
    else:
        count = len(pcm) // 2
        raw = struct.unpack(f"<{count}h", pcm[: count * 2])
        samples = list(raw)
    if channels > 1 and samples:
        samples = [
            sum(samples[i : i + channels]) // channels
            for i in range(0, len(samples) - channels + 1, channels)
        ]
    if src_rate == 16000:
        return struct.pack(f"<{len(samples)}h", *samples)
    out_count = int(len(samples) * 16000 / src_rate)
    if out_count <= 0:
        return b""
    out = []
    for i in range(out_count):
        pos = i * (len(samples) - 1) / max(out_count - 1, 1)
        lo = int(pos)
        hi = min(lo + 1, len(samples) - 1)
        frac = pos - lo
        out.append(int(samples[lo] * (1 - frac) + samples[hi] * frac))
    return struct.pack(f"<{len(out)}h", *out)


_VAD_INSTANCE = None
_VAD_BACKEND = "energy"


def vad_backend() -> str:
    """'webrtcvad' when the real detector loaded, else 'energy' (RMS fallback)."""
    _ensure_vad()
    return _VAD_BACKEND


def _ensure_vad():
    """Load webrtcvad once (or record that it is missing)."""
    global _VAD_INSTANCE, _VAD_BACKEND
    if _VAD_INSTANCE is not None or _VAD_BACKEND == "missing":
        return
    try:
        import webrtcvad

        _VAD_INSTANCE = webrtcvad.Vad(2)
        _VAD_BACKEND = "webrtcvad"
    except Exception:
        _VAD_BACKEND = "missing"


def vad_is_speech(frame_16k: bytes) -> bool:
    """True when a 20 ms frame of 16 kHz mono 16-bit PCM contains speech.

    Falls back to the RMS loudness check when webrtcvad is not installed.
    """
    _ensure_vad()
    if _VAD_INSTANCE is not None:
        try:
            return bool(_VAD_INSTANCE.is_speech(frame_16k, 16000))
        except Exception:
            pass
    return rms_int16(frame_16k) >= SPEECH_RMS_THRESHOLD


_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")


def safe_calculate(expression: str) -> float | int:
    """Evaluate simple arithmetic. Raises ValueError for anything else."""
    expr = expression.strip()
    if not expr or not _ARITHMETIC.fullmatch(expr):
        raise ValueError("Only simple arithmetic is supported.")
    return eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - digits/operators only


def extract_topic(query: str, *words: str) -> str:
    """Remove leading command words from a query, e.g. 'play' from 'play X'."""
    topic = query
    for word in words:
        topic = topic.replace(word, "", 1)
    return topic.strip()


NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "sixty": 60,
}

_REMINDER_RE = re.compile(
    r"remind me in\s+(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten"
    r"|fifteen|twenty|thirty|sixty)\s*(minute|minutes|min|mins|hour|hours|hr|hrs)"
    r"\s+to\s+(.+)",
    re.IGNORECASE,
)


def parse_reminder(query: str):
    """Parse 'remind me in 5 minutes to call mom' -> (5, 'call mom').

    Returns (minutes, text) or None when the query is not a reminder.
    """
    match = _REMINDER_RE.search(query.lower())
    if not match:
        return None
    raw_number, unit, text = match.group(1), match.group(2), match.group(3).strip()
    minutes = int(raw_number) if raw_number.isdigit() else NUMBER_WORDS[raw_number]
    if unit.startswith("hour") or unit.startswith("hr"):
        minutes *= 60
    return minutes, text


def parse_phone_number(query: str) -> str:
    """Pull the digits out of a query, e.g. 'call 9876543210' -> '9876543210'."""
    digits = re.sub(r"\D", "", query)
    return digits if len(digits) >= 10 else ""


# --------------------------------------------------------------------------
# Personal knowledge about Alex (mirrors peter/knowledge.py on the laptop)
# --------------------------------------------------------------------------

def load_knowledge_file(path: str) -> dict:
    """Load a JSON knowledge file ({} if missing or unreadable)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def short_bio(knowledge: dict) -> str:
    """One line about Alex, built only from loaded facts ('' if unknown)."""
    if not knowledge.get("name") or not knowledge.get("college"):
        return ""
    name = knowledge.get("name", "Alex")
    course = knowledge.get("course", "")
    semester = knowledge.get("semester", "")
    college = knowledge.get("college", "")
    hometown = knowledge.get("hometown", "")
    return (
        f"{name} is a {course} student ({semester}) at {college}, "
        f"from {hometown}."
    )


def answer_about_user(query: str, knowledge: dict, private: dict | None = None) -> str | None:
    """Answer a question about Alex from loaded facts, or None if unknown.

    Returns None when the question matches no known topic — the caller must
    say it does not know, never invent an answer.
    """
    q = query.lower()
    private = private or {}
    name = knowledge.get("name", "Alex")

    if any(k in q for k in ("who is alex", "tell me about alex", "alex kaun", "about alex")):
        bio = short_bio(knowledge)
        if not bio:
            return None
        goal = knowledge.get("career_goal", "")
        if goal:
            goal_text = goal[0].lower() + goal[1:] if goal[0].isupper() else goal
            bio += f" His goal is to {goal_text}."
        return bio

    if any(k in q for k in ("mera naam", "my name", "what is my name", "what's my name")):
        return f"Your name is {name}."

    if any(k in q for k in ("kahan padhta", "mera college", "my college", "university")):
        return (
            f"You study {knowledge.get('course', '')} "
            f"({knowledge.get('semester', '')}, {knowledge.get('section', '')}) "
            f"at {knowledge.get('college', '')}."
        )

    if any(k in q for k in ("mera youtube", "my youtube", "mera channel", "my channel")):
        channel = knowledge.get("youtube_channel", {})
        return (
            f"Your YouTube channel is {channel.get('name', '')} "
            f"({channel.get('handle', '')})."
        )

    if any(k in q for k in ("mera goal", "my goal")):
        goal = knowledge.get("career_goal", "")
        goal_text = goal[0].lower() + goal[1:] if goal and goal[0].isupper() else goal
        return f"Your goal is to {goal_text}."

    if any(k in q for k in ("mere bots", "my bots", "telegram bot", "mera telegram")):
        return (
            f"Your Telegram AI bot is {knowledge.get('telegram_bot', '')}. "
            "You also built a WhatsApp Business bot and me, Peter."
        )

    if any(k in q for k in ("kahan se", "hometown", "example town", "bihar")):
        return f"You are from {knowledge.get('hometown', '')}."

    if any(k in q for k in ("mera interest", "my interests", "kis cheez me interest")):
        interests = knowledge.get("interests", [])
        return f"You are interested in {', '.join(interests)}."

    if any(k in q for k in ("training", "training program")):
        training = knowledge.get("training", {})
        return (
            f"You are registered for {training.get('name', '')}, "
            f"{training.get('dates', '')}, {training.get('time', '')}."
        )

    if any(k in q for k in ("gid", "student ambassador", "ambassador")):
        return (
            "You are a Student Ambassador, "
            f"GID {knowledge.get('gemini_ambassador_gid', '')}."
        )

    if any(k in q for k in ("github", "mera repo", "my repo", "daily repo")):
        return f"Your daily GitHub repo is {knowledge.get('github_daily_repo', '')}."

    if any(k in q for k in ("phone number", "mera number", "my number", "mobile number")):
        phone = private.get("phone")
        if phone:
            return f"Your phone number is {phone}."
        return "I don't have your phone number saved on this device."

    if any(k in q for k in ("date of birth", "dob", "mera birthday", "my birthday")):
        dob = private.get("date_of_birth")
        if dob:
            return f"Your date of birth is {dob}."
        return "I don't have your date of birth saved on this device."

    if any(k in q for k in ("mera email", "my email", "meri email", "email id", "mail id")):
        emails = private.get("emails") or []
        if emails:
            return "Your emails are " + " and ".join(emails) + "."
        return "I don't have your email saved on this device."

    return None


KNOWLEDGE = load_knowledge_file(KNOWLEDGE_PATH)
PRIVATE_INFO = load_knowledge_file(PRIVATE_PATH)


# --------------------------------------------------------------------------
# Link safety check — rule-based, never opens the link.
# Same rules as the Telegram Cyber Safety Bot (SAFE / SHAK / KHATRA).
# No API key on the phone, so this is rule-based only.
# --------------------------------------------------------------------------

URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "shorte.st", "adf.ly", "rebrand.ly", "s.id"}
RISKY_TLDS = {"xyz", "top", "club", "online", "site", "buzz", "tk", "ml", "ga", "cf", "gq"}
BRANDS = ["google", "amazon", "flipkart", "paytm", "phonepe", "sbi", "hdfc", "icici", "irctc", "whatsapp", "telegram", "facebook", "instagram"]
TEXT_FLAGS = [
    ("otp", "OTP maang raha hai"),
    ("password", "Password maang raha hai"),
    ("pin", "PIN maang raha hai"),
    ("urgent", "Jaldi karne ka pressure bana raha hai"),
    ("turant", "Jaldi karne ka pressure bana raha hai"),
    ("blocked", "Account block hone ki dhamki de raha hai"),
    ("block ho", "Account block hone ki dhamki de raha hai"),
    ("prize", "Inaam/lottery ka lalach de raha hai"),
    ("lottery", "Inaam/lottery ka lalach de raha hai"),
    ("inaam", "Inaam/lottery ka lalach de raha hai"),
    ("congratulations", "Inaam/lottery ka lalach de raha hai"),
    ("kyc", "KYC ke naam par details maang raha hai"),
    ("verify your account", "Account verify ke naam par details maang raha hai"),
    ("job", "Naukri ke naam par paise/details maang sakta hai"),
    ("earn money", "Paise kamane ka lalach de raha hai"),
]


def rule_check_url(url):
    """Return (score, [reasons]) without opening the link. Higher = riskier."""
    import urllib.parse

    reasons = []
    score = 0
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return 2, ["Link ka format hi galat lag raha hai"]
    host = (parsed.netloc or "").lower().split("@")[-1].split(":")[0]
    if parsed.scheme == "http":
        score += 2
        reasons.append("https nahi hai, sirf http hai (data secure nahi)")
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host or ""):
        score += 3
        reasons.append("Link me IP address hai, naam nahi (aam taur par shak wala)")
    if "xn--" in host:
        score += 2
        reasons.append("Link me ajeeb characters (punycode) hain")
    if host in SHORTENERS:
        score += 2
        reasons.append("Short link hai, asli address chhupa hai")
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    if tld in RISKY_TLDS:
        score += 1
        reasons.append(f".{tld} domain aksar fraud me use hota hai")
    if host.count(".") >= 3:
        score += 1
        reasons.append("Bahut zyada sub-domain hain (nakli site jaisa lagta hai)")
    if len(url) > 120:
        score += 1
        reasons.append("Link bahut lamba hai")
    for brand in BRANDS:
        if brand in host and not host.endswith(brand + ".com") and not host.endswith(brand + ".in"):
            score += 3
            reasons.append(f"'{brand}' naam use kar raha hai par asli {brand} site nahi lagti")
    return score, reasons


def rule_check_text(text):
    low = text.lower()
    return [reason for word, reason in TEXT_FLAGS if word in low]


def check_link(text):
    """Check a message/link. Returns (verdict, [reasons]). Never opens the link.

    Rule-based only (no API key on the phone): SAFE, SHAK or KHATRA.
    """
    urls = URL_RE.findall(text)
    all_reasons = []
    top_score = 0
    for url in urls:
        score, reasons = rule_check_url(url)
        top_score = max(top_score, score)
        all_reasons.extend(reasons)
    text_reasons = rule_check_text(text)
    if text_reasons:
        top_score = max(top_score, 2)
        all_reasons.extend(text_reasons)
    seen = set()
    reasons = [r for r in all_reasons if not (r in seen or seen.add(r))]
    if top_score >= 3:
        verdict = "KHATRA"
    elif reasons:
        verdict = "SHAK"
    else:
        verdict = "SAFE"
    return verdict, reasons


# --------------------------------------------------------------------------
# Password strength — counted in memory only, never stored or sent anywhere.
# --------------------------------------------------------------------------

def password_strength(password: str):
    """Rate a password. Returns (score 0-5, label, [tips])."""
    score = 0
    tips = []
    length = len(password)
    if length >= 12:
        score += 2
    elif length >= 8:
        score += 1
    else:
        tips.append("Make it at least 12 characters long")
    has_lower = any(c.islower() for c in password)
    has_upper = any(c.isupper() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_symbol = any(not c.isalnum() for c in password)
    if has_lower and has_upper:
        score += 1
    else:
        tips.append("Mix capital and small letters")
    if has_digit:
        score += 1
    else:
        tips.append("Add some numbers")
    if has_symbol:
        score += 1
    else:
        tips.append("Add a symbol like ! @ # $")
    if score >= 4:
        label = "Strong"
    elif score >= 2:
        label = "Medium"
    else:
        label = "Weak"
    return score, label, tips


# --------------------------------------------------------------------------
# Peter PIN lock — a simple PIN for sensitive actions (call / SMS).
# The PIN itself is never stored: only its SHA-256 hash lives in
# peter_config.json on the phone (gitignored, never in the repo).
# --------------------------------------------------------------------------

def pin_sha256(pin: str) -> str:
    import hashlib

    return hashlib.sha256(pin.encode("utf-8")).hexdigest()


def verify_pin(pin: str, expected_hash: str) -> bool:
    return bool(expected_hash) and pin_sha256(pin) == expected_hash


def load_pin_hash() -> str:
    config = load_knowledge_file(PIN_CONFIG_PATH)
    value = config.get("pin_sha256", "")
    return value if isinstance(value, str) else ""


# --------------------------------------------------------------------------
# Malware scan — basic static check of APK files before installing.
# NOT a full antivirus: real protection is Google Play Protect plus
# installing only from the Play Store.
# --------------------------------------------------------------------------

DANGEROUS_COMBOS = [
    ({"android.permission.SEND_SMS", "android.permission.READ_CONTACTS", "android.permission.RECEIVE_BOOT_COMPLETED"},
     "Can send SMS, read contacts and start on boot — classic SMS-fraud combo"),
    ({"android.permission.BIND_DEVICE_ADMIN"},
     "Asks for device-admin rights — can lock or wipe the phone"),
    ({"android.permission.READ_SMS", "android.permission.INTERNET"},
     "Can read SMS messages and send data online — OTP theft risk"),
    ({"android.permission.SYSTEM_ALERT_WINDOW", "android.permission.BIND_ACCESSIBILITY_SERVICE"},
     "Can draw over other apps and read the screen — overlay-scam risk"),
    ({"android.permission.READ_SMS", "android.permission.SEND_SMS"},
     "Can read and send SMS without you seeing it"),
]

SUSPICIOUS_PACKAGE_WORDS = [
    "systemupdate", "system-update", "googleplay", "google-play",
    "playstore", "play-store", "securityupdate",
]


def _apk_strings(data: bytes) -> list:
    """Printable ASCII strings (4+ chars) from binary data.

    Real manifests store text as UTF-16LE, so both encodings are tried.
    This is approximate — a basic static check, not a full parser.
    """
    strings = []
    text = data.decode("ascii", errors="ignore")
    strings.extend(re.findall(r"[ -~]{4,}", text))
    text16 = data.decode("utf-16-le", errors="ignore")
    strings.extend(re.findall(r"[ -~]{4,}", text16))
    return strings


def _manifest_tokens(strings: list) -> list:
    """Split extracted manifest strings into tokens.

    Real manifests separate strings with non-printable bytes, but a
    plain-text manifest may run them together with spaces or quotes —
    split those too so permissions and package names are still found.
    """
    tokens = []
    for s in strings:
        tokens.extend(re.split(r"[\s\"'=<>,;]+", s))
    return [t for t in tokens if t]


def _guess_package(strings: list) -> str:
    """Best-guess package name from manifest strings (may be empty)."""
    for s in strings:
        if s.startswith("android.permission."):
            continue
        if re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+", s or ""):
            return s
    return ""


def scan_apk_file(path: str):
    """Basic static check of one APK. Returns (verdict, package, [reasons]).

    Verdict is SAFE or SUSPICIOUS. This checks the app's requested
    permissions and package name only — it is NOT a full antivirus.
    """
    import zipfile

    try:
        with zipfile.ZipFile(path) as zf:
            try:
                manifest = zf.read("AndroidManifest.xml")
            except KeyError:
                return "SUSPICIOUS", "", ["No AndroidManifest.xml — not a real app file"]
    except (OSError, zipfile.BadZipFile):
        return "SUSPICIOUS", "", ["Could not open the file as an APK (zip)"]
    strings = _apk_strings(manifest)
    tokens = _manifest_tokens(strings)
    permissions = {t for t in tokens if t.startswith("android.permission.")}
    package = _guess_package(tokens)
    reasons = []
    for combo, reason in DANGEROUS_COMBOS:
        if combo.issubset(permissions):
            reasons.append(reason)
    low_package = package.lower()
    for word in SUSPICIOUS_PACKAGE_WORDS:
        if word in low_package:
            reasons.append(
                f"Package name looks like a fake system app ('{word}' in {package})"
            )
            break
    verdict = "SUSPICIOUS" if reasons else "SAFE"
    return verdict, package, reasons


def scan_apks_in_folder(folder: str):
    """Scan every .apk in a folder. Returns [(path, verdict, package, reasons)]."""
    results = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return results
    for name in names:
        if name.lower().endswith(".apk"):
            path = os.path.join(folder, name)
            verdict, package, reasons = scan_apk_file(path)
            results.append((path, verdict, package, reasons))
    return results


def default_downloads_folder() -> str:
    """Best-guess Downloads folder on the phone."""
    candidates = [
        os.path.expanduser("~/storage/downloads"),
        "/sdcard/Download",
        os.path.expanduser("~/storage/shared/Download"),
    ]
    for folder in candidates:
        if os.path.isdir(folder):
            return folder
    return candidates[0]


# --------------------------------------------------------------------------
# Phone security status — only what can be checked without root.
# Anything that cannot be read says so honestly; there is no faked
# overall secure/insecure verdict.
# --------------------------------------------------------------------------

def get_phone_security_status() -> list:
    """Facts that can be checked without root. Returns [(label, value)]."""
    facts = []
    ok, out = run_cmd(["getprop", "ro.crypto.state"], timeout=10)
    if ok and out.strip():
        state = out.strip().lower()
        if state == "encrypted":
            facts.append(("Encryption", "On (encrypted)"))
        else:
            facts.append(("Encryption", f"State: {state}"))
    else:
        facts.append(("Encryption", "Could not determine (getprop not available)"))
    if on_termux():
        facts.append(("Termux:API", "Available"))
    else:
        facts.append(
            ("Termux:API", "Not installed — install Termux:API from F-Droid for voice and device features")
        )
    facts.append(
        ("Screen lock", "Could not determine without root — check Settings > Security > Screen lock yourself")
    )
    facts.append(
        ("Google Play Protect", "Could not determine from Termux — check Play Store > Profile > Play Protect yourself")
    )
    return facts


# --------------------------------------------------------------------------
# Extra features — pure helpers (timer, news, currency, dictionary, units,
# quotes, Hindi words, greetings, file search, UPI). Mirrors
# peter/features.py on the laptop; kept dependency-free so they are testable.
# --------------------------------------------------------------------------

_TIME_UNITS = {
    "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600,
    "minute": 60, "minutes": 60, "min": 60, "mins": 60,
    "second": 1, "seconds": 1, "sec": 1, "secs": 1,
}

_TIMER_RE = re.compile(r"(\d+)\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)")


def parse_timer(text: str) -> int | None:
    """Parse "5 minutes", "1 hour 30 minutes", "90 seconds" -> seconds."""
    total = 0
    for amount, unit in _TIMER_RE.findall(text.lower()):
        total += int(amount) * _TIME_UNITS[unit]
    return total or None


def format_duration(seconds: int, lang: str = "en") -> str:
    """90 -> "1 minute 30 seconds"; 3600 -> "1 hour"."""
    parts = []
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if lang == "hi":
        if hours:
            parts.append(f"{hours} घंटा" if hours == 1 else f"{hours} घंटे")
        if minutes:
            parts.append(f"{minutes} मिनट")
        if secs or not parts:
            parts.append(f"{secs} सेकंड")
        return " ".join(parts)
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs or not parts:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return " ".join(parts)


_LENGTH_TO_METRE = {
    "mm": 0.001, "millimetre": 0.001, "millimetres": 0.001,
    "millimeter": 0.001, "millimeters": 0.001,
    "cm": 0.01, "centimetre": 0.01, "centimetres": 0.01,
    "centimeter": 0.01, "centimeters": 0.01,
    "m": 1.0, "metre": 1.0, "metres": 1.0, "meter": 1.0, "meters": 1.0,
    "km": 1000.0, "kilometre": 1000.0, "kilometres": 1000.0,
    "kilometer": 1000.0, "kilometers": 1000.0,
    "inch": 0.0254, "inches": 0.0254, "in": 0.0254,
    "foot": 0.3048, "feet": 0.3048, "ft": 0.3048,
    "yard": 0.9144, "yards": 0.9144, "yd": 0.9144,
    "mile": 1609.344, "miles": 1609.344, "mi": 1609.344,
}

_WEIGHT_TO_GRAM = {
    "mg": 0.001, "milligram": 0.001, "milligrams": 0.001,
    "g": 1.0, "gram": 1.0, "grams": 1.0, "gm": 1.0,
    "kg": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0,
    "oz": 28.349523125, "ounce": 28.349523125, "ounces": 28.349523125,
    "lb": 453.59237, "lbs": 453.59237, "pound": 453.59237, "pounds": 453.59237,
}

_TEMPERATURE = {"c", "celsius", "f", "fahrenheit", "k", "kelvin"}

_UNIT_RE = re.compile(r"([\d.]+)\s*([a-z]+)\s*(?:to|in)\s*([a-z]+)")


def parse_unit_command(text: str) -> tuple[float, str, str] | None:
    """Parse "convert 5 km to miles" -> (5.0, "km", "miles")."""
    match = _UNIT_RE.search(text.lower())
    if not match:
        return None
    try:
        value = float(match.group(1))
    except ValueError:
        return None
    return value, match.group(2), match.group(3)


def convert_units(value: float, from_unit: str, to_unit: str) -> float | None:
    """Convert between two units of the same kind. None if not convertible."""
    src, dst = from_unit.lower(), to_unit.lower()
    if src in _LENGTH_TO_METRE and dst in _LENGTH_TO_METRE:
        return value * _LENGTH_TO_METRE[src] / _LENGTH_TO_METRE[dst]
    if src in _WEIGHT_TO_GRAM and dst in _WEIGHT_TO_GRAM:
        return value * _WEIGHT_TO_GRAM[src] / _WEIGHT_TO_GRAM[dst]
    if src in _TEMPERATURE and dst in _TEMPERATURE:
        return _convert_temperature(value, src, dst)
    return None


def _convert_temperature(value: float, src: str, dst: str) -> float:
    if src in ("c", "celsius"):
        celsius = value
    elif src in ("f", "fahrenheit"):
        celsius = (value - 32) * 5 / 9
    else:  # kelvin
        celsius = value - 273.15
    if dst in ("c", "celsius"):
        return celsius
    if dst in ("f", "fahrenheit"):
        return celsius * 9 / 5 + 32
    return celsius + 273.15


_CURRENCY_ALIASES = {
    "dollar": "usd", "dollars": "usd", "rupee": "inr", "rupees": "inr",
    "euro": "eur", "euros": "eur", "pound": "gbp", "pounds": "gbp",
    "yen": "jpy", "yuan": "cny", "dirham": "aed", "riyal": "sar",
}

_CURRENCY_RE = re.compile(
    r"([\d.]+)?\s*(dollars?|rupees?|euros?|pounds?|yen|yuan|dirham|riyal|[a-z]{3})"
    r"\s*(?:to|in)\s*(dollars?|rupees?|euros?|pounds?|yen|yuan|dirham|riyal|[a-z]{3})"
)


def parse_currency_command(text: str) -> tuple[float, str, str] | None:
    """Parse "convert 100 usd to inr" / "100 dollars in rupees". Amount defaults to 1."""
    match = _CURRENCY_RE.search(text.lower())
    if not match:
        return None
    amount = float(match.group(1)) if match.group(1) else 1.0
    src = _CURRENCY_ALIASES.get(match.group(2), match.group(2)).upper()
    dst = _CURRENCY_ALIASES.get(match.group(3), match.group(3)).upper()
    return amount, src, dst


def format_currency(amount: float, src: str, dst: str, rates: dict, lang: str = "en") -> str | None:
    """Format a conversion from an open.er-api.com rates dict. None if unknown."""
    rate = rates.get(dst.upper())
    if rate is None:
        return None
    converted = amount * rate
    if lang == "hi":
        return f"{amount:g} {src.upper()}, {converted:,.2f} {dst.upper()} के बराबर है।"
    return f"{amount:g} {src.upper()} is {converted:,.2f} {dst.upper()}."


def parse_dictionary_response(data) -> str | None:
    """Pick the first definition (+ example) from a dictionaryapi.dev reply."""
    try:
        entry = data[0]
        meaning = entry["meanings"][0]
        definition = meaning["definitions"][0]
        text = definition["definition"]
        example = definition.get("example")
        if example:
            text += f" Example: {example}."
        return text
    except (IndexError, KeyError, TypeError):
        return None


def parse_news_rss(xml_text: str, limit: int = 5) -> list[str]:
    """Return up to ``limit`` headlines from an RSS feed."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    titles = []
    for item in root.iter("item"):
        title = item.findtext("title")
        if title:
            titles.append(title.strip())
        if len(titles) >= limit:
            break
    return titles


QUOTES = [
    "The best way to predict the future is to create it. — Abraham Lincoln",
    "Success is not final, failure is not fatal: it is the courage to continue that counts. — Winston Churchill",
    "Do not wait to strike till the iron is hot, but make it hot by striking. — William Butler Yeats",
    "The only way to do great work is to love what you do. — Steve Jobs",
    "It always seems impossible until it is done. — Nelson Mandela",
    "Believe you can and you are halfway there. — Theodore Roosevelt",
    "Hard work beats talent when talent does not work hard. — Tim Notke",
    "Your time is limited, so do not waste it living someone else's life. — Steve Jobs",
    "The future depends on what you do today. — Mahatma Gandhi",
    "Small deeds done are better than great deeds planned. — Peter Marshall",
    "A little progress each day adds up to big results.",
    "Learn as if you will live forever, live as if you will die tomorrow. — Mahatma Gandhi",
]


def random_quote(lang: str = "en") -> str:
    """A motivational quote in the reply language."""
    if lang == "hi":
        return random.choice(HINDI_QUOTES)
    return random.choice(QUOTES)


HINDI_QUOTES = [
    "भविष्य की सबसे अच्छी भविष्यवाणी उसे बनाना है। — अब्राहम लिंकन",
    "सफलता अंतिम नहीं, असफलता घातक नहीं: जारी रखने का साहस ही मायने रखता है। — विंस्टन चर्चिल",
    "महान काम करने का एकमात्र तरीका है, अपने काम से प्यार करना। — स्टीव जॉब्स",
    "जब तक पूरा न हो जाए, तब तक असंभव ही लगता है। — नेल्सन मंडेला",
    "कड़ी मेहनत प्रतिभा को हरा देती है, जब प्रतिभा कड़ी मेहनत नहीं करती। — टिम नोटके",
    "आपका समय सीमित है, इसलिए किसी और की ज़िंदगी जीकर इसे बर्बाद मत कीजिए। — स्टीव जॉब्स",
    "भविष्य इस पर निर्भर करता है कि आप आज क्या करते हैं। — महात्मा गांधी",
    "रोज़ थोड़ी-थोड़ी तरक्की बड़े नतीजे देती है।",
    "ऐसे सीखो जैसे हमेशा जीना हो, ऐसे जियो जैसे कल मरना हो। — महात्मा गांधी",
    "मेहनत करने वालों की कभी हार नहीं होती।",
]


HINDI_JOKES = [
    "टीचर: तुम्हारा होमवर्क कहाँ है? छात्र: सर, मेरा कुत्ता खा गया। टीचर: तुम्हारे पास कुत्ता कब से है? छात्र: कल से, सर — होमवर्क खाते ही पाल लिया!",
    "एक आदमी डॉक्टर से: डॉक्टर साहब, मुझे भूलने की बीमारी है। डॉक्टर: कब से? आदमी: किससे?",
    "पप्पू: पापा, मैं बड़ा होकर क्या बनूँगा? पापा: बेटा, जो भी बनो, पहले होमवर्क पूरा कर लो!",
    "टीचर: बताओ, सबसे तेज़ क्या होता है? छात्र: सर, मेरी मम्मी की चप्पल!",
    "दोस्त: तू इतना खुश क्यों है? मैं: क्योंकि आज मेरा फोन 100 प्रतिशत चार्ज है!",
]


HINDI_WORDS = {
    "samay": "time",
    "mausam": "weather",
    "kholo": "open",
    "khol": "open",
    "band": "stop",
    "namaste": "hello",
    "shukriya": "thanks",
    "dhanyavad": "thanks",
    "khabar": "news",
    "samachar": "news",
    "mazaak": "joke",
    "chutkula": "joke",
    "hisaab": "calculate",
    "ganit": "calculate",
    "not": "note",
    "yaad": "note",
    "tasveer": "screenshot",
    "aaj": "today",
    "kal": "tomorrow",
    "batao": "tell",
    "sunao": "tell",
    "kaisa": "",
    "hai": "",
    "gaana": "play",
    "geet": "play",
    "roshni": "flashlight",
    "battery": "battery",
    "sthiti": "status",
    "khojo": "search",
    "dhoondho": "search",
    "likho": "note",
    "matlab": "meaning",
    "arth": "meaning",
    "prerna": "quote",
    "suvichar": "quote",
}

_HINDI_WORD_RE = re.compile(r"[a-z]+")


def translate_hindi(query: str) -> str:
    """Replace whole Roman-Hindi words with the English Peter understands."""
    def _swap(match):
        return HINDI_WORDS.get(match.group(0), match.group(0))

    return _HINDI_WORD_RE.sub(_swap, query)


def greeting_for_hour(hour: int, lang: str = "en") -> str:
    """Good morning / afternoon / evening / night for a 0-23 hour."""
    if lang == "hi":
        if 5 <= hour < 12:
            return "शुभ प्रभात"
        if 12 <= hour < 17:
            return "शुभ दोपहर"
        if 17 <= hour < 21:
            return "शुभ संध्या"
        return "शुभ रात्रि"
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 21:
        return "Good evening"
    return "Good night"


_HINDI_WEEKDAYS = [
    "सोमवार",
    "मंगलवार",
    "बुधवार",
    "गुरुवार",
    "शुक्रवार",
    "शनिवार",
    "रविवार",
]
_HINDI_MONTHS = [
    "जनवरी",
    "फरवरी",
    "मार्च",
    "अप्रैल",
    "मई",
    "जून",
    "जुलाई",
    "अगस्त",
    "सितंबर",
    "अक्टूबर",
    "नवंबर",
    "दिसंबर",
]


def _hindi_daypart(hour: int) -> str:
    if 5 <= hour < 12:
        return "सुबह"
    if 12 <= hour < 17:
        return "दोपहर"
    if 17 <= hour < 21:
        return "शाम"
    return "रात"


def format_time_hindi(moment: datetime.datetime) -> str:
    """'रात 9:15' style 12-hour time for Hindi replies."""
    hour12 = moment.hour % 12 or 12
    return f"{_hindi_daypart(moment.hour)} {hour12}:{moment.minute:02d}"


def format_date_hindi(moment: datetime.datetime) -> str:
    """'रविवार, 29 नवंबर 2026' style date for Hindi replies."""
    return (
        f"{_HINDI_WEEKDAYS[moment.weekday()]}, "
        f"{moment.day} {_HINDI_MONTHS[moment.month - 1]} {moment.year}"
    )


# Devanagari spellings of the Roman-Hindi command words Peter understands.
# Google's hi-IN recognition returns Devanagari ("समय क्या है"); mapping
# those words back to Roman keeps the existing command matching working.
# Words not in this table pass through unchanged.
DEVANAGARI_WORDS = {
    "समय": "samay",
    "मौसम": "mausam",
    "खोलो": "kholo",
    "खोल": "khol",
    "बंद": "band",
    "नमस्ते": "namaste",
    "शुक्रिया": "shukriya",
    "धन्यवाद": "dhanyavad",
    "खबर": "khabar",
    "समाचार": "samachar",
    "मज़ाक": "mazaak",
    "मजाक": "mazaak",
    "चुटकुला": "chutkula",
    "हिसाब": "hisaab",
    "गणित": "ganit",
    "नोट": "not",
    "याद": "yaad",
    "तस्वीर": "tasveer",
    "आज": "aaj",
    "कल": "kal",
    "बताओ": "batao",
    "सुनाओ": "sunao",
    "कैसा": "kaisa",
    "है": "hai",
    "गाना": "gaana",
    "गीत": "geet",
    "रोशनी": "roshni",
    "बैटरी": "battery",
    "स्थिति": "sthiti",
    "खोजो": "khojo",
    "ढूंढो": "dhoondho",
    "लिखो": "likho",
    "मतलब": "matlab",
    "अर्थ": "arth",
    "प्रेरणा": "prerna",
    "सुविचार": "suvichar",
    "क्या": "kya",
    "मेरा": "mera",
    "मेरी": "meri",
    "नाम": "naam",
    "कौन": "kaun",
    "कहाँ": "kahan",
    "कहां": "kahan",
    "मुझे": "mujhe",
    "मैं": "main",
    "हूँ": "hoon",
    "हूं": "hoon",
    "करो": "karo",
    "दिखाओ": "dikhao",
    "बताइए": "batao",
}

_DEVANAGARI_WORD_RE = re.compile(r"[\u0900-\u097F]+")


def transliterate_devanagari(query: str) -> str:
    """Map known Devanagari words to the Roman-Hindi Peter understands."""
    def _swap(match):
        return DEVANAGARI_WORDS.get(match.group(0), match.group(0))

    return _DEVANAGARI_WORD_RE.sub(_swap, query)


def find_phone_file(name: str, search_roots: list[str] | None = None) -> str | None:
    """Find the first file whose name contains ``name`` (case-insensitive).

    Searches Downloads, Documents and DCIM under Termux storage, at most
    two levels deep. Returns the full path or None.
    """
    needle = name.strip().lower()
    if not needle:
        return None
    if search_roots is None:
        home = os.path.expanduser("~")
        candidates = [
            os.path.join(home, "storage", "downloads"),
            os.path.join(home, "storage", "shared", "Download"),
            os.path.join(home, "storage", "documents"),
            os.path.join(home, "storage", "dcim"),
        ]
        search_roots = [path for path in candidates if os.path.isdir(path)]
    for root in search_roots:
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath[len(root):].count(os.sep)
            if depth >= 2:
                dirnames[:] = []
            for filename in filenames:
                if needle in filename.lower():
                    return os.path.join(dirpath, filename)
    return None


# --------------------------------------------------------------------------
# UPI payments — the ONLY safe and real way.
#
# Peter NEVER asks for, stores, types or handles the UPI PIN, and NEVER
# auto-sends money. Peter only builds a prefilled UPI payment link
# (upi://pay?pa=...&pn=...&am=...&cu=INR) and opens it with termux-open,
# so the user's own UPI app (Google Pay / PhonePe / Paytm) opens with the
# amount and recipient already filled in. The USER then completes the
# payment inside that app with his own UPI PIN. No app or script can
# submit a UPI PIN or authorise a transaction — the PIN only works inside
# the UPI app's own secure screen — and a spoken PIN could be overheard
# or recorded, so Peter must never ask for it.
# --------------------------------------------------------------------------

def is_valid_upi_id(value: str) -> bool:
    """Rough UPI ID check: something@something, no spaces, safe characters."""
    if not value or " " in value or "@" not in value:
        return False
    local, _, handle = value.partition("@")
    if not local or not handle:
        return False
    allowed = set("abcdefghijklmnopqrstuvwxyz0123456789._-@")
    return all(ch in allowed for ch in value.lower())


def build_upi_link(pa: str, pn: str, amount: float) -> str:
    """Build a prefilled UPI payment link. The link itself sends nothing."""
    params = {"pa": pa, "pn": pn, "am": f"{amount:g}", "cu": "INR"}
    return "upi://pay?" + urlencode(params)


def parse_payment_command(query: str) -> tuple[float | None, str | None]:
    """Parse "pay 500 to mom" / "pay rs 250 to rahul@okhdfcbank".

    Returns (amount, recipient) or (None, None) when either is missing.
    """
    if " to " not in query:
        return None, None
    left, _, right = query.partition(" to ")
    recipient = right.strip()
    if not recipient:
        return None, None
    match = re.search(r"([\d,]+(?:\.\d{1,2})?)", left)
    if not match:
        return None, None
    try:
        amount = float(match.group(1).replace(",", ""))
    except ValueError:
        return None, None
    return amount, recipient


def confirmations_needed(amount: float) -> int:
    """1 confirmation always; a second one for amounts above ₹1000."""
    return 2 if amount > 1000 else 1


def load_payees() -> dict:
    """Saved payees from the phone-only payees.json ({} when absent)."""
    try:
        with open(PAYEES_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_payee(name: str, upi_id: str) -> bool:
    """Save a payee name -> UPI ID on this phone only. False when invalid."""
    if not is_valid_upi_id(upi_id):
        return False
    payees = load_payees()
    payees[name.strip().lower()] = upi_id.strip()
    try:
        with open(PAYEES_PATH, "w", encoding="utf-8") as f:
            json.dump(payees, f, indent=2)
        return True
    except OSError:
        return False


def resolve_payee(recipient: str, payees: dict) -> str | None:
    """Map a spoken recipient to a UPI ID: saved payee name, first word,
    or the recipient itself when it already looks like a UPI ID."""
    key = recipient.strip().lower()
    if key in payees:
        return payees[key]
    first = key.split()[0] if key.split() else ""
    if first in payees:
        return payees[first]
    if is_valid_upi_id(recipient.strip()):
        return recipient.strip()
    return None


# --------------------------------------------------------------------------
# v3.0.0 (JARVIS-analysis batch) — teach-me memory, history, scheduler,
# web Q&A, directions, translate, cricket, Wi-Fi, notes search, wallpaper.
# Mirrors peter/features.py on the laptop.
# --------------------------------------------------------------------------

MEMORY_PATH = os.path.join(BASE_DIR, "memory.json")
HISTORY_PATH = os.path.join(BASE_DIR, "history.json")
SCHEDULES_PATH = os.path.join(BASE_DIR, "schedules.json")

_REMEMBER_RE = re.compile(
    r"remember (?:that )?(.+?)\s+(?:is|are)\s+(.+)", re.IGNORECASE
)


def parse_remember(text: str) -> tuple[str, str] | None:
    """Parse "remember that my favourite colour is blue" -> (key, value)."""
    match = _REMEMBER_RE.search(text.strip().lower())
    if not match:
        return None
    key = match.group(1).strip()
    value = match.group(2).strip().strip(".")
    if not key or not value:
        return None
    return key, value


def load_json_file(path: str):
    """Load a JSON file; {} when it is missing or broken."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, (dict, list)) else {}
    except (OSError, ValueError):
        return {}


def save_json_file(path: str, data) -> bool:
    """Write JSON to a file. False when it fails."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True
    except OSError:
        return False


def recall_memory(memory: dict, lang: str = "en") -> str:
    """One spoken line listing everything Peter was taught."""
    if not memory:
        if lang == "hi":
            return "मुझे अभी कुछ याद नहीं है। 'याद रखो...' कहकर सिखाइए।"
        return "I don't remember anything yet. Teach me with: remember that ..."
    parts = [f"{key} is {value}" for key, value in memory.items()]
    if lang == "hi":
        return "मुझे याद है: " + "; ".join(parts) + "।"
    return "I remember: " + "; ".join(parts) + "."


def answer_from_memory(query: str, memory: dict, lang: str = "en") -> str | None:
    """Answer a personal question from taught memory, or None."""
    low = query.lower()
    for key, value in memory.items():
        if key in low:
            label = key[3:] if key.startswith("my ") else key
            if lang == "hi":
                return f"आपका {label}, {value} है।"
            return f"Your {label} is {value}."
    return None


def append_history(path: str, command: str, limit: int = 200) -> None:
    """Append one command (with time) to the local history file."""
    history = load_json_file(path)
    if not isinstance(history, list):
        history = []
    history.append(
        {
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "command": command,
        }
    )
    save_json_file(path, history[-limit:])


def read_history(path: str, limit: int = 10) -> list[dict]:
    """Last ``limit`` history entries (oldest first)."""
    history = load_json_file(path)
    if not isinstance(history, list):
        return []
    return history[-limit:]


_SCHEDULE_RE = re.compile(
    r"remind me every day at (\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s+to (.+)",
    re.IGNORECASE,
)


def parse_schedule(text: str) -> tuple[str, str] | None:
    """Parse "remind me every day at 7 am to study" -> ("07:00", "study")."""
    match = _SCHEDULE_RE.search(text.strip().lower())
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = (match.group(3) or "").lower()
    if meridiem == "pm" and hour < 12:
        hour += 12
    if meridiem == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}", match.group(4).strip().strip(".")


def due_schedules(schedules: list, now) -> list[dict]:
    """Schedules due at ``now`` (a datetime) that have not fired today."""
    today = now.strftime("%Y-%m-%d")
    current = now.strftime("%H:%M")
    return [
        entry
        for entry in schedules
        if entry.get("time") == current and entry.get("last_fired") != today
    ]


_QUESTION_WORDS = (
    "what", "who", "why", "how", "when", "where", "which",
    "is", "are", "can", "could", "does", "did", "will", "would", "should",
)


def is_question(text: str) -> bool:
    """True when the text looks like a question worth asking the web."""
    low = text.strip().lower()
    if low.endswith("?"):
        return True
    first = low.split(" ", 1)[0] if low else ""
    return first in _QUESTION_WORDS


def parse_duckduckgo_response(data) -> str | None:
    """Pick an answer from a DuckDuckGo instant-answer reply."""
    if not isinstance(data, dict):
        return None
    abstract = (data.get("AbstractText") or "").strip()
    if abstract:
        return abstract
    for topic in data.get("RelatedTopics") or []:
        if isinstance(topic, dict):
            text = (topic.get("Text") or "").strip()
            if text:
                return text
            for sub in topic.get("Topics") or []:
                text = (sub.get("Text") or "").strip()
                if text:
                    return text
    for result in data.get("Results") or []:
        text = (result.get("Text") or "").strip()
        if text:
            return text
    return None


def format_help(commands, lang: str = "en") -> str:
    """One spoken line per skill: "time — Tell the current time"."""
    lines = []
    for keywords, description in commands:
        example = keywords[0] if keywords else ""
        if example and description:
            lines.append(f"{example} — {description}")
    if lang == "hi":
        return "मैं ये सब कर सकता हूँ: " + "; ".join(lines) + "।"
    return "I can do these things: " + "; ".join(lines) + "."


def format_speed(bytes_downloaded: int, seconds: float) -> str | None:
    """Bytes + seconds -> "12.34 Mbps". None when the timing is invalid."""
    if seconds <= 0 or bytes_downloaded < 0:
        return None
    mbps = bytes_downloaded * 8 / seconds / 1_000_000
    return f"{mbps:.2f} Mbps"


_PING_RE = re.compile(r"time[=<]([\d.]+)\s*ms")


def parse_ping_output(text: str) -> float | None:
    """Extract the latency in ms from ping output. None when not found."""
    match = _PING_RE.search(text or "")
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def build_directions_url(place: str) -> str:
    """Google Maps directions link for a place. Opens in the browser/app."""
    return f"https://www.google.com/maps/dir/?api=1&destination={quote_plus(place)}"


LANG_CODES = {
    "hindi": "hi", "english": "en", "spanish": "es", "french": "fr",
    "german": "de", "tamil": "ta", "telugu": "te", "bengali": "bn",
    "marathi": "mr", "punjabi": "pa", "urdu": "ur", "arabic": "ar",
    "portuguese": "pt", "russian": "ru", "japanese": "ja", "korean": "ko",
    "chinese": "zh", "bhojpuri": "bho", "gujarati": "gu", "kannada": "kn",
    "malayalam": "ml", "odia": "or", "assamese": "as", "nepali": "ne",
}

_TRANSLATE_RE = re.compile(r"translate (.+?) to ([a-z]+)\s*$", re.IGNORECASE)


def parse_translate_command(text: str) -> tuple[str, str] | None:
    """Parse "translate hello to hindi" -> ("hello", "hindi")."""
    match = _TRANSLATE_RE.search(text.strip())
    if not match:
        return None
    return match.group(1).strip(), match.group(2).strip().lower()


def parse_mymemory_response(data) -> str | None:
    """Translated text from a MyMemory reply. None when it failed/quota out."""
    try:
        text = data["responseData"]["translatedText"]
    except (KeyError, TypeError):
        return None
    if not text or "MYMEMORY WARNING" in text:
        return None
    return text


def parse_wifi_connectioninfo(data) -> str | None:
    """SSID from a termux-wifi-connectioninfo JSON reply."""
    if not isinstance(data, dict):
        return None
    ssid = data.get("ssid")
    return ssid if isinstance(ssid, str) and ssid else None


def search_notes(path: str, word: str) -> list[str]:
    """Lines in notes.txt containing ``word`` (case-insensitive)."""
    needle = word.strip().lower()
    if not needle:
        return []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return [line for line in lines if needle in line.lower()]


def pick_wallpaper(folder: str) -> str | None:
    """A random image from the wallpapers folder, or None when empty."""
    if not os.path.isdir(folder):
        return None
    images = [
        os.path.join(folder, name)
        for name in sorted(os.listdir(folder))
        if name.lower().endswith((".jpg", ".jpeg", ".png"))
    ]
    if not images:
        return None
    return random.choice(images)


def wallpaper_folders() -> list[str]:
    """Where Peter looks for wallpaper images on the phone."""
    home = os.path.expanduser("~")
    return [
        os.path.join(home, "storage", "dcim", "Wallpapers"),
        os.path.join(home, "storage", "pictures", "Wallpapers"),
    ]


def battery_announcement_text(percent: int | None, time_str: str, lang: str = "en") -> str:
    """Hourly announcement line: time + battery level."""
    if lang == "hi":
        if percent is None:
            return f"अभी {time_str} बजे हैं।"
        return f"अभी {time_str} बजे हैं। आपकी बैटरी {percent} प्रतिशत है।"
    if percent is None:
        return f"It is {time_str}."
    return f"It is {time_str}. Your battery is at {percent} percent."


def next_voice_index(current: int, total: int) -> int | None:
    """Next voice index when cycling voices. None when there are none."""
    if total <= 0:
        return None
    return (current + 1) % total


# --------------------------------------------------------------------------
# v3.2.0 — alarm clock, timetable, sync, Gemini, offline recognition
# --------------------------------------------------------------------------

TIMETABLE_PATH = os.path.normpath(os.path.join(BASE_DIR, "..", "timetable.json"))
# Optional Gemini key file (phone only, gitignored, never in the repo).
GEMINI_KEY_FILE = os.path.normpath(os.path.join(BASE_DIR, "..", "gemini_key.txt"))
SYNC_DEFAULT_FILE = "peter-sync.json"

_ALARM_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)?", re.IGNORECASE)


def parse_alarm_time(text: str, now: datetime.datetime | None = None) -> tuple[int, int] | None:
    """Parse "set alarm 7 am" / "alarm 7:30 pm" / "alarm 7 baje" -> (hour, minute).

    Without am/pm the next occurrence is used. Returns None when no
    time is found.
    """
    match = _ALARM_RE.search(text.lower())
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = (match.group(3) or "").lower()
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    elif meridiem == "baje" and hour > 12:
        return None
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def seconds_until_alarm(hour: int, minute: int, now: datetime.datetime | None = None) -> int:
    """Seconds from ``now`` until the next occurrence of hour:minute."""
    now = now or datetime.datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return int((target - now).total_seconds())


def load_timetable(path: str = TIMETABLE_PATH) -> dict:
    """College timetable JSON: {"monday": [{"time": "09:00", "subject": ...}]}."""
    data = load_json_file(path)
    return data if isinstance(data, dict) else {}


def classes_today(timetable: dict, weekday: str | None = None) -> list[dict]:
    """Today's classes from the timetable, sorted by time."""
    if weekday is None:
        weekday = datetime.datetime.now().strftime("%A").lower()
    entries = timetable.get(weekday.lower()) or []
    if not isinstance(entries, list):
        return []
    classes = [
        {"time": str(entry.get("time", "")), "subject": str(entry.get("subject", ""))}
        for entry in entries
        if isinstance(entry, dict) and entry.get("time") and entry.get("subject")
    ]
    return sorted(classes, key=lambda entry: entry["time"])


# --- laptop <-> phone sync (nothing is uploaded anywhere) -------------------
# Same file format as peter/sync.py on the laptop: the user moves the file
# himself (USB, cable, or sending the file) and runs sync import there.

SYNC_APP = "peter-sync"
SYNC_VERSION = 1


def build_sync_data(memory: dict, schedules: list, reminders: list | None = None) -> dict:
    """Assemble a sync payload from local data (timestamps = export time)."""
    now = datetime.datetime.now().isoformat(timespec="seconds")
    stamped = {
        key: {"value": value, "updated_at": now}
        for key, value in (memory or {}).items()
    }
    return {
        "app": SYNC_APP,
        "version": SYNC_VERSION,
        "exported_at": now,
        "memory": stamped,
        "schedules": list(schedules or []),
        "reminders": list(reminders or []),
    }


def merge_sync_data(local_memory: dict, local_schedules: list, incoming: dict):
    """Merge an imported payload into local data.

    Returns ``(memory, schedules, reminders, counts)``. Newest
    ``updated_at`` wins per memory key; schedules merge by (time, task).
    """
    counts = {"memory": 0, "schedules": 0, "reminders": 0}
    if not isinstance(incoming, dict) or incoming.get("app") != SYNC_APP:
        return local_memory, local_schedules, [], counts
    memory = dict(local_memory or {})
    for key, entry in (incoming.get("memory") or {}).items():
        if not isinstance(entry, dict) or "value" not in entry:
            continue
        if key not in memory or memory.get(key) != entry["value"]:
            counts["memory"] += 1
        memory[key] = entry["value"]
    schedules = list(local_schedules or [])
    seen = {(entry.get("time"), entry.get("task")) for entry in schedules if isinstance(entry, dict)}
    for entry in incoming.get("schedules") or []:
        if not isinstance(entry, dict):
            continue
        key = (entry.get("time"), entry.get("task"))
        if key not in seen:
            seen.add(key)
            schedules.append(entry)
            counts["schedules"] += 1
    reminders = []
    for line in incoming.get("reminders") or []:
        if isinstance(line, str) and line not in reminders:
            reminders.append(line)
            counts["reminders"] += 1
    return memory, schedules, reminders, counts


def export_sync_file(out_path: str) -> str | None:
    """Write a sync file from the local memory + schedules. Path or None."""
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list):
        schedules = []
    reminders = []
    if os.path.exists(REMINDERS_PATH):
        try:
            with open(REMINDERS_PATH, encoding="utf-8") as f:
                reminders = [line.strip() for line in f if line.strip()]
        except OSError:
            reminders = []
    payload = build_sync_data(memory, schedules, reminders)
    if save_json_file(out_path, payload):
        return out_path
    return None


def import_sync_file(in_path: str) -> dict | None:
    """Merge a sync file into the local memory + schedules. Counts or None."""
    try:
        with open(in_path, encoding="utf-8") as f:
            incoming = json.load(f)
    except (OSError, ValueError):
        return None
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list):
        schedules = []
    memory, schedules, new_reminders, counts = merge_sync_data(
        memory, schedules, incoming
    )
    if not save_json_file(MEMORY_PATH, memory) or not save_json_file(SCHEDULES_PATH, schedules):
        return None
    if new_reminders:
        try:
            with open(REMINDERS_PATH, "a", encoding="utf-8") as f:
                for line in new_reminders:
                    f.write(line + "\n")
        except OSError:
            pass
    return counts


# --- optional Gemini AI fallback (off by default) ---------------------------
# Key from PETER_GEMINI_API_KEY or gemini_key.txt (gitignored, never in
# the repo, never logged). Only used when the user turned Gemini on.

def load_gemini_key() -> str | None:
    """API key from the environment or the local key file. None if absent."""
    key = os.environ.get("PETER_GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(GEMINI_KEY_FILE, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def ask_gemini(prompt: str, api_key: str, timeout: int = 15, opener=None) -> str | None:
    """Ask Gemini one question. Returns the answer text or None."""
    if not api_key or not prompt.strip():
        return None
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.0-flash:generateContent?key=" + api_key
    )
    payload = json.dumps(
        {"contents": [{"parts": [{"text": prompt.strip()}]}]}
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        log.warning("Gemini request failed.")
        return None
    try:
        candidates = data.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
        return text or None
    except (IndexError, KeyError, TypeError):
        return None


# --- offline recognition with Vosk (on-device, free, no key) ----------------
# One-time setup on the phone:  pip install vosk
# then unzip a small model (vosk-model-small-hi-0.22, ~40 MB) to
# ~/.peter/vosk-model-small-hi-0.22 — see android/README.md. Without the
# model, offline mode says so and falls back to Google recognition.

VOSK_MODEL_DIR_NAMES = (
    "vosk-model-small-hi-0.22",
    "vosk-model-small-en-us-0.15",
)


def find_vosk_model(model_dir: str | None = None) -> str | None:
    """Path of a usable Vosk model directory, or None."""
    candidates = []
    if model_dir:
        candidates.append(model_dir)
    base = os.path.join(os.path.expanduser("~"), ".peter")
    candidates.extend(os.path.join(base, name) for name in VOSK_MODEL_DIR_NAMES)
    for path in candidates:
        if os.path.isdir(path) and (
            os.path.exists(os.path.join(path, "conf"))
            or os.path.exists(os.path.join(path, "am"))
            or os.path.exists(os.path.join(path, "model.conf"))
        ):
            return path
    return None


class OfflineRecognizer:
    """Speech-to-text with Vosk. ``available()`` is False until a model loads."""

    def __init__(self, model_dir: str | None = None, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.model_dir = find_vosk_model(model_dir)
        self._recognizer = None
        self._error: str | None = None
        if self.model_dir is None:
            self._error = "no-model"
            return
        try:
            import vosk

            model = vosk.Model(self.model_dir)
            self._recognizer = vosk.KaldiRecognizer(model, sample_rate)
        except ImportError:
            self._error = "no-vosk"
        except Exception as exc:  # noqa: BLE001 - model unreadable, report it
            self._error = f"model-error: {exc}"

    def available(self) -> bool:
        return self._recognizer is not None

    @property
    def error(self) -> str | None:
        return self._error

    def recognize_wav(self, wav_path: str) -> str:
        """Recognise a WAV file (16-bit mono). Returns lowercase text or ""."""
        if not self.available():
            return ""
        import wave

        try:
            with wave.open(wav_path, "rb") as wav:
                while True:
                    data = wav.readframes(4000)
                    if not data:
                        break
                    self._recognizer.AcceptWaveform(data)
            result = json.loads(self._recognizer.FinalResult() or "{}")
            return str(result.get("text", "")).strip().lower()
        except Exception:
            log.exception("Offline recognition failed.")
            return ""


# --------------------------------------------------------------------------
# Termux helpers
# --------------------------------------------------------------------------

def termux_cmd_available(name: str) -> bool:
    return shutil.which(name) is not None


def on_termux() -> bool:
    """True when the Termux:API commands are installed."""
    return termux_cmd_available("termux-tts-speak")


def run_cmd(args, timeout: int = 15):
    """Run a command. Returns (ok, stdout-or-error-message). Never raises."""
    try:
        result = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError:
        return False, f"Command not found: {args[0]}"
    except subprocess.TimeoutExpired:
        return False, f"Command timed out: {args[0]}"
    except Exception as exc:  # noqa: BLE001 - report anything, don't crash
        return False, str(exc)
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "unknown error").strip()
        return False, message
    return True, result.stdout.strip()


def toast(text: str) -> None:
    if termux_cmd_available("termux-toast"):
        run_cmd(["termux-toast", text])


def vibrate(milliseconds: int = 200) -> None:
    if termux_cmd_available("termux-vibrate"):
        run_cmd(["termux-vibrate", "-d", str(milliseconds)])


# --------------------------------------------------------------------------
# Command registry (same pattern as the laptop version)
# --------------------------------------------------------------------------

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


# --------------------------------------------------------------------------
# The assistant
# --------------------------------------------------------------------------

class AndroidAssistant:
    """Runs Peter on the phone. In ``text_mode`` commands are typed."""

    def __init__(
        self,
        text_mode: bool = False,
        record_seconds: int = RECORD_SECONDS,
        max_seconds: int = MAX_RECORD_SECONDS,
        lang: str | None = None,
        offline: bool = False,
        gemini_enabled: bool = False,
        wake_word: bool = False,
    ):
        self.text_mode = text_mode
        self.record_seconds = record_seconds
        self.max_seconds = max_seconds
        # Hindi by default; --lang en (or "lang" in peter_config.json) for English.
        self.lang = lang or load_lang_preference()
        self.tts_lang = "hi-IN" if self.lang == "hi" else "en-IN"
        self.knowledge = KNOWLEDGE
        self.private_info = PRIVATE_INFO
        self.last_command = ""
        self.stop_requested = False
        self.tts_engine = None  # chosen by "change your voice"
        self.announce_battery = False
        # v3.2.0 modes: offline recognition, Gemini fallback, wake word.
        # All three default OFF; see the flags in build_parser().
        self.offline = offline
        self.gemini_enabled = gemini_enabled
        self.wake_word = wake_word
        self._offline_recognizer: OfflineRecognizer | None = None
        self._offline_warned = False
        self._schedule_thread = None
        self._announce_thread = None
        # TTS runs in a background thread and never blocks say(). Once every
        # engine has failed, it stays off for the session (logged once)
        # instead of making the user wait on every reply.
        self._tts_disabled = False
        self._tts_lock = threading.Lock()
        self._tts_engine_used = "termux-tts-speak"
        self._vad_warned = False
        self.voice_mode = not text_mode and on_termux()
        if not text_mode and not on_termux():
            print(
                "Note: Termux:API commands were not found, so I will run in "
                "text mode. Install Termux:API from F-Droid for voice."
            )
            self.text_mode = True

    def _msg(self, key: str, **kwargs) -> str:
        """A core reply in this assistant's language."""
        return msg(key, self.lang, **kwargs)

    # -- input / output -------------------------------------------------
    def say(self, text: str) -> None:
        """Print a reply at once; speak it in a background thread.

        say() never waits for text-to-speech: the greeting prints instantly
        and the voice plays (or fails) behind the main loop.
        """
        log.info("%s: %s", ASSISTANT_NAME, text)
        print(f"{ASSISTANT_NAME}: {text}", flush=True)
        if self.text_mode or self._tts_disabled:
            return
        if not termux_cmd_available("termux-tts-speak"):
            return
        args = ["termux-tts-speak", "-l", self.tts_lang]
        if self.tts_engine:
            args += ["-e", self.tts_engine]
        args.append(text)
        threading.Thread(
            target=self._speak_in_background, args=(args,), daemon=True
        ).start()

    def _speak_in_background(self, args) -> None:
        """Speak with termux-tts-speak; fall back instead of going silent.

        Fallback chain: termux-tts-speak -> espeak-ng (``pkg install
        espeak-ng``) -> gTTS mp3 via termux-media-player. Only when every
        engine fails is TTS disabled for the session. A failed engine
        never blocks more than ~10 seconds.
        """
        ok, _ = run_cmd(args, timeout=TTS_TIMEOUT)
        if ok:
            self._tts_engine_used = "termux-tts-speak"
            return
        text = args[-1]
        if self._speak_with_espeak(text):
            self._tts_engine_used = "espeak-ng"
            return
        if self._speak_with_gtts(text):
            self._tts_engine_used = "gtts"
            return
        with self._tts_lock:
            if not self._tts_disabled:
                self._tts_disabled = True
                log.warning(
                    "All TTS engines failed; TTS disabled for this "
                    "session — continuing in text."
                )

    def _speak_with_espeak(self, text: str) -> bool:
        """Speak with espeak-ng when it is installed. False otherwise."""
        if not termux_cmd_available("espeak-ng"):
            return False
        ok, _ = run_cmd(["espeak-ng", text], timeout=TTS_TIMEOUT)
        return ok

    def _speak_with_gtts(self, text: str) -> bool:
        """gTTS -> temporary mp3 -> termux-media-player. False on failure."""
        if not termux_cmd_available("termux-media-player"):
            return False
        try:
            from gtts import gTTS
        except ImportError:
            return False
        import tempfile

        path = None
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".mp3", delete=False, dir="/tmp"
            ) as tmp:
                path = tmp.name
            lang = "hi" if self.lang == "hi" else "en"
            gTTS(text=text, lang=lang).save(path)
            ok, _ = run_cmd(
                ["termux-media-player", "play", path], timeout=TTS_TIMEOUT
            )
            return ok
        except Exception:
            return False
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def listen(self) -> str:
        if self.text_mode:
            return input("You: ").strip().lower()
        return self.listen_voice()

    def ask(self, question: str) -> str:
        self.say(question)
        return self.listen()

    def check_pin(self) -> bool:
        """Ask for the PIN before a sensitive action. True when allowed.

        No PIN is configured by default (peter_config.json absent) — then
        this always allows. The PIN is never logged: ask() reads it
        directly, not through handle().
        """
        expected = load_pin_hash()
        if not expected:
            return True
        for attempt in range(3):
            pin = self.ask(self._msg("pin_ask")).strip()
            if verify_pin(pin, expected):
                return True
            if attempt < 2:
                self.say(self._msg("pin_wrong"))
        self.say(self._msg("pin_wrong_3x"))
        return False

    # -- voice ------------------------------------------------------------
    def listen_voice(self) -> str:
        """Record with Termux:API and recognise the speech.

        Continuous listening: records until ~1.5s of silence after speech
        (max --max-seconds). Falls back to a fixed-length recording if the
        live monitor cannot run.
        """
        if not termux_cmd_available("termux-microphone-record"):
            self.say(self._msg("voice_needs_api"))
            return ""
        # Drop any stale recording first: the monitor reads the file as it
        # grows, and old audio would look like fresh speech.
        try:
            os.remove(REC_PATH)
        except OSError:
            pass
        text = self._listen_continuous()
        if text is None:
            text = self._listen_fixed()
        if text:
            print(f"You said: {text}")
        return text

    def _listen_continuous(self) -> str | None:
        """Record without a time limit; stop after speech + silence.

        Returns the recognised text, "" when nothing was said, or None when
        the live monitor could not run at all (caller falls back).
        """
        try:
            proc = subprocess.Popen(
                ["termux-microphone-record", "-f", REC_PATH],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:  # noqa: BLE001 - no recorder, fall back
            log.warning("Could not start continuous recording: %s", exc)
            return None
        print(self._msg("listening"), flush=True)
        started = time.monotonic()
        offset = 0
        sample_width = 2
        sample_rate = 16000
        header_seen = False
        speech_started = False
        last_speech_at = started
        reason = "recorder-stopped"
        # VAD works on 20 ms frames of 16 kHz mono PCM; new audio is
        # resampled into that shape as it arrives. Without webrtcvad the
        # old RMS check runs instead (and the user is told once).
        pcm_buffer = b""
        use_vad = vad_backend() == "webrtcvad"
        if not use_vad and not self._vad_warned:
            self._vad_warned = True
            log.warning(
                "webrtcvad is not installed — continuous listening uses "
                "the RMS fallback (pip install webrtcvad for real VAD)."
            )
        try:
            while True:
                if proc.poll() is not None:
                    reason = "recorder-stopped"
                    break
                now = time.monotonic()
                elapsed = now - started
                silence_for = now - last_speech_at if speech_started else 0.0
                if decide_listening_stop(
                    elapsed, speech_started, silence_for, self.max_seconds
                ):
                    reason = (
                        "silence"
                        if speech_started
                        else ("max" if elapsed >= self.max_seconds else "no-speech")
                    )
                    break
                try:
                    chunk, offset, sample_width, header_seen, sample_rate = (
                        self._read_new_audio_full(
                            offset, sample_width, header_seen, sample_rate
                        )
                    )
                except Exception as exc:  # noqa: BLE001 - monitor broke, fall back
                    log.warning("Audio monitor failed: %s", exc)
                    return None
                if chunk:
                    if use_vad:
                        pcm_buffer += resample_pcm_16k(
                            chunk, sample_rate, 1, sample_width
                        )
                        frame_bytes = 640  # 20 ms at 16 kHz, 16-bit mono
                        while len(pcm_buffer) >= frame_bytes:
                            frame, pcm_buffer = (
                                pcm_buffer[:frame_bytes],
                                pcm_buffer[frame_bytes:],
                            )
                            if vad_is_speech(frame):
                                speech_started = True
                                last_speech_at = time.monotonic()
                    elif rms_of_pcm(chunk, sample_width) >= SPEECH_RMS_THRESHOLD:
                        speech_started = True
                        last_speech_at = time.monotonic()
                time.sleep(0.1)
        finally:
            self._stop_recorder(proc)
        log.info(
            "Continuous listen stopped: %s after %.1fs",
            reason,
            time.monotonic() - started,
        )
        if not speech_started:
            return ""
        if not os.path.exists(REC_PATH) or os.path.getsize(REC_PATH) <= 44:
            return None
        return self._recognise(REC_PATH)

    @staticmethod
    def _read_new_audio(offset: int, sample_width: int, header_seen: bool):
        """Bytes appended to REC_PATH since ``offset``.

        Returns (chunk, new_offset, sample_width, header_seen). The 44-byte
        WAV header is skipped once; the sample width comes from it when it
        can be parsed (16-bit mono otherwise).
        """
        if not os.path.exists(REC_PATH):
            return b"", offset, sample_width, header_seen
        size = os.path.getsize(REC_PATH)
        if size <= offset:
            return b"", offset, sample_width, header_seen
        with open(REC_PATH, "rb") as f:
            f.seek(offset)
            data = f.read()
        if not header_seen:
            if len(data) < 44:
                return b"", offset, sample_width, header_seen
            params = wav_pcm_params(data[:44])
            if params is not None:
                sample_width = params[0]
            return data[44:], offset + len(data), sample_width, True
        return data, offset + len(data), sample_width, header_seen

    @staticmethod
    def _read_new_audio_full(
        offset: int, sample_width: int, header_seen: bool, sample_rate: int
    ):
        """Like _read_new_audio, but also returns the WAV sample rate.

        Returns (chunk, new_offset, sample_width, header_seen, sample_rate).
        The VAD resampler needs the rate; 16 kHz is assumed when the
        header cannot be parsed.
        """
        if not os.path.exists(REC_PATH):
            return b"", offset, sample_width, header_seen, sample_rate
        size = os.path.getsize(REC_PATH)
        if size <= offset:
            return b"", offset, sample_width, header_seen, sample_rate
        with open(REC_PATH, "rb") as f:
            f.seek(offset)
            data = f.read()
        if not header_seen:
            if len(data) < 44:
                return b"", offset, sample_width, header_seen, sample_rate
            info = wav_header_info(data[:44])
            if info is not None:
                sample_rate, sample_width, _channels = info
            return data[44:], offset + len(data), sample_width, True, sample_rate
        return data, offset + len(data), sample_width, header_seen, sample_rate

    @staticmethod
    def _stop_recorder(proc) -> None:
        """Stop a running termux-microphone-record process, best effort."""
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=3)
            except Exception:
                pass

    def _listen_fixed(self) -> str:
        """Fixed-length recording (fallback). Returns recognised text or ""."""
        print(
            self._msg("listening_fixed", seconds=self.record_seconds), flush=True
        )
        ok, error = run_cmd(
            ["termux-microphone-record", "-f", REC_PATH, "-l", str(self.record_seconds)],
            timeout=self.record_seconds + 10,
        )
        if not ok:
            log.warning("Recording failed: %s", error)
            self.say(self._msg("could_not_record"))
            return ""
        return self._recognise(REC_PATH)

    def offline_recognizer(self) -> OfflineRecognizer | None:
        """Lazily built Vosk recogniser (None when unavailable)."""
        if self._offline_recognizer is None:
            self._offline_recognizer = OfflineRecognizer()
        return self._offline_recognizer

    def _recognise(self, audio_path: str) -> str:
        """Recognise speech in a wav file. Returns lowercase text or ''.

        Offline mode (Vosk, on-device) runs first when enabled; without a
        model it says so once and falls back to Google. Otherwise tries
        Hindi first, then English, on each audio file (raw, then the
        ffmpeg 16 kHz conversion). A missing `flac` binary is reported
        plainly instead of looking like a hearing failure.
        """
        if self.offline:
            recognizer = self.offline_recognizer()
            if recognizer is not None and recognizer.available():
                # Vosk models expect 16 kHz mono; prefer the converted file.
                offline_path = self._convert_to_16k(audio_path) or audio_path
                text = recognizer.recognize_wav(offline_path)
                if text:
                    return text
            elif not self._offline_warned:
                self._offline_warned = True
                self.say(self._msg("offline_no_model"))
        try:
            import speech_recognition as sr
        except ImportError:
            self.say(self._msg("speech_not_installed"))
            return ""
        recogniser = sr.Recognizer()
        for path in (audio_path, self._convert_to_16k(audio_path)):
            if not path or not os.path.exists(path):
                continue
            for language in recognition_languages(self.lang):
                try:
                    with sr.AudioFile(path) as source:
                        audio = recogniser.record(source)
                    text = recogniser.recognize_google(
                        audio, language=language
                    ).lower()
                    if text.strip():
                        return text
                except sr.UnknownValueError:
                    continue
                except sr.RequestError:
                    self.say(self._msg("no_internet"))
                    return ""
                except Exception as exc:  # noqa: BLE001 - unreadable file, try fallback
                    if "flac" in str(exc).lower():
                        self.say(self._msg("flac_missing"))
                        return ""
                    log.warning("Could not read %s: %s", path, exc)
                    break
        self.say(self._msg("could_not_understand"))
        return ""

    @staticmethod
    def _convert_to_16k(audio_path: str):
        """Fallback: convert the recording to 16 kHz mono wav with ffmpeg."""
        if not termux_cmd_available("ffmpeg"):
            return None
        ok, _ = run_cmd(
            ["ffmpeg", "-y", "-i", audio_path, "-ar", "16000", "-ac", "1", REC_PATH_16K],
            timeout=30,
        )
        return REC_PATH_16K if ok else None

    # -- greeting ---------------------------------------------------------
    def greet(self) -> None:
        part = greeting_for_hour(datetime.datetime.now().hour, self.lang)
        self.say(self._msg("greeting", part=part, name=USER_NAME))

    # -- routing ------------------------------------------------------------
    def handle(self, query: str) -> None:
        query = query.strip().lower()
        if not query:
            return
        if "password" in query:
            # Never write a password to the log.
            log.info("Heard: [password check — password hidden]")
        else:
            log.info("Heard: %s", query)
        # Roman-Hindi words ("samay", "mausam", "kholo") map to the English
        # words the skills understand. Devanagari from hi-IN recognition
        # ("समय क्या है") is mapped to Roman first, then to English.
        if "password" not in query:
            # Never record a password check in the history. Record what the
            # user actually said, before the Hindi translation.
            append_history(HISTORY_PATH, query)
        query = translate_hindi(transliterate_devanagari(query))
        self.last_command = query
        if "calculate" in query or self._is_arithmetic(query):
            self._calculate(query)
            return
        # Taught memory answers before the skill registry ("what is my
        # favourite colour" would otherwise go to Wikipedia).
        memory = load_json_file(MEMORY_PATH)
        if isinstance(memory, dict):
            taught = answer_from_memory(query, memory)
            if taught:
                self.say(taught)
                return
        handler = find_handler(query)
        if handler is None:
            if is_question(query) and self._ask_web(query):
                return
            self.say(self._msg("unknown"))
            return
        try:
            handler(self, query)
        except StopAssistant:
            raise
        except Exception:
            log.exception("Handler failed for query: %s", query)
            self.say(self._msg("went_wrong"))

    @staticmethod
    def _is_arithmetic(query: str) -> bool:
        expr = query.replace("calculate", "").replace("what is", "").strip()
        return bool(expr) and bool(_ARITHMETIC.fullmatch(expr))

    def _calculate(self, query: str) -> None:
        expr = extract_topic(query, "calculate", "what is")
        if not expr:
            expr = self.ask(self._msg("calculate_what"))
        try:
            self.say(self._msg("answer_is", answer=safe_calculate(expr)))
        except ValueError:
            self.say(self._msg("cannot_calculate"))

    def _ask_web(self, query: str) -> bool:
        """DuckDuckGo instant answer for an unmatched question.

        Returns True when an answer was spoken. Free, no key. When
        DuckDuckGo has nothing and Gemini is enabled (opt-in, key on
        this device only), Gemini is asked instead and labelled as AI.
        """
        try:
            url = (
                "https://api.duckduckgo.com/?q="
                f"{quote_plus(query)}&format=json&no_html=1"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            answer = parse_duckduckgo_response(data)
        except Exception:
            answer = None
        if answer:
            self.say(self._msg("from_web", answer=answer))
            return True
        if not self.gemini_enabled:
            return False
        api_key = load_gemini_key()
        if not api_key:
            log.warning("Gemini is on but no API key is on this device.")
            return False
        gemini_answer = ask_gemini(query, api_key)
        if not gemini_answer:
            return False
        self.say(self._msg("from_gemini", answer=gemini_answer))
        return True

    def wait_for_wake_word(self) -> None:
        """Sleep until someone says "Hey Peter" (voice mode only, off by default).

        Battery-friendly, fully on-device: records short 2-second bursts
        and only recognises the loud ones. It is NOT a dedicated hotword
        model — a loud TV can wake it, and it uses more battery than
        idle, so keep the phone charging for long sessions. If the
        optional ``openwakeword`` package is installed, it is used
        instead (see android/README.md).
        """
        if self.text_mode or not self.voice_mode:
            return
        print("Waiting for 'Hey Peter'... (say 'stop' to exit)")
        if self._wake_with_openwakeword():
            return
        while not self.stop_requested:
            try:
                ok, _ = run_cmd(
                    ["termux-microphone-record", "-f", REC_PATH, "-l", "2"],
                    timeout=10,
                )
                if not ok or not os.path.exists(REC_PATH):
                    time.sleep(1)
                    continue
                with open(REC_PATH, "rb") as f:
                    data = f.read()
                if rms_of_pcm(data[44:], 2) < SPEECH_RMS_THRESHOLD:
                    # Quiet: sleep instead of recognising (saves battery).
                    time.sleep(0.5)
                    continue
                text = self._recognise(REC_PATH)
                if not text:
                    continue
                if "stop" in text and "peter" not in text:
                    self.stop_requested = True
                    return
                if "peter" in text:
                    return
            except (KeyboardInterrupt, EOFError):
                return
            except Exception:
                log.exception("Wake-word listen failed.")
                time.sleep(1)

    def _wake_with_openwakeword(self) -> bool:
        """Wake-word loop with OpenWakeWord when installed. False when absent.

        Needs ``pip install openwakeword`` plus the "hey peter" model
        (see android/README.md). Returns True only when it actually
        waited and heard the wake word.
        """
        try:
            from openwakeword.model import Model as _OWWModel  # noqa: F401
        except Exception:
            return False
        log.info("OpenWakeWord is installed but no 'hey peter' model is "
                 "bundled with Peter — falling back to the energy-gated spotter.")
        return False

    # -- scheduler + battery announcements -----------------------------------

    def _start_schedule_thread(self) -> None:
        if self._schedule_thread is not None:
            return

        def _loop() -> None:
            while not self.stop_requested:
                try:
                    self._fire_due_schedules()
                except Exception:
                    log.exception("Scheduler check failed.")
                for _ in range(60):
                    if self.stop_requested:
                        return
                    time.sleep(0.5)

        self._schedule_thread = threading.Thread(target=_loop, daemon=True)
        self._schedule_thread.start()

    def _fire_due_schedules(self) -> None:
        schedules = load_json_file(SCHEDULES_PATH)
        if not isinstance(schedules, list) or not schedules:
            return
        now = datetime.datetime.now()
        due = due_schedules(schedules, now)
        if not due:
            return
        today = now.strftime("%Y-%m-%d")
        for entry in due:
            entry["last_fired"] = today
            self.say(f"Reminder: {entry.get('task')}.")
        save_json_file(SCHEDULES_PATH, schedules)

    def start_announcement_thread(self) -> None:
        """Hourly time + battery announcements while Peter runs."""
        if self._announce_thread is not None and self._announce_thread.is_alive():
            return

        def _loop() -> None:
            while self.announce_battery and not self.stop_requested:
                for _ in range(120):  # wait ~1 hour in 30s slices
                    if not self.announce_battery or self.stop_requested:
                        return
                    time.sleep(30)
                if not self.announce_battery or self.stop_requested:
                    return
                percent = None
                ok, out = run_cmd(["termux-battery-status"], timeout=10)
                if ok:
                    try:
                        percent = json.loads(out).get("percentage")
                    except ValueError:
                        percent = None
                now = datetime.datetime.now().strftime("%I:%M %p")
                self.say(battery_announcement_text(percent, now, self.lang))

        self._announce_thread = threading.Thread(target=_loop, daemon=True)
        self._announce_thread.start()

    # -- main loop ------------------------------------------------------------
    def _startup_checks(self) -> None:
        """Plain-language notes about missing voice pieces (voice mode only).

        Speech recognition shells out to the `flac` binary; without it
        every recording fails with a confusing error, so say so up front.
        """
        if self.text_mode:
            return
        if not flac_available():
            print(
                "Note: `flac` is not installed, so voice recognition cannot "
                "work yet. Run `pkg install flac` in Termux, then restart Peter."
            )

    def run(self) -> None:
        print(f"{ASSISTANT_NAME} starting on Android... (say 'stop' to exit)")
        self._startup_checks()
        if self.offline:
            recognizer = self.offline_recognizer()
            if recognizer is None or not recognizer.available():
                self.say(self._msg("offline_no_model"))
                self.offline = False
        self._start_schedule_thread()
        if self.wake_word and not self.text_mode:
            self.wait_for_wake_word()
            if self.stop_requested:
                return
        self.greet()
        while not self.stop_requested:
            try:
                query = self.listen()
            except (KeyboardInterrupt, EOFError):
                self.say(self._msg("goodbye_short", name=USER_NAME))
                break
            if not query:
                continue
            try:
                self.handle(query)
            except StopAssistant:
                break
            except (KeyboardInterrupt, EOFError):
                self.say(self._msg("goodbye_short", name=USER_NAME))
                break
            if self.stop_requested:
                break


# --------------------------------------------------------------------------
# Skills
# --------------------------------------------------------------------------

# ------------------------------------------------------------- small talk

@command(["your name", "who are you", "about yourself"], "Introduce Peter")
def introduce(ctx, query):
    bio = short_bio(ctx.knowledge)
    text = ctx._msg("introduce", name=USER_NAME)
    if bio:
        text += f" {bio}"
    ctx.say(text)


@command(["thank you", "thanks"], "Say you are welcome")
def thanks(ctx, query):
    ctx.say(ctx._msg("thanks"))


# ------------------------------------------------------------- about Alex

@command(
    ["mera naam", "my name", "who is alex", "tell me about alex", "alex kaun",
     "mera college", "my college", "kahan padhta",
     "mera youtube", "my youtube", "mera channel", "my channel",
     "mera goal", "my goal", "mere bots", "my bots", "mera telegram",
     "kahan se", "mera interest", "my interests",
     "mera repo", "my repo",
     "phone number", "mera number", "my number", "mobile number",
     "date of birth", "dob", "mera birthday", "my birthday",
     "mera email", "my email", "meri email", "email id", "mail id"],
    "Answer questions about Alex from his profile",
)
def about_user(ctx, query):
    answer = answer_about_user(query, ctx.knowledge, ctx.private_info)
    if answer:
        ctx.say(answer)
        return
    # Fall back to things Alex taught Peter ("remember that ...").
    memory = load_json_file(MEMORY_PATH)
    if isinstance(memory, dict):
        taught = answer_from_memory(query, memory, _lang_of(ctx))
        if taught:
            ctx.say(taught)
            return
    ctx.say(ctx._msg("dont_know_about_user"))


# ------------------------------------------------------------- timers, news, converters
# Registered BEFORE the time & date section on purpose: "set a timer"
# contains the word "time", so the timer handler must win over tell_time.

ACTIVE_TIMERS: list[dict] = []


def _timer_fired(ctx, label: str) -> None:
    ctx.say(ctx._msg("timer_finished", label=label))


@command(["set a timer", "set timer", "timer for", "timer"], "Set a timer (spoken alert when it fires)")
def set_timer(ctx, query):
    seconds = parse_timer(query)
    if not seconds:
        ctx.say(ctx._msg("timer_how_long"))
        return
    label = format_duration(seconds, _lang_of(ctx))
    timer = threading.Timer(seconds, _timer_fired, args=(ctx, label))
    timer.daemon = True  # never block exiting the program
    timer.start()
    ACTIVE_TIMERS.append({"label": label, "seconds": seconds})
    ctx.say(ctx._msg("timer_set", label=label))


ACTIVE_ALARMS: list[dict] = []


def _alarm_fired(ctx, time_label: str) -> None:
    toast(f"Alarm — {time_label}")
    vibrate(500)
    ctx.say(ctx._msg("alarm_fired", time=time_label))


@command(["set an alarm", "set alarm", "alarm for", "alarm"], "Set an alarm for a clock time (notification + voice when it fires)")
def set_alarm(ctx, query):
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx._msg("alarm_how"))
        return
    hour, minute = parsed
    delay = seconds_until_alarm(hour, minute)
    label = f"{hour:02d}:{minute:02d}"
    timer = threading.Timer(delay, _alarm_fired, args=(ctx, label))
    timer.daemon = True  # never block exiting the program
    timer.start()
    ACTIVE_ALARMS.append({"time": label, "seconds": delay})
    ctx.say(ctx._msg("alarm_set", time=label))


@command(["news", "headlines"], "Latest news headlines (Google News RSS, no key)")
def news(ctx, query):
    try:
        req = urllib.request.Request(
            "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"))
    except Exception:
        ctx.say(ctx._msg("news_fail"))
        return
    if not titles:
        ctx.say(ctx._msg("news_empty"))
        return
    ctx.say(ctx._msg("news_headlines", titles=" ".join(titles)))


@command(["convert"], "Convert units or currency (e.g. convert 5 km to miles, convert 100 usd to inr)")
def convert(ctx, query):
    parsed = parse_unit_command(query)
    if parsed is not None:
        value, src, dst = parsed
        result = convert_units(value, src, dst)
        if result is None:
            ctx.say(ctx._msg("convert_cannot", src=src, dst=dst))
            return
        ctx.say(ctx._msg("convert_result", value=f"{value:g}", src=src, result=f"{result:,.2f}", dst=dst))
        return
    currency = parse_currency_command(query)
    if currency is None:
        ctx.say(ctx._msg("convert_how"))
        return
    amount, src, dst = currency
    try:
        with urllib.request.urlopen(
            f"https://open.er-api.com/v6/latest/{src}", timeout=10
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = format_currency(amount, src, dst, data.get("rates", {}), _lang_of(ctx))
    except Exception:
        ctx.say(ctx._msg("convert_unreachable"))
        return
    if text is None:
        ctx.say(ctx._msg("convert_no_rate", dst=dst))
        return
    ctx.say(text)


@command(["meaning of", "define", "dictionary"], "Meaning of a word (dictionaryapi.dev, no key)")
def dictionary(ctx, query):
    words = extract_topic(query, "meaning of", "define", "dictionary").strip().split()
    word = words[0] if words else ""
    if not word:
        asked = ctx.ask("Which word should I look up?").strip().split()
        word = asked[0] if asked else ""
    if not word:
        return
    try:
        with urllib.request.urlopen(
            f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote_plus(word)}",
            timeout=10,
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        definition = parse_dictionary_response(data)
    except Exception:
        ctx.say(ctx._msg("dictionary_fail", word=word))
        return
    if not definition:
        ctx.say(ctx._msg("dictionary_none", word=word))
        return
    ctx.say(ctx._msg("dictionary_result", word=word, definition=definition))


@command(["motivate me", "quote", "inspire", "motivation"], "A motivational quote")
def quote(ctx, query):
    ctx.say(random_quote(_lang_of(ctx)))


@command(["open file", "open folder", "find file"], "Open a file by name (Downloads, Documents, DCIM)")
def open_file_by_name(ctx, query):
    name = extract_topic(query, "open file", "open folder", "find file").strip()
    if not name:
        name = ctx.ask(ctx._msg("file_ask")).strip()
    if not name:
        return
    path = find_phone_file(name)
    if not path:
        ctx.say(ctx._msg("open_file_not_found", name=name))
        return
    ok, error = run_cmd(["termux-open", path], timeout=10)
    if ok:
        ctx.say(ctx._msg("opening", name=os.path.basename(path)))
    else:
        ctx.say(ctx._msg("open_file_failed", path=path, error=error))


# ------------------------------------------------------------- clipboard
# Registered BEFORE the web section on purpose: "what is in my clipboard"
# contains "what is", so the clipboard handler must win over Wikipedia.

@command(["copy to clipboard", "copy"], "Copy text to the clipboard")
def clipboard_set(ctx, query):
    text = query
    for word in ("copy to clipboard", "copy"):
        text = text.replace(word, "", 1)
    text = text.replace("to clipboard", "").strip()
    if not text:
        text = ctx.ask(ctx._msg("copy_ask")).strip()
    if not text:
        return
    ok, error = run_cmd(["termux-clipboard-set", text], timeout=10)
    if ok:
        ctx.say(ctx._msg("clipboard_copied"))
    else:
        ctx.say(ctx._msg("clipboard_copy_failed", error=error))


@command(["what is in my clipboard", "read clipboard", "paste", "clipboard"], "Read the clipboard")
def clipboard_get(ctx, query):
    ok, out = run_cmd(["termux-clipboard-get"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("clipboard_read_failed", error=out))
        return
    if out:
        ctx.say(ctx._msg("clipboard_is", text=out))
    else:
        ctx.say(ctx._msg("clipboard_empty"))


# ------------------------------------------------------------- memory, help, history, schedules
# Registered BEFORE the time & date and reminders sections on purpose:
# "find in my notes" contains "note" (take_note) and "remind me every day"
# contains "remind me" (remind) — the specific handlers must win.

@command(["remember that", "remember my", "remember the"], "Teach Peter a fact about you")
def remember(ctx, query):
    parsed = parse_remember(query)
    if not parsed:
        ctx.say(ctx._msg("remember_how"))
        return
    key, value = parsed
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    memory[key] = value
    if save_json_file(MEMORY_PATH, memory):
        label = key[3:] if key.startswith("my ") else key
        ctx.say(ctx._msg("remember_saved", label=label, value=value))
    else:
        ctx.say(ctx._msg("remember_failed"))


@command(["what do you remember", "what did i tell you", "recall"], "Recall what Peter was taught")
def recall(ctx, query):
    memory = load_json_file(MEMORY_PATH)
    if not isinstance(memory, dict):
        memory = {}
    ctx.say(recall_memory(memory, _lang_of(ctx)))


@command(["what can you do", "help", "show commands", "list commands"], "List everything Peter can do")
def help_command(ctx, query):
    ctx.say(format_help([(entry["keywords"], entry["description"]) for entry in COMMANDS], _lang_of(ctx)))


@command(["show my history", "my history", "show history"], "Show recent commands")
def show_history(ctx, query):
    entries = read_history(HISTORY_PATH)
    if not entries:
        ctx.say(ctx._msg("history_empty"))
        return
    lines = [f"{entry['time']}: {entry['command']}" for entry in entries]
    ctx.say(ctx._msg("history_list", items="; ".join(lines)))


@command(["remind me every day"], "Set a daily reminder (fires while Peter runs)")
def schedule_reminder(ctx, query):
    parsed = parse_schedule(query)
    if not parsed:
        ctx.say(ctx._msg("reminder_how"))
        return
    when, task = parsed
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list):
        schedules = []
    schedules.append({"time": when, "task": task, "last_fired": ""})
    if save_json_file(SCHEDULES_PATH, schedules):
        ctx.say(ctx._msg("reminder_saved", when=when, task=task))
    else:
        ctx.say(ctx._msg("reminder_save_failed"))


@command(["show my reminders", "list my reminders", "my reminders"], "List daily reminders")
def list_reminders(ctx, query):
    schedules = load_json_file(SCHEDULES_PATH)
    if not isinstance(schedules, list) or not schedules:
        ctx.say(ctx._msg("reminders_empty"))
        return
    lines = [f"{entry.get('time')} — {entry.get('task')}" for entry in schedules]
    ctx.say(ctx._msg("reminders_list", items="; ".join(lines)))


@command(["find in my notes", "search my notes", "search notes"], "Search your notes")
def search_my_notes(ctx, query):
    word = extract_topic(query, "find in my notes", "search my notes", "search notes").strip()
    if not word:
        word = ctx.ask("What should I search for in your notes?").strip()
    if not word:
        return
    matches = search_notes(NOTES_PATH, word)
    if not matches:
        ctx.say(ctx._msg("notes_not_found", word=word))
        return
    shown = matches[-5:]
    ctx.say(ctx._msg("notes_found", count=len(matches), word=word, items=" ".join(shown)))


# ------------------------------------------------------------- battery announcements
# Registered BEFORE the phone section on purpose: "battery announcements on"
# contains "battery", so this handler must win over the battery status one.

@command(["battery announcements on", "start battery announcements"], "Announce time + battery every hour (while running)")
def battery_announcements_on(ctx, query):
    if ctx.announce_battery:
        ctx.say(ctx._msg("battery_ann_already"))
        return
    ctx.announce_battery = True
    ctx.start_announcement_thread()
    ctx.say(ctx._msg("battery_ann_on"))


@command(["battery announcements off", "stop battery announcements"], "Stop the hourly battery announcements")
def battery_announcements_off(ctx, query):
    ctx.announce_battery = False
    ctx.say(ctx._msg("battery_ann_off"))


# ------------------------------------------------------------- time & date

@command(["time"], "Tell the current time")
def tell_time(ctx, query):
    lang = _lang_of(ctx)
    now = datetime.datetime.now()
    if lang == "hi":
        ctx.say(msg("time_is", lang, time=format_time_hindi(now)))
    else:
        ctx.say(msg("time_is", lang, time=now.strftime("%I:%M %p")))


@command(["date", "day is it"], "Tell today's date")
def tell_date(ctx, query):
    lang = _lang_of(ctx)
    now = datetime.datetime.now()
    if lang == "hi":
        ctx.say(msg("date_is", lang, date=format_date_hindi(now)))
    else:
        ctx.say(msg("date_is", lang, date=now.strftime("%A, %d %B %Y")))


# ------------------------------------------------------------- reminders

@command(["remind me"], "Set a reminder (works while Peter is running)")
def remind(ctx, query):
    parsed = parse_reminder(query)
    if not parsed:
        ctx.say(ctx._msg("remind_how"))
        return
    minutes, text = parsed
    fire_at = datetime.datetime.now() + datetime.timedelta(minutes=minutes)
    with open(REMINDERS_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{fire_at.strftime('%Y-%m-%d %H:%M')}] {text}\n")
    thread = threading.Thread(
        target=_fire_reminder, args=(ctx, minutes * 60, text), daemon=True
    )
    thread.start()
    ctx.say(ctx._msg("remind_set", minutes=minutes, text=text))


def _fire_reminder(ctx, delay_seconds: int, text: str) -> None:
    time.sleep(delay_seconds)
    toast(f"Reminder: {text}")
    vibrate(300)
    ctx.say(ctx._msg("reminder_fired", text=text))


# ------------------------------------------------------------- web

SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "linkedin": "https://www.linkedin.com",
    "github": "https://github.com",
    "chatgpt": "https://chat.openai.com",
    "gemini": "https://gemini.google.com",
    "maps": "https://maps.google.com",
    "play store": "https://play.google.com",
}

# Apps opened with a real Android intent (no root needed).
APP_INTENTS = {
    "camera": ["am", "start", "-a", "android.media.action.STILL_IMAGE_CAMERA"],
    "settings": ["am", "start", "-a", "android.settings.SETTINGS"],
}


@command(["open"], "Open a website or app")
def open_something(ctx, query):
    for name, url in SITES.items():
        if name in query:
            _open_url(ctx, url, name)
            return
    for name, intent in APP_INTENTS.items():
        if name in query:
            ok, error = run_cmd(intent, timeout=10)
            if ok:
                ctx.say(ctx._msg("opening", name=name))
            else:
                ctx.say(ctx._msg("open_failed", name=name, error=error))
            return
    ctx.say(ctx._msg("open_unknown"))


def _open_url(ctx, url: str, name: str) -> None:
    ok, error = run_cmd(["termux-open-url", url], timeout=10)
    if ok:
        ctx.say(ctx._msg("opening", name=name))
    else:
        ctx.say(ctx._msg("open_api_missing", name=name))
        log.warning("termux-open-url failed: %s", error)


@command(["search"], "Google search")
def search_web(ctx, query):
    topic = extract_topic(query, "search", "for")
    if not topic:
        topic = ctx.ask(ctx._msg("search_ask"))
    if topic:
        _open_url(
            ctx,
            f"https://www.google.com/search?q={quote_plus(topic)}",
            "Google search",
        )


@command(["play"], "Play something on YouTube")
def play(ctx, query):
    song = extract_topic(query, "play")
    if not song:
        song = ctx.ask(ctx._msg("play_ask"))
    if song:
        _open_url(
            ctx,
            f"https://www.youtube.com/results?search_query={quote_plus(song)}",
            "YouTube",
        )


@command(["wikipedia", "who is", "what is"], "Look something up on Wikipedia")
def wiki(ctx, query):
    topic = extract_topic(query, "wikipedia", "who is", "what is")
    if not topic:
        topic = ctx.ask(ctx._msg("wiki_ask"))
    if not topic:
        return
    try:
        import wikipedia

        ctx.say(wikipedia.summary(topic, sentences=2))
    except Exception:
        # Wikipedia is not installed or found nothing — ask the web instead.
        if hasattr(ctx, "_ask_web") and ctx._ask_web(query):
            return
        ctx.say(ctx._msg("wiki_not_found", topic=topic))


@command(["weather"], "Current weather for a city (no API key needed)")
def weather(ctx, query):
    lang = _lang_of(ctx)
    city = extract_topic(query, "weather in", "weather", "of") or "Example City"
    try:
        import requests

        resp = requests.get(
            f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=10
        )
        if resp.ok and resp.text.strip():
            ctx.say(msg("weather_is", lang, city=city, condition=resp.text.strip()))
        else:
            ctx.say(msg("weather_fail", lang, city=city))
    except Exception:
        ctx.say(msg("weather_unreachable", lang))


# ------------------------------------------------------------- fun & notes

@command(["joke"], "Tell a joke")
def joke(ctx, query):
    lang = _lang_of(ctx)
    if lang == "hi":
        ctx.say(random.choice(HINDI_JOKES))
        return
    try:
        import pyjokes

        ctx.say(pyjokes.get_joke())
    except ImportError:
        ctx.say(ctx._msg("jokes_not_installed"))


@command(["take a note", "note"], "Save a note with date and time")
def take_note(ctx, query):
    text = extract_topic(query, "take a note", "note")
    if not text:
        text = ctx.ask(ctx._msg("note_ask"))
    if not text:
        return
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(NOTES_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    vibrate(100)
    ctx.say(ctx._msg("note_saved"))


# ------------------------------------------------------------- phone

@command(["call"], "Call a number (opens the dialler, you press Call)")
def call_number(ctx, query):
    if not ctx.check_pin():
        return
    number = parse_phone_number(query)
    if not number:
        number = parse_phone_number(ctx.ask(ctx._msg("call_ask")))
    if not number:
        ctx.say(ctx._msg("call_no_number"))
        return
    ok, error = run_cmd(
        ["am", "start", "-a", "android.intent.action.DIAL", "-d", f"tel:{number}"],
        timeout=10,
    )
    if ok:
        ctx.say(ctx._msg("call_opening", number=number))
    else:
        ctx.say(ctx._msg("call_failed", error=error))


@command(["send sms", "send a sms", "text"], "Text someone (opens Messages, you press Send)")
def send_sms(ctx, query):
    if not ctx.check_pin():
        return
    number = parse_phone_number(query)
    if not number:
        number = parse_phone_number(ctx.ask(ctx._msg("sms_ask_number")))
    if not number:
        ctx.say(ctx._msg("sms_no_number"))
        return
    message = extract_topic(query, "send sms", "send a sms", "text", number)
    if not message:
        message = ctx.ask(ctx._msg("sms_ask_text"))
    if not message:
        return
    ok, error = run_cmd(
        [
            "am", "start", "-a", "android.intent.action.SENDTO",
            "-d", f"sms:{number}", "--es", "sms_body", message,
        ],
        timeout=10,
    )
    if ok:
        ctx.say(ctx._msg("sms_opening", number=number))
    else:
        ctx.say(ctx._msg("sms_failed", error=error))


@command(["flashlight", "torch"], "Turn the flashlight on or off")
def flashlight(ctx, query):
    if "off" in query:
        action = "off"
    elif "on" in query:
        action = "on"
    else:
        action = ctx.ask(ctx._msg("flashlight_ask")).lower().strip()
        if action not in ("on", "off"):
            ctx.say(ctx._msg("flashlight_same"))
            return
    ok, error = run_cmd(["termux-torch", action], timeout=10)
    if ok:
        ctx.say(ctx._msg("flashlight_set", action=action))
    else:
        ctx.say(ctx._msg("flashlight_fail", error=error))


@command(["volume"], "Change the media volume (up / down / mute)")
def volume(ctx, query):
    ok, out = run_cmd(["termux-volume"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("volume_read_fail"))
        return
    try:
        volumes = json.loads(out)
        music = volumes.get("music", {})
        current = int(music.get("volume", 7))
        maximum = int(music.get("max_volume", 15))
    except (ValueError, TypeError, AttributeError):
        ctx.say(ctx._msg("volume_parse_fail"))
        return
    if "mute" in query:
        new_level = 0
    elif "up" in query:
        new_level = min(maximum, current + 3)
    elif "down" in query:
        new_level = max(0, current - 3)
    else:
        ctx.say(ctx._msg("volume_how"))
        return
    ok, error = run_cmd(["termux-volume", "music", str(new_level)], timeout=10)
    if ok:
        ctx.say(ctx._msg("volume_set", level=new_level, maximum=maximum))
    else:
        ctx.say(ctx._msg("volume_set_fail", error=error))


@command(["battery"], "Battery level and charging status")
def battery(ctx, query):
    ok, out = run_cmd(["termux-battery-status"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("battery_read_fail"))
        return
    try:
        data = json.loads(out)
    except ValueError:
        ctx.say(ctx._msg("battery_parse_fail"))
        return
    percent = data.get("percentage")
    status = str(data.get("status", "")).lower()
    plugged = str(data.get("plugged", ""))
    if percent is None:
        ctx.say(ctx._msg("battery_no_level"))
        return
    extra = ""
    if status == "charging":
        extra = " and charging" if _lang_of(ctx) == "en" else " और चार्ज हो रही है"
    elif plugged and plugged.upper() != "UNPLUGGED":
        extra = " and plugged in" if _lang_of(ctx) == "en" else " और चार्जर लगा है"
    ctx.say(ctx._msg("battery_is", percent=percent, extra=extra))


@command(["system status"], "Battery and free storage")
def system_status(ctx, query):
    ok, out = run_cmd(["termux-battery-status"], timeout=10)
    battery_part = "battery unknown"
    if ok:
        try:
            battery_part = f"battery {json.loads(out).get('percentage')} percent"
        except ValueError:
            pass
    free_gb = shutil.disk_usage(BASE_DIR).free / (1024 ** 3)
    ctx.say(ctx._msg("system_status", parts=f"{battery_part}, free storage {free_gb:.1f} GB"))


@command(["my ip", "ip address"], "Speak the public IP address")
def public_ip(ctx, query):
    try:
        import requests

        ip = requests.get("https://api.ipify.org", timeout=5).text.strip()
        ctx.say(ctx._msg("ip_is", ip=ip))
    except Exception:
        ctx.say(ctx._msg("ip_fail"))


# ------------------------------------------------------------- social media

@command(["draft a post", "write a post", "post on"], "Draft a social media post (you press Post)")
def draft_post(ctx, query):
    topic = extract_topic(query, "draft a post", "write a post", "post on")
    if not topic:
        topic = ctx.ask(ctx._msg("draft_topic_ask"))
    if not topic:
        return
    app = ctx.ask(
        ctx._msg("draft_app_ask")
    ).lower().strip()
    app = app if app in ("instagram", "facebook", "whatsapp") else "instagram"
    caption = topic.strip().capitalize()
    hashtags = " ".join("#" + word for word in topic.split() if word.isalpha())
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(DRAFTS_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] ({app}) {caption}\n{hashtags}\n\n")
    _open_url(ctx, SITES[app], app)
    ctx.say(ctx._msg("draft_saved", app=app))


# ------------------------------------------------------------- security

@command(["check this link", "is this link safe", "check link", "check this url"], "Check a link (SAFE / SHAK / KHATRA, never opens it)")
def check_link_command(ctx, query):
    urls = URL_RE.findall(query)
    if not urls:
        link = ctx.ask(ctx._msg("link_ask"))
        urls = URL_RE.findall(link)
        text = link
    else:
        text = query
    if not urls:
        ctx.say(ctx._msg("link_no_link"))
        return
    verdict, reasons = check_link(text)
    lines = [ctx._msg("link_verdict", verdict=verdict)]
    if reasons:
        lines.append(ctx._msg("link_reasons", reasons="; ".join(reasons)))
    if verdict == "SAFE":
        lines.append(ctx._msg("link_safe_note"))
    else:
        lines.append(ctx._msg("link_danger_note"))
    ctx.say(" ".join(lines))


@command(["phone security check", "is my phone safe", "security check"], "Phone security status (only what can be checked without root)")
def phone_security(ctx, query):
    facts = get_phone_security_status()
    lines = [ctx._msg("phone_security_intro")]
    lines.extend(f"{label}: {value}." for label, value in facts)
    lines.append(ctx._msg("phone_security_note"))
    ctx.say(" ".join(lines))


@command(["check my password strength", "password strength", "password check"], "Rate a password (never stored or sent)")
def password_check(ctx, query):
    password = extract_topic(query, "check my password strength", "password strength", "password check")
    if not password:
        password = ctx.ask(ctx._msg("password_ask"))
    if not password:
        return
    score, label, tips = password_strength(password)
    lines = [ctx._msg("password_strength", label=label, score=score)]
    if tips:
        lines.append(ctx._msg("password_tips", tips="; ".join(tips)))
    lines.append(ctx._msg("password_private"))
    ctx.say(" ".join(lines))


@command(["scan for malware", "scan downloads", "check this file", "scan this file"], "Scan APK files for malware signs (basic static check)")
def malware_scan(ctx, query):
    target = extract_topic(query, "scan for malware", "scan downloads", "check this file", "scan this file").strip()
    files = []
    if target:
        path = os.path.expanduser(target)
        if os.path.isdir(path):
            files = scan_apks_in_folder(path)
            folder = path
        elif os.path.isfile(path):
            verdict, package, reasons = scan_apk_file(path)
            files = [(path, verdict, package, reasons)]
            folder = os.path.dirname(path)
        else:
            ctx.say(ctx._msg("malware_not_found", target=target))
            return
    else:
        folder = default_downloads_folder()
        files = scan_apks_in_folder(folder)
    if not files:
        ctx.say(ctx._msg("malware_no_apk", folder=folder))
        return
    suspicious = 0
    lines = [ctx._msg("malware_scanned", count=len(files), folder=folder)]
    for path, verdict, package, reasons in files:
        name = os.path.basename(path)
        shown = f"{name} ({package})" if package else name
        if verdict == "SUSPICIOUS":
            suspicious += 1
            lines.append(ctx._msg("malware_suspicious", name=shown, reasons="; ".join(reasons)))
        else:
            lines.append(ctx._msg("malware_safe", name=shown))
    if suspicious:
        lines.append(ctx._msg("malware_suspicious_note", count=suspicious))
    else:
        lines.append(ctx._msg("malware_safe_note"))
    ctx.say(" ".join(lines))


# ------------------------------------------------------------- phone hardware

@command(["take a photo", "take photo", "take a picture", "camera"], "Take a photo (needs camera permission)")
def take_photo(ctx, query):
    folder = os.path.join(os.path.expanduser("~"), "storage", "dcim", "Peter")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        pass
    path = os.path.join(
        folder, datetime.datetime.now().strftime("photo-%Y%m%d-%H%M%S.jpg")
    )
    ok, error = run_cmd(["termux-camera-photo", path], timeout=30)
    if ok and os.path.isfile(path):
        ctx.say(ctx._msg("photo_saved", path=path))
    else:
        ctx.say(ctx._msg("photo_failed", error=error))


@command(["where am i", "my location", "location"], "Current location (needs GPS permission)")
def my_location(ctx, query):
    ok, out = run_cmd(["termux-location", "-p", "gps", "-r", "once"], timeout=30)
    if not ok:
        ctx.say(ctx._msg("location_failed", error=out))
        return
    try:
        data = json.loads(out)
        ctx.say(
            ctx._msg(
                "location_is",
                latitude=data["latitude"],
                longitude=data["longitude"],
            )
        )
    except (ValueError, KeyError):
        ctx.say(ctx._msg("location_parse_fail"))


@command(["vibrate"], "Vibrate the phone")
def vibrate_command(ctx, query):
    if not termux_cmd_available("termux-vibrate"):
        ctx.say(ctx._msg("vibrate_needs_api"))
        return
    vibrate(500)
    ctx.say(ctx._msg("vibrating"))


@command(["whatsapp"], "Open a WhatsApp chat (you type and send, no auto-sending)")
def whatsapp_message(ctx, query):
    number = parse_phone_number(query)
    if not number:
        ctx.say(ctx._msg("whatsapp_no_number"))
        return
    message = extract_topic(query, "whatsapp", number).strip()
    url = "https://wa.me/" + number
    if message:
        url += "?text=" + quote_plus(message)
    ok, error = run_cmd(["termux-open-url", url], timeout=10)
    if ok:
        ctx.say(ctx._msg("whatsapp_opened", number=number))
    else:
        ctx.say(ctx._msg("whatsapp_failed", error=error))


# ------------------------------------------------------------- UPI payments
# Peter NEVER asks for, stores, types or handles the UPI PIN, and NEVER
# auto-sends money. Peter only opens a prefilled UPI payment link in the
# user's own UPI app; the user completes the payment there with his own
# UPI PIN. See the helpers block above for the full explanation.

@command(["pay ", "upi payment", "payment karo", "upi se pay"], "Pay by UPI (opens your UPI app, you pay with your own PIN)")
def upi_pay(ctx, query):
    amount, recipient = parse_payment_command(query)
    if amount is None or not recipient:
        ctx.say(ctx._msg("upi_how"))
        return
    upi_id = resolve_payee(recipient, load_payees())
    if not upi_id:
        ctx.say(ctx._msg("upi_no_payee", recipient=recipient))
        return
    # Peter PIN lock (if set) guards the payment link, not the UPI PIN.
    if not ctx.check_pin():
        return
    name = upi_id.split("@")[0] if "@" in recipient else recipient
    link = build_upi_link(upi_id, name, amount)
    yes = ("yes", "confirm", "sure", "yes sure", "haan", "ha")
    answer = ctx.ask(
        ctx._msg("upi_confirm", amount=f"{amount:g}", recipient=recipient, upi_id=upi_id)
    ).strip().lower()
    if answer not in yes:
        ctx.say(ctx._msg("upi_cancelled"))
        return
    if confirmations_needed(amount) == 2:
        second = ctx.ask(
            ctx._msg("upi_confirm_big", amount=f"{amount:g}", recipient=recipient)
        ).strip().lower()
        if second not in yes:
            ctx.say(ctx._msg("upi_cancelled"))
            return
    ok, error = run_cmd(["termux-open", link], timeout=10)
    if ok:
        ctx.say(ctx._msg("upi_opened", amount=f"{amount:g}", recipient=recipient))
    else:
        ctx.say(ctx._msg("upi_open_failed", error=error, link=link))


@command(["save payee"], "Save a payee name with a UPI ID (phone only, never uploaded)")
def save_payee_command(ctx, query):
    parts = extract_topic(query, "save payee").strip().split()
    if len(parts) < 2:
        ctx.say(ctx._msg("payee_how"))
        return
    name, upi_id = parts[0], parts[-1]
    if not is_valid_upi_id(upi_id):
        ctx.say(ctx._msg("payee_bad_id", upi_id=upi_id))
        return
    if save_payee(name, upi_id):
        ctx.say(ctx._msg("payee_saved", name=name, upi_id=upi_id))
    else:
        ctx.say(ctx._msg("payee_failed"))


# ------------------------------------------------------------- directions, translate, cricket, wifi, speed

@command(["directions to", "directions"], "Google Maps directions to a place")
def directions(ctx, query):
    place = extract_topic(query, "directions to", "directions").strip()
    if not place:
        place = ctx.ask(ctx._msg("directions_ask")).strip()
    if not place:
        return
    ok, error = run_cmd(["termux-open-url", build_directions_url(place)], timeout=10)
    if ok:
        ctx.say(ctx._msg("directions_opening", place=place))
    else:
        ctx.say(ctx._msg("directions_failed", error=error))


@command(["translate"], "Translate text (MyMemory, no key)")
def translate(ctx, query):
    parsed = parse_translate_command(query)
    if parsed is None:
        ctx.say(ctx._msg("translate_how"))
        return
    text, lang_name = parsed
    code = LANG_CODES.get(lang_name)
    if code is None:
        ctx.say(ctx._msg("translate_unknown_lang", language=lang_name))
        return
    try:
        url = (
            "https://api.mymemory.translated.net/get"
            f"?q={quote_plus(text)}&langpair=en|{code}"
        )
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = parse_mymemory_response(data)
    except Exception:
        ctx.say(ctx._msg("translate_unreachable"))
        return
    if translated is None:
        ctx.say(ctx._msg("translate_busy"))
        return
    ctx.say(ctx._msg("translate_result", language=lang_name, text=translated))


@command(["cricket score", "cricket"], "Live cricket scores (Cricinfo RSS, no key)")
def cricket(ctx, query):
    try:
        req = urllib.request.Request(
            "https://static.cricinfo.com/rss/livescores.xml",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            titles = parse_news_rss(resp.read().decode("utf-8", "replace"), limit=3)
    except Exception:
        ctx.say(ctx._msg("cricket_fail"))
        return
    if not titles:
        ctx.say(ctx._msg("cricket_empty"))
        return
    ctx.say(ctx._msg("cricket_scores", titles=" ".join(titles)))


@command(["which wifi", "wifi am i on", "wifi status"], "Which Wi-Fi network you are on")
def wifi_status(ctx, query):
    ok, out = run_cmd(["termux-wifi-connectioninfo"], timeout=10)
    if not ok:
        ctx.say(ctx._msg("wifi_fail", error=out))
        return
    try:
        ssid = parse_wifi_connectioninfo(json.loads(out))
    except ValueError:
        ssid = None
    if not ssid:
        ctx.say(ctx._msg("wifi_not_connected"))
        return
    ctx.say(ctx._msg("wifi_on", ssid=ssid))


@command(["check my internet speed", "internet speed", "speed test"], "Measure download speed + ping (no key)")
def speed_test(ctx, query):
    import time

    try:
        url = "https://speed.cloudflare.com/__down?bytes=1000000"
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.0"})
        start = time.monotonic()
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read()
        seconds = time.monotonic() - start
        speed = format_speed(len(data), seconds)
    except Exception:
        ctx.say(ctx._msg("speed_fail"))
        return
    if speed is None:
        ctx.say(ctx._msg("speed_fail"))
        return
    text = ctx._msg("speed_result", speed=speed)
    ok, out = run_cmd(["ping", "-c", "1", "8.8.8.8"], timeout=10)
    ping = parse_ping_output(out) if ok else None
    if ping is not None:
        text += ctx._msg("speed_ping", ping=f"{ping:g}")
    ctx.say(text)


# ------------------------------------------------------------- wallpaper, battery announcements, voice

@command(["change my wallpaper", "change wallpaper", "wallpaper"], "Set a random wallpaper from your Wallpapers folder")
def change_wallpaper(ctx, query):
    for folder in wallpaper_folders():
        path = pick_wallpaper(folder)
        if path:
            ok, error = run_cmd(["termux-wallpaper", "-f", path], timeout=15)
            if ok:
                ctx.say(ctx._msg("wallpaper_changed", name=os.path.basename(path)))
            else:
                ctx.say(ctx._msg("wallpaper_failed", error=error))
            return
    ctx.say(ctx._msg("wallpaper_none"))


@command(["change your voice", "change voice", "next voice"], "Switch to another TTS engine voice")
def change_voice(ctx, query):
    ok, out = run_cmd(["termux-tts-engines"], timeout=10)
    if not ok or not out.strip():
        ctx.say(ctx._msg("voice_change_unavailable"))
        return
    engines = [line.strip() for line in out.splitlines() if line.strip()]
    current = ctx.tts_engine
    index = engines.index(current) if current in engines else -1
    nxt = next_voice_index(index, len(engines))
    engine = engines[nxt]
    test_ok, _ = run_cmd(
        ["termux-tts-speak", "-e", engine, "Hello, this is my new voice."],
        timeout=15,
    )
    if not test_ok:
        ctx.say(ctx._msg("voice_change_failed", engine=engine))
        return
    ctx.tts_engine = engine
    ctx.say(ctx._msg("voice_changed", engine=engine))


# ------------------------------------------------------------- honest limits

@command(["lock", "lock screen"], "Explain why screen lock is not available")
def lock_explainer(ctx, query):
    ctx.say(ctx._msg("lock_explain"))


@command(
    ["power off", "switch off", "shutdown", "shut down"],
    "Explain why power-off is not available",
)
def power_off_explainer(ctx, query):
    ctx.say(ctx._msg("poweroff_explain"))


# ------------------------------------------------------------- v3.2.0
# Good-morning routine + briefing, Gemini opt-in, offline mode, sync.

def _fetch_news_titles(limit: int = 3) -> list[str]:
    """Top news headlines, or [] when the feed is unreachable."""
    try:
        req = urllib.request.Request(
            "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
            headers={"User-Agent": "Peter/3.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return parse_news_rss(resp.read().decode("utf-8", "replace"), limit=limit)
    except Exception:
        return []


def _fetch_weather_text(city: str) -> str | None:
    """Short weather line ("Sunny +28°C") or None when unreachable."""
    try:
        import requests

        resp = requests.get(
            f"https://wttr.in/{quote_plus(city)}?format=%C+%t", timeout=10
        )
        if resp.ok and resp.text.strip():
            return resp.text.strip()
    except Exception:
        return None
    return None


def _briefing_parts(ctx) -> dict:
    """Time, weather, news, reminders and classes for a briefing."""
    lang = _lang_of(ctx)
    now = datetime.datetime.now()
    if lang == "hi":
        time_str = format_time_hindi(now)
        date_str = format_date_hindi(now)
    else:
        time_str = now.strftime("%I:%M %p")
        date_str = now.strftime("%A, %d %B %Y")
    city = "Example City"
    weather = _fetch_weather_text(city)
    weather_part = (
        ctx._msg("briefing_weather", city=city, condition=weather)
        if weather
        else ctx._msg("briefing_weather_fail")
    )
    titles = _fetch_news_titles(limit=3)
    news_part = (
        ctx._msg("briefing_news", titles=" ".join(titles))
        if titles
        else ctx._msg("briefing_news_fail")
    )
    schedules = load_json_file(SCHEDULES_PATH)
    if isinstance(schedules, list) and schedules:
        items = "; ".join(
            f"{entry.get('time')} — {entry.get('task')}" for entry in schedules
        )
        reminders_part = ctx._msg("briefing_reminders", items=items)
    else:
        reminders_part = ctx._msg("briefing_no_reminders")
    timetable = load_timetable()
    if not timetable:
        classes_part = ctx._msg("briefing_timetable_empty")
    else:
        classes = classes_today(timetable)
        if classes:
            classes_part = ctx._msg(
                "briefing_classes",
                items=", ".join(
                    f"{entry['time']} {entry['subject']}" for entry in classes
                ),
            )
        else:
            classes_part = ctx._msg("briefing_no_classes")
    return {
        "time": time_str,
        "date": date_str,
        "weather": weather_part,
        "news": news_part,
        "reminders": reminders_part,
        "classes": classes_part,
    }


@command(["good morning", "suprabhat", "shubh prabhat"], "Good-morning routine: time, weather, news, reminders, classes")
def good_morning(ctx, query):
    parts = _briefing_parts(ctx)
    ctx.say(ctx._msg("good_morning", name=USER_NAME, **parts))


@command(["morning briefing", "briefing", "my briefing", "aaj ka plan"], "Morning briefing: time, weather, news, reminders, classes")
def morning_briefing(ctx, query):
    parts = _briefing_parts(ctx)
    ctx.say(ctx._msg("briefing", name=USER_NAME, **parts))


@command(["gemini on", "turn gemini on", "enable gemini"], "Turn the optional Gemini AI fallback on (key stays on this device)")
def gemini_on(ctx, query):
    ctx.gemini_enabled = True
    if load_gemini_key() is None:
        ctx.say(ctx._msg("gemini_no_key"))
        return
    ctx.say(ctx._msg("gemini_on"))


@command(["gemini off", "turn gemini off", "disable gemini"], "Turn the Gemini AI fallback off")
def gemini_off(ctx, query):
    ctx.gemini_enabled = False
    ctx.say(ctx._msg("gemini_off"))


@command(["offline mode on", "turn offline on", "go offline"], "Use on-device speech recognition (no internet needed for listening)")
def offline_on(ctx, query):
    recognizer = ctx.offline_recognizer()
    if recognizer is None or not recognizer.available():
        ctx.say(ctx._msg("offline_no_model"))
        return
    ctx.offline = True
    ctx.say(ctx._msg("offline_on"))


@command(["offline mode off", "turn offline off", "go online"], "Go back to Google speech recognition")
def offline_off(ctx, query):
    ctx.offline = False
    ctx.say(ctx._msg("offline_off"))


@command(["sync export", "export sync"], "Save a sync file to move memory + reminders to your laptop (nothing uploaded)")
def sync_export(ctx, query):
    out_path = os.path.join(BASE_DIR, SYNC_DEFAULT_FILE)
    result = export_sync_file(out_path)
    if result:
        ctx.say(ctx._msg("sync_exported", path=result))
    else:
        ctx.say(ctx._msg("sync_failed"))


@command(["sync import", "import sync"], "Import a sync file moved from your laptop (nothing uploaded)")
def sync_import(ctx, query):
    in_path = extract_topic(query, "sync import", "import sync").strip()
    if not in_path:
        in_path = os.path.join(BASE_DIR, SYNC_DEFAULT_FILE)
    counts = import_sync_file(in_path)
    if counts is None:
        ctx.say(ctx._msg("sync_failed"))
        return
    ctx.say(
        ctx._msg(
            "sync_imported",
            path=in_path,
            memory=counts["memory"],
            schedules=counts["schedules"],
        )
    )


# ------------------------------------------------------------- greeting
# Registered last on purpose: "hello" appears inside other commands
# ("whatsapp 9876543210 hello", "copy hello to clipboard"), so specific
# skills must win over the greeting.

@command(["hello", "hi peter"], "Greet Peter")
def hello(ctx, query):
    part = greeting_for_hour(datetime.datetime.now().hour, _lang_of(ctx))
    ctx.say(msg("greeting", _lang_of(ctx), part=part, name=USER_NAME))


# ------------------------------------------------------------- exit

@command(["stop", "bye", "good night", "goodnight", "exit", "quit"], "Exit Peter")
def stop(ctx, query):
    ctx.say(msg("goodbye", _lang_of(ctx), name=USER_NAME))
    raise StopAssistant()


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="peter_android",
        description="Peter — a voice-controlled personal assistant for Android (Termux).",
    )
    parser.add_argument(
        "--text",
        action="store_true",
        help="Type commands instead of speaking (no microphone needed).",
    )
    parser.add_argument(
        "--version", action="store_true", help="Print the version and exit."
    )
    parser.add_argument(
        "--seconds",
        type=int,
        default=RECORD_SECONDS,
        help="Seconds of audio for the fixed-length fallback recording "
        "(default: 15). Continuous listening is used first.",
    )
    parser.add_argument(
        "--max-seconds",
        type=int,
        default=MAX_RECORD_SECONDS,
        help="Longest continuous recording per voice command (default: 30).",
    )
    parser.add_argument(
        "--lang",
        choices=["hi", "en"],
        default=None,
        help="Reply language: Hindi (default) or English. Without this, "
        "the \"lang\" key in peter_config.json is used if set.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use on-device Vosk speech recognition (needs a model, see README).",
    )
    parser.add_argument(
        "--gemini",
        action="store_true",
        help="Allow the optional Gemini AI fallback (key stays on this device).",
    )
    parser.add_argument(
        "--wake-word",
        action="store_true",
        help="Wait for 'Hey Peter' before listening (off by default; uses "
        "more battery — see README).",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"Peter Android {__version__}")
        return 0
    setup_logging()
    assistant = AndroidAssistant(
        text_mode=args.text,
        record_seconds=args.seconds,
        max_seconds=args.max_seconds,
        lang=args.lang,
        offline=args.offline,
        gemini_enabled=args.gemini,
        wake_word=args.wake_word,
    )
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

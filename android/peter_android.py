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
- The wake word ("--wake-word") uses a real on-device OpenWakeWord
  "Hey Peter" model when one is decoded on the phone (see README),
  and falls back to the v3.2.0 energy-gated spotter when no model is
  found: a loud TV can wake the spotter, and it uses more battery
  than idle. It is off by default.
- Offline mode needs a Vosk model downloaded once (see README); without
  it Peter says so and uses Google recognition instead.
- Fetched content (news headlines, Wikipedia text, web answers, English
  jokes) stays in its source language; only Peter's own replies are
  translated.
- v3.4.0: train status needs a provider API key (free no-key sources
  were tested 30 Nov 2026 and all fail); photo OCR needs one install
  (`pkg install tesseract`); emergency SOS sends a real SMS with live
  location and is NOT PIN-gated by design; Telegram needs its own bot
  from BotFather (NOT the existing @alex_bot); YouTube stats and
  Gmail need their own key / app password (see android/README.md).
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import email
import email.header
import email.utils
import hashlib
import hmac
import imaplib
import html
import http.server
import json
import logging
import math
import os
import random
import re
import secrets
import shutil
import socketserver
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from logging.handlers import RotatingFileHandler
from urllib.parse import quote_plus, urlencode

__version__ = "3.8.1"
__author__ = "Alex Sharma"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NOTES_PATH = os.path.join(BASE_DIR, "notes.txt")
REMINDERS_PATH = os.path.join(BASE_DIR, "reminders.txt")
DRAFTS_PATH = os.path.join(BASE_DIR, "post-draft.txt")
REC_PATH = os.path.join(BASE_DIR, ".peter_rec.wav")
REC_PATH_16K = os.path.join(BASE_DIR, ".peter_rec_16k.wav")
LOG_PATH = os.path.join(BASE_DIR, "peter_android.log")

# Personal knowledge: per-user local profile first, then the repo root
# (backwards compatibility — a local knowledge.json there is gitignored,
# never pushed), then the shipped knowledge.example.json template
# (placeholders only). Personal data lives in the user's own profile
# under ~/.peter/profile/, never in the repo. PETER_PROFILE_DIR
# overrides the profile location (used by tests).
PROFILE_DIR = os.environ.get(
    "PETER_PROFILE_DIR",
    os.path.join(os.path.expanduser("~"), ".peter", "profile"),
)
REPO_ROOT = os.path.normpath(os.path.join(BASE_DIR, ".."))
KNOWLEDGE_PATH = os.path.normpath(os.path.join(BASE_DIR, "..", "knowledge.json"))
KNOWLEDGE_EXAMPLE_PATH = os.path.normpath(
    os.path.join(BASE_DIR, "..", "knowledge.example.json")
)
PRIVATE_PATH = os.path.normpath(os.path.join(BASE_DIR, "..", "my_info_private.json"))
# Optional local PIN config (phone only, gitignored, never in the repo).
PIN_CONFIG_PATH = os.path.join(BASE_DIR, "peter_config.json")
# Saved UPI payees (phone only, gitignored, never in the repo).
PAYEES_PATH = os.path.join(BASE_DIR, "payees.json")
# v3.3.0 local-only files (phone only, gitignored, never in the repo).
# Same formats as the laptop side so sync can move them (see peter/sync.py).
EXPENSES_PATH = os.path.join(BASE_DIR, "expenses.json")
DEADLINES_PATH = os.path.join(BASE_DIR, "deadlines.json")
CONTACTS_PATH = os.path.join(BASE_DIR, "contacts.json")
STUDY_PATH = os.path.join(BASE_DIR, "study.json")
VOICEPRINT_PATH = os.path.join(BASE_DIR, "voiceprint.json")
# Downloaded ML models live in ~/.peter/ on the device, never in the repo.
# The one exception is the shipped "Hey Peter" hotword model, which ships
# as base64 TEXT (models/hey-peter.onnx.b64) and is decoded once on the
# phone — the binary models/hey-peter.onnx is never in the repo.
PETER_HOME = os.path.join(os.path.expanduser("~"), ".peter")
HOTWORD_MODEL_NAMES = ("hey-peter.onnx", "hey_peter.onnx")
PIPER_VOICE_DIR = os.path.join(PETER_HOME, "piper")
PIPER_VOICE_NAMES = {
    "hi": ("hi_IN-pratham-medium.onnx",),
    "en": ("en_US-lessac-medium.onnx", "en_GB-alan-medium.onnx"),
}
VOICEPRINT_MODEL_NAMES = ("voxceleb_resnet34_LM.onnx", "wespeaker_resnet34_LM.onnx")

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
        'greeting': '{part}, {name}. मैं पीटर हूँ, आपका फोन असिस्टेंट। मैं आपकी क्या मदद कर सकता हूँ?',
        'goodbye': 'अलविदा, {name}। आपका दिन शुभ हो।',
        'goodbye_short': 'अलविदा, {name}।',
        'unknown': "माफ़ कीजिए, मैं समझ नहीं पाया। समय पूछकर देखें, या कहें 'YouTube खोलो'।",
        'unknown_examples': "अभी भी समझ नहीं आया। इनमें से एक करके देखें: 'समय क्या है', 'मुज़फ़्फ़रपुर का मौसम', 'खर्चा 100 चाय', या 'what can you do'।",
        'unknown_alternative': "आवाज़ से समझ नहीं आ रहा। आप टाइप करके भी कह सकते हैं, 'what can you do' कहकर सुन सकते हैं मैं क्या-क्या कर सकता हूँ, या डैशबोर्ड खोल सकते हैं।",
        'routine_learned': 'ठीक है, मैं आपकी रूटीन सीखूँगा। अभी तक: {patterns}।',
        'routine_no_history': 'सीखने के लिए अभी कोई हिस्ट्री नहीं है। कुछ देर Peter को इस्तेमाल करें, फिर दोबारा पूछें।',
        'routine_patterns': 'आपकी रूटीन के बारे में मैंने यह सीखा है: {patterns}।',
        'routine_none': "मैंने आपकी रूटीन के बारे में अभी कुछ नहीं सीखा। चालू करने के लिए कहें 'learn my routine'।",
        'routine_forgotten': 'हो गया — मैंने आपकी रूटीन भुला दी।',
        'data_kept': 'आपके बारे में मैं यह सब रखता हूँ, सब इसी डिवाइस पर: {items}।',
        'wipe_confirm': "इससे मैं आपके बारे में सब कुछ डिलीट कर दूँगा — जो सिखाया, हिस्ट्री, खर्चा, हैबिट्स और रिमाइंडर। आपके नोट्स और टाइमटेबल रहेंगे। कन्फर्म करने के लिए कहें 'yes, delete everything', या कैंसिल के लिए कुछ और कहें।",
        'wipe_done': 'हो गया। मैंने डिलीट किया: {deleted}।',
        'wipe_nothing': 'डिलीट करने को कुछ नहीं था — मैं इनमें से कुछ रख ही नहीं रहा था।',
        'could_not_understand': 'माफ़ कीजिए, मैं रिकॉर्डिंग समझ नहीं पाया। कृपया दोबारा कोशिश करें।',
        'could_not_record': 'माफ़ कीजिए, मैं रिकॉर्ड नहीं कर पाया। माइक्रोफ़ोन की अनुमति जाँचें।',
        'no_internet': 'माफ़ कीजिए, इंटरनेट नहीं मिल रहा। आवाज़ पहचानने के लिए इंटरनेट चाहिए।',
        'speech_not_installed': 'Speech recognition इंस्टॉल नहीं है। पहले `pip install -r android/requirements.txt` चलाएँ।',
        'flac_missing': 'FLAC नहीं मिला — Termux में `pkg install flac` चलाएँ, फिर दोबारा कोशिश करें।',
        'listening': 'सुन रहा हूँ... बोलिए — जब तक आप बोलेंगे, मैं सुनता रहूँगा।',
        'listening_fixed': 'सुन रहा हूँ... बोलिए, {seconds} सेकंड रिकॉर्ड हो रहा है।',
        'time_is': 'अभी {time} बजे हैं।',
        'date_is': 'आज {date} है।',
        'weather_is': '{city} में मौसम {condition} है।',
        'weather_fail': 'माफ़ कीजिए, मुझे {city} का मौसम नहीं मिल पाया।',
        'weather_unreachable': 'माफ़ कीजिए, मौसम सेवा से संपर्क नहीं हो पाया।',
        'voice_needs_api': 'आवाज़ के लिए Termux:API चाहिए। F-Droid से इंस्टॉल करें और माइक्रोफ़ोन की अनुमति दें।',
        'went_wrong': 'माफ़ कीजिए, कुछ गड़बड़ हो गई। कृपया दोबारा कोशिश करें।',
        'answer_is': 'जवाब है {answer}।',
        'cannot_calculate': 'माफ़ कीजिए, मैं इसका हिसाब नहीं लगा पाया।',
        'calculate_what': 'किसका हिसाब लगाऊँ?',
        'from_web': 'वेब से: {answer}',
        'from_gemini': 'Gemini AI से: {answer}',
        'from_llm': 'ऑन-डिवाइस AI से: {answer}',
        'llm_on': 'ऑन-डिवाइस AI चालू हो गया। जब मुझे जवाब नहीं पता होगा, मैं इस डिवाइस पर चलने वाले छोटे AI मॉडल से पूछूँगा — कुछ भी डिवाइस से बाहर नहीं जाता।',
        'llm_off': 'ऑन-डिवाइस AI बंद हो गया।',
        'llm_no_model': 'ऑन-डिवाइस AI के लिए पहले उसका मॉडल चाहिए — एक बार के डाउनलोड के लिए README देखिए (लगभग 1 GB)। तब तक मैं वेब सर्च इस्तेमाल करूँगा।',
        'llm_status_on': 'ऑन-डिवाइस AI चालू है। मॉडल: {model}।',
        'llm_status_off': 'ऑन-डिवाइस AI बंद है। मॉडल: {model}।',
        'brain_found': 'आपके नोट्स से ({sources}): {answer}',
        'brain_empty': 'मुझे आपके नोट्स में {topic} के बारे में कुछ नहीं मिला।',
        'brain_how': 'बताइए नोट्स में क्या देखूँ — जैसे: मेरे नोट्स में DBMS क्या है।',
        'brain_indexed': 'आपके नोट्स इंडेक्स हो गए: {files} फाइलों से {chunks} टुकड़े।',
        'brain_scanned_pdf': "ध्यान दें: {files} स्कैन की हुई तस्वीर जैसी लगीं, जिनमें कोई टेक्स्ट नहीं था, इसलिए मैं उन्हें पढ़ नहीं पाया।",
        'brain_no_files': 'खोजने के लिए अभी मेरे पास कोई नोट्स नहीं हैं। {folder} में .txt, .md या .pdf फाइलें डालिए और कहिए: rebuild my notes।',
        'introduce': 'मैं पीटर हूँ, इस फोन पर आपका पर्सनल वॉइस असिस्टेंट। मुझे {name} के लिए बनाया गया है।',
        'thanks': 'आपका स्वागत है।',
        'dont_know_about_user': 'माफ़ कीजिए, मैं Alex के बारे में ये नहीं जानता।',
        'timer_how_long': 'कितनी देर के लिए? जैसे कहें, 5 मिनट का टाइमर लगाओ।',
        'timer_set': '{label} का टाइमर लग गया। पूरा होते ही बता दूँगा।',
        'timer_finished': 'टाइमर पूरा हुआ — {label}।',
        'alarm_set': '{time} का अलार्म लग गया। उस समय जगा दूँगा।',
        'alarm_fired': 'अलार्म — {time} बज गए हैं। उठने का समय है!',
        'alarm_how': 'किस समय? जैसे कहें, सुबह 7 बजे का अलार्म लगाओ।',
        'news_fail': 'माफ़ कीजिए, अभी खबरें नहीं मिल पाईं। इंटरनेट जाँचकर दोबारा कोशिश करें।',
        'news_empty': 'माफ़ कीजिए, अभी खबरें नहीं मिल पाईं।',
        'news_headlines': 'ताज़ा सुर्खियाँ: {titles}।',
        'convert_cannot': 'माफ़ कीजिए, मैं {src} को {dst} में नहीं बदल सकता।',
        'convert_result': '{value} {src}, {result} {dst} के बराबर है।',
        'convert_how': 'बताइए क्या बदलना है — जैसे, 5 km को miles में बदलो, या 100 usd को inr में बदलो।',
        'convert_unreachable': 'माफ़ कीजिए, अभी करेंसी सेवा से संपर्क नहीं हो पाया।',
        'convert_no_rate': 'माफ़ कीजिए, मुझे {dst} का रेट नहीं पता।',
        'dictionary_fail': 'माफ़ कीजिए, अभी {word} का मतलब नहीं देख पाया।',
        'dictionary_none': 'माफ़ कीजिए, मुझे {word} की परिभाषा नहीं मिली।',
        'dictionary_result': '{word}: {definition}',
        'jokes_not_installed': 'चुटकुले वाली सुविधा इंस्टॉल नहीं है।',
        'open_file_not_found': 'माफ़ कीजिए, मुझे Downloads, Documents या DCIM में {name} नाम की फाइल नहीं मिली।',
        'opening': '{name} खोल रहा हूँ।',
        'open_file_failed': 'मुझे ये {path} पर मिली, लेकिन मैं यहाँ से खोल नहीं पाया ({error})।',
        'clipboard_copied': 'क्लिपबोर्ड पर कॉपी हो गया।',
        'clipboard_copy_failed': 'मैं ये कॉपी नहीं कर पाया ({error})।',
        'clipboard_read_failed': 'मैं क्लिपबोर्ड पढ़ नहीं पाया ({error})।',
        'clipboard_is': 'आपका क्लिपबोर्ड कहता है: {text}',
        'clipboard_empty': 'आपका क्लिपबोर्ड खाली है।',
        'remember_how': 'बताइए क्या याद रखूँ — जैसे, याद रखो मेरा पसंदीदा रंग नीला है।',
        'remember_saved': 'ठीक है, याद रखूँगा कि आपका {label}, {value} है।',
        'remember_failed': 'माफ़ कीजिए, मैं इसे सहेज नहीं पाया।',
        'history_empty': 'अभी कोई history नहीं है। पहले कोई कमांड दीजिए।',
        'history_list': 'आपके हाल के कमांड: {items}।',
        'reminder_how': 'जैसे कहें: हर दिन सुबह 7 बजे मुझे पढ़ने की याद दिलाओ।',
        'reminder_saved': 'ठीक है, हर दिन {when} बजे आपको {task} की याद दिलाऊँगा — जब तक मैं चल रहा हूँ।',
        'reminder_save_failed': 'माफ़ कीजिए, मैं ये reminder सहेज नहीं पाया।',
        'reminders_empty': 'आपका कोई daily reminder नहीं है।',
        'reminders_list': 'आपके daily reminders: {items}।',
        'notes_not_found': 'मुझे आपके नोट्स में {word} नहीं मिला।',
        'notes_found': '{word} वाले {count} नोट मिले: {items}।',
        'battery_ann_on': 'बैटरी announcements चालू। जब तक मैं चल रहा हूँ, हर घंटे समय और बैटरी बताऊँगा।',
        'battery_ann_already': 'बैटरी announcements पहले से चालू हैं।',
        'battery_ann_off': 'बैटरी announcements बंद।',
        'remind_how': 'ऐसे कहिए: 5 मिनट में मुझे माँ को कॉल करने की याद दिलाओ। कितनी देर, और क्या याद दिलाऊँ?',
        'remind_set': 'ठीक है, {minutes} मिनट में आपको {text} की याद दिलाऊँगा। Peter खुला रखिए — reminders तभी काम करते हैं जब मैं खुला हूँ।',
        'reminder_fired': 'याद दिलाना: {text}',
        'open_failed': 'माफ़ कीजिए, मैं {name} नहीं खोल पाया: {error}',
        'open_unknown': 'माफ़ कीजिए, मैं ये खोलना नहीं जानता।',
        'open_api_missing': 'माफ़ कीजिए, मैं {name} नहीं खोल पाया। Termux:API इंस्टॉल नहीं है — ये F-Droid से मिलता है।',
        'search_ask': 'क्या खोजूँ?',
        'play_ask': 'क्या बजाऊँ?',
        'wiki_ask': 'किसके बारे में देखूँ?',
        'wiki_not_found': 'माफ़ कीजिए, मुझे {topic} के बारे में कुछ नहीं मिला।',
        'note_ask': 'क्या लिखूँ?',
        'note_saved': 'नोट सहेज लिया।',
        'file_ask': 'कौन सी फाइल खोलूँ?',
        'copy_ask': 'क्लिपबोर्ड पर क्या कॉपी करूँ?',
        'call_ask': 'किस नंबर पर कॉल करूँ?',
        'call_no_number': 'माफ़ कीजिए, मुझे कोई सही नंबर नहीं मिला।',
        'call_opening': '{number} के लिए डायलर खोल रहा हूँ। कॉल दबाकर बात कीजिए।',
        'call_failed': 'माफ़ कीजिए, मैं डायलर नहीं खोल पाया: {error}',
        'sms_ask_number': 'किस नंबर पर मैसेज भेजूँ?',
        'sms_no_number': 'माफ़ कीजिए, मुझे कोई सही नंबर नहीं मिला।',
        'sms_ask_text': 'मैसेज में क्या लिखूँ?',
        'sms_opening': '{number} के लिए मैसेज तैयार है। Messages ऐप में Send दबाइए।',
        'sms_failed': 'माफ़ कीजिए, मैं Messages नहीं खोल पाया: {error}',
        'flashlight_ask': 'फ्लैशलाइट ऑन करूँ या ऑफ?',
        'flashlight_same': 'ठीक है, फ्लैशलाइट जैसी है वैसी ही रहेगी।',
        'flashlight_set': 'फ्लैशलाइट {action}।',
        'flashlight_fail': 'माफ़ कीजिए, फ्लैशलाइट काम नहीं की। Termux:API इंस्टॉल या अनुमति नहीं है: {error}',
        'volume_read_fail': 'माफ़ कीजिए, वॉल्यूम पढ़ नहीं पाया। Termux:API इंस्टॉल या अनुमति नहीं है।',
        'volume_parse_fail': 'माफ़ कीजिए, वॉल्यूम का स्तर समझ नहीं पाया।',
        'volume_how': 'कहिए वॉल्यूम बढ़ाओ, वॉल्यूम घटाओ, या म्यूट।',
        'volume_set': 'वॉल्यूम {level} कर दिया, कुल {maximum} में से।',
        'volume_set_fail': 'माफ़ कीजिए, वॉल्यूम नहीं बदल पाया: {error}',
        'battery_read_fail': 'माफ़ कीजिए, बैटरी पढ़ नहीं पाया। Termux:API इंस्टॉल या अनुमति नहीं है।',
        'battery_parse_fail': 'माफ़ कीजिए, बैटरी की जानकारी समझ नहीं पाया।',
        'battery_no_level': 'माफ़ कीजिए, बैटरी का स्तर पढ़ नहीं पाया।',
        'battery_is': 'बैटरी {percent} प्रतिशत है{extra}।',
        'system_status': 'सिस्टम स्थिति: {parts}।',
        'ip_is': 'आपका पब्लिक IP पता {ip} है।',
        'ip_fail': 'माफ़ कीजिए, आपका IP पता नहीं मिल पाया।',
        'draft_topic_ask': 'पोस्ट किस बारे में है?',
        'draft_app_ask': 'कौन सा ऐप — Instagram, Facebook या WhatsApp?',
        'draft_saved': '{app} के लिए ड्राफ्ट सहेज लिया। मैंने {app} खोल दिया है — post-draft.txt से ड्राफ्ट कॉपी करके खुद पोस्ट कीजिए। मैं आपके लिए Post नहीं दबा सकता।',
        'link_ask': 'कौन सा लिंक जाँचूँ? पेस्ट कीजिए या बोलिए।',
        'link_no_link': 'मुझे कोई लिंक नहीं मिला।',
        'link_verdict': '{verdict} — लिंक सुरक्षा जाँच (सिर्फ़ नियमों से, मैंने लिंक खोला नहीं)।',
        'link_reasons': 'वजह: {reasons}।',
        'link_safe_note': 'ठीक लगता है, फिर भी सावधान रहिए — ये जाँच 100 प्रतिशत गारंटी नहीं है।',
        'link_danger_note': 'इसे मत खोलिए, और वहाँ कभी OTP या पासवर्ड शेयर मत कीजिए।',
        'phone_security_intro': 'फोन सुरक्षा जाँच:',
        'phone_security_note': 'जिन चीज़ों की जाँच नहीं कर पाया, उन्हें खुद Settings या Play Store में देखिए।',
        'password_ask': 'पासवर्ड क्या है? मैं सिर्फ़ रेट करूँगा — इसे कभी स्टोर या भेजता नहीं हूँ।',
        'password_strength': 'पासवर्ड मज़बूती: {label}, 5 में से {score}।',
        'password_tips': 'सुझाव: {tips}।',
        'password_private': 'मैंने आपका पासवर्ड कहीं स्टोर या भेजा नहीं है।',
        'malware_not_found': 'मुझे {target} नहीं मिला। फोन पर कोई फाइल या फ़ोल्डर का रास्ता दीजिए।',
        'malware_no_apk': '{folder} में कोई APK फाइल नहीं मिली।',
        'malware_scanned': '{folder} में {count} ऐप फाइल जाँचीं।',
        'malware_suspicious': '{name}: शक्की — {reasons}।',
        'malware_safe': '{name}: सुरक्षित।',
        'malware_suspicious_note': '{count} शक्की फाइल — इन्हें इंस्टॉल मत कीजिए। ये सिर्फ़ एक बुनियादी जाँच है, पूरा एंटीवायरस नहीं: असली सुरक्षा Google Play Protect और सिर्फ़ Play Store से इंस्टॉल करना है।',
        'malware_safe_note': 'कुछ शक्की नहीं मिला — लेकिन ये सिर्फ़ एक बुनियादी जाँच है, पूरा एंटीवायरस नहीं।',
        'photo_saved': 'फोटो {path} में सहेज ली।',
        'photo_failed': 'मैं फोटो नहीं ले पाया ({error})। Termux:API को कैमरा की अनुमति दीजिए और दोबारा कोशिश करें।',
        'location_failed': 'मैं आपकी लोकेशन नहीं ले पाया ({error})। GPS चालू कीजिए और Termux:API को लोकेशन की अनुमति दीजिए।',
        'location_is': 'आप {latitude} अक्षांश, {longitude} देशांतर पर हैं।',
        'location_parse_fail': 'लोकेशन का जवाब मिला, लेकिन मैं समझ नहीं पाया।',
        'vibrate_needs_api': 'वाइब्रेशन के लिए Termux:API चाहिए, जो यहाँ उपलब्ध नहीं है।',
        'vibrating': 'वाइब्रेट कर रहा हूँ।',
        'whatsapp_no_number': 'WhatsApp किस नंबर पर खोलूँ? जैसे कहें, whatsapp 9876543210 hello।',
        'whatsapp_opened': '{number} के साथ WhatsApp चैट खोल दी। मैसेज खुद लिखिए और Send दबाइए — मैं आपके लिए मैसेज नहीं भेजता।',
        'whatsapp_failed': 'मैं WhatsApp नहीं खोल पाया ({error})।',
        'upi_how': 'रकम और किसको देना है, बताइए — जैसे, pay 500 to mom।',
        'upi_no_payee': 'मेरे पास {recipient} का UPI ID नहीं है। पहले सहेजिए: save payee {recipient} name@bank।',
        'upi_confirm': '{amount} रुपये {recipient} ({upi_id}) को दें? हाँ कहकर अपना UPI ऐप खोलिए।',
        'upi_confirm_big': 'ये 1000 रुपये से ऊपर है — {amount} रुपये {recipient} को। क्या आप पक्का हैं? हाँ कहकर आगे बढ़िए।',
        'upi_cancelled': 'ठीक है, पेमेंट रद्द। मैंने कुछ नहीं खोला।',
        'upi_opened': '{amount} रुपये {recipient} को देने के लिए आपका UPI ऐप खोल दिया। ऐप के अंदर अपने UPI PIN से पेमेंट पूरा कीजिए — मैं आपका UPI PIN कभी नहीं माँगता, और खुद पैसे नहीं भेज सकता।',
        'upi_open_failed': 'मैं पेमेंट लिंक नहीं खोल पाया ({error})। लिंक ये था: {link} — मैं आपका UPI PIN कभी नहीं माँगता; अगर फिर भी देना है तो लिंक खुद अपने UPI ऐप में खोलिए।',
        'payee_how': 'कहिए: save payee <name> <upi-id>। जैसे: save payee mom mom@okhdfcbank।',
        'payee_bad_id': '{upi_id} UPI ID जैसा नहीं लगता — इसमें @ होना चाहिए, जैसे name@okhdfcbank।',
        'payee_saved': '{name} को {upi_id} के रूप में सिर्फ़ इस फोन पर सहेज लिया। मैं payees कहीं अपलोड नहीं करता।',
        'payee_failed': 'माफ़ कीजिए, मैं ये payee सहेज नहीं पाया।',
        'directions_ask': 'कहाँ के रास्ते चाहिए?',
        'directions_opening': '{place} के रास्ते खोल रहा हूँ।',
        'directions_failed': 'मैं रास्ते नहीं खोल पाया ({error})।',
        'translate_how': 'जैसे कहें: hello को Hindi में translate करो।',
        'translate_unknown_lang': 'माफ़ कीजिए, मुझे {language} भाषा नहीं आती। Hindi, Spanish या French आज़माएँ।',
        'translate_unreachable': 'माफ़ कीजिए, अभी अनुवाद सेवा से संपर्क नहीं हो पाया।',
        'translate_busy': 'माफ़ कीजिए, अनुवाद सेवा अभी व्यस्त है। थोड़ी देर बाद कोशिश करें।',
        'translate_result': '{language} में: {text}',
        'cricket_fail': 'माफ़ कीजिए, अभी क्रिकेट स्कोर नहीं मिल पाया।',
        'cricket_empty': 'माफ़ कीजिए, अभी कोई लाइव क्रिकेट स्कोर नहीं है।',
        'cricket_scores': 'लाइव क्रिकेट स्कोर: {titles}।',
        'wifi_fail': 'मैं Wi-Fi स्थिति नहीं जाँच पाया ({error})।',
        'wifi_not_connected': 'लगता है आप Wi-Fi से जुड़े नहीं हैं।',
        'wifi_on': 'आप Wi-Fi {ssid} पर हैं।',
        'speed_fail': 'माफ़ कीजिए, इंटरनेट स्पीड नाप नहीं पाया। कनेक्शन जाँचिए।',
        'speed_result': 'आपकी डाउनलोड स्पीड लगभग {speed} है।',
        'speed_ping': ' Ping {ping} मिलीसेकंड है।',
        'wallpaper_changed': 'वॉलपेपर बदल दिया: {name}।',
        'wallpaper_failed': 'मैं वॉलपेपर नहीं बदल पाया ({error})।',
        'wallpaper_none': 'मुझे कोई वॉलपेपर इमेज नहीं मिली। पहले DCIM या Pictures में Wallpapers फ़ोल्डर में कुछ JPG या PNG इमेज रखिए।',
        'voice_change_unavailable': 'आवाज़ बदलना यहाँ उपलब्ध नहीं है — Termux:API कोई TTS इंजन नहीं बता पाया।',
        'voice_change_failed': 'मैं {engine} वाली आवाज़ पर नहीं जा पाया। पुरानी आवाज़ ही रहेगी।',
        'voice_changed': 'आवाज़ बदल दी: {engine}।',
        'lock_explain': 'मैं Termux से स्क्रीन लॉक नहीं कर सकता — Android सिर्फ़ पावर बटन या डिवाइस-एडमिन ऐप को ही ये करने देता है। कृपया पावर बटन दबाइए।',
        'poweroff_explain': 'मैं फोन बंद नहीं कर सकता — Android बिना root के किसी भी सामान्य ऐप को ये करने नहीं देता। कृपया पावर बटन दबाकर रखिए।',
        'pin_ask': 'आगे बढ़ने के लिए अपना PIN बताइए।',
        'pin_wrong': 'गलत PIN। दोबारा कोशिश कीजिए।',
        'pin_wrong_3x': 'तीन बार गलत PIN। रद्द कर दिया।',
        'good_morning': 'सुप्रभात, {name}। अभी {time} बजे हैं, {date} है। {weather} {news} {reminders} {classes} {deadlines}',
        'briefing': 'ये रही आपकी ब्रीफ़िंग, {name}। अभी {time} बजे हैं, {date} है। {weather} {news} {reminders} {classes} {deadlines}',
        'briefing_weather': '{city} में मौसम {condition} है।',
        'briefing_weather_fail': 'मौसम नहीं मिल पाया।',
        'briefing_news': 'मुख्य सुर्खियाँ: {titles}।',
        'briefing_news_fail': 'अभी कोई खबर नहीं है।',
        'briefing_reminders': 'आज के आपके reminders: {items}।',
        'briefing_no_reminders': 'आज आपका कोई reminder नहीं है।',
        'briefing_classes': 'आज की आपकी क्लासें: {items}।',
        'briefing_no_classes': 'आज timetable में कोई क्लास नहीं है — timetable.json में अपनी असली क्लास टाइमिंग भरिए।',
        'briefing_timetable_empty': 'आपका timetable खाली है — timetable.json में अपनी असली क्लास टाइमिंग भरिए, फिर मैं यहाँ पढ़कर सुनाऊँगा।',
        'gemini_on': 'Gemini AI चालू हो गया। जब मुझे जवाब नहीं पता होगा, मैं Gemini से पूछूँगा। आपकी key इसी डिवाइस पर रहती है।',
        'gemini_off': 'Gemini AI बंद हो गया। अब मैं सिर्फ़ मुफ़्त वेब सर्च इस्तेमाल करूँगा।',
        'gemini_no_key': 'Gemini चालू है, लेकिन इस डिवाइस पर कोई API key नहीं है। अपनी key PETER_GEMINI_API_KEY में या gemini_key.txt में डालिए (कभी शेयर नहीं होती)।',
        'offline_on': 'ऑफ़लाइन मोड चालू हो गया। अब मैं बिना इंटरनेट के, डिवाइस पर ही सुनूँगा।',
        'offline_off': 'ऑफ़लाइन मोड बंद हो गया। अब मैं Google speech recognition इस्तेमाल करूँगा।',
        'offline_no_model': 'ऑफ़लाइन मोड के लिए पहले Vosk मॉडल चाहिए — एक बार के डाउनलोड के लिए README देखिए। अभी Google recognition पर वापस जा रहा हूँ।',
        'sync_exported': 'Sync फाइल {path} में सहेज ली। इसे खुद अपने दूसरे डिवाइस पर ले जाइए (USB, केबल या फाइल भेजकर) और वहाँ sync import कहिए। कुछ भी कहीं अपलोड नहीं हुआ।',
        'sync_imported': '{path} से sync हो गया: {memory} यादें और {schedules} reminders मिल गए। कुछ भी कहीं अपलोड नहीं हुआ।',
        'sync_failed': 'माफ़ कीजिए, मैं ये sync फाइल पढ़ नहीं पाया।',
        'sync_how': 'कहिए: sync export — मैं एक फाइल सहेज दूँगा जिसे आप दूसरे डिवाइस पर ले जा सकते हैं। या: sync import <file>।',
        'vad_fallback': 'नोट: असली voice detection यहाँ इंस्टॉल नहीं है, इसलिए मैं आवाज़ की ज़ोर से अंदाज़ा लगा रहा हूँ। सही detection के लिए pip install webrtcvad चलाएँ।',
        'greet': '{part}, {name}. मैं {assistant} हूँ, आपका पर्सनल असिस्टेंट। मैं आपकी क्या मदद कर सकता हूँ?',
        'hello': '{part}, {name}. मैं आपकी क्या मदद कर सकता हूँ?',
        'wake_reply': 'जी, {name}?',
        'currency_result': '{amount} {src}, {converted} {dst} के बराबर है।',
        'recall_empty': "मुझे अभी कुछ याद नहीं है। 'याद रखो...' कहकर सिखाइए।",
        'recall_list': 'मुझे याद है: {items}।',
        'recall_one': 'आपका {label}, {value} है।',
        'help_intro': 'मैं ये सब कर सकता हूँ: {items}।',
        'brightness_needs_pkg': 'ब्राइटनेस बदलने के लिए screen-brightness-control पैकेज चाहिए, जो इंस्टॉल नहीं है।',
        'brightness_how': 'ब्राइटनेस कितनी रखूँ — जैसे, ब्राइटनेस 70 प्रतिशत, या ब्राइटनेस बढ़ाओ।',
        'brightness_set': 'ब्राइटनेस {target} प्रतिशत कर दी।',
        'brightness_fail': 'माफ़ कीजिए, इस कंप्यूटर पर ब्राइटनेस नहीं बदल पाया। ये Windows पर काम करता है।',
        'window_how': 'जैसे कहें: विंडो छोटी करो, Chrome पर जाओ, या विंडो बंद करो।',
        'window_unavailable': 'विंडो मैनेजमेंट इस कंप्यूटर पर उपलब्ध नहीं है। ये Windows पर काम करता है।',
        'window_not_found': 'मुझे कोई खुली विंडो नहीं मिली।',
        'window_minimised': 'विंडो छोटी कर दी।',
        'window_closed': 'विंडो बंद कर दी।',
        'window_switch_which': 'किस ऐप पर जाऊँ?',
        'window_app_not_found': 'मुझे {app} की विंडो नहीं मिली।',
        'window_switched': '{title} पर चला गया।',
        'window_fail': 'माफ़ कीजिए, इस कंप्यूटर पर विंडो नहीं संभाल पाया। ये Windows पर काम करता है।',
        'wifi_needs_windows': 'Wi-Fi स्थिति के लिए Windows (netsh) चाहिए। इस कंप्यूटर पर मैं जाँच नहीं सकता।',
        'wifi_signal': ' सिग्नल {signal} है।',
        'voice_needs_mode': 'आवाज़ बदलने के लिए वॉइस मोड चाहिए — टेक्स्ट मोड में कोई आवाज़ नहीं होती।',
        'stop_talking': 'ठीक है, मैं चुप हो जाता हूँ।',
        'dashboard_open': 'डैशबोर्ड खुल गया।',
        'dashboard_fail': 'माफ़ कीजिए, यहाँ डैशबोर्ड नहीं खुल पाया — इसके लिए स्क्रीन चाहिए। ये आपके Windows लैपटॉप पर काम करता है।',
        'search_google': 'Google पर {topic} खोज रहा हूँ।',
        'play_music': 'आपके म्यूज़िक से {song} बजा रहा हूँ।',
        'play_music_failed': 'आपके म्यूज़िक में {file} मिला, लेकिन मैं यहाँ से बजा नहीं पाया।',
        'play_youtube': 'YouTube पर {song} बजा रहा हूँ।',
        'screenshot_not_installed': 'स्क्रीनशॉट वाली सुविधा इंस्टॉल नहीं है।',
        'screenshot_saved': 'स्क्रीनशॉट सहेज लिया।',
        'volume_not_installed': 'वॉल्यूम वाली सुविधा इंस्टॉल नहीं है।',
        'volume_muted': 'वॉल्यूम बंद कर दिया।',
        'volume_up': 'वॉल्यूम बढ़ा दिया।',
        'volume_down': 'वॉल्यूम कम कर दिया।',
        'locking': 'स्क्रीन लॉक कर रहा हूँ।',
        'system_needs_psutil': 'सिस्टम स्थिति के लिए psutil पैकेज चाहिए, जो इंस्टॉल नहीं है।',
        'power_confirm': 'क्या आप सच में लैपटॉप {action} करना चाहते हैं? हाँ कहकर पुष्टि करें।',
        'power_doing': 'ठीक है, अभी {action} कर रहा हूँ। अलविदा, {name}।',
        'power_cancelled': 'ठीक है, रद्द कर दिया।',
        'did_you_mean': "क्या आपका मतलब '{suggestion}' था?",
        'contact_no_contact': 'माफ़ कीजिए, मुझे आपके contacts में {name} नहीं मिला।',
        'contact_which': 'मुझे एक से ज़्यादा मिले: {names}। कौन सा?',
        'contact_number_is': '{name} का नंबर {number} है।',
        'contacts_empty': 'आपकी contacts फ़ाइल खाली है — पहले contacts.json में नाम भरिए।',
        'contacts_how': 'पहले contacts.json में contact भरिए — contacts.example.json देखिए।',
        'sms_not_on_laptop': 'SMS फ़ोन वाली सुविधा है — ये लैपटॉप पर काम नहीं करती।',
        'expense_saved': '{amount} रुपये {note} के लिए सहेज लिए।',
        'expense_how': 'रकम बताइए — जैसे, खर्चा 100 चाय।',
        'expense_today': 'आज आपने {amount} रुपये खर्च किए।',
        'expense_month': 'इस महीने आपने {amount} रुपये खर्च किए, {count} खर्चों में।',
        'expense_summary': 'इस महीने: {amount} रुपये, {count} खर्चों में। {breakdown}',
        'expense_empty': 'अभी कोई खर्चा दर्ज नहीं है।',
        'expense_deleted': '{amount} रुपये {note} वाला खर्चा मिटा दिया।',
        'expense_delete_how': 'कौन सा खर्चा? जैसे कहें, delete expense 1।',
        'expense_not_found': 'मैं ये खर्चा नहीं पा सका।',
        'study_started': 'स्टडी मोड चालू — 25 मिनट ध्यान, फिर 5 मिनट का ब्रेक। शुभकामनाएँ!',
        'study_already': 'एक स्टडी सेशन पहले से चल रहा है।',
        'study_focus_done': '25 मिनट पूरे — शाबाश! अब 5 मिनट का ब्रेक लीजिए।',
        'study_break_done': 'ब्रेक खत्म — वापस पढ़ाई! एक और राउंड के लिए स्टडी मोड कहिए।',
        'study_today': 'आज आपने {count} फोकस सेशन पूरे किए।',
        'study_stopped': 'स्टडी मोड बंद कर दिया।',
        'deadline_saved': 'ठीक है, याद रखूँगा: {subject}, {date} को बाकी है।',
        'deadline_how': 'विषय और तारीख बताइए — जैसे, assignment dbms 10 december yaad rakhna।',
        'deadlines_empty': 'आपकी कोई deadline सहेजी नहीं है।',
        'deadlines_list': 'आपकी deadlines: {items}।',
        'exam_set': 'परीक्षा सहेज ली: {subject}, {date} को।',
        'exam_countdown': 'आपकी {subject} परीक्षा {date} को है, {days} दिन बाकी हैं।',
        'exam_countdown_today': 'आपकी {subject} परीक्षा आज है!',
        'exam_none': 'अभी कोई परीक्षा तारीख सहेजी नहीं है। जैसे कहें, exam on 15 january।',
        'briefing_deadlines': 'आने वाली deadlines: {items}।',
        'briefing_no_deadlines': 'कोई deadline आने वाली नहीं है।',
        'dashboard_web_open': 'वेब डैशबोर्ड {url} पर चल रहा है। ब्राउज़र में खोलिए।',
        'hotword_on': "वेक वर्ड चालू है — 'Hey Peter' कहिए और मैं सुनूँगा।",
        'hotword_off': 'वेक वर्ड बंद है।',
        'hotword_no_model': 'वेक वर्ड के लिए पहले हॉटवर्ड मॉडल चाहिए — ट्रेनिंग के लिए README देखिए। अभी सामान्य सुनने पर वापस जा रहा हूँ।',
        'hotword_model_found': "हॉटवर्ड मॉडल लोड हो गया — मैं 'Hey Peter' सुनूँगा।",
        'piper_on': 'Piper आवाज़ चालू है — अब मैं प्राकृतिक हिंदी आवाज़ में बोलूँगा।',
        'piper_off': 'Piper आवाज़ बंद है — वापस सामान्य आवाज़ पर।',
        'piper_no_model': 'Piper के लिए पहले उसका वॉइस मॉडल चाहिए — एक बार के डाउनलोड के लिए README देखिए।',
        'voice_enroll_start': "मैं आपकी आवाज़ सीखूँगा। जब मैं कहूँ, 'Hey Peter' तीन बार कहिए।",
        'voice_enroll_say': "'Hey Peter' कहिए — सैंपल {n} of 3।",
        'voice_enroll_done': 'हो गया — मैंने आपकी आवाज़ सीख ली। अब संवेदनशील कामों से पहले जाँच होगी कि आप ही हैं।',
        'voice_enroll_failed': 'माफ़ कीजिए, मैं आपकी आवाज़ सीख नहीं पाया। शांत जगह पर दोबारा कोशिश कीजिए।',
        'voice_no_model': 'आवाज़ जाँच के लिए पहले स्पीकर मॉडल चाहिए — एक बार के डाउनलोड के लिए README देखिए। इसकी जगह आपका PIN इस्तेमाल कर रहा हूँ।',
        'voice_not_you': 'ये आपकी आवाज़ नहीं लगती, इसलिए मैं ये नहीं करूँगा।',
        'voice_check_failed': 'माफ़ कीजिए, अभी आपकी आवाज़ जाँच नहीं पाया।',
        'voice_not_enrolled': "आपकी आवाज़ अभी सीखी नहीं है। पहले 'learn my voice' कहिए।",
        'voice_enroll_text_mode': 'आवाज़ सीखने के लिए वॉइस मोड चाहिए — टेक्स्ट मोड में मैं आपको सुन नहीं सकता।',
        'lang_set': 'भाषा {language} कर दी।',
        'lang_unknown': 'माफ़ कीजिए, मुझे ये भाषा नहीं आती। Hindi, English या Bhojpuri आज़माएँ।',
        'sms_read_fail': 'माफ़ कीजिए, मैं मैसेज पढ़ नहीं पाया। Termux:API को SMS की अनुमति दीजिए।',
        'sms_none': 'कोई नया मैसेज नहीं है।',
        'sms_from': '{sender} का मैसेज:',
        'sms_reply_how': 'किसको जवाब दूँ? पहले कोई मैसेज पढ़िए — जैसे कहें, मेरे message padho।',
        'sms_sent': 'मैसेज भेज दिया।',
        'sms_send_failed': 'माफ़ कीजिए, मैं मैसेज भेज नहीं पाया: {error}।',
        # v3.4.0
        'train_no_key': 'ट्रेन स्टेटस के लिए API key चाहिए। train_key.txt में key डालिए (railwayapi.com से फ्री key मिलती है) या PETER_TRAIN_API_KEY सेट कीजिए, फिर दोबारा पूछिए।',
        'train_my_train_empty': 'आपकी ट्रेन अभी सहेजी नहीं है। कहिए: my train PNR और फिर अपना 10 अंकों का PNR, या my train और फिर ट्रेन नंबर।',
        'train_pnr_saved': 'सहेज लिया। आपकी ट्रेन का PNR {pnr} है।',
        'train_no_saved': 'सहेज लिया। आपकी ट्रेन का नंबर {train_no} है।',
        'train_set_how': 'कहिए: my train PNR और फिर अपना 10 अंकों का PNR, या my train और फिर ट्रेन नंबर।',
        'train_status': 'PNR {pnr} की ट्रेन स्टेटस: {lines}।',
        'train_live': 'लाइव स्टेटस: {lines}।',
        'train_fail': 'माफ़ कीजिए, अभी ट्रेन स्टेटस नहीं ला पाया। सर्वर में दिक्कत हो सकती है — थोड़ी देर में फिर पूछिए।',
        'train_no_pnr': 'PNR अभी सहेजा नहीं है। कहिए: my train PNR और फिर अपना 10 अंकों का PNR।',
        'train_no_train': 'ट्रेन नंबर अभी सहेजा नहीं है। कहिए: my train और फिर ट्रेन नंबर।',
        'quiz_no_bank': 'मेरे पास {subject} के सवाल अभी नहीं हैं। मेरे पास ये हैं: {subjects}।',
        'quiz_how': 'कहिए: quiz me on DBMS — मैं एक-एक करके सवाल पूछूँगा। मेरे पास ये विषय हैं: {subjects}।',
        'quiz_question': 'सवाल {number} / {total}: {question} {options}।',
        'quiz_correct': 'सही जवाब!',
        'quiz_wrong': 'गलत। सही जवाब है: {answer}।',
        'quiz_done': 'क्विज़ खत्म! आपका स्कोर: {score}।',
        'quiz_stopped': 'क्विज़ रुक गई। आपका स्कोर था: {score}।',
        'quiz_make_how': 'नया विषय जोड़ने के लिए quiz/{subject}.json फाइल बनाइए — DBMS वाली फाइल जैसा, हर सवाल में q, चार options और answer नंबर चाहिए। README देखिए।',
        'quiz_no_answer': 'जवाब सुनाई नहीं दिया — a, b, c या d कहिए, या जवाब ही बोलिए।',
        'ocr_no_tesseract': 'फोटो पढ़ने के लिए Tesseract चाहिए। फोन पर चलाइए: pkg install tesseract। फिर दोबारा पूछिए।',
        'ocr_no_photo': 'मुझे कोई फोटो नहीं मिली। कहिए: read this photo, या फाइल का नाम बताइए।',
        'ocr_result': 'फोटो में लिखा है: {text}। ट्रांसलेट करने के लिए कहिए: translate it।',
        'ocr_empty': 'इस फोटो में कोई अक्षर पढ़ नहीं पाया। साफ़ रोशनी वाली साफ़ फोटो आज़माइए।',
        'ocr_translate_no_text': 'अभी कोई फोटो वाला टेक्स्ट नहीं है जिसे ट्रांसलेट करूँ। पहले फोटो पढ़वाइए।',
        'ocr_translated': 'अनुवाद: {text}।',
        'sos_no_contact': 'इमरजेंसी कॉन्टैक्ट अभी सहेजा नहीं है। कहिए: emergency contact और फिर नाम और नंबर।',
        'sos_contact_saved': 'इमरजेंसी कॉन्टैक्ट सहेज लिया: {name}, {number}।',
        'sos_contact_how': 'कहिए: emergency contact और फिर नाम और 10 अंकों का नंबर — जैसे: emergency contact mom 1111111111।',
        'sos_confirm': 'क्या {name} को आपकी लोकेशन के साथ इमरजेंसी SMS भेजूँ? भेजने के लिए yes कहिए, रद्द करने के लिए no।',
        'sos_sent': '{name} को इमरजेंसी SMS भेज दिया।',
        'sos_cancelled': 'ठीक है, मैंने कुछ नहीं भेजा।',
        'sos_no_location': 'आपकी लोकेशन नहीं मिली, इसलिए SMS बिना लोकेशन के जाएगा।',
        'sos_not_on_laptop': 'इमरजेंसी SMS के लिए फोन चाहिए — लैपटॉप में SMS या GPS नहीं है। फोन पर कहिए: emergency।',
        'sos_no_sms': 'SMS नहीं भेज पाया। जाँचिए कि इस डिवाइस से मैसेज भेजा जा सकता है।',
        'alarm_daily_set': 'रोज़ का अलार्म {time} पर लग गया। हर दिन {time} पर जगाऊँगा।',
        'alarm_daily_list': 'आपके रोज़ के अलार्म: {items}।',
        'alarm_daily_empty': 'आपके कोई रोज़ के अलार्म नहीं लगे हैं।',
        'alarm_daily_cancelled': '{time} वाला रोज़ का अलार्म बंद कर दिया।',
        'alarm_daily_none': '{time} पर कोई रोज़ का अलार्म नहीं है।',
        'alarm_snooze_none': 'अभी स्नूज़ करने के लिए कुछ नहीं है।',
        'alarm_daily_how': 'कहिए: roz subah 7 baje alarm — मैं हर दिन 7 बजे जगाऊँगा।',
        'habit_added': 'आदत जोड़ दी: {name}।',
        'habit_exists': '{name} पहले से आपकी आदतों में है।',
        'habit_how': 'कहिए: habit exercise add karo, या: aaj exercise ho gaya।',
        'habit_done': 'हो गया! आज के लिए {name} पूरा हुआ। आपकी स्ट्रीक {streak} दिन की है।',
        'habit_unknown': 'मेरे पास {name} नाम की कोई आदत नहीं है। आदतें देखने के लिए कहिए: habit list।',
        'habit_streak': '{name}: लगातार {streak} दिन।',
        'habit_streaks': 'आपकी स्ट्रीक: {items}।',
        'habit_streaks_empty': 'अभी कोई आदत नहीं है। कहिए: habit exercise add karo।',
        'habit_list': 'आपकी आदतें: {items}।',
        'habit_list_empty': 'अभी कोई आदत नहीं है। कहिए: habit exercise add karo।',
        'diary_summary': 'आज की डायरी: {parts}।',
        'diary_empty': 'आज की डायरी में अभी कुछ नहीं है — न खर्चा, न पढ़ाई, न आदत पूरी। दिन अभी बाकी है!',
        'nudges_on': 'प्रोएक्टिव nudges ऑन हैं। चलते रहते मैं क्लास, डेडलाइन और एग्ज़ाम के बारे में याद दिलाऊँगा।',
        'nudges_off': 'प्रोएक्टिव nudges बंद हैं।',
        'nudge_exam_tomorrow': 'कल {subject} का एग्ज़ाम है — आज रिवाइज़ कर लो!',
        'nudge_exam_today': 'आज {subject} का एग्ज़ाम है — all the best!',
        'nudge_class_soon': '{subject} की क्लास {minutes} मिनट में है।',
        'nudge_deadline_today': 'आज {subject} की डेडलाइन है!',
        'nudge_deadline_soon': '{subject} की डेडलाइन {days} दिन में है।',
        'telegram_no_token': 'Telegram के लिए पहले bot token चाहिए। telegram_token.txt में डालिए या PETER_TELEGRAM_TOKEN सेट कीजिए — BotFather से नया bot बनाइए, अपना @alex_bot नहीं।',
        'telegram_started': 'Peter अब Telegram पर भी है। Bot को मैसेज कीजिए, मैं वहाँ जवाब दूँगा।',
        'telegram_stopped': 'Telegram बंद है।',
        'youtube_no_key': 'YouTube stats के लिए API key चाहिए। youtube_key.txt में डालिए (Google Cloud Console से फ्री key) या PETER_YOUTUBE_API_KEY सेट कीजिए।',
        'youtube_stats': '{title}: {subscribers} सब्सक्राइबर, {views} व्यूज़, {videos} वीडियो।',
        'youtube_stats_hidden': '{title}: {views} व्यूज़, {videos} वीडियो। सब्सक्राइबर संख्या छिपी हुई है।',
        'youtube_fail': 'माफ़ कीजिए, अभी आपके चैनल के stats नहीं ला पाया।',
        'gmail_no_creds': 'Gmail के लिए पहले app password चाहिए। gmail_creds.json में अपनी ईमेल और app password डालिए — app password बनाने का तरीका README में है।',
        'gmail_unread': 'आपके {count} unread ईमेल हैं।',
        'gmail_none': 'कोई unread ईमेल नहीं है। इनबॉक्स खाली!',
        'gmail_latest': 'ताज़ा unread: {items}।',
        'gmail_fail': 'माफ़ कीजिए, अभी Gmail नहीं देख पाया। इंटरनेट और app password जाँचिए।',
        'battery_saver_on': 'बैटरी सेवर ऑन है: wake word बंद, nudges बंद, और मैं छोटे जवाब दूँगा।',
        'battery_saver_off': 'बैटरी सेवर बंद है।',
        'battery_saver_low': 'बैटरी {percent} प्रतिशत है। क्या बैटरी सेवर ऑन कर दूँ?',
        'battery_saver_status': 'बैटरी सेवर {state} है।',
        'followup_remembered': 'ठीक है, मैं याद रखूँगा कि {topic}।',
        'followup_no_topic': 'इस बातचीत में याद रखने के लिए अभी कुछ नहीं है।',
        'followup_no_last': 'आगे बढ़ने के लिए अभी कुछ नहीं है — पहले मुझसे कुछ पूछिए।',
        'quiz_which_subject': 'किस विषय पर? DBMS, Networks या Python कहिए।',
        'quiz_subjects': 'मेरे पास इन विषयों के क्विज़ हैं: {subjects}।',
        'ocr_failed': 'माफ़ कीजिए, ये फोटो पढ़ नहीं पाया। साफ़ फोटो आज़माइए।',
        'translate_fail': 'माफ़ कीजिए, अनुवाद नहीं हो पाया। थोड़ी देर में फिर कोशिश कीजिए।',
        'sos_contact_failed': 'माफ़ कीजिए, ये कॉन्टैक्ट सहेज नहीं पाया। नाम और 10 अंकों का नंबर कहिए।',
        'snooze_set': 'ठीक है, {label} बाद फिर याद दिलाऊँगा।',
        'snooze_fired': 'फिर से याद दिला रहा हूँ: {text}।',
        'snooze_none': 'अभी स्नूज़ करने के लिए कुछ नहीं है।',
        'diary_expenses': '{count} खर्चों में {total} रुपये खर्च हुए',
        'diary_study': '{count} फोकस सेशन',
        'diary_habits': 'आदतें पूरी हुईं: {items}',
        'diary_reminders': '{count} रिमाइंडर बजे',
        'diary_deadlines': 'जल्द की डेडलाइन: {items}',
        # v3.8.0 (Worker E) — extra small skills (same set as laptop peter/extras.py)
        'password_generated': 'ये रहा नया {length} अक्षर का पासवर्ड — मैं इसे सिर्फ एक बार दिखा रहा हूँ, सहेजूँगा नहीं।',
        'password_how': 'जैसे कहें: generate a password, या generate a password 16।',
        'coin_heads': 'चित!',
        'coin_tails': 'पट!',
        'dice_result': 'पासा {value} आया।',
        'dice_result_many': 'पासे {values} आए — कुल {total}।',
        'dice_how': 'जैसे कहें: roll a dice, या roll 3 dice।',
        'random_number': '{low} से {high} के बीच एक रैंडम नंबर {value} है।',
        'random_number_how': 'जैसे कहें: random number between 1 and 100।',
        'random_choice': 'मैं {choice} चुनता हूँ।',
        'random_choice_how': 'जैसे कहें: pick between tea and coffee।',
        'random_fact': 'एक रोचक तथ्य: {fact}',
        'stopwatch_started': 'स्टॉपवॉच शुरू हो गई।',
        'stopwatch_already': 'स्टॉपवॉच पहले से चल रही है।',
        'stopwatch_stopped': 'स्टॉपवॉच {elapsed} पर रुकी।',
        'stopwatch_status': 'स्टॉपवॉच: अभी तक {elapsed}।',
        'stopwatch_not_running': 'स्टॉपवॉच चल नहीं रही है। कहें: start stopwatch।',
        'stopwatch_reset': 'स्टॉपवॉच रीसेट हो गई।',
        'stopwatch_how': 'कहें: start stopwatch, stop stopwatch, या reset stopwatch।',
        'days_until_future': '{date} तक {days} दिन बाकी हैं।',
        'days_until_today': 'वो आज ही है!',
        'days_until_past': 'वो {days} दिन पहले था, {date} को।',
        'days_between': '{date1} से {date2} के बीच {days} दिन हैं।',
        'days_until_how': 'जैसे कहें: how many days until 25 december।',
        'time_in_city': '{city} में अभी {time} बजे हैं, {date} है।',
        'time_city_unknown': 'माफ़ कीजिए, मुझे {city} का टाइम ज़ोन नहीं पता।',
        'time_city_how': 'जैसे कहें: time in London।',
        'time_zone_unavailable': 'माफ़ कीजिए, इस डिवाइस पर टाइम ज़ोन डेटा नहीं है।',
        'bmi_result': 'आपका BMI {bmi} है — {category}।',
        'bmi_underweight': 'कम वज़न',
        'bmi_normal': 'सामान्य',
        'bmi_overweight': 'ज़्यादा वज़न',
        'bmi_obese': 'मोटापा',
        'bmi_how': 'जैसे कहें: BMI 70 kg 175 cm।',
        'palindrome_yes': '{word} एक पैलिंड्रोम है।',
        'palindrome_no': '{word} पैलिंड्रोम नहीं है।',
        'palindrome_how': 'जैसे कहें: palindrome madam।',
        'word_count_result': '"{text}" में {words} शब्द और {chars} अक्षर हैं।',
        'word_count_one': '"{text}" में 1 शब्द और {chars} अक्षर हैं।',
        'word_count_how': 'जैसे कहें: word count hello world।',
        'even_result': '{number} सम है।',
        'odd_result': '{number} विषम है।',
        'even_odd_how': 'जैसे कहें: 42 even or odd।',
        'prime_yes': '{number} एक अभाज्य संख्या है।',
        'prime_no': '{number} अभाज्य संख्या नहीं है।',
        'prime_too_big': 'ये नंबर मेरे लिए बहुत बड़ा है — छोटा नंबर आज़माएँ।',
        'prime_how': 'जैसे कहें: is 17 a prime number।',
        'interest_result': 'साधारण ब्याज {interest} है। कुल रकम: {total}।',
        'compound_result': 'चक्रवृद्धि ब्याज {interest} है। कुल रकम: {total}।',
        'interest_how': 'जैसे कहें: simple interest 10000 at 5 percent for 2 years।',
        'emi_result': 'EMI {emi} प्रति माह है। कुल ब्याज: {interest}, कुल भुगतान: {total}।',
        'emi_how': 'जैसे कहें: EMI 500000 at 10 percent for 5 years।',
        'percent_of': '{value} का {percent} प्रतिशत {result} है।',
        'percent_is': '{part}, {whole} का {percent} प्रतिशत है।',
        'percent_change': '{old} से {new} तक {percent} प्रतिशत {direction} है।',
        'percent_increase': 'बढ़ोतरी',
        'percent_decrease': 'कमी',
        'percentage_how': 'जैसे कहें: 20 percent of 500, या 50 is what percent of 200।',
        'age_result': 'उम्र {years} साल, {months} महीने और {days} दिन है।',
        'age_future': 'वो तारीख आने वाले समय में है।',
        'age_how': 'जैसे कहें: how old am I born 15 August 2010।',
        'temp_result': '{value} {src}, {result} {dst} के बराबर है।',
        'temp_how': 'जैसे कहें: 30 celsius to fahrenheit।',
        'ascii_of': '{char} का ASCII कोड {code} है।',
        'char_of': '{code} नंबर का अक्षर {char} है।',
        'ascii_range': 'मैं सिर्फ 32 से 126 तक के अक्षर बता सकता हूँ।',
        'ascii_how': 'जैसे कहें: ASCII of A, या ASCII 65।',
        'leap_yes': '{year} लीप वर्ष है।',
        'leap_no': '{year} लीप वर्ष नहीं है।',
        'leap_how': 'जैसे कहें: is 2028 a leap year।',
        'days_in_month': '{month} {year} में {days} दिन हैं।',
        'days_in_month_how': 'जैसे कहें: how many days in February 2028।',
        'square_result': '{number} का वर्ग {result} है।',
        'cube_result': '{number} का घन {result} है।',
        'sqrt_result': '{number} का वर्गमूल {result} है।',
        'cbrt_result': '{number} का घनमूल {result} है।',
        'sqrt_negative': 'ऋणात्मक संख्या का वास्तविक वर्गमूल नहीं होता।',
        'power_how': 'जैसे कहें: square root of 144, या cube of 5।',
        'tip_result': 'टिप {tip} है। कुल: {total}।',
        'tip_how': 'जैसे कहें: tip 15 percent on 500।',
        'weekday_result': '{date}, {day} है।',
        'weekday_how': 'जैसे कहें: what day is 15 August 2027।',
    },
    "en": {
        'greeting': '{part}, {name}. I am Peter, your phone assistant. How can I help you?',
        'goodbye': 'Goodbye, {name}. Have a great day.',
        'goodbye_short': 'Goodbye, {name}.',
        'unknown': 'Sorry, I did not understand that. Try asking for the time, or say open YouTube.',
        'unknown_examples': "I still did not get that. Try one of these: 'what is the time', 'weather in Example Town', 'kharcha 100 chai', or 'what can you do'.",
        'unknown_alternative': "I am not getting this by voice. You can type it instead, say 'what can you do' to hear what I can do, or open the dashboard.",
        'routine_learned': 'Okay, I will learn your routine. So far: {patterns}.',
        'routine_no_history': 'There is no history to learn from yet. Use Peter for a while, then ask again.',
        'routine_patterns': "Here is what I have learned about your routine: {patterns}.",
        'routine_none': "I have not learned anything about your routine yet. Say 'learn my routine' to turn it on.",
        'routine_forgotten': 'Done — I forgot your routine patterns.',
        'data_kept': 'Here is what I keep about you, all on this device: {items}.',
        'wipe_confirm': "This will delete everything I know about you — what you taught me, your history, expenses, habits and reminders. Your notes and timetable stay. Say 'yes, delete everything' to confirm, or anything else to cancel.",
        'wipe_done': 'Done. I deleted: {deleted}.',
        'wipe_nothing': 'Nothing to delete — I was not keeping any of that.',
        'could_not_understand': 'Sorry, I could not understand the recording. Please try again.',
        'could_not_record': 'Sorry, I could not record. Check the microphone permission.',
        'no_internet': 'Sorry, I could not reach the internet. Voice recognition needs internet.',
        'speech_not_installed': 'Speech recognition is not installed. Run pip install -r android/requirements.txt first.',
        'flac_missing': 'FLAC is missing — run `pkg install flac` in Termux, then try again.',
        'listening': 'Listening... speak — I will keep listening as long as you talk.',
        'listening_fixed': 'Listening... (speak now, recording {seconds} seconds)',
        'time_is': 'It is {time}.',
        'date_is': 'Today is {date}.',
        'weather_is': 'In {city}, the weather is {condition}.',
        'weather_fail': 'Sorry, I could not get the weather for {city}.',
        'weather_unreachable': 'Sorry, I could not reach the weather service.',
        'voice_needs_api': 'Voice needs Termux:API. Please install it from F-Droid and allow the microphone permission.',
        'went_wrong': 'Sorry, something went wrong. Please try again.',
        'answer_is': 'The answer is {answer}.',
        'cannot_calculate': 'Sorry, I could not calculate that.',
        'calculate_what': 'What should I calculate?',
        'from_web': 'From the web: {answer}',
        'from_gemini': 'From Gemini AI: {answer}',
        'from_llm': 'From on-device AI: {answer}',
        'llm_on': 'On-device AI is on. When I do not know an answer, I will ask the small AI model on this device — nothing leaves the device.',
        'llm_off': 'On-device AI is off.',
        'llm_no_model': 'On-device AI needs its model first — see the README for the one-time download (about 1 GB). Until then I will use the web search.',
        'llm_status_on': 'On-device AI is on. Model: {model}.',
        'llm_status_off': 'On-device AI is off. Model: {model}.',
        'brain_found': 'From your notes ({sources}): {answer}',
        'brain_empty': 'I did not find anything about {topic} in your notes.',
        'brain_how': 'Tell me what to look up in your notes — for example: mere notes me DBMS kya hai.',
        'brain_indexed': 'Your notes are indexed: {chunks} pieces from {files} files.',
        'brain_scanned_pdf': "Note: {files} looked like scanned images with no text, so I could not read them.",
        'brain_no_files': 'I have no notes to search yet. Put .txt, .md or .pdf files in {folder} and say: rebuild my notes.',
        'introduce': 'I am Peter, your personal voice assistant on this phone. I was built for {name}.',
        'thanks': 'You are welcome, sir.',
        'dont_know_about_user': "Sorry, I don't know that about Alex.",
        'timer_how_long': 'For how long? Say, for example, set a timer for 5 minutes.',
        'timer_set': 'Timer set for {label}. I will tell you when it finishes.',
        'timer_finished': 'Timer finished — {label}.',
        'alarm_set': 'Alarm set for {time}. I will wake you then.',
        'alarm_fired': 'Alarm — it is {time}. Time to wake up!',
        'alarm_how': 'At what time? Say, for example, set an alarm for 7 am.',
        'news_fail': 'Sorry, I could not fetch the news right now. Check your internet and try again.',
        'news_empty': 'Sorry, I could not fetch the news right now.',
        'news_headlines': 'Here are the latest headlines: {titles}.',
        'convert_cannot': 'Sorry, I cannot convert {src} to {dst}.',
        'convert_result': '{value} {src} is {result} {dst}.',
        'convert_how': 'Tell me what to convert — for example, convert 5 km to miles, or convert 100 usd to inr.',
        'convert_unreachable': 'Sorry, I could not reach the currency service right now.',
        'convert_no_rate': 'Sorry, I do not know the rate for {dst}.',
        'dictionary_fail': 'Sorry, I could not look up {word} right now.',
        'dictionary_none': 'Sorry, I could not find a definition for {word}.',
        'dictionary_result': '{word}: {definition}',
        'jokes_not_installed': 'The jokes feature is not installed.',
        'open_file_not_found': 'Sorry, I could not find a file named {name} in Downloads, Documents or DCIM.',
        'opening': 'Opening {name}.',
        'open_file_failed': 'Found it at {path}, but I could not open it here ({error}).',
        'clipboard_copied': 'Copied to the clipboard.',
        'clipboard_copy_failed': 'I could not copy that ({error}).',
        'clipboard_read_failed': 'I could not read the clipboard ({error}).',
        'clipboard_is': 'Your clipboard says: {text}',
        'clipboard_empty': 'Your clipboard is empty.',
        'remember_how': 'Tell me what to remember — for example, remember that my favourite colour is blue.',
        'remember_saved': 'Okay, I will remember that your {label} is {value}.',
        'remember_failed': 'Sorry, I could not save that.',
        'history_empty': 'No history yet. Give me a command first.',
        'history_list': 'Your recent commands: {items}.',
        'reminder_how': 'Say, for example: remind me every day at 7 am to study.',
        'reminder_saved': 'Okay, I will remind you every day at {when} to {task} — while I am running.',
        'reminder_save_failed': 'Sorry, I could not save that reminder.',
        'reminders_empty': 'You have no daily reminders set.',
        'reminders_list': 'Your daily reminders: {items}.',
        'notes_not_found': 'I did not find {word} in your notes.',
        'notes_found': 'Found {count} note(s) with {word}: {items}.',
        'battery_ann_on': 'Battery announcements on. I will tell you the time and battery level every hour while I am running.',
        'battery_ann_already': 'Battery announcements are already on.',
        'battery_ann_off': 'Battery announcements off.',
        'remind_how': 'Say it like this: remind me in 5 minutes to call mom. How long, and what should I remind you about?',
        'remind_set': 'Okay, I will remind you in {minutes} minutes to {text}. Keep Peter running — reminders only work while I am open.',
        'reminder_fired': 'Reminder: {text}',
        'open_failed': 'Sorry, I could not open {name}: {error}',
        'open_unknown': 'Sorry, I do not know how to open that yet.',
        'open_api_missing': 'Sorry, I could not open {name}. Termux:API may not be installed — it comes from F-Droid.',
        'search_ask': 'What should I search for?',
        'play_ask': 'What should I play?',
        'wiki_ask': 'What should I look up on Wikipedia?',
        'wiki_not_found': 'Sorry, I could not find anything about {topic}.',
        'note_ask': 'What should I write down?',
        'note_saved': 'Note saved.',
        'file_ask': 'Which file should I open?',
        'copy_ask': 'What should I copy to the clipboard?',
        'call_ask': 'What number should I call?',
        'call_no_number': 'Sorry, I did not get a valid number.',
        'call_opening': 'Opening the dialler for {number}. Press Call when ready.',
        'call_failed': 'Sorry, I could not open the dialler: {error}',
        'sms_ask_number': 'What number should I text?',
        'sms_no_number': 'Sorry, I did not get a valid number.',
        'sms_ask_text': 'What should the message say?',
        'sms_opening': 'Message ready for {number}. Press Send in the Messages app.',
        'sms_failed': 'Sorry, I could not open Messages: {error}',
        'flashlight_ask': 'Should the flashlight be on or off?',
        'flashlight_same': 'Okay, leaving the flashlight as it is.',
        'flashlight_set': 'Flashlight {action}.',
        'flashlight_fail': 'Sorry, the flashlight did not work. Termux:API may not be installed or allowed: {error}',
        'volume_read_fail': 'Sorry, I could not read the volume. Termux:API may not be installed or allowed.',
        'volume_parse_fail': 'Sorry, I could not understand the volume levels.',
        'volume_how': 'Say volume up, volume down, or mute.',
        'volume_set': 'Volume set to {level} out of {maximum}.',
        'volume_set_fail': 'Sorry, I could not set the volume: {error}',
        'battery_read_fail': 'Sorry, I could not read the battery. Termux:API may not be installed or allowed.',
        'battery_parse_fail': 'Sorry, I could not understand the battery information.',
        'battery_no_level': 'Sorry, I could not read the battery level.',
        'battery_is': 'Battery is at {percent} percent{extra}.',
        'system_status': 'System status: {parts}.',
        'ip_is': 'Your public IP address is {ip}.',
        'ip_fail': 'Sorry, I could not find your IP address.',
        'draft_topic_ask': 'What is the post about?',
        'draft_app_ask': 'Which app — Instagram, Facebook or WhatsApp?',
        'draft_saved': 'Draft saved for {app}. I opened {app} — copy the draft from post-draft.txt and post it yourself. I cannot press Post for you.',
        'link_ask': 'Which link should I check? Paste it or say it.',
        'link_no_link': 'I did not get a link to check.',
        'link_verdict': '{verdict} — link safety check (rule-based only, I did not open the link).',
        'link_reasons': 'Reasons: {reasons}.',
        'link_safe_note': 'It looks okay, but stay careful — this check is not a 100 percent guarantee.',
        'link_danger_note': 'Do not open it, and never share OTP or passwords there.',
        'phone_security_intro': 'Phone security check:',
        'phone_security_note': 'For the things I could not check, look in Settings or the Play Store yourself.',
        'password_ask': 'What is the password? I will only rate it — I never store or send it.',
        'password_strength': 'Password strength: {label}, {score} out of 5.',
        'password_tips': 'Tips: {tips}.',
        'password_private': 'I did not store or send your password anywhere.',
        'malware_not_found': 'I could not find {target}. Give me a file or folder path on the phone.',
        'malware_no_apk': 'No APK files found in {folder}.',
        'malware_scanned': 'Scanned {count} app file(s) in {folder}.',
        'malware_suspicious': '{name}: SUSPICIOUS — {reasons}.',
        'malware_safe': '{name}: SAFE.',
        'malware_suspicious_note': '{count} suspicious file(s) — do not install them. This is a basic check, not a full antivirus: real protection is Google Play Protect plus installing only from the Play Store.',
        'malware_safe_note': 'Nothing suspicious found — but this is only a basic check, not a full antivirus.',
        'photo_saved': 'Photo saved to {path}.',
        'photo_failed': 'I could not take a photo ({error}). Allow camera permission for Termux:API and try again.',
        'location_failed': 'I could not get your location ({error}). Turn on GPS and allow location permission for Termux:API.',
        'location_is': 'You are at latitude {latitude}, longitude {longitude}.',
        'location_parse_fail': 'I got a location reply I could not understand.',
        'vibrate_needs_api': 'Vibration needs Termux:API, which is not available here.',
        'vibrating': 'Vibrating.',
        'whatsapp_no_number': 'Which number should I open on WhatsApp? Say, for example, whatsapp 9876543210 hello.',
        'whatsapp_opened': 'Opened a WhatsApp chat with {number}. Type your message and press send yourself — I never send messages for you.',
        'whatsapp_failed': 'I could not open WhatsApp ({error}).',
        'upi_how': 'Tell me the amount and who to pay — for example, pay 500 to mom.',
        'upi_no_payee': 'I do not have a UPI ID for {recipient}. Save it first with: save payee {recipient} name@bank.',
        'upi_confirm': 'Pay {amount} rupees to {recipient} ({upi_id})? Say yes to open your UPI app.',
        'upi_confirm_big': 'This is above 1000 rupees — {amount} rupees to {recipient}. Are you sure? Say yes to continue.',
        'upi_cancelled': 'Okay, payment cancelled. I did not open anything.',
        'upi_opened': 'Opened your UPI app to pay {amount} rupees to {recipient}. Complete the payment inside the app with your own UPI PIN — I never ask for or handle your UPI PIN, and I cannot send money myself.',
        'upi_open_failed': 'I could not open the payment link ({error}). The link was: {link} — I never ask for or handle your UPI PIN; open the link in your UPI app yourself if you still want to pay.',
        'payee_how': 'Say: save payee <name> <upi-id>. For example: save payee mom mom@okhdfcbank.',
        'payee_bad_id': '{upi_id} does not look like a UPI ID — it must contain @, like name@okhdfcbank.',
        'payee_saved': 'Saved {name} as {upi_id} on this phone only. I never upload payees anywhere.',
        'payee_failed': 'Sorry, I could not save that payee.',
        'directions_ask': 'Directions to where?',
        'directions_opening': 'Opening directions to {place}.',
        'directions_failed': 'I could not open directions ({error}).',
        'translate_how': 'Say, for example: translate hello to Hindi.',
        'translate_unknown_lang': 'Sorry, I do not know the language {language}. Try Hindi, Spanish or French.',
        'translate_unreachable': 'Sorry, I could not reach the translation service right now.',
        'translate_busy': 'Sorry, the translation service is busy right now. Try again later.',
        'translate_result': 'In {language}: {text}',
        'cricket_fail': 'Sorry, I could not fetch the cricket scores right now.',
        'cricket_empty': 'Sorry, there are no live cricket scores right now.',
        'cricket_scores': 'Live cricket scores: {titles}.',
        'wifi_fail': 'I could not check the Wi-Fi status ({error}).',
        'wifi_not_connected': 'You do not seem to be connected to Wi-Fi.',
        'wifi_on': 'You are on Wi-Fi {ssid}.',
        'speed_fail': 'Sorry, I could not measure your internet speed. Check your connection.',
        'speed_result': 'Your download speed is about {speed}.',
        'speed_ping': ' Ping is {ping} milliseconds.',
        'wallpaper_changed': 'Wallpaper changed to {name}.',
        'wallpaper_failed': 'I could not set the wallpaper ({error}).',
        'wallpaper_none': 'I did not find any wallpaper images. Put some JPG or PNG images in the Wallpapers folder in your DCIM or Pictures folder first.',
        'voice_change_unavailable': 'Voice changing is not available here — Termux:API could not list any TTS engines.',
        'voice_change_failed': 'I could not switch to the voice {engine}. Keeping the current voice.',
        'voice_changed': 'Voice changed to {engine}.',
        'lock_explain': 'I cannot lock the screen from Termux — Android only allows the power button or a device-admin app to do that. Please press the power button.',
        'poweroff_explain': 'I cannot switch the phone off — Android does not let any normal app do that without root. Please hold the power button.',
        'pin_ask': 'Please tell me your PIN to continue.',
        'pin_wrong': 'Wrong PIN. Please try again.',
        'pin_wrong_3x': 'Wrong PIN three times. Cancelled.',
        'good_morning': 'Good morning, {name}. It is {time} on {date}. {weather} {news} {reminders} {classes} {deadlines}',
        'briefing': 'Here is your briefing, {name}. It is {time} on {date}. {weather} {news} {reminders} {classes} {deadlines}',
        'briefing_weather': 'In {city}, the weather is {condition}.',
        'briefing_weather_fail': 'I could not get the weather.',
        'briefing_news': 'Top headlines: {titles}.',
        'briefing_news_fail': 'No news right now.',
        'briefing_reminders': 'Your reminders today: {items}.',
        'briefing_no_reminders': 'You have no reminders today.',
        'briefing_classes': 'Your classes today: {items}.',
        'briefing_no_classes': 'No classes in your timetable today — fill timetable.json with your real class timings.',
        'briefing_timetable_empty': 'Your timetable is empty — fill timetable.json with your real class timings and I will read them here.',
        'gemini_on': 'Gemini AI is on. I will ask Gemini when I do not know an answer. Your key stays on this device.',
        'gemini_off': 'Gemini AI is off. I will only use the free web search.',
        'gemini_no_key': 'Gemini is on, but I have no API key on this device. Put your key in the PETER_GEMINI_API_KEY environment variable or in gemini_key.txt (never shared).',
        'offline_on': 'Offline mode is on. I will use on-device speech recognition — no internet needed for listening.',
        'offline_off': 'Offline mode is off. I will use Google speech recognition.',
        'offline_no_model': 'Offline mode needs a Vosk model first — see the README for the one-time download. Falling back to Google recognition.',
        'sync_exported': 'Sync file saved to {path}. Move it to your other device yourself (USB, cable or as a file) and say sync import there. Nothing was uploaded anywhere.',
        'sync_imported': 'Sync imported from {path}: {memory} memories and {schedules} reminders merged. Nothing was uploaded anywhere.',
        'sync_failed': 'Sorry, I could not read that sync file.',
        'sync_how': 'Say: sync export, and I will save a file you can move to your other device. Or: sync import <file>.',
        'vad_fallback': 'Note: real voice detection is not installed here, so I am using loudness instead. Install webrtcvad for proper voice detection.',
        'greet': '{part}, {name}. I am {assistant}, your personal assistant. How can I help you?',
        'hello': '{part}, {name}. How can I help you?',
        'wake_reply': 'Yes, {name}?',
        'currency_result': '{amount} {src} is {converted} {dst}.',
        'recall_empty': "I don't remember anything yet. Teach me with: remember that ...",
        'recall_list': 'I remember: {items}.',
        'recall_one': 'Your {label} is {value}.',
        'help_intro': 'I can do these things: {items}.',
        'brightness_needs_pkg': 'Brightness control needs the screen-brightness-control package, which is not installed.',
        'brightness_how': 'Tell me a brightness level — for example, brightness 70 percent, or brightness up.',
        'brightness_set': 'Brightness set to {target} percent.',
        'brightness_fail': 'Sorry, I could not change the brightness on this computer. Brightness control works on Windows.',
        'window_how': 'Say, for example: minimise window, switch to Chrome, or close window.',
        'window_unavailable': 'Window management is not available on this computer. It works on Windows.',
        'window_not_found': 'I could not find an active window.',
        'window_minimised': 'Window minimised.',
        'window_closed': 'Window closed.',
        'window_switch_which': 'Switch to which app?',
        'window_app_not_found': 'I could not find a window for {app}.',
        'window_switched': 'Switched to {title}.',
        'window_fail': 'Sorry, I could not manage windows on this computer. Window management works on Windows.',
        'wifi_needs_windows': 'Wi-Fi status needs Windows (netsh). On this computer I cannot check it.',
        'wifi_signal': ' Signal strength {signal}.',
        'voice_needs_mode': 'Voice changing needs voice mode — in text mode there is no voice to change.',
        'stop_talking': 'Okay, I will stop talking.',
        'dashboard_open': 'Dashboard open.',
        'dashboard_fail': 'Sorry, I could not open the dashboard here — it needs a screen. It works on your Windows laptop.',
        'search_google': 'Searching Google for {topic}.',
        'play_music': 'Playing {song} from your music.',
        'play_music_failed': 'Found {file} in your music, but I could not play it here.',
        'play_youtube': 'Playing {song} on YouTube.',
        'screenshot_not_installed': 'The screenshot feature is not installed.',
        'screenshot_saved': 'Screenshot saved.',
        'volume_not_installed': 'The volume feature is not installed.',
        'volume_muted': 'Volume muted.',
        'volume_up': 'Volume increased.',
        'volume_down': 'Volume decreased.',
        'locking': 'Locking the screen.',
        'system_needs_psutil': 'System status needs the psutil package, which is not installed.',
        'power_confirm': 'Are you sure you want to {action} the laptop? Say yes to confirm.',
        'power_doing': 'Okay, {action}ing now. Goodbye, {name}.',
        'power_cancelled': 'Okay, cancelled.',
        'did_you_mean': "Did you mean '{suggestion}'?",
        'contact_no_contact': 'Sorry, I could not find {name} in your contacts.',
        'contact_which': 'I found more than one: {names}. Which one?',
        'contact_number_is': "{name}'s number is {number}.",
        'contacts_empty': 'Your contacts file is empty — add names to contacts.json first.',
        'contacts_how': 'Add contacts to contacts.json first — see contacts.example.json.',
        'sms_not_on_laptop': 'SMS is a phone feature — it does not work on the laptop.',
        'expense_saved': 'Saved {amount} rupees for {note}.',
        'expense_how': 'Tell me the amount — for example, kharcha 100 chai.',
        'expense_today': 'Today you spent {amount} rupees.',
        'expense_month': 'This month you spent {amount} rupees in {count} expenses.',
        'expense_summary': 'This month: {amount} rupees in {count} expenses. {breakdown}',
        'expense_empty': 'No expenses recorded yet.',
        'expense_deleted': 'Deleted the expense of {amount} rupees for {note}.',
        'expense_delete_how': 'Which expense? Say, for example, delete expense 1.',
        'expense_not_found': 'I could not find that expense.',
        'study_started': 'Study mode on — 25 minutes of focus, then a 5-minute break. Good luck!',
        'study_already': 'A study session is already running.',
        'study_focus_done': '25 minutes done — well done! Take a 5-minute break now.',
        'study_break_done': 'Break over — back to study! Say study mode for another round.',
        'study_today': 'You finished {count} focus sessions today.',
        'study_stopped': 'Study mode stopped.',
        'deadline_saved': 'Okay, I will remind you: {subject} is due on {date}.',
        'deadline_how': 'Tell me the subject and date — for example, assignment dbms 10 december yaad rakhna.',
        'deadlines_empty': 'You have no deadlines saved.',
        'deadlines_list': 'Your deadlines: {items}.',
        'exam_set': 'Exam saved: {subject} on {date}.',
        'exam_countdown': 'Your {subject} exam is in {days} days, on {date}.',
        'exam_countdown_today': 'Your {subject} exam is today!',
        'exam_none': 'No exam date saved yet. Say, for example, exam on 15 january.',
        'briefing_deadlines': 'Upcoming deadlines: {items}.',
        'briefing_no_deadlines': 'No deadlines coming up.',
        'dashboard_web_open': 'Web dashboard is up at {url}. Open it in your browser.',
        'hotword_on': "Wake word is on — say 'Hey Peter' and I will listen.",
        'hotword_off': 'Wake word is off.',
        'hotword_no_model': 'Wake word needs a hotword model first — see the README for training one. Using normal listening for now.',
        'hotword_model_found': "Hotword model loaded — I will listen for 'Hey Peter'.",
        'piper_on': 'Piper voice is on — I will speak with the natural Hindi voice.',
        'piper_off': 'Piper voice is off — back to the normal voice.',
        'piper_no_model': 'Piper needs its voice model first — see the README for the one-time download.',
        'voice_enroll_start': "I will learn your voice. Say 'Hey Peter' three times when I ask.",
        'voice_enroll_say': "Say 'Hey Peter' — sample {n} of 3.",
        'voice_enroll_done': 'Done — I have learned your voice. Sensitive actions will now check it is you.',
        'voice_enroll_failed': 'Sorry, I could not learn your voice. Try again in a quiet room.',
        'voice_no_model': 'Voice check needs the speaker model first — see the README for the one-time download. Using your PIN instead.',
        'voice_not_you': 'That does not sound like you, so I will not do that.',
        'voice_check_failed': 'Sorry, I could not check your voice right now.',
        'voice_not_enrolled': "Your voice is not enrolled yet. Say 'learn my voice' first.",
        'voice_enroll_text_mode': 'Voice enrollment needs voice mode — it cannot hear you in text mode.',
        'lang_set': 'Language set to {language}.',
        'lang_unknown': 'Sorry, I do not know that language. Try Hindi, English or Bhojpuri.',
        'sms_read_fail': 'Sorry, I could not read your messages. Allow the SMS permission for Termux:API.',
        'sms_none': 'No new messages.',
        'sms_from': 'Message from {sender}:',
        'sms_reply_how': 'Reply to whom? Read a message first — say, read my messages.',
        'sms_sent': 'Message sent.',
        'sms_send_failed': 'Sorry, I could not send the message: {error}.',
        # v3.4.0
        'train_no_key': 'Train status needs an API key. Add it to train_key.txt (a free key from railwayapi.com) or set PETER_TRAIN_API_KEY, then ask again.',
        'train_my_train_empty': "I don't have your train saved yet. Say: my train PNR followed by your 10 digit PNR, or my train followed by the train number.",
        'train_pnr_saved': 'Saved. Your train PNR is {pnr}.',
        'train_no_saved': 'Saved. Your train number is {train_no}.',
        'train_set_how': 'Say: my train PNR followed by your 10 digit PNR, or my train followed by the train number.',
        'train_status': 'Train status for PNR {pnr}: {lines}.',
        'train_live': 'Live status: {lines}.',
        'train_fail': 'Sorry, I could not get the train status right now. The provider may be down — try again in a bit.',
        'train_no_pnr': "I don't have a PNR saved. Say: my train PNR followed by your 10 digit PNR.",
        'train_no_train': "I don't have a train number saved. Say: my train followed by the train number.",
        'quiz_no_bank': "I don't have questions for {subject} yet. I have: {subjects}.",
        'quiz_how': 'Say: quiz me on DBMS, and I will ask questions one by one. I have these subjects: {subjects}.',
        'quiz_question': 'Question {number} of {total}: {question} {options}.',
        'quiz_correct': 'Correct!',
        'quiz_wrong': 'Wrong. The correct answer is {answer}.',
        'quiz_done': 'Quiz over! Your score: {score}.',
        'quiz_stopped': 'Quiz stopped. Your score was {score}.',
        'quiz_make_how': 'To add a subject, make a file quiz/{subject}.json with questions like the DBMS bank — each question needs q, four options and the answer number. See the README.',
        'quiz_no_answer': 'I did not hear an answer — say a, b, c or d, or the answer itself.',
        'ocr_no_tesseract': 'Photo reading needs Tesseract. On your phone run: pkg install tesseract. Then ask again.',
        'ocr_no_photo': 'I could not find a photo. Say: read this photo, or give me the file name.',
        'ocr_result': 'The photo says: {text}. Say: translate it, and I will translate this text.',
        'ocr_empty': 'I could not read any text in that photo. Try a clearer photo with good light.',
        'ocr_translate_no_text': 'I have no photo text to translate yet. Read a photo first.',
        'ocr_translated': 'Translated: {text}.',
        'sos_no_contact': "I don't have an emergency contact saved. Say: emergency contact followed by a name and number.",
        'sos_contact_saved': 'Emergency contact saved: {name}, {number}.',
        'sos_contact_how': 'Say: emergency contact followed by a name and a 10 digit number — for example, emergency contact mom 1111111111.',
        'sos_confirm': 'Should I send an emergency SMS with your location to {name}? Say yes to send, or no to cancel.',
        'sos_sent': 'Emergency SMS sent to {name}.',
        'sos_cancelled': 'Okay, I did not send anything.',
        'sos_no_location': 'I could not get your location, so the SMS will go without it.',
        'sos_not_on_laptop': 'Emergency SMS needs a phone — the laptop has no SMS or GPS. On your phone, say: emergency.',
        'sos_no_sms': 'I could not send the SMS. Check that messages can be sent from this device.',
        'alarm_daily_set': 'Daily alarm set for {time}. I will wake you every day at {time}.',
        'alarm_daily_list': 'Your daily alarms: {items}.',
        'alarm_daily_empty': 'You have no daily alarms set.',
        'alarm_daily_cancelled': 'Daily alarm at {time} cancelled.',
        'alarm_daily_none': 'There is no daily alarm at {time}.',
        'alarm_snooze_none': 'There is nothing to snooze right now.',
        'alarm_daily_how': 'Say: roz subah 7 baje alarm, and I will wake you every day at 7.',
        'habit_added': 'Habit added: {name}.',
        'habit_exists': '{name} is already in your habits.',
        'habit_how': 'Say: habit exercise add karo, or: aaj exercise ho gaya.',
        'habit_done': 'Done! {name} is marked for today. Your streak is {streak} days.',
        'habit_unknown': "I don't have a habit called {name}. Say: habit list, to see your habits.",
        'habit_streak': '{name}: {streak} days in a row.',
        'habit_streaks': 'Your streaks: {items}.',
        'habit_streaks_empty': 'You have no habits yet. Say: habit exercise add karo.',
        'habit_list': 'Your habits: {items}.',
        'habit_list_empty': 'You have no habits yet. Say: habit exercise add karo.',
        'diary_summary': "Today's diary: {parts}.",
        'diary_empty': "Nothing in today's diary yet — no expenses, no study sessions, no habits done. The day is young!",
        'nudges_on': 'Proactive nudges are on. I will remind you about classes, deadlines and exams while I run.',
        'nudges_off': 'Proactive nudges are off.',
        'nudge_exam_tomorrow': 'Kal {subject} ka exam hai — aaj revise kar lo!',
        'nudge_exam_today': 'Aaj {subject} ka exam hai — all the best!',
        'nudge_class_soon': '{subject} ki class {minutes} minute me hai.',
        'nudge_deadline_today': 'Aaj {subject} ki deadline hai!',
        'nudge_deadline_soon': '{subject} ki deadline {days} din me hai.',
        'telegram_no_token': 'Telegram needs a bot token first. Add it to telegram_token.txt or set PETER_TELEGRAM_TOKEN — use a new bot from BotFather, not your @alex_bot.',
        'telegram_started': 'Peter is now on Telegram too. Message the bot and I will answer there.',
        'telegram_stopped': 'Telegram is off.',
        'youtube_no_key': 'YouTube stats need an API key. Add it to youtube_key.txt (a free key from Google Cloud Console) or set PETER_YOUTUBE_API_KEY.',
        'youtube_stats': '{title}: {subscribers} subscribers, {views} views, {videos} videos.',
        'youtube_stats_hidden': '{title}: {views} views, {videos} videos. Subscriber count is hidden.',
        'youtube_fail': 'Sorry, I could not fetch your channel stats right now.',
        'gmail_no_creds': 'Gmail needs an app password first. Add your email and app password to gmail_creds.json — the README explains how to make an app password.',
        'gmail_unread': 'You have {count} unread emails.',
        'gmail_none': 'No unread emails. Inbox zero!',
        'gmail_latest': 'Latest unread: {items}.',
        'gmail_fail': 'Sorry, I could not check Gmail right now. Check your internet and the app password.',
        'battery_saver_on': 'Battery saver is on: wake word off, nudges off, and I will keep replies short.',
        'battery_saver_off': 'Battery saver is off.',
        'battery_saver_low': 'Battery is at {percent} percent. Should I turn battery saver on?',
        'battery_saver_status': 'Battery saver is {state}.',
        'followup_remembered': 'Okay, I will remember that {topic}.',
        'followup_no_topic': "I don't have anything to remember from this chat yet.",
        'followup_no_last': 'There is nothing to continue from — ask me something first.',
        'quiz_which_subject': 'Which subject? Say DBMS, Networks or Python.',
        'quiz_subjects': 'I have quizzes for: {subjects}.',
        'ocr_failed': 'Sorry, I could not read that photo. Try a clearer photo.',
        'translate_fail': 'Sorry, the translation failed. Try again in a bit.',
        'sos_contact_failed': 'Sorry, I could not save that contact. Say a name and a 10-digit number.',
        'snooze_set': 'Okay, I will remind you again in {label}.',
        'snooze_fired': 'Reminder again: {text}.',
        'snooze_none': 'There is nothing to snooze right now.',
        'diary_expenses': 'spent {total} rupees in {count} expenses',
        'diary_study': '{count} focus sessions',
        'diary_habits': 'habits done: {items}',
        'diary_reminders': '{count} reminders fired',
        'diary_deadlines': 'deadlines soon: {items}',
        # v3.8.0 (Worker E) — extra small skills (same set as laptop peter/extras.py)
        'password_generated': "Here's a new {length}-character password — I am showing it once and I will not save it.",
        'password_how': 'Say, for example: generate a password, or generate a password 16.',
        'coin_heads': 'Heads!',
        'coin_tails': 'Tails!',
        'dice_result': 'You rolled a {value}.',
        'dice_result_many': 'You rolled {values} — total {total}.',
        'dice_how': 'Say, for example: roll a dice, or roll 3 dice.',
        'random_number': 'A random number between {low} and {high} is {value}.',
        'random_number_how': 'Say, for example: random number between 1 and 100.',
        'random_choice': 'I pick {choice}.',
        'random_choice_how': 'Say, for example: pick between tea and coffee.',
        'random_fact': 'Here is a fact: {fact}',
        'stopwatch_started': 'Stopwatch started.',
        'stopwatch_already': 'The stopwatch is already running.',
        'stopwatch_stopped': 'Stopwatch stopped at {elapsed}.',
        'stopwatch_status': 'Stopwatch: {elapsed} so far.',
        'stopwatch_not_running': 'The stopwatch is not running. Say: start stopwatch.',
        'stopwatch_reset': 'Stopwatch reset.',
        'stopwatch_how': 'Say: start stopwatch, stop stopwatch, or reset stopwatch.',
        'days_until_future': 'There are {days} days left until {date}.',
        'days_until_today': 'That is today!',
        'days_until_past': 'That was {days} days ago, on {date}.',
        'days_between': 'There are {days} days between {date1} and {date2}.',
        'days_until_how': 'Say, for example: how many days until 25 december.',
        'time_in_city': 'In {city}, it is {time} on {date}.',
        'time_city_unknown': 'Sorry, I do not know the time zone for {city}.',
        'time_city_how': 'Say, for example: time in London.',
        'time_zone_unavailable': 'Sorry, the time zone data is not on this device.',
        'bmi_result': 'Your BMI is {bmi} — {category}.',
        'bmi_underweight': 'underweight',
        'bmi_normal': 'normal',
        'bmi_overweight': 'overweight',
        'bmi_obese': 'obese',
        'bmi_how': 'Say, for example: BMI 70 kg 175 cm.',
        'palindrome_yes': '{word} is a palindrome.',
        'palindrome_no': '{word} is not a palindrome.',
        'palindrome_how': 'Say, for example: palindrome madam.',
        'word_count_result': '"{text}" has {words} words and {chars} characters.',
        'word_count_one': '"{text}" has 1 word and {chars} characters.',
        'word_count_how': 'Say, for example: word count hello world.',
        'even_result': '{number} is even.',
        'odd_result': '{number} is odd.',
        'even_odd_how': 'Say, for example: 42 even or odd.',
        'prime_yes': '{number} is a prime number.',
        'prime_no': '{number} is not a prime number.',
        'prime_too_big': 'That number is too big for me to check — try a smaller one.',
        'prime_how': 'Say, for example: is 17 a prime number.',
        'interest_result': 'Simple interest is {interest}. Total amount: {total}.',
        'compound_result': 'Compound interest is {interest}. Total amount: {total}.',
        'interest_how': 'Say, for example: simple interest 10000 at 5 percent for 2 years.',
        'emi_result': 'EMI is {emi} per month. Total interest: {interest}, total payment: {total}.',
        'emi_how': 'Say, for example: EMI 500000 at 10 percent for 5 years.',
        'percent_of': '{percent} percent of {value} is {result}.',
        'percent_is': '{part} is {percent} percent of {whole}.',
        'percent_change': 'From {old} to {new} is a {percent} percent {direction}.',
        'percent_increase': 'increase',
        'percent_decrease': 'decrease',
        'percentage_how': 'Say, for example: 20 percent of 500, or 50 is what percent of 200.',
        'age_result': 'Age is {years} years, {months} months and {days} days.',
        'age_future': 'That date is in the future.',
        'age_how': 'Say, for example: how old am I born 15 August 2010.',
        'temp_result': '{value} {src} is {result} {dst}.',
        'temp_how': 'Say, for example: 30 celsius to fahrenheit.',
        'ascii_of': 'The ASCII code of {char} is {code}.',
        'char_of': 'Character {code} is {char}.',
        'ascii_range': 'I can only name printable characters, codes 32 to 126.',
        'ascii_how': 'Say, for example: ASCII of A, or ASCII 65.',
        'leap_yes': '{year} is a leap year.',
        'leap_no': '{year} is not a leap year.',
        'leap_how': 'Say, for example: is 2028 a leap year.',
        'days_in_month': '{month} {year} has {days} days.',
        'days_in_month_how': 'Say, for example: how many days in February 2028.',
        'square_result': 'Square of {number} is {result}.',
        'cube_result': 'Cube of {number} is {result}.',
        'sqrt_result': 'Square root of {number} is {result}.',
        'cbrt_result': 'Cube root of {number} is {result}.',
        'sqrt_negative': 'A negative number has no real square root.',
        'power_how': 'Say, for example: square root of 144, or cube of 5.',
        'tip_result': 'Tip is {tip}. Total: {total}.',
        'tip_how': 'Say, for example: tip 15 percent on 500.',
        'weekday_result': '{date} is a {day}.',
        'weekday_how': 'Say, for example: what day is 15 August 2027.',
    },
    "bho": {
        'greeting': '{part}, {name}. Hum Peter hain, tohar phone assistant. Ka madad kari?',
        'goodbye': 'Alvida, {name}. Tohar din shubh rahe.',
        'goodbye_short': 'Alvida, {name}.',
        'unknown': "Maaf kara, hum samajh na paili. Samay puchh ke dekha, ya kaha 'YouTube khola'.",
        'unknown_examples': "Abhi le samajh na aail. E me se ek try kara: 'samay ka ba', 'Example Town ke mausam ka haal', 'kharcha 100 chai', ya 'what can you do'.",
        'unknown_alternative': "Bol ke samajh na aawat ba. Tani type karke bol da, ya 'what can you do' kaha ke suna hum ka ka kar sakila, ya dashboard khol la.",
        'routine_learned': 'Thik ba, hum tohar routine seekhab. Abhi le: {patterns}.',
        'routine_no_history': 'Seekhe khatir abhi koi history naikhe. Kuch der Peter ke use kara, phir dobara puchha.',
        'routine_patterns': 'Tohar routine ke baare me hum ee seekhle bani: {patterns}.',
        'routine_none': "Hum tohar routine ke baare me abhi kuch na seekhle bani. Chalu kare khatir kaha 'learn my routine'.",
        'routine_forgotten': 'Ho gail — hum tohar routine bhula daili.',
        'data_kept': 'Tohare baare me hum ee sab rakhila, sab ee device par: {items}.',
        'wipe_confirm': "Ee sab kuch delete kar dihi jo hum tohare baare me janila — jo sikhawla, history, kharcha, habits aur reminders. Tohar notes aur timetable rahi. Confirm kare khatir kaha 'yes, delete everything', ya cancel kare khatir kuch aur kaha.",
        'wipe_done': 'Ho gail. Hum delete kar daili: {deleted}.',
        'wipe_nothing': 'Delete kare khatir kuch naikhe — hum ee me se kuch rakhle hi na rahi.',
        'could_not_understand': 'Maaf kara, hum recording samajh na paili. Dobara koshish kara.',
        'could_not_record': 'Maaf kara, hum record na kar paili. Microphone ke anumati jaancha.',
        'no_internet': 'Maaf kara, internet na milal. Awaaz pehchaane khatir internet chahi.',
        'speech_not_installed': 'Speech recognition install na ba. Pahile `pip install -r android/requirements.txt` chalawa.',
        'flac_missing': 'FLAC na milal — Termux me `pkg install flac` chalawa, phir dobara koshish kara.',
        'listening': 'Sun rhe hain... bola — jab tak tu bolba, hum sunat rahab.',
        'listening_fixed': 'Sun rhe hain... bola, {seconds} second record ho rhe ba.',
        'time_is': 'Abhi {time} bajal ba.',
        'date_is': 'Aaj {date} ba.',
        'weather_is': '{city} me mausam {condition} ba.',
        'weather_fail': 'Maaf kara, humke {city} ke mausam na mil pail.',
        'weather_unreachable': 'Maaf kara, mausam seva se sampark na ho pail.',
        'voice_needs_api': 'Awaaz khatir Termux:API chahi. F-Droid se install kara aur microphone ke anumati da.',
        'went_wrong': 'Maaf kara, kuch gadbad ho gail. Dobara koshish kara.',
        'answer_is': 'Jawaab hai {answer}.',
        'cannot_calculate': 'Maaf kara, hum iske hisaab na laga paili.',
        'calculate_what': 'Kekar hisaab lagawi?',
        'from_web': 'Web se: {answer}',
        'from_gemini': 'Gemini AI se: {answer}',
        'from_llm': 'On-device AI se: {answer}',
        'llm_on': 'On-device AI chalu ho gail. Jab humke jawab na pata hoi, hum ih device par chale wala chhot AI model se puchhab — kuch bhi device se bahar na jai.',
        'llm_off': 'On-device AI band ho gail.',
        'llm_no_model': 'On-device AI khatir pahile uske model chahi — ek baar ke download khatir README dekha (lagbhag 1 GB). Tab tak hum web search istemal karab.',
        'llm_status_on': 'On-device AI chalu ba. Model: {model}.',
        'llm_status_off': 'On-device AI band ba. Model: {model}.',
        'brain_found': 'Tohar notes se ({sources}): {answer}',
        'brain_empty': 'Humke tohar notes me {topic} ke baare me kuch na milal.',
        'brain_how': 'Batawa notes me ka dekhi — jaise: mere notes me DBMS kya hai.',
        'brain_indexed': 'Tohar notes index ho gail: {files} file se {chunks} tukda.',
        'brain_scanned_pdf': "Dhyaan da: {files} scan kail tasveer jaisan lagal, okra me koi text na rahal, ee khatir hum okra ke padh na paili.",
        'brain_no_files': 'Khoje khatir abhi humra paas koi notes na ba. {folder} me .txt, .md ya .pdf file daala aur kaha: rebuild my notes.',
        'introduce': 'Hum Peter hain, ih phone par tohar personal voice assistant. Humke {name} khatir banawal gail ba.',
        'thanks': 'Tohar swagat ba.',
        'dont_know_about_user': 'Maaf kara, hum Alex ke baare me ih na janat.',
        'timer_how_long': 'Ketna der khatir? Jaise kaha, 5 minute ke timer lagawa.',
        'timer_set': '{label} ke timer lag gail. Poora hote hi bata deb.',
        'timer_finished': 'Timer poora bhail — {label}.',
        'alarm_set': '{time} ke alarm lag gail. Uh samay jaga deb.',
        'alarm_fired': 'Alarm — {time} baj gail. Uthe ke samay ba!',
        'alarm_how': 'Ke samay? Jaise kaha, subah 7 baje ke alarm lagawa.',
        'news_fail': 'Maaf kara, abhi khabar na mil pail. Internet jaanch ke dobara koshish kara.',
        'news_empty': 'Maaf kara, abhi khabar na mil pail.',
        'news_headlines': 'Taaza surkhi: {titles}.',
        'convert_cannot': 'Maaf kara, hum {src} ke {dst} me na badal sakat.',
        'convert_result': '{value} {src}, {result} {dst} ke barabar ba.',
        'convert_how': 'Batawa ka badle ke ba — jaise, 5 km ke miles me badla, ya 100 usd ke inr me badla.',
        'convert_unreachable': 'Maaf kara, abhi currency seva se sampark na ho pail.',
        'convert_no_rate': 'Maaf kara, humke {dst} ke rate na pata.',
        'dictionary_fail': 'Maaf kara, abhi {word} ke matlab na dekh paili.',
        'dictionary_none': 'Maaf kara, humke {word} ke paribhasha na milal.',
        'dictionary_result': '{word}: {definition}',
        'jokes_not_installed': 'Chutkula wala suvidha install na ba.',
        'open_file_not_found': 'Maaf kara, humke Desktop, Documents ya Downloads me {name} naam ke file na milal.',
        'opening': '{name} khol rhe hain.',
        'open_file_failed': 'Humke ih {path} par milal, lekin hum ihan se khol na paili ({error}).',
        'clipboard_copied': 'Clipboard par copy ho gail.',
        'clipboard_copy_failed': 'Hum ih copy na kar paili ({error}).',
        'clipboard_read_failed': 'Hum clipboard padh na paili ({error}).',
        'clipboard_is': 'Tohar clipboard kahe la: {text}',
        'clipboard_empty': 'Tohar clipboard khaali ba.',
        'remember_how': 'Batawa ka yaad rakhi — jaise, yaad rakha hamar pasandida rang neela ba.',
        'remember_saved': 'Thik ba, yaad rakh lebi ki tohar {label}, {value} ba.',
        'remember_failed': 'Maaf kara, hum ihke sahaj na paili.',
        'history_empty': 'Abhi koi history na ba. Pahile koi command da.',
        'history_list': 'Tohar haal ke command: {items}.',
        'reminder_how': 'Jaise kaha: har din subah 7 baje humke padhe ke yaad dila.',
        'reminder_saved': 'Thik ba, har din {when} baje toke {task} ke yaad dilaib — jab tak hum chal rhe hain.',
        'reminder_save_failed': 'Maaf kara, hum ih reminder sahaj na paili.',
        'reminders_empty': 'Tohar koi daily reminder na ba.',
        'reminders_list': 'Tohar daily reminders: {items}.',
        'notes_not_found': 'Humke tohar notes me {word} na milal.',
        'notes_found': '{word} wala {count} note milal: {items}.',
        'battery_ann_on': 'Battery announcements chalu. Jab tak hum chal rhe hain, har ghanta samay aur battery bataib.',
        'battery_ann_already': 'Battery announcements pahile se chalu ba.',
        'battery_ann_off': 'Battery announcements band.',
        'remind_how': 'Aisan kaha: 5 minute me humke mom ke call kare ke yaad dila. Ketna der, aur ka yaad dilawi?',
        'remind_set': 'Thik ba, {minutes} minute me toke {text} ke yaad dilaib. Peter khula rakha — reminders tabhi kaam kare la jab hum khula hain.',
        'reminder_fired': 'Yaad dilawe: {text}.',
        'open_failed': 'Maaf kara, hum {name} na khol paili: {error}.',
        'open_unknown': 'Maaf kara, hum ih kholna na janat.',
        'open_api_missing': 'Maaf kara, hum {name} na khol paili. Termux:API install na ba — ih F-Droid se mile la.',
        'search_ask': 'Ka khoji?',
        'play_ask': 'Ka bajawi?',
        'wiki_ask': 'Kekar baare me dekhi?',
        'wiki_not_found': 'Maaf kara, humke {topic} ke baare me kuch na milal.',
        'note_ask': 'Ka likhi?',
        'note_saved': 'Note sahaj lihal.',
        'file_ask': 'Ke file kholi?',
        'copy_ask': 'Clipboard par ka copy kari?',
        'call_ask': 'Ke number par call kari?',
        'call_no_number': 'Maaf kara, humke koi sahi number na milal.',
        'call_opening': '{number} khatir dialler khol rhe hain. Call dabake baat kara.',
        'call_failed': 'Maaf kara, hum dialler na khol paili: {error}.',
        'sms_ask_number': 'Ke number par message bhejji?',
        'sms_no_number': 'Maaf kara, humke koi sahi number na milal.',
        'sms_ask_text': 'Message me ka likhi?',
        'sms_opening': '{number} khatir message taiyaar ba. Messages app me Send dabawa.',
        'sms_failed': 'Maaf kara, hum Messages na khol paili: {error}.',
        'flashlight_ask': 'Flashlight on kari ya off?',
        'flashlight_same': 'Thik ba, flashlight jaisan ba waisan hi rahi.',
        'flashlight_set': 'Flashlight {action}.',
        'flashlight_fail': 'Maaf kara, flashlight kaam na kail. Termux:API install ya anumati na ba: {error}.',
        'volume_read_fail': 'Maaf kara, volume padh na paili. Termux:API install ya anumati na ba.',
        'volume_parse_fail': 'Maaf kara, volume ke star samajh na paili.',
        'volume_how': 'Kaha volume badhawa, volume ghatawa, ya mute.',
        'volume_set': 'Volume {level} kar dihal, kul {maximum} me se.',
        'volume_set_fail': 'Maaf kara, volume na badal paili: {error}.',
        'battery_read_fail': 'Maaf kara, battery padh na paili. Termux:API install ya anumati na ba.',
        'battery_parse_fail': 'Maaf kara, battery ke jaankari samajh na paili.',
        'battery_no_level': 'Maaf kara, battery ke star padh na paili.',
        'battery_is': 'Battery {percent} percent ba{extra}.',
        'system_status': 'System sthiti: {parts}.',
        'ip_is': 'Tohar public IP pata {ip} ba.',
        'ip_fail': 'Maaf kara, tohar IP pata na mil pail.',
        'draft_topic_ask': 'Post ke baare me ba?',
        'draft_app_ask': 'Ke app — Instagram, Facebook ya WhatsApp?',
        'draft_saved': '{app} khatir draft sahaj lihal. Hum {app} khol dihal — post-draft.txt se draft copy karke khud post kara. Hum tohar khatir Post na daba sakat.',
        'link_ask': 'Ke link jaanchi? Paste kara ya bol da.',
        'link_no_link': 'Humke koi link na milal.',
        'link_verdict': '{verdict} — link suraksha jaanch (sirf niyam se, hum link kholali na).',
        'link_reasons': 'Wajah: {reasons}.',
        'link_safe_note': 'Thik lage ta, phir bhi saavdhaan raha — ih jaanch 100 percent guarantee na ba.',
        'link_danger_note': 'Ihke mat khola, aur huan kabhi OTP ya password share mat kara.',
        'phone_security_intro': 'Phone suraksha jaanch:',
        'phone_security_note': 'Je cheez ke jaanch na kar paili, huke khud Settings ya Play Store me dekha.',
        'password_ask': 'Password ka ba? Hum sirf rate karab — ihke kabhi store ya bhejab na.',
        'password_strength': 'Password mazbooti: {label}, 5 me se {score}.',
        'password_tips': 'Sujaav: {tips}.',
        'password_private': 'Hum tohar password kahi store ya bhejal na ba.',
        'malware_not_found': 'Humke {target} na milal. Phone par koi file ya folder ke rasta da.',
        'malware_no_apk': '{folder} me koi APK file na milal.',
        'malware_scanned': '{folder} me {count} app file jaanchli.',
        'malware_suspicious': '{name}: SHAQI — {reasons}.',
        'malware_safe': '{name}: surakshit.',
        'malware_suspicious_note': '{count} shaqi file — ihke install mat kara. Ih sirf ek buniyadi jaanch ba, poora antivirus na: asli suraksha Google Play Protect aur sirf Play Store se install karna ba.',
        'malware_safe_note': 'Kuch shaqi na milal — lekin ih sirf ek buniyadi jaanch ba, poora antivirus na. Asli suraksha Google Play Protect aur sirf Play Store se install karna ba.',
        'photo_saved': 'Photo {path} me sahaj lihal.',
        'photo_failed': 'Hum photo na le paili ({error}). Termux:API ke camera ke anumati da aur dobara koshish kara.',
        'location_failed': 'Hum tohar location na le paili ({error}). GPS chalu kara aur Termux:API ke location ke anumati da.',
        'location_is': 'Tu {latitude} akshaansh, {longitude} deshaantar par hawa.',
        'location_parse_fail': 'Location ke jawaab milal, lekin hum samajh na paili.',
        'vibrate_needs_api': 'Vibration khatir Termux:API chahi, jo ihan uplabdh na ba.',
        'vibrating': 'Vibrate kar rhe hain.',
        'whatsapp_no_number': 'WhatsApp ke number par kholi? Jaise kaha, whatsapp 9876543210 hello.',
        'whatsapp_opened': '{number} ke saath WhatsApp chat khol dihal. Message khud likha aur Send dabawa — hum tohar khatir message na bhejab.',
        'whatsapp_failed': 'Hum WhatsApp na khol paili ({error}).',
        'upi_how': 'Rakam aur keke dena ba, batawa — jaise, pay 500 to mom.',
        'upi_no_payee': 'Hamre paas {recipient} ke UPI ID na ba. Pahile sahaja: save payee {recipient} name@bank.',
        'upi_confirm': '{amount} rupiya {recipient} ({upi_id}) ke di? Haan kah ke apan UPI app khola.',
        'upi_confirm_big': 'Ih 1000 rupiya se upar ba — {amount} rupiya {recipient} ke. Ka tu pakka hawa? Haan kah ke aage badha.',
        'upi_cancelled': 'Thik ba, payment radd. Hum kuch na kholali.',
        'upi_opened': '{amount} rupiya {recipient} ke dene khatir tohar UPI app khol dihal. App ke andar apan UPI PIN se payment poora kara — hum tohar UPI PIN kabhi na maangat, aur khud paisa na bhej sakat.',
        'upi_open_failed': 'Hum payment link na khol paili ({error}). Link ih rahal: {link} — hum tohar UPI PIN kabhi na maangat; agar phir bhi dena ba ta link khud apan UPI app me khola.',
        'payee_how': 'Kaha: save payee <name> <upi-id>. Jaise: save payee mom mom@okhdfcbank.',
        'payee_bad_id': '{upi_id} UPI ID jaisan na lage la — ihme @ hona chahi, jaise name@okhdfcbank.',
        'payee_saved': '{name} ke {upi_id} ke roop me sirf ih phone par sahaj lihal. Hum payees kahi upload na karat.',
        'payee_failed': 'Maaf kara, hum ih payee sahaj na paili.',
        'directions_ask': 'Kahan ke rasta chahi?',
        'directions_opening': '{place} ke rasta khol rhe hain.',
        'directions_failed': 'Hum rasta na khol paili ({error}).',
        'translate_how': 'Jaise kaha: hello ke Hindi me translate kara.',
        'translate_unknown_lang': 'Maaf kara, humke {language} bhasha na aawat. Hindi, Spanish ya French aazmawa.',
        'translate_unreachable': 'Maaf kara, abhi anuvaad seva se sampark na ho pail.',
        'translate_busy': 'Maaf kara, anuvaad seva abhi vyast ba. Thoda der baad koshish kara.',
        'translate_result': '{language} me: {text}',
        'cricket_fail': 'Maaf kara, abhi cricket score na mil pail.',
        'cricket_empty': 'Maaf kara, abhi koi live cricket score na ba.',
        'cricket_scores': 'Live cricket score: {titles}.',
        'wifi_fail': 'Hum Wi-Fi sthiti na jaanch paili ({error}).',
        'wifi_not_connected': 'Lage ta tu Wi-Fi se judal na hawa.',
        'wifi_on': 'Tu Wi-Fi {ssid} par hawa.',
        'speed_fail': 'Maaf kara, internet speed naap na paili. Connection jaancha.',
        'speed_result': 'Tohar download speed lagbhag {speed} ba.',
        'speed_ping': ' Ping {ping} millisecond ba.',
        'wallpaper_changed': 'Wallpaper badal dihal: {name}.',
        'wallpaper_failed': 'Hum wallpaper na badal paili ({error}).',
        'wallpaper_none': 'Humke koi wallpaper image na milal. Pahile DCIM ya Pictures me Wallpapers folder me kuch JPG ya PNG image rakha.',
        'voice_change_unavailable': 'Awaaz badalna ihan uplabdh na ba — Termux:API koi TTS engine na bata pailas.',
        'voice_change_failed': 'Maaf kara, hum {engine} wala awaaz par na ja paili. Puran awaaz hi rahi.',
        'voice_changed': 'Awaaz badal dihal: {engine}.',
        'lock_explain': 'Hum Termux se screen lock na kar sakat — Android sirf power button ya device-admin app ke ih kare de la. Power button dabawa.',
        'poweroff_explain': 'Hum phone band na kar sakat — Android bina root ke kisi bhi normal app ke ih kare na de la. Power button dabake rakha.',
        'pin_ask': 'Aage badhe khatir apan PIN batawa.',
        'pin_wrong': 'Galat PIN. Dobara koshish kara.',
        'pin_wrong_3x': 'Teen baar galat PIN. Radd kar dihal.',
        'good_morning': 'Suprabhat, {name}. Abhi {time} bajal ba, {date} ba. {weather} {news} {reminders} {classes} {deadlines}',
        'briefing': 'Ih rahal tohar briefing, {name}. Abhi {time} bajal ba, {date} ba. {weather} {news} {reminders} {classes} {deadlines}',
        'briefing_weather': '{city} me mausam {condition} ba.',
        'briefing_weather_fail': 'Mausam na mil pail.',
        'briefing_news': 'Mukhya surkhi: {titles}.',
        'briefing_news_fail': 'Abhi koi khabar na ba.',
        'briefing_reminders': 'Aaj ke tohar reminders: {items}.',
        'briefing_no_reminders': 'Aaj tohar koi reminder na ba.',
        'briefing_classes': 'Aaj ke tohar class: {items}.',
        'briefing_no_classes': 'Aaj timetable me koi class na ba — timetable.json me apan asli class timing bhara.',
        'briefing_timetable_empty': 'Tohar timetable khaali ba — timetable.json me apan asli class timing bhara, phir hum ihan padh ke sunaib.',
        'gemini_on': 'Gemini AI chalu ho gail. Jab humke jawaab na pata hoi, hum Gemini se puchhab. Tohar key ihai device par rahe la.',
        'gemini_off': 'Gemini AI band ho gail. Ab hum sirf muft web search istemal karab.',
        'gemini_no_key': 'Gemini chalu ba, lekin ih device par koi API key na ba. Apan key PETER_GEMINI_API_KEY me ya gemini_key.txt me daala (kabhi share na hola).',
        'offline_on': 'Offline mode chalu ho gail. Ab hum bina internet ke, device par hi sunab.',
        'offline_off': 'Offline mode band ho gail. Ab hum Google speech recognition istemal karab.',
        'offline_no_model': 'Offline mode khatir pahile Vosk model chahi — ek baar ke download khatir README dekha. Abhi Google recognition par wapas ja rhe hain.',
        'sync_exported': 'Sync file {path} me sahaj lihal. Ihke khud apan dusra device par le ja (USB, cable ya file bhej ke) aur huan sync import kaha. Kuch bhi kahi upload na bhail.',
        'sync_imported': '{path} se sync ho gail: {memory} yaad aur {schedules} reminders mil gail. Kuch bhi kahi upload na bhail.',
        'sync_failed': 'Maaf kara, hum ih sync file padh na paili.',
        'sync_how': 'Kaha: sync export — hum ek file sahaj deb jeke tu dusra device par le ja sakat hawa. Ya: sync import <file>.',
        'vad_fallback': 'Note: asli voice detection ihan install na ba, isliye hum awaaz ke zor se andaaz laga rhe hain. Sahi detection khatir webrtcvad install kara.',
        'greet': '{part}, {name}. Hum {assistant} hain, tohar personal assistant. Ka madad kari?',
        'hello': '{part}, {name}. Ka madad kari?',
        'wake_reply': 'Ji, {name}?',
        'currency_result': '{amount} {src}, {converted} {dst} ke barabar ba.',
        'recall_empty': "Humke abhi kuch yaad na ba. 'Yaad rakha...' kah ke sikhawa.",
        'recall_list': 'Humke yaad ba: {items}.',
        'recall_one': 'Tohar {label}, {value} ba.',
        'help_intro': 'Hum ih sab kar sakat hain: {items}.',
        'brightness_needs_pkg': 'Brightness badle khatir screen-brightness-control package chahi, jo install na ba.',
        'brightness_how': 'Brightness ketna rakhi — jaise, brightness 70 percent, ya brightness badhawa.',
        'brightness_set': 'Brightness {target} percent kar dihal.',
        'brightness_fail': 'Maaf kara, ih computer par brightness na badal paili. Ih Windows par kaam kare la.',
        'window_how': 'Jaise kaha: window chhota kara, Chrome par ja, ya window band kara.',
        'window_unavailable': 'Window management ih computer par uplabdh na ba. Ih Windows par kaam kare la.',
        'window_not_found': 'Humke koi khulal window na milal.',
        'window_minimised': 'Window chhota kar dihal.',
        'window_closed': 'Window band kar dihal.',
        'window_switch_which': 'Ke app par jayi?',
        'window_app_not_found': 'Humke {app} ke window na milal.',
        'window_switched': '{title} par chala gail.',
        'window_fail': 'Maaf kara, ih computer par window na sambhal paili. Ih Windows par kaam kare la.',
        'wifi_needs_windows': 'Wi-Fi sthiti khatir Windows (netsh) chahi. Ih computer par hum jaanch na sakat.',
        'wifi_signal': ' Signal {signal} ba.',
        'voice_needs_mode': 'Awaaz badle khatir voice mode chahi — text mode me koi awaaz na hola.',
        'stop_talking': 'Thik ba, hum chup ho jat hain.',
        'dashboard_open': 'Dashboard khul gail.',
        'dashboard_fail': 'Maaf kara, ihan dashboard na khul pail — ihke khatir screen chahi. Ih tohar Windows laptop par kaam kare la.',
        'search_google': 'Google par {topic} khoj rhe hain.',
        'play_music': 'Tohar music se {song} baja rhe hain.',
        'play_music_failed': 'Tohar music me {file} milal, lekin hum ihan se baja na paili.',
        'play_youtube': 'YouTube par {song} baja rhe hain.',
        'screenshot_not_installed': 'Screenshot wala suvidha install na ba.',
        'screenshot_saved': 'Screenshot sahaj lihal.',
        'volume_not_installed': 'Volume wala suvidha install na ba.',
        'volume_muted': 'Volume band kar dihal.',
        'volume_up': 'Volume badha dihal.',
        'volume_down': 'Volume ghata dihal.',
        'locking': 'Screen lock kar rhe hain.',
        'system_needs_psutil': 'System sthiti khatir psutil package chahi, jo install na ba.',
        'power_confirm': 'Ka tu sach me laptop {action} karal chahat hawa? Haan kah ke pushti kara.',
        'power_doing': 'Thik ba, abhi {action} kar rhe hain. Alvida, {name}.',
        'power_cancelled': 'Thik ba, radd kar dihal.',
        'did_you_mean': "Ka tohar matlab '{suggestion}' rahal ka?",
        'contact_no_contact': 'Maaf kara, humke contact me {name} na milal.',
        'contact_which': 'Ek se zyada milal: {names}. Ke ke?',
        'contact_number_is': '{name} ke number {number} ba.',
        'contacts_empty': 'Tohar contacts file khaali ba — pahile contacts.json me naam bhara.',
        'contacts_how': 'Pahile contacts.json me contact bhara — contacts.example.json dekha.',
        'sms_not_on_laptop': 'SMS phone wala suvidha ba — ih laptop par kaam na kare la.',
        'expense_saved': '{amount} rupiya {note} khatir sahaj lihal.',
        'expense_how': 'Rakam batawa — jaise, kharcha 100 chai.',
        'expense_today': 'Aaj tu {amount} rupiya kharcha kail.',
        'expense_month': 'Ih mahina tu {amount} rupiya kharcha kail, {count} kharcha me.',
        'expense_summary': 'Ih mahina: {amount} rupiya, {count} kharcha me. {breakdown}',
        'expense_empty': 'Abhi koi kharcha likhal na ba.',
        'expense_deleted': '{amount} rupiya {note} wala kharcha mita dihal.',
        'expense_delete_how': 'Ke kharcha? Jaise kaha, delete expense 1.',
        'expense_not_found': 'Hum ih kharcha ke paa na paili.',
        'study_started': 'Study mode chalu — 25 minute dhyaan, phir 5 minute break. All the best!',
        'study_already': 'Ek study session pahile se chal rhe ba.',
        'study_focus_done': '25 minute poora — badhai! Ab 5 minute break la.',
        'study_break_done': 'Break khatam — wapas padhai! Dusra round khatir study mode kaha.',
        'study_today': 'Aaj tu {count} focus session poora kail.',
        'study_stopped': 'Study mode band kar dihal.',
        'deadline_saved': 'Thik ba, yaad rakh lebi: {subject}, {date} ke baaki ba.',
        'deadline_how': 'Subject aur date batawa — jaise, assignment dbms 10 december yaad rakhna.',
        'deadlines_empty': 'Tohar koi deadline sahajal na ba.',
        'deadlines_list': 'Tohar deadlines: {items}.',
        'exam_set': 'Exam sahaj lihal: {subject}, {date} ke.',
        'exam_countdown': 'Tohar {subject} exam {date} ke ba, {days} din baaki ba.',
        'exam_countdown_today': 'Tohar {subject} exam aaj ba!',
        'exam_none': 'Abhi koi exam date sahajal na ba. Jaise kaha, exam on 15 january.',
        'briefing_deadlines': 'Aane wala deadlines: {items}.',
        'briefing_no_deadlines': 'Koi deadline aane wala na ba.',
        'dashboard_web_open': 'Web dashboard chalu ba {url} par. Browser me khola.',
        'hotword_on': "Wake word chalu ba — 'Hey Peter' kaha aur hum sunab.",
        'hotword_off': 'Wake word band ba.',
        'hotword_no_model': 'Wake word khatir pahile hotword model chahi — training khatir README dekha. Abhi normal sunne par wapas ja rhe hain.',
        'hotword_model_found': "Hotword model load ho gail — hum 'Hey Peter' sunab.",
        'piper_on': 'Piper awaaz chalu ba — hum natural Hindi awaaz me bolab.',
        'piper_off': 'Piper awaaz band ba — wapas normal awaaz par.',
        'piper_no_model': 'Piper khatir pahile uske voice model chahi — ek baar ke download khatir README dekha.',
        'voice_enroll_start': "Hum tohar awaaz seekh lebi. Jab hum kahi, 'Hey Peter' teen baar kaha.",
        'voice_enroll_say': "'Hey Peter' kaha — sample {n} of 3.",
        'voice_enroll_done': 'Ho gail — hum tohar awaaz seekh lihal. Ab sensitive kaam se pahile jaanch hoi ki tu hi hawa.',
        'voice_enroll_failed': 'Maaf kara, hum tohar awaaz seekh na paili. Shaant jagah par dobara koshish kara.',
        'voice_no_model': 'Voice jaanch khatir pahile speaker model chahi — ek baar ke download khatir README dekha. PIN istemal kar rhe hain.',
        'voice_not_you': 'Ih tohar awaaz na lage ta, isliye hum ih na karab.',
        'voice_check_failed': 'Maaf kara, abhi tohar awaaz jaanch na paili.',
        'voice_not_enrolled': "Tohar awaaz abhi seekhal na ba. Pahile 'learn my voice' kaha.",
        'voice_enroll_text_mode': 'Voice seekhe khatir voice mode chahi — text mode me hum toke sun na sakat.',
        'lang_set': 'Bhasha {language} kar dihal gail.',
        'lang_unknown': 'Maaf kara, hum ih bhasha na janat. Hindi, English ya Bhojpuri aazmawa.',
        'sms_read_fail': 'Maaf kara, hum message padh na paili. Termux:API ke SMS ke anumati da.',
        'sms_none': 'Koi naya message na ba.',
        'sms_from': '{sender} ke message:',
        'sms_reply_how': 'Keke jawaab di? Pahile koi message padha — jaise kaha, mere message padho.',
        'sms_sent': 'Message bhej dihal.',
        'sms_send_failed': 'Maaf kara, hum message bhej na paili: {error}.',
        # v3.4.0
        'train_no_key': 'Train status khatir API key chahi. train_key.txt me key daala (railwayapi.com se free key milat) ya PETER_TRAIN_API_KEY set kara, phir dobara puchha.',
        'train_my_train_empty': 'Tohar train abhi sahajal na ba. Kaha: my train PNR aur phir tohar 10 anka ke PNR, ya my train aur phir train number.',
        'train_pnr_saved': 'Sahaj lihal. Tohar train ke PNR {pnr} ba.',
        'train_no_saved': 'Sahaj lihal. Tohar train ke number {train_no} ba.',
        'train_set_how': 'Kaha: my train PNR aur phir tohar 10 anka ke PNR, ya my train aur phir train number.',
        'train_status': 'PNR {pnr} ke train status: {lines}.',
        'train_live': 'Live status: {lines}.',
        'train_fail': 'Maaf kara, abhi train status na la paili. Server me dikkat ho sakat — thora der me phir puchha.',
        'train_no_pnr': 'PNR abhi sahajal na ba. Kaha: my train PNR aur phir tohar 10 anka ke PNR.',
        'train_no_train': 'Train number abhi sahajal na ba. Kaha: my train aur phir train number.',
        'quiz_no_bank': 'Humra paas {subject} ke sawal abhi na ba. Humra paas ih ba: {subjects}.',
        'quiz_how': 'Kaha: quiz me on DBMS — hum ek ek kaike sawal puchhab. Humra paas ih subject ba: {subjects}.',
        'quiz_question': 'Sawal {number} / {total}: {question} {options}.',
        'quiz_correct': 'Sahi jawab!',
        'quiz_wrong': 'Galat. Sahi jawab ba: {answer}.',
        'quiz_done': 'Quiz khatm! Tohar score: {score}.',
        'quiz_stopped': 'Quiz ruk gail. Tohar score rahal: {score}.',
        'quiz_make_how': 'Naya subject jode khatir quiz/{subject}.json file banaa — DBMS wali file jaisan, har sawal me q, chaar options aur answer number chahi. README dekha.',
        'quiz_no_answer': 'Jawab sunai na dehal — a, b, c ya d kaha, ya jawab hi bola.',
        'ocr_no_tesseract': 'Photo padhe khatir Tesseract chahi. Phone par chalaa: pkg install tesseract. Phir dobara puchha.',
        'ocr_no_photo': 'Humke koi photo na milal. Kaha: read this photo, ya file ke naam batawa.',
        'ocr_result': 'Photo me likhal ba: {text}. Translate kare khatir kaha: translate it.',
        'ocr_empty': 'Ih photo me koi akshar padh na paili. Saaf roshni wali saaf photo aazmawa.',
        'ocr_translate_no_text': 'Abhi koi photo wala text na ba jeke translate kari. Pahile photo padhawa.',
        'ocr_translated': 'Anuvaad: {text}.',
        'sos_no_contact': 'Emergency contact abhi sahajal na ba. Kaha: emergency contact aur phir naam aur number.',
        'sos_contact_saved': 'Emergency contact sahaj lihal: {name}, {number}.',
        'sos_contact_how': 'Kaha: emergency contact aur phir naam aur 10 anka ke number — jaise: emergency contact mom 1111111111.',
        'sos_confirm': 'Ka {name} ke tohar location ke saath emergency SMS bheji? Bheje khatir yes kaha, radd kare khatir no.',
        'sos_sent': '{name} ke emergency SMS bhej dihal.',
        'sos_cancelled': 'Theek ba, hum kuch na bhejli.',
        'sos_no_location': 'Tohar location na milal, isliye SMS bina location ke jai.',
        'sos_not_on_laptop': 'Emergency SMS khatir phone chahi — laptop me SMS ya GPS na ba. Phone par kaha: emergency.',
        'sos_no_sms': 'SMS bhej na paili. Jaancha ki ih device se message bhej sakat hawa.',
        'alarm_daily_set': 'Roz ke alarm {time} par lag gail. Har din {time} par jagaib.',
        'alarm_daily_list': 'Tohar roz ke alarm: {items}.',
        'alarm_daily_empty': 'Tohar koi roz ke alarm na lagal ba.',
        'alarm_daily_cancelled': '{time} wala roz ke alarm band kar dihal.',
        'alarm_daily_none': '{time} par koi roz ke alarm na ba.',
        'alarm_snooze_none': 'Abhi snooze kare khatir kuch na ba.',
        'alarm_daily_how': 'Kaha: roz subah 7 baje alarm — hum har din 7 baje jagaib.',
        'habit_added': 'Aadat jod dihal: {name}.',
        'habit_exists': '{name} pahile se tohar aadat me ba.',
        'habit_how': 'Kaha: habit exercise add karo, ya: aaj exercise ho gaya.',
        'habit_done': 'Ho gail! Aaj khatir {name} poora bhail. Tohar streak {streak} din ke ba.',
        'habit_unknown': 'Humra paas {name} naam ke koi aadat na ba. Aadat dekhe khatir kaha: habit list.',
        'habit_streak': '{name}: lagatar {streak} din.',
        'habit_streaks': 'Tohar streak: {items}.',
        'habit_streaks_empty': 'Abhi koi aadat na ba. Kaha: habit exercise add karo.',
        'habit_list': 'Tohar aadat: {items}.',
        'habit_list_empty': 'Abhi koi aadat na ba. Kaha: habit exercise add karo.',
        'diary_summary': 'Aaj ke diary: {parts}.',
        'diary_empty': 'Aaj ke diary me abhi kuch na ba — na kharcha, na padhai, na aadat poora. Din abhi baaki ba!',
        'nudges_on': 'Proactive nudges on ba. Chalat rahi hum class, deadline aur exam ke baare me yaad debaib.',
        'nudges_off': 'Proactive nudges band ba.',
        'nudge_exam_tomorrow': 'Kal {subject} ke exam ba — aaj revise kar la!',
        'nudge_exam_today': 'Aaj {subject} ke exam ba — all the best!',
        'nudge_class_soon': '{subject} ke class {minutes} minute me ba.',
        'nudge_deadline_today': 'Aaj {subject} ke deadline ba!',
        'nudge_deadline_soon': '{subject} ke deadline {days} din me ba.',
        'telegram_no_token': 'Telegram khatir pahile bot token chahi. telegram_token.txt me daala ya PETER_TELEGRAM_TOKEN set kara — BotFather se naya bot banaa, tohar @alex_bot na.',
        'telegram_started': 'Peter ab Telegram par bhi ba. Bot ke message kara, hum uhan jawab deb.',
        'telegram_stopped': 'Telegram band ba.',
        'youtube_no_key': 'YouTube stats khatir API key chahi. youtube_key.txt me daala (Google Cloud Console se free key) ya PETER_YOUTUBE_API_KEY set kara.',
        'youtube_stats': '{title}: {subscribers} subscriber, {views} views, {videos} video.',
        'youtube_stats_hidden': '{title}: {views} views, {videos} video. Subscriber sankhya chhupal ba.',
        'youtube_fail': 'Maaf kara, abhi tohar channel ke stats na la paili.',
        'gmail_no_creds': 'Gmail khatir pahile app password chahi. gmail_creds.json me tohar email aur app password daala — app password banave ke tareeka README me ba.',
        'gmail_unread': 'Tohar {count} unread email ba.',
        'gmail_none': 'Koi unread email na ba. Inbox khaali!',
        'gmail_latest': 'Taza unread: {items}.',
        'gmail_fail': 'Maaf kara, abhi Gmail na dekh paili. Internet aur app password jaancha.',
        'battery_saver_on': 'Battery saver on ba: wake word band, nudges band, aur hum chhot jawab deb.',
        'battery_saver_off': 'Battery saver band ba.',
        'battery_saver_low': 'Battery {percent} percent ba. Ka battery saver on kar di?',
        'battery_saver_status': 'Battery saver {state} ba.',
        'followup_remembered': 'Theek ba, hum yaad rakhab ki {topic}.',
        'followup_no_topic': 'Ih baat-cheet me yaad rakhe khatir abhi kuch na ba.',
        'followup_no_last': 'Aage badhe khatir abhi kuch na ba — pahile humse kuch puchha.',
        'quiz_which_subject': 'Kaun subject? DBMS, Networks ya Python kaha.',
        'quiz_subjects': 'Humra paas ih subject ke quiz ba: {subjects}.',
        'ocr_failed': 'Maaf kara, ih photo padh na paili. Saaf photo aazmawa.',
        'translate_fail': 'Maaf kara, anuvaad na ho pail. Thora der me phir koshish kara.',
        'sos_contact_failed': 'Maaf kara, ih contact sahaj na pail. Naam aur 10 anka ke number kaha.',
        'snooze_set': 'Theek ba, {label} baad phir yaad debaib.',
        'snooze_fired': 'Phir se yaad dewat hain: {text}.',
        'snooze_none': 'Abhi snooze kare khatir kuch na ba.',
        'diary_expenses': '{count} kharcha me {total} rupiya kharcha bhail',
        'diary_study': '{count} focus session',
        'diary_habits': 'aadat poora bhail: {items}',
        'diary_reminders': '{count} reminder bajal',
        'diary_deadlines': 'jald ke deadline: {items}',
        # v3.8.0 (Worker E) — extra small skills (same set as laptop peter/extras.py)
        'password_generated': 'Ih raha naya {length} akshar ke password — hum ihke sirf ek baar dikha rhe hain, sahajab na.',
        'password_how': 'Jaise kaha: generate a password, ya generate a password 16.',
        'coin_heads': 'Chit!',
        'coin_tails': 'Pat!',
        'dice_result': 'Pasa {value} aail.',
        'dice_result_many': 'Pasa {values} aail — kul {total}.',
        'dice_how': 'Jaise kaha: roll a dice, ya roll 3 dice.',
        'random_number': '{low} se {high} ke beech ek random number {value} ba.',
        'random_number_how': 'Jaise kaha: random number between 1 and 100.',
        'random_choice': 'Hum {choice} chunat hain.',
        'random_choice_how': 'Jaise kaha: pick between tea and coffee.',
        'random_fact': 'Ek rochak tathya: {fact}',
        'stopwatch_started': 'Stopwatch shuru ho gail.',
        'stopwatch_already': 'Stopwatch pahile se chal rhe ba.',
        'stopwatch_stopped': 'Stopwatch {elapsed} par rukal.',
        'stopwatch_status': 'Stopwatch: abhi le {elapsed}.',
        'stopwatch_not_running': 'Stopwatch chal na rhe ba. Kaha: start stopwatch.',
        'stopwatch_reset': 'Stopwatch reset ho gail.',
        'stopwatch_how': 'Kaha: start stopwatch, stop stopwatch, ya reset stopwatch.',
        'days_until_future': '{date} tak {days} din baaki ba.',
        'days_until_today': 'Uh aaj hi ba!',
        'days_until_past': 'Uh {days} din pahile rahal, {date} ke.',
        'days_between': '{date1} se {date2} ke beech {days} din ba.',
        'days_until_how': 'Jaise kaha: how many days until 25 december.',
        'time_in_city': '{city} me abhi {time} bajal ba, {date} ba.',
        'time_city_unknown': 'Maaf kara, humke {city} ke time zone na pata.',
        'time_city_how': 'Jaise kaha: time in London.',
        'time_zone_unavailable': 'Maaf kara, ih device par time zone data na ba.',
        'bmi_result': 'Tohar BMI {bmi} ba — {category}.',
        'bmi_underweight': 'kam vazan',
        'bmi_normal': 'samanya',
        'bmi_overweight': 'zyada vazan',
        'bmi_obese': 'motapa',
        'bmi_how': 'Jaise kaha: BMI 70 kg 175 cm.',
        'palindrome_yes': '{word} ek palindrome ba.',
        'palindrome_no': '{word} palindrome na ba.',
        'palindrome_how': 'Jaise kaha: palindrome madam.',
        'word_count_result': '"{text}" me {words} shabd aur {chars} akshar ba.',
        'word_count_one': '"{text}" me 1 shabd aur {chars} akshar ba.',
        'word_count_how': 'Jaise kaha: word count hello world.',
        'even_result': '{number} sam ba.',
        'odd_result': '{number} visham ba.',
        'even_odd_how': 'Jaise kaha: 42 even or odd.',
        'prime_yes': '{number} ek prime number ba.',
        'prime_no': '{number} prime number na ba.',
        'prime_too_big': 'Ih number humra khatir bahut bad ba — chhota number aazmawa.',
        'prime_how': 'Jaise kaha: is 17 a prime number.',
        'interest_result': 'Sadharan byaaj {interest} ba. Kul rakam: {total}.',
        'compound_result': 'Chakravriddhi byaaj {interest} ba. Kul rakam: {total}.',
        'interest_how': 'Jaise kaha: simple interest 10000 at 5 percent for 2 years.',
        'emi_result': 'EMI {emi} prati mahina ba. Kul byaaj: {interest}, kul bhugtan: {total}.',
        'emi_how': 'Jaise kaha: EMI 500000 at 10 percent for 5 years.',
        'percent_of': '{value} ke {percent} percent {result} ba.',
        'percent_is': '{part}, {whole} ke {percent} percent ba.',
        'percent_change': '{old} se {new} tak {percent} percent {direction} ba.',
        'percent_increase': 'badhottari',
        'percent_decrease': 'kami',
        'percentage_how': 'Jaise kaha: 20 percent of 500, ya 50 is what percent of 200.',
        'age_result': 'Umar {years} saal, {months} mahina aur {days} din ba.',
        'age_future': 'Uh tarikh aane wala samay me ba.',
        'age_how': 'Jaise kaha: how old am I born 15 August 2010.',
        'temp_result': '{value} {src}, {result} {dst} ke barabar ba.',
        'temp_how': 'Jaise kaha: 30 celsius to fahrenheit.',
        'ascii_of': '{char} ke ASCII code {code} ba.',
        'char_of': '{code} number ke akshar {char} ba.',
        'ascii_range': 'Hum sirf 32 se 126 tak ke akshar bata sakat hain.',
        'ascii_how': 'Jaise kaha: ASCII of A, ya ASCII 65.',
        'leap_yes': '{year} leap saal ba.',
        'leap_no': '{year} leap saal na ba.',
        'leap_how': 'Jaise kaha: is 2028 a leap year.',
        'days_in_month': '{month} {year} me {days} din ba.',
        'days_in_month_how': 'Jaise kaha: how many days in February 2028.',
        'square_result': '{number} ke varg {result} ba.',
        'cube_result': '{number} ke ghan {result} ba.',
        'sqrt_result': '{number} ke vargmool {result} ba.',
        'cbrt_result': '{number} ke ghanmool {result} ba.',
        'sqrt_negative': 'Negative number ke asli square root na hola.',
        'power_how': 'Jaise kaha: square root of 144, ya cube of 5.',
        'tip_result': 'Tip {tip} ba. Kul: {total}.',
        'tip_how': 'Jaise kaha: tip 15 percent on 500.',
        'weekday_result': '{date}, {day} ba.',
        'weekday_how': 'Jaise kaha: what day is 15 August 2027.',
    },
}

def msg(key: str, lang: str = "hi", **kwargs) -> str:
    """A core reply in the given language (Hindi by default).

    Falls back bho -> hi -> en so a missing Bhojpuri line still speaks
    Hindi instead of failing (same as the laptop side). An unknown
    language falls back to Hindi, the phone default.
    """
    chains = {"bho": ("bho", "hi", "en"), "hi": ("hi", "en"), "en": ("en",)}
    for candidate in chains.get(lang, ("hi", "en")):
        template = (STRINGS.get(candidate) or {}).get(key)
        if template is not None:
            return template.format(**kwargs)
    return key


def _lang_of(ctx) -> str:
    """Reply language of a handler context (FakeCtx in tests has none)."""
    lang = getattr(ctx, "lang", "hi")
    return lang if lang in ("hi", "en", "bho") else "hi"


def recognition_languages(lang: str) -> tuple[str, ...]:
    """Speech-recognition languages to try, in order. Hindi first.

    Bhojpuri has no Google recognition language; the Hindi one hears
    Roman Bhojpuri well enough (same as the laptop side).
    """
    if lang == "bho":
        return ("hi-IN", "en-IN")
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
        if isinstance(data, dict) and data.get("lang") in ("hi", "en", "bho"):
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


#: Longest expression accepted: voice arithmetic is short, and a cap
#: bounds the work ``eval`` can do on one command.
_MAX_EXPR_LEN = 100


def safe_calculate(expression: str) -> float | int:
    """Evaluate simple arithmetic. Raises ValueError for anything else.

    Only digits, spaces and ``+ - * / ( ) . %`` are allowed, so no code
    can sneak in through the expression. ``**`` is rejected: the
    character class would otherwise allow it, and ``9**9**9`` would
    try to build a ~370M-digit number and hang the assistant.
    Division/modulo by zero and float overflow are normalised to
    ValueError too, so callers only ever have to handle one error
    (v3.8.0, Worker E: "calculate 1/0" used to raise ZeroDivisionError
    out of ``_calculate`` and kill the run loop).
    """
    expr = expression.strip()
    if not expr or len(expr) > _MAX_EXPR_LEN or "**" in expr:
        raise ValueError("Only simple arithmetic is supported.")
    if not _ARITHMETIC.fullmatch(expr):
        raise ValueError("Only simple arithmetic is supported.")
    try:
        return eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - digits/operators only
    except (ZeroDivisionError, OverflowError) as exc:
        raise ValueError(str(exc)) from exc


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


def _load_first_existing(paths) -> dict:
    """Load the first candidate that exists and parses to a non-empty dict."""
    for path in paths:
        if os.path.exists(path):
            data = load_knowledge_file(path)
            if data:
                return data
    return {}


def load_knowledge() -> dict:
    """Profile knowledge: ~/.peter/profile/ first, then repo, then example."""
    return _load_first_existing(
        [
            os.path.join(PROFILE_DIR, "knowledge.json"),
            KNOWLEDGE_PATH,
            KNOWLEDGE_EXAMPLE_PATH,
        ]
    )


def load_private_info() -> dict:
    """Local-only private facts: profile dir first, then the repo root."""
    return _load_first_existing(
        [os.path.join(PROFILE_DIR, "my_info_private.json"), PRIVATE_PATH]
    )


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


KNOWLEDGE = load_knowledge()
PRIVATE_INFO = load_private_info()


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


BHOJPURI_QUOTES = [
    "Bhavishya ke sabse achha bhavishyavani use banana ba.",
    "Mehnat karne wala ke kabhi haar na hola.",
    "Chhota chhota kadam roz bhi bada nateeja de la.",
    "Seekha jaise hamesha jeena ba, jiya jaise kal marna ba.",
    "Sapna dekha aur use poora kara ke dikhawa.",
]


def random_quote(lang: str = "en") -> str:
    """A motivational quote in the reply language."""
    if lang == "hi":
        return random.choice(HINDI_QUOTES)
    if lang == "bho":
        return random.choice(BHOJPURI_QUOTES)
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


# --------------------------------------------------------------------------
# Bhojpuri command words (v3.3.0) — Roman Bhojpuri -> the English words
# Peter understands. Same table as the laptop side (peter/features.py).
# There is no native Bhojpuri TTS engine, so Bhojpuri replies are written
# in Roman script and read by the Hindi TTS voice: intelligible, but not
# a native Bhojpuri voice.
# --------------------------------------------------------------------------

BHOJPURI_WORDS = {
    "ka": "what",
    "ba": "is",
    "kahan": "where",
    "kaun": "who",
    "kaisan": "how",
    "kab": "when",
    "kitna": "how",
    "hamar": "my",
    "tohar": "your",
    "naam": "name",
    "samay": "time",
    "bajal": "time",
    "mausam": "weather",
    "khabar": "news",
    "samachar": "news",
    "kharcha": "expense",
    "batawa": "tell",
    "suna": "tell",
    "khol": "open",
    "khola": "open",
    "band": "stop",
    "padhai": "study",
    "likha": "note",
    "matlab": "meaning",
    "gaana": "play",
    "mazaak": "joke",
    "ke": "",
    "chahi": "",
    "rahal": "is",
    "kaila": "did",
}

_BHOJPURI_PHRASES = {
    "ka haal ba": "hello",
    "kaa ba": "what is",
    "ka ba": "what is",
    "suprabhat": "good morning",
}


def translate_bhojpuri(query: str) -> str:
    """Replace Roman-Bhojpuri words (and the "ka haal ba" greeting) with
    the English words Peter understands."""
    low = query.lower()
    for phrase, english in _BHOJPURI_PHRASES.items():
        low = low.replace(phrase, english)

    def _swap(match):
        return BHOJPURI_WORDS.get(match.group(0), match.group(0))

    return _HINDI_WORD_RE.sub(_swap, low)


_BHOJPURI_WEEKDAYS = [
    "Somvaar", "Mangalvaar", "Budhvaar", "Guruvaar", "Shukrvaar", "Shanivaar", "Ravivaar",
]
_BHOJPURI_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _bhojpuri_daypart(hour: int) -> str:
    if 5 <= hour < 12:
        return "subah"
    if 12 <= hour < 17:
        return "dopahar"
    if 17 <= hour < 21:
        return "shaam"
    return "raat"


def format_time_bhojpuri(moment) -> str:
    """'shaam 5:21' style 12-hour time for Bhojpuri replies (Roman)."""
    hour12 = moment.hour % 12 or 12
    return f"{_bhojpuri_daypart(moment.hour)} {hour12}:{moment.minute:02d}"


def format_date_bhojpuri(moment) -> str:
    """'Ravivaar, 29 November 2026' style date for Bhojpuri replies."""
    return (
        f"{_BHOJPURI_WEEKDAYS[moment.weekday()]}, "
        f"{moment.day} {_BHOJPURI_MONTHS[moment.month - 1]} {moment.year}"
    )


def greeting_for_hour(hour: int, lang: str = "en") -> str:
    """Good morning / afternoon / evening / night for a 0-23 hour."""
    if lang == "bho":
        if 5 <= hour < 12:
            return "Suprabhat"
        if 12 <= hour < 17:
            return "Namaste"
        if 17 <= hour < 21:
            return "Shubh sandhya"
        return "Shubh ratri"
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


def build_sync_data(memory: dict, schedules: list, reminders: list | None = None,
                    habits: dict | None = None, alarms: list | None = None) -> dict:
    """Assemble a sync payload from local data (timestamps = export time).

    v3.4.0: ``habits`` and ``alarms`` ride along too (merged by
    content on import, same as the laptop side). Old sync files
    without those keys still import fine.
    """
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
        "habits": dict(habits or {}),
        "alarms": list(alarms or []),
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


def merge_habit_data(local: dict, incoming: dict) -> tuple[dict, int]:
    """Merge habit dicts: union of done dates per habit. Returns (merged, added)."""
    merged = dict(local or {})
    added = 0
    for name, habit in (incoming or {}).items():
        if not isinstance(habit, dict):
            continue
        existing = merged.get(name)
        if existing is None:
            merged[name] = {"done": list(habit.get("done") or [])}
            added += 1
            continue
        done = set(existing.get("done") or [])
        for day in habit.get("done") or []:
            if day not in done:
                done.add(day)
                added += 1
        existing["done"] = sorted(done)
    return merged, added


def merge_alarm_lists(local: list, incoming: list) -> tuple[list, int]:
    """Merge daily alarms, deduping by time. Returns (merged, added)."""
    merged = list(local or [])
    seen = {str(e.get("time")) for e in merged if isinstance(e, dict)}
    added = 0
    for entry in incoming or []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("time"))
        if key not in seen:
            seen.add(key)
            merged.append(entry)
            added += 1
    return merged, added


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
    habits_raw = load_json_file(HABITS_PATH)
    habits = habits_raw.get("habits", {}) if isinstance(habits_raw, dict) else {}
    alarms = load_json_file(ALARMS_PATH)
    if not isinstance(alarms, list):
        alarms = []
    payload = build_sync_data(memory, schedules, reminders, habits, alarms)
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
    local_raw = load_json_file(HABITS_PATH)
    local_habits = local_raw.get("habits", {}) if isinstance(local_raw, dict) else {}
    incoming_habits = incoming.get("habits") or {}
    if isinstance(incoming_habits, dict) and "habits" in incoming_habits:
        incoming_habits = incoming_habits.get("habits") or {}
    merged_habits, added_habits = merge_habit_data(local_habits, incoming_habits)
    counts["habits"] = added_habits
    # Only write the file when something merged in or it already
    # exists — importing an old sync file must not create empty
    # habits/alarms files on the device.
    if added_habits or os.path.exists(HABITS_PATH):
        save_json_file(HABITS_PATH, {"habits": merged_habits})
    local_alarms = load_json_file(ALARMS_PATH)
    if not isinstance(local_alarms, list):
        local_alarms = []
    merged_alarms, added_alarms = merge_alarm_lists(
        local_alarms, incoming.get("alarms") or []
    )
    counts["alarms"] = added_alarms
    if added_alarms or os.path.exists(ALARMS_PATH):
        save_json_file(ALARMS_PATH, merged_alarms)
    if new_reminders:
        try:
            with open(REMINDERS_PATH, "a", encoding="utf-8") as f:
                for line in new_reminders:
                    f.write(line + "\n")
        except OSError:
            pass
    return counts


# ------------------------------------------------------------- v3.4.0
# Train status, quiz mode, photo OCR, emergency SOS, snooze +
# recurring alarms, habits + diary, proactive nudges, Telegram,
# YouTube stats, Gmail, fast startup (lazy heavy imports) and
# multi-turn conversation. Mirrors the laptop modules in peter/
# (train.py, quiz.py, ocr.py, sos.py, alarms.py, habits.py,
# diary.py, nudges.py, telegram_bot.py, youtube_stats.py,
# gmail.py, conversation.py, sync.py) — same file formats and
# matching rules — only the phone parts differ (Termux:API,
# notifications, run_cmd). Everything here is stdlib-only at
# import time: no new heavy top-level imports (fast startup).
#
# Local-only files (phone only, gitignored, never in the repo):
# habits.json, alarms.json, emergency_contact.json, my_train.json,
# train_key.txt, telegram_token.txt, youtube_key.txt,
# gmail_creds.json. Tokens/keys/passwords are never logged.

# v3.4.0 local-only files (phone only, gitignored, never in the repo).
# Same formats as the laptop side so sync can move them (see peter/sync.py).
HABITS_PATH = os.path.join(BASE_DIR, "habits.json")
ALARMS_PATH = os.path.join(BASE_DIR, "alarms.json")
SOS_PATH = os.path.join(BASE_DIR, "emergency_contact.json")
MY_TRAIN_PATH = os.path.join(BASE_DIR, "my_train.json")
TRAIN_KEY_FILE = os.path.join(BASE_DIR, "train_key.txt")
TELEGRAM_TOKEN_FILE = os.path.join(BASE_DIR, "telegram_token.txt")
YOUTUBE_KEY_FILE = os.path.join(BASE_DIR, "youtube_key.txt")
GMAIL_CREDS_FILE = os.path.join(BASE_DIR, "gmail_creds.json")
# Question banks ship in the repo root (quiz/*.json), one level up.
QUIZ_DIR = os.path.normpath(os.path.join(BASE_DIR, "..", "quiz"))
# Alex's public alex-plays channel — a public identifier, not a secret.
YOUTUBE_CHANNEL_ID = "UC0000000000000000000000"


def _shorten_reply(text: str) -> str:
    """First sentence of ``text`` only (battery saver: short replies).

    A terminator only counts when followed by a space or the end, so
    "100.5 rupees" is not cut in half.
    """
    if not isinstance(text, str):
        return text
    match = re.search(r"[.!?।](\s|$)", text)
    if not match:
        return text
    return text[: match.start() + 1].strip()


def _note(ctx, topic: str | None = None, city: str | None = None) -> None:
    """Record the topic/city in the session context (v3.4.0 multi-turn).

    A handler context without a context (e.g. FakeCtx in tests) is
    fine — a missing context must never break a skill.
    """
    context = getattr(ctx, "context", None)
    if context is None:
        return
    if topic:
        context.note_topic(topic)
    if city:
        context.note_city(city)


# ------------------------------------------------------------- train
# RailwayAPI v2 (free tier) endpoints, same as peter/train.py.
# Honest position: the free no-key sources were tested live on
# 30 Nov 2026 and all fail (etrain.info 404, confirmtkt 404,
# railwayapi no-key unreachable, ixigo 403), so a key is required.
# Live data depends on the provider and may be delayed.

PNR_RE = re.compile(r"\b(\d{10})\b")
TRAIN_NO_RE = re.compile(r"\b(\d{5})\b")
TRAIN_PNR_URL = "https://api.railwayapi.com/v2/pnr-status/pnr/{pnr}/apikey/{key}/"
TRAIN_LIVE_URL = "https://api.railwayapi.com/v2/live/train/{train}/date/{date}/apikey/{key}/"


def load_train_key(base_dir: str | None = None) -> str | None:
    """Train API key from the environment or the local key file.

    The key value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    key = os.environ.get("PETER_TRAIN_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(base_dir, "train_key.txt"), encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def load_my_train(path: str | None = None) -> dict:
    """Saved train ({"pnr": ..., "train_no": ...}) or {} when unset."""
    path = MY_TRAIN_PATH if path is None else path
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    pnr = str(data.get("pnr") or "").strip()
    if PNR_RE.fullmatch(pnr):
        out["pnr"] = pnr
    train_no = str(data.get("train_no") or "").strip()
    if TRAIN_NO_RE.fullmatch(train_no):
        out["train_no"] = train_no
    return out


def save_my_train(path: str | None = None, pnr: str | None = None,
                  train_no: str | None = None) -> dict:
    """Save the PNR / train number. Returns the saved dict."""
    path = MY_TRAIN_PATH if path is None else path
    current = load_my_train(path)
    if pnr and PNR_RE.fullmatch(pnr):
        current["pnr"] = pnr
    if train_no and TRAIN_NO_RE.fullmatch(train_no):
        current["train_no"] = train_no
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2)
    except OSError:
        return {}
    return current


def parse_pnr_status(data: dict) -> dict | None:
    """Normalise a RailwayAPI v2 PNR response (same as peter/train.py)."""
    if not isinstance(data, dict):
        return None
    if data.get("response_code") not in (200, "200", None):
        if data.get("response_code") is not None:
            return None
    pnr = str(data.get("pnr") or "")
    if not PNR_RE.fullmatch(pnr):
        return None
    train = data.get("train") or {}
    from_station = data.get("from_station") or {}
    to_station = data.get("to_station") or {}
    passengers = []
    for entry in data.get("passengers") or []:
        if not isinstance(entry, dict):
            continue
        passengers.append(
            {
                "booking": str(entry.get("booking_status") or ""),
                "current": str(entry.get("current_status") or ""),
            }
        )
    return {
        "pnr": pnr,
        "train_name": str(train.get("name") or ""),
        "train_no": str(train.get("number") or ""),
        "from": str(from_station.get("name") or from_station.get("code") or ""),
        "to": str(to_station.get("name") or to_station.get("code") or ""),
        "doj": str(data.get("doj") or ""),
        "chart_prepared": bool(data.get("chart_prepared", False)),
        "passengers": passengers,
    }


def parse_live_status(data: dict) -> dict | None:
    """Normalise a RailwayAPI v2 live-running-status response."""
    if not isinstance(data, dict):
        return None
    if data.get("response_code") not in (200, "200", None):
        if data.get("response_code") is not None:
            return None
    train = data.get("train") or {}
    train_no = str(train.get("number") or data.get("train_number") or "")
    if not train_no:
        return None
    position = str(data.get("position") or "")
    current = data.get("current_station") or {}
    return {
        "train_name": str(train.get("name") or ""),
        "train_no": train_no,
        "position": position,
        "current_station": str(current.get("name") or current.get("code") or ""),
    }


def _fetch_train_json(url: str, opener=None) -> dict | None:
    open_url = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.4"})
        with open_url(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        log.warning("Train API request failed.")
        return None


def fetch_pnr_status(pnr: str, api_key: str, opener=None) -> dict | None:
    """PNR status from the provider. None on any failure."""
    if not pnr or not api_key:
        return None
    url = TRAIN_PNR_URL.format(pnr=pnr, key=api_key)
    return parse_pnr_status(_fetch_train_json(url, opener) or {})


def fetch_live_status(train_no: str, date_str: str, api_key: str,
                      opener=None) -> dict | None:
    """Live running status for a train number on a date (DD-MM-YYYY)."""
    if not train_no or not api_key:
        return None
    url = TRAIN_LIVE_URL.format(train=train_no, date=date_str, key=api_key)
    return parse_live_status(_fetch_train_json(url, opener) or {})


def pnr_reply_lines(status: dict) -> list[str]:
    """Short spoken lines for a parsed PNR status."""
    lines = []
    if status.get("train_name") or status.get("train_no"):
        lines.append(
            f"{status.get('train_name', '')} {status.get('train_no', '')}".strip()
        )
    route = " to ".join(p for p in (status.get("from"), status.get("to")) if p)
    if route:
        lines.append(route)
    if status.get("doj"):
        lines.append(f"date {status['doj']}")
    for i, passenger in enumerate(status.get("passengers") or [], start=1):
        current = passenger.get("current") or passenger.get("booking") or "unknown"
        lines.append(f"passenger {i}: {current}")
    if status.get("chart_prepared"):
        lines.append("chart is prepared")
    return lines


# ------------------------------------------------------------- quiz
# Same banks and matching rules as peter/quiz.py.

def load_bank(subject: str, quiz_dir: str) -> list[dict]:
    """Questions for a subject, or [] when the bank is missing/broken."""
    name = re.sub(r"[^a-z0-9]+", "", (subject or "").lower())
    if not name:
        return []
    try:
        with open(os.path.join(quiz_dir, f"{name}.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    questions = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        options = entry.get("options") or []
        answer = entry.get("answer")
        if not entry.get("q") or len(options) < 2:
            continue
        try:
            answer = int(answer)
        except (TypeError, ValueError):
            continue
        if not 0 <= answer < len(options):
            continue
        questions.append(
            {
                "q": str(entry["q"]),
                "options": [str(o) for o in options],
                "answer": answer,
                "explain": str(entry.get("explain") or ""),
            }
        )
    return questions


def list_subjects(quiz_dir: str) -> list[str]:
    """Subjects with a bank file (sorted, without the .json suffix)."""
    try:
        names = os.listdir(quiz_dir)
    except OSError:
        return []
    return sorted(name[:-5] for name in names if name.endswith(".json"))


def _quiz_normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def check_answer(question: dict, given: str) -> bool:
    """True when ``given`` matches the correct option.

    Accepts the option letter (a/b/c/d), the option number (1-4), or
    the option text itself (case-insensitive, substring either way).
    A single letter only counts when it is the whole answer: "b"
    alone means option B, but "b" inside "database..." must not
    match (v3.6.0 A15 fix for the v3.4.0 quirk — mirrors peter/quiz.py).
    """
    given_norm = _quiz_normalise(given)
    if not given_norm:
        return False
    options = question["options"]
    answer = question["answer"]
    correct = options[answer]
    correct_norm = _quiz_normalise(correct)
    letter = given_norm.split()[-1] if given_norm.split() else ""
    if len(letter) == 1 and letter in "abcd"[: len(options)]:
        if given_norm in (letter, f"option {letter}"):
            if ord(letter) - ord("a") == answer:
                return True
            return False
    if given_norm.isdigit() or (
        given_norm.split()[-1].isdigit()
        and given_norm.replace("option", "").strip().isdigit()
    ):
        num = int(given_norm.split()[-1])
        if num - 1 == answer:
            return True
    if given_norm == correct_norm:
        return True
    if len(given_norm) > 1 and (
        given_norm in correct_norm or correct_norm in given_norm
    ):
        return True
    return False


def format_question(question: dict, number: int, total: int,
                    lang: str = "en") -> str:
    """One spoken question with its options."""
    letters = "abcd"
    options = " ".join(
        f"{letters[i]}: {opt}" for i, opt in enumerate(question["options"])
    )
    return msg(
        "quiz_question", lang, number=number, total=total,
        question=question["q"], options=options,
    )


class QuizSession:
    """One quiz run: asks questions in order, tracks the score."""

    def __init__(self, subject: str, questions: list[dict]):
        self.subject = subject
        self.questions = list(questions)
        self.index = 0
        self.score = 0
        self.answered = 0

    @property
    def total(self) -> int:
        return len(self.questions)

    @property
    def finished(self) -> bool:
        return self.index >= len(self.questions)

    def current(self) -> dict | None:
        """The question being asked, or None when finished."""
        if self.finished:
            return None
        return self.questions[self.index]

    def answer(self, given: str) -> tuple[bool, str]:
        """Check ``given`` for the current question.

        Returns (correct, correct_option_text) and advances.
        """
        question = self.current()
        if question is None:
            return False, ""
        correct = check_answer(question, given)
        self.answered += 1
        if correct:
            self.score += 1
        self.index += 1
        return correct, question["options"][question["answer"]]

    def score_line(self) -> str:
        """E.g. "7 out of 10"."""
        return f"{self.score} out of {self.answered}"


# ------------------------------------------------------------- photo OCR
# Tesseract via run_cmd (same as peter/ocr.py). Needs one install:
# `pkg install tesseract` on Termux — Peter says so plainly when it
# is missing instead of pretending to have read the photo.

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")


def tesseract_available() -> bool:
    """True when the `tesseract` binary is on this device."""
    return shutil.which("tesseract") is not None


def ocr_image(path: str, lang: str = "eng+hin", runner=None) -> str | None:
    """Text in an image, or None when it cannot be read.

    ``runner`` is a ``(args, timeout) -> (ok, stdout)`` callable like
    :func:`run_cmd` (tests pass a fake). Returns None when Tesseract
    is missing, the file is missing, or nothing readable is found.
    """
    if not path or not os.path.isfile(path):
        return None
    if runner is None and not tesseract_available():
        return None
    run = runner or run_cmd
    ok, out = run(
        ["tesseract", path, "stdout", "--psm", "6", "-l", lang], timeout=60
    )
    if not ok:
        return None
    text = " ".join((out or "").split())
    return text or None


def latest_photo(folders: list[str]) -> str | None:
    """Newest image file in any of ``folders`` (camera roll first)."""
    newest: str | None = None
    newest_mtime = -1.0
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not name.lower().endswith(IMAGE_EXTS):
                continue
            path = os.path.join(folder, name)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            if mtime > newest_mtime:
                newest_mtime = mtime
                newest = path
    return newest


def find_image_file(name: str, search_roots: list[str]) -> str | None:
    """Find an image by (partial) file name under the search roots."""
    needle = (name or "").strip().lower()
    if not needle:
        return None
    for root in search_roots:
        for dirpath, _dirs, files in os.walk(root):
            for filename in files:
                if not filename.lower().endswith(IMAGE_EXTS):
                    continue
                if needle in filename.lower():
                    return os.path.join(dirpath, filename)
    return None


# ------------------------------------------------------------- emergency SOS
# Same shapes as peter/sos.py. SOS is deliberately NOT PIN-gated and
# NOT voice-checked: asking for a PIN in an emergency would defeat
# its purpose. That tradeoff is stated plainly in the README.
# The SMS text is never logged (it is only passed to termux-sms-send).

_SOS_NUMBER_RE = re.compile(r"(\+?\d[\d\s\-]{8,14}\d)")


def load_emergency_contact(path: str | None = None) -> dict | None:
    """Saved {"name", "number"} or None when unset."""
    path = SOS_PATH if path is None else path
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    name = str(data.get("name") or "").strip()
    number = re.sub(r"[\s\-]", "", str(data.get("number") or ""))
    if not name or not number:
        return None
    return {"name": name, "number": number}


def save_emergency_contact(path: str, name: str, number: str) -> dict | None:
    """Save the emergency contact. None when the number looks invalid."""
    number = re.sub(r"[\s\-]", "", (number or "").strip())
    name = (name or "").strip()
    if not name or not re.fullmatch(r"\+?\d{10,15}", number):
        return None
    contact = {"name": name, "number": number}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(contact, f, indent=2)
    except OSError:
        return None
    return contact


def parse_emergency_contact(text: str) -> tuple[str, str] | None:
    """Parse "emergency contact mom 1111111111" -> ("mom", "1111111111")."""
    low = (text or "").strip().lower()
    match = _SOS_NUMBER_RE.search(low)
    if not match:
        return None
    number = re.sub(r"[\s\-]", "", match.group(1))
    name = low[: match.start()] + " " + low[match.end():]
    for word in ("emergency contact", "emergency", "contact", "set", "save"):
        name = name.replace(word, " ")
    name = " ".join(name.split()).strip(" .")
    if not name or not re.fullmatch(r"\+?\d{10,15}", number):
        return None
    return name, number


def build_sos_message(user_name: str, location_text: str | None) -> str:
    """The SOS text: who, what, and where (when location is known)."""
    text = (
        f"EMERGENCY SOS from {user_name}: I need help. "
        "Please call me as soon as you can."
    )
    if location_text:
        text += f" My location: {location_text}."
    return text


def get_live_location_text() -> str | None:
    """Live location as a Google Maps link, or None when GPS fails."""
    ok, out = run_cmd(["termux-location", "-p", "gps", "-r", "once"], timeout=30)
    if not ok:
        return None
    try:
        data = json.loads(out)
        lat, lon = data["latitude"], data["longitude"]
    except (ValueError, KeyError, TypeError):
        return None
    return f"https://maps.google.com/?q={lat},{lon}"


# ------------------------------------------------------------- recurring alarms
# Same {"time", "label", "last_fired"} shape as peter/alarms.py.

def _load_alarms(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def _save_alarms(path: str, alarms: list) -> bool:
    return save_json_file(path, alarms)


def add_daily_alarm(path: str, hour: int, minute: int, label: str = "") -> dict | None:
    """Add (or replace) a daily alarm at HH:MM. Returns the entry."""
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    alarms = _load_alarms(path)
    time_label = f"{hour:02d}:{minute:02d}"
    alarms = [a for a in alarms if a.get("time") != time_label]
    entry = {"time": time_label, "label": (label or "").strip(), "last_fired": ""}
    alarms.append(entry)
    alarms.sort(key=lambda a: a.get("time", ""))
    return entry if _save_alarms(path, alarms) else None


def cancel_alarm(path: str, hour: int, minute: int) -> bool:
    """Cancel the daily alarm at HH:MM. False when there was none."""
    time_label = f"{hour:02d}:{minute:02d}"
    alarms = _load_alarms(path)
    kept = [a for a in alarms if a.get("time") != time_label]
    if len(kept) == len(alarms):
        return False
    return _save_alarms(path, kept)


def list_alarms(path: str) -> list[dict]:
    """All daily alarms, sorted by time."""
    alarms = _load_alarms(path)
    return sorted(alarms, key=lambda a: a.get("time", ""))


def due_alarms(alarms: list, now: datetime.datetime | None = None) -> list[dict]:
    """Alarms whose HH:MM is now and that have not fired today."""
    now = now or datetime.datetime.now()
    today = now.strftime("%Y-%m-%d")
    current = now.strftime("%H:%M")
    due = []
    for alarm in alarms:
        if not isinstance(alarm, dict):
            continue
        if alarm.get("time") != current:
            continue
        if alarm.get("last_fired") == today:
            continue
        due.append(alarm)
    return due


def mark_fired(alarms: list, alarm: dict, today: str | None = None) -> None:
    """Record that ``alarm`` fired today (in-place)."""
    today = today or datetime.date.today().isoformat()
    alarm["last_fired"] = today


def next_alarm_time(hour: int, minute: int,
                    now: datetime.datetime | None = None) -> datetime.datetime:
    """Next occurrence of HH:MM (today, or tomorrow when it passed)."""
    now = now or datetime.datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += datetime.timedelta(days=1)
    return target


# ------------------------------------------------------------- habits
# Same {"habits": {name: {"done": [dates]}}} shape as peter/habits.py.

def _load_habits(path: str) -> dict:
    data = load_json_file(path)
    if not isinstance(data, dict):
        return {"habits": {}}
    habits = data.get("habits")
    if not isinstance(habits, dict):
        data["habits"] = {}
    return data


def list_habits(path: str) -> list[str]:
    """Habit names, in the order they were added."""
    return list(_load_habits(path).get("habits", {}).keys())


def add_habit(path: str, name: str) -> bool:
    """Add a habit. False when the name is empty or already exists."""
    name = (name or "").strip().lower()
    if not name:
        return False
    data = _load_habits(path)
    if name in data["habits"]:
        return False
    data["habits"][name] = {"done": []}
    return save_json_file(path, data)


def mark_done(path: str, name: str, day: datetime.date | None = None) -> int | None:
    """Mark a habit done for ``day`` (today by default).

    Returns the new streak, or None when the habit does not exist.
    """
    day = day or datetime.date.today()
    data = _load_habits(path)
    name = (name or "").strip().lower()
    habit = data["habits"].get(name)
    if habit is None:
        return None
    done = habit.get("done")
    if not isinstance(done, list):
        done = []
        habit["done"] = done
    key = day.isoformat()
    if key not in done:
        done.append(key)
        done.sort()
    save_json_file(path, data)
    return streak(path, name, day)


def streak(path: str, name: str, today: datetime.date | None = None) -> int:
    """Consecutive days ending today (or yesterday when today is missed).

    A habit done yesterday but not yet today still counts its streak.
    """
    today = today or datetime.date.today()
    data = _load_habits(path)
    habit = data["habits"].get((name or "").strip().lower())
    if habit is None:
        return 0
    done = set(habit.get("done") or [])
    count = 0
    day = today
    if day.isoformat() not in done:
        day = day - datetime.timedelta(days=1)
    while day.isoformat() in done:
        count += 1
        day = day - datetime.timedelta(days=1)
    return count


def done_on(path: str, day: datetime.date | None = None) -> list[str]:
    """Habits done on ``day`` (today by default)."""
    day = day or datetime.date.today()
    key = day.isoformat()
    data = _load_habits(path)
    return [
        name
        for name, habit in data["habits"].items()
        if isinstance(habit, dict) and key in (habit.get("done") or [])
    ]


def streaks_all(path: str, today: datetime.date | None = None) -> dict[str, int]:
    """Current streak of every habit."""
    today = today or datetime.date.today()
    return {name: streak(path, name, today) for name in list_habits(path)}


# ------------------------------------------------------------- daily diary
# Same shape as peter/diary.py: today from local files only.

def build_diary(today: datetime.date | None = None) -> dict:
    """Today's diary numbers, ready to be spoken.

    Returns {"date", "expenses_today", "expense_count", "pomodoros",
    "reminders_fired", "habits_done", "habits_total",
    "deadlines_soon": [{"subject", "date"}]}.
    """
    today = today or datetime.date.today()
    today_expenses = expenses_on(EXPENSES_PATH, today)
    schedules = load_json_file(SCHEDULES_PATH)
    fired = 0
    if isinstance(schedules, list):
        fired = sum(
            1
            for entry in schedules
            if isinstance(entry, dict)
            and entry.get("last_fired") == today.isoformat()
        )
    habits_path = HABITS_PATH
    return {
        "date": today.isoformat(),
        "expenses_today": total_expenses(today_expenses),
        "expense_count": len(today_expenses),
        "pomodoros": pomodoros_today(STUDY_PATH, today),
        "reminders_fired": fired,
        "habits_done": done_on(habits_path, today),
        "habits_total": len(list_habits(habits_path)),
        "deadlines_soon": upcoming_deadlines(
            DEADLINES_PATH, days=3, today=today
        ),
    }


# ------------------------------------------------------------- proactive nudges
# Same rules as peter/nudges.py: exam tomorrow/today, class within
# 30 minutes, deadline today / in 2 days. Cheap date arithmetic only.

def due_nudges(now: datetime.datetime, timetable: dict, deadlines: list,
               exam: dict | None = None) -> list[dict]:
    """Nudges due at ``now``.

    ``deadlines`` is a list of {"subject", "date"} (ISO strings).
    ``exam`` is {"subject", "date", "days_left"} or None.
    """
    nudges = []
    today = now.date()
    if exam and exam.get("days_left") == 1:
        nudges.append(
            {
                "id": f"exam-tomorrow-{exam.get('date')}",
                "key": "nudge_exam_tomorrow",
                "subject": exam.get("subject", "exam"),
            }
        )
    if exam and exam.get("days_left") == 0:
        nudges.append(
            {
                "id": f"exam-today-{exam.get('date')}",
                "key": "nudge_exam_today",
                "subject": exam.get("subject", "exam"),
            }
        )
    for entry in classes_today(timetable):
        try:
            hour, minute = (int(p) for p in str(entry.get("time", "")).split(":"))
            start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        except (ValueError, TypeError):
            continue
        delta = (start - now).total_seconds()
        if 0 < delta <= 30 * 60:
            nudges.append(
                {
                    "id": f"class-{today.isoformat()}-{entry.get('time')}",
                    "key": "nudge_class_soon",
                    "subject": entry.get("subject", ""),
                    "minutes": int(delta // 60) or 1,
                }
            )
            break
    for item in deadlines:
        try:
            due = datetime.date.fromisoformat(str(item.get("date", "")))
        except ValueError:
            continue
        days = (due - today).days
        subject = str(item.get("subject", ""))
        if days == 0:
            nudges.append(
                {
                    "id": f"deadline-today-{due.isoformat()}-{subject}",
                    "key": "nudge_deadline_today",
                    "subject": subject,
                }
            )
        elif days == 2:
            nudges.append(
                {
                    "id": f"deadline-2d-{due.isoformat()}-{subject}",
                    "key": "nudge_deadline_soon",
                    "subject": subject,
                    "days": 2,
                }
            )
    return nudges


# ------------------------------------------------------------- Telegram
# Same long-polling bridge as peter/telegram_bot.py (stdlib only).
# The token must NOT be his existing @alex_bot token — that bot
# is a different assistant (n8n + Gemini); Peter on Telegram needs
# its own bot from BotFather. Voice notes are not supported yet.

TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/{method}"


def load_telegram_token(base_dir: str | None = None) -> str | None:
    """Bot token from the environment or the local token file.

    The token value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    token = os.environ.get("PETER_TELEGRAM_TOKEN", "").strip()
    if token:
        return token
    try:
        with open(os.path.join(base_dir, "telegram_token.txt"), encoding="utf-8") as f:
            token = f.read().strip()
    except OSError:
        return None
    return token or None


class TelegramBridge:
    """Long-polling Telegram bot that talks to Peter's command handler.

    ``handler`` is ``text -> reply | None``. ``opener`` is an
    injectable ``urlopen`` (tests pass a fake). ``send`` is injectable
    too (tests capture outgoing messages without HTTP).
    """

    def __init__(self, token: str, handler, api_base: str = TELEGRAM_API_BASE,
                 opener=None, send=None):
        self.token = token
        self.handler = handler
        self.api_base = api_base
        self.opener = opener or urllib.request.urlopen
        self._send = send
        self.offset = 0
        self._stop = threading.Event()

    def _url(self, method: str) -> str:
        return self.api_base.format(token=self.token, method=method)

    def _post_json(self, method: str, payload: dict) -> dict | None:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._url(method),
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.opener(req, timeout=35) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            log.warning("Telegram request failed: %s", method)
            return None

    def send_message(self, chat_id: int, text: str) -> bool:
        """Send one text message. Returns False on failure."""
        if self._send is not None:
            return bool(self._send(chat_id, text))
        result = self._post_json(
            "sendMessage", {"chat_id": chat_id, "text": text}
        )
        return bool(result and result.get("ok"))

    def poll_once(self, timeout: int = 30) -> int:
        """Fetch updates once and answer them. Returns messages handled."""
        result = self._post_json(
            "getUpdates",
            {"offset": self.offset, "timeout": timeout,
             "allowed_updates": ["message"]},
        )
        if not result or not result.get("ok"):
            return 0
        handled = 0
        for update in result.get("result") or []:
            self.offset = int(update.get("update_id", 0)) + 1
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            if chat_id is None:
                continue
            if "voice" in message or "audio" in message:
                self.send_message(
                    chat_id,
                    "Voice notes abhi supported nahi hain — text likh ke bhejo.",
                )
                handled += 1
                continue
            text = (message.get("text") or "").strip()
            if not text:
                continue
            try:
                reply = self.handler(text)
            except Exception:
                log.exception("Telegram handler failed.")
                reply = None
            if reply:
                self.send_message(chat_id, reply)
            handled += 1
        return handled

    def run(self) -> None:
        """Poll until :meth:`stop` is called."""
        while not self._stop.is_set():
            self.poll_once()

    def stop(self) -> None:
        """Stop the polling loop."""
        self._stop.set()


# ------------------------------------------------------------- YouTube stats
# Same as peter/youtube_stats.py. The channel ID is Alex's public
# alex-plays channel — a public identifier, not a secret.

def load_youtube_key(base_dir: str | None = None) -> str | None:
    """YouTube Data API key from the environment or the local key file.

    The key value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    key = os.environ.get("PETER_YOUTUBE_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(base_dir, "youtube_key.txt"), encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        return None
    return key or None


def _parse_yt_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_channel_stats(data: dict) -> dict | None:
    """Normalise a YouTube channels.list response.

    Returns {"title", "subscribers", "views", "videos"} (counts are
    None when YouTube hides them) or None when the payload is unusable.
    """
    if not isinstance(data, dict):
        return None
    items = data.get("items") or []
    if not items or not isinstance(items[0], dict):
        return None
    item = items[0]
    statistics = item.get("statistics") or {}
    snippet = item.get("snippet") or {}
    return {
        "title": str(snippet.get("title") or ""),
        "subscribers": _parse_yt_int(statistics.get("subscriberCount")),
        "views": _parse_yt_int(statistics.get("viewCount")),
        "videos": _parse_yt_int(statistics.get("videoCount")),
    }


def fetch_channel_stats(channel_id: str, api_key: str, opener=None) -> dict | None:
    """Channel statistics from the YouTube Data API. None on failure."""
    if not channel_id or not api_key:
        return None
    url = (
        "https://www.googleapis.com/youtube/v3/channels"
        f"?part=snippet,statistics&id={channel_id}&key={api_key}"
    )
    open_url = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.4"})
        with open_url(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        log.warning("YouTube API request failed.")
        return None
    return parse_channel_stats(data)


# ------------------------------------------------------------- Gmail by voice
# Same as peter/gmail.py: unread count + latest 3 (sender + subject)
# over IMAP. Only headers are read, never bodies. The app password
# is sent only to imap.gmail.com over TLS, and never logged.

GMAIL_IMAP_HOST = "imap.gmail.com"
GMAIL_IMAP_PORT = 993


def load_gmail_creds(base_dir: str | None = None) -> dict | None:
    """{"email", "app_password"} from env or the local creds file.

    The password value is never logged.
    """
    base_dir = BASE_DIR if base_dir is None else base_dir
    address = os.environ.get("PETER_GMAIL_EMAIL", "").strip()
    password = os.environ.get("PETER_GMAIL_APP_PASSWORD", "").strip()
    if address and password:
        return {"email": address, "app_password": password}
    try:
        with open(os.path.join(base_dir, "gmail_creds.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    address = str(data.get("email") or "").strip()
    password = str(data.get("app_password") or data.get("password") or "").strip()
    if not address or not password:
        return None
    return {"email": address, "app_password": password}


def _decode_header(value: str) -> str:
    """Decode an RFC-2047 encoded header to plain text."""
    if not value:
        return ""
    parts = []
    for chunk, charset in email.header.decode_header(value):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(charset or "utf-8", "replace"))
            except (LookupError, UnicodeDecodeError):
                parts.append(chunk.decode("utf-8", "replace"))
        else:
            parts.append(chunk)
    return "".join(parts)


def parse_message_headers(raw: bytes) -> dict:
    """{"from", "subject", "date"} from a raw RFC822 header block."""
    message = email.message_from_bytes(raw)
    sender = _decode_header(str(message.get("From", "")))
    sender = email.utils.parseaddr(sender)[1] or sender
    return {
        "from": sender,
        "subject": _decode_header(str(message.get("Subject", ""))),
        "date": str(message.get("Date", "")),
    }


class GmailClient:
    """Unread mail over IMAP. ``imap_factory`` is injectable (tests)."""

    def __init__(self, address: str, app_password: str, imap_factory=None):
        self.address = address
        self.app_password = app_password
        self._factory = imap_factory or imaplib.IMAP4_SSL
        self._imap = None

    def connect(self) -> bool:
        """Log in and select INBOX. False on any failure."""
        try:
            self._imap = self._factory(GMAIL_IMAP_HOST, GMAIL_IMAP_PORT)
            self._imap.login(self.address, self.app_password)
            status, _ = self._imap.select("INBOX")
            return status == "OK"
        except Exception:
            log.warning("Gmail IMAP login failed.")
            self._imap = None
            return False

    def _ensure(self) -> bool:
        if self._imap is None:
            return self.connect()
        return True

    def unread_count(self) -> int | None:
        """Number of unread messages, or None on failure."""
        if not self._ensure():
            return None
        try:
            status, data = self._imap.search(None, "UNSEEN")
            if status != "OK":
                return None
            ids = (data[0] or b"").split()
            return len(ids)
        except Exception:
            log.warning("Gmail unread search failed.")
            return None

    def latest_unread(self, count: int = 3) -> list[dict] | None:
        """Sender + subject of the latest unread messages, or None."""
        if not self._ensure():
            return None
        try:
            status, data = self._imap.search(None, "UNSEEN")
            if status != "OK":
                return None
            ids = (data[0] or b"").split()
            if not ids:
                return []
            out = []
            for message_id in reversed(ids[-count:]):
                status, fetched = self._imap.fetch(
                    message_id, "(BODY.PEEK[HEADER])"
                )
                if status != "OK" or not fetched:
                    continue
                raw = fetched[0][1] if isinstance(fetched[0], tuple) else b""
                if raw:
                    out.append(parse_message_headers(raw))
            return out
        except Exception:
            log.warning("Gmail fetch failed.")
            return None

    def close(self) -> None:
        """Log out (best effort)."""
        if self._imap is not None:
            try:
                self._imap.close()
            except Exception:
                pass
            try:
                self._imap.logout()
            except Exception:
                pass
            self._imap = None


# ------------------------------------------------------------- multi-turn
# Same exact-phrase rules as peter/conversation.py. Exact match only:
# "remember that my favourite colour is blue" stays a taught-memory
# command and is NOT swallowed as a follow-up. Session memory only,
# never persisted.

MAX_TURNS = 6

_MORE_PHRASES = {
    "aur batao",
    "aur kya",
    "aur",
    "tell me more",
    "what else",
    "more",
    "uske baad kya",
    "aage kya",
    "aage batao",
    "continue",
    "phir kya",
    "repeat",
    "what happened after that",
    "dusra wala",
    "aur wo dusra wala",
    "dusra",
}

_REMEMBER_PHRASES = {
    "usko yaad rakhna",
    "isko yaad rakhna",
    "remember it",
    "remember that",
    "yaad rakhna",
    "usey yaad rakhna",
}

_WEATHER_PRONOUN_RE = re.compile(
    r"\b(us(ka|ke|ki)|wahan ka|there)\b.*\b(mausam|weather)\b"
    r"|\b(mausam|weather)\b.*\b(us(ka|ke|ki)|wahan ka|there)\b"
)


class ConversationContext:
    """Last few turns of this session + the last topic mentioned."""

    def __init__(self, max_turns: int = MAX_TURNS):
        self.max_turns = max_turns
        self.turns: list[dict] = []  # {"role": "user"|"peter", "text": ...}
        self.last_topic: str = ""
        self.last_city: str = ""

    def add(self, role: str, text: str) -> None:
        """Record one turn (user or Peter)."""
        text = (text or "").strip()
        if not text:
            return
        self.turns.append({"role": role, "text": text})
        self.turns = self.turns[-self.max_turns:]

    def last_user(self) -> str | None:
        """The last real user command (follow-ups themselves are skipped,
        so "aur batao" twice still repeats the original question)."""
        for turn in reversed(self.turns):
            if turn["role"] != "user":
                continue
            text = (turn["text"] or "").strip().lower().rstrip("?!. ")
            if text in _MORE_PHRASES or text in _REMEMBER_PHRASES:
                continue
            return turn["text"]
        return None

    def last_peter(self) -> str | None:
        """The last thing Peter said, or None."""
        for turn in reversed(self.turns):
            if turn["role"] == "peter":
                return turn["text"]
        return None

    def note_topic(self, topic: str) -> None:
        """Remember the topic of the last question (city, person, thing)."""
        topic = (topic or "").strip()
        if topic:
            self.last_topic = topic

    def note_city(self, city: str) -> None:
        """Remember the last city Peter gave the weather for."""
        city = (city or "").strip()
        if city:
            self.last_city = city

    def resolve(self, query: str) -> tuple[str, str | None] | None:
        """Resolve a follow-up into an action.

        Works on the RAW (pre-translation) query: Roman-Hindi
        follow-ups ("uske baad kya", "usko yaad rakhna") only match
        before the Hindi->English translation rewrites them.

        Returns ("remember", topic|None), ("repeat", last_query|None)
        or ("weather", city|None); None when this is not a follow-up.
        A None value means "matched, but there is nothing to refer
        to" — the caller answers with the no-last-turn message.
        """
        low = (query or "").strip().lower().rstrip("?!. ")
        if low in _REMEMBER_PHRASES:
            return ("remember", self.last_topic or None)
        if low in _MORE_PHRASES:
            return ("repeat", self.last_user())
        if _WEATHER_PRONOUN_RE.search(low) and self.last_city:
            return ("weather", self.last_city)
        return None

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
# v3.3.0 — vendored from the laptop side (peter/*.py), same file formats
# and string keys so laptop/phone sync works. This file is standalone:
# it does not import from the peter/ package.
#
#   suggest.py     -> suggest_command          (did-you-mean)
#   contacts.py    -> load/find/parse_contact_call
#   expenses.py    -> parse/add/delete/summary (expenses.json)
#   deadlines.py   -> parse_date/parse_deadline (deadlines.json)
#   study.py       -> Pomodoro                  (study.json)
#   hotword.py     -> HotwordDetector          (OpenWakeWord model)
#   piper_tts.py   -> PiperSpeaker             (Piper voice)
#   voiceprint.py  -> Voiceprint               (speaker check, EXPERIMENTAL)
#   dashboard.py   -> render/collect/start     (127.0.0.1 read-only page)
# --------------------------------------------------------------------------

# --- did-you-mean (mirror peter/suggest.py) --------------------------------

SUGGEST_MIN_RATIO = 0.6
#: Word-level matches need a stricter bar than whole phrases: difflib
#: rewards substring containment, so "unknown" scores 0.73 against
#: "know" and "fizzle" 0.80 against "file" — any three-word gibberish
#: then "suggests" a real command, including destructive ones
#: ("delete everything you know about me"). A real typo changes
#: one or two letters, so the lengths stay within one: that guard
#: plus ratio >= 0.75 keeps "tine" -> "time" (0.75) and "wether" ->
#: "weather" (0.92) while gibberish suggests nothing.


SUGGEST_MIN_WORD_RATIO = 0.75
SUGGEST_MAX_WORD_LEN_DIFF = 1


def _suggest_normalise(text: str) -> str:
    return " ".join(text.strip().lower().split())


def suggest_command(query: str, commands) -> str | None:
    """Closest known command phrase for ``query``, or None.

    ``commands`` is an iterable of (keywords, description) pairs like
    :data:`COMMANDS` holds, or a plain iterable of trigger phrases.
    Matching is done per phrase and per word, so both "wether" (a typo
    of "weather") and "tine" (a typo of "time") find their command.
    """
    query = _suggest_normalise(query)
    if not query:
        return None
    phrases: list[str] = []
    for entry in commands:
        if isinstance(entry, (list, tuple)) and entry and isinstance(entry[0], (list, tuple)):
            phrases.extend(_suggest_normalise(word) for word in entry[0] if word)
        elif isinstance(entry, dict):
            phrases.extend(
                _suggest_normalise(word) for word in entry.get("keywords", []) if word
            )
        elif isinstance(entry, str):
            phrases.append(_suggest_normalise(entry))
        elif isinstance(entry, (list, tuple)):
            phrases.extend(_suggest_normalise(word) for word in entry if isinstance(word, str))
    if not phrases:
        return None
    close = difflib.get_close_matches(query, phrases, n=1, cutoff=SUGGEST_MIN_RATIO)
    if close:
        return close[0]
    best: tuple[float, str] | None = None
    for word in query.split():
        if len(word) < 3:
            continue
        for phrase in phrases:
            for token in phrase.split():
                if abs(len(word) - len(token)) > SUGGEST_MAX_WORD_LEN_DIFF:
                    continue
                ratio = difflib.SequenceMatcher(None, word, token).ratio()
                if ratio >= SUGGEST_MIN_WORD_RATIO and (best is None or ratio > best[0]):
                    best = (ratio, phrase)
    return best[1] if best else None


# --- contacts by name (mirror peter/contacts.py) ----------------------------

CONTACT_MIN_RATIO = 0.55


def load_contacts(path: str) -> list[dict]:
    """Contacts from a JSON file: [{"name": ..., "number": ...}].

    Returns [] when the file is missing or broken. Entries without a
    name or a number are dropped.
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    contacts = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = [
            {"name": name, "number": number}
            for name, number in data.items()
        ]
    else:
        return []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name", "")).strip()
        number = str(entry.get("number", "")).strip()
        if name and number:
            contacts.append({"name": name, "number": number})
    return contacts


def load_termux_contacts() -> list[dict]:
    """Contacts from Termux:API ``termux-contact-list`` (same format).

    Returns [] when Termux:API is missing or the list cannot be read.
    The caller falls back to contacts.json then.
    """
    ok, out = run_cmd(["termux-contact-list"], timeout=15)
    if not ok or not out.strip():
        return []
    try:
        data = json.loads(out)
    except ValueError:
        return []
    contacts = []
    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "")).strip()
            number = str(entry.get("number", "")).strip()
            if name and number:
                contacts.append({"name": name, "number": number})
    return contacts


def _contact_score(name: str, needle: str) -> float:
    """How well ``needle`` matches a contact ``name`` (0..1)."""
    name = name.strip().lower()
    needle = needle.strip().lower()
    if not name or not needle:
        return 0.0
    if needle == name:
        return 1.0
    if needle in name or name in needle:
        return 0.9
    best = difflib.SequenceMatcher(None, needle, name).ratio()
    for token in name.split():
        best = max(best, difflib.SequenceMatcher(None, needle, token).ratio())
    return best


def find_contact(name: str, contacts: list[dict]) -> dict | None:
    """Best matching contact for ``name``, or None when nothing is close."""
    needle = (name or "").strip().lower()
    if not needle or not contacts:
        return None
    scored = sorted(
        ((entry, _contact_score(entry.get("name", ""), needle)) for entry in contacts),
        key=lambda item: item[1],
        reverse=True,
    )
    best, score = scored[0]
    return best if score >= CONTACT_MIN_RATIO else None


def find_contacts(name: str, contacts: list[dict]) -> list[dict]:
    """All contacts close to ``name``, best first (for "which one?" asks)."""
    needle = (name or "").strip().lower()
    if not needle or not contacts:
        return []
    scored = sorted(
        ((entry, _contact_score(entry.get("name", ""), needle)) for entry in contacts),
        key=lambda item: item[1],
        reverse=True,
    )
    return [entry for entry, score in scored if score >= CONTACT_MIN_RATIO]


def parse_contact_call(query: str) -> str | None:
    """Name out of "call mom" / "phone mummy" / "mom ko call karo".

    The call words are stripped wherever they sit, so both "call mom"
    and the Hindi word order "mom ko call karo" give "mom". Returns
    None when the query is a bare number (handled by the number
    dialler) or has no name at all.
    """
    text = (query or "").strip().lower()
    for word in ("call", "phone", "dial", "karo", "kar do", "ko", "please", "to"):
        text = re.sub(rf"\b{re.escape(word)}\b", " ", text)
    name = " ".join(text.split()).strip(" .")
    if not name or name.replace("+", "").replace(" ", "").isdigit():
        return None
    return name


# --- expenses (mirror peter/expenses.py) ------------------------------------

_EXPENSE_AMOUNT_RE = re.compile(r"(\d+(?:\.\d{1,2})?)")
_RUPEE_WORDS = ("rupay", "rupaye", "rupees", "rs", "₹")


def parse_expense(text: str) -> tuple[float, str] | None:
    """Parse "kharcha 100 chai" / "100 rupay kharcha likh lo" -> (100.0, "chai").

    The amount is the first number in the sentence; the note is whatever
    words are left after removing the amount, "kharcha"/"expense" and
    rupee words. Returns None when no amount is found.
    """
    low = (text or "").strip().lower()
    match = _EXPENSE_AMOUNT_RE.search(low)
    if not match:
        return None
    try:
        amount = float(match.group(1))
    except ValueError:
        return None
    if amount <= 0:
        return None
    note = low[: match.start()] + " " + low[match.end():]
    for word in ("kharcha", "expense", "likh lo", "likh", "add", "karo", "kar do"):
        note = note.replace(word, " ")
    for word in _RUPEE_WORDS:
        note = re.sub(rf"\b{re.escape(word)}\b", " ", note)
    note = " ".join(note.split()).strip(" .")
    return amount, note


def _load_expenses(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def add_expense(
    path: str, amount: float, note: str = "", when: datetime.datetime | None = None
) -> dict | None:
    """Append one expense. Returns the saved entry or None on failure."""
    when = when or datetime.datetime.now()
    entry = {
        "amount": round(float(amount), 2),
        "note": (note or "").strip(),
        "date": when.strftime("%Y-%m-%d"),
        "time": when.strftime("%H:%M"),
    }
    expenses = _load_expenses(path)
    expenses.append(entry)
    return entry if save_json_file(path, expenses) else None


def delete_expense(path: str, index: int) -> dict | None:
    """Delete the expense at ``index`` (0-based, oldest first). None when invalid."""
    expenses = _load_expenses(path)
    if index < 0 or index >= len(expenses):
        return None
    removed = expenses.pop(index)
    return removed if save_json_file(path, expenses) else None


def expenses_on(path: str, day: datetime.date | None = None) -> list[dict]:
    """Expenses for one day (today by default), oldest first."""
    day = day or datetime.date.today()
    return [e for e in _load_expenses(path) if e.get("date") == day.isoformat()]


def expenses_month(path: str, year: int | None = None, month: int | None = None) -> list[dict]:
    """Expenses for one month (this month by default)."""
    today = datetime.date.today()
    year = year or today.year
    month = month or today.month
    prefix = f"{year:04d}-{month:02d}"
    return [e for e in _load_expenses(path) if str(e.get("date", "")).startswith(prefix)]


def total_expenses(expenses: list[dict]) -> float:
    """Sum of amounts (ignores broken entries)."""
    result = 0.0
    for entry in expenses:
        try:
            result += float(entry.get("amount", 0))
        except (TypeError, ValueError):
            continue
    return round(result, 2)


def totals_by_note(expenses: list[dict]) -> dict[str, float]:
    """Total spent per note ("" becomes "other")."""
    totals: dict[str, float] = {}
    for entry in expenses:
        try:
            amount = float(entry.get("amount", 0))
        except (TypeError, ValueError):
            continue
        key = (entry.get("note") or "").strip() or "other"
        totals[key] = round(totals.get(key, 0.0) + amount, 2)
    return totals


def expense_summary(path: str) -> dict:
    """Totals for today + this month + per-note breakdown of the month."""
    today = datetime.date.today()
    month_expenses = expenses_month(path, today.year, today.month)
    return {
        "today": total_expenses(expenses_on(path, today)),
        "month": total_expenses(month_expenses),
        "month_count": len(month_expenses),
        "by_note": totals_by_note(month_expenses),
    }


# --- deadlines + exam countdown (mirror peter/deadlines.py) -----------------

_DEADLINE_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
_DEADLINE_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_DEADLINE_DATE_RE = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", re.IGNORECASE
)
_DEADLINE_ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_DEADLINE_DMY_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")


def parse_date(text: str, today: datetime.date | None = None) -> datetime.date | None:
    """Parse a date from free text. None when nothing parseable is found.

    Understands "10 december", "10 dec", "2026-12-10", "10/12/2026",
    "tomorrow"/"kal", "today"/"aaj" and weekday names. A date without a
    year means the next occurrence of that day.
    """
    today = today or datetime.date.today()
    low = (text or "").strip().lower()
    if "tomorrow" in low or re.search(r"\bkal\b", low):
        return today + datetime.timedelta(days=1)
    if "today" in low or re.search(r"\baaj\b", low):
        return today
    match = _DEADLINE_ISO_RE.search(low)
    if match:
        try:
            return datetime.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    match = _DEADLINE_DMY_RE.search(low)
    if match:
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100:
            year += 2000
        try:
            return datetime.date(year, month, day)
        except ValueError:
            return None
    match = _DEADLINE_DATE_RE.search(low)
    if match:
        day = int(match.group(1))
        month = _DEADLINE_MONTHS.get(match.group(2).lower())
        if not month:
            return None
        year = int(match.group(3)) if match.group(3) else today.year
        try:
            parsed = datetime.date(year, month, day)
        except ValueError:
            return None
        if not match.group(3) and parsed < today:
            try:
                parsed = datetime.date(year + 1, month, day)
            except ValueError:
                return None
        return parsed
    for name, weekday in _DEADLINE_WEEKDAYS.items():
        if re.search(rf"\bnext\s+{name}\b", low):
            delta = (weekday - today.weekday()) % 7 or 7
            return today + datetime.timedelta(days=delta + 7)
        if re.search(rf"\b{name}\b", low):
            delta = (weekday - today.weekday()) % 7 or 7
            return today + datetime.timedelta(days=delta)
    return None


def parse_deadline(text: str) -> tuple[str, datetime.date] | None:
    """Parse "assignment dbms 10 december yaad rakhna" -> ("dbms", date).

    Returns None when no date is found or the subject is empty.
    """
    low = (text or "").strip().lower()
    date = parse_date(low)
    if date is None:
        return None
    subject = low
    for word in (
        "assignment", "yaad rakhna", "yaad rakh", "remember", "deadline",
        # "yaad" is translated to "note" before matching, so strip both.
        "note", "rakhna", "rakh",
    ):
        subject = subject.replace(word, " ")
    subject = _DEADLINE_ISO_RE.sub(" ", subject)
    subject = _DEADLINE_DMY_RE.sub(" ", subject)
    subject = _DEADLINE_DATE_RE.sub(" ", subject)
    for name in list(_DEADLINE_MONTHS) + list(_DEADLINE_WEEKDAYS):
        subject = re.sub(rf"\b{name}\b", " ", subject)
    subject = re.sub(r"\b(tomorrow|today|kal|aaj|next)\b", " ", subject)
    subject = " ".join(subject.split()).strip(" .")
    if not subject:
        return None
    return subject, date


def _load_deadlines(path: str) -> list:
    data = load_json_file(path)
    return data if isinstance(data, list) else []


def add_deadline(
    path: str, subject: str, date: datetime.date, kind: str = "assignment"
) -> dict | None:
    """Store one deadline. Returns the saved entry or None on failure."""
    entry = {
        "subject": (subject or "").strip(),
        "date": date.isoformat(),
        "kind": kind,
    }
    deadlines = _load_deadlines(path)
    deadlines.append(entry)
    return entry if save_json_file(path, deadlines) else None


def set_exam(path: str, date: datetime.date, subject: str = "exam") -> dict | None:
    """Store (or replace) the exam date. Only one exam is tracked."""
    deadlines = [e for e in _load_deadlines(path) if e.get("kind") != "exam"]
    entry = {"subject": (subject or "exam").strip(), "date": date.isoformat(), "kind": "exam"}
    deadlines.append(entry)
    return entry if save_json_file(path, deadlines) else None


def list_deadlines(path: str) -> list[dict]:
    """All stored deadlines, soonest first."""
    entries = [e for e in _load_deadlines(path) if e.get("date") and e.get("subject")]
    return sorted(entries, key=lambda e: str(e.get("date")))


def upcoming_deadlines(path: str, days: int = 14, today: datetime.date | None = None) -> list[dict]:
    """Deadlines due within ``days`` (including overdue ones)."""
    today = today or datetime.date.today()
    limit = today + datetime.timedelta(days=days)
    result = []
    for entry in list_deadlines(path):
        try:
            due = datetime.date.fromisoformat(str(entry["date"]))
        except ValueError:
            continue
        if due <= limit:
            result.append({**entry, "days_left": (due - today).days})
    return result


def days_until(date: datetime.date, today: datetime.date | None = None) -> int:
    """Days from today until ``date`` (negative when past)."""
    today = today or datetime.date.today()
    return (date - today).days


def exam_countdown(path: str, today: datetime.date | None = None) -> dict | None:
    """The stored exam entry with days left, or None when no exam is set."""
    today = today or datetime.date.today()
    exams = [e for e in list_deadlines(path) if e.get("kind") == "exam"]
    if not exams:
        return None
    entry = exams[-1]
    try:
        due = datetime.date.fromisoformat(str(entry["date"]))
    except ValueError:
        return None
    return {**entry, "days_left": (due - today).days}


# --- study mode / Pomodoro (mirror peter/study.py) --------------------------

STUDY_FOCUS_SECONDS = 25 * 60
STUDY_BREAK_SECONDS = 5 * 60


def _load_study(path: str) -> dict:
    data = load_json_file(path)
    return data if isinstance(data, dict) else {}


def pomodoros_today(path: str, today: datetime.date | None = None) -> int:
    """Completed focus sessions today."""
    today = today or datetime.date.today()
    data = _load_study(path)
    days = data.get("days", {})
    if not isinstance(days, dict):
        return 0
    try:
        return int(days.get(today.isoformat(), 0))
    except (TypeError, ValueError):
        return 0


def record_pomodoro(path: str, today: datetime.date | None = None) -> int:
    """Count one completed focus session for today. Returns the new total."""
    today = today or datetime.date.today()
    data = _load_study(path)
    days = data.get("days", {})
    if not isinstance(days, dict):
        days = {}
    key = today.isoformat()
    try:
        count = int(days.get(key, 0)) + 1
    except (TypeError, ValueError):
        count = 1
    days[key] = count
    data["days"] = days
    save_json_file(path, data)
    return count


class Pomodoro:
    """One focus session: focus timer, then a break timer.

    ``on_focus_done`` / ``on_break_done`` are called (in timer
    threads) when each part ends. The session records itself in
    ``study.json`` when the focus part finishes.
    """

    def __init__(
        self,
        study_path: str,
        on_focus_done=None,
        on_break_done=None,
        focus_seconds: int = STUDY_FOCUS_SECONDS,
        break_seconds: int = STUDY_BREAK_SECONDS,
    ):
        self.study_path = study_path
        self.on_focus_done = on_focus_done
        self.on_break_done = on_break_done
        self.focus_seconds = focus_seconds
        self.break_seconds = break_seconds
        self.state = "idle"  # idle | focus | break | done
        self._focus_timer: threading.Timer | None = None
        self._break_timer: threading.Timer | None = None

    def start(self) -> bool:
        """Start the focus timer. False when a session is already running."""
        if self.state in ("focus", "break"):
            return False
        self.state = "focus"
        self._focus_timer = threading.Timer(
            self.focus_seconds, self._focus_finished
        )
        self._focus_timer.daemon = True
        self._focus_timer.start()
        return True

    def _focus_finished(self) -> None:
        record_pomodoro(self.study_path)
        self.state = "break"
        if self.on_focus_done is not None:
            self.on_focus_done()
        self._break_timer = threading.Timer(
            self.break_seconds, self._break_finished
        )
        self._break_timer.daemon = True
        self._break_timer.start()

    def _break_finished(self) -> None:
        self.state = "done"
        if self.on_break_done is not None:
            self.on_break_done()

    def stop(self) -> None:
        """Cancel any running timers."""
        for timer in (self._focus_timer, self._break_timer):
            if timer is not None:
                timer.cancel()
        self.state = "idle"


# --- real hotword model (mirror peter/hotword.py) ---------------------------
# Model search order: PETER_HOTWORD_MODEL, then ~/.peter/hey-peter.onnx,
# then models/hey-peter.onnx in the repo. The model ships as BASE64 TEXT
# (models/hey-peter.onnx.b64) because the snapshot push rejects binary
# files — decode it once on the phone (see README) before first use:
#   base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx
# The shipped model was trained on TTS voices (held-out TPR 1.00,
# FAR 0.08 at threshold 0.7; known false trigger: "peter pan" scores
# 0.99). Retrain on your own voice with android/scripts/
# record_hotword_samples.sh + scripts/train_hotword.py for a better one.

HOTWORD_MODEL_FRAMES = 16
HOTWORD_MODEL_FEATURES = 96
HOTWORD_DEFAULT_THRESHOLD = 0.7


def find_hotword_model(model_path: str | None = None, project_root: str | None = None) -> str | None:
    """Path of a usable "hey peter" ONNX model, or None.

    Checks the explicit path first, then ``PETER_HOTWORD_MODEL``, then
    ``~/.peter/hey-peter.onnx``, then ``models/hey-peter.onnx`` in the
    project. On the phone ``project_root`` defaults to the repo root.
    """
    if project_root is None:
        project_root = os.path.normpath(os.path.join(BASE_DIR, ".."))
    candidates: list[str] = []
    if model_path:
        candidates.append(model_path)
    env_path = os.environ.get("PETER_HOTWORD_MODEL", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.extend(os.path.join(PETER_HOME, name) for name in HOTWORD_MODEL_NAMES)
    candidates.append(os.path.join(project_root, "models", "hey-peter.onnx"))
    candidates.append(os.path.join(project_root, "models", "hey_peter.onnx"))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


class HotwordDetector:
    """Score 16 kHz mono PCM for "Hey Peter" with a real model.

    ``available()`` is True only when OpenWakeWord is installed AND a
    model file was found. ``score(pcm)`` takes int16 PCM bytes (any
    length, fed in 1280-sample / 80 ms chunks like the streaming loop)
    and returns the highest model score seen (0..1), or 0.0 when the
    model is unavailable.
    """

    def __init__(self, model_path: str | None = None, project_root: str | None = None,
                 threshold: float = HOTWORD_DEFAULT_THRESHOLD):
        env_threshold = os.environ.get("PETER_HOTWORD_THRESHOLD", "").strip()
        if env_threshold:
            try:
                threshold = float(env_threshold)
            except ValueError:
                pass
        self.threshold = threshold
        self.model_path = find_hotword_model(model_path, project_root)
        self._model = None
        self._np = None
        self.backend = "none"
        if self.model_path is None:
            log.info("No 'hey peter' hotword model found — hotword is unavailable.")
            return
        try:
            import numpy as np

            from openwakeword.model import Model as _OWWModel

            self._np = np
            self._model = _OWWModel(wakeword_model_paths=[self.model_path])
            self.backend = "openwakeword"
        except Exception as exc:  # noqa: BLE001 - missing package or bad model
            log.warning("Could not load the hotword model (%s).", exc)
            self._model = None
            self.backend = "none"

    def available(self) -> bool:
        """True when a real model is loaded and can score audio."""
        return self._model is not None

    def score(self, pcm: bytes) -> float:
        """Highest "Hey Peter" score in ``pcm`` (16-bit mono, 16 kHz)."""
        if self._model is None or not pcm:
            return 0.0
        np = self._np
        samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16)
        if len(samples) < 1280:
            return 0.0
        pad = np.zeros(16000, dtype=np.int16)
        samples = np.concatenate([pad, samples, pad])
        best = 0.0
        try:
            for start in range(0, len(samples) - 1279, 1280):
                chunk = samples[start:start + 1280]
                result = self._model.predict(chunk)
                for value in result.values():
                    try:
                        best = max(best, float(value))
                    except (TypeError, ValueError):
                        continue
        except Exception:
            log.exception("Hotword scoring failed.")
            return 0.0
        return best

    def is_wake_word(self, pcm: bytes) -> bool:
        """True when the audio scores at or above the threshold."""
        return self.score(pcm) >= self.threshold


# --- Piper TTS (mirror peter/piper_tts.py) ----------------------------------
# Optional natural Hindi voice. The voice model (~63 MB, one-time
# download to ~/.peter/piper/) is NOT in the repo. ``available()`` is
# False until both the ``piper`` package and a voice model are present,
# so the caller falls back plainly instead of pretending Piper spoke.

def find_piper_voice_model(lang: str = "hi", voice_path: str | None = None,
                           project_root: str | None = None) -> str | None:
    """Path of a Piper voice model for ``lang``, or None."""
    if project_root is None:
        project_root = os.path.normpath(os.path.join(BASE_DIR, ".."))
    candidates: list[str] = []
    if voice_path:
        candidates.append(voice_path)
    env_path = os.environ.get("PETER_PIPER_VOICE", "").strip()
    if env_path:
        candidates.append(env_path)
    for name in PIPER_VOICE_NAMES.get(lang, PIPER_VOICE_NAMES["hi"]):
        candidates.append(os.path.join(PIPER_VOICE_DIR, name))
    for name in PIPER_VOICE_NAMES.get(lang, PIPER_VOICE_NAMES["hi"]):
        candidates.append(os.path.join(project_root, "models", "piper", name))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


class PiperSpeaker:
    """Speak with Piper. ``available()`` is False without package+model."""

    def __init__(self, lang: str = "hi", voice_path: str | None = None,
                 project_root: str | None = None):
        self.lang = lang
        self.voice_path = find_piper_voice_model(lang, voice_path, project_root)
        self._voice = None
        if self.voice_path is None:
            return
        try:
            from piper import PiperVoice

            self._voice = PiperVoice.load(self.voice_path)
        except Exception as exc:  # noqa: BLE001 - missing package or bad model
            log.warning("Could not load the Piper voice (%s).", exc)
            self._voice = None

    def available(self) -> bool:
        """True when Piper and a voice model are both ready."""
        return self._voice is not None

    def synthesize_wav(self, text: str) -> bytes | None:
        """Synthesise ``text`` to 16-bit mono WAV bytes. None on failure.

        piper-tts's ``synthesize`` returns an iterable of audio chunks
        (it does not take a WAV file argument), so the chunks are
        written out here.
        """
        if self._voice is None or not (text or "").strip():
            return None
        try:
            import io
            import wave

            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(self._voice.config.sample_rate)
                for chunk in self._voice.synthesize(text):
                    wav.writeframes(chunk.audio_int16_bytes)
            return buffer.getvalue()
        except Exception:
            log.exception("Piper synthesis failed.")
            return None

    def speak_to_file(self, text: str, out_path: str) -> bool:
        """Synthesise ``text`` straight to a WAV file. False on failure."""
        data = self.synthesize_wav(text)
        if data is None:
            return False
        try:
            with open(out_path, "wb") as f:
                f.write(data)
            return True
        except OSError:
            return False


# --- speaker verification (mirror peter/voiceprint.py, EXPERIMENTAL) --------
# UPI payments, calls, SMS sending and expense deletion are sensitive.
# This adds a voice check — "is the person speaking actually Alex?" —
# with a real on-device speaker-embedding model (WeSpeaker ResNet34,
# ONNX, ~26 MB one-time download to ~/.peter/, never in the repo).
# Enrollment stores ONLY the 256-number embedding in a local-only
# voiceprint.json (gitignored). No audio is kept.
#
# FAIL CLOSED: when a voiceprint is enrolled but the model is missing,
# or the voice cannot be recorded, the sensitive action is REFUSED —
# never auto-allowed. EXPERIMENTAL: validated mechanically in the VM
# (enroll + verify run end-to-end; same-voice 3 s clips scored 0.948,
# but synthetic Google TTS voices from different locales scored up to
# 0.824 — the margin on synthetic voices is small, real-voice accuracy
# is unvalidated, the PIN remains the real protection).

VOICEPRINT_EMBEDDING_DIM = 256
# Cosine similarity at or above this counts as the same speaker.
VOICEPRINT_VERIFY_THRESHOLD = 0.70
VOICEPRINT_ENROLL_SAMPLES = 3


def find_voiceprint_model(model_path: str | None = None, project_root: str | None = None) -> str | None:
    """Path of a WeSpeaker ONNX model, or None."""
    if project_root is None:
        project_root = os.path.normpath(os.path.join(BASE_DIR, ".."))
    candidates: list[str] = []
    if model_path:
        candidates.append(model_path)
    env_path = os.environ.get("PETER_VOICEPRINT_MODEL", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.extend(os.path.join(PETER_HOME, name) for name in VOICEPRINT_MODEL_NAMES)
    for name in VOICEPRINT_MODEL_NAMES:
        candidates.append(os.path.join(project_root, "models", name))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _mel_filterbank(n_mels: int = 80, n_fft: int = 512, sample_rate: int = 16000,
                    low_hz: float = 20.0, high_hz: float = 8000.0):
    """(n_mels, n_fft//2+1) triangular mel filter weights (numpy)."""
    import math as _math

    import numpy as np

    def hz_to_mel(hz: float) -> float:
        return 2595.0 * _math.log10(1.0 + hz / 700.0)

    def mel_to_hz(mel: float) -> float:
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    mel_points = np.linspace(hz_to_mel(low_hz), hz_to_mel(high_hz), n_mels + 2)
    hz_points = mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sample_rate).astype(int)
    filters = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, centre, right = bins[m - 1], bins[m], bins[m + 1]
        for k in range(left, centre):
            filters[m - 1, k] = (k - left) / max(1, centre - left)
        for k in range(centre, right):
            filters[m - 1, k] = (right - k) / max(1, right - centre)
    return filters


def compute_fbank(pcm: bytes, sample_rate: int = 16000, n_mels: int = 80):
    """Log-Mel filterbank features for 16-bit mono PCM. Shape (T, 80)."""
    import numpy as np

    samples = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
    if len(samples) == 0:
        return np.zeros((0, n_mels), dtype=np.float32)
    samples = np.append(samples[0], samples[1:] - 0.97 * samples[:-1])
    frame_length, frame_step = 400, 160
    n_fft = 512
    if len(samples) < frame_length:
        samples = np.pad(samples, (0, frame_length - len(samples)))
    num_frames = 1 + (len(samples) - frame_length) // frame_step
    frames = np.lib.stride_tricks.sliding_window_view(samples, frame_length)[::frame_step][:num_frames]
    window = np.hamming(frame_length).astype(np.float32)
    frames = frames * window
    spectrum = np.abs(np.fft.rfft(frames, n=n_fft, axis=1)) ** 2
    filters = _mel_filterbank(n_mels, n_fft, sample_rate)
    mel_energy = np.maximum(spectrum @ filters.T, 1e-10)
    return np.log(mel_energy).astype(np.float32)


def cosine_similarity(a, b) -> float:
    """Cosine similarity of two embedding vectors (0..1 for same direction)."""
    import numpy as np

    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def load_voiceprint(path: str) -> dict | None:
    """Stored enrollment ({"embedding": [...], ...}) or None."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    embedding = data.get("embedding")
    if not isinstance(embedding, list) or len(embedding) != VOICEPRINT_EMBEDDING_DIM:
        return None
    return data


def save_voiceprint(path: str, embedding, samples: int = VOICEPRINT_ENROLL_SAMPLES) -> bool:
    """Store an enrollment embedding (numbers only, no audio)."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {"embedding": [float(v) for v in embedding], "samples": int(samples)},
                f,
            )
        return True
    except OSError:
        return False


class Voiceprint:
    """Enroll + verify a speaker with a WeSpeaker ONNX embedding model.

    ``embed_fn`` is an injectable ``pcm-bytes -> embedding`` used by
    tests; when None the real ONNX model is used. ``available()`` is
    True only when an embedding backend exists.
    """

    def __init__(self, model_path: str | None = None, project_root: str | None = None,
                 embed_fn=None):
        self.model_path = find_voiceprint_model(model_path, project_root)
        self._session = None
        self._embed_fn = embed_fn
        self.backend = "none"
        if embed_fn is not None:
            self.backend = "stub"
            return
        if self.model_path is None:
            return
        try:
            import onnxruntime as ort

            self._session = ort.InferenceSession(
                self.model_path, providers=["CPUExecutionProvider"]
            )
            self.backend = "wespeaker"
        except Exception as exc:  # noqa: BLE001 - missing package or bad model
            log.warning("Could not load the speaker model (%s).", exc)
            self._session = None

    def available(self) -> bool:
        """True when an embedding backend is ready."""
        return self._session is not None or self._embed_fn is not None

    def embed(self, pcm: bytes) -> list[float] | None:
        """256-dim L2-normalised embedding for 16-bit mono PCM, or None."""
        if self._embed_fn is not None:
            try:
                result = self._embed_fn(pcm)
                return [float(v) for v in result] if result is not None else None
            except Exception:
                log.exception("Stub embedding failed.")
                return None
        if self._session is None or not pcm:
            return None
        try:
            import numpy as np

            feats = compute_fbank(pcm)
            if feats.shape[0] == 0:
                return None
            outputs = self._session.run(
                None, {"feats": feats[np.newaxis, :, :].astype(np.float32)}
            )
            embedding = np.asarray(outputs[0][0], dtype=np.float64)
            norm = float(np.linalg.norm(embedding))
            if norm == 0:
                return None
            return (embedding / norm).tolist()
        except Exception:
            log.exception("Speaker embedding failed.")
            return None

    def enroll(self, samples: list[bytes]) -> list[float] | None:
        """Average the embeddings of ``samples`` into one voiceprint."""
        import numpy as np

        embeddings = []
        for sample in samples:
            embedding = self.embed(sample)
            if embedding is not None:
                embeddings.append(np.asarray(embedding, dtype=np.float64))
        if not embeddings:
            return None
        mean = np.mean(embeddings, axis=0)
        norm = float(np.linalg.norm(mean))
        if norm == 0:
            return None
        return (mean / norm).tolist()

    def verify(self, pcm: bytes, stored_embedding, threshold: float = VOICEPRINT_VERIFY_THRESHOLD) -> tuple[bool, float]:
        """(matched, score) for a fresh sample against the enrollment."""
        embedding = self.embed(pcm)
        if embedding is None or not stored_embedding:
            return False, 0.0
        score = cosine_similarity(embedding, stored_embedding)
        return score >= threshold, score


# --- SMS inbox parsing (termux-sms-inbox, phone only) -----------------------
# SMS content is private: message bodies are NEVER written to the log or
# to history.json. The read handler speaks the message with a private
# say (no logging) and only the sender's name/number is ever recorded.

def parse_sms_inbox(text: str) -> list[dict]:
    """Messages from ``termux-sms-inbox`` JSON output, newest first.

    Each entry keeps only address, date and body. Returns [] when the
    output is not a JSON list.
    """
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    messages = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        messages.append(
            {
                "address": str(entry.get("address", "")).strip(),
                "date": entry.get("date", 0),
                "read": entry.get("read", 1),
                "body": str(entry.get("body", "")),
            }
        )
    try:
        messages.sort(key=lambda m: float(m.get("date") or 0), reverse=True)
    except (TypeError, ValueError):
        pass
    return messages


def _sms_is_unread(entry: dict) -> bool:
    """True when a termux-sms-inbox entry is unread (read == 0 / false)."""
    read = entry.get("read", 1)
    if isinstance(read, bool):
        return not read
    if isinstance(read, str):
        return read.strip().lower() in ("0", "false", "no")
    try:
        return int(read) == 0
    except (TypeError, ValueError):
        return False


def latest_unread_sms(messages: list[dict]) -> dict | None:
    """The newest unread message, or None when there is none."""
    for entry in messages:
        if _sms_is_unread(entry):
            return entry
    return None


# --- battery (termux-battery-status) ----------------------------------------

def read_battery_percent() -> int | None:
    """Battery percentage from Termux:API, or None when unavailable."""
    ok, out = run_cmd(["termux-battery-status"], timeout=10)
    if not ok:
        return None
    try:
        return json.loads(out).get("percentage")
    except (ValueError, AttributeError):
        return None


# --- local web dashboard (mirror peter/dashboard.py) ------------------------
# Read-only page on 127.0.0.1 only — nothing leaves the device and there
# are no control buttons, just status: version, language, today's
# reminders, expenses, upcoming deadlines, battery and recent commands.
# Plain stdlib http.server, so it works on the phone too.
#
# Since v3.5.0 the same server also answers POST /command with a
# {"text": "..."} JSON body: the text is routed through Peter's normal
# command handler (telegram_reply — say() captured, follow-up
# questions short-circuited) and the reply comes back as
# {"reply": "..."}. This is what the Peter APK talks to. It stays
# localhost-only (127.0.0.1): only an app on the same device can
# reach it.

DASHBOARD_PORT = 8765


def _dashboard_esc(value) -> str:
    return html.escape(str(value if value is not None else "—"))


def render_dashboard(data: dict) -> str:
    """The dashboard page for ``data`` (see :func:`collect_dashboard`)."""
    reminders = data.get("reminders") or []
    expenses = data.get("expenses") or []
    deadlines = data.get("deadlines") or []
    history = data.get("history") or []
    rows = "".join(
        f"<tr><td>{_dashboard_esc(e.get('date'))}</td><td>{_dashboard_esc(e.get('note') or '—')}</td>"
        f"<td>₹{_dashboard_esc(e.get('amount'))}</td></tr>"
        for e in expenses
    )
    deadline_rows = "".join(
        f"<tr><td>{_dashboard_esc(d.get('subject'))}</td><td>{_dashboard_esc(d.get('date'))}</td>"
        f"<td>{_dashboard_esc(d.get('days_left'))} days</td></tr>"
        for d in deadlines
    )
    history_rows = "".join(
        f"<tr><td>{_dashboard_esc(h.get('time'))}</td><td>{_dashboard_esc(h.get('command'))}</td></tr>"
        for h in history
    )
    reminder_rows = "".join(
        f"<tr><td>{_dashboard_esc(r.get('time'))}</td><td>{_dashboard_esc(r.get('task'))}</td></tr>"
        for r in reminders
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Peter — dashboard</title>
<style>body{{font-family:sans-serif;max-width:720px;margin:2em auto;padding:0 1em}}
h1{{font-size:1.4em}} table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left}}
p.muted{{color:#666}}</style></head>
<body>
<h1>Peter — personal dashboard</h1>
<p>Version {_dashboard_esc(data.get('version'))} · Language {_dashboard_esc(data.get('language'))} ·
Battery {_dashboard_esc(data.get('battery'))} · {datetime.datetime.now().strftime('%d %b %Y, %I:%M %p')}</p>
<p class="muted">Read-only, served from this device only (127.0.0.1). Nothing is uploaded.</p>
<h2>Reminders today</h2>
<table><tr><th>Time</th><th>Task</th></tr>{reminder_rows or '<tr><td colspan="2">No reminders</td></tr>'}</table>
<h2>Expenses this month (₹{_dashboard_esc(data.get('month_total'))})</h2>
<table><tr><th>Date</th><th>Note</th><th>Amount</th></tr>{rows or '<tr><td colspan="3">No expenses yet</td></tr>'}</table>
<h2>Upcoming deadlines</h2>
<table><tr><th>Subject</th><th>Date</th><th>Due in</th></tr>{deadline_rows or '<tr><td colspan="3">No deadlines</td></tr>'}</table>
<h2>Recent commands</h2>
<table><tr><th>Time</th><th>Command</th></tr>{history_rows or '<tr><td colspan="2">No history yet</td></tr>'}</table>
</body></html>"""


def collect_dashboard(getter) -> dict:
    """Collect dashboard data through ``getter(key)`` (injectable).

    ``getter`` is called with "reminders", "expenses", "deadlines",
    "history", "battery", "language" and "month_total".
    """
    return {
        "version": __version__,
        "language": getter("language"),
        "battery": getter("battery"),
        "reminders": getter("reminders") or [],
        "expenses": getter("expenses") or [],
        "deadlines": getter("deadlines") or [],
        "history": getter("history") or [],
        "month_total": getter("month_total"),
    }


# POST /command caps (v3.5.0): a spoken command is short; anything
# bigger is a mistake (or abuse) and is rejected rather than routed
# to the handler.
MAX_COMMAND_LENGTH = 1000
MAX_COMMAND_BODY = 64 * 1024

#: Per-install dashboard token (v3.6.0, A8 — mirrors peter/dashboard.py):
#: a random secret the APK must send as an ``X-Peter-Token`` header on
#: POST /command. Local-only file in ~/.peter/, mode 0600, never in
#: the repo. The phone and the laptop each have their own token file
#: (same path on each device: ~/.peter/dashboard_token).
DEFAULT_TOKEN_PATH = os.path.join(
    os.path.expanduser("~"), ".peter", "dashboard_token"
)
TOKEN_HEADER = "X-Peter-Token"
#: Rate limit: voice use is ~1 request per few seconds; anything over
#: 10 requests/second from one client is abuse, not a user.
RATE_LIMIT_PER_SECOND = 10
RATE_LIMIT_WINDOW_S = 1.0


def load_or_create_token(token_path: str | None = None) -> tuple[str, bool]:
    """The per-install dashboard token, creating it on first run.

    Returns (token, created). ``created`` is True only the first
    time — the caller prints the token once then, so Alex can paste
    it into the Peter app. The file is mode 0600. ``token_path`` is
    injectable for tests (and honours ``PETER_DASHBOARD_TOKEN_FILE``).
    """
    path = (
        token_path
        or os.environ.get("PETER_DASHBOARD_TOKEN_FILE", "")
        or DEFAULT_TOKEN_PATH
    )
    try:
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
        if token:
            return token, False
    except OSError:
        pass
    token = secrets.token_hex(32)
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(token + "\n")
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token, True


def _token_matches(provided: str | None, expected: str | None) -> bool:
    """Constant-time token check; False when either side is missing."""
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.strip(), expected.strip())


def parse_command_body(body: bytes) -> str:
    """Parse a POST /command body. Returns the command text.

    Raises ValueError with a short message for a body that is not
    JSON, is not an object, has a missing/empty ``"text"`` field, or
    a ``"text"`` over :data:`MAX_COMMAND_LENGTH`. Mirrors
    ``peter/dashboard.py`` on the laptop.
    """
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("body is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("body must be a JSON object")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError('missing or empty "text"')
    text = text.strip()
    if len(text) > MAX_COMMAND_LENGTH:
        raise ValueError("text is too long")
    return text


def make_dashboard_handler(getter, command_handler=None, token=None,
                           rate_limit_per_second: int = RATE_LIMIT_PER_SECOND):
    """An http.server handler class serving the dashboard page.

    ``command_handler`` (v3.5.0) is an optional ``text -> reply``
    callable — on the phone this is ``AndroidAssistant.telegram_reply``,
    which runs the normal command handler with ``say()`` captured
    and follow-up questions short-circuited (no microphone over
    HTTP). When it is None, POST /command answers 503: the page
    stays read-only and the endpoint is simply not enabled.

    ``token`` (v3.6.0, A8): when given, POST /command requires the
    ``X-Peter-Token`` header to match it, else 401 — and never
    accepts an unauthenticated request once a token exists. GET /
    stays public (it is only a status page). Requests over
    ``rate_limit_per_second`` per second from one client get 429.
    Mirrors ``peter/dashboard.py`` on the laptop.
    """

    class DashboardHandler(http.server.BaseHTTPRequestHandler):
        _request_times: list[float] = []
        _rate_lock = threading.Lock()

        def do_GET(self):  # noqa: N802 - stdlib name
            if self.path not in ("/", "/index.html"):
                self.send_error(404, "Not found")
                return
            page = render_dashboard(collect_dashboard(getter)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def _rate_limited(self) -> bool:
            # State lives on the CLASS (one per server): assigning to
            # self._request_times would create a fresh per-connection
            # list and the limiter would never fire (v3.6.0 A8 fix).
            now = time.monotonic()
            cls = type(self)
            with cls._rate_lock:
                cls._request_times = [
                    t for t in cls._request_times
                    if now - t < RATE_LIMIT_WINDOW_S
                ]
                if len(cls._request_times) >= rate_limit_per_second:
                    return True
                cls._request_times.append(now)
                return False

        def do_POST(self):  # noqa: N802 - stdlib name
            if self.path != "/command":
                self.send_error(404, "Not found")
                return
            if command_handler is None:
                self._send_json(503, {"error": "command endpoint is not enabled"})
                return
            if self._rate_limited():
                self._send_json(429, {"error": "too many requests"})
                return
            if token is not None:
                provided = self.headers.get(TOKEN_HEADER)
                if not _token_matches(provided, token):
                    # Log the attempt, never the token value.
                    log.warning(
                        "dashboard: rejected unauthenticated /command from %s",
                        self.client_address[0],
                    )
                    self._send_json(
                        401,
                        {"error": "unauthorised — X-Peter-Token header missing or wrong"},
                    )
                    return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > MAX_COMMAND_BODY:
                self._send_json(413, {"error": "body is too large"})
                return
            try:
                text = parse_command_body(self.rfile.read(length))
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            try:
                reply = command_handler(text)
            except Exception:  # the handler already logs; do not leak it
                self._send_json(500, {"error": "command failed"})
                return
            self._send_json(200, {"reply": reply if reply is not None else ""})

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep the console quiet
            pass

    return DashboardHandler


class _DashboardServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_dashboard(getter, port: int = 0, command_handler=None, token=None):
    """Start the dashboard server on 127.0.0.1. Returns (server, url).

    ``port=0`` picks a free port. The caller must keep the server
    alive (e.g. ``server.serve_forever()`` in a thread) for as long as
    the page should be up. ``command_handler`` enables POST /command
    (see :func:`make_dashboard_handler`); without it the endpoint
    answers 503. ``token`` (v3.6.0) enables the X-Peter-Token check.
    """
    server = _DashboardServer(
        ("127.0.0.1", port),
        make_dashboard_handler(getter, command_handler, token=token),
    )
    actual_port = server.server_address[1]
    return server, f"http://127.0.0.1:{actual_port}/"


def serve_dashboard_in_background(getter, port: int = 0, command_handler=None,
                                  token=None):
    """Start the dashboard in a daemon thread. Returns (server, url)."""
    server, url = start_dashboard(getter, port, command_handler, token=token)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, url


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
        tts: str = "auto",
        dashboard: bool = False,
        telegram: bool = False,
        battery_saver: bool = False,
    ):
        self.text_mode = text_mode
        self.record_seconds = record_seconds
        self.max_seconds = max_seconds
        # Hindi by default; --lang en/bho (or "lang" in peter_config.json).
        # Bhojpuri replies are Roman script read by the Hindi TTS voice.
        self.lang = lang or load_lang_preference()
        self.tts_lang = "hi-IN" if self.lang in ("hi", "bho") else "en-IN"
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
        # v3.3.0 modes: Piper TTS ("piper" or "auto") and the web
        # dashboard. Both default OFF.
        self.tts_choice = tts
        self.dashboard = dashboard
        # v3.4.0: multi-turn session context (last few turns, never
        # persisted), proactive nudges, battery saver, Telegram bridge,
        # and the last fired reminder/alarm (for "snooze").
        self.context = ConversationContext()
        self.nudges_enabled = True
        self.battery_saver = battery_saver
        self.telegram = telegram
        self._telegram_bridge: TelegramBridge | None = None
        self._telegram_thread: threading.Thread | None = None
        self._telegram_mode = False
        self._nudges_fired_today: set[str] = set()
        self._nudges_day = ""
        self._last_fired: dict | None = None
        self._last_ocr_text: str | None = None
        self._quiz: QuizSession | None = None
        self._offline_recognizer: OfflineRecognizer | None = None
        self._offline_warned = False
        # v3.5.0: on-device LLM brain + second brain. Both lazy — the
        # model file is only opened on the first question that needs it,
        # and the notes index is only built on first use.
        self.llm_enabled = True
        self._llm = None
        self._second_brain = None
        self._schedule_thread = None
        self._announce_thread = None
        # v3.3.0 lazy singletons: hotword model, speaker model, Piper.
        self._hotword: HotwordDetector | None = None
        self._voiceprint: Voiceprint | None = None
        self._piper_speaker: PiperSpeaker | None = None
        self._pomodoro: Pomodoro | None = None
        self._dashboard_server = None
        self._dashboard_url = ""
        # v3.6.0 (A8): per-install dashboard token for POST /command.
        self._dashboard_token = None
        # Last SMS read (in memory only, never logged or saved): "reply
        # <text>" answers this sender.
        self._last_sms_number = ""
        self._last_sms_sender = ""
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
        # v3.4.0: battery saver keeps replies to the first sentence.
        if getattr(self, "battery_saver", False):
            text = _shorten_reply(text)
        log.info("%s: %s", ASSISTANT_NAME, text)
        print(f"{ASSISTANT_NAME}: {text}", flush=True)
        context = getattr(self, "context", None)
        if context is not None and isinstance(text, str):
            context.add("peter", text)
        if self.text_mode or self._tts_disabled:
            return
        threading.Thread(
            target=self._speak_in_background, args=(text,), daemon=True
        ).start()

    def say_private(self, text: str) -> None:
        """Say ``text`` without writing it to the log (SMS bodies).

        Prints and speaks like :meth:`say`, but the text never reaches
        ``peter_android.log`` or the history file. Used only for SMS
        message bodies, which are private.
        """
        print(f"{ASSISTANT_NAME}: {text}", flush=True)
        if self.text_mode or self._tts_disabled:
            return
        threading.Thread(
            target=self._speak_in_background, args=(text,), daemon=True
        ).start()

    def _speak_in_background(self, text) -> None:
        """Speak ``text``; fall back instead of going silent.

        Fallback chain: Piper (only when ``--tts piper`` / "piper voice"
        and its voice model is present) -> termux-tts-speak -> espeak-ng
        (``pkg install espeak-ng``) -> gTTS mp3 via termux-media-player.
        Only when every engine fails is TTS disabled for the session.
        A failed engine never blocks more than ~10 seconds.
        """
        if isinstance(text, (list, tuple)):
            text = text[-1]
        if self._speak_with_piper(text):
            self._tts_engine_used = "piper"
            return
        if termux_cmd_available("termux-tts-speak"):
            args = ["termux-tts-speak", "-l", self.tts_lang]
            if self.tts_engine:
                args += ["-e", self.tts_engine]
            args.append(text)
            ok, _ = run_cmd(args, timeout=TTS_TIMEOUT)
            if ok:
                self._tts_engine_used = "termux-tts-speak"
                return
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

    def _speak_with_piper(self, text: str) -> bool:
        """Speak with Piper when it is the chosen engine. False otherwise.

        Synthesises a WAV and plays it with termux-media-player. Only
        runs when ``self.tts_choice`` is "piper" and a voice model is
        present — otherwise the normal voice chain runs instead.
        """
        if self.tts_choice != "piper":
            return False
        speaker = self.piper_speaker()
        if speaker is None or not speaker.available():
            return False
        if not termux_cmd_available("termux-media-player"):
            return False
        import tempfile

        path = None
        try:
            data = speaker.synthesize_wav(text)
            if data is None:
                return False
            with tempfile.NamedTemporaryFile(
                suffix=".wav", delete=False, dir="/tmp"
            ) as tmp:
                tmp.write(data)
                path = tmp.name
            ok, _ = run_cmd(
                ["termux-media-player", "play", path], timeout=TTS_TIMEOUT + 20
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
            lang = "hi" if self.lang in ("hi", "bho") else "en"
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
        if self._telegram_mode:
            return ""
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

    # -- v3.3.0: hotword model, speaker check, Piper, dashboard -----------
    def hotword_detector(self) -> HotwordDetector | None:
        """Lazily built OpenWakeWord detector (None when no model)."""
        if self._hotword is None:
            self._hotword = HotwordDetector()
        return self._hotword if self._hotword.available() else None

    def piper_speaker(self) -> PiperSpeaker | None:
        """Lazily built Piper speaker (None when no voice model)."""
        if self._piper_speaker is None:
            lang = "hi" if self.lang in ("hi", "bho") else "en"
            self._piper_speaker = PiperSpeaker(lang=lang)
        return (
            self._piper_speaker
            if self._piper_speaker.available()
            else None
        )

    def voiceprint(self) -> Voiceprint | None:
        """Lazily built speaker-verification model (None when missing)."""
        if self._voiceprint is None:
            self._voiceprint = Voiceprint()
        return self._voiceprint if self._voiceprint.available() else None

    def check_speaker(self) -> bool:
        """True when the speaker is Alex — or no voice check is set up.

        FAIL CLOSED: when a voiceprint is enrolled but the model is
        missing, or the voice cannot be recorded (text mode), the
        sensitive action is refused — never auto-allowed. The PIN gate
        stays as the real protection; this is an extra layer only.
        """
        stored = load_voiceprint(VOICEPRINT_PATH)
        if not stored:
            return True
        vp = self.voiceprint()
        if vp is None:
            self.say(self._msg("voice_no_model"))
            return False
        if self.text_mode or not self.voice_mode:
            self.say(self._msg("voice_check_failed"))
            return False
        pcm = self._record_pcm_16k(seconds=3)
        if not pcm:
            self.say(self._msg("voice_check_failed"))
            return False
        matched, _score = vp.verify(pcm, stored["embedding"])
        if not matched:
            self.say(self._msg("voice_not_you"))
            return False
        return True

    def _record_pcm_16k(self, seconds: int = 3) -> bytes | None:
        """Record ``seconds`` of audio, returned as 16 kHz mono PCM.

        Uses ``termux-microphone-record`` and resamples with the same
        pure-Python resampler as continuous listening. None when the
        recorder is missing or the recording cannot be read. Used for
        hotword scoring and voice enrollment/verification.
        """
        if not termux_cmd_available("termux-microphone-record"):
            return None
        try:
            os.remove(REC_PATH)
        except OSError:
            pass
        ok, _ = run_cmd(
            ["termux-microphone-record", "-f", REC_PATH, "-l", str(seconds)],
            timeout=seconds + 10,
        )
        if not ok or not os.path.exists(REC_PATH):
            return None
        try:
            with open(REC_PATH, "rb") as f:
                data = f.read()
        except OSError:
            return None
        info = wav_header_info(data)
        if info is None:
            # No readable WAV header — try the ffmpeg conversion.
            converted = self._convert_to_16k(REC_PATH)
            if not converted:
                return None
            try:
                with open(converted, "rb") as f:
                    data = f.read()
            except OSError:
                return None
            info = wav_header_info(data)
            if info is None:
                return None
            try:
                os.remove(converted)
            except OSError:
                pass
        # v3.6.0 (A13): the transient recording is deleted as soon as
        # it is read — enrolment/verification audio must not linger
        # on disk after the embedding is computed.
        try:
            os.remove(REC_PATH)
        except OSError:
            pass
        sample_rate, sample_width, channels = info
        pcm = data[44:]
        return resample_pcm_16k(pcm, sample_rate, channels, sample_width)

    def record_voice_samples(self, count: int = 3) -> list[bytes]:
        """Record ``count`` short voice samples for enrollment."""
        samples: list[bytes] = []
        for _ in range(count):
            pcm = self._record_pcm_16k(seconds=3)
            if pcm:
                samples.append(pcm)
        return samples

    # -- local web dashboard (v3.3.0) --------------------------------------
    def _dashboard_getter(self, key: str):
        """Values for the local dashboard (see render_dashboard)."""
        if key == "language":
            return self.lang
        if key == "battery":
            percent = read_battery_percent()
            return f"{percent}%" if percent is not None else None
        if key == "reminders":
            schedules = load_json_file(SCHEDULES_PATH)
            if isinstance(schedules, list):
                return [
                    {"time": e.get("time"), "task": e.get("task")}
                    for e in schedules
                    if e.get("task")
                ]
            return []
        if key == "expenses":
            return expenses_month(EXPENSES_PATH)
        if key == "month_total":
            return total_expenses(expenses_month(EXPENSES_PATH))
        if key == "deadlines":
            return upcoming_deadlines(DEADLINES_PATH)
        if key == "history":
            return read_history(HISTORY_PATH)[-10:]
        return None

    def start_web_dashboard(self) -> str:
        """Start the read-only localhost dashboard; return its URL.

        v3.6.0 (A8): POST /command now needs the per-install token
        (``~/.peter/dashboard_token``, mode 0600). The token is
        created on first run and printed ONCE to the console so Alex
        can paste it into the Peter app — it is never written to the
        log. ``self._dashboard_token`` holds it for the session.
        """
        if self._dashboard_server is not None:
            return self._dashboard_url
        token, created = load_or_create_token()
        self._dashboard_token = token
        if created:
            print(
                "Dashboard token (paste it once into the Peter app's "
                f"server settings): {token}"
            )
        try:
            server, url = serve_dashboard_in_background(
                self._dashboard_getter,
                port=DASHBOARD_PORT,
                # v3.5.0: POST /command routes through telegram_reply —
                # the normal handler with say() captured and follow-up
                # questions short-circuited (no microphone over HTTP).
                # This is the entry point the Peter APK talks to.
                command_handler=self.telegram_reply,
                token=token,
            )
        except OSError:
            # Port busy — take any free port instead.
            server, url = serve_dashboard_in_background(
                self._dashboard_getter,
                port=0,
                command_handler=self.telegram_reply,
                token=token,
            )
        self._dashboard_server = server
        self._dashboard_url = url
        return url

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
    # -- v3.4.0: battery saver, Telegram, alarms, nudges --------------

    def set_battery_saver(self, on: bool) -> None:
        """Enable/disable battery saver: wake word off, nudges off."""
        self.battery_saver = bool(on)
        if on:
            self.wake_word = False
            self.nudges_enabled = False

    def maybe_suggest_battery_saver(self) -> None:
        """If the battery is under 20%, suggest battery saver (voice only).

        Never blocks the run loop; a missing battery reading just
        means no suggestion.
        """
        if self.text_mode or self.battery_saver:
            return
        percent = read_battery_percent()
        if percent is not None and percent < 20:
            self.say(self._msg("battery_saver_low", percent=int(percent)))

    # -- Telegram (v3.4.0) ---------------------------------------------
    def start_telegram(self) -> bool:
        """Start the Telegram bridge (polling thread). Returns success."""
        if self._telegram_bridge is not None:
            return True
        token = load_telegram_token()
        if not token:
            self.say(self._msg("telegram_no_token"))
            return False
        bridge = TelegramBridge(token, self.telegram_reply)
        thread = threading.Thread(target=bridge.run, daemon=True)
        thread.start()
        self._telegram_bridge = bridge
        self._telegram_thread = thread
        self.say(self._msg("telegram_started"))
        return True

    def stop_telegram(self) -> None:
        """Stop the Telegram bridge."""
        if self._telegram_bridge is None:
            return
        self._telegram_bridge.stop()
        self._telegram_bridge = None
        self.say(self._msg("telegram_stopped"))

    def telegram_reply(self, text: str) -> str | None:
        """Handle one Telegram message and return Peter's reply.

        Runs the normal command handler with say() captured, and with
        ask() short-circuited (no microphone on Telegram — follow-up
        questions are skipped instead of blocking on the console).
        """
        collected: list[str] = []
        original_say = self.say

        def _collect(msg: str) -> None:
            collected.append(msg)
            print(f"{ASSISTANT_NAME}: {msg}")

        self.say = _collect  # type: ignore[method-assign]
        self._telegram_mode = True
        try:
            self.handle(text)
        except StopAssistant:
            pass
        except Exception:
            log.exception("Telegram message failed: %s", text)
        finally:
            self.say = original_say  # type: ignore[method-assign]
            self._telegram_mode = False
        if not collected:
            return None
        return " ".join(collected)

    def _fire_due_alarms(self) -> None:
        """Fire daily recurring alarms whose minute has arrived (v3.4.0)."""
        alarms = list_alarms(ALARMS_PATH)
        if not alarms:
            return
        now = datetime.datetime.now()
        due = due_alarms(alarms, now)
        if not due:
            return
        for alarm in due:
            self._last_fired = {"kind": "alarm", "text": alarm.get("label", "")}
            toast(f"Alarm — {alarm.get('time', '')}")
            vibrate(500)
            self.say(self._msg("alarm_fired", time=alarm.get("time", "")))
            mark_fired(alarms, alarm)
        save_json_file(ALARMS_PATH, alarms)

    def _fire_nudges(self) -> None:
        """Speak timetable/deadline nudges at the right moment (v3.4.0).

        Voice mode only, while Peter is running, once a minute at
        most, cheap date arithmetic over local files. "nudges band
        karo" turns this off. Each nudge fires once per day.
        """
        if self.text_mode or not self.nudges_enabled or self.battery_saver:
            return
        now = datetime.datetime.now()
        today = now.strftime("%Y-%m-%d")
        if self._nudges_day != today:
            self._nudges_day = today
            self._nudges_fired_today = set()
        timetable = load_timetable()
        deadlines = upcoming_deadlines(DEADLINES_PATH, days=3)
        exam = exam_countdown(DEADLINES_PATH)
        for nudge in due_nudges(now, timetable, deadlines, exam):
            nid = nudge.get("id")
            if nid in self._nudges_fired_today:
                continue
            self._nudges_fired_today.add(nid)
            key = nudge.get("key")
            if key:
                params = {k: v for k, v in nudge.items() if k not in ("id", "key")}
                self.say(self._msg(key, **params))

    def handle(self, query: str) -> None:
        query = query.strip().lower()
        if not query:
            return
        # SMS text is private: a "reply <text>" or "send sms ..." command
        # carries the message itself, so it is never logged and never
        # written to the history file (same rule as passwords).
        sms_private = query.startswith("reply ") or "send sms" in query or "send a sms" in query
        if "password" in query:
            # Never write a password to the log.
            log.info("Heard: [password check — password hidden]")
        elif sms_private:
            log.info("Heard: [sms — content hidden]")
        else:
            log.info("Heard: %s", query)
        # Roman-Hindi words ("samay", "mausam", "kholo") map to the English
        # words the skills understand. Devanagari from hi-IN recognition
        # ("समय क्या है") is mapped to Roman first, then to English.
        if "password" not in query and not sms_private:
            # Never record a password check in the history. Record what the
            # user actually said, before the Hindi translation.
            append_history(HISTORY_PATH, query)
        # v3.4.0: multi-turn — resolve follow-ups against the turns so
        # far (before adding this one, so "aur batao" repeats the
        # previous command, not itself). Works on the raw query:
        # Roman-Hindi follow-ups only match pre-translation.
        resolved = self.context.resolve(query)
        self.context.add("user", query)
        if resolved is not None:
            kind, value = resolved
            if kind == "remember":
                if value:
                    memory = load_json_file(MEMORY_PATH)
                    if not isinstance(memory, dict):
                        memory = {}
                    memory[f"my {value}"] = value
                    save_json_file(MEMORY_PATH, memory)
                    self.say(self._msg("followup_remembered", topic=value))
                else:
                    self.say(self._msg("followup_no_last"))
                return
            if kind == "repeat":
                if value:
                    query = value
                else:
                    self.say(self._msg("followup_no_last"))
                    return
            elif kind == "weather":
                if value:
                    query = f"weather in {value}"
                else:
                    self.say(self._msg("followup_no_last"))
                    return
        query = translate_hindi(transliterate_devanagari(query))
        if self.lang == "bho":
            # Roman Bhojpuri words ("ka ba" -> "what is") map the same way.
            query = translate_bhojpuri(query)
        self.last_command = query
        if "calculate" in query or self._is_arithmetic(query):
            # v3.8.0 (Worker E): "calculate <thing>" that belongs to an
            # extras skill (tip, EMI, BMI, ...) is routed there first —
            # the arithmetic branch below would try to eval it and fail.
            extras_handler = find_extras_handler(query)
            if extras_handler is not None:
                try:
                    extras_handler(self, query)
                except StopAssistant:
                    raise
                except Exception:
                    log.exception("Handler failed for query: %s", query)
                    self.say(self._msg("went_wrong"))
                return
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
            # Did you mean? Suggest the closest known command instead of
            # just saying "I didn't understand".
            suggestion = suggest_command(query, COMMANDS)
            if suggestion:
                self.say(self._msg("did_you_mean", suggestion=suggestion))
                return
            self.say(self._msg("unknown"))
            return
        try:
            handler(self, query)
        except StopAssistant:
            raise
        except Exception:
            if sms_private:
                log.exception("Handler failed for query: [sms — content hidden]")
            else:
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
        except (ValueError, ZeroDivisionError, OverflowError):
            # safe_calculate normalises these to ValueError, but this
            # runs outside the skill-handler try/except, so the catch
            # stays wide on purpose (mirrors the laptop side).
            self.say(self._msg("cannot_calculate"))

    def _ask_web(self, query: str) -> bool:
        """DuckDuckGo instant answer for an unmatched question.

        Returns True when an answer was spoken. Free, no key. When
        DuckDuckGo has nothing, the on-device LLM is asked next (no
        cloud, no key — only when a model is downloaded), and only then
        Gemini, when enabled (opt-in, key on this device only).
        Gemini stays last so the local model is always preferred.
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
        if self._ask_llm(query):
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

    # -- on-device LLM brain + second brain (v3.5.0) --------------------
    def _repo_root(self) -> str:
        """Repo root (parent of android/) — where peter/ lives.

        The phone update copies the whole repo to
        ~/peter-voice-assistant, so the shared LLM/second-brain modules
        are one folder up. When only the android/ folder was copied,
        the import below just fails and the LLM stays unavailable.
        """
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def llm(self):
        """Lazily built on-device LLM (None when no model/backend).

        Imports the shared peter.llm module from the repo root; the
        model file (~/.peter/models/) is only opened on first use, so
        starting Peter stays fast.
        """
        if self._llm is None:
            try:
                root = self._repo_root()
                if root not in sys.path:
                    sys.path.insert(0, root)
                from peter.llm import LocalLLM

                self._llm = LocalLLM()
            except Exception:
                log.warning("On-device LLM unavailable on this phone.")
                self._llm = False
        if not self._llm:
            return None
        return self._llm if self._llm.available() else None

    def second_brain(self):
        """Lazily built local notes index (built on first use)."""
        if self._second_brain is None:
            try:
                root = self._repo_root()
                if root not in sys.path:
                    sys.path.insert(0, root)
                from peter.secondbrain import SecondBrain

                self._second_brain = SecondBrain(project_root=root)
            except Exception:
                log.warning("Second brain unavailable on this phone.")
                self._second_brain = False
        return self._second_brain if self._second_brain else None

    def _ask_llm(self, query: str) -> bool:
        """Ask the on-device LLM. Returns True when an answer was spoken.

        Skipped (False) when the LLM is off, or when no model file or
        backend is on this phone — the caller then tries Gemini or
        says it does not know. A missing model is never faked.
        """
        if not self.llm_enabled:
            return False
        llm = self.llm()
        if llm is None:
            return False
        answer = llm.ask(query)
        if not answer:
            return False
        # Remember the topic so "aur batao" / "usko yaad rakhna" can
        # refer back to this question (v3.4.0 multi-turn).
        self.context.note_topic(query)
        self.say(self._msg("from_llm", answer=answer))
        return True

    def wait_for_wake_word(self) -> None:
        """Sleep until someone says "Hey Peter" (voice mode only, off by default).

        When a real OpenWakeWord model is on this device it scores the
        microphone directly; otherwise the v3.2.0 spotter (listen for the
        phrase in recognised speech) runs instead — a loud TV can wake
        that one, and it uses more battery than idle, so keep the phone
        charging for long sessions.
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
        """Wake-word loop with the real OpenWakeWord model. False when absent.

        Needs ``pip install openwakeword`` plus a decoded "hey peter"
        model (see android/README.md). Scores 2-second microphone
        bursts with the model; returns True only when it actually
        waited and heard the wake word. False means "no model" and the
        caller falls back to the energy-gated spotter.
        """
        detector = self.hotword_detector()
        if detector is None:
            return False
        print("Hotword model loaded — listening for 'Hey Peter'.")
        while not self.stop_requested:
            try:
                pcm = self._record_pcm_16k(seconds=2)
                if pcm is None:
                    time.sleep(1)
                    continue
                if detector.is_wake_word(pcm):
                    return True
            except (KeyboardInterrupt, EOFError):
                return False
            except Exception:
                log.exception("Hotword listen failed.")
                time.sleep(1)
        return False

    # -- scheduler + battery announcements -----------------------------------

    def _start_schedule_thread(self) -> None:
        if self._schedule_thread is not None:
            return

        def _loop() -> None:
            while not self.stop_requested:
                try:
                    self._fire_due_schedules()
                    self._fire_due_alarms()
                    self._fire_nudges()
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
            self._last_fired = {"kind": "reminder", "text": entry.get("task", "")}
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
        if self.dashboard:
            url = self.start_web_dashboard()
            print(f"Dashboard: {url} (read-only, this device only)")
        if self.telegram:
            self.start_telegram()
        if self.wake_word and not self.text_mode:
            self.wait_for_wake_word()
            if self.stop_requested:
                return
        self.greet()
        self.maybe_suggest_battery_saver()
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
    ctx._last_fired = {"kind": "timer", "text": label}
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
    ctx._last_fired = {"kind": "alarm", "text": time_label}
    toast(f"Alarm — {time_label}")
    vibrate(500)
    ctx.say(ctx._msg("alarm_fired", time=time_label))


@command(["set an alarm", "set alarm", "alarm for", "alarm"], "Set an alarm for a clock time (notification + voice when it fires)")
def set_alarm(ctx, query):
    # v3.4.0: recurring / list / cancel all live here, because every
    # one of those phrases contains "alarm".
    if any(w in query for w in ("roz", "every day", "daily", "har roz", "pratidin")):
        return _alarm_add_daily(ctx, query)
    if any(w in query for w in ("dikhao", "show", "list", "mere alarm", "my alarms")):
        return _alarm_list(ctx, query)
    if any(w in query for w in ("stop", "cancel", "band", "hatao", "delete", "remove")):
        return _alarm_cancel(ctx, query)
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
    _note(ctx, topic="news")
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


# ------------------------------------------------------------- second brain (v3.5.0)
# Registered BEFORE take_note on purpose: "mere notes me ..." contains
# "note", so the specific second-brain handler must win.

def _phone_repo_root() -> str:
    """Repo root (parent of android/) — where peter/ lives."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _phone_llm(ctx):
    """The on-device LLM: the Assistant's lazy one, or None.

    Test fakes have no ``llm()`` — they get None (no model).
    """
    accessor = getattr(ctx, "llm", None)
    if callable(accessor):
        try:
            return accessor()
        except Exception:
            return None
    return None


def _phone_brain(ctx):
    """The second brain: the Assistant's lazy one, or a fresh index.

    Test fakes have no ``second_brain()`` — they get a plain index
    over the repo root instead.
    """
    accessor = getattr(ctx, "second_brain", None)
    if callable(accessor):
        try:
            return accessor()
        except Exception:
            return None
    try:
        root = _phone_repo_root()
        if root not in sys.path:
            sys.path.insert(0, root)
        from peter.secondbrain import SecondBrain

        return SecondBrain(project_root=root)
    except Exception:
        return None


def _clean_brain_topic(topic: str) -> str:
    """Strip leftover question words from a notes question.

    "mere notes me dbms kya hai" arrives translated as
    "mere notes me dbms kya" — drop the trailing "kya"/"what is"
    and any leading "what is" so the index is searched for "dbms".
    """
    words = (topic or "").strip().split()
    fillers = {"kya", "what", "is", "hai", "hain", "batao", "tell", "me"}
    while words and words[0] in fillers:
        words.pop(0)
    while words and words[-1] in fillers:
        words.pop()
    return " ".join(words)


@command(["rebuild my notes", "reindex my notes", "rebuild notes", "reindex notes"],
         "Rebuild the second-brain index after adding files")
def rebuild_second_brain(ctx, query):
    brain = _phone_brain(ctx)
    if brain is None:
        folder = os.path.join(os.path.expanduser("~"), "peter-files")
        ctx.say(ctx._msg("brain_no_files", folder=folder))
        return
    stats = brain.rebuild()
    if not stats.get("chunks"):
        try:
            root = _phone_repo_root()
            if root not in sys.path:
                sys.path.insert(0, root)
            from peter.secondbrain import DEFAULT_FILES_DIR

            folder = DEFAULT_FILES_DIR
        except Exception:
            folder = os.path.join(os.path.expanduser("~"), "peter-files")
        ctx.say(ctx._msg("brain_no_files", folder=folder))
        return
    ctx.say(
        ctx._msg(
            "brain_indexed",
            chunks=stats["chunks"],
            files=stats["files"],
        )
    )
    if stats.get("scanned_pdf"):
        ctx.say(
            ctx._msg("brain_scanned_pdf", files=", ".join(stats["scanned_pdf"]))
        )


@command(
    ["mere notes me", "my notes me", "in my notes", "mere files me",
     "in my files", "second brain", "mere notes", "my notes"],
    "Answer from your own notes, quiz banks and files (local only)",
)
def search_second_brain(ctx, query):
    topic = _clean_brain_topic(
        extract_topic(
            query,
            "mere notes me", "my notes me", "in my notes",
            "mere files me", "in my files", "second brain",
            "mere notes", "my notes",
        )
    )
    if not topic:
        topic = _clean_brain_topic(ctx.ask(ctx._msg("brain_how")))
    if not topic:
        return
    brain = _phone_brain(ctx)
    if brain is None:
        ctx.say(ctx._msg("brain_empty", topic=topic))
        return
    if not brain.is_indexed():
        brain.build()
    answer, sources = brain.answer(topic, llm=_phone_llm(ctx))
    if answer is None:
        ctx.say(ctx._msg("brain_empty", topic=topic))
        return
    ctx.say(ctx._msg("brain_found", sources=", ".join(sources), answer=answer))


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
    elif lang == "bho":
        ctx.say(msg("time_is", lang, time=format_time_bhojpuri(now)))
    else:
        ctx.say(msg("time_is", lang, time=now.strftime("%I:%M %p")))


@command(["date", "day is it"], "Tell today's date")
def tell_date(ctx, query):
    lang = _lang_of(ctx)
    now = datetime.datetime.now()
    if lang == "hi":
        ctx.say(msg("date_is", lang, date=format_date_hindi(now)))
    elif lang == "bho":
        ctx.say(msg("date_is", lang, date=format_date_bhojpuri(now)))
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
    ctx._last_fired = {"kind": "reminder", "text": text}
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

        _note(ctx, topic=topic)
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
            _note(ctx, topic=city, city=city)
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
    # v3.4.0: "5 minute baad phir yaad dilana" becomes "phir note
    # dilana" after translation, so it lands here — it is a snooze,
    # not a note.
    if "snooze" in query or "phir note" in query or "baad phir" in query:
        return _snooze(ctx, query)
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

def _check_speaker(ctx) -> bool:
    """The voice check gate (True when no voiceprint is enrolled).

    A handler context without a speaker check (e.g. FakeCtx in tests)
    is treated as "no voiceprint enrolled" and allowed through.
    """
    check = getattr(ctx, "check_speaker", None)
    return check() if callable(check) else True


def _dial_number(ctx, number: str) -> None:
    """Open the dialler for ``number`` (the user presses Call)."""
    ok, error = run_cmd(
        ["am", "start", "-a", "android.intent.action.DIAL", "-d", f"tel:{number}"],
        timeout=10,
    )
    if ok:
        ctx.say(ctx._msg("call_opening", number=number))
    else:
        ctx.say(ctx._msg("call_failed", error=error))


def call_contact_by_name(ctx, name: str) -> None:
    """Call a contact by name: Termux contacts first, contacts.json fallback.

    No match / multiple matches asks which one. A single match opens
    the dialler (the user presses Call), after the voice check and the
    PIN gate. Numbers are never logged.
    """
    contacts = load_termux_contacts()
    if not contacts:
        contacts = load_contacts(CONTACTS_PATH)
    if not contacts:
        ctx.say(ctx._msg("contacts_empty"))
        return
    if not name:
        ctx.say(ctx._msg("contacts_how"))
        return
    matches = find_contacts(name, contacts)
    if not matches:
        ctx.say(ctx._msg("contact_no_contact", name=name))
        return
    if len(matches) > 1:
        names = ", ".join(str(m.get("name")) for m in matches)
        ctx.say(ctx._msg("contact_which", names=names))
        return
    contact = matches[0]
    if not _check_speaker(ctx):
        return
    if not ctx.check_pin():
        return
    _dial_number(ctx, str(contact.get("number")))


@command(["call"], "Call a number or a contact by name (opens the dialler, you press Call)")
def call_number(ctx, query):
    number = parse_phone_number(query)
    if number:
        if not ctx.check_pin():
            return
        if not _check_speaker(ctx):
            return
        _dial_number(ctx, number)
        return
    name = parse_contact_call(query)
    if name:
        # Contact path does its own voice check + PIN (once each).
        call_contact_by_name(ctx, name)
        return
    asked = ctx.ask(ctx._msg("call_ask"))
    number = parse_phone_number(asked)
    if number:
        if not ctx.check_pin():
            return
        if not _check_speaker(ctx):
            return
        _dial_number(ctx, number)
        return
    name = parse_contact_call(asked)
    if name:
        call_contact_by_name(ctx, name)
        return
    ctx.say(ctx._msg("call_no_number"))


@command(["send sms", "send a sms", "text"], "Text someone (opens Messages, you press Send)")
def send_sms(ctx, query):
    if not ctx.check_pin():
        return
    if not _check_speaker(ctx):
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
    # v3.4.0: "battery saver ..." lives here — "battery" is this
    # skill's keyword, so it wins the routing for that phrase.
    if "saver" in query:
        return _battery_saver_command(ctx, query)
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
    # Voice check when a voiceprint is enrolled (fails closed).
    if not _check_speaker(ctx):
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
        # v3.4.0: "translate it" / "translate karo" hit this handler
        # first ("translate" is its keyword) — when a photo was just
        # read, translate that text instead of asking how to translate.
        if getattr(ctx, "_last_ocr_text", None) and any(
            word in query
            for word in ("translate it", "iska translate", "translate karo", "translate this")
        ):
            return ocr_translate(ctx, query)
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
    upcoming = upcoming_deadlines(DEADLINES_PATH)
    if upcoming:
        deadlines_part = ctx._msg(
            "briefing_deadlines",
            items="; ".join(
                f"{entry['subject']} ({entry['date']})" for entry in upcoming
            ),
        )
    else:
        deadlines_part = ctx._msg("briefing_no_deadlines")
    return {
        "time": time_str,
        "date": date_str,
        "weather": weather_part,
        "news": news_part,
        "reminders": reminders_part,
        "classes": classes_part,
        "deadlines": deadlines_part,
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


@command(["llm on", "turn llm on", "on-device ai on", "ai brain on"],
         "Turn the on-device LLM brain on (model stays on this device)")
def llm_on(ctx, query):
    ctx.llm_enabled = True
    if _phone_llm(ctx) is None:
        ctx.say(ctx._msg("llm_no_model"))
        return
    ctx.say(ctx._msg("llm_on"))


@command(["llm off", "turn llm off", "on-device ai off", "ai brain off"],
         "Turn the on-device LLM brain off")
def llm_off(ctx, query):
    ctx.llm_enabled = False
    ctx.say(ctx._msg("llm_off"))


@command(["llm status", "ai brain status", "on-device ai status"],
         "Check whether the on-device LLM model is ready")
def llm_status(ctx, query):
    llm = _phone_llm(ctx)
    model = "no model downloaded yet"
    if llm is not None:
        try:
            model = llm.status().get("model_name") or model
        except Exception:
            pass
    if getattr(ctx, "llm_enabled", True):
        ctx.say(ctx._msg("llm_status_on", model=model))
    else:
        ctx.say(ctx._msg("llm_status_off", model=model))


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


# ------------------------------------------------------------- v3.3.0
# Language switch, real hotword, SMS read+reply, expenses, study mode
# + deadlines, Piper voice, web dashboard, voice enrollment.
# Mirrors the laptop skills in peter/skills.py (same commands, same
# file formats) — only the phone parts differ (Termux:API, notifications).

def _first_number(text: str):
    """First number in ``text`` as a float, or None."""
    match = re.search(r"(\d+(?:\.\d{1,2})?)", text or "")
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _set_language(ctx, lang: str) -> None:
    """Switch reply language ("en", "hi" or "bho")."""
    ctx.lang = lang
    ctx.tts_lang = "hi-IN" if lang in ("hi", "bho") else "en-IN"
    code = {"en": "en-IN", "hi": "hi-IN", "bho": "bho-IN"}[lang]
    ctx.say(ctx._msg("lang_set", language=code))


@command(["bhojpuri", "speak bhojpuri", "bhojpuri mein bolo"], "Switch replies to Bhojpuri")
def switch_bhojpuri(ctx, query):
    _set_language(ctx, "bho")


@command(["speak hindi", "hindi mein bolo"], "Switch replies to Hindi")
def switch_hindi(ctx, query):
    _set_language(ctx, "hi")


@command(["speak english", "english mein bolo"], "Switch replies to English")
def switch_english(ctx, query):
    _set_language(ctx, "en")


# ------------------------------------------------------------- hotword


@command(["hotword on", "wake word on"], "Turn the Hey Peter wake word on")
def hotword_on(ctx, query):
    detector = None
    getter = getattr(ctx, "hotword_detector", None)
    if callable(getter):
        detector = getter()
    else:
        candidate = HotwordDetector()
        detector = candidate if candidate.available() else None
    if detector is not None:
        ctx.wake_word = True
        ctx.say(ctx._msg("hotword_on"))
    else:
        ctx.say(ctx._msg("hotword_no_model"))


@command(["hotword off", "wake word off"], "Turn the Hey Peter wake word off")
def hotword_off(ctx, query):
    ctx.wake_word = False
    ctx.say(ctx._msg("hotword_off"))


# ------------------------------------------------------------- SMS (phone only)
# SMS bodies are private: they are spoken with say_private (never
# logged) and the "reply <text>" command never reaches history.json
# (see AndroidAssistant.handle).

@command(["read my messages", "read my sms", "mere message", "my sms", "sms padho"], "Read your latest unread SMS (phone only)")
def read_sms(ctx, query):
    ok, out = run_cmd(["termux-sms-inbox"], timeout=15)
    if not ok:
        ctx.say(ctx._msg("sms_read_fail"))
        return
    entry = latest_unread_sms(parse_sms_inbox(out))
    if entry is None:
        ctx.say(ctx._msg("sms_none"))
        return
    sender = entry.get("address") or "unknown"
    ctx._last_sms_number = sender
    ctx._last_sms_sender = sender
    ctx.say(ctx._msg("sms_from", sender=sender))
    body = entry.get("body") or ""
    say_private = getattr(ctx, "say_private", None)
    if callable(say_private):
        say_private(body)
    else:
        ctx.say(body)


@command(["reply "], "Reply to the last SMS you read (PIN + voice checked)")
def reply_sms(ctx, query):
    number = getattr(ctx, "_last_sms_number", "") or ""
    if not number:
        ctx.say(ctx._msg("sms_reply_how"))
        return
    text = extract_topic(query, "reply").strip()
    if not _check_speaker(ctx):
        return
    if not ctx.check_pin():
        return
    if not text:
        text = ctx.ask(ctx._msg("sms_ask_text"))
    if not text:
        return
    ok, error = run_cmd(["termux-sms-send", "-n", number, text], timeout=15)
    if ok:
        ctx.say(ctx._msg("sms_sent"))
    else:
        ctx.say(ctx._msg("sms_send_failed", error=error))


# ------------------------------------------------------------- expenses


@command(["kharcha", "expense", "spent"], "Record or ask about expenses")
def expenses_handler(ctx, query):
    path = EXPENSES_PATH
    if "delete" in query or "hatao" in query or "mitao" in query:
        amount = _first_number(query)
        if amount is None:
            ctx.say(ctx._msg("expense_delete_how"))
            return
        if not _check_speaker(ctx):
            return
        entries = load_json_file(path)
        if not isinstance(entries, list):
            entries = []
        index = None
        for i in range(len(entries) - 1, -1, -1):
            try:
                if float(entries[i].get("amount", 0)) == amount:
                    index = i
                    break
            except (TypeError, ValueError):
                continue
        if index is None:
            ctx.say(ctx._msg("expense_not_found", amount=amount))
            return
        removed = delete_expense(path, index)
        if removed is None:
            ctx.say(ctx._msg("expense_not_found", amount=amount))
        else:
            ctx.say(
                ctx._msg(
                    "expense_deleted",
                    amount=removed.get("amount", amount),
                    note=removed.get("note") or "",
                )
            )
        return
    if "aaj" in query or "today" in query:
        items = expenses_on(path)
        ctx.say(ctx._msg("expense_today", amount=total_expenses(items), count=len(items)))
        return
    if "mahine" in query or "month" in query:
        items = expenses_month(path)
        ctx.say(ctx._msg("expense_month", amount=total_expenses(items), count=len(items)))
        return
    if "summary" in query:
        summary = expense_summary(path)
        by_note = summary.get("by_note") or {}
        if not by_note:
            ctx.say(ctx._msg("expense_empty"))
            return
        parts = ", ".join(
            f"{note}: {amt}"
            for note, amt in sorted(by_note.items(), key=lambda kv: -kv[1])[:5]
        )
        ctx.say(
            ctx._msg(
                "expense_summary",
                amount=summary.get("month"),
                count=summary.get("month_count"),
                breakdown=parts,
            )
        )
        return
    parsed = parse_expense(query)
    if parsed:
        amount, note = parsed
        note = note or ("kharcha" if _lang_of(ctx) in ("hi", "bho") else "expense")
        if add_expense(path, amount, note) is not None:
            ctx.say(ctx._msg("expense_saved", amount=amount, note=note))
        else:
            ctx.say(ctx._msg("expense_how"))
        return
    ctx.say(ctx._msg("expense_how"))


# ------------------------------------------------------------- study mode


def _study_focus_done(ctx) -> None:
    """Focus part ended: voice + notification + vibration."""
    text = ctx._msg("study_focus_done")
    ctx.say(text)
    run_cmd(
        ["termux-notification", "--title", "Peter — study mode", "--content", text],
        timeout=10,
    )
    vibrate(500)


def _study_break_done(ctx) -> None:
    """Break part ended: voice + notification + vibration."""
    text = ctx._msg("study_break_done")
    ctx.say(text)
    run_cmd(
        ["termux-notification", "--title", "Peter — study mode", "--content", text],
        timeout=10,
    )
    vibrate(500)


@command(["study mode", "padhai mode", "focus mode"], "Start a 25-minute Pomodoro focus timer")
def study_mode(ctx, query):
    pomodoro = getattr(ctx, "_pomodoro", None)
    if pomodoro is not None and pomodoro.state in ("focus", "break"):
        ctx.say(ctx._msg("study_already"))
        return
    pomodoro = Pomodoro(
        STUDY_PATH,
        on_focus_done=lambda: _study_focus_done(ctx),
        on_break_done=lambda: _study_break_done(ctx),
    )
    ctx._pomodoro = pomodoro
    pomodoro.start()
    ctx.say(ctx._msg("study_started", minutes=pomodoro.focus_seconds // 60))


@command(["study stop", "stop study", "padhai band"], "Stop the focus timer")
def study_stop(ctx, query):
    pomodoro = getattr(ctx, "_pomodoro", None)
    if pomodoro is None or pomodoro.state not in ("focus", "break"):
        ctx.say(ctx._msg("study_stopped"))
        return
    pomodoro.stop()
    ctx.say(ctx._msg("study_stopped"))


@command(["pomodoro", "kitne pomodoro"], "How many focus sessions completed today")
def study_today(ctx, query):
    count = pomodoros_today(STUDY_PATH)
    ctx.say(ctx._msg("study_today", count=count))


# ------------------------------------------------------------- deadlines + exam


@command(["my deadlines", "upcoming deadlines", "deadlines list"], "List upcoming deadlines")
def deadline_list(ctx, query):
    items = upcoming_deadlines(DEADLINES_PATH)
    if not items:
        ctx.say(ctx._msg("deadlines_empty"))
        return
    text = "; ".join(f"{d['subject']} ({d['date']})" for d in items)
    ctx.say(ctx._msg("deadlines_list", items=text))


@command(["assignment", "deadline", "yaad rakhna"], "Remember an assignment deadline")
def deadline_add(ctx, query):
    parsed = parse_deadline(query)
    if not parsed:
        ctx.say(ctx._msg("deadline_how"))
        return
    subject, date = parsed
    if add_deadline(DEADLINES_PATH, subject, date) is None:
        ctx.say(ctx._msg("deadline_how"))
        return
    ctx.say(ctx._msg("deadline_saved", subject=subject, date=date.isoformat()))


@command(["exam countdown", "exam kitne din"], "Days left to the exam")
def exam_countdown_handler(ctx, query):
    result = exam_countdown(DEADLINES_PATH)
    if result is None:
        ctx.say(ctx._msg("exam_none"))
        return
    days = result.get("days_left", 0)
    subject = result.get("subject", "exam")
    date = result.get("date", "")
    if days == 0:
        ctx.say(ctx._msg("exam_countdown_today", subject=subject))
    else:
        ctx.say(ctx._msg("exam_countdown", days=days, subject=subject, date=date))


@command(["exam date", "set exam", "mera exam", "exam on"], "Store the exam date")
def exam_set(ctx, query):
    date = parse_date(query)
    if date is None:
        ctx.say(ctx._msg("deadline_how"))
        return
    if set_exam(DEADLINES_PATH, date) is None:
        ctx.say(ctx._msg("deadline_how"))
        return
    ctx.say(ctx._msg("exam_set", subject="exam", date=date.isoformat()))


# ------------------------------------------------------------- Piper voice


@command(["piper voice", "use piper", "natural voice"], "Switch to the Piper Hindi voice")
def piper_on(ctx, query):
    lang = "hi" if _lang_of(ctx) in ("hi", "bho") else "en"
    speaker = PiperSpeaker(lang=lang)
    if not speaker.available():
        ctx.say(ctx._msg("piper_no_model"))
        return
    ctx.tts_choice = "piper"
    ctx.say(ctx._msg("piper_on"))


@command(["normal voice", "default voice"], "Switch back to the default voice")
def piper_off(ctx, query):
    ctx.tts_choice = "auto"
    ctx.say(ctx._msg("piper_off"))


# ------------------------------------------------------------- web dashboard


@command(["dashboard on", "web dashboard", "peter dashboard"], "Open the local web dashboard")
def web_dashboard(ctx, query):
    starter = getattr(ctx, "start_web_dashboard", None)
    if starter is None:
        ctx.say(ctx._msg("dashboard_web_open", url="http://127.0.0.1:8765"))
        return
    try:
        url = starter()
    except Exception:
        ctx.say(ctx._msg("dashboard_web_open", url="http://127.0.0.1:8765"))
        return
    ctx.say(ctx._msg("dashboard_web_open", url=url))


# ------------------------------------------------------------- voice enrollment


@command(["meri awaaz seekho", "learn my voice", "remember my voice"], "Enroll your voice for speaker checks")
def voice_enroll(ctx, query):
    if getattr(ctx, "text_mode", False):
        ctx.say(ctx._msg("voice_enroll_text_mode"))
        return
    recorder = getattr(ctx, "record_voice_samples", None)
    record_one = getattr(ctx, "_record_pcm_16k", None)
    ctx.say(ctx._msg("voice_enroll_start"))
    samples: list[bytes] = []
    if callable(record_one):
        # Prompt per sample so he knows when to speak.
        for n in (1, 2, 3):
            ctx.say(ctx._msg("voice_enroll_say", n=n))
            pcm = record_one(seconds=3)
            if pcm:
                samples.append(pcm)
    elif callable(recorder):
        samples = recorder(3)
    if len(samples) < 3:
        ctx.say(ctx._msg("voice_enroll_failed"))
        return
    vp = Voiceprint()
    if not vp.available():
        ctx.say(ctx._msg("voice_no_model"))
        return
    embedding = vp.enroll(samples)
    if embedding is None:
        ctx.say(ctx._msg("voice_enroll_failed"))
        return
    if save_voiceprint(VOICEPRINT_PATH, embedding):
        ctx.say(ctx._msg("voice_enroll_done"))
    else:
        ctx.say(ctx._msg("voice_enroll_failed"))


# ------------------------------------------------------------- greeting
# Registered last on purpose: "hello" appears inside other commands
# ("whatsapp 9876543210 hello", "copy hello to clipboard"), so specific
# skills must win over the greeting.

@command(["hello", "hi peter"], "Greet Peter")
def hello(ctx, query):
    part = greeting_for_hour(datetime.datetime.now().hour, _lang_of(ctx))
    ctx.say(msg("greeting", _lang_of(ctx), part=part, name=USER_NAME))


# ------------------------------------------------------------- v3.4.0
# Train status, quiz mode, photo OCR, emergency SOS, snooze +
# recurring alarms, habits + diary, proactive nudges, Telegram,
# YouTube stats, Gmail, battery saver and multi-turn conversation.
# Mirrors the laptop skills in peter/skills.py (same commands, same
# file formats) — only the phone parts differ (Termux:API, SMS/GPS,
# notifications, run_cmd).
#
# Keyword-collision notes (checked against the handlers above):
# - "exam prep" is NOT a quiz keyword: the exam-date skill owns
#   "exam " and would win. Quiz uses "quiz" / "sawal poocho".
# - "nudges band karo" -> "nudges stop karo" hits stop(): stop()
#   delegates to _nudges_toggle. "battery saver" hits battery():
#   it delegates to _battery_saver_command. "phir yaad dilana" ->
#   "phir note dilana" hits take_note(): it delegates to _snooze.
#   "roz ... alarm" / "mere alarm dikhao" / "alarm band karo" hit
#   set_alarm(): it delegates.
# - "emergency contact ..." is registered before the bare
#   "emergency" handler below ("emergency" is a substring of it).
# - "habit list" is registered before the bare "habit" add handler.
# - "translate it" / "translate karo" hit the translate handler
#   first ("translate" is its keyword), so translate() delegates to
#   ocr_translate() when a photo was just read.
# - "my email" is an about_user keyword; the Gmail handler uses
#   "unread" / "kitne email" / "mere email" / "email aaye" /
#   "email dikhao" / "inbox", none of which collide with it.


# ------------------------------------------------------------- SOS


@command(["emergency contact"], "Save the emergency contact for SOS")
def sos_set_contact(ctx, query):
    parsed = parse_emergency_contact(query)
    if parsed is None:
        ctx.say(ctx._msg("sos_contact_how"))
        return
    name, number = parsed
    if save_emergency_contact(SOS_PATH, name, number):
        ctx.say(ctx._msg("sos_contact_saved", name=name, number=number))
    else:
        ctx.say(ctx._msg("sos_contact_failed"))


@command(["emergency", "sos", "madad"], "Emergency SOS (sends SMS + live location to your saved contact)")
def sos_emergency(ctx, query):
    contact = load_emergency_contact(SOS_PATH)
    if contact is None:
        ctx.say(ctx._msg("sos_no_contact"))
        return
    # Default: one spoken confirmation, unless he says "abhi bhejo".
    if "abhi" not in query and "now" not in query:
        answer = ctx.ask(ctx._msg("sos_confirm", name=contact["name"]))
        answer = (answer or "").strip().lower()
        if answer not in ("yes", "haan", "ha", "sure", "bhejo", "bhej do"):
            ctx.say(ctx._msg("sos_cancelled"))
            return
    location_text = get_live_location_text()
    if location_text is None:
        ctx.say(ctx._msg("sos_no_location"))
    # The SMS text is never logged and never spoken back — it goes
    # only to termux-sms-send. SOS is NOT PIN-gated (see README).
    text = build_sos_message(USER_NAME, location_text)
    ok, _error = run_cmd(
        ["termux-sms-send", "-n", contact["number"], text], timeout=30
    )
    if ok:
        ctx.say(ctx._msg("sos_sent", name=contact["name"]))
    else:
        ctx.say(ctx._msg("sos_no_sms"))


# ------------------------------------------------------------- habits


def _parse_habit_name(query: str) -> str:
    """Habit name from "habit exercise add karo" -> "exercise"."""
    text = query
    for word in ("habit", "aadat", "add karo", "track karo", "shuru karo", "add", "karo", "start"):
        text = text.replace(word, " ")
    return " ".join(text.split())


def _parse_habit_done_name(query: str) -> str:
    """Habit name from "aaj exercise ho gaya" -> "exercise"."""
    text = query
    for word in ("aaj", "today", "ho gaya", "ho gya", "done", "ho"):
        text = text.replace(word, " ")
    return " ".join(text.split())


@command(["habit list", "meri habit", "my habits"], "List your habits and streaks")
def habits_list(ctx, query):
    names = list_habits(HABITS_PATH)
    if not names:
        ctx.say(ctx._msg("habit_list_empty"))
        return
    streaks = streaks_all(HABITS_PATH)
    items = ", ".join(
        f"{name} ({streaks.get(name, 0)}-day streak)" for name in names
    )
    ctx.say(ctx._msg("habit_list", items=items))


@command(["streak", "meri streak"], "Show habit streaks")
def habits_streaks(ctx, query):
    streaks = streaks_all(HABITS_PATH)
    if not streaks:
        ctx.say(ctx._msg("habit_list_empty"))
        return
    items = ", ".join(f"{name}: {days}" for name, days in streaks.items())
    ctx.say(ctx._msg("habit_streaks", items=items))


@command(["ho gaya", "ho gya"], "Mark a habit done for today")
def habit_done(ctx, query):
    name = _parse_habit_done_name(query)
    if not name:
        name = ctx.ask("Which habit is done?").strip().lower()
    if not name:
        return
    result = mark_done(HABITS_PATH, name)
    if result is None:
        ctx.say(ctx._msg("habit_unknown", name=name))
        return
    ctx.say(ctx._msg("habit_done", name=name, streak=result))


@command(["habit", "aadat"], "Add a habit to track")
def habit_add(ctx, query):
    name = _parse_habit_name(query)
    if not name:
        name = ctx.ask("Which habit should I add?").strip().lower()
    if not name:
        return
    if add_habit(HABITS_PATH, name):
        ctx.say(ctx._msg("habit_added", name=name))
    else:
        ctx.say(ctx._msg("habit_exists", name=name))


# ------------------------------------------------------------- diary


@command(["diary", "din ka summary", "day summary", "aaj ka diary"], "Today's diary / day summary")
def diary_today(ctx, query):
    diary = build_diary()
    parts = []
    if diary["expense_count"]:
        total = diary["expenses_today"]
        total_text = f"{total:g}" if isinstance(total, (int, float)) else str(total)
        parts.append(
            ctx._msg("diary_expenses", total=total_text, count=diary["expense_count"])
        )
    if diary["pomodoros"]:
        parts.append(ctx._msg("diary_study", count=diary["pomodoros"]))
    if diary["habits_done"]:
        parts.append(ctx._msg("diary_habits", items=", ".join(diary["habits_done"])))
    if diary["reminders_fired"]:
        parts.append(ctx._msg("diary_reminders", count=diary["reminders_fired"]))
    if diary["deadlines_soon"]:
        items = ", ".join(
            f"{d.get('subject')} ({d.get('date')})" for d in diary["deadlines_soon"]
        )
        parts.append(ctx._msg("diary_deadlines", items=items))
    if not parts:
        ctx.say(ctx._msg("diary_empty"))
        return
    ctx.say(ctx._msg("diary_summary", parts=" ".join(parts)))


# ------------------------------------------------------------- train


@command(["train", "pnr", "meri train", "my train"], "Train running status / PNR status (needs a provider API key)")
def train_status(ctx, query):
    # Save first: "my train pnr 1234567890" needs no API key.
    pnr_match = PNR_RE.search(query)
    if pnr_match and ("save" in query or "my train" in query or "meri train" in query):
        saved = save_my_train(MY_TRAIN_PATH, pnr=pnr_match.group(1))
        if saved.get("pnr"):
            ctx.say(ctx._msg("train_pnr_saved", pnr=saved["pnr"]))
        else:
            ctx.say(ctx._msg("train_fail"))
        return
    train_match = TRAIN_NO_RE.search(query)
    if train_match and ("save" in query or "my train" in query or "meri train" in query):
        saved = save_my_train(MY_TRAIN_PATH, train_no=train_match.group(1))
        if saved.get("train_no"):
            ctx.say(ctx._msg("train_no_saved", train_no=saved["train_no"]))
        else:
            ctx.say(ctx._msg("train_fail"))
        return
    key = load_train_key()
    if not key:
        ctx.say(ctx._msg("train_no_key"))
        return
    if pnr_match:
        status = fetch_pnr_status(pnr_match.group(1), key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        lines = pnr_reply_lines(status)
        ctx.say(
            ctx._msg(
                "train_status",
                pnr=pnr_match.group(1),
                lines=" ".join(lines) if lines else "no details",
            )
        )
        return
    if train_match:
        today = datetime.date.today().strftime("%d-%m-%Y")
        status = fetch_live_status(train_match.group(1), today, key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        position = (
            status.get("position")
            or status.get("current_station")
            or "unknown"
        )
        ctx.say(ctx._msg("train_live", lines=position))
        return
    saved = load_my_train(MY_TRAIN_PATH)
    if saved.get("pnr"):
        status = fetch_pnr_status(saved["pnr"], key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        lines = pnr_reply_lines(status)
        ctx.say(
            ctx._msg(
                "train_status",
                pnr=saved["pnr"],
                lines=" ".join(lines) if lines else "no details",
            )
        )
        return
    if saved.get("train_no"):
        today = datetime.date.today().strftime("%d-%m-%Y")
        status = fetch_live_status(saved["train_no"], today, key)
        if status is None:
            ctx.say(ctx._msg("train_fail"))
            return
        position = (
            status.get("position")
            or status.get("current_station")
            or "unknown"
        )
        ctx.say(ctx._msg("train_live", lines=position))
        return
    ctx.say(ctx._msg("train_no_pnr"))


# ------------------------------------------------------------- quiz


@command(["quiz", "sawal poocho", "mujhse sawal"], "Quiz mode / exam prep from local question banks")
def quiz_mode(ctx, query):
    if "banao" in query or "make" in query or "create" in query:
        name = query
        for word in ("quiz banao", "quiz", "banao", "make", "create", "karo"):
            name = name.replace(word, " ")
        name = " ".join(name.split()).strip().lower() or "dbms"
        ctx.say(ctx._msg("quiz_make_how", subject=name))
        return
    if "kaun se" in query or "which" in query or "subjects" in query:
        ctx.say(ctx._msg("quiz_subjects", subjects=", ".join(list_subjects(QUIZ_DIR))))
        return
    subject = None
    for name in list_subjects(QUIZ_DIR):
        if name in query:
            subject = name
            break
    if subject is None:
        reply = ctx.ask(ctx._msg("quiz_which_subject")).strip().lower()
        if not reply:
            return
        subject = reply
    bank = load_bank(subject, QUIZ_DIR)
    if not bank:
        ctx.say(
            ctx._msg(
                "quiz_no_bank",
                subject=subject,
                subjects=", ".join(list_subjects(QUIZ_DIR)),
            )
        )
        return
    session = QuizSession(subject, bank)
    ctx._quiz = session
    while not session.finished:
        question = session.current()
        reply = ctx.ask(
            format_question(question, session.index + 1, session.total, _lang_of(ctx))
        )
        reply = (reply or "").strip().lower()
        if reply in ("stop", "quit", "ruk", "band", "exit", "bas"):
            ctx.say(ctx._msg("quiz_stopped", score=session.score))
            return
        correct, answer_text = session.answer(reply)
        if correct:
            ctx.say(ctx._msg("quiz_correct"))
        else:
            ctx.say(ctx._msg("quiz_wrong", answer=answer_text))
    ctx.say(ctx._msg("quiz_done", score=session.score))


# ------------------------------------------------------------- OCR


def _extract_image_path(query: str) -> str | None:
    """A file path mentioned in the query, when it exists."""
    match = re.search(r"([~\w\-/\\.]+\.(?:jpg|jpeg|png|bmp|webp))", query)
    if not match:
        return None
    path = os.path.expanduser(match.group(1))
    return path if os.path.isfile(path) else None


def _photo_search_folders() -> list[str]:
    home = os.path.expanduser("~")
    return [
        "/sdcard/DCIM/Camera",
        os.path.join(home, "storage", "dcim", "Camera"),
        os.path.join(home, "Pictures"),
        os.path.join(home, "Downloads"),
        os.path.join(BASE_DIR, "screenshots"),
    ]


@command(["read this photo", "is photo me kya", "photo me kya likha", "ocr", "photo padho", "read the photo"], "Read the text in a photo (Tesseract)")
def ocr_photo(ctx, query):
    if not tesseract_available():
        ctx.say(ctx._msg("ocr_no_tesseract"))
        return
    path = _extract_image_path(query)
    if path is None:
        # A file name in the query ("ocr note.jpg")?
        name = query
        for word in ("read this photo", "is photo me kya", "photo me kya likha", "photo padho", "read the photo", "ocr", "photo", "me", "kya", "likha", "hai", "padho", "read", "this"):
            name = name.replace(word, " ")
        name = " ".join(name.split()).strip()
        if name:
            path = find_image_file(name, [BASE_DIR] + _photo_search_folders())
    if path is None:
        path = latest_photo(_photo_search_folders())
    if path is None:
        ctx.say(ctx._msg("ocr_no_photo"))
        return
    result = ocr_image(path)
    if result is None:
        ctx.say(ctx._msg("ocr_failed"))
        return
    text = result.strip()
    if not text:
        ctx.say(ctx._msg("ocr_empty"))
        return
    ctx._last_ocr_text = text
    ctx.say(ctx._msg("ocr_result", text=text))


def ocr_translate(ctx, query):
    """Translate the last OCR text (MyMemory, no key).

    Called from translate() — "translate it" / "translate karo" hit
    the translate handler first, so this is a plain function, not a
    @command. "translate karo" is the phone wording from the task.
    """
    text = getattr(ctx, "_last_ocr_text", None)
    if not text:
        ctx.say(ctx._msg("ocr_translate_no_text"))
        return
    has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in text)
    src, dst = ("hi", "en") if has_devanagari else ("en", "hi")
    try:
        with urllib.request.urlopen(
            "https://api.mymemory.translated.net/get?q="
            f"{quote_plus(text[:500])}&langpair={src}|{dst}",
            timeout=10,
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = parse_mymemory_response(data)
    except Exception:
        ctx.say(ctx._msg("translate_fail"))
        return
    if not translated:
        ctx.say(ctx._msg("translate_fail"))
        return
    ctx.say(ctx._msg("ocr_translated", text=translated))


# ------------------------------------------------------------- snooze


def _snooze(ctx, query):
    """Snooze the reminder/alarm that just fired (v3.4.0)."""
    last = getattr(ctx, "_last_fired", None)
    if not last:
        ctx.say(ctx._msg("snooze_none"))
        return
    seconds = parse_timer(query) or 5 * 60
    label = format_duration(seconds, _lang_of(ctx))
    text = last.get("text") or "reminder"

    def _fire():
        ctx._last_fired = {"kind": "snooze", "text": text}
        toast(f"Reminder: {text}")
        vibrate(300)
        ctx.say(ctx._msg("snooze_fired", text=text))

    timer = threading.Timer(seconds, _fire)
    timer.daemon = True  # never block exiting the program
    timer.start()
    ctx.say(ctx._msg("snooze_set", label=label))


@command(["snooze"], "Snooze the last reminder/alarm (default 5 minutes)")
def snooze(ctx, query):
    _snooze(ctx, query)


# ------------------------------------------------------------- nudges


def _nudges_toggle(ctx, query):
    """Switch proactive nudges on/off (v3.4.0)."""
    if "off" in query or "stop" in query:
        ctx.nudges_enabled = False
        ctx.say(ctx._msg("nudges_off"))
    else:
        ctx.nudges_enabled = True
        ctx.say(ctx._msg("nudges_on"))


@command(["nudges on", "nudges off", "nudge on", "nudge off"], "Turn proactive nudges on/off")
def nudges_toggle(ctx, query):
    _nudges_toggle(ctx, query)


# ------------------------------------------------------------- Telegram


@command(["telegram"], "Start/stop Peter on Telegram")
def telegram_toggle(ctx, query):
    if "off" in query or "stop" in query:
        stopper = getattr(ctx, "stop_telegram", None)
        if callable(stopper):
            stopper()
        else:
            ctx.say(ctx._msg("telegram_stopped"))
        return
    starter = getattr(ctx, "start_telegram", None)
    if callable(starter):
        starter()
    else:
        ctx.say(ctx._msg("telegram_no_token"))


# ------------------------------------------------------------- YouTube stats


@command(["subscriber", "channel stats"], "YouTube channel stats (needs a YouTube API key)")
def youtube_stats(ctx, query):
    key = load_youtube_key()
    if not key:
        ctx.say(ctx._msg("youtube_no_key"))
        return
    stats = fetch_channel_stats(YOUTUBE_CHANNEL_ID, key)
    if stats is None:
        ctx.say(ctx._msg("youtube_fail"))
        return
    subs = stats.get("subscribers")
    views = stats.get("views")
    videos = stats.get("videos")
    fmt = lambda value: f"{value:,}" if isinstance(value, int) else "unknown"
    title = stats.get("title") or "alex-plays"
    if subs is None:
        ctx.say(
            ctx._msg(
                "youtube_stats_hidden",
                title=title,
                views=fmt(views),
                videos=fmt(videos),
            )
        )
        return
    ctx.say(
        ctx._msg(
            "youtube_stats",
            title=title,
            subscribers=fmt(subs),
            views=fmt(views),
            videos=fmt(videos),
        )
    )


# ------------------------------------------------------------- Gmail


@command(["unread", "kitne email", "mere email", "email aaye", "email dikhao", "inbox"], "Unread Gmail count (needs app-password setup)")
def gmail_unread(ctx, query):
    creds = load_gmail_creds()
    if creds is None:
        ctx.say(ctx._msg("gmail_no_creds"))
        return
    client = GmailClient(creds["email"], creds["app_password"])
    try:
        count = client.unread_count()
        if count is None:
            ctx.say(ctx._msg("gmail_fail"))
            return
        if count == 0:
            ctx.say(ctx._msg("gmail_none"))
            return
        if "dikhao" in query or "show" in query or "latest" in query:
            latest = client.latest_unread(3) or []
            items = "; ".join(
                f"{m.get('from')} — {m.get('subject')}" for m in latest
            )
            ctx.say(ctx._msg("gmail_latest", count=count, items=items or "none"))
        else:
            ctx.say(ctx._msg("gmail_unread", count=count))
    finally:
        client.close()


# ------------------------------------------------------------- battery saver


def _battery_saver_command(ctx, query):
    """Battery saver on/off/status (v3.4.0). Called from battery()."""
    setter = getattr(ctx, "set_battery_saver", None)
    if "off" in query:
        if callable(setter):
            setter(False)
        else:
            ctx.battery_saver = False
        ctx.say(ctx._msg("battery_saver_off"))
    elif "on" in query:
        if callable(setter):
            setter(True)
        else:
            ctx.battery_saver = True
        ctx.say(ctx._msg("battery_saver_on"))
    else:
        state = getattr(ctx, "battery_saver", False)
        ctx.say(ctx._msg("battery_saver_status", state="on" if state else "off"))


# ------------------------------------------------------------- recurring alarms


def _alarm_add_daily(ctx, query):
    """Create a daily recurring alarm (v3.4.0)."""
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx._msg("alarm_how"))
        return
    hour, minute = parsed
    label = query
    for word in ("roz", "every day", "daily", "har roz", "pratidin", "alarm", "set", "baje", "subah", "sham"):
        label = label.replace(word, " ")
    label = " ".join(label.split())
    entry = add_daily_alarm(ALARMS_PATH, hour, minute, label)
    if entry is None:
        ctx.say(ctx._msg("alarm_how"))
        return
    ctx.say(ctx._msg("alarm_daily_set", time=entry["time"]))


def _alarm_list(ctx, query):
    """List daily recurring alarms (v3.4.0)."""
    alarms = list_alarms(ALARMS_PATH)
    if not alarms:
        ctx.say(ctx._msg("alarm_daily_empty"))
        return
    items = ", ".join(
        f"{a.get('time')}" + (f" ({a.get('label')})" if a.get("label") else "")
        for a in alarms
    )
    ctx.say(ctx._msg("alarm_daily_list", items=items))


def _alarm_cancel(ctx, query):
    """Cancel a daily recurring alarm by time (v3.4.0)."""
    parsed = parse_alarm_time(query)
    if not parsed:
        ctx.say(ctx._msg("alarm_how"))
        return
    hour, minute = parsed
    time_label = f"{hour:02d}:{minute:02d}"
    if cancel_alarm(ALARMS_PATH, hour, minute):
        ctx.say(ctx._msg("alarm_daily_cancelled", time=time_label))
    else:
        ctx.say(ctx._msg("alarm_daily_none", time=time_label))

# ------------------------------------------------------------- exit

@command(["stop", "bye", "good night", "goodnight", "exit", "quit"], "Exit Peter")
def stop(ctx, query):
    # v3.4.0: "nudges band karo" (translated to "nudges stop") only
    # switches the nudges off — it must not exit Peter.
    if "nudge" in query:
        return _nudges_toggle(ctx, query)
    ctx.say(msg("goodbye", _lang_of(ctx), name=USER_NAME))
    raise StopAssistant()


# ============================================================ v3.8.0 (Worker E)
# Extra small skills — the same 25 as laptop peter/extras.py, ported to
# this standalone file (the phone cannot import peter/). Pure helpers
# are duplicated here on purpose, like the rest of this file; tests in
# tests/test_v38d.py cover both sides.
#
# Registration mirrors the laptop side: priority handlers (stopwatch,
# time-in-city, and the free-text ones whose argument can contain an
# earlier keyword) are inserted at the FRONT of COMMANDS, the rest are
# appended. No existing handler is edited.
# ============================================================

import calendar as _calendar
import string as _string

#: Handlers in definition order (priority first, then normal).
EXTRA_COMMANDS: list[dict] = []

#: Handlers that must win over earlier-registered skills.
_PRIORITY_COMMANDS: list[dict] = []


def extra_command(keywords, description=""):
    """Register a handler (appended to the registry, after the core skills)."""
    def decorator(fn):
        EXTRA_COMMANDS.append(
            {"keywords": tuple(keywords), "description": description, "handler": fn}
        )
        return fn
    return decorator


def extra_command_first(keywords, description=""):
    """Register a handler that must win over earlier-registered skills."""
    def decorator(fn):
        _PRIORITY_COMMANDS.append(
            {"keywords": tuple(keywords), "description": description, "handler": fn}
        )
        return fn
    return decorator


def find_extras_handler(query: str):
    """First extras handler whose trigger words appear in ``query``."""
    for entry in _PRIORITY_COMMANDS + EXTRA_COMMANDS:
        if any(word in query for word in entry["keywords"]):
            return entry["handler"]
    return None


_NUMBER_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def _numbers(query: str) -> list[float]:
    """All numbers in ``query`` (commas stripped, in order)."""
    out = []
    for match in _NUMBER_RE.finditer(query or ""):
        try:
            out.append(float(match.group(0).replace(",", "")))
        except ValueError:
            continue
    return out


def _first_int(query: str) -> int | None:
    for value in _numbers(query):
        if value == int(value):
            return int(value)
    return None


def _fmt(value: float) -> str:
    """2 decimals, trailing zeros stripped: 86.0 -> "86", 1234.5 -> "1,234.5"."""
    text = f"{value:,.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _strip_triggers(query: str, *triggers: str) -> str:
    """Remove trigger phrases (whole words only — stripping "in" must
    not turn "india" into "dia")."""
    text = query or ""
    for trigger in triggers:
        text = re.sub(r"\b" + re.escape(trigger) + r"\b", " ", text, count=1)
    return " ".join(text.split())


_DEFINITION_PREFIXES = (
    "what is ", "what are ", "what does ", "who is ", "who are ",
    "define ", "meaning of ",
)


def _is_definition_question(query: str) -> bool:
    """True for "what is a palindrome" — a Wikipedia question, not a check."""
    low = (query or "").lower()
    return low.startswith(_DEFINITION_PREFIXES)


def _say_password(ctx, text: str) -> None:
    """Speak a generated password without logging or storing it.

    ``say_private`` (no log line, no session context) is the delivery
    path in voice/text mode; in Telegram mode ``say`` is replaced by a
    collector that never logs, so it stays the path there. Test fakes
    have neither and fall back to plain ``say``.
    """
    if getattr(ctx, "_telegram_mode", False):
        ctx.say(text)
        return
    say_private = getattr(ctx, "say_private", None)
    if callable(say_private):
        say_private(text)
        return
    ctx.say(text)


# ------------------------------------------------------------- 1. password

_PASSWORD_SYMBOLS = "!@#$%^&*"


def generate_password(length: int = 12, symbols: bool = True,
                      rng=None) -> str:
    """A random password: at least one lower, upper and digit (plus one
    symbol when ``symbols``). Length is clamped to 8..32. ``rng`` is an
    injectable random source (``secrets.SystemRandom`` by default)."""
    rng = rng if rng is not None else secrets.SystemRandom()
    length = max(8, min(32, int(length)))
    lowers = _string.ascii_lowercase
    uppers = _string.ascii_uppercase
    digits = _string.digits
    pool = lowers + uppers + digits + (_PASSWORD_SYMBOLS if symbols else "")
    chars = [rng.choice(lowers), rng.choice(uppers), rng.choice(digits)]
    if symbols:
        chars.append(rng.choice(_PASSWORD_SYMBOLS))
    chars.extend(rng.choice(pool) for _ in range(length - len(chars)))
    rng.shuffle(chars)
    return "".join(chars)


@extra_command(
    ["generate password", "password generator", "new password",
     "create password", "make a password", "password banao"],
    "Generate a random password (shown once, never stored or logged)",
)
def password_generator(ctx, query):
    length = _first_int(query) or 12
    symbols = "without symbols" not in query and "no symbols" not in query \
        and "simple" not in query
    password = generate_password(length, symbols=symbols)
    ctx.say(ctx._msg("password_generated", length=len(password)))
    _say_password(ctx, password)


# ------------------------------------------------------------- 2-6. chance

def flip_coin(rng=None) -> str:
    """``"heads"`` or ``"tails"``."""
    return (rng or random).choice(["heads", "tails"])


@extra_command(
    ["coin flip", "flip a coin", "toss a coin", "heads or tails",
     "sikka", "coin toss"],
    "Flip a coin",
)
def coin_flip(ctx, query):
    result = flip_coin()
    ctx.say(ctx._msg("coin_heads" if result == "heads" else "coin_tails"))


def roll_dice(count: int = 1, sides: int = 6, rng=None) -> list[int]:
    """``count`` dice rolls (1..``sides`` each)."""
    source = rng or random
    return [source.randint(1, sides) for _ in range(max(1, count))]


@extra_command(
    ["dice", "roll a dice", "roll dice", "dice roll", "pasa"],
    "Roll one or more dice",
)
def dice_roll(ctx, query):
    count = _first_int(query) or 1
    count = max(1, min(5, count))  # 1-5 dice: a voice answer stays short
    values = roll_dice(count)
    if count == 1:
        ctx.say(ctx._msg("dice_result", value=values[0]))
    else:
        ctx.say(
            ctx._msg(
                "dice_result_many",
                values=", ".join(str(v) for v in values),
                total=sum(values),
            )
        )


def random_number(low: int, high: int, rng=None) -> int:
    """A random integer in [low, high] (ends swapped when reversed)."""
    if low > high:
        low, high = high, low
    return (rng or random).randint(low, high)


@extra_command(
    ["random number", "random digit", "pick a number",
     "random number between"],
    "A random number in a range (default 1 to 100)",
)
def random_number_cmd(ctx, query):
    values = _numbers(query)
    ints = [int(v) for v in values if v == int(v)]
    if len(ints) >= 2:
        low, high = ints[0], ints[1]
    elif len(ints) == 1:
        low, high = 1, ints[0]
    else:
        low, high = 1, 100
    if low == high:
        ctx.say(ctx._msg("random_number", low=low, high=high, value=low))
        return
    ctx.say(
        ctx._msg(
            "random_number",
            low=min(low, high),
            high=max(low, high),
            value=random_number(low, high),
        )
    )


def random_choice(options: list[str], rng=None) -> str | None:
    """One option picked at random, or None when the list is empty."""
    if not options:
        return None
    return (rng or random).choice(options)


@extra_command_first(
    ["pick between", "choose between", "pick one", "choose one"],
    "Pick one option at random from a list",
)
def random_choice_cmd(ctx, query):
    text = _strip_triggers(
        query, "pick between", "choose between", "pick one", "choose one"
    )
    parts = [
        part.strip()
        for part in re.split(r",|\s+or\s+|\s+and\s+", text)
        if part.strip()
    ]
    if len(parts) < 2:
        ctx.say(ctx._msg("random_choice_how"))
        return
    ctx.say(ctx._msg("random_choice", choice=random_choice(parts)))


#: True, short, general-knowledge facts (no network needed).
FACTS = [
    "Honey never spoils — archaeologists have tasted honey from ancient Egyptian tombs and found it still good.",
    "Octopuses have three hearts.",
    "Bananas are berries, but strawberries are not — at least not in the botanical sense.",
    "The Eiffel Tower grows about 15 centimetres taller in summer, as the iron expands in the heat.",
    "There are more possible ways to play a game of chess than there are atoms in the observable universe.",
    "The Moon drifts about 3.8 centimetres away from Earth every year.",
    "A day on Venus is longer than a year on Venus.",
    "Sharks existed before trees.",
    "Hot water can freeze faster than cold water — it is called the Mpemba effect.",
    "Wombat poop is cube-shaped.",
    "The heart of a blue whale is about the size of a small car.",
    "The first oranges from Southeast Asia were green, not orange.",
]


def random_fact(rng=None) -> str:
    """One fact from the local list."""
    return (rng or random).choice(FACTS)


@extra_command(
    ["random fact", "interesting fact", "fun fact", "tell me a fact",
     "ek fact"],
    "A random interesting fact (from a local list, no network)",
)
def random_fact_cmd(ctx, query):
    ctx.say(ctx._msg("random_fact", fact=random_fact()))


# ------------------------------------------------------------- 7. stopwatch

class Stopwatch:
    """A simple stopwatch. ``clock`` is injectable for tests."""

    def __init__(self, clock=None):
        self._clock = clock or time.monotonic
        self._start: float | None = None
        self._elapsed = 0.0

    @property
    def running(self) -> bool:
        return self._start is not None

    def start(self) -> bool:
        """Start. False when already running."""
        if self.running:
            return False
        self._start = self._clock()
        return True

    def stop(self) -> float | None:
        """Stop and return total elapsed seconds, or None when not running."""
        if not self.running:
            return None
        self._elapsed += self._clock() - self._start
        self._start = None
        return self._elapsed

    def reset(self) -> None:
        self._start = None
        self._elapsed = 0.0

    def elapsed(self) -> float:
        """Seconds elapsed so far (keeps counting while running)."""
        if self.running:
            return self._elapsed + (self._clock() - self._start)
        return self._elapsed


_EXTRA_STOPWATCH = Stopwatch()


@extra_command_first(
    ["stopwatch", "stop watch"],
    "Stopwatch: start / stop / reset",
)
def stopwatch_cmd(ctx, query):
    lang = _lang_of(ctx)
    if "reset" in query:
        _EXTRA_STOPWATCH.reset()
        ctx.say(ctx._msg("stopwatch_reset"))
        return
    if "start" in query:
        if _EXTRA_STOPWATCH.start():
            ctx.say(ctx._msg("stopwatch_started"))
        else:
            ctx.say(ctx._msg("stopwatch_already"))
        return
    if "stop" in query:
        elapsed = _EXTRA_STOPWATCH.stop()
        if elapsed is None:
            ctx.say(ctx._msg("stopwatch_not_running"))
        else:
            ctx.say(
                ctx._msg(
                    "stopwatch_stopped",
                    elapsed=format_duration(int(elapsed), lang),
                )
            )
        return
    if not _EXTRA_STOPWATCH.running and _EXTRA_STOPWATCH.elapsed() == 0:
        ctx.say(ctx._msg("stopwatch_how"))
        return
    ctx.say(
        ctx._msg(
            "stopwatch_status",
            elapsed=format_duration(int(_EXTRA_STOPWATCH.elapsed()), lang),
        )
    )


# ------------------------------------------------------------- 8. days until

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7,
    "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12,
    "dec": 12,
}

_DATE_RE = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", re.IGNORECASE
)
_ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_DMY_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2,4})")


def _find_dates(text: str, today: datetime.date) -> list[datetime.date]:
    """Every explicit date in ``text`` (ISO, d/m/y, or "10 december").

    Unlike :func:`parse_date` this finds ALL dates, so "days between
    1 jan and 1 feb" yields two. Year-less dates roll to the next
    occurrence, same as parse_date.
    """
    low = (text or "").lower()
    found: list[datetime.date] = []
    for match in _ISO_RE.finditer(low):
        try:
            found.append(
                datetime.date(
                    int(match.group(1)), int(match.group(2)), int(match.group(3))
                )
            )
        except ValueError:
            continue
    for match in _DMY_RE.finditer(low):
        day, month, year = (
            int(match.group(1)), int(match.group(2)), int(match.group(3)),
        )
        if year < 100:
            year += 2000
        try:
            found.append(datetime.date(year, month, day))
        except ValueError:
            continue
    for match in _DATE_RE.finditer(low):
        day = int(match.group(1))
        month = _MONTHS.get(match.group(2).lower())
        if not month:
            continue
        year = int(match.group(3)) if match.group(3) else today.year
        try:
            parsed = datetime.date(year, month, day)
        except ValueError:
            continue
        if not match.group(3) and parsed < today:
            try:
                parsed = datetime.date(year + 1, month, day)
            except ValueError:
                continue
        found.append(parsed)
    return found


def _fmt_date(day: datetime.date) -> str:
    """'25 December 2026' — English month names in every language (the
    date is data, the framing sentence is translated)."""
    return day.strftime("%d %B %Y")


@extra_command(
    ["days until", "how many days until", "days left until", "din baaki",
     "days between", "days to"],
    "Days until a date, or days between two dates",
)
def days_until_cmd(ctx, query):
    today = datetime.date.today()
    if "between" in query:
        dates = _find_dates(query, today)
        if len(dates) < 2:
            ctx.say(ctx._msg("days_until_how"))
            return
        first, second = dates[0], dates[1]
        ctx.say(
            ctx._msg(
                "days_between",
                days=abs((second - first).days),
                date1=_fmt_date(first),
                date2=_fmt_date(second),
            )
        )
        return
    target = parse_date(query, today=today)
    if target is None:
        ctx.say(ctx._msg("days_until_how"))
        return
    delta = days_until(target, today)
    if delta == 0:
        ctx.say(ctx._msg("days_until_today"))
    elif delta > 0:
        ctx.say(
            ctx._msg("days_until_future", days=delta, date=_fmt_date(target))
        )
    else:
        ctx.say(
            ctx._msg("days_until_past", days=-delta, date=_fmt_date(target))
        )


# ------------------------------------------------------------- 9. time in city

#: City name -> IANA time zone. zoneinfo handles DST, so the answer is
#: right year-round; a city not listed here gets an honest "don't know".
CITY_TIMEZONES = {
    "new delhi": "Asia/Kolkata", "delhi": "Asia/Kolkata",
    "mumbai": "Asia/Kolkata", "kolkata": "Asia/Kolkata",
    "chennai": "Asia/Kolkata", "bengaluru": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata", "hyderabad": "Asia/Kolkata",
    "example town": "Asia/Kolkata", "patna": "Asia/Kolkata",
    "india": "Asia/Kolkata",
    "kathmandu": "Asia/Kathmandu", "dhaka": "Asia/Dhaka",
    "colombo": "Asia/Colombo", "karachi": "Asia/Karachi",
    "dubai": "Asia/Dubai", "doha": "Asia/Qatar", "riyadh": "Asia/Riyadh",
    "singapore": "Asia/Singapore", "kuala lumpur": "Asia/Kuala_Lumpur",
    "bangkok": "Asia/Bangkok", "jakarta": "Asia/Jakarta",
    "hong kong": "Asia/Hong_Kong", "shanghai": "Asia/Shanghai",
    "beijing": "Asia/Shanghai", "tokyo": "Asia/Tokyo",
    "seoul": "Asia/Seoul",
    "sydney": "Australia/Sydney", "melbourne": "Australia/Melbourne",
    "auckland": "Pacific/Auckland",
    "london": "Europe/London", "paris": "Europe/Paris",
    "berlin": "Europe/Berlin", "madrid": "Europe/Madrid",
    "rome": "Europe/Rome", "moscow": "Europe/Moscow",
    "istanbul": "Europe/Istanbul", "cairo": "Africa/Cairo",
    "lagos": "Africa/Lagos", "johannesburg": "Africa/Johannesburg",
    "new york": "America/New_York", "chicago": "America/Chicago",
    "los angeles": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles",
    "toronto": "America/Toronto", "vancouver": "America/Vancouver",
    "mexico city": "America/Mexico_City",
    "sao paulo": "America/Sao_Paulo",
    "buenos aires": "America/Argentina/Buenos_Aires",
    "honolulu": "Pacific/Honolulu", "hawaii": "Pacific/Honolulu",
}


def find_city(query: str) -> str | None:
    """The longest city name from :data:`CITY_TIMEZONES` in ``query``."""
    low = (query or "").lower()
    for name in sorted(CITY_TIMEZONES, key=len, reverse=True):
        if name in low:
            return name
    return None


def time_in_city(city: str, now: datetime.datetime | None = None):
    """The moment in ``city`` at ``now`` (UTC-aware), or None for an
    unknown city. Raises ``ZoneInfoNotFoundError`` when this device has
    no time-zone data — the handler turns that into a plain apology."""
    from zoneinfo import ZoneInfo

    tz_name = CITY_TIMEZONES.get((city or "").lower())
    if tz_name is None:
        return None
    moment = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(
        ZoneInfo(tz_name)
    )
    return moment


def _format_city_time(ctx, moment: datetime.datetime) -> tuple[str, str]:
    """(time, date) in the reply language."""
    lang = _lang_of(ctx)
    if lang == "hi":
        return format_time_hindi(moment), format_date_hindi(moment)
    if lang == "bho":
        return format_time_bhojpuri(moment), format_date_bhojpuri(moment)
    return (
        moment.strftime("%I:%M %p"),
        moment.strftime("%A, %d %B %Y"),
    )


@extra_command_first(
    ["time in", "time at", "what time is it in"],
    "The time in another city (real time-zone math)",
)
def time_in_city_cmd(ctx, query):
    city = find_city(query)
    if city is None:
        city = _strip_triggers(
            query, "time in", "time at", "what time is it in", "what time is in"
        ).strip()
        ctx.say(ctx._msg("time_city_unknown", city=city or "?"))
        return
    try:
        moment = time_in_city(city)
    except Exception:
        # ZoneInfoNotFoundError (or a broken tz database): no data on
        # this device — say so plainly instead of guessing an offset.
        ctx.say(ctx._msg("time_zone_unavailable"))
        return
    if moment is None:  # pragma: no cover - find_city already checked
        ctx.say(ctx._msg("time_city_unknown", city=city))
        return
    time_str, date_str = _format_city_time(ctx, moment)
    ctx.say(
        ctx._msg(
            "time_in_city",
            city=city.title(),
            time=time_str,
            date=date_str,
        )
    )


# ------------------------------------------------------------- 10. BMI

def bmi(weight_kg: float, height_m: float) -> float | None:
    """Body-mass index, or None for a non-positive height."""
    if height_m <= 0 or weight_kg <= 0:
        return None
    return weight_kg / (height_m * height_m)


def bmi_category(value: float) -> str:
    """``underweight`` / ``normal`` / ``overweight`` / ``obese``."""
    if value < 18.5:
        return "underweight"
    if value < 25:
        return "normal"
    if value < 30:
        return "overweight"
    return "obese"


def _parse_bmi(query: str) -> tuple[float, float] | None:
    """(weight_kg, height_m) from a BMI query, or None.

    Accepts ``70 kg 175 cm`` / ``70 175`` / ``70 kg 5 feet 6 inches`` /
    ``70 kg 5.8 feet`` / ``150 lb 70 inches``. Height in plain numbers
    is centimetres when > 3, metres otherwise.
    """
    values = _numbers(query)
    if not values:
        return None
    weight = values[0]
    if "lb" in query or "pound" in query:
        weight = weight * 0.45359237
    if "feet" in query or "foot" in query or re.search(r"\bft\b", query):
        if len(values) >= 3:
            height_m = values[1] * 0.3048 + values[2] * 0.0254
        elif len(values) >= 2:
            height_m = values[1] * 0.3048
        else:
            return None
        return weight, height_m
    if "inch" in query:
        if len(values) < 2:
            return None
        return weight, values[1] * 0.0254
    if len(values) < 2:
        return None
    height = values[1]
    height_m = height / 100.0 if height > 3 else height
    return weight, height_m


@extra_command(
    ["bmi", "body mass index"],
    "Body-mass index from weight and height",
)
def bmi_cmd(ctx, query):
    parsed = _parse_bmi(query)
    if parsed is None:
        ctx.say(ctx._msg("bmi_how"))
        return
    weight, height_m = parsed
    value = bmi(weight, height_m)
    if value is None:
        ctx.say(ctx._msg("bmi_how"))
        return
    ctx.say(
        ctx._msg(
            "bmi_result",
            bmi=f"{value:.1f}",
            category=ctx._msg("bmi_" + bmi_category(value)),
        )
    )


# ------------------------------------------------------------- 11. palindrome

def is_palindrome(text: str) -> bool:
    """True when ``text`` reads the same backwards (letters/digits only,
    case-insensitive). A one-letter word counts; empty does not."""
    cleaned = re.sub(r"[^a-z0-9]", "", (text or "").lower())
    return bool(cleaned) and cleaned == cleaned[::-1]


@extra_command_first(["palindrome"], "Check whether a word reads the same backwards")
def palindrome_cmd(ctx, query):
    # "what is a palindrome" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return wiki(ctx, query)
    word = _strip_triggers(query, "palindrome", "check", "is", "kya", "hai")
    if not word:
        ctx.say(ctx._msg("palindrome_how"))
        return
    word = word.split()[0]
    if is_palindrome(word):
        ctx.say(ctx._msg("palindrome_yes", word=word))
    else:
        ctx.say(ctx._msg("palindrome_no", word=word))


# ------------------------------------------------------------- 12. word count

def count_words(text: str) -> tuple[int, int]:
    """(words, characters) in ``text``."""
    text = text or ""
    return len(text.split()), len(text)


@extra_command_first(
    ["word count", "count words", "how many words", "kitne shabd"],
    "Count the words (and characters) in a phrase",
)
def word_count_cmd(ctx, query):
    # "what is word count" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return wiki(ctx, query)
    text = _strip_triggers(
        query, "word count", "count words", "how many words",
        "kitne shabd", "in", "of", "the",
    ).strip()
    text = _strip_triggers(text, "in", "of").strip()
    if not text:
        ctx.say(ctx._msg("word_count_how"))
        return
    words, chars = count_words(text)
    if words == 1:
        ctx.say(ctx._msg("word_count_one", text=text, chars=chars))
    else:
        ctx.say(ctx._msg("word_count_result", text=text, words=words, chars=chars))


# ------------------------------------------------------------- 13-14. even/odd, prime

def is_even(number: int) -> bool:
    return number % 2 == 0


#: Largest number the prime check will attempt (trial division up to
#: sqrt(n) — 10**12 needs ~10**6 divisions, fast; larger is refused
#: rather than hanging the assistant on a voice command).
_MAX_PRIME = 10**12


def is_prime(number: int) -> bool:
    """Deterministic trial division. False for n < 2."""
    if number < 2:
        return False
    if number % 2 == 0:
        return number == 2
    limit = math.isqrt(number)
    divisor = 3
    while divisor <= limit:
        if number % divisor == 0:
            return False
        divisor += 2
    return True


@extra_command(
    ["even or odd", "even number", "odd number", "is it even",
     "is it odd", "even hai", "odd hai", "sam hai", "visham"],
    "Check whether a number is even or odd",
)
def even_odd_cmd(ctx, query):
    number = _first_int(query)
    if number is None:
        ctx.say(ctx._msg("even_odd_how"))
        return
    ctx.say(ctx._msg("even_result" if is_even(number) else "odd_result",
                     number=number))


@extra_command(
    ["prime number", "prime check", "check prime", "is it prime",
     "prime hai", "a prime number"],
    "Check whether a number is prime",
)
def prime_cmd(ctx, query):
    number = _first_int(query)
    if number is None:
        ctx.say(ctx._msg("prime_how"))
        return
    if abs(number) > _MAX_PRIME:
        ctx.say(ctx._msg("prime_too_big"))
        return
    ctx.say(
        ctx._msg("prime_yes" if is_prime(number) else "prime_no", number=number)
    )


# ------------------------------------------------------------- 15-16. interest, EMI

def simple_interest(principal: float, rate_pct: float,
                    years: float) -> tuple[float, float]:
    """(interest, total amount) at simple interest."""
    interest = principal * rate_pct * years / 100.0
    return interest, principal + interest


def compound_interest(principal: float, rate_pct: float,
                      years: float) -> tuple[float, float]:
    """(interest, total amount), compounded yearly."""
    total = principal * (1 + rate_pct / 100.0) ** years
    return total - principal, total


def _years_from_query(query: str, values: list[float]) -> float | None:
    """Tenure in years from the numbers: the last number is the tenure;
    "months" (or "mahine") divides it by 12."""
    if not values:
        return None
    tenure = values[-1]
    if "month" in query or "mahine" in query:
        tenure = tenure / 12.0
    return tenure


@extra_command(
    ["simple interest", "compound interest", "byaaj"],
    "Simple or compound interest on a principal",
)
def interest_cmd(ctx, query):
    values = _numbers(query)
    if len(values) < 3:
        ctx.say(ctx._msg("interest_how"))
        return
    principal, rate = values[0], values[1]
    years = _years_from_query(query, values)
    if years is None or principal <= 0 or rate < 0 or years <= 0:
        ctx.say(ctx._msg("interest_how"))
        return
    if "compound" in query:
        interest, total = compound_interest(principal, rate, years)
        ctx.say(
            ctx._msg(
                "compound_result",
                interest=_fmt(interest),
                total=_fmt(total),
            )
        )
    else:
        interest, total = simple_interest(principal, rate, years)
        ctx.say(
            ctx._msg(
                "interest_result",
                interest=_fmt(interest),
                total=_fmt(total),
            )
        )


def emi(principal: float, annual_rate_pct: float,
        months: int) -> tuple[float, float, float]:
    """(monthly EMI, total interest, total payment).

    Zero interest is a plain split (P/n); a zero/negative tenure is
    refused by the caller.
    """
    if months <= 0:
        raise ValueError("tenure must be positive")
    monthly = annual_rate_pct / 12.0 / 100.0
    if monthly == 0:
        payment = principal / months
        return payment, 0.0, principal
    factor = (1 + monthly) ** months
    payment = principal * monthly * factor / (factor - 1)
    total = payment * months
    return payment, total - principal, total


@extra_command(
    ["emi calculator", "loan emi", "calculate emi", "emi kitni", "emi "],
    "Monthly EMI for a loan (principal, annual rate, tenure)",
)
def emi_cmd(ctx, query):
    values = _numbers(query)
    if len(values) < 3:
        ctx.say(ctx._msg("emi_how"))
        return
    principal, rate = values[0], values[1]
    tenure = values[2]
    months = int(tenure) if ("month" in query or "mahine" in query) \
        else int(tenure * 12)
    if principal <= 0 or rate < 0 or months <= 0:
        ctx.say(ctx._msg("emi_how"))
        return
    payment, interest, total = emi(principal, rate, months)
    ctx.say(
        ctx._msg(
            "emi_result",
            emi=_fmt(payment),
            interest=_fmt(interest),
            total=_fmt(total),
        )
    )


# ------------------------------------------------------------- 17. percentage

_PERCENT_OF_RE = re.compile(
    r"([\d.]+)\s*(?:%|percent)\s+of\s+([\d.]+)")
_WHAT_PERCENT_RE = re.compile(
    r"(?:([\d.]+)\s+is\s+what\s*(?:%|percent)"
    r"|what\s*(?:%|percent)\s+(?:is\s+)?([\d.]+))"
    r"\s+of\s+([\d.]+)")
_PERCENT_CHANGE_RE = re.compile(
    r"(increase|decrease|change).*?([\d.]+)\s+to\s+([\d.]+)")


def percent_of(pct: float, value: float) -> float:
    return pct * value / 100.0


def what_percent(part: float, whole: float) -> float | None:
    """What percent ``part`` is of ``whole`` (None when whole is 0)."""
    if whole == 0:
        return None
    return part * 100.0 / whole


def percent_change(old: float, new: float) -> float | None:
    """Percent change from ``old`` to ``new`` (None when old is 0)."""
    if old == 0:
        return None
    return (new - old) * 100.0 / old


@extra_command(
    ["percent of", "percentage of", "what percent", "percent increase",
     "percent decrease", "percent change", "percent kitna"],
    "Percentages: X% of Y, X is what % of Y, % increase/decrease",
)
def percentage_cmd(ctx, query):
    low = query.lower()
    change = _PERCENT_CHANGE_RE.search(low)
    if change and ("percent" in low or "%" in low):
        old, new = float(change.group(2)), float(change.group(3))
        pct = percent_change(old, new)
        if pct is None:
            ctx.say(ctx._msg("percentage_how"))
            return
        direction = ctx._msg(
            "percent_increase" if pct >= 0 else "percent_decrease"
        )
        ctx.say(
            ctx._msg(
                "percent_change",
                old=_fmt(old),
                new=_fmt(new),
                percent=_fmt(abs(pct)),
                direction=direction,
            )
        )
        return
    what = _WHAT_PERCENT_RE.search(low)
    if what:
        part = float(what.group(1) or what.group(2))
        whole = float(what.group(3))
        pct = what_percent(part, whole)
        if pct is None:
            ctx.say(ctx._msg("percentage_how"))
            return
        ctx.say(
            ctx._msg(
                "percent_is",
                part=_fmt(part),
                percent=_fmt(pct),
                whole=_fmt(whole),
            )
        )
        return
    match = _PERCENT_OF_RE.search(low)
    if match:
        pct, value = float(match.group(1)), float(match.group(2))
        ctx.say(
            ctx._msg(
                "percent_of",
                percent=_fmt(pct),
                value=_fmt(value),
                result=_fmt(percent_of(pct, value)),
            )
        )
        return
    values = _numbers(query)
    if len(values) >= 2:
        ctx.say(
            ctx._msg(
                "percent_of",
                percent=_fmt(values[0]),
                value=_fmt(values[1]),
                result=_fmt(percent_of(values[0], values[1])),
            )
        )
        return
    ctx.say(ctx._msg("percentage_how"))


# ------------------------------------------------------------- 18. age

def age_on(born: datetime.date, today: datetime.date) -> tuple[int, int, int]:
    """(years, months, days) from ``born`` to ``today`` (borrowing
    days/months the way a calendar does)."""
    years = today.year - born.year
    months = today.month - born.month
    days = today.day - born.day
    if days < 0:
        months -= 1
        prev_month_last = today.replace(day=1) - datetime.timedelta(days=1)
        days += prev_month_last.day
    if months < 0:
        years -= 1
        months += 12
    return years, months, days


@extra_command(
    ["how old", "my age", "age calculator", "meri umar", "meri age"],
    "Age from a birth date given in the question",
)
def age_cmd(ctx, query):
    today = datetime.date.today()
    born = parse_date(query, today=today)
    if born is None:
        ctx.say(ctx._msg("age_how"))
        return
    if born > today:
        ctx.say(ctx._msg("age_future"))
        return
    years, months, days = age_on(born, today)
    ctx.say(
        ctx._msg("age_result", years=years, months=months, days=days)
    )


# ------------------------------------------------------------- 19. temperature

_TEMP_RE = re.compile(
    r"(-?[\d.]+)\s*(celsius|fahrenheit|kelvin|c|f|k)\b"
    r"\s*(?:to|in|mein|me)\s*(celsius|fahrenheit|kelvin|c|f|k)\b")

_TEMP_NAMES = {
    "c": "celsius", "f": "fahrenheit", "k": "kelvin",
    "celsius": "celsius", "fahrenheit": "fahrenheit", "kelvin": "kelvin",
}


def convert_temperature(value: float, src: str, dst: str) -> float | None:
    """Celsius/Fahrenheit/Kelvin conversion (via convert_units)."""
    src = _TEMP_NAMES.get(src.lower(), src.lower())
    dst = _TEMP_NAMES.get(dst.lower(), dst.lower())
    return convert_units(value, src, dst)


@extra_command(
    ["celsius", "fahrenheit", "kelvin"],
    "Temperature conversion (Celsius, Fahrenheit, Kelvin)",
)
def temperature_cmd(ctx, query):
    match = _TEMP_RE.search(query.lower())
    if match is None:
        ctx.say(ctx._msg("temp_how"))
        return
    value = float(match.group(1))
    src, dst = match.group(2), match.group(3)
    result = convert_temperature(value, src, dst)
    if result is None:
        ctx.say(ctx._msg("temp_how"))
        return
    ctx.say(
        ctx._msg(
            "temp_result",
            value=_fmt(value),
            src=_TEMP_NAMES[src],
            result=_fmt(result),
            dst=_TEMP_NAMES[dst],
        )
    )


# ------------------------------------------------------------- 20. ASCII

#: Printable characters Peter can name aloud (space to ~).
_ASCII_MIN, _ASCII_MAX = 32, 126


def ascii_code(char: str) -> int | None:
    """ASCII code of a single character, or None for anything else."""
    if not char or len(char) != 1:
        return None
    return ord(char)


def char_from_code(code: int) -> str | None:
    """The printable character for ``code`` (32-126), else None."""
    if not _ASCII_MIN <= code <= _ASCII_MAX:
        return None
    return chr(code)


@extra_command_first(
    ["ascii", "character code", "char code"],
    "ASCII code of a character, or the character for a code",
)
def ascii_cmd(ctx, query):
    # "what is ascii" is a definition question for Wikipedia.
    if _is_definition_question(query):
        return wiki(ctx, query)
    low = query.lower()
    number = _first_int(low)
    text = _strip_triggers(
        low, "ascii", "character code", "char code", "character",
        "code", "of", "is", "ka", "kya", "hai",
    ).strip()
    # Drop the number itself from the remainder ("ascii 65" leaves
    # "65" behind — that is the code, not a character to look up).
    text = " ".join(re.sub(r"-?\d[\d,]*\.?\d*", " ", text).split())
    if number is not None and not text:
        char = char_from_code(number)
        if char is None:
            ctx.say(ctx._msg("ascii_range"))
            return
        ctx.say(ctx._msg("char_of", code=number, char=char))
        return
    if text:
        char = text.split()[0]
        code = ascii_code(char)
        if code is None:
            ctx.say(ctx._msg("ascii_how"))
            return
        ctx.say(ctx._msg("ascii_of", char=char, code=code))
        return
    ctx.say(ctx._msg("ascii_how"))


# ------------------------------------------------------------- 21. leap year

def is_leap_year(year: int) -> bool:
    """Gregorian leap-year rule: /400, or /4 but not /100."""
    return year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)


@extra_command(
    ["leap year", "leap saal"],
    "Check whether a year is a leap year",
)
def leap_year_cmd(ctx, query):
    year = _first_int(query)
    if year is None or not 1 <= year <= 9999:
        ctx.say(ctx._msg("leap_how"))
        return
    ctx.say(
        ctx._msg("leap_yes" if is_leap_year(year) else "leap_no", year=year)
    )


# ------------------------------------------------------------- 22. days in month

def days_in_month(year: int, month: int) -> int | None:
    """Days in ``month`` of ``year`` (February honours leap years)."""
    if not 1 <= month <= 12:
        return None
    return _calendar.monthrange(year, month)[1]


def _parse_month(query: str) -> int | None:
    """Month number from a name/abbreviation, or a bare 1-12."""
    low = (query or "").lower()
    for name, number in sorted(_MONTHS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{name}\b", low):
            return number
    return None


@extra_command(
    ["days in", "days in a month", "kitne din mahine", "how many days in"],
    "How many days in a month (February honours leap years)",
)
def days_in_month_cmd(ctx, query):
    month = _parse_month(query)
    values = _numbers(query)
    year = None
    for value in values:
        if value == int(value) and value >= 1000:
            year = int(value)
            break
    if month is None:
        # A bare month number: "how many days in month 2".
        for value in values:
            if value == int(value) and 1 <= value <= 12:
                month = int(value)
                break
    if month is None:
        ctx.say(ctx._msg("days_in_month_how"))
        return
    if year is None:
        year = datetime.date.today().year
    days = days_in_month(year, month)
    if days is None:  # pragma: no cover - _parse_month bounds it
        ctx.say(ctx._msg("days_in_month_how"))
        return
    ctx.say(
        ctx._msg(
            "days_in_month",
            month=_calendar.month_name[month],
            year=year,
            days=days,
        )
    )


# ------------------------------------------------------------- 23. square/cube/roots

def square(number: float) -> float:
    return number * number


def cube(number: float) -> float:
    return number * number * number


def sqrt(number: float) -> float | None:
    """Square root, or None for a negative number (no real root)."""
    if number < 0:
        return None
    return math.sqrt(number)


def cbrt(number: float) -> float:
    """Real cube root (negative inputs work: cbrt(-8) == -2)."""
    if number < 0:
        return -((-number) ** (1 / 3))
    return number ** (1 / 3)


@extra_command(
    ["square root", "square of", "cube of", "cube root", "sqrt"],
    "Square, cube, square root and cube root",
)
def power_cmd(ctx, query):
    low = query.lower()
    values = _numbers(low)
    if not values:
        ctx.say(ctx._msg("power_how"))
        return
    number = values[0]
    if "square root" in low or "sqrt" in low:
        result = sqrt(number)
        if result is None:
            ctx.say(ctx._msg("sqrt_negative"))
            return
        ctx.say(
            ctx._msg("sqrt_result", number=_fmt(number), result=_fmt(result))
        )
    elif "cube root" in low:
        ctx.say(
            ctx._msg(
                "cbrt_result",
                number=_fmt(number),
                result=_fmt(cbrt(number)),
            )
        )
    elif "cube" in low:
        ctx.say(
            ctx._msg(
                "cube_result",
                number=_fmt(number),
                result=_fmt(cube(number)),
            )
        )
    else:  # "square of ..."
        ctx.say(
            ctx._msg(
                "square_result",
                number=_fmt(number),
                result=_fmt(square(number)),
            )
        )


# ------------------------------------------------------------- 24. tip

def tip(bill: float, pct: float) -> tuple[float, float]:
    """(tip amount, total) for a bill and a tip percent."""
    amount = bill * pct / 100.0
    return amount, bill + amount


@extra_command(
    ["tip calculator", "calculate tip", "tip on", "tip kitna", "tip "],
    "Tip on a bill (e.g. tip 15 percent on 500)",
)
def tip_cmd(ctx, query):
    low = query.lower()
    pct_match = re.search(r"([\d.]+)\s*(?:%|percent)", low)
    values = _numbers(low)
    pct = float(pct_match.group(1)) if pct_match else None
    bill = None
    for value in values:
        if pct is not None and value == pct:
            continue
        bill = value
        break
    if pct is None:
        # No "percent" word: two numbers -> the smaller is the tip %.
        if len(values) >= 2:
            pct, bill = sorted(values[:2])
        else:
            ctx.say(ctx._msg("tip_how"))
            return
    if bill is None or bill <= 0 or pct < 0:
        ctx.say(ctx._msg("tip_how"))
        return
    amount, total = tip(bill, pct)
    ctx.say(
        ctx._msg("tip_result", tip=_fmt(amount), total=_fmt(total))
    )


# ------------------------------------------------------------- 25. weekday

@extra_command(
    ["what day", "which day", "day of the week", "kis din"],
    "What day of the week a date falls on",
)
def weekday_cmd(ctx, query):
    today = datetime.date.today()
    target = parse_date(query, today=today)
    if target is None:
        dates = _find_dates(query, today)
        target = dates[0] if dates else None
    if target is None:
        ctx.say(ctx._msg("weekday_how"))
        return
    moment = datetime.datetime(target.year, target.month, target.day)
    lang = _lang_of(ctx)
    if lang == "hi":
        day = format_date_hindi(moment).split(",")[0]
        date_str = format_date_hindi(moment)
    elif lang == "bho":
        day = format_date_bhojpuri(moment).split(",")[0]
        date_str = format_date_bhojpuri(moment)
    else:
        day = moment.strftime("%A")
        date_str = moment.strftime("%d %B %Y")
    ctx.say(ctx._msg("weekday_result", date=date_str, day=day))


# Register into the skill registry: priority entries first so they win
# over the earlier "stop" / "time" handlers; the rest are appended
# after the core skills. Idempotent: a second import must never
# duplicate handlers in the registry.
if all(e not in COMMANDS for e in _PRIORITY_COMMANDS):
    COMMANDS[0:0] = _PRIORITY_COMMANDS
if all(e not in COMMANDS for e in EXTRA_COMMANDS):
    COMMANDS.extend(EXTRA_COMMANDS)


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
        choices=["hi", "en", "bho"],
        default=None,
        help="Reply language: Hindi (default), English or Bhojpuri "
        "(Roman script, read by the Hindi voice). Without this, "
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
        "--llm",
        action="store_true",
        help="Use the on-device LLM brain (default on when a model is "
        "downloaded; see README for the one-time setup).",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Do not use the on-device LLM brain for this run.",
    )
    parser.add_argument(
        "--wake-word",
        action="store_true",
        help="Wait for 'Hey Peter' before listening (off by default; uses "
        "more battery — see README). Uses the real OpenWakeWord model "
        "when one is decoded on the phone, else the simple spotter.",
    )
    parser.add_argument(
        "--tts",
        choices=["auto", "piper"],
        default="auto",
        help="Voice engine: the phone default (auto) or the natural "
        "Hindi Piper voice (needs the one-time voice download, see "
        "README; falls back to the default voice when missing).",
    )
    parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Also start the read-only local web dashboard "
        "(127.0.0.1 only) and print its URL.",
    )
    parser.add_argument(
        "--telegram",
        action="store_true",
        help="Also start Peter on Telegram (needs its own bot token, "
        "see README — NOT the @alex_bot token).",
    )
    parser.add_argument(
        "--battery-saver",
        action="store_true",
        help="Battery saver: wake word off, nudges off, short replies.",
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
        tts=args.tts,
        dashboard=args.dashboard,
        telegram=args.telegram,
        battery_saver=args.battery_saver,
    )
    if args.no_llm:
        assistant.llm_enabled = False
    elif args.llm:
        assistant.llm_enabled = True
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Moved verbatim from android/peter_android.py (Phase 7.1).

Module-level constants/tables, extracted by AST source
segment. The shim android/peter_android.py re-exports
every moved name.
"""

from __future__ import annotations

import re



PIPER_VOICE_NAMES = {
    "hi": ("hi_IN-pratham-medium.onnx",),
    "en": ("en_US-lessac-medium.onnx", "en_GB-alan-medium.onnx"),
}


RECOGNITION_LANGUAGES = {
    "hi": ("hi-IN", "en-IN"),
    "en": ("en-IN", "hi-IN"),
}


_TIME_UNITS = {
    "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600,
    "minute": 60, "minutes": 60, "min": 60, "mins": 60,
    "second": 1, "seconds": 1, "sec": 1, "secs": 1,
}


_TIMER_RE = re.compile(r"(\d+)\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)")


_UNIT_RE = re.compile(r"([\d.]+)\s*([a-z]+)\s*(?:to|in)\s*([a-z]+)")


_CURRENCY_ALIASES = {
    "dollar": "usd", "dollars": "usd", "rupee": "inr", "rupees": "inr",
    "euro": "eur", "euros": "eur", "pound": "gbp", "pounds": "gbp",
    "yen": "jpy", "yuan": "cny", "dirham": "aed", "riyal": "sar",
}


_CURRENCY_RE = re.compile(
    r"([\d.]+)?\s*(dollars?|rupees?|euros?|pounds?|yen|yuan|dirham|riyal|[a-z]{3})"
    r"\s*(?:to|in)\s*(dollars?|rupees?|euros?|pounds?|yen|yuan|dirham|riyal|[a-z]{3})"
)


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


_REMEMBER_RE = re.compile(
    r"remember (?:that )?(.+?)\s+(?:is|are)\s+(.+)", re.IGNORECASE
)


_SCHEDULE_RE = re.compile(
    r"remind me every day at (\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s+to (.+)",
    re.IGNORECASE,
)


_QUESTION_WORDS = (
    "what", "who", "why", "how", "when", "where", "which",
    "is", "are", "can", "could", "does", "did", "will", "would", "should",
)


_PING_RE = re.compile(r"time[=<]([\d.]+)\s*ms")


LANG_CODES = {
    "hindi": "hi", "english": "en", "spanish": "es", "french": "fr",
    "german": "de", "tamil": "ta", "telugu": "te", "bengali": "bn",
    "marathi": "mr", "punjabi": "pa", "urdu": "ur", "arabic": "ar",
    "portuguese": "pt", "russian": "ru", "japanese": "ja", "korean": "ko",
    "chinese": "zh", "bhojpuri": "bho", "gujarati": "gu", "kannada": "kn",
    "malayalam": "ml", "odia": "or", "assamese": "as", "nepali": "ne",
}


_TRANSLATE_RE = re.compile(r"translate (.+?) to ([a-z]+)\s*$", re.IGNORECASE)


_ALARM_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)?", re.IGNORECASE)


PNR_RE = re.compile(r"\b(\d{10})\b")


TRAIN_NO_RE = re.compile(r"\b(\d{5})\b")


_SOS_NUMBER_RE = re.compile(r"(\+?\d[\d\s\-]{8,14}\d)")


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


ACTIVE_TIMERS: list[dict] = []


ACTIVE_ALARMS: list[dict] = []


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


APP_INTENTS = {
    "camera": ["am", "start", "-a", "android.media.action.STILL_IMAGE_CAMERA"],
    "settings": ["am", "start", "-a", "android.settings.SETTINGS"],
}

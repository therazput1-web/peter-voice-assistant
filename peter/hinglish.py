"""Real Hinglish / code-mixing understanding (Phase 2, A2.10).

Hindi and English are mixed freely in one sentence ("time batao",
"mera kharcha kitna hua", "weather kaisa hai Delhi ka") — Peter must
understand the *intent* of the mixed sentence, not just pure English
or pure Roman Hindi. The existing translators
(``peter.features.translate_hindi`` / ``translate_bhojpuri``) already
swap whole Roman-Hindi words for English ones; this module is the
layer on top of them that handles what word-swap alone misses:

- **Code-mixed verbs and verb phrases** — "batao", "sunao", "karo",
  "lagao", "dikhao", "bata" attach to an English noun ("time batao",
  "joke sunao", "alarm lagao") and name the intent together.
- **Mixed possessives and questions** — "mera naam kya hai",
  "aaj ka mausam kaisa hai", "mera kharcha kitna hua" — the question
  word and the topic word are in different languages.
- **Roman-Hindi number/time words** — "paanch minute", "saat baje",
  "do ghante" — digits the tool layer needs.
- **Language detection** — ``detect`` reports whether a query is
  English, Roman Hindi, Bhojpuri, or mixed, so replies and evals can
  say what was actually understood.

:func:`normalize` returns the English-enriched query the router and
the agent loop score. It is deterministic and purely lexical: no
model is involved, so it works offline and is testable without one.
The model-side Hinglish understanding (the 1.5B model answering
mixed prompts) is measured separately by the model evals (A2.10,
``scripts/run_model_eval.py``) — this module is the routing side.
"""

from __future__ import annotations

import re

#: Roman-Hindi / Bhojpuri words -> the English word Peter routes on.
#: Extends the ``HINDI_WORDS`` / ``BHOJPURI_WORDS`` tables in
#: ``peter.features`` with the words that appear in mixed sentences
#: (verbs, question words, time words) rather than pure-Hindi ones.
MIXED_WORDS = {
    # Verbs — the intent carrier in "X batao / sunao / karo".
    "batao": "tell", "bata": "tell", "bataiye": "tell",
    "sunao": "tell", "suna": "tell", "sunaoo": "tell",
    "karo": "do", "kar": "do", "karna": "do", "karke": "do",
    "lagao": "set", "lagana": "set", "laga": "set", "lagade": "set",
    "dikhao": "show", "dikha": "show", "dikhaao": "show",
    "khol": "open", "kholo": "open", "kholna": "open",
    "band": "stop", "band karo": "stop",
    "rakhna": "remember", "rakho": "remember", "yaad": "remember",
    "likh": "note", "likho": "note", "likh lo": "note",
    "bulao": "call", "bula": "call",
    "bhejo": "send", "bhej": "send",
    "mitao": "delete", "hatao": "delete", "delete karo": "delete",
    "badlo": "change", "badal": "change",
    # "aur" ("and") and "mein" ("in") are among the commonest Hindi
    # words in mixed queries ("aur batao", "Delhi mein mausam").
    # Without mappings the fuzzy corrector reads them as typos
    # ("aur" -> "are", "mein" -> "mean") and rewrites real words.
    "aur": "and", "mein": "in",
    # "ko" is the postposition "to" ("5 km ko miles me badlo" =
    # "convert 5 km to miles", cm13-cm18). The unit parser needs
    # the literal "to"; "me" stays untouched (it is also the
    # English pronoun, and the parser tolerates trailing words).
    "ko": "to",
    # Question words.
    "kya": "what", "kaisa": "how", "kaisi": "how", "kaise": "how",
    "kab": "when", "kahan": "where",
    # "kon" is the common Romanization of कौन alongside "kaun".
    # It must be a known word: without this mapping the fuzzy
    # corrector reads it as a typo of "kyon" ("why") and "tum kon
    # ho" ("who are you") stops routing (mp40).
    "kaun": "who", "kon": "who", "kis": "whose", "kitna": "how much",
    "kitne": "how many", "kitni": "how many",
    "kyun": "why", "kyon": "why",
    # Possessives / pronouns.
    "mera": "my", "meri": "my", "mere": "my", "meraa": "my",
    "hamara": "our", "hamari": "our", "tumhara": "your",
    "tumhari": "your", "tera": "your", "teri": "your",
    # Bhojpuri "your": "tuhar" is the common variant spelling of
    # "tohar" (already in BHOJPURI_WORDS in features.py). Without
    # a mapping the fuzzy corrector reads it as a typo of "that"
    # and "tuhar naam ka ba" ("what is your name") stops routing
    # (bh43).
    "tuhar": "your", "tohar": "your",
    "uska": "his", "uski": "her", "uske": "his",
    "mujhe": "me", "mujhko": "me", "mujhse": "from me",
    "tujhe": "you", "tumko": "you",
    "isko": "this", "usko": "that", "yeh": "this", "woh": "that",
    "wahi": "same", "wahi wala": "same",
    # Nouns that name the topic in a mixed sentence.
    "samay": "time", "waqt": "time", "baje": "o'clock",
    # "ghadi" (watch / clock) is a time word, not a train: without
    # this mapping the fuzzy corrector reads it as a typo of
    # "gaadi" (train) and "ghadi me kya time hai" routes to train
    # status. "bajal" is the Bhojpuri "time" (same failure: it
    # corrected to "change"). Both are known words once mapped, so
    # the corrector leaves them alone.
    "ghadi": "time", "bajal": "time",
    # "tareekh" (date) — regression (30 Nov 2026): unmapped, so
    # "aaj ki tareekh batao" normalized to "today ki tareekh tell",
    # matched no tool, and the suggestion misfired on the lone word
    # "tell" ("tell me about me") instead of giving the date.
    "tareekh": "date", "tarikh": "date",
    "mausam": "weather", "kharcha": "expense", "kharche": "expense",
    "kharch": "expense", "paise": "money", "rupay": "rupees",
    # "din" is deliberately NOT mapped: the date tool's keyword IS
    # "din" ("aaj ka din kya hai"), and the diary tool's phrase is
    # "din ka summary" — mapping it to "day" breaks both.
    "aaj": "today", "kal": "tomorrow",
    "subah": "morning", "shaam": "evening", "raat": "night",
    "naam": "name", "gaana": "song", "geet": "song",
    "kitaab": "book", "photo": "photo", "tasveer": "photo",
    "sawaal": "question", "jawab": "answer",
    "kaam": "work", "padhai": "study", "pariksha": "exam",
    "train": "train", "gaadi": "train",
    "ghar": "home", "sheher": "city", "gaon": "village",
    "dost": "friend", "parivaar": "family",
    "tabiyat": "health", "sehat": "health",
    "bhojan": "food", "khana": "food",
    "paani": "water", "bijli": "electricity",
    # "uchhala / uchhalo" (tossed / toss) is the Bhojpuri/Hindi
    # coin-flip verb: without this mapping "ek coin uchhala"
    # (bh40) has no coin trigger ("coin" alone is not one) and
    # falls through to the LLM. Mapped to "flip" so the query
    # becomes "1 coin flip", which the coin skill matches on
    # "coin flip" — and the AgentLoop's _is_coin_flip too (it
    # tries the normalised clause). "sikka" needs no mapping:
    # it is already a coin-skill trigger word.
    # "ausat" (average, Roman Hindi/Bhojpuri) maps to the English
    # word the deterministic average pattern matches on (see
    # deterministic._AVERAGE_AFTER_RE) — "10, 20 aur 30 ke ausat
    # kitna ba" is an average question, not a sum.
    "ausat": "average",
    "uchhala": "flip", "uchhalo": "flip", "uchhal": "flip",
    "uchhaalo": "flip", "uchhaala": "flip",
    # "salaam" / "pranam" are greetings (PETER 6.0 Phase 4, item
    # 5): without a mapping the fuzzy corrector reads "salaam" as
    # a typo of "alarm" — a greeting must never arm an alarm — and
    # "pranam" matches no tool at all. Both route to the hello
    # tool, like "kya haal hai" above.
    "salaam": "hello", "pranam": "hello",
    # Politeness / fillers that carry no intent.
    "please": "", "zara": "", "thoda": "", "bhai": "",
    "yaar": "", "na": "", "toh": "", "bhi": "",
    # "theek" ("okay/fine") and "chalo" ("let's go") are discourse
    # fillers in the same class: without mappings the fuzzy
    # corrector reads them as typos ("theek" -> "thank", "chalo"
    # -> "call") and rewrites real words.
    "theek": "", "chalo": "",
    # "hota / hoti / hote" ("is / happens", the copula, like "hai"
    # which HINDI_WORDS already drops): without this, "8 times 7
    # kitna hota hai" arrives as "8 times 7 how much hota" and the
    # arithmetic gate cannot strip the tail (cm01).
    "hota": "", "hoti": "", "hote": "",
}

#: Roman-Hindi number words -> digits (the tool layer needs digits).
NUMBER_WORDS = {
    "ek": "1", "do": "2", "teen": "3", "chaar": "4", "paanch": "5",
    "chhah": "6", "chhe": "6", "saat": "7", "aath": "8", "nau": "9",
    "das": "10", "gyaarah": "11", "baarah": "12", "pandrah": "15",
    "bees": "20", "tees": "30", "chaalees": "40", "pachaas": "50",
    "saath": "60", "sattar": "70", "assi": "80", "nabbe": "90",
    "sau": "100", "hazaar": "1000",
}

#: Devanagari words -> the English word Peter routes on (Phase 4, V3.6).
#: The on-device STT transcribes Hindi in Devanagari script
#: ("समय क्या है"), but the router, the skills and the translators
#: only know Roman Hindi ("samay kya hai"). Without this map every
#: Devanagari command fell through to the LLM — including
#: "समय क्या है", which the LLM answered with nonsense instead of
#: the time. The map mirrors MIXED_WORDS + NUMBER_WORDS word for
#: word (same English targets), plus the Devanagari forms of the
#: HINDI_WORDS / BHOJPURI_WORDS tables. A word with no mapping is
#: left as-is (names, places) — never guessed.
DEVANAGARI_WORDS = {
    # Verbs.
    "बताओ": "tell", "बता": "tell", "बताइए": "tell",
    "सुनाओ": "tell", "सुना": "tell",
    "करो": "do", "कर": "do", "करना": "do", "करके": "do",
    "लगाओ": "set", "लगाना": "set", "लगा": "set",
    "दिखाओ": "show", "दिखा": "show",
    "खोल": "open", "खोलो": "open", "खोलना": "open",
    "बंद": "stop", "रखना": "remember", "रखो": "remember",
    "याद": "remember", "लिख": "note", "लिखो": "note",
    "बुलाओ": "call", "बुला": "call",
    "भेजो": "send", "भेज": "send",
    "मिटाओ": "delete", "हटाओ": "delete",
    "बदलो": "change", "बदल": "change",
    # Question words.
    "क्या": "what", "कैसा": "how", "कैसी": "how", "कैसे": "how",
    "कब": "when", "कहाँ": "where", "कहवाँ": "where",
    "कौन": "who", "किस": "whose", "कितना": "how much",
    "कितने": "how many", "कितनी": "how many",
    "क्यों": "why",
    # Possessives / pronouns.
    "मेरा": "my", "मेरी": "my", "मेरे": "my",
    "हमारा": "our", "हमारी": "our", "तुम्हारा": "your",
    "तुम्हारी": "your", "तेरा": "your", "तेरी": "your",
    "उसका": "his", "उसकी": "her", "उसके": "his",
    "मुझे": "me", "मुझको": "me", "मुझसे": "from me",
    "तुझे": "you", "तुमको": "you",
    "इसको": "this", "उसको": "that", "यह": "this", "वह": "that",
    "वही": "same",
    # Nouns.
    "समय": "time", "वक़्त": "time", "वक्त": "time", "बजे": "o'clock",
    "घड़ी": "time",
    "तारीख": "date", "तारीख़": "date",
    "मौसम": "weather", "खर्चा": "expense", "खर्चे": "expense",
    "खर्च": "expense", "पैसे": "money", "रुपये": "rupees",
    "आज": "today", "कल": "tomorrow",
    "सुबह": "morning", "शाम": "evening", "रात": "night",
    "नाम": "name", "गाना": "song", "गीत": "song",
    "किताब": "book", "फोटो": "photo", "तस्वीर": "photo",
    "सवाल": "question", "जवाब": "answer",
    "काम": "work", "पढ़ाई": "study", "परीक्षा": "exam",
    "ट्रेन": "train", "गाड़ी": "train",
    "घर": "home", "शहर": "city", "गाँव": "village",
    "दोस्त": "friend", "परिवार": "family",
    "तबीयत": "health", "सेहत": "health",
    "भोजन": "food", "खाना": "food",
    "पानी": "water", "बिजली": "electricity",
    # HINDI_WORDS table, Devanagari forms.
    "नमस्ते": "hello", "शुक्रिया": "thanks", "धन्यवाद": "thanks",
    "प्रणाम": "hello",
    "खबर": "news", "समाचार": "news", "मज़ाक": "joke", "मजाक": "joke",
    "चुटकुला": "joke", "हिसाब": "calculate", "गणित": "calculate",
    "नोट": "note", "रोशनी": "flashlight", "बैटरी": "battery",
    "स्थिति": "status", "खोजो": "search", "ढूंढो": "search",
    "मतलब": "meaning", "अर्थ": "meaning", "प्रेरणा": "quote",
    "सुविचार": "quote",
    # Bhojpuri, Devanagari forms (same targets as BHOJPURI_WORDS).
    # "का" is deliberately dropped, not "what": in Hindi it is the
    # possessive particle ("आज का मौसम" = today's weather), and the
    # Roman Hindi path leaves "ka" unmapped the same way.
    "का": "", "बा": "is", "कइसन": "how", "कइसे": "how",
    "हमार": "my", "तोहर": "your", "रउरा": "you", "बानी": "are",
    "खातिर": "for", "जाई": "go", "आईल": "came", "गइल": "went",
    # Transliterated English nouns the STT produces in Devanagari.
    "टाइमर": "timer", "अलार्म": "alarm", "कॉल": "call",
    "मिनट": "minute", "सेकंड": "second", "घंटा": "hour",
    "होमवर्क": "homework", "म्यूजिक": "music", "न्यूज़": "news",
    # Numbers.
    "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पाँच": "5",
    "छह": "6", "सात": "7", "आठ": "8", "नौ": "9", "दस": "10",
    "ग्यारह": "11", "बारह": "12", "पंद्रह": "15",
    "बीस": "20", "तीस": "30", "चालीस": "40", "पचास": "50",
    "साठ": "60", "सत्तर": "70", "अस्सी": "80", "नब्बे": "90",
    "सौ": "100", "हज़ार": "1000", "हजार": "1000",
    # "सिक्का उछालो" (flip a coin): "सिक्का" is the coin and
    # "उछालो/उछाला/उछाल" the toss verb — without these mappings
    # the Devanagari coin-flip prompts (dv20-22) match no tool
    # and fall through to the LLM. Mapped the same way as the
    # Roman forms above, so the query becomes "coin flip".
    "सिक्का": "coin", "सिक्के": "coin",
    "उछालो": "flip", "उछाला": "flip", "उछाल": "flip",
    # Fillers that carry no intent.
    "है": "", "हैं": "", "कृपया": "", "ज़रा": "",
    "थोड़ा": "", "भाई": "", "यार": "", "ना": "", "तो": "", "भी": "",
}

#: Devanagari phrases that name an intent outright — the Devanagari
#: equivalents of the _PHRASES entries (longest first, before the
#: word swap). "हंसाओ"/"हँसाओ" are both listed: the spelling varies.
_DEVANAGARI_PHRASES = {
    "समय क्या है": "time",
    "समय बताओ": "time",
    "मौसम कैसा है": "weather",
    "मौसम बताओ": "weather",
    "मुझे हंसाओ": "tell me a joke",
    "मुझे हँसाओ": "tell me a joke",
    "हंसाओ": "tell me a joke",
    "हँसाओ": "tell me a joke",
    # Devanagari good-thought request (dv19, Phase 16) and story
    # request (dv17, Phase 16): same phrase-level pattern as the
    # joke entries above.
    "एक अच्छा विचार सुनाओ": "motivate me",
    "एक कहानी सुनाओ": "tell me a story",
    # "एक और कहानी सुनाओ" (st01, Phase 16) is NOT covered by the
    # entry above: "और" sits between "एक" and "कहानी", so the
    # shorter phrase is not a substring of it — without its own
    # entry the normaliser leaves "1 और कहानी tell" and the
    # request falls through to the LLM.
    "एक और कहानी सुनाओ": "tell me a story",
    "अलार्म लगाओ": "set alarm",
    "टाइमर लगाओ": "set timer",
    "टाइमर लगाना": "set timer",
    "याद दिलाना": "remember",
    "मेरा खर्चा कितना हुआ": "how much have i spent",
    "खर्चा कितना हुआ": "how much have i spent",
    "आज का खर्चा": "spent today",
    "मेरा नाम क्या है": "what is my name",
    "मेरा नाम बताओ": "what is my name",
    "तुम कौन हो": "who are you",
    # Devanagari greetings (PETER 6.0 Phase 4, item 5): "कैसे हो"
    # ("how are you") and "प्रणाम" (respectful greeting) fell
    # through to the LLM like their Roman forms — they route to the
    # hello tool, which answers with the time-of-day greeting.
    "कैसे हो": "hello",
    # Daypart greetings (PETER 6.0 Phase 17): "शुभ संध्या" (good
    # evening) and "शुभ प्रभात" (good morning) — the Devanagari
    # forms of the English daypart greetings. They pass through the
    # normaliser untouched, so phrase entries are needed (cf.
    # "कैसे हो" above). "शुभ संध्या" routes to the greeting skill
    # via the new "good evening" trigger; "शुभ प्रभात" routes to
    # the good-morning briefing, like English "good morning".
    "शुभ संध्या": "good evening",
    "शुभ प्रभात": "good morning",
    # "शुभ दोपहर" (good afternoon, dv43, Phase 18): the third
    # Devanagari daypart form, same pattern as the two above.
    "शुभ दोपहर": "good afternoon",
    "तू कौन बा": "who are you",
    "तू कौन हो": "who are you",
    "अपना नाम बताओ": "what is your name",
    "कॉल करो": "call",
    "उसको कॉल करो": "call",
    "याद रखना": "remember",
    "याद रख": "remember",
}

#: Tamil phrases that name an intent outright — the Tamil
#: equivalents of the _DEVANAGARI_PHRASES entries (PETER 6.0
#: Phase 16, tm13-tm17). Tamil script passes through the Hinglish
#: normaliser untouched, so these match on the raw phrase before
#: any word swap. The answers are the existing handlers' English
#: replies, as for Hinglish/Devanagari joke requests today.
#: tm15 maps to "hello", not "how are you": the English phrase
#: routes to the wiki/web path, while "hello" reaches the
#: greeting skill deterministically (same precedent as Devanagari
#: "कैसे हो" and Bhojpuri "ka haal ba").
_TAMIL_PHRASES = {
    "வணக்கம்": "hello",            # tm13, Vanakkam = greeting
    "நீ யார்": "who are you",      # tm14
    "எப்படி இருக்கிறாய்": "hello",  # tm15, how are you -> hello
    "நன்றி": "thank you",          # tm16
    "என்னை சிரிக்க வை": "tell me a joke",  # tm17, make me laugh
    "ஒரு கதை சொல்": "tell me a story",  # tm41, tell me a story
}

#: Devanagari words that mark Bhojpuri rather than Hindi.
_DEVANAGARI_BHO_MARKERS = frozenset({
    "रउरा", "बा", "बानी", "कइसे", "कइसन", "हमार", "तोहर",
    "कहवाँ", "खातिर",
})

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]+")


def translate_devanagari(text: str) -> str:
    """Replace whole Devanagari words with the English Peter routes on."""
    return _DEVANAGARI_RE.sub(
        lambda m: DEVANAGARI_WORDS.get(m.group(0), m.group(0)), text or ""
    )


def _has_devanagari(text: str) -> bool:
    """True when ``text`` contains any Devanagari character."""
    return any("\u0900" <= ch <= "\u097f" for ch in text or "")


_WORD_RE = re.compile(r"[a-z']+")

#: Mixed verb phrases that name an intent outright, before word-swap.
#: Phrases map to BARE topic forms ("time", "weather"), never to
#: "what is the X": the "what is" wording ties with the wiki tool
#: (both 0.9) and the legacy router then answers from Wikipedia.
#: ("time batao" -> the time tool; "alarm lagao" -> the alarm tool.)
_PHRASES = {
    "time batao": "time",
    "samay batao": "time",
    "time kya hai": "time",
    "samay kya hai": "time",
    "mausam kaisa hai": "weather",
    "mausam batao": "weather",
    "weather kaisa hai": "weather",
    "joke sunao": "tell me a joke",
    "ek joke sunao": "tell me a joke",
    # Hinglish fact request "ek fact" (hg07, Phase 17): the number
    # word swap turns "ek" into "1" ("1 fact"), so the "ek fact"
    # trigger in extras.py never matches — the phrase pass runs
    # before the swap, so this entry is the fix (same pattern as
    # "ek achha vichaar sunawa" -> "motivate me", Phase 16).
    "ek fact": "tell me a fact",
    # "mujhe hasao" (make me laugh) is the Hinglish joke request.
    # Regression (30 Nov 2026): the pronoun map below turned it into
    # "me hasao" while "hasao" had no mapping at all, so the hybrid
    # matched no tool and no suggestion, and the prompt fell through
    # to the LLM. The verb needs its own mapping, like "joke sunao".
    "mujhe hasao": "tell me a joke",
    "hasao": "tell me a joke",
    "mujhe hansao": "tell me a joke",
    "hansao": "tell me a joke",
    # Bhojpuri spelling "hasawa" (bh32/bh73/bh74, PETER 6.0 Phase 16):
    # same gap as "mujhe hasao" above — without its own mapping the
    # joke requests fell through to the LLM.
    "mujhe hasawa": "tell me a joke",
    "hasawa": "tell me a joke",
    # Bhojpuri story request (st02, Phase 16): "ek kahani sunawa".
    "ek kahani sunawa": "tell me a story",
    # "mujhe motivate karo" (motivate me) is the Hinglish motivate
    # request (cm38): without a phrase the word swap turns it into
    # "me motivate do", which matches no keyword of the quote tool
    # ("motivate me" needs the words in order), so it fell through
    # to a "Did you mean 'motivate me'?" suggestion. Same pattern
    # as "mujhe hasao" above.
    "mujhe motivate karo": "motivate me",
    "mujhe motivate": "motivate me",
    "motivate karo": "motivate me",
    # Bhojpuri "ek achha vichaar sunawa" (bh60, Phase 16): "vichaar"
    # had no mapping to the quote tool (only "suvichar"/"prerna"
    # did), so the good-thought request fell through to the LLM.
    "ek achha vichaar sunawa": "motivate me",
    "alarm lagao": "set alarm",
    "timer lagao": "set timer",
    "kharcha kitna hua": "how much have i spent",
    "mera kharcha kitna hua": "how much have i spent",
    "aaj ka kharcha": "spent today",
    "mera naam kya hai": "what is my name",
    "mera naam batao": "what is my name",
    "tum kaun ho": "who are you",
    "tum kon ho": "who are you",
    # Bhojpuri identity questions ("tu kaun ba" = who are you).
    # "ba" / "hawa" are the Bhojpuri copula ("is/are") and "ke" the
    # Bhojpuri "who" — without these phrases the word swap leaves
    # "tu who ba", which matches no tool and falls through to a
    # "Did you mean ...?" suggestion.
    "tu kaun ba": "who are you",
    "tu kaun ho": "who are you",
    "tu kaun hai": "who are you",
    "tu kaun hawa": "who are you",
    "tum kaun ba": "who are you",
    "tu ke hawa": "who are you",
    "tu ke ba": "who are you",
    "kaun hawa tu": "who are you",
    "kaun ba tu": "who are you",
    # Bhojpuri greeting ("ka haal hawa/ba" = how are you) — the
    # same greeting "ka haal ba" already lives in
    # ``features._BHOJPURI_PHRASES`` for the lang == "bho" path;
    # the normaliser needs it too, or "ka haal hawa" falls through
    # to a suggestion.
    "ka haal hawa": "hello",
    "ka haal ba": "hello",
    # Bhojpuri greeting variant "kaise ba" (bh76, Phase 16). This
    # belongs here in _PHRASES, not in _BHOJPURI_PHRASES: the phrase
    # pass runs before the "kaise" -> "how" word swap, so by the
    # time translate_bhojpuri runs the query is already "how ba".
    "kaise ba": "hello",
    # "hindi mein bolo" (lg02, Phase 17): the word swap turns
    # "mein" into "in" ("hindi in bolo"), so the "hindi mein bolo"
    # trigger never matches — the phrase pass runs before the swap,
    # so this entry is the fix (same pattern as "kaise ba" above).
    # "bhojpuri mein bolo" needs no entry: bare "bhojpuri" is
    # already a trigger of the Bhojpuri switch.
    "hindi mein bolo": "speak hindi",
    # Roman daypart greeting "shubh sandhya" (bh106, Phase 17):
    # same position as "kaise ba" — the phrase pass runs before any
    # word swap, so it reaches the greeting skill via the new
    # "good evening" trigger.
    "shubh sandhya": "good evening",
    # Phase 18 extension (NOT core): six Roman/Hinglish phrases
    # the word swap destroys before the router sees them — each
    # maps to the English command the trigger already names.
    # Probe-verified in-memory (phase-18 probe_phase18b.py §B);
    # apply only with the extension prompts (of41, hg10, rw91,
    # rw92, lg06, hg14).
    # "kitne shabd" (of41): "kitne" -> "how many" turns the
    # word_count trigger into "how many shabd", which matches
    # nothing; "how many words" needs the word "words".
    "kitne shabd": "word count",
    # "aaj ka plan" (hg10): "aaj" -> "today" eats the briefing
    # trigger ("today ka plan" matches nothing).
    "aaj ka plan": "morning briefing",
    # "seekh meri routine" (rw91) / "bhool jao meri routine"
    # (rw92): "meri" -> "my" eats both routine triggers.
    "seekh meri routine": "learn my routine",
    "bhool jao meri routine": "forget my routine",
    # "english mein bolo" (lg06): "mein" -> "in", same gap as
    # "hindi mein bolo" (lg02, Phase 17).
    "english mein bolo": "speak english",
    # "mujhse sawal" (hg14): "mujhse" -> "from me" eats the
    # quiz trigger ("from me sawal" matches nothing).
    "mujhse sawal": "quiz",
    # "tell me who you are" is the natural English word order for
    # the question; the introduce tool's keyword is "who are you",
    # which is NOT a substring of it ("who you are" vs "who are
    # you"), so without this phrase the query fell through to a
    # "Did you mean 'tell me about me'?" suggestion (mr38).
    "tell me who you are": "who are you",
    # "kya haal hai" ("how are you") is a greeting, not a question
    # for the LLM: it routes to the hello tool, which answers with
    # the time-of-day greeting the benchmark expects (hs42/hs45).
    # The "bhai" in "kya haal hai bhai" is stripped by the filler
    # swap below, so the phrase matches with or without it.
    "kya haal hai": "hello",
    "kya haal hain": "hello",
    # More greetings (PETER 6.0 Phase 4, item 5): "kaise ho" /
    # "ka ho" (Bhojpuri "what's up") and "ram ram" all fell through
    # to the LLM or to a "Did you mean" suggestion. They are
    # greetings, so they route to the hello tool like "kya haal
    # hai" above. "ka ho" matches by the same substring rule as
    # every phrase here, so a longer query containing it ("uska ho
    # gaya") also greets — harmless, and the same trade-off the
    # other phrases already make.
    "kaise ho": "hello",
    "ka ho": "hello",
    "ram ram": "hello",
    "apna naam batao": "what is your name",
    "call karo": "call",
    "usko call karo": "call",
    "yaad rakhna": "remember",
    "yaad rakh": "remember",
}

#: Words that prove a query is (partly) Roman Hindi. Used only to
#: gate the "do" -> "2" number mapping: "do" is also the English
#: auxiliary ("what do you remember"), and mapping it unconditionally
#: corrupts every English "do" question. These gate words are Hindi
#: postpositions/particles with no English meaning.
#: Filler words from speech ("umm", "uh") that carry no intent.
#: Stripped before routing so "calculate 45 * 12 umm" reaches the
#: calculator instead of failing the arithmetic parse (ns26-ns29,
#: PETER 5.0 Phase 3 task 3.3).
_FILLER_RE = re.compile(r"\b(?:umm|um|uh|uhh|ummm|ah|erm|hmm|mmm)\b")


def _strip_fillers(text: str) -> str:
    """Remove whole-word speech fillers ("umm", "uh", "ah")."""
    return " ".join(_FILLER_RE.sub("", text).split())


#: "do" is the Hindi number 2 only before a quantity word, a unit
#: or an operator ("do ghante", "do kilo", "do baje", "do plus
#: teen"). Before anything else it is the English auxiliary
#: ("what can you do", "kya kar do") and must stay "do".
_DO_NUMBER_RE = re.compile(
    r"\bdo\b(?=\s+(?:ghante|ghanta|baje|minute|minutes|min|second"
    r"|seconds|din|saal|mahine|mahina|hafte|hafta|kilo|kilogram"
    r"|kilograms|gram|grams|liter|litre|liters|litres|rupay"
    r"|rupaye|rupees|paisa|paise|sau|hazaar|lakh|crore|plus"
    r"|minus|times|multiply|multiplied|divide|divided|guna|jama"
    r"|ghata|bhag|ek|teen|chaar|paanch|chhah|chhe|saat|aath|nau"
    r"|das|gyarah|baarah)\b)"
)


#: A trailing "batao" ("tell") is an imperative filler: the intent
#: lives in the topic word ("calculate 7 * 9 batao" is a sum, not a
#: request to narrate). Left in place it breaks the arithmetic
#: parser ("calculate 7 * 9 tell" -> "could not calculate", cm06)
#: and pollutes names ("weather Delhi ka batao" -> city "delhi ka
#: tell"). Stripped only at the end, before the word swap — the
#: "time batao" phrase still matches first when it is the whole
#: command, and an English trailing "tell" ("what did you tell")
#: is never touched.
_TRAILING_BATAO_RE = re.compile(r"\s+\b(?:batao|bata|bataiye)\s*$")


def _collapse_repeats(text: str) -> str:
    """Collapse an adjacent repeated command word.

    "calculate calculate 45 * 12" -> "calculate 45 * 12" (ns28).
    Only command words collapse: a repeated ordinary word ("ha ha",
    "bye bye") is left alone.
    """
    from .router import known_command_words

    vocab = known_command_words()
    out: list[str] = []
    for word in text.split():
        if out and word == out[-1] and word in vocab:
            continue
        out.append(word)
    return " ".join(out)


def _apply_phrases(low: str) -> str:
    """Replace known Hinglish phrases with their English form.

    Longest first: "mera kharcha kitna hua" must win over its
    substring "kharcha kitna hua", or "mera" survives as "my".
    """
    for phrase, english in sorted(
        _PHRASES.items(), key=lambda kv: -len(kv[0])
    ):
        if phrase in low:
            low = low.replace(phrase, english)
    return low


def normalize(query: str) -> str:
    """English-enriched form of a Hinglish query, for routing.

    Whole-phrase matches first ("time batao" -> "what is the time"),
    then word-by-word swap (numbers + mixed words), then the
    existing ``translate_hindi`` pass for anything left. Pure
    English passes through unchanged.
    """
    from .features import translate_hindi

    low = (query or "").strip().lower()
    if not low:
        return ""
    low = _strip_fillers(low)
    low = _collapse_repeats(low)
    if not low:
        return ""
    # Devanagari first (Phase 4, V3.6): the on-device STT transcribes
    # Hindi in Devanagari, and nothing downstream reads it. Phrases
    # before words, longest first — same order as the Roman passes.
    for phrase, english in sorted(
        _DEVANAGARI_PHRASES.items(), key=lambda kv: -len(kv[0])
    ):
        if phrase in low:
            low = low.replace(phrase, english)
    # Tamil phrases at the same position (Phase 16): substring
    # replacement, longest first, before the word swap.
    for phrase, english in sorted(
        _TAMIL_PHRASES.items(), key=lambda kv: -len(kv[0])
    ):
        if phrase in low:
            low = low.replace(phrase, english)
    low = translate_devanagari(low)
    # Exact Roman phrases BEFORE fuzzy normalisation: a phrase is
    # the highest-confidence signal, and fuzzy must not rewrite its
    # words ("haal" in "kya haal hai" is one edit from "hail").
    low = _apply_phrases(low)
    # A trailing "batao" is an imperative filler (see
    # _TRAILING_BATAO_RE): strip it before routing so it cannot
    # break the arithmetic parser or pollute names. It is stripped
    # AFTER the phrase pass, not before: a phrase ending in
    # "batao" ("apna naam batao" -> "what is your name", cm44)
    # must match whole, or the strip eats its last word and the
    # phrase never matches. A query that was only "batao" is empty
    # after the strip.
    low = _TRAILING_BATAO_RE.sub("", low).strip()
    if not low:
        return ""
    # Phonetic / fuzzy normalisation (PETER 5.0 Phase 3 task 3.3):
    # misspelled command words are corrected before the word swap,
    # so "tyme" is "time" by the time the router scores it.
    from .router import fuzzy_normalize as _fuzzy_normalize

    low = _fuzzy_normalize(low)
    # ... and phrases AGAIN: a typo'd phrase ("samae kya hai")
    # only matches once fuzzy has fixed it ("samay kya hai").
    low = _apply_phrases(low)
    # Number words first (they are also in MIXED_WORDS' neighbourhood).
    # "do" is the Hindi number 2 AND the English auxiliary — map it
    # only when the NEXT word proves it is a number ("do ghante" =
    # 2 hours, "do plus teen" = 2 plus 3). The old gate (any Hindi
    # word anywhere in the query) turned "what can you do batao"
    # into "what can you 2 tell" (cm45): "batao" proved Hindi while
    # "do" was the English verb. A bare "do" at the end of a
    # question is never the number 2.
    low = _DO_NUMBER_RE.sub("2", low)

    def _swap_number(match):
        word = match.group(0)
        if word == "do":
            return word  # handled by _DO_NUMBER_RE above
        return NUMBER_WORDS.get(word, word)

    low = _WORD_RE.sub(_swap_number, low)
    low = _WORD_RE.sub(
        lambda m: MIXED_WORDS.get(m.group(0), m.group(0)), low
    )
    low = translate_hindi(low)
    return " ".join(low.split())


def detect(query: str) -> str:
    """Language of a query: "en" | "hi" (Roman or Devanagari Hindi) | "bho" | "mixed".

    "mixed" means both English topic words and Hindi words are
    present — the case this module exists for. "bho" is reported only
    when a Bhojpuri marker word is present ("ba", "kaisan", "hamar" —
    or their Devanagari forms). Devanagari script counts as Hindi.
    """
    low = (query or "").strip().lower()
    if not low:
        return "en"
    words = set(_WORD_RE.findall(low))
    # Devanagari is Hindi (or Bhojpuri when its markers are present),
    # even though _WORD_RE (Latin-only) cannot see the words.
    devanagari_words = set(_DEVANAGARI_RE.findall(low))
    if devanagari_words & _DEVANAGARI_BHO_MARKERS:
        return "bho"
    if devanagari_words:
        english_topic = words & {
            "time", "weather", "joke", "alarm", "timer", "call", "news",
            "expense", "date", "music", "photo", "train", "quiz",
        }
        return "mixed" if english_topic else "hi"
    # Number words ("paanch", "saat") are Hindi too.
    hindi = words & (set(MIXED_WORDS) | set(NUMBER_WORDS))
    bho_markers = {"ba", "kaisan", "hamar", "tohar", "bajal", "khabar"}
    if words & bho_markers:
        return "bho"
    english_topic = words & {
        "time", "weather", "joke", "alarm", "timer", "call", "news",
        "expense", "date", "music", "photo", "train", "quiz",
    }
    if hindi and english_topic:
        return "mixed"
    if hindi:
        return "hi"
    return "en"


def mixed_intent(query: str) -> str | None:
    """The intent phrase a mixed query names, or None.

    Returns the normalized English form when the query is mixed
    (``detect`` == "mixed") and normalization changed it; None
    otherwise. The router/agent loop uses this to know a mixed
    query was understood as a mixed query, not as plain English.
    """
    if detect(query) != "mixed":
        return None
    normalized = normalize(query)
    if normalized == (query or "").strip().lower():
        return None
    return normalized

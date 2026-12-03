# Peter के साथ शुरुआत (v5.0.0)

> **यह किसके लिए है:** Peter को पहली बार इंस्टॉल करने वाले नए उपयोगकर्ता के लिए।
> नीचे दिया गया हर कदम `README.md`, `peter/wizard.py`, `peter/profiles.py`,
> `main.py`, `docs/architecture.md` और `docs/version-support.md` पर आधारित है,
> **v5.0.0** के अनुसार। उदाहरणों में नमूना उपयोगकर्ता **Alex** है (काल्पनिक —
> अपनी जगह अपना नाम इस्तेमाल करें)। अगर किसी कदम पर "planned" (योजनाबद्ध)
> लिखा है, तो वह अभी उपलब्ध नहीं है; उसके काम करने की उम्मीद न करें।
>
> यह दस्तावेज़ अंग्रेज़ी मार्गदर्शिका `docs/getting-started.md` का हिंदी
> अनुवाद है। कमांड, फ़ाइल के नाम, पाथ और लिंक अंग्रेज़ी में ही रखे गए हैं —
> उन्हें वैसे ही टाइप करें जैसे लिखे हैं।

## 1. अपना डिवाइस जाँचें

| डिवाइस | आपको क्या चाहिए |
|---|---|
| Windows लैपटॉप | Python 3.11 या 3.12 (अनुशंसित)। Python 3.13+ एक पैच के साथ चलता है — देखें `docs/version-support.md`। वॉइस मोड के लिए माइक्रोफ़ोन; माइक नहीं है तो `--text` मोड इस्तेमाल करें। |
| Android फ़ोन | **F-Droid** से Termux और Termux:API (Play Store से नहीं)। `pkg install python termux-api flac`। Python 3.13+ (Termux में 3.14 मिलता है) के लिए `audioop-lts` + `standard-aifc` बैकपोर्ट चाहिए, जो `android/requirements.txt` में पहले से शामिल हैं। |

## 2. इंस्टॉल करें

### Windows — वन-क्लिक इंस्टॉलर (अनुशंसित)

इसे एक बार Windows मशीन पर बनाएँ:

```bat
python installer\windows\build_installer.py
```

फिर बना हुआ `Peter-Setup-5.0.0.exe` चलाएँ। यह Peter को
`C:\Program Files\Peter` में इंस्टॉल करता है, PyAudio व्हील साथ में
रखता है (साधारण `pip install pyaudio` Windows पर अक्सर फ़ेल होता है,
और कुछ मशीनों पर `pipwin.exe` Device Guard से ब्लॉक होता है), और
पहली बार सेटअप का विकल्प देता है। यह जानबूझकर `webrtcvad` छोड़ देता
है — उसके बिना Peter RMS loudness detection पर वापस चला जाता है।
पूरी जानकारी: `installer/windows/README.md`।
**नोट: यह इंस्टॉलर अभी तक Windows पर बनाया या परखा नहीं गया है —
पहला असली बिल्ड Windows मशीन पर ही चलाना होगा।**

### Windows — मैन्युअल इंस्टॉल

1. **Python 3.11 या 3.12** इंस्टॉल करें —
   https://www.python.org/downloads/ ("Add Python to PATH" पर टिक करें)।
2. रेपो डाउनलोड करें (GitHub → Code → Download ZIP, या
   `git clone https://github.com/therazput1-web/peter-voice-assistant.git`)।
3. उस फ़ोल्डर के अंदर:
   ```
   pip install -r requirements.txt
   ```
4. Peter चलाएँ:
   ```
   python main.py            # वॉइस मोड
   python main.py --text     # कमांड टाइप करें; माइक की ज़रूरत नहीं
   ```

रेपो के रूट से pipx से भी इंस्टॉल कर सकते हैं (एंट्री पॉइंट `peter`):
`pipx install .`।

> **webrtcvad चेतावनी (केवल मैन्युअल इंस्टॉल के लिए):** `requirements.txt`
> में `webrtcvad==2.0.10` की लाइन चालू है, और उसे Microsoft C++ Build
> Tools चाहिए — उनके बिना `pip install -r requirements.txt` उसी पैकेज
> पर फ़ेल होकर पूरा इंस्टॉल रोक देता है। या तो पहले बिल्ड टूल्स इंस्टॉल
> करें, या इंस्टॉल से पहले अपनी `requirements.txt` की कॉपी से
> `webrtcvad` वाली लाइन हटा दें (उसके बिना Peter RMS loudness detection
> पर चलता है; वन-क्लिक इंस्टॉलर उसे पहले से ही छोड़ देता है)।

### Android — Termux

1. **F-Droid से Termux और Termux:API** इंस्टॉल करें (Play Store से नहीं)।
2. Termux में स्टोरेज और माइक्रोफ़ोन की अनुमति दें:
   ```
   termux-setup-storage
   ```
   (Android पूछे तो **Allow** दबाएँ। अगर "call mom" या SMS पढ़ना चाहते
   हैं तो Contacts और SMS की अनुमति भी दें — Peter उन्हें तभी माँगता है
   जब आप उन सुविधाओं का इस्तेमाल करें।)
3. Python, Termux:API टूल्स और लाइब्रेरी इंस्टॉल करें:
   ```
   pkg update
   pkg install python termux-api flac
   pip install -r android/requirements.txt
   ```
   `pkg install flac` ज़रूरी है — उसके बिना हर वॉइस कमांड फ़ेल होती है।
4. कोड लें (रेपो `git clone` करें, या ZIP डाउनलोड करके `android`
   फ़ोल्डर Termux स्टोरेज में ले जाएँ) और चलाएँ:
   ```
   cd peter-voice-assistant/android
   python peter_android.py
   ```
   पहले टेक्स्ट मोड आज़माएँ (माइक की ज़रूरत नहीं):
   `python peter_android.py --text`

पूरी फ़ोन गाइड: `android/README.md`।

### Kotlin ऐप (वैकल्पिक)

`android-app/` में मौजूद नेटिव ऐप एक पतला क्लाइंट है: यह लोकल डैशबोर्ड
पर Peter से बात करता है, इसलिए पहले Peter को `--dashboard` के साथ
शुरू करें और डैशबोर्ड टोकन ऐप में डालें। APK फ़ाइल के रूप में दिया
जाता है, साइडलोड करने के लिए (रेपो में नहीं है, किसी स्टोर में नहीं
है)। **यह असली फ़ोन पर अभी तक परखा नहीं गया है।** पूरे फ़ोन फ़ीचर
सेट (कॉल, SMS, फ़्लैशलाइट, Termux:API) के लिए Termux स्क्रिप्ट अब भी
ज़रूरी है।

## 3. पहली बार — सेटअप विज़ार्ड

चलाएँ:

```
python main.py setup
```

विज़ार्ड में लगभग 30 सेकंड लगते हैं और चार चीज़ें पूछी जाती हैं
(वैकल्पिक चीज़ छोड़ने के लिए Enter दबाएँ):

1. **आपका नाम** — जैसे Alex। छोड़ देंगे तो Peter आपको "friend" कहेगा,
   जब तक आप नाम नहीं बताते।
2. **जवाब की भाषा** — `en` (English), `hi` (Hindi) या `bho`
   (Bhojpuri)। डिफ़ॉल्ट English है। बाद में `--lang hi` / `--lang bho`
   से बदल सकते हैं, या "speak Hindi" कहकर।
3. **मौसम के लिए आपका डिफ़ॉल्ट शहर** (वैकल्पिक) — जैसे Delhi। जब आप
   बिना शहर बताए "weather" कहेंगे, तो इसी शहर का मौसम बताया जाएगा।
4. **Peter को क्या कहा जाए** — डिफ़ॉल्ट "Peter"।

विज़ार्ड आपकी प्रोफ़ाइल फ़ोल्डर में दो फ़ाइलें लिखता है:

```
~/.peter/profile/config.json      # आपकी सेटिंग्स
~/.peter/profile/knowledge.json   # आपके बारे में तथ्य (नाम, शहर, …)
```

फिर यह बताता है कि प्रोफ़ाइल कहाँ सहेजी गई, और याद दिलाता है कि
`python main.py setup` दोबारा चलाकर आप इसे कभी भी बदल सकते हैं।

**अगर आप विज़ार्ड छोड़ देते हैं:** Peter फिर भी काम करता है। पहली बार
`python main.py` बिना प्रोफ़ाइल के चलाने पर यह छपता है: "No profile yet
— run `python main.py setup` to introduce yourself (name, language,
city). Peter works without it and calls you 'friend'." किसी और उपयोगकर्ता
की जानकारी कभी डिफ़ॉल्ट नहीं होती।

### नाम वाली प्रोफ़ाइलें (एक डिवाइस, एक से ज़्यादा लोग)

```
python main.py setup --profile alex
python main.py --profile alex
```

नाम वाली प्रोफ़ाइलें `~/.peter/profiles/<name>/` में रहती हैं (डिफ़ॉल्ट
प्रोफ़ाइल `~/.peter/profile/` में है)। `PETER_PROFILE_DIR` जगह को
पूरी तरह बदल देता है। प्रोफ़ाइलें कभी डेटा साझा नहीं करतीं: हर व्यक्ति
का नाम, संपर्क, मेमोरी, शेड्यूल और कीज़ सिर्फ़ अपनी प्रोफ़ाइल फ़ोल्डर
में रहते हैं।

### प्रोफ़ाइल हाथ से भरना (वैकल्पिक)

विज़ार्ड की जगह, टेम्पलेट कॉपी करके अपनी जानकारी भरें:

```
knowledge.example.json → ~/.peter/profile/knowledge.json
config.example.json    → ~/.peter/profile/config.json
```

रेपो में सिर्फ़ प्लेसहोल्डर हैं ("Your Name", "Your College") — किसी
की असली जानकारी कभी इसमें नहीं होती, और दोनों फ़ाइलें gitignored हैं,
कभी पुश नहीं होतीं। सेटिंग्स environment variables से भी आ सकती हैं
(`PETER_USER_NAME`, `PETER_VOICE_RATE`, `PETER_LANGUAGE`,
`PETER_DEFAULT_CITY`, … — देखें `config.example.json`)।

## 4. आपके पहले कमांड

वॉइस मोड में या `python main.py --text` से ये आज़माएँ:

| कहें / टाइप करें | क्या होता है |
|---|---|
| "What is the time?" / "Samay kya hai?" | Peter अभी का समय बोलता है |
| "Weather in Delhi" | अभी का मौसम (कोई API key नहीं चाहिए) |
| "Tell me a joke" | एक प्रोग्रामिंग जोक (Hindi मोड में हिंदी जोक) |
| "Calculate 45 * 12" | Peter जवाब बोलता है (540) |
| "Set a timer for 5 minutes" | टाइमर; खत्म होने पर Peter बोलता है |
| "Set an alarm for 7 am" | किसी घड़ी के समय के लिए अलार्म |
| "Good morning" | समय, मौसम, खबरें, रिमाइंडर, आज की क्लास — एक साथ |
| "Remember that my favourite colour is blue" | Peter यह तथ्य लोकल में सहेजता है |
| "What do you remember about me?" | Peter बताता है जो आपने उसे सिखाया |
| "Take a note buy milk tomorrow" | तारीख़ और समय के साथ नोट सहेजता है |
| "Quiz me on DBMS" | एक-एक करके क्विज़ सवाल, स्कोर के साथ |
| "Latest news" | बड़ी सुर्खियाँ (Google News RSS, कोई key नहीं) |
| "What can you do?" | हर स्किल की सूची, उदाहरण के साथ |
| "Stop" / "Bye" | Peter बंद हो जाता है |

पूरी कमांड सूची: `docs/commands.md` (लैपटॉप) और `android/README.md`
(फ़ोन) — हिंदी में: `docs/hi/commands.md`।

### सुरक्षित पुष्टि (confirmation) एक बार आज़माएँ

"kharcha 100 chai" कहें (₹100 का खर्च दर्ज करना)। Peter खर्च का
प्रस्ताव दिखाता है और 4 अंकों का कोड देता है। सिर्फ़ "yes" कहने से
पुष्टि **नहीं** होती। `yes <वह 4 अंकों का कोड>` कहें, तब खर्च दर्ज
होता है। फिर "aaj ka kharcha" कहकर आज का कुल सुनें। हर असरदार काम
इसी तरह होता है: पहले प्रस्ताव, फिर कोड से ही पुष्टि।

## 5. आपका डेटा कहाँ रहता है

Peter आपके बारे में जो कुछ जानता है, वह आपके डिवाइस पर, एक जगह रहता है:

```
~/.peter/
├── profile/
│   ├── config.json        # आपकी सेटिंग्स (विज़ार्ड से)
│   ├── knowledge.json     # आपके बारे में तथ्य
│   ├── peter.db           # SQLite स्टोर: मेमोरी, खर्च, डेडलाइन,
│   │                      # आदतें, अलार्म, संपर्क, डायरी, ऑडिट लॉग,
│   │                      # idempotency keys
│   └── traces.jsonl       # हर टर्न की एक लाइन (सवाल → रूट →
│                          # भरोसा → आर्ग्युमेंट → ग्राउंडिंग → देरी)
├── profiles/<name>/       # अतिरिक्त नाम वाली प्रोफ़ाइलें
├── dashboard_token        # हर इंस्टॉल का डैशबोर्ड टोकन (0600)
└── models/                # एक बार के डाउनलोड (ऑन-डिवाइस LLM ~1 GB,
                           # Vosk मॉडल, हॉटवर्ड मॉडल, Piper वॉइस)
```

पुरानी फ़ाइलें (`memory.json`, `expenses.json`, `history.json`, …)
कुछ इंस्टॉल में प्रोजेक्ट के पास अब भी मौजूद हैं; Phase 1 में उनके
पुराने रीडर अपने डेटा के लिए अब भी सही माने जाते हैं, और हर एक Phase 2
में एक-एक करके `peter.db` में जाता है। माइग्रेशन पुरानी JSON को
ज्यों-का-त्यों रखता है।

आपके नोट्स `~/peter-files/` में रहते हैं (टेक्स्ट, Markdown या PDF
फ़ाइलें जो आप वहाँ डालते हैं)। आपकी निजी जानकारी (फ़ोन नंबर, जन्म
तारीख़, ईमेल) सिर्फ़ आपकी अपनी मशीन पर एक लोकल `my_info_private.json`
में रहती है — gitignored, कभी पुश नहीं होती, और नोट्स की खोज में
**कभी इंडेक्स नहीं** होती।

### Peter क्या याद रखता है — इसे संभालना

```
python main.py memory list              # सहेजी मेमोरी देखें
python main.py memory export [file]     # उन्हें फ़ाइल में एक्सपोर्ट करें
python main.py memory import <file>     # वापस इंपोर्ट करें
python main.py memory delete <id>       # एक मेमोरी हटाएँ
python main.py memory edit <id> <text>  # एक मेमोरी बदलें
```

"Delete everything you know about me" दो बार पुष्टि माँगता है और
लोकल डेटा मिटा देता है — लेकिन आपके अपने लिखे दस्तावेज़ कभी नहीं
(`notes.txt`, `timetable.json`)। प्राइवेसी डैशबोर्ड (लोकल डैशबोर्ड
में, या मेमोरी कमांड से) सिर्फ़ **गिनती** दिखाता है, कभी सामग्री नहीं।

### लैपटॉप–फ़ोन सिंक

सिंक एक फ़ाइल है जिसे आप खुद ले जाते हैं — कुछ भी अपलोड नहीं होता:

```
# लैपटॉप पर:
python main.py sync export        # सिंक फ़ाइल लिखता है
python main.py sync import        # फ़ोन की सिंक फ़ाइल पढ़ता है

# फ़ोन पर "sync export" / "sync import" कहें।
```

फ़ाइल USB केबल से या खुद को भेजकर ले जाएँ। मर्ज हर मेमोरी एंट्री के
लिए newest-wins है; रिमाइंडर डुप्लिकेट नहीं होते।

## 6. वैकल्पिक एक बार के सेटअप

ये सब **वैकल्पिक** हैं और डिफ़ॉल्ट रूप से **बंद** रहते हैं। हर एक के
लिए कुछ ऐसा चाहिए जो सिर्फ़ आप दे सकते हैं (एक key, एक डाउनलोड, एक
अनुमति)। Peter कभी उस सुविधा का नाटक नहीं करता जिसका सेटअप गायब है —
वह साफ़ कहता है और कदम बताता है।

| सुविधा | एक बार का सेटअप | नोट्स |
|---|---|---|
| ऑन-डिवाइस LLM ब्रेन | Qwen2.5-1.5B (~1 GB) डाउनलोड करके `~/.peter/models/` में रखें; फ़ोन पर `pip install llama-cpp-python` (इसके लिए `cmake` + `clang` चाहिए) | कम RAM वाले फ़ोन के लिए ~380 MB वाला 0.5B मॉडल इस्तेमाल करें। मॉडल के बिना Peter वह कदम छोड़ देता है। फ़ोन पर कंपाइल असली फ़ोन पर अप्रमाणित है। |
| ऑफ़लाइन स्पीच पहचान | `pip install vosk`; छोटा Vosk मॉडल (~40 MB) डाउनलोड करके `~/.peter/` में रखें; `--offline` के साथ चलाएँ | Hindi मॉडल `vosk-model-small-hi-0.22`, English `vosk-model-small-en-us-0.15`। |
| "Hey Peter" वेक वर्ड | शिप किया गया मॉडल डीकोड करें: `base64 -d models/hey-peter.onnx.b64 > ~/.peter/hey-peter.onnx`; `pip install openwakeword onnxruntime`; `--wake-word` के साथ चलाएँ | डिफ़ॉल्ट बंद। TTS आवाज़ों पर ट्रेन किया गया है — "peter pan" पर गलत ट्रिगर होता है। अपनी आवाज़ पर रीट्रेन करें: `android/scripts/record_hotword_samples.sh` + `scripts/train_hotword.py`। |
| प्राकृतिक हिंदी आवाज़ (Piper) | `pip install piper-tts`, `pkg install espeak-ng`; `hi_IN-pratham-medium` वॉइस (~63 MB) डाउनलोड करके `~/.peter/piper/` में रखें | `--tts piper` के साथ चलाएँ या "piper voice" कहें। |
| Gemini फ़ॉलबैक | Google AI Studio से मुफ़्त key लें; `PETER_GEMINI_API_KEY` सेट करें या लोकल-ओनली `gemini_key.txt` में रखें; `--gemini` के साथ चलाएँ या "gemini on" कहें | डिफ़ॉल्ट बंद; key आपके डिवाइस पर रहती है। |
| ट्रेन / PNR स्टेटस | railwayapi.com से मुफ़्त key; `PETER_TRAIN_API_KEY` सेट करें या लोकल-ओनली `train_key.txt` | बिना key वाले मुफ़्त स्रोत परखे गए और सब फ़ेल हुए। लाइव डेटा में देरी हो सकती है। |
| YouTube स्टैट्स | YouTube Data API v3 key; लोकल-ओनली `youtube_key.txt` या `PETER_YOUTUBE_API_KEY` | key के बिना Peter बताता है कि key कैसे जोड़ें; वह आँकड़े कभी अंदाज़े से नहीं बताता। |
| वॉइस से Gmail | Google ऐप पासवर्ड (16 अक्षर, 2-Step Verification चाहिए — **कभी अपना सामान्य पासवर्ड नहीं**); लोकल-ओनली `gmail_creds.json` या env vars | सिर्फ़ हेडर (भेजने वाला, विषय, तारीख़) — कभी बॉडी नहीं। लाइव लॉगिन अप्रमाणित है। |
| Telegram | BotFather से अपना बॉट बनाएँ (किसी और का नहीं); टोकन लोकल-ओनली `telegram_token.txt` या `PETER_TELEGRAM_TOKEN` में; `--telegram` के साथ चलाएँ | सिर्फ़ टेक्स्ट; वॉइस नोट समर्थित नहीं हैं। |
| लोकल डैशबोर्ड | `python main.py --dashboard` | सिर्फ़ 127.0.0.1 पर चलता है। टोकन पहली बार शुरू होने पर एक बार छपता है, `~/.peter/dashboard_token` में सहेजा जाता है। `POST /command` को `X-Peter-Token` हेडर चाहिए। `--token-rotate` टोकन बदलता है; `--dashboard-tls-cert` / `--dashboard-tls-key` LAN के लिए TLS चालू करते हैं। |
| इमरजेंसी SOS (फ़ोन) | एक बार संपर्क सहेजें: "emergency contact mom 1111111111" | उस संपर्क को **असली SMS, लाइव GPS के साथ** भेजता है। जानबूझकर **PIN से बंद नहीं** है। Location + SMS अनुमति चाहिए। |
| PIN लॉक (संवेदनशील काम) | PIN सेट करें (फ़ोन सेटअप के लिए देखें `android/README.md`) | Salted Argon2id हैश, 5 मिनट का अनलॉक सेशन। सिर्फ़ आवाज़ पहचानने से वित्तीय काम कभी मंज़ूर नहीं होते। |

## 7. Peter को अपडेट कैसे करें

**अपडेट *जाँच* है, लेकिन ऑटो-अपडेट और साइन्ड रिलीज़ अभी नहीं हैं।**
`python main.py --check-update` GitHub Releases में नया वर्शन जाँचता
है और 0 (अप-टू-डेट), 1 (अपडेट उपलब्ध है, या जाँच फ़ेल हुई — ऑफ़लाइन /
API त्रुटि), या 2 (जाँच ही नहीं चल पाई) के साथ बाहर निकलता है। यह
कभी कुछ इंस्टॉल नहीं करता। अपडेट करने के लिए नीचे दिए मैन्युअल कदम
अपनाएँ:

1. रेपो की ताज़ा कॉपी डाउनलोड करें (GitHub → Code → Download ZIP, या
   क्लोन किया है तो `git pull`)।
2. डिपेंडेंसी फिर से इंस्टॉल करें: `pip install -r requirements.txt`
   (लैपटॉप) या `pip install -r android/requirements.txt` (फ़ोन)।
3. फ़ोन पर ताज़ा कोड भी कॉपी करें, नई APK मिली है तो उसे भी इंस्टॉल
   करें, और डैशबोर्ड टोकन बदला है तो उसे कॉपी करें। आपकी प्रोफ़ाइल
   `~/.peter/profile/` में कोड से अलग रहती है, इसलिए कोड अपडेट करने
   से आपका डेटा नहीं मिटता — फिर भी किसी बड़े अपडेट से पहले अपनी
   प्रोफ़ाइल फ़ोल्डर की कॉपी रख लें।
4. क्या बदला, इसके लिए `docs/CHANGELOG.md` देखें, और Python वर्शन
   बदला है तो `docs/version-support.md` देखें।

SHA-256 चेकसम और रिलीज़ नोट्स वाली साइन्ड APK रिलीज़ योजनाबद्ध हैं
लेकिन अभी मौजूद नहीं हैं — अब तक शून्य GitHub Releases हैं, और APK
फ़ाइल के रूप में दिया जाता है।

## 8. समस्या निवारण (Troubleshooting)

| समस्या | समाधान |
|---|---|
| "No microphone found" | माइक लगाएँ, फिर Windows Settings → Privacy & security → Microphone → डेस्कटॉप ऐप्स को अनुमति दें। या `python main.py --text` इस्तेमाल करें। |
| PyAudio इंस्टॉल फ़ेल | वन-क्लिक इंस्टॉलर इस्तेमाल करें (व्हील उसमें है), या `installer/windows/` से व्हील इंस्टॉल करें। `pipwin.exe` पर भरोसा न करें — कुछ मशीनों पर Device Guard उसे ब्लॉक करता है। |
| Peter मुझे समझ नहीं रहा | धीरे और माइक के पास बोलें। कमांड खुद काम करता है या नहीं, यह जाँचने के लिए `--text` मोड आज़माएँ। |
| "Speech recognition is not installed" (फ़ोन) | `android` फ़ोल्डर में `pip install -r android/requirements.txt` दोबारा चलाएँ। Python 3.13+ पर `audioop-lts` / `standard-aifc` बैकपोर्ट भी जाँचें। |
| "FLAC conversion utility not available" (फ़ोन) | Termux में `pkg install flac` करें, फिर Peter फिर से शुरू करें। |
| Peter टेक्स्ट में जवाब देता है पर बोलता नहीं (फ़ोन) | `termux-tts-speak "hello"` परखें। Settings → General management → Text-to-speech जाँचें, और Termux:API ऐप एक बार खोलें। |
| Termux:API कमांड कुछ नहीं करते | इंस्टॉल के बाद Termux:API ऐप एक बार खोलें, और ध्यान रखें कि Termux और Termux:API दोनों F-Droid वाले हों (एक ही स्रोत)। Play Store + F-Droid का मिला-जुला इंस्टॉल आपस में बात नहीं करता। |
| कुछ गड़बड़ हुई? | `peter.log` देखें; हर टर्न `~/.peter/traces.jsonl` में भी ट्रेस होता है। फ़ोन पर `android` फ़ोल्डर में `peter_android.log` देखें। |

## 9. ईमानदार सीमाएँ — भरोसा करने से पहले पढ़ें

- APK **असली फ़ोन पर अभी तक परखा नहीं गया है**।
- हॉटवर्ड मॉडल "peter pan" पर गलत ट्रिगर होता है और TTS आवाज़ों पर
  ट्रेन किया गया था, आपकी आवाज़ पर नहीं।
- भोजपुरी की अपनी TTS आवाज़ नहीं है (हिंदी आवाज़ रोमन भोजपुरी पढ़ती है)।
- संवेदनशील कामों के लिए वॉइस जाँच **प्रायोगिक** है — PIN ही असली
  सुरक्षा है।
- मैलवेयर स्कैन एक बुनियादी स्टैटिक जाँच है, **पूरा एंटीवायरस नहीं**।
- बैंक-SMS ऑटोपायलट सिर्फ़ एक कोड पाथ है, डिफ़ॉल्ट बंद है, और उसे
  बुलाने वाली कोई जगह नहीं है — उसे चालू करने से कुछ नहीं होता।
- फ़ॉल डिटेक्शन सिर्फ़ सिंथेटिक नमूनों पर एक प्रोटोटाइप है, कभी सुरक्षा
  का दावा नहीं।
- Peter फ़ोन को बंद या लॉक नहीं कर सकता (रूट नहीं है), और खुद से सोशल
  मीडिया पर पोस्ट, कॉल या भुगतान नहीं कर सकता — वह ऐप खोलता है और
  बटन आप दबाते हैं। वह आपका UPI PIN कभी नहीं छूता।
- रिमाइंडर और अलार्म सिर्फ़ तब बजते हैं जब Peter चल रहा हो — फ़ोन पर
  यह `android/README.md` में साफ़ लिखा है ("Reminders only fire while
  Peter is running. If you close Termux, the reminder is lost")।
  लैपटॉप पर शेड्यूलर रीस्टार्ट के बाद भी बना रहता है (जॉब्स
  `peter.db` में रहती हैं), इसलिए रीस्टार्ट से वे नहीं खोते।
- 6 GB RAM वाले फ़ोन पर 7B मॉडल संभव नहीं है; 1.5B मॉडल ही
  अनुशंसित है।
- पुराने git इतिहास (v3.8.0 तक) में अब भी उन दिनों के निजी मान हैं,
  जब रेपो सैनिटाइज़ होने से पहले पब्लिक हुआ था — मौजूदा फ़ाइलें साफ़
  करने से इतिहास नहीं बदलता।

## 10. अगले कदम

- पूरी कमांड सूची: `docs/commands.md` — हिंदी: `docs/hi/commands.md`
- हिंदी शुरुआती गाइड: `docs/hi/getting-started.md` (यही दस्तावेज़)
- अंग्रेज़ी शुरुआती गाइड: `docs/getting-started.md`
- फ़ोन गाइड: `android/README.md`
- Peter कैसे काम करता है: `docs/architecture.md`
- क्या बदला: `docs/CHANGELOG.md`
- आगे क्या आ रहा है: `PETER_4_ROADMAP.md` और `docs/v40-tracker.md`
- वेबसाइट मसौदा: `docs/website.md` · डेमो स्क्रिप्ट:
  `docs/demo-video-script.md` · प्रतिस्पर्धी तुलना:
  `docs/comparison.md` (v3.8.0 बनाम 4.0.0 तालिका
  `docs/comparison-v3.8-vs-4.0-historical.md` में सुरक्षित है)
- योगदान: `CONTRIBUTING.md`

---

*अनुवाद की सीमा: यह दस्तावेज़ `docs/getting-started.md` (v5.0.0) का
हिंदी अनुवाद है। डेवलपर गाइड (`docs/plugins/developer-guide.md`),
आर्किटेक्चर, सुरक्षा दस्तावेज़, प्लगइन दस्तावेज़, `android/README.md`
और `installer/windows/README.md` का हिंदी अनुवाद अभी नहीं हुआ है — वे
अंग्रेज़ी में ही उपलब्ध हैं।*

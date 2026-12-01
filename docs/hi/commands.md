# कमांड (Commands)

Peter जो भी वॉइस कमांड समझता है (लैपटॉप)। फ़ोन-ओनली कमांड
[android/README.md](../../android/README.md) में हैं।

> यह दस्तावेज़ अंग्रेज़ी `docs/commands.md` का हिंदी अनुवाद है। कमांड
> वाक्य (जो आप बोलते या टाइप करते हैं) अंग्रेज़ी/हिंदी में वैसे ही रखे
> गए हैं जैसे Peter उन्हें समझता है — उन्हें वैसे ही कहें। दाहिने
> कॉलम में बताया गया है कि हर कमांड क्या करता है।

| कहें / टाइप करें | क्या होता है |
|---|---|
| "Wikipedia APJ Abdul Kalam" | संक्षिप्त सार बोलता है |
| "Weather in Delhi" | अभी का मौसम बोलता है (कोई API key नहीं चाहिए) |
| "Tell me a joke" | एक प्रोग्रामिंग जोक सुनाता है |
| "Calculate 45 * 12" | जवाब बोलता है |
| "Take a note buy milk tomorrow" | तारीख़ और समय के साथ `notes.txt` में सहेजता है |
| "Take a screenshot" | स्क्रीनशॉट `screenshots/` में सहेजता है |
| "Volume up / volume down / mute" | सिस्टम वॉल्यूम बदलता है |
| "Lock the screen" | Windows लॉक करता है |
| "System status" | बैटरी, CPU और मेमोरी उपयोग बोलता है |
| "What is my IP address?" | पब्लिक IP पता बोलता है |
| "Shutdown" / "Restart" | पहले वॉइस से पुष्टि माँगता है, फिर करता है |
| "Set a timer for 5 minutes" | टाइमर शुरू करता है, खत्म होने पर बोलता है |
| "Set an alarm for 7 am" | किसी घड़ी के समय के लिए अलार्म, बजने पर बोलता है |
| "Good morning" / "Suprabhat" | समय, मौसम, खबरें, रिमाइंडर, आज की क्लास — एक साथ |
| "Morning briefing" | माँगने पर वही "good morning" ब्रीफ़िंग |
| "Gemini on" / "Gemini off" | वैकल्पिक Gemini AI फ़ॉलबैक चालू/बंद (key इसी डिवाइस पर रहती है) |
| "LLM on" / "LLM off" / "LLM status" | ऑन-डिवाइस LLM ब्रेन चालू/बंद, या जाँचें कि मॉडल डाउनलोड हुआ है या नहीं (एक बार ~1 GB डाउनलोड चाहिए, नीचे देखें) |
| "Mere notes me DBMS kya hai" | आपके अपने नोट्स, क्विज़ बैंक और फ़ाइलों से जवाब (सेकंड ब्रेन, सिर्फ़ लोकल) |
| "Rebuild my notes" | `~/peter-files/` में फ़ाइलें जोड़ने के बाद अपने नोट्स फिर से इंडेक्स करता है |
| "Offline mode on" / "Offline mode off" | ऑन-डिवाइस स्पीच पहचान (Vosk मॉडल चाहिए, नीचे देखें) |
| "Sync export" / "Sync import" | मेमोरी + रिमाइंडर फ़ोन पर ले जाने के लिए सिंक फ़ाइल सहेजें/लाएँ |
| "Latest news" | बड़ी सुर्खियाँ पढ़ता है (Google News RSS, कोई key नहीं) |
| "Convert 5 km to miles" / "Convert 100 USD to INR" | यूनिट / मुद्रा कनवर्टर (कोई key नहीं) |
| "Meaning of serendipity" | शब्दकोश परिभाषा (dictionaryapi.dev, कोई key नहीं) |
| "Motivate me" | एक प्रेरणादायक उद्धरण |
| "Samay kya hai?" / "Mausam kaisa hai?" | हिंदी कमांड भी चलते हैं (समय, मौसम, खोलो, ...) |
| "Mera naam kya hai?" / "Who am I?" | आपकी प्रोफ़ाइल से जवाब (`~/.peter/profile/knowledge.json`) |
| "Remember that my favourite colour is blue" | तथ्य सिखाता है (लोकल memory.json) |
| "What do you remember about me?" | याद करता है जो Peter को सिखाया गया |
| "What can you do?" | हर स्किल की सूची, उदाहरण के साथ |
| "Show my history" | आपके हाल के कमांड पढ़कर सुनाता है |
| "Remind me every day at 7 am to study" | रोज़ का रिमाइंडर (Peter चलते हुए बजेगा) |
| "Plan my day" / "Study plan" | डेडलाइन + आदतों से रोज़ की AI योजना (+ कैलेंडर सिर्फ़ अगर आपने ऑप्ट-इन किया हो) (Phase 6) |
| "Remind me to call Alex at 5 pm" / "Remind me to drink water in 30 minutes daily" | स्मार्ट रिमाइंडर — रीस्टार्ट के बाद भी रहता है, रोज़/हफ़्ते में दोहराता है, वॉइस से स्नूज़/पूर्ण (Phase 6) |
| "Snooze reminder 1 by 15" / "Mark reminder 1 done" | स्मार्ट रिमाइंडर स्नूज़ / पूरा करें (Phase 6) |
| "What are my routines" | आपकी दोहराई जाने वाली गतिविधियों से सीखे पैटर्न, भरोसे के साथ (Phase 6) |
| "What should I do next" | अगला काम, हर एक उस गतिविधि का हवाला देते हुए जिससे वह आया (Phase 6) |
| "Ask my notes about DBMS" | आपके अपने नोट्स से जवाब, हमेशा स्रोत फ़ाइल का हवाला (Phase 6) |
| "My goals" / "Add a goal read 12 books target 12 books" | लक्ष्य ट्रैकिंग, प्रगति + मील के पत्थर के साथ (Phase 6) |
| "Productivity report" | पिछले 7 दिन: पढ़ाई का समय, डेडलाइन, रिमाइंडर, आदतें, लक्ष्य (Phase 6) |
| "Performance analytics" / "Token usage" | देरी (mean/p50/p95) + एजेंट सफलता दर (पूर्ण / फ़ेल, स्पष्टीकरण वाले रन छोड़कर) + ट्रेस लॉग से सबसे ज़्यादा इस्तेमाल हुए टूल; टोकन सिर्फ़ उन टर्न से जिनमें वे दर्ज हुए, कभी अनुमान नहीं (Phase 7; सफलता दर Phase 8 में जोड़ी गई) |
| "List plugins" | इंस्टॉल किए प्लगइन, चालू/लोड स्थिति के साथ (Phase 7) |
| "Enable plugin hello-world" / "Disable plugin hello-world" | प्लगइन चालू/बंद करें (Phase 7) |
| "Install plugin from <path>" / "Remove plugin hello-world" | प्लगइन इंस्टॉल (पहले फिर से जाँच) / हटाएँ (Phase 7) |
| "List my agents" / "Run agent study-buddy what is the time" | उपयोगकर्ता-परिभाषित एजेंट सूची / चलाएँ (Phase 7) |
| "List workflows" / "Run workflow morning-briefing" | सहेजे वर्कफ़्लो सूची / चलाएँ; लिखने वाले कदमों के लिए "confirm" जोड़ें (Phase 7) |
| "List models" / "Select model local" | उपलब्ध AI मॉडल + चयन; क्लाउड के लिए ऑप्ट-इन + अपनी key चाहिए (Phase 7) |
| "Open file report" | Desktop / Documents / Downloads में फ़ाइल ढूँढकर खोलता है |
| "Analyse repo ~/projects/my-app" / "Review repo ~/projects/my-app" | डेवलपर और सुरक्षा एजेंट: रेपो आँकड़े, भाषाएँ, टेस्ट कवरेज, असुरक्षित-अनुमति स्कैन, सीक्रेट स्कैन (Phase 8; पाथ सिर्फ़ `$HOME` के अंदर, कभी `~/.peter` नहीं) |
| "Summarise log ~/peter-files/app.log" | लॉग विश्लेषण: श्रेणी के हिसाब से लाइन गिनती + संदिग्ध फ़्लैग (Phase 8) |
| "Scan file ~/Downloads/app.apk" | स्टैटिक फ़ाइल विश्लेषण — सीक्रेट पैटर्न, संदिग्ध शेल स्ट्रिंग, APK अनुमतियाँ (Phase 8; सिर्फ़ स्टैटिक, एंटीवायरस नहीं) |
| "Dockerfile ~/projects/my-app/Dockerfile" / "Docker images" | कंटेनर समीक्षा / लोकल इमेज सूची (Phase 8) |
| "Dev environment" | लोकल टूलचेन रिपोर्ट: भाषाएँ, कंपाइलर, Docker, git (Phase 8) |
| "Code snippet python hello" | एक छोटा स्टार्टर स्निपेट बनाता है (Phase 8) |
| "Play Tum Hi Ho" | अगर `~/Music` में है तो वहाँ से चलाता है, नहीं तो YouTube से |
| "Check my internet speed" | डाउनलोड स्पीड + पिंग (कोई key नहीं) |
| "Brightness 70%" / "Brightness up" | स्क्रीन ब्राइटनेस (सिर्फ़ Windows) |
| "Minimise window" / "Switch to Chrome" / "Close window" | विंडो प्रबंधन (सिर्फ़ Windows) |
| "List windows" / "Desktop status" | खुली विंडो की सूची / डेस्कटॉप कंट्रोल यहाँ क्या कर सकता है, उसकी रिपोर्ट (Phase 3) |
| "Focus window notes" / "Launch firefox" / "List processes" | डेस्कटॉप कंट्रोल — पहले आपकी पुष्टि चाहिए; हेडलेस मशीन "not available" साफ़ बताती है (Phase 3) |
| "Close window notes confirm" / "Kill process 1234 confirm" | विनाशकारी डेस्कटॉप काम — सिर्फ़ "confirm" के साथ (Phase 3) |
| "Describe screen" / "Propose actions for open my notes" | दृश्य समझ: विंडो टाइटल + स्क्रीनशॉट विवरण; सुरक्षित विंडो कभी नहीं पढ़ता, बंद/किल/पासवर्ड का प्रस्ताव कभी नहीं (Phase 3) |
| "Browser open example.com" / "Browser read" / "Browser find #heading" | ब्राउज़र ऑटोमेशन — Playwright इंस्टॉल हो तो असली हेडलेस Chromium, नहीं तो मॉक ड्राइवर (Phase 3) |
| "Browser click #save" / "Browser fill #name with Alex" | ब्राउज़र ऑटोमेशन — पहले आपकी पुष्टि चाहिए (Phase 3) |
| "Search files for notes" / "Content search mango" / "Ranked search mango" | `~/peter-files/` में फ़ाइल इंटेलिजेंस — रैंक वाली खोज स्थायी इंडेक्स इस्तेमाल करती है (Phase 3) |
| "Summarise file notes/todo.txt" / "Find duplicates" / "Index my files" | फ़ाइल सारांश, डुप्लिकेट पहचान, स्थायी इंडेक्स (Phase 3) |
| "Generate file hello.py" / "Patch file notes.txt replace old with new" / "Run tests" | कोडिंग एजेंट — सिर्फ़ `~/peter-files/` के अंदर लिखता/बदलता है, टेस्ट अनुमति-सूची वाले रनर से (Phase 3) |
| "Record task morning with time: what is the time" / "Replay task morning" / "List tasks" | टास्क ऑटोमेशन — रीप्ले हर लिखने वाले कदम पर पूछता है; उन्हें अनुमति देने के लिए "replay task morning confirm" कहें (Phase 3) |
| "Directions to Delhi" | Google Maps दिशा-निर्देश खोलता है |
| "Translate hello to Hindi" | अनुवाद (MyMemory, कोई key नहीं) |
| "Cricket score" | लाइव स्कोर (Cricinfo RSS, कोई key नहीं) |
| "Which Wi-Fi am I on?" | मौजूदा Wi-Fi नेटवर्क + सिग्नल (Windows) |
| "Change your voice" | इंस्टॉल की गई Windows आवाज़ें बदलता है |
| "Bhojpuri" / "Hindi" / "English" | जवाब की भाषा बदलें (भोजपुरी रोमन लिपि में है, हिंदी आवाज़ से पढ़ी जाती है) |
| "Kharcha 100 chai" | ₹100 का खर्च दर्ज करता है (सिर्फ़ लोकल) |
| "Aaj ka kharcha" / "Kharcha summary" | आज / इस महीने का खर्च |
| "Study mode" / "Padhai mode" | 25 मिनट का Pomodoro फोकस टाइमर + ब्रेक |
| "Assignment DBMS 10 December yaad rakhna" | डेडलाइन सहेजता है (ब्रीफ़िंग में दिखती है) |
| "Exam countdown" | सहेजी परीक्षा तारीख़ तक बचे दिन |
| "Call Mom" | संपर्क ढूँढकर नंबर दिखाता है (डायल करना सिर्फ़ फ़ोन पर) |
| "Piper voice" / "Normal voice" | प्राकृतिक हिंदी आवाज़ पर जाएँ / वापस आएँ |
| "Web dashboard" | सिर्फ़ पढ़ने वाला लोकल डैशबोर्ड शुरू करता है (127.0.0.1) |
| "Meri awaaz seekho" | संवेदनशील जाँच के लिए आपकी आवाज़ दर्ज करता है (प्रायोगिक) |
| "Meri train kahan hai" / "PNR status" | ट्रेन की स्थिति / PNR स्टेटस (मुफ़्त RailwayAPI key चाहिए, ऊपर देखें) |
| "My train PNR 1234567890" | आपका PNR लोकल-ओनली `my_train.json` में सहेजता है |
| "Mujhse DBMS ke sawal poocho" | क्विज़ मोड: एक-एक करके सवाल, स्कोर रखा जाता है |
| "Quiz banao Python" | अपना सवाल बैंक कैसे जोड़ें, बताता है |
| "Is photo me kya likha hai" | फ़ोटो में लिखा टेक्स्ट पढ़ता है (Tesseract चाहिए, ऊपर देखें) |
| "Translate karo" | पिछली फ़ोटो के टेक्स्ट का अनुवाद करता है |
| "Emergency" / "SOS" | फ़ोन: इमरजेंसी संपर्क को SMS + लाइव लोकेशन (लैपटॉप: बताता है कि इसके लिए फ़ोन चाहिए) |
| "Emergency contact Mom 9876543210" | इमरजेंसी संपर्क सहेजता है (सिर्फ़ लोकल) |
| "Roz subah 7 baje alarm" | रोज़ दोहराने वाला अलार्म (लोकल-ओनली `alarms.json`) |
| "Mere alarm dikhao" / "Alarm band karo 7 baje" | रोज़ के अलार्म देखें / रद्द करें |
| "5 minute baad phir yaad dilana" | अभी बजे रिमाइंडर/अलार्म को स्नूज़ करता है |
| "Habit exercise add karo" / "Aaj exercise ho gaya" | आदत ट्रैकर, स्ट्रीक के साथ (लोकल-ओनली `habits.json`) |
| "Meri streak dikhao" | हर आदत की मौजूदा स्ट्रीक |
| "Aaj ka diary" | आज की डायरी: खर्च + पढ़ाई + रिमाइंडर + आदतें + डेडलाइन |
| "Nudges band karo" / "Nudges on" | टाइमटेबल/डेडलाइन के सक्रिय संकेत (nudges) बंद/चालू |
| "Telegram on" / "Telegram off" | Telegram पर Peter (अलग BotFather बॉट चाहिए, ऊपर देखें) |
| "Mere kitne subscriber hain" | YouTube चैनल आँकड़े (मुफ़्त YouTube API key चाहिए, ऊपर देखें) |
| "Mere kitne email aaye" / "Email dikhao" | बिना पढ़े Gmail की गिनती / नवीनतम 3 (ऐप पासवर्ड चाहिए, ऊपर देखें) |
| "Battery saver on" / "Battery saver off" | वेक वर्ड + नज बंद, छोटे जवाब |
| "Aur batao" / "Usko yaad rakhna" / "Wahan ka mausam" | फॉलो-अप: पिछला सवाल दोहराएँ / पिछला विषय याद रखें / पिछले शहर का मौसम |
| "Find in my notes milk" | notes.txt में खोजता है |
| "Show dashboard" | HUD डैशबोर्ड विंडो खोलता है |
| "What is the capital of France?" | जब कोई स्किल मेल न खाए तो वेब (DuckDuckGo) से जवाब |
| "Stop" / "Bye" / "Good night" | Peter बंद हो जाता है |

## सेटिंग्स (Configuration)

आपकी सेटिंग्स आपकी लोकल प्रोफ़ाइल में रहती हैं: `config.example.json`
को `~/.peter/profile/config.json` में कॉपी करके संपादित करें (या उसे
प्रोजेक्ट फ़ाइलों के पास `config.json` के रूप में कॉपी करें — वह भी
सिर्फ़ लोकल है)। आप environment variables भी सेट कर सकते हैं:

| सेटिंग | `config.json` key | Environment variable |
|---|---|---|
| आपका नाम | `user_name` | `PETER_USER_NAME` |
| असिस्टेंट का नाम | `assistant_name` | `PETER_ASSISTANT_NAME` |
| बोलने की गति | `voice_rate` | `PETER_VOICE_RATE` |
| बोली की भाषा | `language` | `PETER_LANGUAGE` |
| डिफ़ॉल्ट शहर (मौसम) | `default_city` | `PETER_DEFAULT_CITY` |
| असली वॉइस पहचान (डिफ़ॉल्ट चालू) | `vad_enabled` | `PETER_VAD` |
| STT इंजन: `auto` (sherpa IndicConformer int8, Vosk फ़ॉलबैक) / `sherpa` / `vosk` / `sravaani` | `stt_engine` | `PETER_STT_ENGINE` |
| बिना वेक वर्ड के जारी रखना (ऑप्ट-इन, डिफ़ॉल्ट बंद) | `voice_continuation` | `PETER_VOICE_CONTINUATION` |
| दूसरे चरण की वेक-वर्ड जाँच (डिफ़ॉल्ट चालू) | `wake_verify` | `PETER_WAKE_VERIFY` |
| ऑफ़लाइन मोड (डिफ़ॉल्ट बंद) | `offline` | `PETER_OFFLINE` |
| Gemini फ़ॉलबैक (डिफ़ॉल्ट बंद) | `gemini_enabled` | `PETER_GEMINI` |
| ऑन-डिवाइस LLM ब्रेन (मॉडल डाउनलोड हो तो डिफ़ॉल्ट चालू) | `llm_enabled` | `PETER_LLM` |
| सेकंड-ब्रेन फ़ाइल फ़ोल्डर (डिफ़ॉल्ट `~/peter-files/`) | `peter_files_dir` | `PETER_FILES_DIR` |
| शुरू होने पर अपडेट जाँच (डिफ़ॉल्ट बंद — यह एक नेटवर्क कॉल है) | `update_check_on_startup` | `PETER_UPDATE_CHECK` |

## CLI कमांड (Phase 8)

`python main.py --check-update` — GitHub Releases में नया वर्शन जाँचता
है और 0 (अप-टू-डेट), 1 (अपडेट उपलब्ध है, या जाँच फ़ेल हुई — ऑफ़लाइन /
API त्रुटि), या 2 (जाँच ही नहीं चल पाई) के साथ बाहर निकलता है।
सिर्फ़ जाँच, कभी इंस्टॉल नहीं।

`python main.py beta submit <bug|feature|praise|other> "<text>"` —
बीटा फ़ीडबैक भेजें (`peter.db` में सहेजा जाता है, सिर्फ़ जब कोई असली
व्यक्ति भेजे)। `beta list` / `beta summary` उसे वापस पढ़ते हैं।

`python main.py failures list` / `failures seed` / `failures summary` /
`failures fix <id>` — सार्वजनिक फ़ेलियर ट्रैकर: सिर्फ़ असली फ़ेलियर,
पहले से दर्ज 7 के साथ शुरू। देखें `docs/beta-process.md`।

`python main.py backup create` / `backup list` / `backup verify <dir>` /
`backup restore <dir> confirm` — `peter.db` + प्रोफ़ाइल फ़ाइलों का
टाइमस्टैम्प वाला स्नैपशॉट, SHA-256 मेनिफ़ेस्ट के साथ; रीस्टोर पहले
जाँचता है और फ़ेल होने पर मना करता है। रीस्टोर से पहले Peter रोकें।

`python main.py run-supervised [-- <command>]` — क्रैश पर Peter को
फिर से शुरू करता है, बढ़ती देरी के साथ (अधिकतम 3 रीस्टार्ट);
`run-supervised crashes` क्रैश लॉग छापता है (`~/.peter/crashes.jsonl`)।

`python scripts/run_regression.py [--benchmark]` — एक कमांड में
रिग्रेशन: पूरा pytest सूट + 200-प्रॉम्प्ट ऑफ़लाइन eval गेट,
वैकल्पिक रूप से पब्लिक बेंचमार्क गेट (0.90 टास्क-सफलता सीमा)।

अन्य फ़्लैग: `python main.py --version` वर्शन छापता है,
`python main.py --config my-config.json` दूसरी कॉन्फ़िग फ़ाइल इस्तेमाल
करता है, `python main.py --offline` / `--gemini` / `--lang hi` उन
मोड को एक रन के लिए चालू करते हैं।

## वॉइस कमांड (Phase 4)

`python main.py voice status` — उपलब्ध STT बैकएंड, वेक-वर्ड की
ईमानदार नोट (शिप किया मॉडल आपकी आवाज़ पर रीट्रेन होने तक DO NOT SHIP),
भोजपुरी TTS की सच्चाई, और देरी के बजट छापता है।

`python main.py voice talk <wav> [--play]` — 16 kHz मोनो 16-बिट WAV
फ़ाइल से एक वॉइस टर्न चलाता है (चुपचाप रीसैंपल नहीं करता): STT →
एजेंट → बोला गया जवाब। क्या सुना, क्या जवाब मिला, कौन सी भाषा, और
हर चरण की देरी छापता है। `--play` जवाब का ऑडियो बजाता है।

`python main.py voice retrain --positives <dir> --negatives <dir>
[--model models/hey-peter.onnx] [--threshold 0.7]` — क्लिप फ़ोल्डरों
पर वेक-वर्ड मॉडल को जाँचता है और TPR / FAR / "peter pan"
गलत-ट्रिगर रिपोर्ट करता है, शिप सीमा के मुक़ाबले (TPR ≥ 0.90,
FAR ≤ 0.05, "peter pan" < 0.50)। रीट्रेन के लिए आपकी आवाज़ की
रिकॉर्डिंग चाहिए — देखें `docs/hotword-retrain-checklist.md`।

## ऑफ़लाइन मोड (Vosk, एक बार का सेटअप)

अंग्रेज़ी दस्तावेज़ `docs/commands.md` का यह खंड यहाँ संक्षेप में दिया
गया है: ऑफ़लाइन मोड के लिए `pip install vosk` करें और छोटा Vosk
मॉडल (~40 MB) `~/.peter/` में डाउनलोड करें, फिर `--offline` के साथ
चलाएँ। Hindi मॉडल `vosk-model-small-hi-0.22`, English
`vosk-model-small-en-us-0.15`। पूरी जानकारी हिंदी शुरुआती गाइड
`docs/hi/getting-started.md` के खंड 6 में है।

---

*अनुवाद की सीमा: यह दस्तावेज़ `docs/commands.md` का हिंदी अनुवाद है।
कमांड वाक्य वैसे ही रखे गए हैं जैसे Peter उन्हें समझता है। डेवलपर
गाइड, आर्किटेक्चर और सुरक्षा दस्तावेज़ों का हिंदी अनुवाद अभी नहीं हुआ
है — वे अंग्रेज़ी में ही उपलब्ध हैं।*

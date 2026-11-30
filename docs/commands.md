# Commands

Every voice command Peter understands (laptop). Phone-only commands are in [android/README.md](android/README.md).

| "Wikipedia APJ Abdul Kalam" | Speaks a short summary |
| "Weather in Delhi" | Speaks the current weather (no API key needed) |
| "Tell me a joke" | Tells a programming joke |
| "Calculate 45 * 12" | Speaks the answer |
| "Take a note buy milk tomorrow" | Saves it in `notes.txt` with date and time |
| "Take a screenshot" | Saves a screenshot in `screenshots/` |
| "Volume up / volume down / mute" | Changes the system volume |
| "Lock the screen" | Locks Windows |
| "System status" | Speaks battery, CPU and memory usage |
| "What is my IP address?" | Speaks the public IP address |
| "Shutdown" / "Restart" | Asks for voice confirmation first, then does it |
| "Set a timer for 5 minutes" | Starts a timer, speaks when it finishes |
| "Set an alarm for 7 am" | Alarm for a clock time, speaks when it fires |
| "Good morning" / "Suprabhat" | Time, weather, news, reminders, today's classes in one go |
| "Morning briefing" | Same as good morning, on demand |
| "Gemini on" / "Gemini off" | Turn the optional Gemini AI fallback on/off (key stays on this device) |
| "LLM on" / "LLM off" / "LLM status" | Turn the on-device LLM brain on/off, or check whether its model is downloaded (needs the one-time ~1 GB download, see below) |
| "Mere notes me DBMS kya hai" | Answer from your own notes, quiz banks and files (second brain, local only) |
| "Rebuild my notes" | Re-index your notes after adding files to `~/peter-files/` |
| "Offline mode on" / "Offline mode off" | On-device speech recognition (needs a Vosk model, see below) |
| "Sync export" / "Sync import" | Save/import a sync file to move memory + reminders to your phone |
| "Latest news" | Reads the top headlines (Google News RSS, no key) |
| "Convert 5 km to miles" / "Convert 100 USD to INR" | Unit / currency converter (no key) |
| "Meaning of serendipity" | Dictionary definition (dictionaryapi.dev, no key) |
| "Motivate me" | A motivational quote |
| "Samay kya hai?" / "Mausam kaisa hai?" | Hindi commands work too (samay, mausam, kholo, ...) |
| "Mera naam kya hai?" / "Who am I?" | Answers from your profile (`~/.peter/profile/knowledge.json`) |
| "Remember that my favourite colour is blue" | Teaches Peter a fact (local memory.json) |
| "What do you remember about me?" | Recalls what Peter was taught |
| "What can you do?" | Lists every skill with an example |
| "Show my history" | Reads back your recent commands |
| "Remind me every day at 7 am to study" | Daily reminder (fires while Peter runs) |
| "Open file report" | Finds and opens a file in Desktop / Documents / Downloads |
| "Play Tum Hi Ho" | Plays it from ~/Music if it is there, else YouTube |
| "Check my internet speed" | Download speed + ping (no key) |
| "Brightness 70%" / "Brightness up" | Screen brightness (Windows only) |
| "Minimise window" / "Switch to Chrome" / "Close window" | Window management (Windows only) |
| "List windows" / "Desktop status" | Lists open windows / reports what desktop control can do here (Phase 3) |
| "Focus window notes" / "Launch firefox" / "List processes" | Desktop control — needs your confirmation first; headless machines report "not available" honestly (Phase 3) |
| "Close window notes confirm" / "Kill process 1234 confirm" | Destructive desktop actions — only with "confirm" (Phase 3) |
| "Describe screen" / "Propose actions for open my notes" | Visual understanding: window titles + screenshot description; never reads secure windows, never proposes close/kill/password (Phase 3) |
| "Browser open example.com" / "Browser read" / "Browser find #heading" | Browser automation — real headless Chromium when Playwright is installed, else the mock driver (Phase 3) |
| "Browser click #save" / "Browser fill #name with Alex" | Browser automation — needs your confirmation first (Phase 3) |
| "Search files for notes" / "Content search mango" / "Ranked search mango" | File intelligence in `~/peter-files/` — ranked search uses the persistent index (Phase 3) |
| "Summarise file notes/todo.txt" / "Find duplicates" / "Index my files" | File summaries, duplicate detection, persistent index (Phase 3) |
| "Generate file hello.py" / "Patch file notes.txt replace old with new" / "Run tests" | Coding agent — writes/patches inside `~/peter-files/` only, tests via the allow-listed runner (Phase 3) |
| "Record task morning with time: what is the time" / "Replay task morning" / "List tasks" | Task automation — replay asks per write step; say "replay task morning confirm" to allow them (Phase 3) |
| "Directions to Delhi" | Opens Google Maps directions |
| "Translate hello to Hindi" | Translation (MyMemory, no key) |
| "Cricket score" | Live scores (Cricinfo RSS, no key) |
| "Which Wi-Fi am I on?" | Current Wi-Fi network + signal (Windows) |
| "Change your voice" | Cycles the installed Windows voices |
| "Bhojpuri" / "Hindi" / "English" | Switch reply language (Bhojpuri is Roman script, read by the Hindi voice) |
| "Kharcha 100 chai" | Records a 100-rupee expense (local only) |
| "Aaj ka kharcha" / "Kharcha summary" | Today's / this month's spending |
| "Study mode" / "Padhai mode" | 25-minute Pomodoro focus timer + break |
| "Assignment DBMS 10 December yaad rakhna" | Stores a deadline (briefing lists it) |
| "Exam countdown" | Days left to the stored exam date |
| "Call Mom" | Looks the contact up and shows the number (dialling is phone-only) |
| "Piper voice" / "Normal voice" | Switch to the natural Hindi voice / back |
| "Web dashboard" | Starts the read-only local dashboard (127.0.0.1) |
| "Meri awaaz seekho" | Enrolls your voice for speaker checks (EXPERIMENTAL) |
| "Meri train kahan hai" / "PNR status" | Train running / PNR status (needs a free RailwayAPI key, see above) |
| "My train PNR 1234567890" | Saves your PNR in local-only `my_train.json` |
| "Mujhse DBMS ke sawal poocho" | Quiz mode: questions one by one, score kept |
| "Quiz banao Python" | How to add your own question bank |
| "Is photo me kya likha hai" | Reads the text in a photo (needs Tesseract, see above) |
| "Translate karo" | Translates the last photo text |
| "Emergency" / "SOS" | Phone: SMS + live location to your emergency contact (laptop: explains it needs a phone) |
| "Emergency contact Mom 9876543210" | Saves the emergency contact (local only) |
| "Roz subah 7 baje alarm" | Daily recurring alarm (local-only `alarms.json`) |
| "Mere alarm dikhao" / "Alarm band karo 7 baje" | List / cancel daily alarms |
| "5 minute baad phir yaad dilana" | Snoozes the reminder/alarm that just fired |
| "Habit exercise add karo" / "Aaj exercise ho gaya" | Habit tracker with streaks (local-only `habits.json`) |
| "Meri streak dikhao" | Current streak of every habit |
| "Aaj ka diary" | Today's diary: expenses + study + reminders + habits + deadlines |
| "Nudges band karo" / "Nudges on" | Proactive timetable/deadline nudges off/on |
| "Telegram on" / "Telegram off" | Peter on Telegram (needs a separate BotFather bot, see above) |
| "Mere kitne subscriber hain" | YouTube channel stats (needs a free YouTube API key, see above) |
| "Mere kitne email aaye" / "Email dikhao" | Unread Gmail count / latest 3 (needs an app password, see above) |
| "Battery saver on" / "Battery saver off" | Wake word + nudges off, short replies |
| "Aur batao" / "Usko yaad rakhna" / "Wahan ka mausam" | Follow-ups: repeat the last question / remember the last topic / weather for the last city |
| "Find in my notes milk" | Searches notes.txt |
| "Show dashboard" | Opens the HUD dashboard window |
| "What is the capital of France?" | Answered from the web (DuckDuckGo) when no skill matches |
| "Stop" / "Bye" / "Good night" | Peter exits |

## Configuration

Your settings live in your local profile: copy
`config.example.json` to `~/.peter/profile/config.json` and edit it
(or copy it to `config.json` next to the project files — also local-only).
You can also set environment variables:

| Setting | `config.json` key | Environment variable |
|---|---|---|
| Your name | `user_name` | `PETER_USER_NAME` |
| Assistant's name | `assistant_name` | `PETER_ASSISTANT_NAME` |
| Speaking speed | `voice_rate` | `PETER_VOICE_RATE` |
| Speech language | `language` | `PETER_LANGUAGE` |
| Default city (weather) | `default_city` | `PETER_DEFAULT_CITY` |
| Real voice detection (default on) | `vad_enabled` | `PETER_VAD` |
| Offline mode (default off) | `offline` | `PETER_OFFLINE` |
| Gemini fallback (default off) | `gemini_enabled` | `PETER_GEMINI` |
| On-device LLM brain (default on when a model is downloaded) | `llm_enabled` | `PETER_LLM` |
| Second-brain files folder (default `~/peter-files/`) | `peter_files_dir` | `PETER_FILES_DIR` |

Other flags: `python main.py --version` prints the version, `python main.py --config my-config.json` uses a different config file, `python main.py --offline` / `--gemini` / `--lang hi` turn those modes on for one run.

## Offline mode (Vosk, one-time setup)


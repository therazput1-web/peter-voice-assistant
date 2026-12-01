# Peter — Offline Capabilities

Generated 2026-12-01T12:28:38.034190+00:00 from the live capability matrix in `peter/degradation.py` (`MATRIX` + `OFFLINE_FEATURES`). Every row below is computed from that matrix, not hand-written: re-running the generator updates this document when the code changes.

Summary: 12 features work offline, 1 degrade with a fallback, 1 need internet.

## Capabilities

| Capability | Available | Status | Requires | Fallback when unavailable |
|---|---|---|---|---|
| local_llm | True | ok | a downloaded GGUF model + llama-cpp-python | — |
| network | True | ok | internet access | — |
| microphone | False | degraded | a working microphone + SpeechRecognition/Vosk | Text mode — type commands instead of speaking. |
| tts | True | ok | pyttsx3 / Piper voice | — |
| wake_word | True | ok | OpenWakeWord + the hey-peter.onnx model | — |
| gemini | False | degraded | opt-in + the user's own Gemini API key | Local model / web search only. |

## Features

| Feature | Status | Requires | Missing | Fallback |
|---|---|---|---|---|
| time and date | works_offline | nothing (local only) | — | — |
| reminders | works_offline | nothing (local only) | — | — |
| expenses | works_offline | nothing (local only) | — | — |
| deadlines | works_offline | nothing (local only) | — | — |
| memory recall (stored facts) | works_offline | nothing (local only) | — | — |
| quiz and study mode | works_offline | nothing (local only) | — | — |
| local files and notes | works_offline | nothing (local only) | — | — |
| local LLM answers | works_offline | local_llm | — | — |
| voice input (speech recognition) | degraded | microphone | microphone | Text mode — type commands instead of speaking. |
| spoken replies (TTS) | works_offline | tts | — | — |
| wake word ('Hey Peter') | works_offline | wake_word | — | — |
| weather | works_offline | network | — | — |
| news and web search | works_offline | network | — | — |
| Gemini cloud answers | needs_internet | network, gemini | gemini | Local model / web search only. |

## How to regenerate

```python
from peter.degradation import offline_capability_report, render_offline_report
from pathlib import Path
Path('docs/offline-capabilities.md').write_text(
    render_offline_report(offline_capability_report()))
```

The test `tests/test_p9_health.py::test_offline_report_matches_live_matrix` regenerates the report and checks it matches the matrix.

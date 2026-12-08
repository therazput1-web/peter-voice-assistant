# Version support matrix (Phase 1, F1.21)

| Python | Status | Notes |
|---|---|---|
| 3.10 | Minimum (untested) | Declared minimum; the suite is not run on it. |
| 3.11 | **Supported** | Recommended for Windows laptops. |
| 3.12 | **Supported** | Used by CI and this repo's test runs. |
| 3.13 | Supported with patch | Needs `audioop-lts` + `standard-aifc` (CPython 3.13 removed `audioop`/`aifc`, which SpeechRecognition 3.10.4 still imports). SpeechRecognition 3.18.0 (pinned since Phase 1) no longer needs them. |
| 3.14 | Supported with patch | Same backports as 3.13. |

Rule of thumb: **3.11–3.12 supported, 3.13+ with patch** (see
`peter/versions.py`: `SUPPORTED`, `current_support()`, `is_supported()`).

## Dependency pins (Phase 1, F1.22)

Updated and verified green against the full suite in this round:

| Package | Before | Now |
|---|---|---|
| SpeechRecognition | 3.10.4 | 3.18.0 |
| pyttsx3 | 2.90 | 2.99 |
| pyjokes | 0.6.0 | 0.8.3 |
| requests | 2.31.0 | 2.34.2 |
| psutil | 5.9.8 | 7.2.2 |
| wikipedia | 1.4.0 | 1.4.0 (latest) |
| webrtcvad-wheels | — | 2.0.14.post1 (maintained fork of unmaintained webrtcvad 2.0.10; binary Windows wheels, no build tools) |

`requirements-dev.txt` now declares `numpy`, `pypdf`, `psutil` and
`requests` — a bare checkout could not run the suite green without them
(T-10). `argon2-cffi` is an optional `security` extra in `pyproject.toml`
(the PIN falls back to the stdlib scrypt KDF without it).

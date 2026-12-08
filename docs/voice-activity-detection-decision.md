# Voice-activity detection: webrtcvad replacement decision

- **Date:** 8 December 2026 (PETER 6.0 Phase 5, workstream 1).
- **Status:** DECIDED AND IMPLEMENTED — `webrtcvad` 2.0.10 replaced
  by `webrtcvad-wheels` 2.0.14.post1; the `setuptools<81` cap removed.
- **Held-out evaluation untouched:** 150/176 = 85.23% FINAL.
- **Evidence:** harness `~/workspace/peter-phase60-5/webrtcvad/compare_vad.py`,
  raw JSONs `old-webrtcvad.json`, `new-webrtcvad-wheels.json`,
  `silero.json`, `energy-fallback.json` in the same dir;
  scratch-venv logs `setuptools-scratch-test.log` (Phase 4) and the
  install proofs below.

## 1. The problem

Peter's continuous listening uses real voice-activity detection
(`peter/vad.py`: `VoiceActivityDetector`, backend `"webrtcvad"`),
falling back to an RMS-energy check when the package is absent.
The package was unmaintained `webrtcvad` 2.0.10 (last release 2017),
whose `webrtcvad.py` imports `pkg_resources` at line 1 — its only
use of it (`__version__ = pkg_resources.get_distribution(...).version`;
the real VAD is the compiled `_webrtcvad` C extension).

setuptools ≥ 81 removed `pkg_resources`, so `import webrtcvad`
fails with any modern setuptools. `requirements.txt` therefore
carried a load-bearing `setuptools<81` cap, which blocked two
setuptools CVE fixes (Phase 4 triage,
`~/workspace/peter-phase60-4/security/progress.md`):

| CVE | Fix version | Exposure |
|---|---|---|
| `PYSEC-2026-3447` / `CVE-2026-59890` / `GHSA-h35f-9h28-mq5c` | 83.0.0 | sdist-building only (`MANIFEST.in` exclusion bypass on macOS APFS via Unicode normalisation) |
| `GHSA-xmj3-9gf7-h52w` | 84.1.0 | Windows-only (wheel `.dist-info/namespace_packages.txt` path escape in the legacy install path) |

Both are build/install-time issues in paths Peter does not use for
distribution (no sdist published to PyPI, no attacker-supplied
wheels installed), so the residual risk was accepted in Phase 4 —
but the cap was the thing to fix durably, and this is that fix.

## 2. Candidates evaluated

### 2.1 webrtcvad-wheels 2.0.14.post1 — CHOSEN

Maintained fork of `wiseman/py-webrtcvad`
(`daanzu/py-webrtcvad-wheels`, PyPI `webrtcvad-wheels`).

- **Maintenance:** latest release 2.0.14.post1 on **2026-10-02**
  ("Packaging update; VAD behavior unchanged. Require Python 3.10+;
  support CPython 3.10–3.14 and PyPy 3.11"). Earlier: 2.0.12
  "Fix pkg_resources usage for Python 3.12+", 2.0.11 "Fix
  out-of-bounds memory read in WebRtcVad_FindMinimum", 2.0.13/2.0.14
  memory-leak fixes. The fork is alive (a release ~2 months before
  this decision), though its cadence is slow — it is a thin wrapper
  over stable C code, so slow is expected, not alarming.
- **Licence:** MIT wrapper over Google WebRTC code (BSD-style).
- **Dependencies:** none. Same `webrtcvad` import name, so no
  `peter/` code change and no test change to the backend assertion.
- **Install proof (scratch venvs, test venv never touched):**
  - Wheel install with setuptools **84.2.1** (≥ 81, no
    `pkg_resources`): `import webrtcvad` works,
    `__version__ == 2.0.14.post1`, silence frame → `False`.
    The installed `webrtcvad.py` uses `importlib.metadata` on
    Python 3.8+ and `pkg_resources` only as a fallback on older
    Pythons.
  - Source build (`pip install --no-binary :all:`) with setuptools
    84.2.1: builds and imports cleanly — this is the Termux-like
    path (see §2.1 phone note).
- **Wheels:** CPython 3.10–3.14, manylinux + musllinux
  x86_64/aarch64/ppc64le, macOS x86_64/arm64, Windows x86/x64
  (~17–96 kB each); sdist 187 kB with the C sources and a plain
  setuptools `setup.py` (no `pkg_resources` use).
- **Phone feasibility (Termux, 6 GB RAM):** Termux uses Bionic
  libc, so manylinux/musllinux wheels do NOT install there — the
  same as today (old webrtcvad had no wheels at all). The sdist
  build path is unchanged: `pip install` builds the C extension
  with clang, as the old package did. No regression, no
  improvement on phone. Python ≥ 3.10 is required; Termux ships
  3.13/3.14.
- **Measured accuracy/latency:** identical to 2.0.10 (see §3).

### 2.2 Silero VAD via sherpa-onnx 2.0.3 — MEASURED, REJECTED as the core replacement

- **What it is:** sherpa-onnx exposes `VoiceActivityDetector`
  with `SileroVadModelConfig` (verified constructible in the test
  venv: threshold 0.5, min_silence_duration 0.25,
  min_speech_duration 0.25, window_size 512). The model
  `silero_vad.onnx` (643,854 B) was downloaded from the
  `k2-fsa/sherpa-onnx` release tag `asr-models`
  (the `vad-models` tag and the old `snakers4/silero-vad`
  `files/` path both 404 now).
- **Measured accuracy:** genuinely better on noise — **0% false
  positives on white noise at all three levels**, where webrtcvad
  is 100% (see §3). It correctly rejects pure tones as non-speech
  (0/62) and detects real speech (0.64–0.86 speech fraction on
  the real WAVs). Latency 256 µs mean / 353 µs p95 per 32 ms
  window — ~60× webrtcvad's, but still real-time (0.26 ms per
  32 ms of audio, < 1% CPU).
- **Licence:** Silero VAD is MIT; sherpa-onnx is Apache 2.0.
- **Why rejected:** VAD is a core always-on path, and Silero
  would make it depend on **sherpa-onnx, which is NOT a declared
  dependency** (in neither `requirements.txt`,
  `requirements.lock` nor `android/requirements.txt`) plus a
  model download — a heavy new dependency (sherpa-onnx bundles
  onnxruntime + native libs, tens of MB) with **no
  Termux-installable build path** (it would need a cmake source
  build on the phone). The STT path already uses sherpa-onnx
  optionally, but that is an optional engine, not the always-on
  VAD. Accuracy alone does not justify that availability
  downgrade.
- **Recommended future:** consider Silero as an *optional*
  second VAD backend (e.g. when sherpa-onnx is already installed
  for STT), behind the same `VoiceActivityDetector` interface,
  with its own measured evaluation — not as a replacement.

### 2.3 silero-vad PyPI package (torch) — REJECTED without installing

Requires torch. Excluded by the phone constraint alone (6 GB
RAM, Termux; the torch wheel is ~800 MB+ with no Termux build),
so it was not installed or measured. A torch dependency for a
20 ms frame classifier is disproportionate on every platform.

### 2.4 Vendor a patched webrtcvad.py in-repo — FALLBACK ONLY

Feasible (`pkg_resources` is used only for `__version__`, so a
vendored copy using `importlib.metadata` would work), but
strictly worse than §2.1: the fork already ships the fix, with
wheels and a maintained release, while vendoring would fork the
C-extension build into the repo. Kept as the fallback if the
fork ever dies (e.g. no release for the next Python version).

## 3. Measured comparison

Harness: `compare_vad.py` (see header). All four runs use the
same fixtures: 2 s synthetic (silence, white noise σ=300/2000/9000,
440 Hz tone, 120 Hz vowel harmonics, 100 ms noise burst in
silence) + 12 real 16 kHz mono WAVs (6 Hindi, 6 Bhojpuri from
`evals/voice/audio/`). Numbers are speech-frame fractions
(speech frames / total frames).

| fixture | webrtcvad 2.0.10 (setuptools 80.10.2) | webrtcvad-wheels 2.0.14.post1 (setuptools 84.2.1) | Silero (sherpa-onnx 2.0.3) | RMS-energy fallback |
|---|---|---|---|---|
| silence 2 s | 6/100 (0.060) | 6/100 (0.060) | 0/62 (0.000) | 0/100 (0.000) |
| noise quiet σ=300 | 100/100 (1.000) | 100/100 (1.000) | 0/62 (0.000) | 0/100 (0.000) |
| noise mid σ=2000 | 100/100 (1.000) | 100/100 (1.000) | 0/62 (0.000) | 100/100 (1.000) |
| noise loud σ=9000 | 100/100 (1.000) | 100/100 (1.000) | 0/62 (0.000) | 100/100 (1.000) |
| tone 440 Hz | 100/100 (1.000) | 100/100 (1.000) | 0/62 (0.000) | 100/100 (1.000) |
| vowel 120 Hz | 100/100 (1.000) | 100/100 (1.000) | 0/62 (0.000) | 100/100 (1.000) |
| burst 100 ms | 15/100 (0.150) | 15/100 (0.150) | 0/62 (0.000) | 5/100 (0.050) |
| real Hindi (6 WAVs) | 0.838–0.917 | 0.838–0.917 | 0.659–0.838 | 0.629–0.761 |
| real Bhojpuri (6 WAVs) | 0.853–0.932 | 0.853–0.932 | 0.643–0.864 | 0.647–0.781 |
| latency mean / p95 | 4.5 / 4.4 µs per 20 ms frame | 4.2 / 4.2 µs per 20 ms frame | 256 / 353 µs per 32 ms window | 29 / 43 µs per 20 ms frame |

**Headline: per-frame agreement old vs fork is 1931/1931 = 100.00%,
0 differing frames, across every fixture.** The fork is
behaviour-identical, not merely similar.

Notes on the numbers (all observed, not assumed):

- The 6 silence false positives are frames 0–5 — the first 120 ms
  after `Vad()` creation (filter warm-up), identical in both
  packages. The burst adds frames 50–58 (burst at 1.0 s + 4
  trailing frames), identical in both.
- webrtcvad flags white noise as speech at every level (100%) —
  a known weakness of the statistical detector; it is the same
  in both packages, so the swap changes nothing here. Silero
  rejects it entirely, which is the one real accuracy gap left
  open (see §2.2 future work).
- Silero's 0/62 on tones is correct behaviour, not a harness bug:
  a pure tone is not speech, and the pipeline is proven working
  because it detects real speech in the same run. Its lower
  speech fractions on real WAVs (0.64–0.86 vs webrtcvad's
  0.85–0.93) come from its 32 ms windows and its
  min_speech/min_silence hysteresis, not from missing speech.
- The RMS-energy fallback is worse than real VAD on real speech
  (0.63–0.78) but better than webrtcvad on quiet noise (0%).
  It is unchanged and stays as the fallback.

## 4. What changed (8 Dec 2026)

- `requirements.txt`: `webrtcvad==2.0.10` →
  `webrtcvad-wheels==2.0.14.post1`; `setuptools<81` cap removed;
  comments rewritten with the evidence.
- `android/requirements.txt`: same pin swap.
- `requirements.lock`: regenerated with the documented pip-compile
  command (constraints from the 2 Dec lock minus webrtcvad and
  setuptools). **66 pins** (was 67): the pin diff is exactly
  `webrtcvad → webrtcvad-wheels 2.0.14.post1` (67 hashes: all
  wheels + sdist) and setuptools dropped; all other 65 pins
  byte-identical. setuptools is no longer pinned because it is
  not in the requirements closure any more.
- `installer/windows/build_installer.py`: the webrtcvad skip is
  removed — `webrtcvad-wheels` ships binary Windows wheels, so
  the installer now installs real VAD instead of leaving Windows
  on the RMS fallback. `requirements-install.txt` is now a plain
  staged copy; `install_deps.bat` text updated.
- User-facing strings: `pip install webrtcvad` →
  `pip install webrtcvad-wheels` in `peter/vad.py`,
  `peter/speech.py`, `peter/strings.py` (English, Hindi,
  Bhojpuri), `android/peter_android.py`,
  `android/pa_core/strings_data.py` — the old package name would
  install the broken package.
- Tests: `tests/test_p2_installer.py` (skip → keep),
  `tests/test_p7_docs.py` (pin regex + no-build-tools assertion),
  `tests/test_supply_chain.py` (66 pins, swap-note test, setuptools
  drift entry removed). No `peter/` behaviour changed: same
  `webrtcvad` import name, same backend string `"webrtcvad"`,
  same RMS fallback.
- Docs: README, `docs/getting-started.md`,
  `docs/hi/getting-started.md`, `docs/architecture.md`,
  `docs/beta-recruitment-pack.md`, `docs/version-support.md`,
  `docs/website.md`, `docs/windows-test-checklist.md`,
  `docs/upgrade.md`, `docs/reproducible-builds.md`,
  `installer/windows/README.md`, `installer/windows/BUILD.md`;
  `docs/independent-audit-brief.md` §7.9 (new Phase 5 note).

## 5. Verification

- pip-audit 2.10.1 (test venv, 8 Dec 2026): `requirements.txt`
  (24 deps) **0 findings**; `requirements-dev.txt` (64 deps)
  **0 findings**. Both setuptools CVEs are CLOSED.
  Raw: `~/workspace/peter-phase60-5/webrtcvad/pip-audit-new.json`
  (+ `pip-audit-dev-new.json`).
- VAD tests against the wheels package: `tests/voice/test_vad.py`,
  `tests/test_vad.py`, `tests/voice/test_voice_realtime.py`
  (and the Android VAD test) run in a scratch venv with
  `webrtcvad-wheels==2.0.14.post1` + setuptools 84.2.1 —
  see the Phase 5 checkpoint for the counts.
- Ruff (CI scope `ruff check peter/ main.py tests/ evals/`): clean.
- mypy (`mypy peter/ main.py`, 268 source files): 0 errors.
- Registry: 77 agent tools; function-calling 34 — unchanged.
- Full suite: run centrally by the coordinator (the shared test
  venv still has old webrtcvad 2.0.10 + setuptools 80.10.2
  installed deliberately, so the VAD tests keep running against
  the old package — behaviour proven identical, 1931/1931
  frames — and setuptools is no longer a lock pin, so nothing
  compares it; see `tests/test_supply_chain.py`).

## 6. Recommended next steps

1. **Upgrade the shared test venv** to `webrtcvad-wheels`
   (uninstall old `webrtcvad` first — both provide the same
   top-level module — then install the wheels package) and
   upgrade its setuptools past 81, so CI-local runs exercise the
   shipped combination. Do it when no parallel workstream is
   mid-run; the swap itself needs no code change.
2. **Silero as an optional backend** (§2.2): if sherpa-onnx is
   already installed for STT, offer Silero VAD as an opt-in
   backend — it is measurably better on noise. Needs its own
   evaluation (threshold tuning, Hindi/Bhojpuri speech) before
   it can be a default.
3. **Watch the fork:** if `webrtcvad-wheels` has no release for a
   future Python version, fall back to §2.4 (vendor a patched
  `webrtcvad.py`) rather than re-pinning setuptools.

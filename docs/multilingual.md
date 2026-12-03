# Multilingual voice: measured results (PETER 5.0, Phase 3, tasks 3.9/3.10)

Date: 2 Dec 2026. All numbers below were measured on this VM on that
day, with the models and voices listed per row. Nothing in this file
is a human listening test — none was done — and nothing here is a
real-world accuracy claim: every STT number is a **synthetic proxy**
(clean TTS audio rendered from text, recognised by a model, no
noise, no real voice). Real-speaker accuracy still needs recordings
from native speakers (owner: user recruits — see §7).

## 1. Results table

| Language | STT engine | STT model | Mean WER | Exact | Mean CER | Mean RTF | TTS voice | TTS synthesised |
|---|---|---|---|---|---|---|---|---|
| Hindi | Vosk (offline) | vosk-model-small-hi-0.22 (~40 MB) | **0.067** | 11/15 | 0.039 | 2.06 | Piper hi_IN-pratham-medium | 15/15 |
| Hinglish (Roman) | Vosk (offline) | same Hindi model | **0.094** after fix (0.613 before) | 6/8 after (0/8 before) | — | — | Piper hi_IN-pratham-medium (+ transliteration) | 8/8 both modes |
| Bhojpuri | Vosk (offline) | same Hindi model (fallback) | **0.391** | 2/24 | 0.187 | 2.83 | **none** — Hindi voice fallback, labelled | 24/24 (Hindi voice) |
| Marathi | Sherpa IndicConformer | indicconformer-mr.int8.onnx (~659 MB) | **0.042** | 11/12 | 0.008 | 2.39 | Piper mr_IN-google-medium | 12/12 |
| Tamil | Sherpa IndicConformer | indicconformer-ta.int8.onnx (~659 MB) | **0.222** | 6/12 | 0.036 | 2.40 | Piper ta_IN-rasa_female-medium (community) | 12/12 |
| Bengali | Sherpa IndicConformer | indicconformer-bn.int8.onnx (~659 MB) | **0.097** | 9/12 | 0.023 | 2.47 | Piper bn_BD-google-medium | 12/12 |

Reading notes:

* **Hindi/Bhojpuri/Hinglish use Vosk; mr/ta/bn use IndicConformer.**
  The engines differ, so do NOT rank Hindi against Marathi by WER —
  the Hindi number is the small Vosk model, the Marathi number is
  the 600M-parameter IndicConformer. (For reference, the earlier
  Sherpa Hindi number was WER 0.033 on the same 15-phrase set;
  the Vosk number 0.067 is the price of the small offline model.)
* **RTF is 2.0–2.8 everywhere on this VM** — every engine here
  decodes at roughly half to one-third real time on 1.5 shared
  CPUs. That is a VM measurement, not a phone measurement; the
  phone (6 GB RAM, more cores) will differ, and nobody has
  measured it there yet.
* **Tamil WER 0.222 overstates the errors.** Its mean CER is only
  0.036: the Tamil model mostly gets the characters right and
  drops word boundaries ("எப்படிிருக்கிறது",
  "டைமர்வைை", "பெயர்ராம்"). The two genuine word errors are
  "நேரம்"→"நேர" and "எங்கே"→"எங்கு". WER is reported as measured;
  CER is reported alongside so the boundary artefact is visible.
* **Bhojpuri is the weakest, and the reason is structural:**
  there is no Bhojpuri STT model and no Bhojpuri TTS voice, so
  Bhojpuri text is rendered by a Hindi voice and recognised by a
  Hindi model. The Hindi model systematically "Hindi-fies"
  Bhojpuri words (see §4).
* **TTS "synthesised" means audio was produced** with sane
  duration (0.9–3.0 s per phrase) and RMS (2,900–7,700). It is
  NOT a listening test. Intelligibility is proxied by the
  independent STT model recovering the words at the reported WER.

Phrase sets (all 12 phrases mirror the same everyday assistant
commands, so languages are comparable in content, if not in
engine): `evals/voice/hindi_phrases_expanded.json` (15),
`bhojpuri_phrases.json` (24), `marathi_phrases.json` (12),
`tamil_phrases.json` (12), `bengali_phrases.json` (12),
`hinglish_roundtrip.json` (8). Results JSONs sit next to them;
audio WAVs under `evals/voice/audio/`.

## 2. Hindi — Vosk, measured

Run: `evals/voice/measure_stt_vosk.py --sets hindi`
(`evals/voice/hindi_stt_vosk_results.json`).

* Mean WER **0.067**, exact 11/15, mean RTF 2.06. Synthesiser:
  local Piper Hindi voice.
* All 4 errors are single-word substitutions by the small model:
  कहाँ→कहां, गर्मी→कमी, छुट्टी→छोटी, सुनाओ→सुना. Nothing in the
  errors points at a Peter bug — they are the small model's known
  confusion set (anusvara/chandrabindu, short-vowel neighbours,
  verb endings).
* This is the offline path Peter actually ships
  (`peter/offline.py` + `vosk-model-small-hi-0.22`). The earlier
  Sherpa Hindi number (WER 0.033, 1 Dec 2026) used a different
  engine and is not comparable.

## 3. Hinglish — the measured defect and the fix

Run: `evals/voice/eval_hinglish_roundtrip.py`
(`evals/voice/hinglish_roundtrip_results.json`).

**The defect (measured, 2 Dec 2026).** The Piper Hindi voice
phonemises Latin text with English-ish rules, so Roman Hinglish
came out wrong. Round trip (Hindi voice → Vosk Hindi model,
WER against the Devanagari reference):

| Phrase | Before (raw Roman) | After (transliterated) |
|---|---|---|
| time batao | 0.500 — "टाइम वार्ता" | 0.000 — "टाइम बताओ" |
| alarm lagao 7 baje | 0.750 — "नीलाम लागत सात बेड" | 0.500 — "पलामू लगाव सात बजे" |
| aaj ki tareekh batao | 1.000 — "आधे वार्ता" | 0.000 — "आज की तारीख बताओ" |
| समय क्या है, time batao | 0.200 — "समय क्या है टाइम बता" | 0.000 — "समय क्या है टाइम बताओ" |
| kal meri pariksha hai | 1.000 — "काल में ही पातशाह" | 0.000 — "कल मेरी परीक्षा है" |
| mujhe ek timer lagana hai | 0.600 — "मध्य एकता में लगाना है" | 0.000 — "मुझे एक टाइमर लगाना है" |
| mera phone kahan hai | 0.250 — "मेरा फोन कहानी है" | 0.250 — "मेरा फोन कहा है" |
| aaj ka mausam kaisa hai | 0.600 — "आदि का मौसम का सहाय" | 0.000 — "आज का मौसम कैसा है" |

Mean WER **0.613 → 0.094**, exact **0/8 → 6/8**.

**The fix (voice layer only, `peter/piper_tts.py`).**
`roman_hindi_to_devanagari()` transliterates Roman-script Hindi
words to Devanagari before the Hindi voice speaks; `PiperSpeaker`
applies it for `hi`/`bho` voices only (the English voice is
untouched). It is a wordlist (~150 everyday words, harvested from
`evals/voice/codemixed_turns.json` plus common Hindi/Bhojpuri
words) plus a rule-based syllable transliterator (consonant
clusters, anusvara rules, word-final "a" → आ, "ri" → ृ before
"sh", retroflex ष/ण after ृ, digits 0–20/round tens → Hindi
words). URLs, emails and mixed letter+digit tokens pass through
untouched. Documented limits: "kaise" reads as Hindi कैसे (the
Bhojpuri कइसे loses — same Roman spelling, Hindi wins); the
rules are a heuristic, not a full transliterator.

**Remaining errors are Vosk's, not the fix's.** After
transliteration the audio contains the right words; Vosk still
mishears अलार्म as "पलामू" (h02) and कहाँ as "कहा" (h07, the
same कहाँ/कहां confusion as the Hindi set). Single-phrase Vosk
results also vary a little run to run (h02's "before" reading
differed between the ad-hoc probe and this harness); the mean
over 8 phrases is the measurement.

The text-level code-mixed eval (`evals/voice/eval_codemixed.py`,
26 turns, routing 26/26) is unchanged by this work — it measures
the text path, not voice, and the router belongs to another
worker. This fix is the voice side only.

## 4. Bhojpuri — Vosk, measured (proxy)

Run: `evals/voice/measure_stt_vosk.py --sets bhojpuri`
(`evals/voice/bhojpuri_stt_vosk_results.json`).

* Mean WER **0.391**, exact 2/24, mean RTF 2.83. (Sherpa
  IndicConformer measured 0.296 on the same set on 1 Dec 2026 —
  different engine, same story: Bhojpuri words are the errors.)
* Error pattern — the Hindi model rewrites Bhojpuri words as
  Hindi ones: रउरा→रोड़ा / "रघुराज का भाई", तोहर→"तो हर" / "हर",
  कहवाँ→कहवा, हमार→हमारे, आईब→"का भाई", लिहनी→"लेने",
  गाँव→"गांव … डूबा". Two phrases were exact ("हमार नाम राम बा",
  "समय का बा") — the ones whose words are shared with Hindi.
* This is a synthetic proxy twice over (Hindi voice, Hindi
  model). It is not Bhojpuri speech and not a Bhojpuri benchmark.

## 5. Bhojpuri TTS — verdict: NOT AVAILABLE

Re-verified 2 Dec 2026 (evening, PETER 6.0 Phase 1). No real
(verified) Bhojpuri TTS voice exists for Peter. Evidence,
checked today:

* **Piper: no Bhojpuri voice.** Piper's official voice list
  (`rhasspy/piper` `VOICES.md`, fetched 2 Dec 2026, HTTP 200,
  309 lines) contains no `bho` entry at all — zero matches for
  "bho"; the Indic coverage there is hi_IN / ml_IN / ne_NP
  only. The only Piper voice installed locally
  (`~/.peter/piper/`) is `hi_IN-pratham-medium.onnx` (Hindi) —
  no `bho` voice file exists on the device. The canonical
  `rhasspy/piper-voices` dataset repo itself still returns
  HTTP 401 from the Hugging Face API (same as 2 Dec morning),
  and its file endpoint `.../resolve/main/voices.json` is
  HTTP 401 too, so the voice list could not be re-enumerated
  from the source — the catalogue evidence above is from the
  published voice list (which is the same source the voices
  resolve from).
* **eSpeak NG: no Bhojpuri.** No `bho` language/voice data in
  espeak-ng's data (checked against the published data listing).
* **Meta MMS-TTS `facebook/mms-tts-bho`: HTTP 401 again today**
  (2 Dec 2026 evening), while the sibling `facebook/mms-tts-hin`
  returns HTTP 200. Still gated / removed / never published
  under that name — same as 30 Nov, 1 Dec and 2 Dec morning.
* **Best remaining lead, still unverified:**
  `Harshil748/VoiceAPI-Models` (MIT, public, HTTP 200 — still
  live today) holds `bho_male/checkpoint_200000.pth` and
  `bho_female/checkpoint_340000.pth` (+ config.json each) —
  **~998 MB per checkpoint**, 0 downloads last month, repo
  flagged "files scanned as suspicious" (18 files, as reported
  1 Dec). It was NOT downloaded and NOT listened to. A 1 GB
  VITS checkpoint with no listening test is not a verified voice.

**Re-verified 2 Dec 2026 (late evening, PETER 6.0 Phase 2,
Worker D) — lead CONFIRMED as real Bhojpuri TTS models, still
NOT a verified voice.** Checked without downloading any
checkpoint:

* **Repo is live, public, not gated.** Hugging Face API
  (`huggingface.co/api/models/Harshil748/VoiceAPI-Models`,
  fetched 2 Dec 2026): `pipeline_tag: text-to-speech`, tags
  include `bho`, `language` list includes `bho`,
  `gated: false`, `license: mit`, last modified 2025-12-04,
  0 downloads, 2 likes. Repo total ~8 GB.
* **Two Bhojpuri checkpoints exist and resolve.**
  `bho_female/checkpoint_340000.pth` (997,764,677 bytes) and
  `bho_male/checkpoint_200000.pth` (997,766,981 bytes); a HEAD
  request on each returns HTTP 302 to the Hugging Face CDN
  (publicly resolvable). Neither was downloaded.
* **Both are Coqui TTS VITS models trained as Bhojpuri.**
  `bho_female/config.json` (8,034 bytes, read in full):
  `"model": "vits"`, `run_name: "vits_Bhojpuri_Female_30hrs"`,
  Devanagari character set, dataset manifest
  `../manifests/Bhojpuri_Female/30hrs.tsv`, test sentence
  tagged `Bhojpuri_Female` / `bh`. `bho_male/config.json`:
  same shape, `run_name: "vits_Bhojpuri_Male_30hrs"`,
  manifest `../manifests/Bhojpuri_Male/30hrs.tsv`. Sample
  rate 22050 Hz.
* **README claims Bhojpuri (female ✅, male ✅, Devanagari)**
  and credits the models to SYSPIN IISc SPIRE Lab pre-trained
  VITS models; repo README: code MIT, models CC BY 4.0. A
  hosted inference Space exists
  (`harshil748-voiceapi.hf.space`, root returns HTTP 200); its
  `Get_Inference` endpoint was NOT tested.
* **Caveats, read from the file list:** the `bho_*` folders
  contain only `config.json`, `README.md` (licence header
  only) and the checkpoint — no `chars.txt`, `jit_infer.py`
  or `extra.py`, unlike the sibling voices — so loading needs
  the Coqui TTS library with the config, not Piper. The
  training manifests referenced in the configs are NOT in the
  repo, so the "30 hrs" training-data claim cannot be checked
  from the repo. No audio samples in the repo to listen to.

**Verdict: lead confirmed — the repo contains two Bhojpuri
VITS TTS checkpoints (male + female). Still needs: download
(~998 MB each) + load test + fluent-speaker listening check.**
The listening check remains unverifiable by an agent and stays
open either way, so the item stays MISSING until a human
fluent speaker judges real sentences.

* **Dead leads re-checked today (2 Dec 2026, late evening):**
  Piper `VOICES.md` (fetched from `rhasspy/piper` master,
  44,563 bytes) still has **zero** matches for "bho"
  (case-insensitive); Indic coverage still hi_IN (pratham,
  priyamvada), ml_IN (arjun, meera), ne_NP (chitwan, google)
  only. MMS-TTS `facebook/mms-tts-bho` still **HTTP 401**;
  control `facebook/mms-tts-hin` still **HTTP 200**.

Item stays MISSING as a verified voice. The unblock path is
now narrower: download one confirmed checkpoint (~998 MB) +
load test + a fluent Bhojpuri speaker judging real sentences
— and that last part cannot be verified by an agent, so it
must be a human check.

**Fallback (implemented, honest).** Bhojpuri replies are spoken
with the Hindi Piper voice, labelled as a fallback everywhere it
matters:

* `peter/voice/bhojpuri.py` already had `BhojpuriSpeaker` with
  the `fallback-hindi-voice` label and the disclosure sentence —
  unchanged by this task.
* **Fixed in this task (`peter/speech.py`):** `Speaker` used to
  map every non-Hindi config language to the *English* voice, so
  a Bhojpuri reply was read aloud as English — the worst of the
  three options. It now maps `bho` → Hindi voice and records
  `last_tts_voice_label = "piper-hi-fallback-for-bho"`. The gTTS
  fallback path makes the same `bho` → `hi` choice.
* `peter/piper_tts.py` now exposes `tts_voice_for_language()`:
  `bho` → `hi_IN-pratham-medium` with `fallback: True` and a
  note saying so in plain words, so no caller can present the
  fallback as a native voice.

Unblock path: download + load-test a confirmed checkpoint,
then the fluent-speaker listening check. Until then the item
stays MISSING, and the fallback stays labelled.

## 6. Marathi, Tamil, Bengali — each measured independently

Run: `evals/voice/measure_stt_indic.py`
(`marathi/tamil/bengali_stt_indic_results.json`).

**Vosk: no model for any of the three.** Checked 2 Dec 2026 on
alphacephei.com/vosk/models — the page lists small models for
gu/te/hi/en/etc. and full models for many languages, but no
mr/ta/bn entry at all (small or full). There is no Vosk number
for these languages, and none is invented here.

**What was used instead (per language, independently):**

| Language | STT model | TTS voice (source) |
|---|---|---|
| Marathi | IndicConformer 600M int8 `indicconformer-mr.int8.onnx` (~659 MB) | Piper `mr_IN-google-medium` — official Piper voice |
| Tamil | IndicConformer 600M int8 `indicconformer-ta.int8.onnx` (~659 MB) | Piper `ta_IN-rasa_female-medium` — community voice (tinisoft, CC-BY-4.0, AI4Bharat Rasa data); Piper ships no official Tamil voice |
| Bengali | IndicConformer 600M int8 `indicconformer-bn.int8.onnx` (~659 MB) | Piper `bn_BD-google-medium` — official Piper voice |

Models live in `~/.peter/models/indicconformer-{mr,ta,bn}-int8/`
(each with the shared `tokens.txt` and a `model.int8-matmul.onnx`
symlink so `peter/voice/stt.py` finds them); voices in
`~/.peter/piper/`. None of it is in the repo.

**Results.**

* **Marathi — WER 0.042, exact 11/12, CER 0.008.** The one
  error is a TTS pacing merge: "पाच मिनिटांचा टायमर लाव" →
  "पाच मिनिटांचा टायमटला" ("टायमर लाव" run together). For
  context, the IndicConformer model card's own WER for Marathi
  is 11.5% on synthetic medical dialogues — a model-card number,
  not measured here; this run measured 4.2% on everyday
  commands. (One phrase, "वेळ किती आहे", was misheard as
  "पे किती आहे" in a one-off smoke test but exact in the full
  run — single-phrase IndicConformer results vary a little run
  to run; the full-run mean is the measurement.)
* **Tamil — WER 0.222, exact 6/12, CER 0.036.** See §1: mostly
  word-boundary merges, two genuine word errors. The community
  Tamil voice synthesised all 12 phrases (0.9–2.1 s, RMS
  4,800–7,700). Third-party context (not measured here):
  the indic-tiny-tts-tamil benchmark reports CER 5.70% for the
  Jeyaram-K Piper Tamil voices and 4.57% for MMS-TTS Tamil on
  FLORES-200 — different models, different test, quoted only as
  context.
* **Bengali — WER 0.097, exact 9/12, CER 0.023.** Errors are
  small near-misses: an inserted "কি", "বলো"→"বল",
  "মিনিটের"→"মিনিটে". Model-card WER for Bengali is 16.6%
  (same caveat as Marathi); this run measured 9.7% on everyday
  commands.

**TTS intelligibility check (stated, not claimed as listening).**
For each language: the voice produced audio for 12/12 phrases
with sane durations/RMS, and the independent STT model
recovered the words at the WER above. No human listened to any
of it. That is the check that was done; a listening test is
still owed (§7).

## 7. What a real speaker test still needs

None of the numbers above involved a real human voice or a real
human ear. What is still owed, and who owns it:

1. **Recordings from native speakers** (owner: user recruits) —
   Hindi, Hinglish, Bhojpuri, Marathi, Tamil, Bengali: short
   everyday commands read aloud, then recognised by the same
   engines. That replaces every synthetic proxy in this file
   with a real measurement.
2. **Listening tests by fluent speakers** (owner: user recruits)
   — the same sentences through each Piper voice, judged for
   naturalness and correct pronunciation. In particular: the
   Tamil community voice, the Marathi/Bengali Google voices, the
   transliterated Hinglish output, and the Bhojpuri Hindi-voice
   fallback.
3. **Bhojpuri voice unblock** — a downloadable checkpoint
   (Harshil748 VITS is the lead) judged by a fluent Bhojpuri
   speaker before anything ships.
4. **Phone measurement** — RTF and accuracy on the actual phone,
   not this VM (1.5 shared CPUs, RTF 2.0–2.8 here).

## 8. Files changed (this task)

* `peter/piper_tts.py` — `VOICE_NAMES` gains mr/bn/ta (+ bho →
  Hindi fallback, labelled); `tts_voice_for_language()`;
  `roman_hindi_to_devanagari()` + `_transliterate_word()` and
  the `_prepare_text()` hook in `PiperSpeaker` (hi/bho only).
* `peter/speech.py` — `Speaker._piper_speaker()` maps `bho` →
  Hindi voice (was: English); `last_tts_voice_label` records the
  voice actually used; `_speak_gtts()` maps `bho` → `hi`.
* `peter/offline.py` — `VOSK_MODEL_DIRS` per-language registry,
  `find_model(lang=...)`, `vosk_model_available()`;
  `VOSK_NO_OWN_MODEL_LANGS = ("mr", "ta", "bn", "bho")`;
  duplicate `hi` entry removed from `MODEL_DIR_NAMES`.
* `evals/voice/marathi_phrases.json`, `tamil_phrases.json`,
  `bengali_phrases.json` — new 12-phrase sets (native script +
  transliteration + gloss).
* `evals/voice/hinglish_roundtrip.json` — new 8-phrase Roman
  Hinglish set (Roman text + Devanagari reference).
* `evals/voice/measure_stt_vosk.py` — new: Hindi + Bhojpuri
  through the real Vosk model.
* `evals/voice/measure_stt_indic.py` — new: mr/ta/bn through
  their own IndicConformer models + Piper voices.
* `evals/voice/eval_hinglish_roundtrip.py` — new: before/after
  Hinglish round trip.
* `evals/voice/*_results.json` + `evals/voice/audio/` — new
  results and WAVs for all runs above.
* `docs/multilingual.md` — this file.
* `tests/test_multilingual.py` — new: transliteration (wordlist
  + rules + passthrough), voice mapping, Vosk registry
  (hermetic), phrase-set schemas, results integrity, Hindi
  voice + Bhojpuri-config speaker tests (skipped honestly when
  the voice is absent).

Deliberately NOT touched (other workers own them):
`peter/router.py`, `peter/skills.py`, `peter/hinglish.py`,
`peter/agent.py`, `peter/function_calling.py`, `peter/tools/`,
`peter/voice/languages.py` — note for the coordinator: that
registry still lists mr/ta/bn as "groundwork" (not downloaded
or measured); after this task they are downloaded AND measured,
so the registry entries are now stale and need a follow-up edit
by whoever owns that file. Nothing was pushed and no git
commands were run (working copy is not a git repo).

## 9. How to re-run

```sh
# Hindi + Bhojpuri through Vosk (needs vosk-model-small-hi-0.22
# in ~/.peter and the Piper Hindi voice):
python evals/voice/measure_stt_vosk.py [--sets hindi|bhojpuri|both]
# Marathi / Tamil / Bengali, each independently (needs the
# ~659 MB IndicConformer model + Piper voice per language):
python evals/voice/measure_stt_indic.py [--langs mr|ta|bn|all]
# Hinglish round trip, before/after the transliteration fix:
python evals/voice/eval_hinglish_roundtrip.py
# Tests (voice-dependent tests skip honestly without the voices):
python -m pytest tests/test_multilingual.py -q
```

Test results (2 Dec 2026): `tests/test_multilingual.py` —
49 passed, 1 skipped (the English-voice test skips honestly:
the English Piper voice is a download candidate, not installed
— see below).

Regression check on neighbouring suites (same day): `ruff
check` passes on every file changed here. `tests/test_p4_voices.py`
passes in full. Three pre-existing failures were found in the
neighbouring suites and verified NOT to be caused by this task:

* `tests/test_offline.py::test_find_model_finds_a_model_dir` and
  `test_offline_recognizer_unavailable_without_model` — both
  assume no Vosk model is installed in `~/.peter`; this VM has
  the real Hindi model installed, so `find_model` falls back to
  it. Re-running the assertions against a reconstruction of the
  ORIGINAL `find_model` fails identically — pre-existing,
  environmental.
* `tests/test_voice_stt.py::test_real_sherpa_engine_transcribes_clean_hindi`
  — the transcript is exactly right ("समय क्या है"); only the
  500 ms decode budget fails (2,196 ms on this VM's 1.5 shared
  CPUs; this task's own measurements show RTF ~2.4 for the same
  engine). Pre-existing, environmental: nothing in this task
  touches `peter/voice/stt.py` or the engine.
* `tests/voice/test_p4_voices.py::test_piper_ssml_break_adds_real_silence`
  is flaky: it failed once (2,325 ms vs the 2,300 ms bound) and
  passed on re-runs, while the identical test in
  `tests/test_p4_voices.py` passed 4/4. Root cause measured:
  Piper synthesis duration jitters ±5–8% per call on identical
  input (e.g. "Namaste aap" rendered as 2,0224 / 2,0992 / 2,0736
  frames in one process), so subtracting two syntheses to measure
  a 2 s break is inherently marginal. This task's transliteration
  does not cause the jitter (it is deterministic text mapping),
  but Roman fixtures now render as Devanagari, which jitters
  slightly more, so the flake rate may be marginally higher.
  Follow-up for the coordinator (this task does not own those
  test files): widen the tolerance, or measure the silence
  directly from the waveform instead of subtracting two
  syntheses.

Note on the English voice: `en_US-lessac-medium` was downloaded
as a control for the Hinglish comparison (the English voice reads
Roman Hindi far worse than the Hindi voice does) and then
REMOVED again, because the repo's own tests assert it is not
installed. The Marathi/Bengali/Tamil voices stay installed —
they violate no existing test's assumptions.

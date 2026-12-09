# Kokoro-82M TTS candidate evaluation for PETER

- **Date:** 9 December 2026
- **Phase:** PETER 6.0, Phase 6 workstream
- **Status:** Research only — **NOT adopted**. No code, `requirements.txt`, or licence was changed.
- **Scope:** Published data only. No model was downloaded, installed, or run. No measurement in this document was taken on PETER hardware or on the phone; every number is either a cited published figure or an explicitly labelled estimate/unknown.
- **Baseline for comparison:** Phase 5 verified suite — 4,535 passed + 2 known Vosk failures + 15 skipped of 4,552; 77 agent tools; 34 function-calling tools. Remote head `22ef427c`.

## Verdict

**DEFER — do not adopt now.**

Kokoro-82M is a legitimate, permissively licensed, CPU-friendly TTS model, and its ONNX form is in principle phone-sized. But for PETER's actual need — a Hindi-first voice assistant — the published evidence is weak where it matters most: all four Hindi voices carry the official project's lowest-mid grade (C), no published Hindi listening evaluation or MOS score was found, there is no Bhojpuri voice at all, and there is no published on-device (Android/Termux) measurement for PETER's stack. Adopting it now would trade a known-working Piper Hindi voice for an unproven one, plus a new dependency stack, on paper alone.

What would change this: a Hindi listening test by a fluent speaker (required in any case), a real on-device RAM/latency measurement under Termux on the Galaxy A15, and confirmation that `kokoro-onnx` + `onnxruntime` install and run under Termux Python 3.14. See §7.

## 1. Facts table (published data only)

| Fact | Value | Source (accessed 8–9 Dec 2026) |
|---|---|---|
| Model | Kokoro-82M, v1.0 | Official model card, `hexgrad/Kokoro-82M`, Hugging Face |
| Author | hexgrad (independent developer) | Official model card; ai-opensource.com model page |
| Parameters | 82M | Official model card |
| Architecture | StyleTTS 2 (Li et al., arXiv:2306.07691) + ISTFTNet vocoder (arXiv:2203.02395); decoder-only, no diffusion | Official model card ("Model Facts") |
| Release | v1.0 published **27 Jan 2025** (v0.19: 25 Dec 2024) | Official model card release table |
| On-disk size, PyTorch | `kokoro-v1_0.pth` ≈ **327–330 MB** (FP32) | ai-opensource.com ("327 MB PyTorch checkpoint"); korvid research doc ("~310 MB fp32") — small disagreement between secondary sources; use ≈310–330 MB |
| On-disk size, ONNX | `kokoro-v1.0.onnx` ≈ **310 MB** (FP32); FP16 ≈ **169 MB**; INT8 ≈ **86–88 MB** | korvid research (2026-08-20); onnx-community mirror via PageEcho (`model_q8f16.onnx` 86.0 MB, published 2026-12-08) |
| On-disk size, GGUF | F16 156 MB; Q8_0 135 MB (recommended by that converter) | cstr/kokoro-82m-GGUF README (accessed 8 Dec 2026) |
| Voice packs | 54 voices (v1.0); per-language `.pt` files in `hexgrad/Kokoro-82M/voices`; ONNX bundle `voices-v1.0.bin` ≈ **27–29 MB** | Official model card; korvid research; PageEcho mirror (voices 28.7 MB) |
| Output | 24 kHz mono audio | Official model card usage example; GGUF README |
| Max context | ≈500 phoneme tokens per pass (practical guidance: 100–200 tokens per chunk) | onnx-community mirror README; myvoiceclones voice guide |
| Languages (v1.0) | **8**: American English, British English, Spanish, French, **Hindi**, Italian, Japanese, Brazilian Portuguese, Mandarin Chinese (the card counts the two English accents as one language; some secondary pages list 10 counting Korean — see note below) | Official model card release table ("8 & 54"); freakyjolly guide (checked Nov 2026) |
| Hindi voices | **4** (2 female, 2 male): `hf_alpha`, `hf_beta` (F); `hm_omega`, `hm_psi` (M); language code `h` | myvoiceclones Kokoro voices page (checked 1 Dec 2026); YourAIVoice credits page (updated 24 Sep 2026) |
| Official Hindi voice grades | **All four Hindi voices graded C** | myvoiceclones (quoting official `VOICES.md`, checked 1 Dec 2026); YourAIVoice credits (same grades) |
| Bhojpuri | **Not supported** — no Bhojpuri voice or language code | Language list above; no `bho` entry in any published voice list found |
| Licence — weights | **Apache-2.0** | Official model card; HF metadata (`license: apache-2.0`) on all mirrors |
| Licence — inference code | MIT (Spaces demo code adapted from StyleTTS 2) | geneing/Kokoro HF Space description |
| Licence — G2P dependency | **espeak-ng is GPLv3** (stated on the model card's own licence notes) | geneing/Kokoro ("GPLv3 dependency in espeak-ng") |
| Training data | "A few hundred hours" of permissive/non-copyrighted audio (public domain, Apache/MIT-licensed, synthetic audio from closed TTS providers); <100 h for v0.19; includes CC BY data: Koniwa `tnc` <1 h (CC BY 3.0), SIWIS <11 h (CC BY 4.0) | Official model card ("Training Details", "Creative Commons Attribution") |
| Training cost | ≈ **$1,000** for 1,000 A100-80GB hours | Official model card |
| TTS Spaces Arena | v0.19 was ranked #1 in the TTS Spaces Arena (Jan 2025) | geneing/Kokoro |
| Demo | Hosted demo at `hf.co/spaces/hexgrad/Kokoro-TTS` | Official model card |

**Note on language count:** the official card says 8 languages / 54 voices. Some 2026 review pages list 10 languages including Korean; no Korean voice appears in the official v1.0 voice list as reported by the voice-grade sources. Treat "8 languages" as the official figure and the "10" as unverified secondary reporting.

**Note on size disagreement:** secondary sources quote the FP32 checkpoint as 310 MB (korvid) vs 327 MB (ai-opensource.com). Both are secondary; the difference does not change any conclusion. The ONNX INT8 figure (86–88 MB) is consistent across two sources.

## 2. Hindi-quality evidence — what exists, and what does not

**What exists:**

- **Official voice grades (the strongest Hindi-specific evidence found).** The project's own `VOICES.md` grades each voice on training-data quality and quantity (target quality + training duration bands: 10–100 h, 1–10 h, 10–100 min, 1–10 min). All four Hindi voices are graded **C** — mid-tier. For comparison, the best American English voices are graded A (`af_heart`) and A− (`af_bella`); French `ff_siwis` is B−; Japanese best is C+; all eight Mandarin voices are D. The grades estimate training data, not listener pleasantness, but they are the project's own admission that Hindi training data is thin. (Sources: myvoiceclones, checked 1 Dec 2026; YourAIVoice credits, updated 24 Sep 2026 — both quote the official list.)
- **Language support confirmation.** Multiple independent guides confirm Hindi is a supported language with `lang_code='h'` and four voices (freakyjolly, checked Nov 2026; terryl.in blog, Dec 2026).
- **General quality claims (English-led).** A 45-day review (Jan–Mar 2026, reviewnexa) scores Kokoro 9/10 clarity, 8.5/10 naturalness, 9.5/10 consistency — but its testing was audiobooks/podcasts/AI content workflows, overwhelmingly English; it gives no Hindi-specific score. A hands-on multi-language test (terryl.in, Dec 2026) checked everyday lines in 5 languages with Whisper/Qwen3-ASR round-trip and found Kokoro "fine for everyday lines" but skipping/mispronouncing English words in mixed-language lines (0/20 fully correct for mixed Chinese–English); Hindi was **not** among the languages it tested line-by-line.
- **Hosted demo exists** (`hf.co/spaces/hexgrad/Kokoro-TTS`) where Hindi samples can be heard — but no published Hindi demo evaluation was found.

**What does NOT exist (searched 8–9 Dec 2026):**

- **No published Hindi MOS, intelligibility, or WER score.** No Hindi-specific benchmark, ASR round-trip, or listening-test result was found in the model card, `EVAL.md` references, reviews, or community write-ups consulted.
- **No published Hindi listening test by a fluent speaker.** Nothing found.
- **No Hinglish (Roman-script Hindi / code-mixed) evidence.** Nothing found; mixed-language lines are a known weak point in the one multi-language test that exists (see above), and PETER's users speak Hinglish — this is a gap, not a neutral.
- **No Bhojpuri.** Nothing to evaluate.

**Honest summary:** the only Hindi-specific published signal is the official C grade on all four voices — i.e. "thin training data, mid-tier expected quality". Everything else is English-led evidence that does not transfer to Hindi. A Hindi listening test by a fluent speaker is an open, human requirement; it has not been done and must not be claimed.

## 3. Phone fit (Galaxy A15, 6 GB RAM, Termux)

**No measurement exists for PETER's stack.** No published on-device measurement of Kokoro under Termux on Android was found. Everything below is an estimate built from published desktop/server figures plus one Android data point from a different runtime. Do not treat any of it as a measurement.

| Variant | Disk (model + voices) | Published RAM after loading | Hardware that figure came from |
|---|---|---|---|
| ONNX FP32 | ≈310 + ≈28 MB | ≈540 MB | Desktop/server CPU (korvid research, Aug 2026) |
| ONNX FP16 | ≈169 + ≈28 MB | ≈280 MB | Desktop/server CPU (korvid research, Aug 2026) |
| ONNX INT8 (q8) | ≈86–88 + ≈28 MB | ≈170 MB | Desktop/server CPU (korvid research, Aug 2026) |
| ONNX (Flutter plugin) | ≈170 MB model | ≈510 MB | **Android**, Flutter `neural_tts` package (pub.dev) — native ONNX Runtime, not Termux Python |

**Reading of the estimates:**

- **Disk is not the problem.** Even the FP32 ONNX build (~340 MB with voices) is small next to PETER's existing on-device models (Qwen2.5-1.5B ≈1 GB; Sherpa IndicConformer int8 ≈659 MB per language). The INT8 build (~115 MB total) is smaller than one Sherpa model.
- **RAM is probably survivable, but unproven.** The A15 has 6 GB; the LLM takes ≈1 GB when loaded. A q8 Kokoro at ≈170 MB (desktop figure) would fit easily; the only published Android figure (≈510 MB, Flutter plugin) would also fit if TTS does not run concurrently with the LLM at peak — but PETER's real peak is LLM + STT + TTS together, and no published figure covers that combination. **Unknown.**
- **CPU speed on the A15 is unknown.** Published CPU figures: near-real-time on Apple Silicon M1–M4; RTF 0.57 on a 4-core Intel Xeon (AutoShorts benchmark reference, Jun 2026); 4.8× real-time on a Raspberry Pi 5 for fp16 (korvid) — i.e. ~5 s of compute per 1 s of audio on a Pi 5, which is slow but usable for short replies. The A15's SoC (MediaTek Helio G99, 2× Cortex-A76 + 6× A55) is weaker per-core than a Pi 5's Cortex-A76 cluster at similar clocks, so Pi-5-class or worse latency should be assumed until measured. PETER already has a known latency sensitivity: Piper first audio misses 300 ms even warm (533–783 ms) on the dev VM (Phase 4 notes). Kokoro's cold-start load time on desktop is ≈1.0 s (q8) to ≈2.2 s (fp16) — on the phone it will be worse. **Unknown; must be measured on-device.**
- **Python-version blocker (unverified, needs a check).** Termux on the phone runs Python 3.14 (PETER memory: voice failed on Termux Python 3.14). The official `kokoro` package 0.9.4 supports Python 3.10–3.12 only (NOT 3.13+); `kokoro-onnx` supports 3.10–3.13 (PyPI `<3.14`). Neither is confirmed working on Python 3.14. This alone could block the phone path until verified.
- **What a real measurement needs:** the A15 with Termux, Python 3.14, `onnxruntime` + `kokoro-onnx` installed (wheel availability for Termux/aarch64 unverified — see §4), the INT8 ONNX model + one Hindi voice, and a script timing cold start, per-utterance latency, peak RSS during synthesis, and peak RSS with the LLM + Vosk loaded alongside. None of that was done here.

## 4. Dependency cost

Two routes exist. Only the ONNX route is remotely plausible for the phone; the PyTorch route is listed for completeness.

### Route A — official `kokoro` (PyTorch). NOT recommended for PETER.

| Item | Cost |
|---|---|
| `kokoro>=0.9.4` | The package itself; depends on `huggingface-hub`, `loguru`, `misaki[en]`, `numpy`, `torch`, `transformers` |
| `torch` | **≈2 GB installed** (CPU build) — by far the heaviest cost; the research doc calls it out explicitly. On a 6 GB phone under Termux this is prohibitive alongside a 1 GB LLM |
| `misaki[en]` (+ `misaki[ja]` etc. for other languages) | G2P engine; pulls `spacy` and `phonemizer-fork` |
| `transformers` | Heavy transitive dependency (hundreds of MB) |
| System: `espeak-ng` | Required for out-of-dictionary fallback and some non-English languages (`apt install espeak-ng`; Termux: `pkg install espeak-ng` — availability unverified here) |
| Python | 3.10–3.12 only; **not 3.13+** — conflicts with Termux Python 3.14 |
| Licences | `kokoro` package licence: **unknown — not verified in this session** (do not assume); `misaki`: unknown — not verified; `torch`: BSD-style; `espeak-ng`: **GPL-3.0** |

### Route B — `kokoro-onnx` (ONNX Runtime). The only plausible route.

| Item | Cost |
|---|---|
| `kokoro-onnx` (reported latest 0.5.0, Jan 2026; 0.4.9 was latest 18 Nov 2025) | Wrapper, MIT licence (per AutoShorts research, Jun 2026) |
| `onnxruntime>=1.20.1` | CPU inference; wheel size **not verified in this session** (unknown — must be checked; the AiPBX docs quote ≈150 MB for an ONNX Runtime + numpy + normalisers runtime on a server, which is indicative only) |
| `numpy>=2.0.2` | Already a PETER dependency (no new cost) |
| `phonemizer-fork>=3.3.2` | G2P; licence **unknown — not verified in this session** |
| `espeakng-loader>=0.2.4` | Bundles espeak-ng data so no system install is needed on desktop; whether its bundled native library works under Termux/aarch64 is **unknown — not verified** |
| `soundfile` | Already the standard WAV writer; small |
| `colorlog>=6.9.0` | Small logging dependency |
| Python | 3.10–3.13 (PyPI `<3.14`) — **Termux Python 3.14 compatibility unverified** |
| Model files | INT8 ONNX ≈86–88 MB + voices ≈28 MB (one-time download; offline after) |
| Licences | Model weights Apache-2.0; wrapper MIT; **espeak-ng (GPL-3.0) is inside the G2P path either way** — same GPL component PETER already uses via Piper, so no *new* licence family, but the `phonemizer-fork` and `espeakng-loader` licences still need a check before adoption |

**Net new vs today's `requirements.txt`:** today's file already lists `onnxruntime` as a commented-out optional dependency (for speaker verification), so ONNX Runtime itself is not a new idea for PETER — but it is not currently installed, and `kokoro-onnx`, `phonemizer-fork`, `espeakng-loader`, `colorlog` would be four genuinely new packages, plus ~115 MB of model files, plus a new TTS code path (`peter/piper_tts.py` has a Piper-specific layer that would need a Kokoro equivalent). None of this was changed; this is an inventory only.

**Termux unknowns (all must be verified before any adoption decision):** whether `onnxruntime` ships a working wheel for Termux Python 3.14/aarch64 (or must be built from source — a heavy build), whether `espeakng-loader`'s bundled library loads on Android, and whether `kokoro-onnx` itself installs cleanly on 3.14.

## 5. Comparison with the current Piper setup

| Dimension | Piper (current, PETER) | Kokoro-82M (candidate) |
|---|---|---|
| Hindi voice | `hi_IN-pratham-medium`, **validated in-VM**; Hindi TTS 15/15 on the multilingual suite (`docs/multilingual.md`); Hinglish 8/8 after transliteration fix | 4 Hindi voices, all officially graded **C**; **no published Hindi quality score; no listening test** |
| Bhojpuri | None (no `bho` voice; labelled Hindi fallback — known gap, B4) | None either — **no advantage** |
| Engine size | Per-voice ONNX ≈15 M params; voice file ≈63 MB | 82 M params; INT8 ONNX ≈86 MB + voices ≈28 MB — same order of magnitude |
| Runtime deps | `piper-tts` (commented optional in `requirements.txt`) + system `espeak-ng` | `kokoro-onnx` + `onnxruntime` + `phonemizer-fork` + `espeakng-loader` — **more moving parts** |
| Latency (measured) | First audio 533–783 ms warm on dev VM; misses the 300 ms bar (Phase 4, 1 Dec 2026) — a known, measured weakness | Cold start ≈1.0 s (q8) desktop; **no PETER measurement at all**; Pi 5 fp16 is 4.8× real-time — likely slower than Piper on weak CPUs |
| Voice choice | Fixed single voice by design | 54 built-in voices, mixable — more choice, but also more surface (wrong `lang_code` ⇒ garbled pronunciation; documented failure mode) |
| Streaming | Segment-by-segment in PETER | Segment-by-segment possible (landscape doc notes this) — no advantage proven |
| Maintenance | Original `rhasspy/piper` **archived 6 Oct 2025**; active fork `OHF-Voice/piper1-gpl` (last commit 11 Nov 2026) | Single-author project (hexgrad), no company behind it; v1.0 is Jan 2025 and the ecosystem (wrappers, ONNX exports) is community-maintained — **maintenance risk is comparable, not clearly better** |
| Licence (engine) | **GPL-3.0-or-later** since the move to `OHF-Voice/piper1-gpl` (old repo was MIT). Noted here only; the licence review is a separate workstream (landscape doc G-T3) | Weights **Apache-2.0** (permissive — a genuine advantage for a public MIT-licensed repo); but the G2P path still pulls in **GPL-3.0 espeak-ng**, so the stack is not GPL-free |
| Licence (voices) | Per-voice dataset licences; Piper grants none | Apache-2.0 (weights + voices) — cleaner |
| Offline | Fully offline after one-time download | Fully offline after one-time download — tie |

**Bottom line of the comparison:** Kokoro's real advantages over Piper are (a) a permissive Apache-2.0 weight licence vs Piper's GPL-3.0 engine, and (b) a wider voice catalogue. Neither advantage touches PETER's actual pain points: Hindi quality is *less* proven, not more; Bhojpuri is missing in both; latency is unmeasured and plausibly worse on the phone; and the dependency stack is heavier. The licence advantage is real but is a distribution question, not a quality question — and the Piper licence review is a separate workstream that must not be pre-judged here.

## 6. Recommendation: DEFER

**Do not adopt Kokoro-82M as a PETER TTS engine now.**

Reasons, in order:

1. **Hindi is the product, and Hindi is Kokoro's weakest published link.** All four Hindi voices are officially graded C (thin training data). No Hindi MOS, intelligibility score, or fluent-speaker listening test exists in the published record. PETER's current Piper Hindi voice is measured (15/15 multilingual suite) — replacing a measured voice with an unmeasured one on paper alone would violate the project's own "do not adopt on paper alone" rule (landscape doc, G-T2).
2. **No Bhojpuri.** It solves none of the known Bhojpuri gap (B4).
3. **No on-device evidence.** No Termux/Android measurement exists; the phone Python is 3.14 while the packages support ≤3.13; `onnxruntime`/`espeakng-loader` wheel availability under Termux is unverified. The phone path could fail at install time.
4. **Heavier dependency stack for an unproven gain.** Four new packages plus ~115 MB of models, against a Piper setup that already works.
5. **Latency risk.** The only weak-CPU figure (Pi 5, 4.8× real-time) suggests Kokoro may be slower than Piper where PETER already misses its latency bar.

This is a **defer**, not a reject: the model is small, permissively licensed, genuinely CPU-runnable, and its ONNX INT8 form is phone-sized on paper. If the evidence in §7 arrives and is good, it becomes a credible second engine — most plausibly as an *optional* English-voice engine first (where its A-graded voices are strong), with Hindi only after a listening test passes.

## 7. What evidence would change the recommendation

In order of importance; each is a concrete, checkable item:

1. **Hindi listening test by a fluent speaker (human, required).** 10–20 Hindi + Hinglish sentences through `hf_alpha`/`hm_omega` (or all four voices), scored for intelligibility and naturalness against the current Piper Hindi voice on the same sentences. Pass bar to be set before the test (suggest: at least as intelligible as Piper, no systematic mispronunciation of common Hindi words). Cannot be done by an agent — needs a human listener.
2. **On-device measurement on the Galaxy A15 under Termux.** Install `kokoro-onnx` + INT8 model; measure cold-start time, per-utterance latency, and peak RSS for TTS alone and with the LLM + Vosk loaded. Pass bar: fits in the 6 GB budget with the LLM resident and first-audio latency no worse than Piper's measured 533–783 ms.
3. **Install verification on Termux Python 3.14.** Confirm `onnxruntime`, `kokoro-onnx`, `phonemizer-fork`, `espeakng-loader` install and import under Python 3.14/aarch64 — or record the exact failure.
4. **Licence check of the wrapper stack.** Confirm the licences of `kokoro-onnx`, `phonemizer-fork`, and `espeakng-loader` from their own PyPI/GitHub pages (not verified in this session).
5. **Hinglish spot-check.** Same listening test, Roman-script Hinglish sentences — PETER's real input mix.
6. **(Optional, English only)** If Hindi fails but English passes, re-scope the candidate as an optional English voice engine and re-evaluate on that narrower claim.

## 8. Sources

All sources accessed 8–9 Dec 2026. Secondary sources are labelled as such; where a secondary source quotes the official project, that is noted.

- Official model card — `hexgrad/Kokoro-82M`, Hugging Face. https://huggingface.co/hexgrad/Kokoro-82M (releases, architecture, training data, licences, demo link).
- Official inference library — `hexgrad/kokoro`, GitHub. https://github.com/hexgrad/kokoro (usage, `pip install kokoro>=0.9.4`, espeak-ng requirement).
- Kokoro Space description — `geneing/Kokoro`, Hugging Face. https://huggingface.co/geneing/Kokoro (licences incl. "GPLv3 dependency in espeak-ng", TTS Arena #1, training details).
- GGUF conversion README — `cstr/kokoro-82m-GGUF`, Hugging Face. https://huggingface.co/cstr/kokoro-82m-GGUF/blob/main/README.md (architecture table, file sizes, ASR round-trip method).
- ONNX mirror — `PageEcho/Kokoro-82M-v1.0-ONNX`, Hugging Face (mirror of `onnx-community/Kokoro-82M-v1.0-ONNX`, published 2026-12-08). https://huggingface.co/PageEcho/Kokoro-82M-v1.0-ONNX (86.0 MB q8f16 model, 28.7 MB voices, 55 voice packs).
- Kokoro voices guide — myvoiceclones.com. https://myvoiceclones.com/articles/kokoro-tts-voices/ (Hindi 4 voices, all graded C; grade methodology; checked 1 Dec 2026).
- Credits/voices page — YourAIVoice by Markaroo Solutions. https://yvoice.markaroosol.in/credits/ (Hindi voices `hf_alpha`, `hf_beta`, `hm_omega`, `hm_psi`, all grade C; updated 24 Sep 2026).
- Local-run guide — freakyjolly.com. https://freakyjolly.com/kokoro-tts-local/ (language list incl. Hindi, `lang_code='h'`, checked Nov 2026).
- Multi-language hands-on test — terryl.in. https://terryl.in/en/blog/open-source-tts-game-voice (ASR round-trip method; mixed-language weakness; Hindi not line-tested).
- 45-day review — reviewnexa.com. https://ntheme.reviewnexa.com/kokoro-tts-review/ (quality scores 9/10 clarity etc., English-led testing, Jan–Mar 2026).
- Integration research — korvid docs, Jasowills/korvid (GitHub). https://github.com/jasowills/korvid/blob/HEAD/docs/research/kokoro-tts-integration.md (RAM after loading: fp32 ≈540 MB, fp16 ≈280 MB, q8 ≈170 MB; RTF table; dated 2026-08-20).
- Feasibility research — AutoShorts docs, Sahil689172/AutoShorts (GitHub). https://github.com/sahil689172/autoshorts/blob/HEAD/docs/kokoro_research.md (`kokoro-onnx` 0.5.0, Jan 2026; transitive deps; Xeon RTF 0.57; dated 2026-06-24).
- Ecosystem research — dnvriend/kokoro-tts-tool (GitHub). https://github.com/dnvriend/kokoro-tts-tool/blob/HEAD/references/KOKORO_RESEARCH.md (official `kokoro` deps incl. `torch` ≈2 GB; `kokoro-onnx` deps; dated 2025-12-05).
- Android runtime figure — `neural_tts` Flutter package, pub.dev. https://pub.dev/packages/neural_tts (Kokoro ≈170 MB model, ≈510 MB RAM on Android via native ONNX Runtime).
- Model overview — ai-opensource.com. https://ai-opensource.com/models/kokoro/ (327 MB checkpoint, memory table, Apache-2.0).
- Cloud-GPU run guide — cloudgpu.app. https://cloudgpu.app/guides/how-to-run-kokoro-tts-on-a-cloud-gpu (PyPI metadata: Python ≥3.10 <3.13; install steps; read 2026-10-31).
- PETER-internal sources (not web): `docs/landscape-2026.md` (G-T2 candidate note, G-T3 Piper licence note; fetched 8 Dec 2026), `docs/multilingual.md` (Piper Hindi 15/15), `requirements.txt` (Piper optional, `onnxruntime` commented-out optional), `docs/v36-study.md` (Piper archived 6 Oct 2025), `docs/v40-tracker.md` (Piper latency 533–783 ms, Phase 4).

## 9. Method note

- No model, package, or file was downloaded, installed, or executed for this evaluation.
- No benchmark, listening test, or measurement was run; no score in this document is a PETER measurement.
- Web sources were read 8–9 Dec 2026; "last updated" dates are the sources' own where stated. Where two secondary sources disagree (e.g. 310 vs 327 MB checkpoint; `kokoro-onnx` 0.4.9 vs 0.5.0), both values are shown rather than silently picking one.
- Items explicitly marked **unknown** were not verifiable from published data in this session and must not be quoted as facts: `onnxruntime` wheel size and Termux/aarch64 availability; `espeakng-loader` behaviour under Termux; licences of `kokoro`, `kokoro-onnx` (wrapper), `misaki`, `phonemizer-fork`, `espeakng-loader` beyond what is stated above; any Hindi quality score; any on-device latency/RAM figure for PETER's stack.

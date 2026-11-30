# Real Bhojpuri TTS — research findings (PETER 4.0, Phase 4 prep, XQ.5)

**Researched 30 Nov 2026. Bottom line: no verified on-device Bhojpuri
voice exists for Peter today.** Every candidate was checked against its
source (voice lists, model repos, docs) — nothing here is claimed from a
search snippet alone. What exists is either cloud-only, unverified, too
big for a phone, or a checkpoint that could not be confirmed
downloadable. The honest fallback is described at the end, labelled
for what it is.

## What was checked

### Piper — NO Bhojpuri voice (verified)

Peter's current on-device TTS is Piper (`peter/piper_tts.py`, Hindi
voice `hi_IN-pratham-medium`). The official voice list
(`rhasspy/piper-voices` on Hugging Face) was enumerated via the API on
30 Nov 2026: **3,484 files, zero matching Bhojpuri** (no `bho` path,
no Bhojpuri voice name). Hindi voices exist (`hi_IN/pratham`,
`hi_IN/priyamvada`, `hi_IN/rohan`); Bhojpuri does not. There is no
Piper Bhojpuri voice to download, in any quality tier.

### eSpeak NG — NO Bhojpuri in upstream (verified by language list)

Upstream eSpeak NG supports 100+ languages; its documented language
list includes Hindi, Gujarati, Marathi, Punjabi and others, but **no
Bhojpuri (`bho`)**. A third-party Android fork
(`animeshahilya/espeak-ng`) advertises "dialects like Bhojpuri" among
optional downloadable voices (including MMS voices), but that is an
unofficial fork, the Bhojpuri voice itself was **not** verified here,
and eSpeak NG's formant voice would sound robotic next to Piper
anyway. Not a real path — at most a lead to re-check in Phase 4.

### Meta MMS-TTS — possibly exists, NOT confirmed downloadable

Meta's Massively Multilingual Speech TTS covers 1,107 languages and
ships one checkpoint per language (`facebook/mms-tts-<iso>`; e.g.
`facebook/mms-tts-hin` and `facebook/mms-tts-eng` both return HTTP 200
and are public). Bhojpuri would be `facebook/mms-tts-bho` — but on
30 Nov 2026 that repo returned **HTTP 401** from the Hugging Face API
and from a direct page fetch, while its siblings return 200. That
means one of: gated/private, removed, or never published under that
name. It was **not** possible to confirm a downloadable Bhojpuri MMS
checkpoint. The ONNX conversion collection
(`willwade/mms-tts-multilingual-models-onnx`, 2,422 files) has `hin/`
but **no `bho/`** directory.

A VITS model of this class is ~145 MB (cf. `mms-tts-gbo`) and would in
principle run on-device via Transformers/ONNX — but "in principle"
is not a verification. **Phase 4 must re-check `facebook/mms-tts-bho`
with Hugging Face access (account/token) before claiming this path.**
If it turns out downloadable, it is the leading candidate: real
Bhojpuri phonetics, single-speaker VITS, CPU-runnable, MIT-licensed
upstream family. Until then: **unconfirmed, do not ship.**

### Community Bhojpuri TTS models — exist, but not phone-ready and unverified

| Model | Size | Why it is not the answer today |
|---|---|---|
| `Vpedux-Vardan/bhojpuri-f5-tts-v2` (F5-TTS, ~384M params + Vocos vocoder, Apache 2.0) | 1.35 GB | Needs GPU-class hardware; quality claims ("native male timbre") are the author's own, unverified here; no on-device/Termux path. |
| `vikash06/bhojpuri_tts` (SpeechT5 fine-tune) | 578 MB | Model card says training in progress (step 3800); no finished voice to evaluate. |
| `twomuchlabs/sarvavox-bhojpuri-v1` | — | Documentation only: **no weights, checkpoints or inference code** are distributed. Cannot be run at all. |
| `Souhadra-Shri/indic-tts-multilingual` | — | Lists Bhojpuri among supported languages, but the repo exposes no runnable model ("Coming soon — API endpoint"). |
| `hik63382/TTS-Multi_language_High_Quality` (OmniVoice, Qwen3-0.6B) | 600+ languages incl. Bhojpuri (`bho`) | Zero-shot voice-cloning model; cloud/GPU-scale, not an on-device Piper-style voice. Not evaluated. |

None of these was downloaded or listened to. None is shippable on the
user's phone as-is.

### Cloud TTS with Bhojpuri — real voices, but NOT on-device

- **Sonex Labs Pāṇini TTS** — a dedicated native Bhojpuri voice
  ("Chandan"), API-first, ~$0.03125 per 1,000 characters after a free
  allowance (10 minutes free, no card). Real Bhojpuri, but cloud-only:
  needs internet, an account, and per-use cost. It is a fallback for
  connected use, not an offline voice.
- **Teeoff Voice AI** — lists Bhojpuri (`bho-IN`) TTS/STT as a cloud
  platform product. Commercial, cloud-only.
- **Harshil748/VoiceAPI** — a Hugging Face Space API covering 11
  Indian languages including Bhojpuri. Cloud-only, community-run.
- **Google Cloud Text-to-Speech** — Bhojpuri does **not** appear in
  its published language list (which does include Bodo, Dogri,
  Maithili, Sanskrit and Santali). No Google Bhojpuri voice was found.
- **Amazon Polly / Azure / Sarvam Bulbul** — no Bhojpuri voice found
  in their published Indian-language lists (Hindi and the major
  languages only).

Cloud voices also break Peter's offline-first promise: the phone
version must work without internet. Any cloud Bhojpuri voice would
have to be an explicit opt-in, never the default.

## The current fallback — and what it honestly is

Today Peter's Bhojpuri mode reads Bhojpuri text (usually Roman-script
Bhojpuri) with the **Hindi Piper voice**. Say this plainly to the user:

> Peter does not have a real Bhojpuri voice yet. What you hear is
> Bhojpuri *words* spoken with Hindi pronunciation — understandable,
> but not how a Bhojpuri speaker sounds. The words `रउरा`, `बा`,
> `बानी` come out with Hindi phonetics, not Bhojpuri ones.

Do **not** present the Roman-via-Hindi output as real Bhojpuri, in the
app, in docs, or in a demo. It is a stopgap, and labelling it
otherwise would be a fake claim.

## Recommendation for Phase 4

1. **First check (30 min):** re-verify `facebook/mms-tts-bho` with
   Hugging Face access. If downloadable, download it, run it on a
   Bhojpuri test sentence in this VM, and have a fluent Bhojpuri
   speaker judge it before anything ships. That is the only
   on-device-shaped lead.
2. **If MMS-Bhojpuri is unavailable:** keep the honest Hindi-voice
   fallback, labelled as above. Do not burn Phase 4 time training a
   Bhojpuri voice from scratch — that needs a recorded Bhojpuri speech
   dataset Peter does not have, and it is a research project, not a
   feature.
3. **Optional, user opt-in only:** offer Pāṇini TTS (Chandan) as a
   cloud Bhojpuri voice when online, with the cost and the account
   setup shown up front. Never make it the default, never send the
   user's text to a cloud TTS service without his explicit choice.
4. **Do not ship** the F5-TTS / SpeechT5 community models on the
   phone: too big, unevaluated, and (for Sarvavox / indic-tts) not
   even runnable.

## Sources checked 30 Nov 2026

- `rhasspy/piper-voices` file list via Hugging Face API (3,484 files,
  0 Bhojpuri) — `https://huggingface.co/rhasspy/piper-voices`
- `facebook/mms-tts` model card (1,107 languages) and per-language
  repos via Hugging Face API (`mms-tts-hin`/`mms-tts-eng` HTTP 200,
  `mms-tts-bho` HTTP 401) — `https://huggingface.co/facebook/mms-tts`
- `willwade/mms-tts-multilingual-models-onnx` file list (2,422 files,
  `hin/` present, no `bho/`)
- eSpeak NG upstream language list; `animeshahilya/espeak-ng` Android
  fork page (unverified Bhojpuri claim)
- `Vpedux-Vardan/bhojpuri-f5-tts-v2`, `vikash06/bhojpuri_tts`,
  `twomuchlabs/sarvavox-bhojpuri-v1`,
  `Souhadra-Shri/indic-tts-multilingual`,
  `hik63382/TTS-Multi_language_High_Quality` model cards
- Sonex Labs Pāṇini TTS Bhojpuri page, Teeoff `bho-IN` page,
  `Harshil748/VoiceAPI` Space, Google Cloud TTS language list

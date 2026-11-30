# Wake-word retrain harness — "Hey Peter" (PETER 4.0, Phase 4 prep)

**Status (30 Nov 2026): harness built and tested. No retrained model exists
yet.** The shipped model (`models/hey-peter.onnx`) was trained on TTS
(robot) voices, not on the user's voice, and it false-triggers on
"peter pan" (score ~0.97 at threshold 0.7; measured baseline FAR 0.33 in
v3.6.0 — see `docs/hotword-retrain-checklist.md`). Only the user's own
voice recordings can fix that. This harness measures whether a retrained
candidate is actually better; it does not train anything itself.

## The bar a candidate must clear (ship thresholds)

| Metric | Definition | Ship bar |
|---|---|---|
| TPR | Fraction of real "Hey Peter" clips detected | **≥ 0.90** |
| FAR | Fraction of non-wake clips that trigger | **≤ 0.05** |
| "peter pan" false-trigger rate | Fraction of confusable clips that trigger | **< 0.50** |

A candidate with **no** "peter pan" clips in its test set **cannot pass**:
unmeasured is not good. Raising the score threshold to game the FAR is
not a fix — if "peter pan" still triggers, record more "peter pan"
negatives and retrain (`scripts/train_hotword.py`).

## How to record (the user does this, on the phone)

Record on the phone, in the rooms Peter will actually listen in. Use the
phone's recorder app; one clip per file, 1–2 seconds each, saved as WAV.
Convert to the required format before evaluating:

```
ffmpeg -i input.m4a -ar 16000 -ac 1 clip.wav
```

**Clip format (enforced, not guessed):** 16 kHz, mono, 16-bit PCM WAV,
0.5–3.0 s. The harness rejects anything else and says why — a retrain
evaluated on wrong-format audio proves nothing.

### Positives — "Hey Peter" (20+ clips)

- Say "Hey Peter" 20+ times.
- Vary everything: morning / evening, quiet room / fan on / TV on in the
  background, near the phone / across the room, fast / slow, cheerful /
  tired.
- Name files `hey-peter-01.wav`, `hey-peter-02.wav`, …

### Negatives — everything that must NOT wake Peter (20+ clips)

- **Confusables (5+ clips, the important ones):** "peter pan",
  "peter parker", "hey peter pan", "my friend Peter called",
  "Peter, can you help me?" — say each 3–5 times. Name them
  `peter-pan-01.wav`, `peter-pan-02.wav`, … — the `peter-pan` in the
  filename is how the harness finds them.
- Ordinary speech: "set a timer", "what time is it", "hello there",
  "good morning", "play some music" — 1–2 clips each.
- 10 seconds of silence, 10 seconds of fan noise, ~1 minute of TV/news
  audio playing in the room (no "Hey Peter" in it). Split the long
  recordings into ≤ 3 s clips.

### Keep the recordings private

The user's voice recordings never go in the repo and never leave his
device. Train on the phone (or on his laptop) and keep the folders in
`~/.peter/retrain/` or similar — outside the repo.

## How to run

Train first (existing script, unchanged):

```
python scripts/train_hotword.py --positives <pos-dir> --negatives <neg-dir> \
    --out models/hey-peter-user.onnx
```

Keep the old model as `models/hey-peter-tts.onnx` — do not overwrite the
only copy until the new one is proven better. Then evaluate:

```
python -m peter.voice.retrain --positives <pos-dir> --negatives <neg-dir> \
    --model models/hey-peter-user.onnx --threshold 0.7 --out report.json
```

Exit code **0** = ship thresholds met; **1** = thresholds failed (the
report names every missed bar and lists the worst false-triggering
negatives); **2** = usage / dataset / scorer error (bad WAV format,
empty folder, no model found).

The JSON report records TPR, FAR, "peter pan" rate, per-clip scores,
missed positives and the 10 worst negatives, so a failure can be
answered with more targeted recordings instead of guesswork.

## What the harness itself was tested with

`tests/test_voice_retrain.py` — 16 tests, all passing (30 Nov 2026,
repo venv, Python 3.12.3). Synthetic WAV fixtures only (pure tones via
the stdlib `wave` module) plus a stub scorer: the tests prove the
harness computes TPR/FAR/"peter pan" rate correctly, enforces the
thresholds, rejects wrong-format clips and invalid scorer output, and
refuses to pass a candidate with no confusable clips. **They prove
nothing about any real voice** — that needs the user's recordings.

## If a candidate fails

| Failure | What to do |
|---|---|
| TPR < 0.90 | More positive recordings, more variety (distance, noise, speed). |
| FAR > 0.05 | More negatives of the kind that triggered — the report lists them. |
| "peter pan" ≥ 0.50 | More "peter pan" negatives (say it 5+ more times, different speeds/rooms) and retrain. Do **not** just raise the threshold. |
| Passes here, triggers in real use | Test on the phone for a day (normal use, TV on, friends saying "Peter") before calling it done. |

## Second-stage verifier (design note, not built)

Even a well-trained single model false-triggers sometimes. The planned
second stage (see `docs/hotword-retrain-checklist.md`): when the model
fires, keep listening ~2 s and run VAD on what follows — only fully wake
when real speech follows the wake word. It needs the continuous-listening
loop to hand the verifier the 2 s after the trigger, so it is phone work
for Phase 4, not part of this harness.

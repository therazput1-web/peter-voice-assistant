# Hotword retrain checklist (B3) + second-stage verifier note

The shipped "Hey Peter" model (`models/hey-peter.onnx`) was trained
on TTS (robot) voices, not on the user's voice. Baseline measured in
v3.6.0 with `scripts/eval_hotword.py` (report:
`~/workspace/peter-v36-scratch/hotword-eval.json`, 30 Nov 2026):

- **TPR 1.00** — all 4 gTTS "Hey Peter" positives detected
  (scores 0.94–1.00).
- **FAR 0.33** — 7 of 21 negatives false-trigger at threshold 0.7:
  "peter pan" 0.97, "peter parker" 0.99, "hey peter pan" 0.99,
  "my friend Peter called" 0.89, "peter piper picked..." 1.00,
  "set a timer" 0.87, TV news (contains a "Peter Pan" sentence) 1.00.
- "peter pan" scores ~0.97 — it WILL wake Peter today. "Set a
  timer" false-triggering (0.87) is the surprise: the model hears
  something Peter-like in it.
- That is expected for a TTS-trained model. It is not a bug to fix
  by tuning the threshold (raising the threshold also drops real
  "Hey Peter" detections). The fix is retraining on the user's voice.

## Retrain checklist (on the phone, the user does this)

1. **Record positives — your own voice, your own rooms.**
   - 20+ clips of "Hey Peter", 1-2 seconds each.
   - Vary: morning / evening, quiet room / fan on / TV on in the
     background, near the phone / across the room, fast / slow.
   - Use `scripts/train_hotword.py` (or the phone flow in the
     README): positives go in one folder, negatives in another.
2. **Record negatives — the things that must NOT wake Peter.**
   - "peter pan", "peter parker", "Peter, can you help me?",
     "hey peter pan", "my friend Peter called" — say each 3-5 times.
   - 1 minute of TV/news audio playing in the room (no "Hey Peter").
   - Normal conversation for a minute (no wake word).
   - Silence (10 seconds) and fan noise (10 seconds).
3. **Train.**
   - `python scripts/train_hotword.py --positives <dir> --negatives <dir> --out models/hey-peter.onnx`
   - Keep the old model file as `models/hey-peter-tts.onnx` (do not
     overwrite the only copy of the old one until the new one is
     proven better).
4. **Measure before shipping.**
   - `python scripts/eval_hotword.py --positives-dir <dir> --negatives-dir <dir>`
   - Ship only if: TPR (real "Hey Peter" detected) stays high AND
     "peter pan" no longer false-triggers. If "peter pan" still
     triggers, add more "peter pan" negatives and retrain — do not
     just raise the threshold.
5. **Test on the phone for a day** before calling it done: normal
   use, TV on, friends saying "Peter" in conversation.

## Second-stage verifier (design note, not yet built)

Even a well-trained single model false-triggers sometimes. The
planned second stage (a later version, not v3.6.0): when the
hotword model fires, do NOT wake Peter immediately. Instead:

1. Keep listening for the next ~2 seconds.
2. Run voice-activity detection (webrtcvad, already a dependency)
   on those 2 seconds: is there real speech right after the wake?
3. Only fully wake when speech follows the wake word. A lone
   "peter pan" in a song/TV rarely has a command after it; a real
   "Hey Peter, what is the time?" always does.

Why it is not in v3.6.0: it needs the continuous-listening loop to
hand the verifier the 2 seconds after the trigger, which is a
change to the phone listening path that can only be tested on the
phone. It is a B-item (phone work), not a VM item.

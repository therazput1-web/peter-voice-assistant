#!/data/data/com.termux/files/usr/bin/bash
# Record "Hey Peter" voice samples to train your own hotword model.
#
# Why: the model that ships with Peter (models/hey-peter.onnx.b64) was
# trained on synthetic TTS voices. A model trained on YOUR voice hears
# you better and false-triggers less. Record ~10 samples with this
# script, copy the folder to your laptop, and train:
#   python scripts/train_hotword.py --samples-dir ~/peter-hotword-samples
# The script prints an honest validation (TPR/FAR) — ship the new model
# only if both numbers look good, then decode it on the phone (README).
#
# Needs: Termux:API with the microphone permission (see README).
# The WAVs stay in ~/peter-hotword-samples/ on your phone — they are
# your voice, never uploaded anywhere by this script.

OUT_DIR="$HOME/peter-hotword-samples"
COUNT=10
SECONDS=3

if ! command -v termux-microphone-record >/dev/null 2>&1; then
    echo "termux-microphone-record not found — install Termux:API from F-Droid first (see README)."
    exit 1
fi

mkdir -p "$OUT_DIR"
echo "Recording $COUNT 'Hey Peter' samples into $OUT_DIR"
echo "Speak clearly, in a quiet room, about a phone's distance from the mic."
echo

for i in $(seq 1 "$COUNT"); do
    echo "Sample $i of $COUNT — say 'Hey Peter' when the recording starts."
    read -r -p "Press Enter when ready... " _
    termux-microphone-record -f "$OUT_DIR/hey-peter-$i.wav" -l "$SECONDS"
    if [ -f "$OUT_DIR/hey-peter-$i.wav" ]; then
        echo "  saved hey-peter-$i.wav"
    else
        echo "  FAILED to record sample $i — check the microphone permission and try again."
    fi
    echo
done

echo "Done. $COUNT samples should be in $OUT_DIR"
echo "Copy the folder to your laptop and run:"
echo "  python scripts/train_hotword.py --samples-dir ~/peter-hotword-samples"

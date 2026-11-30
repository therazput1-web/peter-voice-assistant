#!/bin/bash
# Decode the wake-word ONNX models for the APK build.
#
# The three models ship as base64 TEXT (app/src/main/assets-b64/)
# because the GitHub snapshot push carries text files only — the same
# rule as the launcher icons (tools/decode-icons.sh) and the
# hey-peter model at repo root (models/hey-peter.onnx.b64):
#   melspectrogram.onnx  — openWakeWord's shared mel model (~1.1 MB)
#   embedding_model.onnx — openWakeWord's shared embedding model (~1.3 MB)
#   hey-peter.onnx       — the trained "Hey Peter" classifier (~0.2 MB)
# They are decoded into app/src/main/assets/ (gitignored build
# artifacts, never committed) so the APK bundles them and
# OnnxWakeWordDetector can load them with OrtEnvironment.
# Idempotent: re-running just re-decodes the same bytes.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
B64_DIR="$APP_DIR/app/src/main/assets-b64"
ASSETS_DIR="$APP_DIR/app/src/main/assets"

mkdir -p "$ASSETS_DIR"
for b64 in "$B64_DIR"/*.onnx.b64; do
    [ -e "$b64" ] || continue
    out="$ASSETS_DIR/$(basename "$b64" .b64)"
    base64 -d "$b64" > "$out"
    echo "decoded $(basename "$b64") -> $(basename "$out")"
done

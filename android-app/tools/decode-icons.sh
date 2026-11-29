#!/bin/bash
# Decode the launcher icons shipped as base64 text into res/mipmap-*/.
#
# Why: the GitHub snapshot push carries text files only, so the PNG
# launcher icons ship as .b64 text in app/src/main/res-icons/ (same
# pattern as the Termux:Widget phone icons in android/shortcuts/).
# Run this once after cloning, or let the builds do it for you: the
# Gradle `decodeIcons` task (runs on preBuild) and
# tools/build-manual.sh both call this script automatically.
# Idempotent: re-running just rewrites the same bytes.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$APP_DIR/app/src/main/res-icons"
RES="$APP_DIR/app/src/main/res"

count=0
for b64 in "$SRC"/*/*.b64; do
    [ -f "$b64" ] || continue
    rel="${b64#$SRC/}"            # mipmap-hdpi/ic_launcher.png.b64
    out="$RES/${rel%.b64}"        # res/mipmap-hdpi/ic_launcher.png
    mkdir -p "$(dirname "$out")"
    base64 -d "$b64" > "$out"
    count=$((count + 1))
done
echo "Icons decoded into $RES ($count files)"

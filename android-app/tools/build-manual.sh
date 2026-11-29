#!/bin/bash
# Manual APK build for the Peter app — no Gradle daemon.
#
# Why this exists: in this sandbox the Gradle daemon cannot talk to
# its client (loopback TCP is intercepted: "Other TCP connections is
# turned off"), so `./gradlew assembleDebug` fails here with
# "Could not receive a message from the daemon" even though the
# daemon itself starts fine. The same Gradle project builds normally
# on any ordinary machine — this script is only the fallback that
# produces the identical APK from the same sources with the plain
# Android tools: aapt2 (resources) + kotlinc (Kotlin) + d8 (dex) +
# zipalign + apksigner.
#
# Usage:
#   tools/build-manual.sh [output-apk]
# Defaults: SDK at $ANDROID_SDK_ROOT or ~/Android/sdk, Kotlin
# compiler at $KOTLINC_HOME or ~/Android/kotlin/kotlinc, output at
# ~/workspace/peter-apk/peter-v1-debug.apk (OUTSIDE the repo — the
# APK binary is never committed).
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SDK="${ANDROID_SDK_ROOT:-$HOME/Android/sdk}"
BUILD_TOOLS="$SDK/build-tools/34.0.0"
PLATFORM="$SDK/platforms/android-34/android.jar"
KOTLINC_HOME="${KOTLINC_HOME:-$HOME/Android/kotlin/kotlinc}"
OUT="${1:-$HOME/workspace/peter-apk/peter-v1-debug.apk}"
WORK="$APP_DIR/app/build/manual"

for tool in "$BUILD_TOOLS/aapt2" "$BUILD_TOOLS/d8" "$BUILD_TOOLS/zipalign" \
           "$BUILD_TOOLS/apksigner" "$KOTLINC_HOME/bin/kotlinc" "$PLATFORM"; do
    if [ ! -e "$tool" ]; then
        echo "MISSING: $tool" >&2
        echo "Set ANDROID_SDK_ROOT / KOTLINC_HOME or install the SDK + Kotlin compiler." >&2
        exit 1
    fi
done
command -v javac >/dev/null || { echo "MISSING: javac (JDK 17)" >&2; exit 1; }

echo "== decode launcher icons (shipped as base64 text)"
bash "$APP_DIR/tools/decode-icons.sh"

rm -rf "$WORK"
mkdir -p "$WORK/gen" "$WORK/classes" "$WORK/dex" "$(dirname "$OUT")"

MANIFEST="$APP_DIR/app/src/main/AndroidManifest.xml"
RES="$APP_DIR/app/src/main/res"
SRC="$APP_DIR/app/src/main/java"

echo "== aapt2 compile (resources)"
find "$RES" -type f -print0 | xargs -0 "$BUILD_TOOLS/aapt2" compile -o "$WORK/compiled-res.zip"

echo "== aapt2 link (manifest + resources -> base APK + R.java)"
# aapt2 needs the package in the manifest; AGP injects it from the
# namespace instead, so the manual build adds it to a scratch copy.
sed 's|<manifest |<manifest package="com.peter.voiceassistant" |' \
    "$MANIFEST" > "$WORK/AndroidManifest.xml"
"$BUILD_TOOLS/aapt2" link -o "$WORK/base.apk" \
    -I "$PLATFORM" \
    --manifest "$WORK/AndroidManifest.xml" \
    --java "$WORK/gen" \
    --min-sdk-version 26 --target-sdk-version 34 \
    --version-code 1 --version-name 1.0 \
    "$WORK/compiled-res.zip"

echo "== javac (R.java)"
javac -cp "$PLATFORM" -d "$WORK/classes" \
    $(find "$WORK/gen" -name "*.java")

echo "== kotlinc (app sources)"
"$KOTLINC_HOME/bin/kotlinc" \
    -cp "$PLATFORM:$WORK/classes" \
    -d "$WORK/classes" \
    $(find "$SRC" -name "*.kt")

echo "== d8 (classes -> dex)"
# d8 wants jars (or single .class files), not a directory.
(cd "$WORK/classes" && "$JAVA_HOME/bin/jar" cf "$WORK/classes.jar" .)
"$BUILD_TOOLS/d8" --lib "$PLATFORM" --min-api 26 \
    --output "$WORK/dex" \
    "$WORK/classes.jar" "$KOTLINC_HOME/lib/kotlin-stdlib.jar"

echo "== add dex to APK"
cp "$WORK/base.apk" "$WORK/with-dex.apk"
(cd "$WORK/dex" && "$JAVA_HOME/bin/jar" uf "$WORK/with-dex.apk" classes.dex)

echo "== zipalign"
"$BUILD_TOOLS/zipalign" -f 4 "$WORK/with-dex.apk" "$WORK/aligned.apk"

echo "== apksigner (fresh debug key, build dir only)"
if [ ! -f "$WORK/debug.keystore" ]; then
    keytool -genkeypair -keystore "$WORK/debug.keystore" \
        -alias androiddebugkey -storepass android -keypass android \
        -keyalg RSA -keysize 2048 -validity 10000 \
        -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
fi
"$BUILD_TOOLS/apksigner" sign \
    --ks "$WORK/debug.keystore" --ks-pass pass:android \
    --key-pass pass:android \
    --out "$OUT" "$WORK/aligned.apk"

echo "== verify"
"$BUILD_TOOLS/apksigner" verify "$OUT"
"$BUILD_TOOLS/aapt2" dump badging "$OUT"
ls -la "$OUT"
echo "APK built: $OUT"

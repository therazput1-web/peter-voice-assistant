#!/bin/bash
# JVM tests for the pure-Kotlin APK code (v3.7.0).
#
# SmsExpenseParser and WakeWordFramer use no Android classes, so
# their logic is compiled and run on the JVM with kotlinc — no phone,
# no emulator, no Gradle. The test mains live in tests/kotlin/.
#
# Usage: scripts/run_kotlin_tests.sh
# Needs kotlinc at $KOTLINC_HOME or ~/Android/kotlin/kotlinc.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
KOTLINC_HOME="${KOTLINC_HOME:-$HOME/Android/kotlin/kotlinc}"
KOTLINC="$KOTLINC_HOME/bin/kotlinc"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ ! -x "$KOTLINC" ]; then
    echo "MISSING: kotlinc at $KOTLINC" >&2
    exit 1
fi
# JDK: uses $JAVA_HOME when set, else ~/Android/jdk17 (Temurin 17,
# downloaded by the v3.7 APK work) when present — same fallback as
# android-app/tools/build-manual.sh, so the suite passes in this VM
# without env fiddling.
if [ -z "${JAVA_HOME:-}" ]; then
    if [ -d "$HOME/Android/jdk17" ]; then
        export JAVA_HOME="$HOME/Android/jdk17"
    fi
fi
if [ -n "${JAVA_HOME:-}" ]; then
    export PATH="$JAVA_HOME/bin:$PATH"
fi
command -v java >/dev/null || { echo "MISSING: java (JDK 17)" >&2; exit 1; }

SRC="$REPO/android-app/app/src/main/java/com/peter/voiceassistant"
echo "== compile pure Kotlin sources + JVM tests"
"$KOTLINC" \
    "$SRC/SmsExpenseParser.kt" \
    "$SRC/WakeWordFramer.kt" \
    "$SRC/RoutinePattern.kt" \
    "$SRC/dashboard/JsonMini.kt" \
    "$SRC/overlay/OverlayAgentState.kt" \
    "$SRC/agent/PhoneAgentModels.kt" \
    "$REPO/tests/kotlin/SmsExpenseParserTest.kt" \
    "$REPO/tests/kotlin/WakeWordFramerTest.kt" \
    "$REPO/tests/kotlin/RoutinePatternTest.kt" \
    "$REPO/tests/kotlin/OverlayAndPhoneAgentJvmTest.kt" \
    -d "$WORK/classes"

echo "== run SmsExpenseParserTest"
java -cp "$WORK/classes:$KOTLINC_HOME/lib/kotlin-stdlib.jar" \
    com.peter.voiceassistant.SmsExpenseParserTestKt

echo "== run WakeWordFramerTest"
java -cp "$WORK/classes:$KOTLINC_HOME/lib/kotlin-stdlib.jar" \
    com.peter.voiceassistant.WakeWordFramerTestKt

echo "== run RoutinePatternTest (v3.8.0, APK v3 nudges)"
java -cp "$WORK/classes:$KOTLINC_HOME/lib/kotlin-stdlib.jar" \
    com.peter.voiceassistant.RoutinePatternTestKt

echo "== run OverlayAndPhoneAgentJvmTest"
java -cp "$WORK/classes:$KOTLINC_HOME/lib/kotlin-stdlib.jar" \
    com.peter.voiceassistant.overlay.OverlayAndPhoneAgentJvmTestKt

echo "KOTLIN TESTS PASSED"

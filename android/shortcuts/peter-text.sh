#!/data/data/com.termux/files/usr/bin/bash
# Peter — one-tap TEXT launcher (Termux:Widget shortcut).
#
# Same setup as peter.sh (see android/README.md, "Home-screen shortcut"):
#   cp android/shortcuts/peter-text.sh ~/.shortcuts/
# Then long-press the home screen -> Widgets -> Termux:Widget -> pick
# "Peter-text". Tapping it opens Termux and starts Peter in --text mode,
# so you type commands instead of speaking (no microphone needed).
#
# The widget shows the name "Peter-text" with the standard Termux:Widget
# icon (no custom icon image — Termux:Widget does not support one).

# Where the Peter repo lives on this phone. Change this if you cloned
# it somewhere else (e.g. under the old repo name jarvis-voice-assistant).
INSTALL_PATH="$HOME/peter-voice-assistant"

cd "$INSTALL_PATH/android" || {
  echo "Peter repo not found at $INSTALL_PATH"
  echo "Edit INSTALL_PATH at the top of this script."
  sleep 5
  exit 1
}
python peter_android.py --text

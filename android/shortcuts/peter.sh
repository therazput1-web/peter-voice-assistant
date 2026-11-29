#!/data/data/com.termux/files/usr/bin/bash
# Peter — one-tap voice launcher (Termux:Widget shortcut).
#
# Setup (see android/README.md, "Home-screen shortcut"):
#   1. Install Termux:Widget from F-Droid (same source as Termux).
#   2. Copy this file to ~/.shortcuts/ :
#        cp android/shortcuts/peter.sh ~/.shortcuts/
#   3. Long-press the home screen -> Widgets -> Termux:Widget -> pick "Peter".
# Tapping the widget opens Termux and starts Peter listening immediately.
#
# The widget shows the name "Peter" with the standard Termux:Widget icon
# (no custom icon image — Termux:Widget does not support one).

# Where the Peter repo lives on this phone. Change this if you cloned
# it somewhere else (e.g. under the old repo name jarvis-voice-assistant).
INSTALL_PATH="$HOME/peter-voice-assistant"

cd "$INSTALL_PATH/android" || {
  echo "Peter repo not found at $INSTALL_PATH"
  echo "Edit INSTALL_PATH at the top of this script."
  sleep 5
  exit 1
}
python peter_android.py

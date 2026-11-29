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
# Custom icon: Termux:Widget >= 0.12 shows a custom home-screen icon when
# a PNG named peter.sh.png sits in ~/.shortcuts/icons/. This repo ships
# that icon (as icons/peter.sh.png.b64 — base64 text, because the repo's
# push tool only handles UTF-8 files). Easiest setup: run
#   bash android/shortcuts/install-shortcuts.sh
# from the repo — it copies this script AND the icon into place. If you
# already made a Peter shortcut before, remove it from the home screen
# and add it again so the new icon shows (the icon is read when the
# shortcut is created).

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

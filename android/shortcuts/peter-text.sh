#!/data/data/com.termux/files/usr/bin/bash
# Peter — one-tap TEXT launcher (Termux:Widget shortcut).
#
# Same setup as peter.sh (see android/README.md, "Home-screen shortcut"):
#   cp android/shortcuts/peter-text.sh ~/.shortcuts/
# Then long-press the home screen -> Widgets -> Termux:Widget -> pick
# "Peter-text". Tapping it opens Termux and starts Peter in --text mode,
# so you type commands instead of speaking (no microphone needed).
#
# Custom icon: Termux:Widget >= 0.12 shows a custom home-screen icon when
# a PNG named peter-text.sh.png sits in ~/.shortcuts/icons/. This repo
# ships that icon (as icons/peter-text.sh.png.b64 — base64 text, because
# the repo's push tool only handles UTF-8 files). Easiest setup: run
#   bash android/shortcuts/install-shortcuts.sh
# from the repo — it copies this script AND the icon into place. If you
# already made a Peter-text shortcut before, remove it from the home
# screen and add it again so the new icon shows.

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

#!/data/data/com.termux/files/usr/bin/bash
# Peter auto-start at boot (Termux:Boot).
#
# Install (once, on the phone):
#   1. Install Termux:Boot from F-Droid — from the SAME F-Droid source as
#      Termux itself, or it will not talk to Termux.
#   2. Copy this file to ~/.termux/boot/ and make it executable:
#        mkdir -p ~/.termux/boot
#        cp android/boot/peter-boot.sh ~/.termux/boot/
#        chmod +x ~/.termux/boot/peter-boot.sh
#   3. Reboot the phone (or run the script once to test it).
#
# Disable (stop Peter starting at boot):
#   rm ~/.termux/boot/peter-boot.sh
#
# What it does: starts Peter in VOICE mode with the wake word OFF — so
# Peter starts listening for commands right after boot. That is the
# safe default for a boot script: it never listens silently without
# you knowing, because Termux:Boot only runs what you put in
# ~/.termux/boot/ yourself, and this script posts a notification the
# moment Peter starts ("Peter started at boot and is listening").
#
# Battery: continuous listening uses the microphone and keeps Termux
# awake (termux-wake-lock below), so it drains the battery faster
# than idle. Keep the phone charging for long sessions, and remove
# the file from ~/.termux/boot/ when you do not want Peter running.
# Say "stop" (or kill the Termux session) to stop Peter until the
# next boot.

INSTALL_PATH="$HOME/peter-voice-assistant"
LOG_PATH="$HOME/peter-boot.log"

# Keep Termux awake while Peter runs; Android may otherwise stop it.
termux-wake-lock 2>/dev/null

termux-notification --title "Peter" \
    --content "Peter started at boot and is listening. Remove ~/.termux/boot/peter-boot.sh to stop this." 2>/dev/null
termux-toast "Peter started at boot — listening" 2>/dev/null

if [ ! -d "$INSTALL_PATH/android" ]; then
    echo "Peter not found at $INSTALL_PATH — fix INSTALL_PATH at the top of this script." >> "$LOG_PATH"
    exit 1
fi

cd "$INSTALL_PATH/android" || exit 1
# Voice mode, wake word OFF (default): Peter listens for commands
# straight away. Add --wake-word after peter_android.py if you would
# rather he waited for "Hey Peter" first (needs the hotword model).
python peter_android.py >> "$LOG_PATH" 2>&1

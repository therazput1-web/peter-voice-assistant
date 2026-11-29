#!/data/data/com.termux/files/usr/bin/bash
# Peter — install the Termux:Widget home-screen shortcuts + custom icons.
#
# Run once from the repo on the phone (any folder inside the repo works):
#   bash android/shortcuts/install-shortcuts.sh
#
# What it does:
#   1. Copies peter.sh (voice mode) and peter-text.sh (text mode) to
#      ~/.shortcuts/ so Termux:Widget can run them.
#   2. Copies the custom icon PNGs to ~/.shortcuts/icons/ so the
#      home-screen shortcut shows Peter's own icon instead of the
#      standard Termux:Widget icon (Termux:Widget >= 0.12 reads
#      ~/.shortcuts/icons/<script-name>.png when a launcher shortcut is
#      created).
#
# The icons ship in this repo as base64 text files (*.png.b64) because the
# repo's push tool only handles UTF-8 text files — the script decodes them
# into real PNGs here. If a real .png sits next to a .b64 file, the .png
# is used as-is.
#
# After running this, create the home-screen shortcut: open the
# Termux:Widget app (or long-press the home screen -> Widgets ->
# Termux:Widget), pick "Peter" (or "Peter-text"), and add it to the home
# screen. IMPORTANT: if you already made a Peter shortcut before, remove
# that old shortcut from the home screen and add it again — the icon is
# read when the shortcut is created, so an old shortcut keeps the old
# (default) icon.

set -e

SRC="$(cd "$(dirname "$0")" && pwd)"
SHORTCUTS_DIR="$HOME/.shortcuts"
ICONS_DIR="$SHORTCUTS_DIR/icons"

mkdir -p "$ICONS_DIR"
chmod 700 "$SHORTCUTS_DIR" "$ICONS_DIR"

cp "$SRC/peter.sh" "$SRC/peter-text.sh" "$SHORTCUTS_DIR/"
chmod 700 "$SHORTCUTS_DIR/peter.sh" "$SHORTCUTS_DIR/peter-text.sh"

for name in peter.sh peter-text.sh; do
  if [ -f "$SRC/icons/$name.png" ]; then
    cp "$SRC/icons/$name.png" "$ICONS_DIR/$name.png"
  elif [ -f "$SRC/icons/$name.png.b64" ]; then
    base64 -d "$SRC/icons/$name.png.b64" > "$ICONS_DIR/$name.png"
  else
    echo "Warning: no icon found for $name (looked for icons/$name.png[.b64])" >&2
  fi
done

# Termux:Widget's recommended permissions: icons dir 0700, icon files 0600.
chmod -R a-x,u=rwX,go-rwx "$ICONS_DIR"

echo "Peter shortcuts installed:"
echo "  $SHORTCUTS_DIR/peter.sh         (voice mode)"
echo "  $SHORTCUTS_DIR/peter-text.sh    (text mode)"
echo "  $ICONS_DIR/peter.sh.png"
echo "  $ICONS_DIR/peter-text.sh.png"
echo "Now add the shortcut to your home screen from the Termux:Widget app."
echo "If you already had a Peter shortcut, remove it and add it again so the new icon shows."

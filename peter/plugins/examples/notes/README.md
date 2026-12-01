# notes — sample plugin

**This is a sample, not a shipped Peter feature.** It exists to show
plugin authors a plugin that keeps state, and to give the plugin
system's own tests a real fixture to load.

## What it does

- `add_note` — adds one line of text (`{"text": "Buy milk"}`) to
  `data/notes.txt` inside the plugin's own directory.
- `list_notes` — returns all saved notes in the order they were
  added, with `total_notes`.
- `delete_note` — deletes the note at a 1-based position
  (`{"index": 2}`).

Bad input never crashes the plugin: an empty note, a multi-line
note, or an out-of-range position returns an `{"error": ...}`
result instead.

## What it declares

- Filesystem: write access to its own `data/` directory only.
- Network: none. Shell: none.

## Publishing

This plugin is one of the two examples the `plugin publish` flow is
tested against (`tests/test_p8_publish.py`): package + sign it into
a distributable `.zip` with `plugin publish`, verify it with
`plugin verify`, and install the zip from a local marketplace
directory. See `docs/plugins/developer-guide.md` §10.

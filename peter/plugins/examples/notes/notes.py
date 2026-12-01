"""notes — sample plugin for the Peter plugin system.

SAMPLE ONLY: this plugin exists to demonstrate a plugin that keeps
state (a small list of notes) and to serve as a test fixture. It is
not a shipped Peter feature.

It declares one filesystem permission (write access to its own
``data/`` directory) and no network or shell access. Notes are stored
one per line in ``data/notes.txt`` through the sandbox API; any
attempt to read outside ``data/`` is refused by the sandbox.
"""

NOTES_FILE = "data/notes.txt"


def _read_notes(api):
    try:
        text = api.read_text(NOTES_FILE)
    except FileNotFoundError:
        return []
    return [line for line in text.splitlines() if line.strip()]


def _write_notes(api, notes):
    api.write_text(NOTES_FILE, "\n".join(notes) + ("\n" if notes else ""))


def register(api):
    """Register the sample's three tools. ``api`` is a PluginAPI."""

    @api.tool("add_note", "Add one note to the list.")
    def add_note(args):
        text = (args.get("text") or "").strip()
        if not text:
            return {"error": "a note needs some text — pass {\"text\": \"...\"}"}
        if "\n" in text:
            return {"error": "one note is one line — no newlines allowed"}
        notes = _read_notes(api)
        notes.append(text)
        _write_notes(api, notes)
        return {"added": text, "note_number": len(notes), "total_notes": len(notes)}

    @api.tool("list_notes", "Return all saved notes, in the order they were added.")
    def list_notes(args):
        notes = _read_notes(api)
        return {"notes": notes, "total_notes": len(notes)}

    @api.tool("delete_note", "Delete the note at the given 1-based position.")
    def delete_note(args):
        notes = _read_notes(api)
        index = args.get("index")
        if not isinstance(index, int) or isinstance(index, bool):
            return {"error": "pass the note's 1-based position as {\"index\": N}"}
        if index < 1 or index > len(notes):
            return {"error": f"no note at position {index} (there are {len(notes)})"}
        removed = notes.pop(index - 1)
        _write_notes(api, notes)
        return {"deleted": removed, "total_notes": len(notes)}

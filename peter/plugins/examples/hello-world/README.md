# hello-world — sample plugin

**This is a sample, not a shipped Peter feature.** It exists to show
plugin authors the smallest possible plugin and to give the plugin
system's own tests a real fixture to load.

## What it does

- `greet` — greets a person by name (`{"name": "Alex"}` → 
  `{"message": "Hello, Alex!", "greeting_number": 1}`) and records how
  many greetings it has given in its own `data/count.txt`.
- `greeting_count` — returns the recorded greeting count.

## What it declares

- Filesystem: write access to its own `data/` directory only.
- Network: none. Shell: none.

Try to make it read `../plugin.json`, fetch a URL, or run a command:
the sandbox refuses all three. See `tests/test_plugins.py` for the
proof.

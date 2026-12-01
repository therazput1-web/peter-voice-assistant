# calculator — sample plugin

**This is a sample, not a shipped Peter feature.** It exists to show
plugin authors a pure-computation plugin — no filesystem, no
network, no shell — and to give the plugin system's own tests a
real fixture to load.

## What it does

- `calculate` — evaluates arithmetic safely
  (`{"expression": "(2 + 3) * 4"}` → `{"result": 20}`). Only
  numbers, `+ - * / // % **`, parentheses, unary `+`/`-`, the
  constants `pi`/`e`, and the functions `sqrt`/`abs`/`floor`/`ceil`/
  `round` are allowed. It uses `ast` — never `eval` — so an
  expression like `__import__('os').system('...')` is refused with
  an `{"error": ...}` result, never executed.
- `convert_temperature` — converts between `celsius`, `fahrenheit`
  and `kelvin`
  (`{"value": 100, "from": "celsius", "to": "fahrenheit"}` →
  `{"result": 212.0}`).

Bad input never crashes the plugin: a syntax error, division by
zero, an unknown name, or an unknown unit returns an
`{"error": ...}` result instead.

## What it declares

- Filesystem: none. Network: none. Shell: none.

## Publishing

This plugin is one of the two examples the `plugin publish` flow is
tested against (`tests/test_p8_publish.py`): package + sign it into
a distributable `.zip` with `plugin publish`, verify it with
`plugin verify`, and install the zip from a local marketplace
directory. See `docs/plugins/developer-guide.md` §10.

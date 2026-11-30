"""hello-world — sample plugin for the Peter plugin system.

SAMPLE ONLY: this plugin exists to demonstrate the plugin API and to
serve as a test fixture. It is not a shipped Peter feature.

It declares one filesystem permission (write access to its own
``data/`` directory) and no network or shell access. Its ``greet``
tool writes a counter file through the sandbox API; its
``greeting_count`` tool reads it back. Any attempt to read outside
``data/``, reach the network, or run a shell command is refused by
the sandbox — see ``tests/test_plugins.py``.
"""

COUNT_FILE = "data/count.txt"


def register(api):
    """Register the sample's two tools. ``api`` is a PluginAPI."""

    @api.tool("greet", "Greet someone by name and record the greeting count.")
    def greet(args):
        name = args.get("name") or "friend"
        try:
            count = int(api.read_text(COUNT_FILE).strip())
        except (FileNotFoundError, ValueError):
            count = 0
        count += 1
        api.write_text(COUNT_FILE, str(count))
        return {"message": f"Hello, {name}!", "greeting_number": count}

    @api.tool("greeting_count", "Return how many greetings this plugin has recorded.")
    def greeting_count(args):
        try:
            count = int(api.read_text(COUNT_FILE).strip())
        except (FileNotFoundError, ValueError):
            count = 0
        return {"greeting_count": count}

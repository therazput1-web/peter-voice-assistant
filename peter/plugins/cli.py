"""Plugin command line (PETER 4.0, Phase 7 — AD.5 / 3H.58 / G24).

``python -m peter.plugins.cli`` (or ``python main.py plugin ...``)::

    plugin list [--marketplace DIR]
    plugin enable <name> | disable <name>
    plugin install <path-or-zip> [--overwrite]
    plugin install-marketplace <name> --marketplace DIR [--overwrite]
    plugin remove <name>
    plugin check-updates --index FILE
    plugin test <path> [--tool NAME]     # testing harness (AD.5)
    plugin scaffold <dir> [--name NAME]
    plugin gen-key --keyring FILE [--key-id ID]   # signing key (P7, item 149)
    plugin sign <dir> --keyring FILE [--key-id ID]
    plugin verify <dir-or-zip> [--keyring FILE]
    plugin publish <dir> --keyring FILE [--key-id ID] [--output FILE]
        # package + sign into a distributable .zip (P8, item 172)

Install/remove/enable/disable are explicit user commands — nothing
here runs on its own, and install re-validates the plugin before
copying anything (see :mod:`peter.plugins.loader`). Signing keys
live in a keyring file (default ``~/.peter/plugin-keys.json``,
mode 0600) and are never printed or logged — only the key id is
shown.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agent import load_enabled_plugins, plugin_status
from .loader import PluginInstallError, PluginLoadError, PluginLoader
from .marketplace import install_from_marketplace, list_available
from .state import set_enabled
from .testing import PluginTestHarness
from .updates import check_updates, format_update_report, load_index


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="peter plugin",
        description="Manage Peter plugins (list, enable, disable, install, test).",
    )
    parser.add_argument("action", choices=[
        "list", "enable", "disable", "install", "install-marketplace",
        "remove", "check-updates", "test", "scaffold",
        "gen-key", "sign", "verify", "publish",
    ])
    parser.add_argument("target", nargs="?", default=None,
                        help="Plugin name, path, or directory, depending on the action.")
    parser.add_argument("--marketplace", default=None,
                        help="Marketplace directory (list / install-marketplace).")
    parser.add_argument("--index", default=None,
                        help="Version index JSON file (check-updates).")
    parser.add_argument("--tool", default=None,
                        help="Plugin tool to run (test).")
    parser.add_argument("--overwrite", action="store_true",
                        help="Replace an already-installed plugin (install).")
    parser.add_argument("--require-signed", action="store_true",
                        help="Refuse unsigned, unverifiable or unknown-key "
                             "plugins (install / install-marketplace). "
                             "Tampered plugins are always refused.")
    parser.add_argument("--allow-dangerous", action="store_true",
                        help="Allow marketplace plugins that declare "
                             "dangerous permissions (shell access, network "
                             "wildcards) (install-marketplace).")
    parser.add_argument("--name", default=None,
                        help="Plugin name for a scaffolded plugin (scaffold).")
    parser.add_argument("--keyring", default=None,
                        help="Signing keyring file (gen-key / sign / verify / publish). "
                             "Default: ~/.peter/plugin-keys.json.")
    parser.add_argument("--output", default=None,
                        help="Output .zip for publish (default: <name>-<version>.zip "
                             "in the current directory).")
    parser.add_argument("--key-id", default="default",
                        help="Signing key id in the keyring (gen-key / sign). "
                             "Default: 'default'.")
    parser.add_argument("--plugins-dir", default=None,
                        help="Plugins directory (default: Peter's plugins/).")
    return parser


def _loader(plugins_dir):
    return PluginLoader(plugins_dir)


def _print_status(loader: PluginLoader) -> int:
    load_enabled_plugins(loader)
    rows = plugin_status(loader)
    if not rows:
        print("No plugins installed.")
        print("Install one with: python main.py plugin install <path>")
        return 0
    for row in rows:
        state = "enabled" if row["enabled"] else "disabled"
        loaded = "loaded" if row["loaded"] else (
            f"failed to load: {row['load_error']}" if row["load_error"]
            else "not loaded")
        print(f"- {row['name']}: {state}, {loaded}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; returns a process exit code."""
    args = build_parser().parse_args(argv)
    loader = _loader(args.plugins_dir)
    if args.action == "list":
        if args.marketplace:
            try:
                entries = list_available(args.marketplace)
            except PluginInstallError as exc:
                print(f"Marketplace error: {exc}")
                return 1
            if not entries:
                print(f"Marketplace {args.marketplace} offers no plugins.")
                return 0
            for entry in entries:
                print(f"- {entry['name']}: {entry['message']} "
                      f"[{entry['status']}, {entry['kind']}: {entry['source']}]")
            return 0
        return _print_status(loader)
    if args.action in ("enable", "disable"):
        if not args.target:
            print(f"Usage: plugin {args.action} <name>")
            return 2
        if not loader.is_installed(args.target):
            print(f"Plugin {args.target!r} is not installed.")
            return 1
        enabled = args.action == "enable"
        set_enabled(args.target, enabled)
        print(f"Plugin {args.target!r} {'enabled' if enabled else 'disabled'}.")
        return 0
    if args.action == "install":
        if not args.target:
            print("Usage: plugin install <directory-or-zip> [--overwrite]")
            return 2
        try:
            plugin = loader.install(args.target, overwrite=args.overwrite,
                                    require_signed=args.require_signed)
        except (PluginInstallError, PluginLoadError) as exc:
            print(f"Install refused: {exc}")
            return 1
        print(f"Installed {plugin.name} v{plugin.version} "
              f"({len(plugin.tools)} tool(s): "
              f"{', '.join(sorted(plugin.tools))}).")
        return 0
    if args.action == "install-marketplace":
        if not args.target or not args.marketplace:
            print("Usage: plugin install-marketplace <name> --marketplace DIR")
            return 2
        try:
            plugin = install_from_marketplace(
                args.target, args.marketplace, loader,
                overwrite=args.overwrite,
                require_signed=args.require_signed,
                allow_dangerous=args.allow_dangerous)
        except PluginInstallError as exc:
            print(f"Install refused: {exc}")
            return 1
        print(f"Installed {plugin.name} v{plugin.version} from marketplace.")
        return 0
    if args.action == "remove":
        if not args.target:
            print("Usage: plugin remove <name>")
            return 2
        if loader.remove(args.target):
            from .state import forget

            forget(args.target)  # drop the stale enable/disable entry
            print(f"Removed plugin {args.target!r}.")
            return 0
        print(f"Plugin {args.target!r} is not installed.")
        return 1
    if args.action == "check-updates":
        if not args.index:
            print("Usage: plugin check-updates --index FILE")
            return 2
        try:
            index = load_index(args.index)
        except ValueError as exc:
            print(f"Update check failed: {exc}")
            return 1
        print(format_update_report(check_updates(loader, index)))
        return 0
    if args.action == "test":
        if not args.target:
            print("Usage: plugin test <plugin-directory> [--tool NAME]")
            return 2
        return _run_harness_test(args.target, args.tool)
    if args.action == "gen-key":
        from .signing import (
            DEFAULT_KEYRING_PATH,
            SigningError,
            generate_key,
            load_keyring,
            save_keyring,
        )

        keyring = Path(args.keyring) if args.keyring else DEFAULT_KEYRING_PATH
        try:
            keys = load_keyring(keyring) if keyring.is_file() else {}
        except SigningError as exc:
            print(f"gen-key failed: {exc}")
            return 1
        if args.key_id in keys:
            print(f"Key {args.key_id!r} already exists in {keyring} — not overwritten.")
            return 1
        keys[args.key_id] = generate_key()
        try:
            save_keyring(keyring, keys)
        except SigningError as exc:
            print(f"gen-key failed: {exc}")
            return 1
        print(f"Generated signing key {args.key_id!r} in {keyring} (mode 0600).")
        print("Keep the keyring file private — anyone holding it can sign plugins as you.")
        return 0
    if args.action == "sign":
        from .signing import (
            DEFAULT_KEYRING_PATH,
            SigningError,
            load_keyring,
            sign_plugin,
        )

        if not args.target:
            print("Usage: plugin sign <plugin-directory> --keyring FILE [--key-id ID]")
            return 2
        keyring = Path(args.keyring) if args.keyring else DEFAULT_KEYRING_PATH
        try:
            keys = load_keyring(keyring)
            key = keys[args.key_id]
        except SigningError as exc:
            print(f"sign failed: {exc}")
            return 1
        except KeyError:
            print(f"sign failed: key {args.key_id!r} is not in keyring {keyring}")
            return 1
        try:
            signature = sign_plugin(args.target, key, args.key_id)
        except SigningError as exc:
            print(f"sign failed: {exc}")
            return 1
        print(f"Signed {args.target} with key {args.key_id!r} "
              f"({len(signature['files'])} file(s) covered).")
        return 0
    if args.action == "verify":
        from .signing import (
            DEFAULT_KEYRING_PATH,
            SigningError,
            load_keyring,
            verify_plugin,
            verify_plugin_zip,
        )

        if not args.target:
            print("Usage: plugin verify <plugin-directory-or-zip> [--keyring FILE]")
            return 2
        trusted_keys = None
        keyring = Path(args.keyring) if args.keyring else DEFAULT_KEYRING_PATH
        if keyring.is_file():
            try:
                trusted_keys = load_keyring(keyring)
            except SigningError as exc:
                print(f"verify failed: {exc}")
                return 1
        target = Path(args.target)
        if target.is_file() and target.suffix.lower() == ".zip":
            result = verify_plugin_zip(target, trusted_keys)
        else:
            result = verify_plugin(target, trusted_keys, check_files=True)
        print(f"{args.target}: signature {result.status}"
              + (f" (key {result.key_id})" if result.key_id else "")
              + f" — {result.message}")
        return 0 if result.status in ("verified", "unsigned") else 1
    if args.action == "publish":
        from .marketplace import publish_plugin
        from .signing import (
            DEFAULT_KEYRING_PATH,
            SigningError,
            load_keyring,
        )

        if not args.target:
            print("Usage: plugin publish <plugin-directory> --keyring FILE "
                  "[--key-id ID] [--output FILE]")
            return 2
        keyring = Path(args.keyring) if args.keyring else DEFAULT_KEYRING_PATH
        try:
            keys = load_keyring(keyring)
            key = keys[args.key_id]
        except SigningError as exc:
            print(f"publish failed: {exc}")
            return 1
        except KeyError:
            print(f"publish failed: key {args.key_id!r} is not in keyring {keyring}")
            return 1
        try:
            package = publish_plugin(args.target, args.output, key, args.key_id,
                                     overwrite=args.overwrite)
        except PluginInstallError as exc:
            print(f"publish failed: {exc}")
            return 1
        except SigningError as exc:
            print(f"publish failed: {exc}")
            return 1
        print(f"Published {package['name']} v{package['version']} to "
              f"{package['path']} (signed with key {package['key_id']!r}, "
              f"self-verified; {len(package['files'])} file(s)).")
        return 0
    if args.action == "scaffold":
        if not args.target:
            print("Usage: plugin scaffold <directory> [--name NAME]")
            return 2
        from .loader import manifest_template, scaffold_plugin

        data = manifest_template()
        if args.name:
            data["name"] = args.name
        try:
            scaffold_plugin(args.target, data)
        except ValueError as exc:
            print(f"Scaffold failed: {exc}")
            return 1
        print(f"Scaffolded starter plugin in {args.target}.")
        return 0
    return 2


def _run_harness_test(target: str, tool_name: str | None) -> int:
    """Load *target* in the testing harness and call one tool.

    This is the AD.5 plugin testing framework's CLI: the harness
    loads the plugin from a temp directory (never the real plugins
    dir), so a test never installs anything. Exit 0 = the tool ran
    and returned a value; 1 = load or call failed (the error is
    printed, never swallowed).
    """
    target_path = Path(target)
    if not target_path.is_dir():
        print(f"Not a plugin directory: {target}")
        return 2
    try:
        from .manifest import load_manifest

        manifest = load_manifest(target_path)
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        # A bad manifest is a test failure, printed plainly.
        print(f"Test failed: cannot read manifest: {exc}")
        return 1
    tool = tool_name or sorted(manifest.tool_names)[0]
    with PluginTestHarness() as harness:
        try:
            plugin = harness.load_plugin_from_source(
                manifest.name,
                json.loads(
                    (target_path / "plugin.json").read_text(encoding="utf-8")),
                (target_path / manifest.entry_point).read_text(encoding="utf-8"),
                entry_point=manifest.entry_point,
            )
            result = harness.run_tool(plugin, tool, {})
        except Exception as exc:  # noqa: BLE001 - DELIBERATE broad: the harness runs arbitrary plugin code; ANY harness failure is the test result
            print(f"Test failed: {exc}")
            return 1
    print(f"Test passed: {manifest.name} tool {tool!r} returned {result!r}.")
    if harness.denials:
        print(f"Note: {len(harness.denials)} sandbox denial(s) recorded "
              f"during the test (see harness.denials).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

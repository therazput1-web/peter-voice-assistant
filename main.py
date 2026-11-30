"""Entry point: ``python main.py [--text] [--version]``."""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from peter import __version__
from peter.assistant import Assistant
from peter.config import Config
from peter.features import HISTORY_FILE, MEMORY_FILE, SCHEDULES_FILE
from peter.logging_config import setup_logging
from peter.sync import DEFAULT_SYNC_FILE, export_sync_file, import_sync_file

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="peter",
        description="Peter — a voice-controlled personal assistant for Windows.",
    )
    parser.add_argument(
        "--text",
        action="store_true",
        help="Type commands instead of speaking (no microphone needed).",
    )
    parser.add_argument(
        "--wake-word",
        action="store_true",
        help="Wait for 'Hey Peter' before listening (voice mode only).",
    )
    parser.add_argument(
        "--conversation",
        action="store_true",
        help="After each reply, keep listening ~8s for a follow-up without the wake word.",
    )
    parser.add_argument(
        "--hud",
        action="store_true",
        help="Open the Tkinter HUD dashboard window at startup.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use on-device Vosk speech recognition (needs a model, see README).",
    )
    parser.add_argument(
        "--gemini",
        action="store_true",
        help="Allow the optional Gemini AI fallback (key stays on this device).",
    )
    parser.add_argument(
        "--llm",
        action="store_true",
        help="Use the on-device LLM brain (default on when a model is "
        "downloaded; see README for the one-time setup).",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Do not use the on-device LLM brain for this run.",
    )
    parser.add_argument(
        "--lang",
        choices=["hi", "en", "bho"],
        default=None,
        help="Reply language: Hindi, English or Bhojpuri (default: from config.json).",
    )
    parser.add_argument(
        "--tts",
        choices=["auto", "piper"],
        default=None,
        help="Voice engine: auto (default) or piper for the natural Hindi voice (needs the one-time voice download, see README).",
    )
    parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Start the read-only local web dashboard on 127.0.0.1 and print its URL.",
    )
    parser.add_argument(
        "--telegram",
        action="store_true",
        help="Also answer on Telegram (needs telegram_token.txt or "
        "PETER_TELEGRAM_TOKEN; a separate bot from @alex_bot).",
    )
    parser.add_argument(
        "--battery-saver",
        action="store_true",
        help="Battery saver: wake word off, nudges off, short replies.",
    )
    parser.add_argument(
        "--benchmark",
        action="store_true",
        help="Run the offline latency benchmark (fixed command list, "
        "no microphone/network) and print the timing table.",
    )
    parser.add_argument(
        "--version", action="store_true", help="Print the version and exit."
    )
    parser.add_argument(
        "--config",
        default=None,
        help=(
            "Path to config.json (default: ~/.peter/profile/config.json, "
            "then ./config.json, then ./config.example.json)."
        ),
    )
    # Sync subcommand: `python main.py sync export [file]` / `sync import [file]`
    parser.add_argument("command", nargs="?", choices=["sync"])
    parser.add_argument("sync_action", nargs="?", choices=["export", "import"])
    parser.add_argument("sync_file", nargs="?", default=None)
    return parser


def run_sync(action: str, sync_file: str | None) -> int:
    """`peter sync export|import` — move memory + reminders by hand.

    Nothing is uploaded: the file is written locally and the user moves
    it to the other device himself.
    """
    path = sync_file or os.path.join(PROJECT_ROOT, DEFAULT_SYNC_FILE)
    if action == "export":
        result = export_sync_file(
            PROJECT_ROOT,
            os.path.join(PROJECT_ROOT, MEMORY_FILE),
            os.path.join(PROJECT_ROOT, SCHEDULES_FILE),
            None,
            path,
            expenses_path=os.path.join(PROJECT_ROOT, "expenses.json"),
            deadlines_path=os.path.join(PROJECT_ROOT, "deadlines.json"),
            habits_path=os.path.join(PROJECT_ROOT, "habits.json"),
            alarms_path=os.path.join(PROJECT_ROOT, "alarms.json"),
        )
        if result:
            print(f"Sync file saved to {result}.")
            print(
                "Move it to your other device yourself (USB, cable or as a "
                "file) and run: python main.py sync import"
            )
            return 0
        print("Could not write the sync file.")
        return 1
    counts = import_sync_file(
        os.path.join(PROJECT_ROOT, MEMORY_FILE),
        os.path.join(PROJECT_ROOT, SCHEDULES_FILE),
        None,
        path,
        expenses_path=os.path.join(PROJECT_ROOT, "expenses.json"),
        deadlines_path=os.path.join(PROJECT_ROOT, "deadlines.json"),
        habits_path=os.path.join(PROJECT_ROOT, "habits.json"),
        alarms_path=os.path.join(PROJECT_ROOT, "alarms.json"),
    )
    if counts is None:
        print(f"Could not read the sync file: {path}")
        return 1
    print(
        f"Sync imported from {path}: {counts['memory']} memories, "
        f"{counts['schedules']} reminders, "
        f"{counts.get('expenses', 0)} expenses, "
        f"{counts.get('deadlines', 0)} deadlines, "
        f"{counts.get('habits', 0)} habits, "
        f"{counts.get('alarms', 0)} alarms merged."
    )
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"Peter {__version__}")
        return 0
    if args.command == "sync":
        if args.sync_action not in ("export", "import"):
            print("Usage: python main.py sync export [file] | sync import [file]")
            return 2
        return run_sync(args.sync_action, args.sync_file)
    if args.benchmark:
        # Offline latency harness (v3.6.0 A6): text mode, fixed
        # command list, no microphone, no network, no model.
        from peter.latency import format_benchmark, run_benchmark

        setup_logging(PROJECT_ROOT)
        config = Config.load(args.config, project_root=PROJECT_ROOT)
        assistant = Assistant(config, PROJECT_ROOT, text_mode=True)
        rows = run_benchmark(assistant)
        print(format_benchmark(rows))
        return 0
    setup_logging(PROJECT_ROOT)
    config = Config.load(args.config, project_root=PROJECT_ROOT)
    if args.lang:
        config.language = {"hi": "hi-IN", "en": "en-IN", "bho": "bho-IN"}[args.lang]
    if args.tts:
        config.tts_engine = args.tts
    if args.offline:
        config.offline = True
    if args.gemini:
        config.gemini_enabled = True
    if args.llm:
        config.llm_enabled = True
    if args.no_llm:
        config.llm_enabled = False
    if args.battery_saver:
        config.battery_saver = True
    assistant = Assistant(config, PROJECT_ROOT, text_mode=args.text)
    assistant.wake_word = args.wake_word
    assistant.conversation_mode = args.conversation
    if args.telegram:
        assistant.start_telegram()
    if args.dashboard:
        url = assistant.start_web_dashboard()
        print(f"Peter dashboard: {url} (read-only, this device only)")
    if args.hud:
        from peter import hud

        hud.show_hud(assistant)
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Entry point: ``python main.py [--text] [--version]``."""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from peter import __version__
from peter.assistant import Assistant
from peter.config import Config
from peter.features import MEMORY_FILE, SCHEDULES_FILE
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
        "--dashboard-tls-cert",
        default=None,
        help="TLS certificate for the dashboard (LAN use; needs "
        "--dashboard-tls-key too). Without these the dashboard is "
        "plain HTTP on localhost only.",
    )
    parser.add_argument(
        "--dashboard-tls-key",
        default=None,
        help="TLS private key for the dashboard (see --dashboard-tls-cert).",
    )
    parser.add_argument(
        "--telegram",
        action="store_true",
        help="Also answer on Telegram (needs telegram_token.txt or "
        "PETER_TELEGRAM_TOKEN; use a new bot from BotFather, not a token from another assistant).",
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
        "--token-rotate",
        action="store_true",
        help="Replace the dashboard token with a fresh one, print it "
        "once, then exit. The old token stops working immediately.",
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
    # Setup subcommand: `python main.py setup [--profile NAME]`
    parser.add_argument(
        "command",
        nargs="?",
        choices=["sync", "setup", "db", "emergency-stop", "emergency-resume",
                 "memory", "gbnf", "trace", "agent", "brain"],
    )
    # Free text on purpose: the same slot carries the sub-action for
    # sync/db/memory (validated by each handler, which prints its own
    # usage) and the query for `agent` ("what is the time"), which is
    # not one of those actions.
    parser.add_argument("sync_action", nargs="?", default=None)
    parser.add_argument("sync_file", nargs="?", default=None)
    parser.add_argument("sync_extra", nargs="?", default=None)
    parser.add_argument(
        "--profile",
        default=None,
        help="Use a named local profile (~/.peter/profiles/NAME) for this run.",
    )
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


def run_db(action: str) -> int:
    """`peter db migrate|status` — the single SQLite store (F1.8)."""
    from peter.knowledge import profile_dir
    from peter.store import PeterStore, default_db_path, migrate_from_json

    store = PeterStore()
    if action == "status":
        print(f"peter.db: {default_db_path()}")
        print(f"schema version: {store.meta_get('schema_version')}")
        for table in ("memories", "expenses", "deadlines", "audit_log", "jobs"):
            count = store.conn.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"  {table}: {count}")
        return 0
    result = migrate_from_json(store, PROJECT_ROOT, profile_dir())
    for filename, rows in sorted(result["imported"].items()):
        print(f"  {filename}: {rows} typed rows imported (raw preserved)")
    print(f"peter.db ready: {default_db_path()}")
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"Peter {__version__}")
        return 0
    if args.token_rotate:
        from peter.dashboard import rotate_token

        token, written = rotate_token()
        if written:
            print(
                "New dashboard token (paste it once into the Peter app; "
                f"the old token no longer works): {token}"
            )
        else:
            print("Could not write the new dashboard token.")
            return 1
        return 0
    if args.command == "emergency-stop":
        from peter.emergency import engage

        engage("main.py emergency-stop")
        print("Emergency stop is on. Peter will not start anything new.")
        return 0
    if args.command == "emergency-resume":
        from peter.emergency import disengage

        if disengage():
            print("Emergency stop is off. Peter is back.")
        else:
            print("Emergency stop wasn't on.")
        return 0
    if args.command == "db":
        if args.sync_action not in ("migrate", "status"):
            print("Usage: python main.py db migrate | db status")
            return 2
        return run_db(args.sync_action)
    if args.command == "memory":
        # F1.25/F1.26: inspect / export / import / delete stored memories.
        from peter.store import PeterStore

        store = PeterStore()
        if args.sync_action == "list":
            for row in store.list_memories(limit=50):
                print(f"[{row['id']}] ({row['category']}) {row['text']}")
            return 0
        if args.sync_action == "export":
            path = args.sync_file or os.path.join(PROJECT_ROOT, "memories.json")
            print(f"Exported {store.export_memories(path)} memories to {path}.")
            return 0
        if args.sync_action == "import":
            if not args.sync_file:
                print("Usage: python main.py memory import <file>")
                return 2
            print(f"Imported {store.import_memories(args.sync_file)} new memories.")
            return 0
        if args.sync_action == "delete":
            if not args.sync_file or not args.sync_file.isdigit():
                print("Usage: python main.py memory delete <id>")
                return 2
            print("Deleted." if store.delete_memory(int(args.sync_file))
                  else "No memory with that id.")
            return 0
        if args.sync_action == "edit":
            if not args.sync_file or not args.sync_file.isdigit() or not args.sync_extra:
                print("Usage: python main.py memory edit <id> <new text>")
                return 2
            ok = store.update_memory(int(args.sync_file), args.sync_extra)
            print("Updated." if ok else "No memory with that id.")
            return 0
        print("Usage: python main.py memory list | export [file] | "
              "import <file> | delete <id> | edit <id> <new text>")
        return 2
    if args.command == "gbnf":
        # F1.16: print the GBNF grammar generated from the tool registry.
        from peter.gbnf import generate

        text = generate()
        if args.sync_file:
            with open(args.sync_file, "w", encoding="utf-8") as handle:
                handle.write(text)
            print(f"Grammar written to {args.sync_file}.")
        else:
            print(text, end="")
        return 0
    if args.command == "trace":
        # F1.15: replay a recorded turn through the router.
        from peter.trace import TraceLogger, replay

        if args.sync_action == "replay" and args.sync_file:
            result = replay(args.sync_file)
            if result is None:
                print(f"No trace with id {args.sync_file}.")
                return 1
            print(f"query: {result['query']}")
            print(f"recorded: {result['recorded_tool']}  "
                  f"replayed: {result['replayed_tool']}  "
                  f"match: {result['match']}")
            return 0 if result["match"] else 1
        for entry in TraceLogger().read_all()[-5:]:
            route = entry.get("route") or {}
            print(f"{entry.get('trace_id')}  {entry.get('query')}  -> "
                  f"{route.get('tool')} ({route.get('confidence')})")
        return 0
    if args.command == "setup":
        from peter.wizard import run_setup_wizard

        run_setup_wizard(profile_name=args.profile)
        return 0
    if args.command == "agent":
        # Phase 2 (A2.1): run one query through the agent loop in text
        # mode and print the plan, the steps and the replies. Write and
        # sensitive tools are only PROPOSED, never executed — the loop
        # returns awaiting_confirmation and the proposal is printed for
        # the user to confirm in an interactive run.
        from peter.agent import AgentLoop

        if not args.sync_action:
            print('Usage: python main.py agent "what is the time and '
                  'how much did I spend today"')
            return 2
        setup_logging(PROJECT_ROOT)
        config = Config.load(args.config, project_root=PROJECT_ROOT)
        assistant = Assistant(config, PROJECT_ROOT, text_mode=True)
        loop = AgentLoop(ctx=assistant, store=getattr(assistant, "store", None))
        run = loop.run(args.sync_action)
        print(f"status: {run.status}  ({run.latency_ms} ms)")
        for step in run.steps:
            print(f"  [{step.tool}] {step.status} "
                  f"(confidence {step.confidence}, verified={step.verified})")
            if step.reply:
                print(f"    -> {step.reply}")
            if step.detail:
                print(f"    detail: {step.detail}")
        if run.clarification:
            print(f"clarification: {run.clarification}")
        if run.proposal:
            print(f"proposal (not executed): {run.proposal}")
        return 0
    if args.command == "brain":
        # Phase 2 (A2.8): show which brain is active and why.
        from peter.brain import Brain

        if args.sync_action != "status":
            print("Usage: python main.py brain status")
            return 2
        config = Config.load(args.config, project_root=PROJECT_ROOT)
        brain = Brain(config=config, project_root=PROJECT_ROOT)
        status = brain.status()
        print(f"mode: {status['mode']}")
        print(f"cloud allowed (opt-in + key): {status['cloud_allowed']}")
        if status["cloud_block_reason"]:
            print(f"cloud blocked: {status['cloud_block_reason']}")
        print(f"last provider: {status['last_provider']}")
        for name, health in status["providers"].items():
            print(f"  provider {name}: {health}")
        return 0
    if args.profile:
        # Named profile for this run: point the profile loader at it.
        from peter.profiles import profile_dir as _named_profile_dir

        os.environ["PETER_PROFILE_DIR"] = _named_profile_dir(args.profile)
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
    if not config.user_name:
        # First run without a profile: point at setup, do not block.
        from peter.knowledge import profile_dir as _profile_dir

        if not os.path.exists(os.path.join(_profile_dir(), "config.json")):
            print(
                "No profile yet — run `python main.py setup` to introduce "
                "yourself (name, language, city). Peter works without it "
                "and calls you 'friend'."
            )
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
        url = assistant.start_web_dashboard(
            tls_certfile=args.dashboard_tls_cert,
            tls_keyfile=args.dashboard_tls_key,
        )
        print(f"Peter dashboard: {url} (read-only, this device only)")
    if args.hud:
        from peter import hud

        hud.show_hud(assistant)
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

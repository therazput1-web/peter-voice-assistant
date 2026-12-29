"""Entry point: ``python main.py [--text] [--version]``."""

from __future__ import annotations

import argparse
import os
import sqlite3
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
        "--dashboard-host",
        default="127.0.0.1",
        choices=["127.0.0.1", "localhost", "0.0.0.0"],  # nosec B104 -- 0.0.0.0 is an explicit opt-in; default is localhost
        help="Dashboard bind address (Phase 7): 127.0.0.1 by default "
        "(localhost only). 0.0.0.0 binds the LAN — needed for Docker's "
        "published port 8765 — and only makes sense with the dashboard "
        "token set (state-changing endpoints stay token-gated).",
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
        "--check-update",
        action="store_true",
        help="Check GitHub Releases for a newer Peter version and exit "
             "(check only, never installs; Phase 8, 2F.34).",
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
                 "memory", "gbnf", "trace", "agent", "brain", "voice",
                 "pairing", "phone", "sms-autopilot", "plan", "goals",
                 "reminders", "proactive", "report", "plugin", "workflow",
                 "agent-custom", "model", "voice-profile", "analytics",
                 "collaborate", "beta", "failures", "backup", "key", "update",
                 "run-supervised", "failure-report", "telemetry"],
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
    # Phase 4 (V3.1): `python main.py voice retrain --positives DIR
    # --negatives DIR [--model FILE] [--threshold 0.7]`
    parser.add_argument("--positives", default=None,
                        help="Folder of 'Hey Peter' WAV clips (voice retrain).")
    parser.add_argument("--negatives", default=None,
                        help="Folder of non-wake WAV clips (voice retrain).")
    parser.add_argument("--model", default=None,
                        help="ONNX model file (voice retrain / voice talk).")
    parser.add_argument("--threshold", type=float, default=0.7,
                        help="Wake-word score threshold (voice retrain).")
    parser.add_argument("--play", action="store_true",
                        help="Play synthesised audio (voice talk).")
    return parser


def run_phase7(command: str, args) -> int:
    """Phase 7 commands: plugin / workflow / agent-custom / model /
    voice-profile / analytics / collaborate.

    ``args`` is the parsed argparse namespace; ``sync_action`` carries
    the sub-action, ``sync_file`` the target, ``sync_extra`` the extra
    argument (see the usage lines below).
    """
    import json as _json

    if command == "plugin":
        # `python main.py plugin <cli args...>` — the plugin CLI owns
        # its own parser; the free-text slots carry its arguments.
        from peter.plugins import cli as _plugin_cli

        rest = [a for a in (args.sync_action, args.sync_file, args.sync_extra)
                if a]
        return _plugin_cli.main(rest)
    if command == "analytics":
        from peter.analytics import analytics, format_analytics

        print(format_analytics(analytics()))
        return 0
    if command == "collaborate":
        # `python main.py collaborate "query" agent1 agent2`
        from peter.agents import collaborate
        from peter.store import PeterStore

        if not args.sync_action or not args.sync_file:
            print('Usage: python main.py collaborate "query" <agent> [<agent> ...]')
            return 2
        agents = [args.sync_file] + ([args.sync_extra] if args.sync_extra else [])
        try:
            result = collaborate(args.sync_action, agents, store=PeterStore())
        except ValueError as exc:
            print(str(exc))
            return 1
        for turn in result["turns"]:
            print(f"[{turn['agent']}] {turn['status']}: {turn['reply']}")
        return 0
    if command == "workflow":
        # list | run <name> [--confirm via sync_extra=confirm] |
        # save <file> | validate <file>
        from peter.store import PeterStore
        from peter.workflows import (
            WorkflowRunner, list_workflows, save_workflow,
            validate_workflow,
        )

        action = args.sync_action
        if action in (None, "list"):
            workflows = list_workflows()
            if not workflows:
                print("No workflows saved yet.")
                return 0
            for item in workflows:
                print(f"- {item['name']}: {item['description']} "
                      f"({item['steps']} steps)")
            return 0
        if action == "save" and args.sync_file:
            try:
                data = _json.loads(open(args.sync_file, encoding="utf-8").read())
            except (OSError, ValueError) as exc:
                print(f"Cannot read {args.sync_file}: {exc}")
                return 1
            try:
                path = save_workflow(data)
            except ValueError as exc:
                print(str(exc))
                return 1
            print(f"Saved workflow {data['name']} to {path}.")
            return 0
        if action == "validate" and args.sync_file:
            try:
                data = _json.loads(open(args.sync_file, encoding="utf-8").read())
            except (OSError, ValueError) as exc:
                print(f"Cannot read {args.sync_file}: {exc}")
                return 1
            errors = validate_workflow(data)
            if errors:
                print("Invalid workflow:")
                for error in errors:
                    print(f"  - {error}")
                return 1
            print(f"Workflow {data.get('name')} is valid "
                  f"({len(data['steps'])} steps).")
            return 0
        if action == "run" and args.sync_file:
            runner = WorkflowRunner(store=PeterStore())
            try:
                record = runner.run_named(
                    args.sync_file, confirmed=(args.sync_extra == "confirm"))
            except (FileNotFoundError, ValueError) as exc:
                print(str(exc))
                return 1
            print(f"status: {record['status']}  (run_id {record['run_id']})")
            for step in record.get("steps", []):
                print(f"  [{step['tool']}] {step['status']}: {step['reply']}")
            if record["status"] == "awaiting_confirmation":
                print("Run again with 'confirm' as the extra argument to "
                      "execute the write steps.")
            return 0
        print("Usage: python main.py workflow list | run <name> [confirm] | "
              "save <file> | validate <file>")
        return 2
    if command == "agent-custom":
        # list | create <definition.json> | delete <name> | run <name> <query>
        import json as _json2

        from peter.custom_agents import (
            build_custom_agent, create_definition, delete_definition,
            list_definitions,
        )

        action = args.sync_action
        if action in (None, "list"):
            definitions = list_definitions()
            if not definitions:
                print("No custom agents yet.")
                return 0
            for item in definitions:
                print(f"- {item['name']}: {item['purpose']} "
                      f"(tools: {', '.join(item['tools'])})")
            return 0
        if action == "create" and args.sync_file:
            try:
                data = _json2.loads(open(args.sync_file, encoding="utf-8").read())
            except (OSError, ValueError) as exc:
                print(f"Cannot read {args.sync_file}: {exc}")
                return 1
            try:
                stored = create_definition(data)
            except ValueError as exc:
                print(str(exc))
                return 1
            print(f"Created custom agent {stored['name']!r} "
                  f"({len(stored['tools'])} tools).")
            return 0
        if action == "delete" and args.sync_file:
            print("Deleted." if delete_definition(args.sync_file)
                  else f"No custom agent named {args.sync_file!r}.")
            return 0
        if action == "run" and args.sync_file and args.sync_extra:
            setup_logging(PROJECT_ROOT)
            config = Config.load(args.config, project_root=PROJECT_ROOT)
            assistant = Assistant(config, PROJECT_ROOT, text_mode=True)
            try:
                agent = build_custom_agent(
                    args.sync_file,
                    store=getattr(assistant, "store", None), ctx=assistant)
            except ValueError as exc:
                print(str(exc))
                return 1
            result = agent.handle(args.sync_extra)
            print(f"status: {result.status}")
            for reply in result.replies:
                print(f"  -> {reply}")
            if result.status == "awaiting_confirmation":
                print(f"proposal (not executed): {result.proposal}")
            return 0
        print("Usage: python main.py agent-custom list | create <file> | "
              "delete <name> | run <name> <query>")
        return 2
    if command == "model":
        # list | status | select <local|gemini|model-file>
        from peter import model_selector as _ms

        action = args.sync_action
        config = Config.load(args.config, project_root=PROJECT_ROOT)
        if action in (None, "list", "status"):
            info = _ms.status(config, PROJECT_ROOT)
            print(f"Selected: {info['selection']['provider']}"
                  + (f" ({info['selection']['model']})"
                     if info['selection']['model'] else " (default model)"))
            if info["local_models"]:
                print("Downloaded local models: " + ", ".join(
                    m["name"] for m in info["local_models"]))
            else:
                print("No local model downloaded yet.")
            for provider in info["providers"]:
                print(f"Provider {provider['name']}: "
                      + ("available. " if provider["available"]
                         else "not available. ") + provider["note"])
            return 0
        if action == "select" and args.sync_file:
            name = args.sync_file
            provider = name if name in ("local", "gemini") else "local"
            model = None if name in ("local", "gemini") else name
            try:
                chosen = _ms.select(provider, model, config=config,
                                    project_root=PROJECT_ROOT)
            except ValueError as exc:
                print(str(exc))
                return 1
            print(f"Model selection: {chosen['provider']}"
                  + (f" ({chosen['model']})" if chosen["model"] else ""))
            return 0
        print("Usage: python main.py model list | status | "
              "select <local | gemini | model-file>")
        return 2
    if command == "voice-profile":
        # list | add <name> [hi|en|bho] | delete <name> |
        # wake-word register <phrase> | wake-word list |
        # wake-word evaluate <phrase> --positives DIR --negatives DIR [--model FILE]
        from peter.voice import profiles as _vp

        action = args.sync_action
        if action in (None, "list"):
            profiles = _vp.list_profiles()
            words = _vp.list_wake_words()
            print(f"Active wake word: {_vp.active_wake_word()}")
            for word in words:
                print(f"  wake word {word['phrase']!r}: {word['status']}"
                      + (f" (model: {word.get('model_path')})"
                         if word.get("model_path") else ""))
            if not profiles:
                print("No voice profiles yet (profiles are hints only — "
                      "voice never authorises sensitive actions).")
                return 0
            for profile in profiles:
                print(f"- {profile['name']}: "
                      f"language {profile.get('preferred_language') or 'default'}"
                      + (f" — {profile['note']}" if profile.get("note") else ""))
            return 0
        if action == "add" and args.sync_file:
            language = args.sync_extra if args.sync_extra in ("hi", "en", "bho") else None
            try:
                profile = _vp.add_profile(args.sync_file,
                                          preferred_language=language)
            except ValueError as exc:
                print(str(exc))
                return 1
            print(f"Added voice profile {profile['name']!r} "
                  "(hint only — voice never authorises sensitive actions).")
            return 0
        if action == "delete" and args.sync_file:
            print("Deleted." if _vp.delete_profile(args.sync_file)
                  else f"No voice profile named {args.sync_file!r}.")
            return 0
        if action == "wake-word" and args.sync_file == "register" and args.sync_extra:
            try:
                entry = _vp.register_wake_word(args.sync_extra,
                                               model_path=args.model or None)
            except ValueError as exc:
                print(str(exc))
                return 1
            print(f"Registered candidate wake word {entry['phrase']!r}. "
                  "It does nothing until it clears the ship bars — "
                  "evaluate it with: voice-profile wake-word evaluate "
                  f"<phrase> --positives DIR --negatives DIR --model FILE")
            return 0
        if action == "wake-word" and args.sync_file == "evaluate" and args.sync_extra:
            if not args.positives or not args.negatives:
                print("Usage: python main.py voice-profile wake-word evaluate "
                      "<phrase> --positives DIR --negatives DIR [--model FILE]")
                return 2
            try:
                result = _vp.evaluate_wake_word(
                    args.sync_extra, args.positives, args.negatives,
                    model_path=args.model or None, threshold=args.threshold)
            except (ValueError, OSError) as exc:
                print(f"Evaluation failed: {exc}")
                return 1
            print(f"Wake word {result['phrase']!r}: {result['status']}")
            print(f"  TPR {result['eval']['tpr']}, "
                  f"FAR {result['eval']['far']}, "
                  f"'peter pan' {result['eval']['peter_pan_far']}")
            for reason in result.get("reasons") or []:
                print(f"  - {reason}")
            return 0 if result["status"] == "shipped" else 1
        print("Usage: python main.py voice-profile list | add <name> [hi|en|bho] | "
              "delete <name> | wake-word register <phrase> | "
              "wake-word evaluate <phrase> --positives DIR --negatives DIR "
              "[--model FILE]")
        return 2
    return 2


def run_phase8(command: str, args) -> int:
    """Phase 8 commands: beta / failures / backup / key /
    run-supervised / failure-report.

    ``args`` is the parsed argparse namespace; ``sync_action`` carries
    the sub-action, ``sync_file`` the target, ``sync_extra`` the extra
    argument (see the usage lines below).
    """
    import sys as _sys

    from peter.store import PeterStore

    if command == "failure-report":
        # `failure-report` — render the Android failure report from
        # the tracker (P1 item 20). Prints the report, exits 0.
        from peter.beta import render_failure_report

        store = PeterStore()
        try:
            print(render_failure_report(store))
        finally:
            store.close()
        return 0
    if command == "beta":
        # `beta submit <category> "<text>"` | `beta list [category]` |
        # `beta summary`
        from peter.beta import (CATEGORIES, feedback_summary, list_feedback,
                                submit_feedback)

        action = args.sync_action
        if action == "submit" and args.sync_file and args.sync_extra:
            category = args.sync_file
            if category not in CATEGORIES:
                print(f"Unknown category {category!r} "
                      f"(allowed: {', '.join(CATEGORIES)})")
                return 2
            store = PeterStore()
            try:
                row = submit_feedback(store, args.sync_extra,
                                      category=category)
            except ValueError as exc:
                print(str(exc))
                return 1
            finally:
                store.close()
            print(f"Feedback #{row['id']} recorded ({category}). Thank you — "
                  "a real person will read it; nothing here is faked.")
            return 0
        if action in (None, "list"):
            if args.sync_file is not None and args.sync_file not in CATEGORIES:
                print(f"Unknown category {args.sync_file!r} "
                      f"(allowed: {', '.join(CATEGORIES)})")
                return 2
            store = PeterStore()
            try:
                rows = list_feedback(store, category=args.sync_file)
            finally:
                store.close()
            if not rows:
                print("No beta feedback yet.")
                return 0
            for row in rows:
                print(f"#{row['id']} [{row['category']}/{row['status']}] "
                      f"{row['created_at']}: {row['text']}")
            return 0
        if action == "summary":
            store = PeterStore()
            try:
                summary = feedback_summary(store)
            finally:
                store.close()
            print(f"Beta feedback: {summary['total']} total; "
                  f"by category {summary['by_category']}; "
                  f"by status {summary['by_status']}.")
            return 0
        print('Usage: python main.py beta submit <category> "<text>" | '
              'beta list [category] | beta summary')
        return 2
    if command == "failures":
        # `failures list` | `failures seed` | `failures summary` |
        # `failures fix <id>`
        from peter.beta import (failure_summary, list_failures,
                                seed_failures, set_failure_status)

        action = args.sync_action
        if action == "seed":
            store = PeterStore()
            try:
                result = seed_failures(store)
            finally:
                store.close()
            print(f"Failure tracker seeded: {result['inserted']} inserted, "
                  f"{result['already_present']} already present "
                  "(recorded failures only — nothing invented).")
            return 0
        if action in (None, "list"):
            store = PeterStore()
            try:
                rows = list_failures(store)
            finally:
                store.close()
            if not rows:
                print("No failures recorded. Seed the tracker with: "
                      "python main.py failures seed")
                return 0
            for row in rows:
                print(f"#{row['id']} [{row['status']}] {row['title']} "
                      f"({row['area']}, first seen {row['first_seen']})")
            return 0
        if action == "summary":
            store = PeterStore()
            try:
                summary = failure_summary(store)
            finally:
                store.close()
            print(f"Failures: {summary['total']} total, "
                  f"{summary['open']} open, {summary['fixed']} fixed.")
            return 0
        if action == "fix" and args.sync_file:
            try:
                failure_id = int(args.sync_file)
            except ValueError:
                print("Failure id must be an integer.")
                return 2
            store = PeterStore()
            try:
                ok = set_failure_status(store, failure_id, "fixed")
            finally:
                store.close()
            print(f"Failure #{failure_id} marked fixed."
                  if ok else f"No failure #{failure_id}.")
            return 0
        print("Usage: python main.py failures list | seed | summary | "
              "fix <id>")
        return 2
    if command == "key":
        # PETER 5.0 Phase 6 (item 6.3): device encryption key
        # status / rotation.
        # `key status` — health-check the key file (never creates
        # one, never prints key material).
        # `key rotate-request` — issue the confirmation nonce.
        # `key rotate <nonce>` — rotate, presenting the nonce back.
        # There is deliberately NO key backup/export command
        # (ADR 0012): the user copies memory_encryption.key
        # themselves — see docs/encrypted-memory-recovery.md.
        from peter.store import (check_device_key_health,
                                 request_key_rotation, rotate_device_key)

        action = args.sync_action
        if action == "status":
            report = check_device_key_health()
            print(f"Device key: {'present' if report['exists'] else 'MISSING'}"
                  f" (generation {report['generation']})")
            if report["exists"]:
                print(f"  size: {report['size_bytes']} bytes "
                      f"(expected 32)")
                print(f"  mode: {report['mode']} "
                      f"({'ok' if report['mode_ok'] else 'NOT 0o600'})")
                print(f"  round-trip check: "
                      f"{'ok' if report['round_trip_ok'] else 'FAILED'}")
            print(f"  previous generation key preserved: "
                  f"{'yes' if report['old_key_present'] else 'no'}")
            if report["problems"]:
                for problem in report["problems"]:
                    print(f"  PROBLEM: {problem}")
                print("See docs/encrypted-memory-recovery.md for the "
                      "recovery steps.")
                return 1
            print("Key is healthy.")
            return 0
        if action == "rotate-request":
            try:
                issued = request_key_rotation()
            except ValueError as exc:
                print(str(exc))
                return 1
            # PETER 5.0 Section 10, item 10.25: a rotation request
            # is audited (the nonce itself is never recorded).
            from peter.audit import record_key_rotation_requested

            try:
                store = PeterStore()
                try:
                    record_key_rotation_requested(
                        store, issued["expires_in_seconds"])
                finally:
                    store.close()
            except (OSError, sqlite3.Error):
                print("Warning: key rotation was requested but the "
                      "audit record could not be written.")
            print("Rotation requested. To confirm, run within "
                  f"{issued['expires_in_seconds'] // 60} minutes:")
            print(f"  python main.py key rotate {issued['nonce']}")
            print("The old key is preserved as memory_encryption.key.old "
                  "so exports/backups made with it stay importable; "
                  "only ONE previous generation is kept.")
            return 0
        if action == "rotate":
            if not args.sync_file:
                print("Usage: python main.py key rotate-request, then "
                      "python main.py key rotate <nonce>")
                return 2
            try:
                result = rotate_device_key(nonce=args.sync_file)
            except ValueError as exc:
                # PETER 5.0 Section 10, item 10.25: a failed
                # rotation (wrong / expired nonce) is audited — a
                # guessing attack against the nonce shows up here.
                # The nonce itself is never recorded.
                from peter.audit import record_key_rotation_failed

                try:
                    store = PeterStore()
                    try:
                        record_key_rotation_failed(store, str(exc))
                    finally:
                        store.close()
                except (OSError, sqlite3.Error):
                    pass
                print(str(exc))
                return 1
            print(f"Key rotated: generation {result['old_generation']} -> "
                  f"{result['new_generation']}. Previous key preserved as "
                  f"{result['old_key_file']}.")
            try:
                store = PeterStore()
                try:
                    store.audit(
                        "key_rotation",
                        target=f"generation {result['old_generation']} -> "
                               f"{result['new_generation']}",
                        detail="previous key preserved as "
                               f"{result['old_key_file']}")
                finally:
                    store.close()
            except (OSError, sqlite3.Error):
                # the rotation already happened; audit is a record, not
                # a gate — but a missing audit record must be visible.
                print("Warning: key rotation succeeded but the audit "
                      "record could not be written.")
            return 0
        print("Usage: python main.py key status | key rotate-request | "
              "key rotate <nonce>")
        return 2
    if command == "backup":
        # `backup create [dest]` | `backup list [dest]` |
        # `backup restore <dir> confirm` |
        # `backup schedule [dest] [hours]` | `backup run-due [dest]`
        # (PETER 4.1 P9 item 175: scheduled backups).
        from peter.backup import (create_backup, default_backup_root,
                                  list_backups, restore_backup,
                                  schedule_backup_job, verify_backup)
        from peter.knowledge import profile_dir as _profile_dir

        action = args.sync_action
        dest_root = args.sync_file or default_backup_root()
        if action == "schedule":
            try:
                interval = float(args.sync_extra or 24)
            except ValueError:
                print("Backup interval must be a number of hours, e.g.: "
                      "python main.py backup schedule [dest] 24")
                return 2
            if interval <= 0:
                print("Backup interval must be positive (hours).")
                return 2
            store = PeterStore()
            try:
                job = schedule_backup_job(
                    store, interval_hours=interval, backup_root=dest_root)
            finally:
                store.close()
            print(f"Backup scheduled every {interval:g}h into {dest_root} "
                  f"(first run due now, job #{job['job_id']}).")
            return 0
        if action == "run-due":
            from peter.reliability import run_due_maintenance_jobs

            store = PeterStore()
            try:
                ran = run_due_maintenance_jobs(store, backup_root=dest_root)
            finally:
                store.close()
            if not ran:
                print("No maintenance jobs due.")
                return 0
            for row in ran:
                if row["outcome"] == "done" and row["name"] == "backup":
                    print(f"Backup created: {row['backup']['path']}")
                elif row["outcome"] == "done":
                    print(f"{row['name']}: done.")
                else:
                    print(f"{row['name']}: FAILED — {row.get('error')}")
            return 0 if all(r["outcome"] == "done" for r in ran) else 1
        if action in (None, "list"):
            backups = list_backups(dest_root)
            if not backups:
                print(f"No backups in {dest_root}.")
                return 0
            for row in backups:
                print(f"{row['name']}: "
                      f"{'verified' if row['ok'] else 'FAILED verification'} "
                      f"({len(row['files'])} files)"
                      f"{' [encrypted]' if row.get('encrypted') else ''}")
                for problem in row["problems"]:
                    print(f"  - {problem}")
            return 0
        if action == "create":
            # `backup create [dest] [encrypted|plaintext]` — the
            # token may sit in sync_file (no dest given) or
            # sync_extra (dest given). Backups are ENCRYPTED by
            # default (PETER 6.0 Phase 2, G7 — backups follow the
            # sealed live store); "plaintext" opts out explicitly.
            # "encrypted" is still accepted as a no-op token.
            encrypted = True
            dest = args.sync_file
            if dest == "encrypted":
                dest = None
            elif dest == "plaintext":
                dest, encrypted = None, False
            elif args.sync_extra == "plaintext":
                encrypted = False
            dest_root = dest or default_backup_root()
            store = PeterStore()
            db_path = store.db_path
            store.close()
            try:
                result = create_backup(db_path, dest_root,
                                       profile_dir=_profile_dir(),
                                       encrypted=encrypted)
            except (FileNotFoundError, ValueError) as exc:
                print(str(exc))
                return 1
            print(f"Backup created: {result['path']} "
                  f"({len(result['files'])} files, SHA-256 manifest)"
                  f"{' [encrypted]' if encrypted else ''}.")
            return 0
        if action == "restore" and args.sync_file:
            if args.sync_extra != "confirm":
                print("Restoring replaces the live database. Stop Peter "
                      "first, then run: python main.py backup restore "
                      f"{args.sync_file} confirm")
                return 2
            store = PeterStore()
            db_path = store.db_path
            store.close()
            try:
                result = restore_backup(args.sync_file, db_path,
                                        profile_dir=_profile_dir())
            except ValueError as exc:
                print(str(exc))
                return 1
            print(f"Restored: {', '.join(result['restored'])}.")
            return 0
        if action == "verify" and args.sync_file:
            check = verify_backup(args.sync_file)
            print("Backup verified."
                  if check["ok"] else
                  "Backup FAILED verification: " + "; ".join(check["problems"]))
            return 0 if check["ok"] else 1
        print("Usage: python main.py backup create [dest] [plaintext] | "
              "backup list [dest] | "
              "backup verify <dir> | backup restore <dir> confirm | "
              "backup schedule [dest] [hours] | backup run-due [dest]")
        return 2
    if command == "update":
        # PETER 4.1 P9 (item 188): update check + snapshot/rollback.
        # `python main.py update` (check only) |
        # `update snapshot` | `update list` | `update verify <name>` |
        # `update rollback [name] confirm`
        # The update module owns its own CLI; the free-text slots
        # carry its sub-action and arguments.
        from peter.update import main as _update_main

        rest = [a for a in (args.sync_action, args.sync_file, args.sync_extra)
                if a]
        return _update_main(rest)
    if command == "telemetry":
        # PETER 5.0 Phase 1 (item 1.10): privacy-controlled crash
        # telemetry — `telemetry on | off | status | summary`.
        # Default (no sub-action) is `status`: the consent state is
        # the thing the user must see before anything is recorded.
        from peter.telemetry import (
            format_summary,
            set_telemetry_opt_in,
            summarize_telemetry,
            telemetry_status,
        )

        action = args.sync_action or "status"
        if action == "on":
            if set_telemetry_opt_in(True):
                print("Crash telemetry ON (opted in).")
                print("Local-only: events are stored in "
                      "~/.peter/telemetry.jsonl and nothing is sent "
                      "anywhere. Say `telemetry off` to stop.")
                return 0
            print("Could not record the opt-in — check ~/.peter is writable.")
            return 1
        if action == "off":
            if set_telemetry_opt_in(False):
                print("Crash telemetry OFF (opted out). "
                      "No further events are recorded.")
                return 0
            print("Could not record the opt-out — check ~/.peter is writable.")
            return 1
        if action == "summary":
            status = telemetry_status()
            print("Telemetry opted in: "
                  f"{'yes' if status['opted_in'] else 'no'}")
            print(format_summary(summarize_telemetry()))
            return 0
        if action == "status":
            status = telemetry_status()
            print("Telemetry opted in: "
                  f"{'yes' if status['opted_in'] else 'no'}")
            print(f"Consent file: {status['consent_file']}")
            print(f"Log file: {status['log_file']}")
            print(f"Sharing: {status['sharing']}")
            if not status["opted_in"]:
                print("Run `telemetry on` to opt in (local-only).")
            return 0
        print("Usage: python main.py telemetry on | off | status | summary")
        return 2
    if command == "run-supervised":
        # `run-supervised [crashes]` — supervise the assistant loop
        # (default) or a main.py subcommand; `crashes` prints the log.
        import os as _os

        from peter.reliability import (DEFAULT_CRASH_LOG, read_crashes,
                                       run_supervised)
        from peter.telemetry import TelemetryRecorder

        if args.sync_action == "crashes":
            crashes = read_crashes(DEFAULT_CRASH_LOG)
            if not crashes:
                print("No crashes recorded.")
                return 0
            for entry in crashes:
                print(f"{entry['ts']} attempt {entry['attempt']}: "
                      f"exit {entry['exit_code']} — "
                      f"{' '.join(entry['command'])}")
            return 0
        max_restarts = int(
            _os.environ.get("PETER_SUPERVISOR_MAX_RESTARTS", "3"))
        if args.sync_action:
            # Supervise a main.py subcommand, e.g. `run-supervised agent
            # "what is the time"` — the slots carry the subcommand.
            sub = [a for a in (args.sync_action, args.sync_file,
                               args.sync_extra) if a]
            target = [_sys.executable, "main.py", *sub]
        else:
            target = [_sys.executable, "main.py", "--text"]
        # PETER 5.0 Phase 1 (item 1.10): forward crashes/recoveries
        # to the telemetry recorder. The recorder enforces its own
        # consent flag (default OFF), so this changes nothing for a
        # user who has not opted into telemetry.
        result = run_supervised(target, max_restarts=max_restarts,
                                telemetry=TelemetryRecorder())
        if result["exit_code"] == 0:
            print("Assistant exited cleanly "
                  f"({result['restarts']} restarts).")
            return 0
        print(f"Assistant stopped after {result['restarts']} restarts "
              f"(exit {result['exit_code']}). Crash log: {DEFAULT_CRASH_LOG}")
        return 1
    return 2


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
    """`peter db migrate|status` — the single SQLite store (F1.8).

    PETER 4.1 P9 (items 174/182): ``db check`` runs the integrity
    check (diagnostic only — it never recovers; restart Peter for
    the startup recovery) and ``db purge`` enforces the retention
    policy now.
    """
    from peter.knowledge import profile_dir
    from peter.store import PeterStore, default_db_path, migrate_from_json

    if action == "check":
        # Diagnostic only: open the store (raising on a corrupt DB
        # counts as a failed check), checkpoint, then check.
        db_path = default_db_path()
        if not os.path.exists(db_path):
            print(f"No database yet at {db_path} — nothing to check.")
            return 0
        store = None
        try:
            store = PeterStore()
            try:
                store.checkpoint("TRUNCATE")
            except sqlite3.Error:
                pass
            report = store.integrity_check()
        except (OSError, sqlite3.Error, ValueError) as exc:
            # A corrupt DB fails open here; a sealed store whose
            # key is gone (ValueError) fails open here too — and
            # that one is NOT fixed by a restart: the key file
            # must be restored (see
            # docs/encrypted-memory-recovery.md).
            print(f"Database check FAILED: {db_path} could not be opened ({exc}).")
            if "device key is missing" in str(exc):
                print("The device key file is missing — restore your "
                      "copy of memory_encryption.key into the profile "
                      "directory; a restart alone cannot recover it.")
            else:
                print("Restart Peter: the startup check recovers a corrupt "
                      "database from the latest verified backup.")
            return 1
        finally:
            if store is not None:
                try:
                    store.close()
                except (AttributeError, RuntimeError):
                    pass
        if report["ok"]:
            print(f"Database OK: {db_path} (integrity_check: ok).")
            return 0
        print(f"Database check FAILED: {db_path}")
        for error in report["errors"]:
            print(f"  - {error}")
        print("Restart Peter: the startup check recovers a corrupt "
              "database from the latest verified backup.")
        return 1
    store = PeterStore()
    if action == "status":
        print(f"peter.db: {default_db_path()}")
        print(f"schema version: {store.meta_get('schema_version')}")
        for table in ("memories", "expenses", "deadlines", "audit_log", "jobs"):
            count = store.conn.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # nosec B608 -- table is a fixed literal in this function, never user input
            print(f"  {table}: {count}")
        return 0
    if action == "purge":
        from peter.privacy import retention_policy_for_profile

        policy = retention_policy_for_profile(profile_dir())
        report = store.purge_expired(policy=policy)
        print(f"Purged expired data: {report['total']} rows "
              f"(memories {report['memories']}, "
              f"expenses {report['expenses']}, jobs {report['jobs']}, "
              f"audit_log {report['audit_log']}).")
        return 0
    result = migrate_from_json(store, PROJECT_ROOT, profile_dir())
    for filename, rows in sorted(result["imported"].items()):
        print(f"  {filename}: {rows} typed rows imported (raw preserved)")
    print(f"peter.db ready: {default_db_path()}")
    return 0


def run_voice(action: str, args) -> int:
    """`peter voice status|retrain|talk` — Phase 4 voice commands.

    * ``status`` — which voice backends are actually available on
      this machine, the shipped wake-word model's measured honesty
      note, the Bhojpuri TTS truth, and the latency budgets.
    * ``retrain`` — evaluate a wake-word model candidate with the
      Phase 4 harness (``--positives`` / ``--negatives`` folders of
      16 kHz mono WAV clips). Exit 0 = ship thresholds met, 1 =
      failed, 2 = dataset/scorer error. The retrain itself needs the
      user's voice recordings (B3) — this only measures a candidate.
    * ``talk <wav>`` — one voice turn from a WAV file, no microphone:
      STT -> agent loop -> streaming TTS. Prints the query, the
      reply, the per-stage latencies and which budgets were met.
      ``--play`` plays the synthesised audio; without it the audio
      is synthesised and reported, not played.
    """
    from peter.voice import bhojpuri as _bho
    from peter.voice import latency as _vlat

    if action == "status":
        from peter.hotword import HotwordDetector, find_model as find_hotword
        from peter.voice.stt import (
            find_stt_model_dir, find_sravaani_model, make_stt_engine,
        )

        print("Voice backends (this machine):")
        stt_dir = find_stt_model_dir("hi")
        print(f"  STT sherpa IndicConformer: "
              f"{'model present at ' + stt_dir if stt_dir else 'no model'}")
        vosk_dir = None
        try:
            from peter.offline import find_model as find_vosk

            vosk_dir = find_vosk()
        except (OSError, ValueError):
            vosk_dir = None
        print(f"  STT Vosk (incumbent): "
              f"{'model present at ' + vosk_dir if vosk_dir else 'no model'}")
        sravaani_dir = find_sravaani_model()
        print(f"  STT SraVaani (streaming candidate): "
              f"{'model present at ' + sravaani_dir if sravaani_dir else 'no model'}")
        engine = make_stt_engine(lang="hi")
        print(f"  STT default engine: {engine.backend} "
              f"({'available' if engine.available() else 'unavailable: ' + str(engine.error)})")
        from peter.piper_tts import PiperSpeaker

        piper = PiperSpeaker(lang="hi")
        print(f"  TTS Piper Hindi: "
              f"{'available' if piper.available() else 'unavailable (no package or voice model)'}")
        hotword_path = find_hotword(project_root=PROJECT_ROOT)
        detector = HotwordDetector(project_root=PROJECT_ROOT)
        print(f"  Wake word model: "
              f"{hotword_path if hotword_path else 'none found'} "
              f"({'loaded' if detector.available() else 'not loaded'})")
        print("  Wake word honesty (measured 1 Dec 2026, TTS clips, n=10/16):")
        print("    shipped model: TPR 1.00, FAR 0.38, 'peter pan' 0.83")
        print("    verdict: DO NOT SHIP (bars: TPR >= 0.90, FAR <= 0.05,")
        print("    'peter pan' < 0.50). Retrain needs the user's own")
        print("    voice recordings — see docs/voice/retrain-harness.md (B3).")
        bho = _bho.bhojpuri_tts_status()
        print(f"  Bhojpuri TTS: real voice: {bho['real_bhojpuri_voice']}; "
              f"MMS-TTS bho: {bho['mms_tts_bho']}")
        print(f"    fallback: {bho['fallback']} — {bho['fallback_disclosure']}")
        print(f"  Budgets: response start <= {_vlat.RESPONSE_START_MS:.0f} ms (1C.3); "
              f"first audio <= {_vlat.FIRST_AUDIO_MS:.0f} ms (2E.28).")
        return 0
    if action == "retrain":
        if not args.positives or not args.negatives:
            print("Usage: python main.py voice retrain --positives DIR "
                  "--negatives DIR [--model FILE] [--threshold 0.7]")
            return 2
        from peter.voice import retrain as _retrain

        return _retrain.main([
            "--positives", args.positives,
            "--negatives", args.negatives,
            "--model", args.model or "",
            "--threshold", str(args.threshold),
        ])
    if action == "talk":
        import wave

        if not args.sync_file:
            print("Usage: python main.py voice talk <wav file> [--play]")
            print("  WAV must be 16 kHz mono 16-bit PCM (no silent resampling).")
            return 2
        try:
            with wave.open(args.sync_file, "rb") as wav:
                if (wav.getframerate() != 16000 or wav.getnchannels() != 1
                        or wav.getsampwidth() != 2):
                    print(f"{args.sync_file}: expected 16 kHz mono 16-bit PCM, "
                          f"got {wav.getframerate()} Hz, "
                          f"{wav.getnchannels()} ch, "
                          f"{wav.getsampwidth() * 8}-bit.")
                    return 2
                pcm = wav.readframes(wav.getnframes())
        except (wave.Error, OSError) as exc:
            print(f"Could not read {args.sync_file}: {exc}")
            return 2
        setup_logging(PROJECT_ROOT)
        config = Config.load(args.config, project_root=PROJECT_ROOT)
        if args.lang:
            # --lang is honoured here too: the voice dispatch returns
            # before main()'s own --lang handling runs.
            config.language = {"hi": "hi-IN", "en": "en-IN",
                               "bho": "bho-IN"}[args.lang]
        assistant = Assistant(config, PROJECT_ROOT, text_mode=True)
        pipeline = assistant.voice_pipeline()
        if not args.play:
            # Synthesise and report, do not play: the CLI default.
            pipeline.speaker._on_audio = None
        turn = pipeline.handle_voice_pcm(pcm)
        print(f"heard: {turn.query}")
        print(f"reply: {turn.reply}")
        print(f"language: {turn.language}")
        print(f"latency: {_vlat.format_voice_latency(turn.stages)}")
        print(f"trace: {turn.trace_id}")
        return 0
    print("Usage: python main.py voice status | retrain | talk <wav> [--play]")
    return 2


def run_pairing(action: str, arg1: str | None, arg2: str | None,
                arg3: str | None = None) -> int:
    """`peter pairing ...` — authenticated pairing (Phase 5, 3D.28).

    * ``request [device name]`` — create a session, show the 6-digit
      code ON SCREEN (never spoken, never logged). The user types it
      on the phone, then runs ``verify``.
    * ``verify <session-id> <code>`` — the phone proved the code.
    * ``confirm <session-id> <laptop|phone>`` — one side confirms;
      both sides must confirm before the session pairs.
    * ``endpoint <session-id> <host:port>`` — record the phone's
      LAN endpoint (user-supplied only, never probed).
    * ``revoke <session-id>`` — permanently kill the session.
    * ``list`` — all sessions with their state.
    """
    from peter.android.link import default_store

    store = default_store()
    if action == "request":
        session = store.request_pairing(arg1 or "phone", "phone")
        _issued, code = store.issue_code(session.session_id)
        print(f"Session: {session.session_id}")
        print(f"Pairing code (on screen only — never spoken aloud): {code}")
        print("Type this code on your phone, then run:")
        print(f"  python main.py pairing verify {session.session_id} <code>")
        return 0
    if action == "verify":
        if not arg1 or not arg2:
            print("Usage: python main.py pairing verify <session-id> <code>")
            return 2
        try:
            session = store.verify_code(arg1, arg2)
        except ValueError as exc:
            print(f"Verification failed: {exc}")
            return 1
        print(f"Code verified for {session.device_name} ({session.state}).")
        print("Now confirm on BOTH devices:")
        print(f"  python main.py pairing confirm {arg1} laptop")
        print(f"  python main.py pairing confirm {arg1} phone")
        return 0
    if action == "confirm":
        if not arg1 or arg2 not in ("laptop", "phone"):
            print("Usage: python main.py pairing confirm <session-id> "
                  "laptop|phone")
            return 2
        try:
            session = store.confirm(arg1, arg2)
        except ValueError as exc:
            print(f"Confirmation failed: {exc}")
            return 1
        print(f"{arg2} confirmed ({session.state}).")
        if session.state.lower() == "paired":
            print("Paired. Record the phone's LAN endpoint to connect:")
            print(f"  python main.py pairing endpoint {arg1} <host:port>")
        return 0
    if action == "endpoint":
        if not arg1 or not arg2 or ":" not in arg2:
            print("Usage: python main.py pairing endpoint <session-id> "
                  "<host:port>")
            return 2
        host, _, port = arg2.rpartition(":")
        if not port.isdigit():
            print("Usage: python main.py pairing endpoint <session-id> "
                  "<host:port>")
            return 2
        try:
            session = store.set_endpoint(arg1, host, int(port))
        except ValueError as exc:
            print(f"Could not record the endpoint: {exc}")
            return 1
        print(f"Endpoint recorded for {session.device_name}: "
              f"{session.endpoint_host}:{session.endpoint_port}.")
        return 0
    if action == "revoke":
        if not arg1:
            print("Usage: python main.py pairing revoke <session-id>")
            return 2
        try:
            store.revoke(arg1)
        except ValueError as exc:
            print(f"Revocation failed: {exc}")
            return 1
        print(f"Session {arg1[:8]}… revoked permanently.")
        return 0
    if action == "list":
        sessions = store.list_sessions()
        if not sessions:
            print("No pairing sessions yet.")
            return 0
        for session in sessions:
            print(f"{session.session_id[:8]}…  {session.device_name}  "
                  f"{session.state}"
                  + (f"  {session.endpoint_host}:{session.endpoint_port}"
                     if session.endpoint_host else ""))
        return 0
    print("Usage: python main.py pairing request [name] | verify <id> <code> "
          "| confirm <id> laptop|phone | endpoint <id> <host:port> "
          "| revoke <id> | list")
    return 2


def run_phone(action: str, arg1: str | None, arg2: str | None) -> int:
    """`peter phone ...` — Android ecosystem status + opt-ins (Phase 5).

    * ``status`` — opt-ins, pairing sessions, battery/background report.
    * ``optin <integration> on|off`` — calendar/contacts/email/drive
      (and google_calendar/google_drive/google_gmail).
    * ``action <ACTION> on|off`` — per-action Accessibility opt-in
      (CLICK, SCROLL_FORWARD, TYPE_TEXT, …; all default OFF).
    * ``health`` — battery + background-reliability report.
    * ``connect <session-id>`` — open the encrypted channel to a
      paired phone (needs its stored endpoint + PETER_PHONE_CA)
      and report the handshake; closes at once.
    * ``sms <sender> <body>`` — run one incoming SMS through the
      autopilot call site (parse → opt-in gate → apply or pending).
    """
    from peter.android import battery as _battery
    from peter.android.link import default_store
    from peter.android.optins import ACCESSIBILITY_ACTIONS, OptInStore

    optins = OptInStore()
    if action == "status":
        status = optins.status()
        print("Accessibility actions opted in: "
              + (", ".join(status["accessibility_actions"]) or "none"))
        print("Integrations:")
        for name, enabled in status["integrations"].items():
            print(f"  {name}: {'on' if enabled else 'off'}")
        store = default_store()
        sessions = store.list_sessions()
        print(f"Pairing sessions: {len(sessions)}")
        for session in sessions:
            print(f"  {session.device_name} ({session.state})")
        return 0
    if action == "optin":
        if not arg1 or arg2 not in ("on", "off"):
            print("Usage: python main.py phone optin <integration> on|off")
            return 2
        if not optins.set_integration(arg1, arg2 == "on"):
            print(f"Unknown integration {arg1!r}.")
            return 2
        print(f"{arg1}: {'on' if arg2 == 'on' else 'off'}.")
        return 0
    if action == "action":
        if arg1 not in ACCESSIBILITY_ACTIONS or arg2 not in ("on", "off"):
            print("Usage: python main.py phone action <ACTION> on|off")
            print(f"Actions: {', '.join(ACCESSIBILITY_ACTIONS)}")
            return 2
        optins.set_action(arg1, arg2 == "on")
        print(f"Accessibility action {arg1}: {'on' if arg2 == 'on' else 'off'}.")
        print("The phone itself must also enable it in the app — "
              "this is the laptop-side opt-in only.")
        return 0
    if action == "health":
        report = _battery.reliability_report("laptop")
        print(f"Health: {report['health_status']}")
        battery = report["health"].get("battery") or {}
        print(f"Battery: {battery.get('percent', 'unavailable')}%")
        for item in report["background_limits"]:
            print(f"  {item['name']}: {item['impact']}")
        print(f"Note: {report['note']}")
        return 0
    if action == "connect":
        import os

        if not arg1:
            print("Usage: python main.py phone connect <session-id>")
            return 2
        from peter.android.link import DeviceLink

        store = default_store()
        pairing_session = store.get(arg1)
        if pairing_session is None or not pairing_session.endpoint_host:
            print("No stored endpoint for that session — run:")
            print(f"  python main.py pairing endpoint {arg1} <host:port>")
            return 1
        ca_path = os.environ.get("PETER_PHONE_CA", "")
        if not ca_path or not os.path.isfile(ca_path):
            print("Set PETER_PHONE_CA to the CA certificate file that "
                  "verifies the phone's server certificate.")
            return 1
        try:
            link = DeviceLink.from_paired_session(
                store, arg1, pairing_session.endpoint_host,
                pairing_session.endpoint_port, ca_path)
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"Could not connect to the phone: {exc}")
            return 1
        print(f"Connected to {pairing_session.device_name} over the encrypted "
              "channel (session authenticated).")
        link.close()
        return 0
    if action == "sms":
        if not arg1 or not arg2:
            print('Usage: python main.py phone sms <sender> "<body>"')
            return 2
        from peter import sms_autopilot as _autopilot

        result = _autopilot.process_incoming_sms(arg1, arg2)
        print(f"SMS: {result['status']}")
        if result.get("pending"):
            pending = result["pending"]
            print(f"  parsed: {pending.get('type')} "
                  f"{pending.get('amount')} {pending.get('merchant')}")
        if result.get("entry"):
            print(f"  applied as expense: {result['entry']}")
        return 0
    print("Usage: python main.py phone status | optin <name> on|off | "
          "action <ACTION> on|off | health | connect <session-id> | "
          "sms <sender> \"<body>\"")
    return 2


def run_sms_autopilot(action: str) -> int:
    """`peter sms-autopilot status|on|off` — the autopilot switch (Phase 5).

    Running ``on`` here IS the explicit opt-in (the user typed it);
    the default stays OFF, and ``off`` returns to pending-review.
    """
    from peter import sms_autopilot as _autopilot

    if action == "status":
        print("SMS autopilot: "
              + ("on" if _autopilot.is_autopilot_enabled(
                  _autopilot.AUTOPILOT_FILE) else "off (default)"))
        return 0
    if action == "on":
        _autopilot.set_autopilot_enabled(_autopilot.AUTOPILOT_FILE, True)
        print("SMS autopilot is on: parsed bank debits are applied "
              "automatically; credits are still never added.")
        return 0
    if action == "off":
        _autopilot.set_autopilot_enabled(_autopilot.AUTOPILOT_FILE, False)
        print("SMS autopilot is off: bank SMS stay pending for review.")
        return 0
    print("Usage: python main.py sms-autopilot status | on | off")
    return 2


def _attach_phone_link(assistant) -> None:
    """Attach a paired phone to the assistant when explicitly configured.

    Only when ``PETER_PHONE_SESSION`` + ``PETER_PHONE_CA`` are set:
    the session must be PAIRED and have a stored endpoint. Any
    failure prints one line and leaves the assistant without a
    phone link — startup never breaks over this.
    """
    import os

    session_id = os.environ.get("PETER_PHONE_SESSION", "")
    ca_path = os.environ.get("PETER_PHONE_CA", "")
    if not session_id or not ca_path:
        return
    try:
        from peter.android.link import DeviceLink, attach_device_link, default_store

        store = default_store()
        session = store.get(session_id)
        if session is None or not session.endpoint_host:
            print("Phone link not attached: session has no stored endpoint "
                  "(python main.py pairing endpoint <id> <host:port>).")
            return
        link = DeviceLink.from_paired_session(
            store, session_id, session.endpoint_host,
            session.endpoint_port, ca_path)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Phone link not attached: {exc}")
        return
    attach_device_link(assistant, link)
    print(f"Phone linked: {session.device_name} "
          f"({session.endpoint_host}:{session.endpoint_port}).")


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
        if args.sync_action not in ("migrate", "status", "check", "purge"):
            print("Usage: python main.py db migrate | db status | db check | db purge")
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
    if args.command == "plan":
        # Phase 6 (3E.29 + G9): `python main.py plan [YYYY-MM-DD|study]`
        import datetime as _dt

        from peter.proactive.planner import plan_summary
        from peter.proactive.service import ProactiveService
        from peter.store import PeterStore

        service = ProactiveService(store=PeterStore())
        if args.sync_action == "study":
            print(plan_summary(service.build_study_plan()))
        elif args.sync_action:
            try:
                day = _dt.date.fromisoformat(args.sync_action)
            except ValueError:
                print("Usage: python main.py plan [YYYY-MM-DD | study]")
                return 2
            print(service.plan_text(day))
        else:
            print(service.plan_text())
        return 0
    if args.command == "goals":
        # Phase 6 (3E.35): list | add <title> <target> | progress <id>
        # <amount> | milestone <id> <title> | report <id>
        import datetime as _dt

        from peter.proactive.service import ProactiveService
        from peter.store import PeterStore

        service = ProactiveService(store=PeterStore())
        action = args.sync_action
        if action in (None, "list"):
            print(service.goals_text())
            return 0
        if action == "add" and args.sync_file and args.sync_extra:
            try:
                target = float(args.sync_extra)
            except ValueError:
                print("Usage: python main.py goals add <title> <target>")
                return 2
            new_goal = service.add_goal(args.sync_file, target)
            print(f"Goal added: '{new_goal.title}' — target {new_goal.target:g}.")
            return 0
        if action == "progress" and args.sync_file and args.sync_extra:
            goal = service.add_goal_progress(
                int(args.sync_file), float(args.sync_extra))
            if goal is None:
                print(f"No goal with id {args.sync_file}.")
                return 1
            print(service.goal_report_text(int(args.sync_file)))
            return 0
        if action == "milestone" and args.sync_file and args.sync_extra:
            if service.complete_goal_milestone(
                    int(args.sync_file), args.sync_extra):
                print("Milestone marked done.")
                return 0
            print("No such goal or milestone.")
            return 1
        if action == "report" and args.sync_file:
            print(service.goal_report_text(int(args.sync_file)))
            return 0
        print("Usage: python main.py goals list | add <title> <target> | "
              "progress <id> <amount> | milestone <id> <title> | "
              "report <id>")
        return 2
    if args.command == "reminders":
        # Phase 6 (3E.30): list | add <title> at <HH:MM|tomorrow HH:MM>
        # | snooze <id> <minutes> | done <id>
        from peter.proactive.service import (
            ProactiveService, parse_reminder_request)
        from peter.store import PeterStore

        service = ProactiveService(store=PeterStore())
        action = args.sync_action
        if action in (None, "list"):
            print(service.reminders_text())
            return 0
        if action == "add" and args.sync_file:
            when = args.sync_extra or ""
            parsed = parse_reminder_request(
                f"remind me {args.sync_file} at {when}" if when
                else f"remind me {args.sync_file}")
            if parsed is None:
                print("Usage: python main.py reminders add <title> "
                      "[at HH:MM]")
                return 2
            title, due, recurrence = parsed
            new_reminder = service.add_reminder(title, due, recurrence)
            print(f"Reminder set: '{new_reminder.title}' at "
                  f"{due.strftime('%a %d %b, %H:%M')}.")
            return 0
        if action == "snooze" and args.sync_file and args.sync_extra:
            reminder = service.snooze_reminder(
                int(args.sync_file), int(args.sync_extra))
            if reminder is None:
                print("No such active reminder.")
                return 1
            print(f"Snoozed '{reminder.title}' until "
                  f"{reminder.effective_due.strftime('%a %d %b, %H:%M')}.")
            return 0
        if action == "done" and args.sync_file:
            done = service.complete_reminder(int(args.sync_file))
            print("Reminder marked done." if done else "No such reminder.")
            return 0 if done else 1
        print("Usage: python main.py reminders list | add <title> "
              "[at HH:MM] | snooze <id> <minutes> | done <id>")
        return 2
    if args.command == "proactive":
        # Phase 6 (3E.33): status | mode <on_request|show|speak> |
        # suggestions — the default mode is on_request: nothing is
        # ever spoken or shown unprompted until the user chooses.
        from peter.proactive.service import PROACTIVITY_MODES, ProactiveService
        from peter.store import PeterStore

        service = ProactiveService(store=PeterStore())
        action = args.sync_action
        if action in (None, "status"):
            print(f"Proactivity mode: {service.proactivity_mode()} "
                  f"(choices: {', '.join(PROACTIVITY_MODES)}).")
            print("Calendar opt-in: "
                  f"{service.optins.integration_enabled('calendar')}.")
            return 0
        if action == "mode" and args.sync_file in PROACTIVITY_MODES:
            service.set_proactivity_mode(args.sync_file)
            print(f"Proactivity mode set to {args.sync_file}.")
            return 0
        if action == "suggestions":
            print(service.suggestions_text())
            return 0
        print("Usage: python main.py proactive status | "
              "mode <on_request|show|speak> | suggestions")
        return 2
    if args.command == "report":
        # Phase 6 (G10): `python main.py report [7|30]`
        from peter.proactive.service import ProactiveService
        from peter.store import PeterStore

        days = 7
        if args.sync_action:
            try:
                days = int(args.sync_action)
            except ValueError:
                print("Usage: python main.py report [7 | 30]")
                return 2
        print(ProactiveService(store=PeterStore()).productivity_text(days=days))
        return 0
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
        loop = AgentLoop(ctx=assistant, store=getattr(assistant, "store", None),
                         pin_session=assistant.pin_session,
                         pin_configured=assistant.pin_configured)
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
    if args.command == "voice":
        # Phase 4 (V3.1/V3.9): voice status / retrain / talk.
        return run_voice(args.sync_action or "status", args)
    if args.command == "pairing":
        # Phase 5 (3D.28): authenticated pairing, revocable sessions.
        return run_pairing(
            args.sync_action or "list", args.sync_file, args.sync_extra)
    if args.command == "phone":
        # Phase 5 (1D.1–1D.5, 3D.21–3D.28): phone status + opt-ins.
        return run_phone(args.sync_action or "status", args.sync_file,
                         args.sync_extra)
    if args.command == "sms-autopilot":
        # Phase 5 (roadmap §5.7): the autopilot switch.
        return run_sms_autopilot(args.sync_action or "status")
    if args.command in ("plugin", "workflow", "agent-custom", "model",
                        "voice-profile", "analytics", "collaborate"):
        # Phase 7: plugin ecosystem, workflows, custom agents, model
        # selector, voice profiles, analytics, multi-agent collaboration.
        return run_phase7(args.command, args)
    if args.command in ("beta", "failures", "backup", "key", "update",
                        "run-supervised", "telemetry",
                        "failure-report"):
        # Phase 8: beta feedback, failure tracker, backup/recovery,
        # crash-recovery supervisor, Android failure report.
        # PETER 4.1 P9 (item 188): update check + snapshot/rollback.
        # PETER 5.0 Phase 1 (item 1.10): crash telemetry consent.
        # PETER 5.0 Phase 6 (item 6.3): device-key status/rotation.
        return run_phase8(args.command, args)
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
    if args.check_update or config.update_check_on_startup:
        # Phase 8 (2F.34): the startup update check. Check-only, never
        # installs; offline is a quiet one-liner, never a stall. A
        # --check-update run prints the result and exits.
        try:
            from peter.update import check_for_update

            update_result = check_for_update()
            if update_result.status == "update_available":
                print(f"Update available: Peter {update_result.latest_version} "
                      f"(you have {update_result.current_version}) — "
                      f"{update_result.release_url or 'see GitHub Releases'}.")
            elif args.check_update:
                print(f"Update check: {update_result.status} — {update_result.message}")
            if args.check_update:
                return 0 if update_result.status == "up_to_date" else 1
        except (OSError, RuntimeError, ValueError):
            # An update check must never break startup.
            if args.check_update:
                print("Update check: could not check.")
                return 2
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
    # PETER 4.1 P9 (items 173/174/175/182): startup integrity check
    # (recovers a corrupt database from the latest verified backup),
    # recurring backup / integrity-check / retention-purge jobs, and
    # any maintenance jobs already due. Best-effort by design: a
    # maintenance failure must never stop Peter starting.
    try:
        from peter.reliability import run_startup_checks

        _startup = run_startup_checks()
        if _startup.get("db_status") in ("recovered", "failed"):
            _notes = "; ".join(
                ((_startup.get("recovery") or {}).get("notes") or []))
            print(f"Database startup check: {_startup['db_status']} — {_notes}")
        for _job in _startup.get("ran") or []:
            if _job.get("outcome") == "done" and _job.get("name") == "backup":
                print(f"Scheduled backup created: {_job['backup']['path']}")
            elif _job.get("outcome") == "failed":
                print(f"Scheduled job {_job.get('name')} failed: "
                      f"{_job.get('error')}")
    except (AttributeError, KeyError, TypeError):
        print("Warning: startup check report failed.")
    assistant = Assistant(config, PROJECT_ROOT, text_mode=args.text)
    assistant.wake_word = args.wake_word
    _attach_phone_link(assistant)
    if args.conversation:
        # --conversation enables opt-in continuation; config
        # voice_continuation already set the default in Assistant.
        assistant.conversation_mode = True
    if args.telegram:
        assistant.start_telegram()
    if args.dashboard:
        url = assistant.start_web_dashboard(
            tls_certfile=args.dashboard_tls_cert,
            tls_keyfile=args.dashboard_tls_key,
            host=args.dashboard_host,
        )
        scope = ("read-only, this device only" if args.dashboard_host == "127.0.0.1"
                 else "bound to the LAN — state-changing endpoints stay token-gated")
        print(f"Peter dashboard: {url} ({scope})")
    if args.hud:
        from peter import hud

        hud.show_hud(assistant)
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

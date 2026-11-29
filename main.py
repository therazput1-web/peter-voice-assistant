"""Entry point: ``python main.py [--text] [--version]``."""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from jarvis import __version__
from jarvis.assistant import Assistant
from jarvis.config import Config
from jarvis.logging_config import setup_logging

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jarvis",
        description="JARVIS — a voice-controlled personal assistant for Windows.",
    )
    parser.add_argument(
        "--text",
        action="store_true",
        help="Type commands instead of speaking (no microphone needed).",
    )
    parser.add_argument(
        "--version", action="store_true", help="Print the version and exit."
    )
    parser.add_argument(
        "--config",
        default=os.path.join(PROJECT_ROOT, "config.json"),
        help="Path to config.json (default: ./config.json).",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"JARVIS {__version__}")
        return 0
    setup_logging(PROJECT_ROOT)
    config = Config.load(args.config)
    assistant = Assistant(config, PROJECT_ROOT, text_mode=args.text)
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

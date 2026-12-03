#!/usr/bin/env python3
"""Lightweight PreInvocation hook entrypoint for podo-stuff Autopilot Router."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from podo.autopilot import DEFAULT_CONFIG_PATH, handle_hook_pre_invocation


def configure_utf8_stdio() -> None:
    """Force UTF-8 stdio streams on Windows consoles to prevent CP949 JSON crashes."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def main() -> int:
    """Run the PreInvocation autopilot router hook."""
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="podo-autopilot.py")
    parser.add_argument("--config", help="Optional path to podo-config.json")
    args = parser.parse_args()
    config_path = Path(args.config).resolve() if args.config else DEFAULT_CONFIG_PATH
    return handle_hook_pre_invocation(config_path=config_path)


if __name__ == "__main__":
    sys.exit(main())

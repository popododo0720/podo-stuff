#!/usr/bin/env python3
"""Cross-platform installer for the podo-stuff Antigravity plugin."""

from __future__ import annotations

import argparse
import json
import shutil
import stat
from pathlib import Path

RUNTIME_ITEMS = (
    "LICENSE",
    "plugin.json",
    "podo-config.json",
    "hooks.json",
    "README.md",
    "agents",
    "assets",
    "rules",
    "scripts",
    "skills",
)


def install_plugin(source_dir: Path, target_dir: Path, *, disabled: bool = False) -> None:
    """Copy runtime plugin files to the Antigravity plugins directory, excluding tests and .podo."""
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    for item in RUNTIME_ITEMS:
        src = source_dir / item
        dst = target_dir / item
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        elif src.is_file():
            shutil.copy2(src, dst)

    if disabled:
        manifest_path = target_dir / "plugin.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["disabled"] = True
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for script_name in ("podo-guard.py", "podo-autopilot.py"):
        script_path = target_dir / "scripts" / script_name
        if script_path.is_file():
            try:
                mode = script_path.stat().st_mode
                script_path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            except OSError:
                pass


def main() -> int:
    """Parse arguments and install podo-stuff into ~/.gemini/config/plugins/podo-stuff."""
    parser = argparse.ArgumentParser(description="Install podo-stuff plugin for Google Antigravity.")
    parser.add_argument(
        "--target",
        default=str(Path.home() / ".gemini" / "config" / "plugins" / "podo-stuff"),
        help="Destination plugin directory",
    )
    parser.add_argument(
        "--disabled",
        action="store_true",
        help="Install with disabled=true in plugin.json until manually enabled",
    )
    args = parser.parse_args()

    source_dir = Path(__file__).resolve().parent
    target_dir = Path(args.target).expanduser().resolve()
    install_plugin(source_dir, target_dir, disabled=args.disabled)
    state_note = " (disabled)" if args.disabled else ""
    print(f"[podo-stuff] Installed plugin{state_note} to {target_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

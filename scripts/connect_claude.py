#!/usr/bin/env python3
"""Connect Claude's desktop app on this Mac to Aether's transcripts (or disconnect it).

Adds an "aether" entry to Claude's local MCP servers. Claude then starts Aether's stdio bridge,
which forwards to the Aether service already running on this Mac. Other entries in Claude's
config are kept as they are, and the previous file is saved next to it first.

    make connect-claude                  # connect
    make connect-claude ARGS=--remove    # disconnect
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

NAME = "aether"
BASE = Path.home() / ".local/share/workbench/app/server"
CONFIG = Path.home() / "Library/Application Support/Claude/claude_desktop_config.json"


def entry(base: Path) -> dict[str, Any]:
    return {
        "command": str(base / ".venv/bin/python"),
        "args": ["-I", str(base / "app/mcp/bridge.py")],
    }


def load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (UnicodeDecodeError, ValueError):
        raise SystemExit(
            f"Claude's config isn't valid JSON, so it was left alone: {path}\n"
            "Fix it in Claude (Settings › Developer › Edit Config), then run this again."
        ) from None
    if not isinstance(value, dict) or not isinstance(value.get("mcpServers", {}), dict):
        raise SystemExit(f"Claude's config has an unexpected shape, so it was left alone: {path}")
    return value


def save(path: Path, value: dict[str, Any]) -> None:
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".before-aether"))
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".claude-config-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(value, file, indent=2, ensure_ascii=False)
            file.write("\n")
        if path.exists():
            os.chmod(temporary, path.stat().st_mode & 0o777)
        else:
            os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def connect(config: Path, base: Path, remove: bool) -> str:
    if not config.parent.is_dir():
        raise SystemExit(
            "Claude's desktop app doesn't seem to be set up on this Mac "
            f"({config.parent} is missing). Install and open Claude, then run this again."
        )
    value = load(config)
    servers = value.setdefault("mcpServers", {})
    if remove:
        if NAME not in servers:
            return "Claude wasn't connected to Aether. Nothing changed."
        del servers[NAME]
        save(config, value)
        return "Disconnected. Quit Claude (⌘Q) and open it again to finish."
    wanted = entry(base)
    for path in (Path(wanted["command"]), Path(wanted["args"][1])):
        if not path.exists():
            raise SystemExit(
                f"Aether isn't installed yet ({path} is missing). Run make deploy first."
            )
    if servers.get(NAME) == wanted:
        return "Claude is already connected to Aether."
    servers[NAME] = wanted
    save(config, value)
    return (
        "Connected. Quit Claude completely (⌘Q) and open it again.\n"
        "Then, in a new chat, try: “Make detailed notes from my last Aether recording.”\n"
        "Claude asks before each read; every read also shows in Aether › Settings › Activity."
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--remove", action="store_true", help="Disconnect instead.")
    parser.add_argument("--config", type=Path, default=CONFIG, help=argparse.SUPPRESS)
    parser.add_argument("--base", type=Path, default=BASE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if sys.platform != "darwin" and args.config == CONFIG:
        raise SystemExit("This connects Claude's desktop app on the Mac that runs Aether.")
    print(connect(args.config.expanduser(), args.base.expanduser(), args.remove))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Run SearXNG on this Mac as Aether's own web search: free, no key, no quota.

SearXNG (https://github.com/searxng/searxng) is an open-source metasearch engine. It asks
several search engines (DuckDuckGo, Google, Bing, Wikipedia) on your behalf, from this
Mac, and blends their results. It listens on 127.0.0.1:8888 only, keeps no history and
sends no cookies. The engines behind it can push back if they're hammered; SearXNG then
rests that engine for a while and uses the others.

    make searxng                       install or update, start it, put it first in Aether
    make searxng ARGS=--remove         stop it and remove the service (files stay)
    make searxng ARGS="--ref <commit>" install a specific SearXNG commit
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LABEL = "dev.agenticrag.searxng"
REPOSITORY = "https://github.com/searxng/searxng"
PORT = 8888
URL = f"http://127.0.0.1:{PORT}"
AETHER = "http://127.0.0.1:8787"
PYTHON = "3.13"  # SearXNG supports 3.10 to 3.13.
# Engines for general web search. SearXNG ships with only DuckDuckGo and Wikipedia
# switched on, since the big engines block shared servers; from a home connection
# they're fine at personal volumes. Brave's web engine stays off: since 11 November 2026
# Brave scrambles its result links so that only a browser can open them. Its news engine
# isn't affected and is on by default. The two weather engines feed Aether's weather tool:
# DuckDuckGo's is Apple WeatherKit data, Open-Meteo blends national weather models. They
# answer only weather questions (their own category), never general web searches.
ENGINES = [
    "google",
    "bing",
    "duckduckgo",
    "wikipedia",
    "mojeek",
    "duckduckgo weather",
    "openmeteo",
]
OFF = ["brave"]


def paths(home: Path) -> dict[str, Path]:
    base = home / ".local/share/workbench/searxng"
    return {
        "base": base,
        "src": base / "src",
        "venv": base / "venv",
        "settings": base / "settings.yml",
        "log": home / ".local/share/workbench/logs/searxng.log",
        "plist": home / f"Library/LaunchAgents/{LABEL}.plist",
    }


def settings_text(secret: str) -> str:
    """SearXNG's settings: its defaults, JSON output on, local only, our engines on."""
    engines = "".join(
        f"  - name: {name}\n    disabled: false\n"
        + ("    inactive: false\n" if name == "mojeek" else "")
        for name in ENGINES
    ) + "".join(f"  - name: {name}\n    disabled: true\n" for name in OFF)
    return (
        "# Made by Aether's scripts/searxng.py. Re-running it keeps the secret key.\n"
        "use_default_settings: true\n"
        "general:\n"
        '  instance_name: "Aether search"\n'
        "  debug: false\n"
        "server:\n"
        '  bind_address: "127.0.0.1"\n'
        f"  port: {PORT}\n"
        f'  secret_key: "{secret}"\n'
        "  limiter: false\n"
        "  public_instance: false\n"
        "  image_proxy: false\n"
        "search:\n"
        "  safe_search: 0\n"
        "  formats:\n"
        "    - html\n"
        "    - json\n"
        "engines:\n" + engines
    )


def existing_secret(path: Path) -> str | None:
    if not path.exists():
        return None
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if stripped.startswith("secret_key:"):
            value = stripped.split(":", 1)[1].strip().strip('"').strip("'")
            return value if value and value != "ultrasecretkey" else None
    return None


def service(where: dict[str, Path], path: str) -> dict[str, object]:
    """The launchd job: granian serving SearXNG, restarted if it stops."""
    return {
        "Label": LABEL,
        "ProgramArguments": [str(where["venv"] / "bin/granian"), "searx.webapp:app"],
        "WorkingDirectory": str(where["src"]),
        "EnvironmentVariables": {
            "PATH": path,
            "SEARXNG_SETTINGS_PATH": str(where["settings"]),
            "GRANIAN_INTERFACE": "wsgi",
            "GRANIAN_HOST": "127.0.0.1",
            "GRANIAN_PORT": str(PORT),
            "GRANIAN_WEBSOCKETS": "false",
            "GRANIAN_BLOCKING_THREADS": "4",
        },
        "StandardOutPath": str(where["log"]),
        "StandardErrorPath": str(where["log"]),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
    }


def first(order: list[str]) -> list[str]:
    """Put SearXNG first in Aether's search order, keeping the rest as they were."""
    return ["searxng", *[p for p in order if p != "searxng"]]


def run(args: list[str], **kwargs: object) -> None:
    print("$", " ".join(args), flush=True)
    subprocess.run(args, check=True, **kwargs)  # type: ignore[call-overload]


def get(url: str, timeout: float = 5) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def install(where: dict[str, Path], ref: str) -> None:
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv isn't on PATH. Run this through `make searxng`.")
    where["base"].mkdir(parents=True, exist_ok=True)
    if (where["src"] / ".git").exists():
        run(["git", "-C", str(where["src"]), "fetch", "--depth", "1", "origin", ref])
        run(["git", "-C", str(where["src"]), "reset", "--hard", "FETCH_HEAD"])
    else:
        run(["git", "clone", "--depth", "1", REPOSITORY, str(where["src"])])
        if ref != "master":
            run(["git", "-C", str(where["src"]), "fetch", "--depth", "1", "origin", ref])
            run(["git", "-C", str(where["src"]), "reset", "--hard", "FETCH_HEAD"])
    python = where["venv"] / "bin/python"
    if not python.exists():
        run([uv, "venv", str(where["venv"]), "--python", PYTHON])
    pip = [uv, "pip", "install", "--python", str(python)]
    # SearXNG's own install steps (docs: Step by step installation), with uv for pip.
    run([*pip, "-U", "pip", "setuptools", "wheel", "pyyaml", "msgspec", "typing-extensions"])
    run([*pip, "-U", "pybind11"])
    run([*pip, "-r", str(where["src"] / "requirements.txt")])
    run([*pip, "-r", str(where["src"] / "requirements-server.txt")])
    run([*pip, "--no-build-isolation", "-e", str(where["src"])])
    secret = existing_secret(where["settings"]) or secrets.token_hex(32)
    where["settings"].write_text(settings_text(secret))
    where["settings"].chmod(0o600)


def start(where: dict[str, Path]) -> None:
    domain = f"gui/{os.getuid()}"
    where["log"].parent.mkdir(parents=True, exist_ok=True)
    where["plist"].parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["launchctl", "bootout", domain, str(where["plist"])], capture_output=True)
    where["plist"].write_bytes(plistlib.dumps(service(where, os.environ.get("PATH", ""))))
    where["plist"].chmod(0o600)
    run(["launchctl", "bootstrap", domain, str(where["plist"])])
    for _ in range(60):
        try:
            if get(URL + "/healthz", 2)[0] == 200:
                break
        except OSError:
            pass
        time.sleep(0.5)
    else:
        raise SystemExit(f"SearXNG didn't start. See {where['log']}.")
    status, body = get(URL + "/search?q=aether+test&format=json", 20)
    data = json.loads(body) if status == 200 else {}
    found = len(data.get("results", []))
    quiet = [engine[0] for engine in data.get("unresponsive_engines", [])]
    print(f"SearXNG is running at {URL}: {found} results for a test search.")
    if quiet:
        print("Engines that didn't answer this time:", ", ".join(quiet))


def tell_aether() -> None:
    """Point Aether at SearXNG and put it first. Aether may not be running; that's fine."""
    try:
        status, body = get(AETHER + "/api/settings")
        if status != 200:
            raise OSError(status)
        order = first(json.loads(body)["web.provider_order"])
        request = urllib.request.Request(
            AETHER + "/api/settings",
            data=json.dumps({"web.searxng_url": URL, "web.provider_order": order}).encode(),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urllib.request.urlopen(request, timeout=5):
            pass
        print("Aether now asks SearXNG first:", " → ".join(order))
    except (OSError, ValueError, KeyError):
        print("Couldn't reach Aether. In Settings › Search, move SearXNG to the top.")


def remove(where: dict[str, Path]) -> None:
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain, str(where["plist"])], capture_output=True)
    where["plist"].unlink(missing_ok=True)
    print(f"SearXNG stopped. Its files stay in {where['base']}; delete that folder to remove it.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--remove", action="store_true", help="stop and remove the service")
    parser.add_argument("--ref", default="master", help="SearXNG branch or commit")
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise SystemExit("This sets SearXNG up as a macOS background service; run it on the Mac.")
    where = paths(Path.home())
    if args.remove:
        remove(where)
        return
    install(where, args.ref)
    start(where)
    tell_aether()


if __name__ == "__main__":
    main()

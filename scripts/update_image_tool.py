#!/usr/bin/env python3
"""Move this Mac's image tool to the reviewed packages in image_worker/uv.lock.

The tool that makes and edits pictures has an environment of its own, outside the app, so
`make deploy` doesn't touch it. This makes a new one beside it, has it draw an invented
picture and change it through the app's own guarded runner (about two minutes), and only then
points the tool at it. If anything goes wrong, nothing changes. The model's weights are
reused; your pictures aren't touched. A chat model that's loaded is let go of for the test
and loads again with your next message.

    make image-update                  update and test it
    make image-update ARGS=--back      go back to the environment it had before
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "scripts")]

import install_image_worker as installer  # noqa: E402

BASE = Path.home() / ".local/share/workbench"
HOME = BASE / "image-worker/product"
BEFORE = ".python.before"
OLLAMA = "http://127.0.0.1:11434"


def engine() -> str:
    """The reviewed mflux version, as image_worker/pyproject.toml pins it."""
    project = tomllib.loads((ROOT / "image_worker/pyproject.toml").read_text())["project"]
    return next(d.split("==")[1] for d in project["dependencies"] if d.startswith("mflux=="))


def versions(python: Path) -> dict[str, str]:
    code = (
        "import importlib.metadata as m, json;"
        "print(json.dumps({p: m.version(p) for p in"
        " ('mflux', 'transformers', 'huggingface-hub', 'pillow')}))"
    )
    raw = subprocess.run([str(python), "-c", code], capture_output=True, text=True, check=True)
    found: dict[str, str] = json.loads(raw.stdout)
    return found


def build(folder: Path) -> Path:
    """The locked packages, in a new environment; Python itself is the one already there."""
    print(f"Getting mflux {engine()} and the packages reviewed with it…")
    subprocess.run(
        ["uv", "sync", "--frozen", "--project", str(ROOT / "image_worker")]
        + ["--python", "3.13", "--managed-python"],
        env={
            **os.environ,
            "UV_PROJECT_ENVIRONMENT": str(folder),
            "UV_PYTHON_INSTALL_DIR": str(BASE / "image-worker/python"),
        },
        check=True,
    )
    return folder / "bin/python"


def loaded() -> list[str]:
    with urllib.request.urlopen(OLLAMA + "/api/ps", timeout=5) as response:
        return [row["name"] for row in json.load(response)["models"]]


def release_chat_models() -> None:
    """The runner refuses to draw beside a chat model it wasn't measured with."""
    for name in loaded():
        body = json.dumps({"model": name, "keep_alive": 0}).encode()
        for call in ("generate", "embed"):  # An embedding model only knows the second.
            request = urllib.request.Request(
                f"{OLLAMA}/api/{call}", data=body, headers={"content-type": "application/json"}
            )
            try:
                urllib.request.urlopen(request, timeout=60).read()
                break
            except urllib.error.HTTPError:
                continue
    for _ in range(40):
        if not loaded():
            return
        time.sleep(0.5)


def stage(folder: Path, python: Path) -> Path:
    """The tool's folder as it would be, for the test."""
    home = folder / "home"
    home.mkdir()
    for name in installer.FILES:
        shutil.copyfile(ROOT / "image_worker/product" / name, home / name)
    shutil.copyfile(HOME / "config.json", home / "config.json")
    (home / ".python").write_text(str(python) + "\n")
    return home


async def quiet(event: dict[str, Any]) -> None:
    if event["type"] == "initializing":
        print("  loading the image model…")


async def try_out(folder: Path, python: Path) -> None:
    """Draw a picture, then change it: what the app does, start to finish."""
    from app.capacity import Capacity
    from app.images.codec import ReferenceCodec
    from app.images.engine import Engine
    from app.images.files import validate

    home = stage(folder, python)
    capacity = Capacity(BASE / "data/native.lock")
    tool = Engine(home, capacity)
    async with capacity.lease():  # Waits for a picture or a transcript being made.
        await asyncio.to_thread(release_chat_models)
        print("Drawing an invented picture with it…")
        first = folder / "first"
        (first / "working").mkdir(parents=True)
        drawing = {"prompt": "A red paper boat on a calm blue lake, morning light", "seed": 7}
        (first / "input.json").write_text(json.dumps(drawing))
        await tool.run(first / "input.json", first / "working", quiet)
        validate(first / "working", drawing)

        print("Changing it…")
        second = folder / "second"
        (second / "working").mkdir(parents=True)
        (second / "inputs").mkdir()
        shutil.copyfile(first / "working/image.png", second / "inputs/original")
        reference = await ReferenceCodec(home).normalize(second / "inputs")
        change = {
            "mode": "edit",
            "prompt": "Make the boat yellow",
            "seed": 7,
            "reference": reference,
        }
        (second / "input.json").write_text(json.dumps(change))
        await tool.run_edit(second / "input.json", second / "working", quiet)
        validate(second / "working", change)


def selected() -> tuple[Path, Path]:
    python = Path((HOME / ".python").read_text().strip())
    model = Path(json.loads((HOME / "config.json").read_text())["model_path"])
    return python, model


def switch(python: Path) -> None:
    """Point the tool at an environment, with the workers reviewed for it."""
    current, model = selected()
    if python != current:
        installer.replace(HOME / BEFORE, (str(current) + "\n").encode())
    installer.install(HOME, python, model, lock=BASE / "data/native.lock", change_runtime=True)


def update() -> None:
    current, _ = selected()
    folder = BASE / f"image-worker/mflux-{engine()}/venv"
    if current == folder / "bin/python" and versions(current)["mflux"] == engine():
        print(f"The image tool already has the reviewed packages (mflux {engine()}).")
        return
    python = build(folder)
    have = versions(python)
    if have["mflux"] != engine():
        raise RuntimeError(f"Expected mflux {engine()}, got {have['mflux']}.")
    with tempfile.TemporaryDirectory(prefix="test-", dir=BASE / "image-worker") as scratch:
        asyncio.run(try_out(Path(scratch).resolve(), python))
    switch(python)
    print("Done: " + ", ".join(f"{name} {version}" for name, version in have.items()) + ".")
    print("The one before is still there: make image-update ARGS=--back")


def back() -> None:
    before = HOME / BEFORE
    python = Path(before.read_text().strip()) if before.is_file() else None
    if python is None or not python.is_file():
        raise RuntimeError("There's no earlier environment to go back to.")
    old = versions(python)["mflux"]
    current, _ = selected()
    installer.replace(HOME / ".python", (str(python) + "\n").encode())
    installer.replace(before, (str(current) + "\n").encode())
    for name in ("worker.py", "edit_worker.py"):
        text = (ROOT / "image_worker/product" / name).read_text()
        text = text.replace(f'ENGINE = "{engine()}"', f'ENGINE = "{old}"')
        installer.replace(HOME / name, text.encode())
    print(f"Back to the earlier environment (mflux {old}).")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--back", action="store_true", help="Return to the earlier environment.")
    args = parser.parse_args()
    if not (HOME / ".python").is_file():
        print("The image tool isn't installed on this Mac. Nothing to update.")
        return 0
    try:
        back() if args.back else update()
    except Exception as exc:  # noqa: BLE001 - said plainly; the tool is as it was.
        message = str(exc) or type(exc).__name__
        print(f"Nothing was changed. {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Get the full editors onto this Mac (SPEC §F28): ArtCraft's Word, spreadsheet, slide, PDF and
photo programs, as their makers publish them on GitHub.

    make craft                    get them, or what's missing of them
    make craft ARGS=--remove      take them away
    make craft ARGS=--programs    only the programs without a window (the tests on GitHub's Mac)

Each file has to be the very one Aether was tried with: its size and its checksum are in
server/app/craft/apps.json. They go into a folder beside Aether's data, and nothing else on the
Mac is changed. The editors run in the browser, sealed off (server/app/craft/page.py). Two of them
also come as a program without a window, for what a model does to pictures and PDFs: those have to
be signed by their makers, and run without a network (server/app/craft/tool.py).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import platform
import shutil
import ssl
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINNED = json.loads((ROOT / "server/app/craft/apps.json").read_text())
HOME = Path(
    os.environ.get("AETHER_CRAFT_HOME") or Path.home() / ".local/share/workbench/craft"
).expanduser()
WHOLE = ".whole"  # In a folder that has everything.
LARGE = 1024**2


def fetch(url: str, part: dict, path: Path) -> Path:
    """A file, if it's the one that was tried."""
    seen, size, said = hashlib.sha256(), 0, 0.0
    begun = time.monotonic()
    request = urllib.request.Request(url, headers={"User-Agent": "Aether"})
    with (
        urllib.request.urlopen(request, timeout=60, context=trust()) as answer,
        path.open("wb") as out,
    ):
        while chunk := answer.read(LARGE):
            size += len(chunk)
            if size > part["bytes"]:
                break
            seen.update(chunk)
            out.write(chunk)
            if (
                sys.stdout.isatty()
                and part["bytes"] > 5 * LARGE
                and time.monotonic() - said > 0.2
            ):
                said = time.monotonic()
                print(
                    f"\r    {size / part['bytes']:4.0%} of {mb(part['bytes'])}",
                    end="",
                    flush=True,
                )
    if said:
        print(f"\r    {mb(size)} in {time.monotonic() - begun:.0f} s      ")
    if size != part["bytes"] or seen.hexdigest() != part["sha256"]:
        path.unlink(missing_ok=True)
        sys.exit(
            f"{part['file']} isn't the file Aether was tried with. Nothing was put in."
        )
    return path


def trust() -> ssl.SSLContext:
    """Python from python.org brings no certificates of its own on a Mac; uv's has certifi's."""
    try:
        import certifi

        return ssl.create_default_context(
            cafile=os.environ.get("SSL_CERT_FILE") or certifi.where()
        )
    except ImportError:
        return ssl.create_default_context()


def mb(size: int) -> str:
    return f"{size / 1e6:.0f} MB"


def packed(archive: zipfile.ZipFile, item: zipfile.ZipInfo) -> bytes:
    """A file of the archive, left packed the way it's in there, as a browser unpacks it."""
    assert archive.fp is not None
    if item.compress_type != zipfile.ZIP_DEFLATED:
        return gzip.compress(archive.read(item), 6, mtime=0)
    archive.fp.seek(item.header_offset)
    names = struct.unpack("<HH", archive.fp.read(30)[26:30])
    archive.fp.seek(item.header_offset + 30 + sum(names))
    inside = archive.fp.read(item.compress_size)
    ended = struct.pack("<II", item.CRC, item.file_size & 0xFFFFFFFF)
    whole = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff" + inside + ended
    gzip.decompress(whole)  # It says what it is, or this fails.
    return whole


def unpack(file: Path, to: Path) -> None:
    """Everything that's in the archive's one folder. A large program for a page stays packed."""
    with zipfile.ZipFile(file) as archive:
        for item in archive.infolist():
            inner = item.filename.split("/", 1)[-1]
            if item.is_dir() or not inner:
                continue
            target = (to / inner).resolve()
            if not target.is_relative_to(to.resolve()):
                sys.exit(
                    f"{file.name} has a file that would go elsewhere. Nothing was put in."
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.suffix == ".wasm":
                target.with_name(target.name + ".gz").write_bytes(packed(archive, item))
                continue
            target.write_bytes(archive.read(item))
            if (item.external_attr >> 16) & 0o111:
                target.chmod(0o755)


def signed(program: Path) -> bool:
    """Whether it's as its makers made it, and they are who they were."""
    checks = (["--verify", "--strict"], ["--display", "--verbose=2"])
    for check in checks:
        said = subprocess.run(
            ["/usr/bin/codesign", *check, str(program)], capture_output=True, text=True
        )
        if said.returncode:
            return False
    return f"TeamIdentifier={PINNED['team']}" in said.stderr.splitlines()


def get(ident: str, app: dict, kind: str, title: str) -> None:
    """One part of an editor: its page (`web`), or its program without a window (`tool`)."""
    there = HOME / ident / app["version"] / kind
    whole = (there / WHOLE).is_file()
    print(title + (": it's here." if whole else ""))
    if whole:
        return
    working = HOME / ".getting"
    shutil.rmtree(working, ignore_errors=True)
    new = working / "new"
    new.mkdir(parents=True)
    part = app[kind]
    url = PINNED["from"].format(app=ident, version=app["version"], file=part["file"])
    unpack(fetch(url, part, working / part["file"]), new)
    main = new / ("index.html" if kind == "web" else f"{ident}-cli")
    if not main.is_file():
        sys.exit(f"{part['file']} isn't what it should be. Nothing was put in.")
    if kind == "tool":
        main.chmod(0o755)
        if not signed(main):
            sys.exit(f"{part['file']} isn't signed by its makers. Nothing was put in.")
    (new / WHOLE).write_text(part["sha256"] + "\n")
    shutil.rmtree(there, ignore_errors=True)
    there.parent.mkdir(parents=True, exist_ok=True)
    new.rename(there)
    shutil.rmtree(working, ignore_errors=True)


def tidy(ident: str, app: dict) -> None:
    """Takes away what an earlier version of Aether used."""
    for old in (HOME / ident).iterdir():
        if old.name != app["version"] and old.is_dir():
            shutil.rmtree(old)


def runs_here() -> bool:
    """The programs without a window are for a Mac with a chip of Apple's own."""
    return sys.platform == "darwin" and platform.machine() == "arm64"


def letters() -> None:
    """The fonts they're given: as wide as Office's, and free."""
    fonts = PINNED["fonts"]
    there = HOME / "fonts" / fonts["version"]
    whole = (there / WHOLE).is_file()
    print("Fonts" + (": they're here." if whole else ""))
    if whole:
        return
    working = HOME / ".getting"
    shutil.rmtree(working, ignore_errors=True)
    for part in fonts["files"]:
        path = working / part["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        fetch(fonts["from"].format(file=part["file"]), part, path)
    (working / WHOLE).write_text(fonts["version"] + "\n")
    shutil.rmtree(HOME / "fonts", ignore_errors=True)
    (HOME / "fonts").mkdir()
    working.rename(there)


def main() -> None:
    if "--remove" in sys.argv[1:]:
        shutil.rmtree(HOME, ignore_errors=True)
        print("The full editors are gone. Your files are as they were.")
        return
    apps = PINNED["apps"]
    steps = {ident: app for ident, app in apps.items() if app["steps"]}
    pages = {} if "--programs" in sys.argv[1:] else apps
    HOME.mkdir(parents=True, exist_ok=True)
    HOME.chmod(0o700)
    try:
        for at, (ident, app) in enumerate(pages.items(), 1):
            get(ident, app, "web", f"{app['name']} ({at} of {len(pages)})")
        if pages:
            letters()
        for at, (ident, app) in enumerate(steps.items() if runs_here() else [], 1):
            title = f"For a model to edit {app['what']} ({at} of {len(steps)})"
            get(ident, app, "tool", title)
        for ident, app in (pages or steps).items():
            if (HOME / ident).is_dir():
                tidy(ident, app)
    except (OSError, zipfile.BadZipFile) as problem:
        sys.exit(
            f"That didn't work: {problem}. Run it again to go on where it stopped."
        )
    if not runs_here():
        print(
            "A model can't edit pictures and PDFs here: that needs a Mac with Apple's chip."
        )
    size = sum(file.stat().st_size for file in HOME.rglob("*") if file.is_file())
    print(f"The full editors are here: {mb(size)} in {HOME}")


if __name__ == "__main__":
    main()

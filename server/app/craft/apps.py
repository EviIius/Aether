"""Which full editors there are, at which version, and what of them is on this Mac.

They are ArtCraft's programs, free to use under the MIT or the Apache license, as their makers
publish them. `apps.json` pins each one's version with the checksums of its files; `make craft`
(scripts/craft.py) gets them into a folder beside Aether's data. Each has two parts: `web`, the
editor as a page, and `tool`, the same program without a window, for a model's steps (tool.py)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PINNED = Path(__file__).with_name("apps.json")


@dataclass(frozen=True)
class Part:
    """One file to get."""

    file: str
    bytes: int
    sha256: str


@dataclass(frozen=True)
class App:
    id: str
    name: str
    version: str
    what: str  # What it's for, in a word or two.
    opens: tuple[str, ...]
    hosted: bool  # It can be given files by the page it's in (frame.js helps those that can't).
    query: str  # What its page is asked for with.
    ask: str  # What it's asked with to do one of its commands; nothing if it can't be.
    itself: bool  # Aether has it save by itself as he works.
    steps: bool  # Aether has its program do what a model wants done (edits/photo.py, pages.py).
    fonts: str  # How it's given fonts (fonts.py); nothing if it brings what it needs.
    dark: str  # What makes it dark; nothing if it goes by the page it's in.
    settings: dict[str, str]  # What it starts with the first time, as it writes it down itself.
    web: Part
    tool: Part

    @property
    def path(self) -> str:
        """Where its page is."""
        return f"/craft/{self.id}/{self.version}/"


@dataclass(frozen=True)
class Large:
    """A file an editor needs, which the page around it fetches ahead and keeps."""

    path: str  # As the editor asks for it, or what the font's file is called.
    address: str
    bytes: int
    packed: bool


@cache
def pinned() -> dict[str, App]:
    apps = json.loads(PINNED.read_text())["apps"]
    return {
        ident: App(
            id=ident,
            name=app["name"],
            version=app["version"],
            what=app["what"],
            opens=tuple(app["opens"]),
            hosted=app["hosted"],
            query=app["query"],
            ask=app["ask"],
            itself=app["itself"],
            steps=app["steps"],
            fonts=app["fonts"],
            dark=app["dark"],
            settings=app["settings"],
            web=Part(**app["web"]),
            tool=Part(**app["tool"]),
        )
        for ident, app in apps.items()
    }


class Craft:
    """What `make craft` has put on this Mac."""

    def __init__(self, home: Path) -> None:
        self.home = home.expanduser()

    def folder(self, app: App) -> Path | None:
        """The editor's page and what belongs to it."""
        found = self.home / app.id / app.version / "web"
        return found if (found / "index.html").is_file() else None

    def program(self, app: App) -> Path | None:
        """The program without a window."""
        found = self.home / app.id / app.version / "tool" / f"{app.id}-cli"
        return found if found.is_file() else None

    def editors(self) -> list[App]:
        return [app for app in pinned().values() if self.folder(app)]

    def find(self, ident: str, version: str) -> tuple[App, Path] | None:
        app = pinned().get(ident)
        folder = self.folder(app) if app and app.version == version else None
        return (app, folder) if app and folder else None

    def large(self, app: App) -> list[Large]:
        """What it needs to start that is large: its program, whole or in pieces. What only some
        of its tools use (reading scanned pages, plug-ins) it asks for itself."""
        folder = self.folder(app)
        if folder is None:
            return []
        whole = [file for file in folder.glob("*.wasm.gz") if "worker" not in file.name]
        found = [(file.name.removesuffix(".gz"), file, True) for file in whole]
        found += [(f"app/{file.name}", file, False) for file in folder.glob("app/*.part-*")]
        return [
            Large(
                path=path,
                address=f"{app.path}{path}{'?packed=1' if packed else ''}",
                bytes=file.stat().st_size,
                packed=packed,
            )
            for path, file, packed in sorted(found)
        ]

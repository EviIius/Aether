"""The fonts on this Mac (SPEC §F28).

A document names the fonts it's set in, and an editor in a page can't see which the Mac has. So
Aether looks, and hands over the ones a document asks for or that he chooses. Office brings its
own along inside its programs: they're looked for there too."""

from __future__ import annotations

import hashlib
import logging
import re
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..files.ooxml import Package, reached

log = logging.getLogger(__name__)
# Where a document says what it's set in. A name that begins with "+" is the design's.
WORDS = re.compile(r"\bw:(?:ascii|hAnsi|cs)=\"([^\"]+)\"")
SHAPES = re.compile(r"<a:(?:latin|cs|sym)\b[^>]*\btypeface=\"([^+\"][^\"]*)\"")
KINDS = {".ttf", ".otf", ".ttc", ".otc"}
# Larger ones have thousands of signs of other scripts, or are all pictures.
MOST = 30 * 1024**2
# The four that bold and italic switch between.
FACES = {"regular": 0, "normal": 0, "roman": 0, "book": 0}
FACES |= {"bold": 1, "italic": 2, "oblique": 2, "bold italic": 3, "bold oblique": 3}


def asked(kind: str, data: bytes) -> list[str]:
    """The fonts a document or a presentation names."""
    how = {"word": (WORDS, SHAPES), "slides": (SHAPES,)}.get(kind, ())
    found: dict[str, None] = {}
    if how:
        package = Package(data)
        for name in reached(package):
            if name.endswith(".xml"):
                text = package.read(name).decode("utf-8", "replace")
                for said in how:
                    found |= dict.fromkeys(said.findall(text))
    return list(found)


def places() -> list[Path]:
    """Where a computer keeps its fonts."""
    home = Path.home()
    if sys.platform == "darwin":
        office = Path("/Applications")
        return [
            home / "Library/Fonts",
            Path("/Library/Fonts"),
            *(
                office / f"Microsoft {name}.app/Contents/Resources/DFonts"
                for name in ("Word", "Excel", "PowerPoint")
            ),
            Path("/System/Library/Fonts"),
        ]
    return [home / ".local/share/fonts", Path("/usr/local/share/fonts"), Path("/usr/share/fonts")]


@dataclass(frozen=True)
class File:
    id: str
    path: Path
    bytes: int


@dataclass
class Font:
    """One that a document can name, with the files of its regular, bold and italic letters."""

    name: str
    family: str  # It's one of these: "Avenir Next Medium" is an "Avenir Next".
    faces: dict[int, File] = field(default_factory=dict)

    @property
    def files(self) -> list[File]:
        found = {file.id: file for _, file in sorted(self.faces.items())}
        return list(found.values())


class Installed:
    """Looks once, and again when something was put into one of the folders."""

    def __init__(self, folders: list[Path] | None = None) -> None:
        self.folders = places() if folders is None else folders
        self.seen: object = None
        self.fonts: dict[str, Font] = {}
        self.files: dict[str, File] = {}
        self.one = threading.Lock()

    def all(self) -> list[Font]:
        with self.one:
            now = self.changed()
            if now != self.seen:
                self.look()
                self.seen = now
            return list(self.fonts.values())

    def file(self, ident: str) -> File | None:
        self.all()
        return self.files.get(ident)

    def changed(self) -> object:
        out = []
        for folder in self.folders:
            for inner in (folder, *folder.glob("*/")):
                try:
                    out.append((inner, inner.stat().st_mtime_ns))
                except OSError:
                    continue
        return out

    def look(self) -> None:
        self.fonts, self.files = {}, {}
        for path in self.paths():
            try:
                size = path.stat().st_size
                faces = list(named(path)) if size <= MOST else []
            except Exception as problem:  # One that can't be read isn't offered.
                log.debug("%s can't be read as a font: %s", path.name, problem)
                continue
            ident = hashlib.sha256(f"{path}\0{size}".encode()).hexdigest()[:20]
            file = File(ident, path, size)
            for name, family, face in faces:
                font = self.fonts.setdefault(name.casefold(), Font(name, family))
                # The first folder that has it wins, as it does for the Mac.
                font.faces.setdefault(face, file)
                self.files[ident] = file
        ordered = sorted(self.fonts.items(), key=lambda item: item[0])
        self.fonts = dict(ordered)

    def paths(self) -> Iterator[Path]:
        for folder in self.folders:
            if folder.is_dir():
                for path in sorted(folder.rglob("*")):
                    if path.suffix.lower() in KINDS and path.is_file():
                        yield path


def named(path: Path) -> Iterator[tuple[str, str, int]]:
    """What the fonts in a file are called, as Word calls them: the name, the family it's of,
    and which of the four faces it is."""
    from fontTools.ttLib import TTCollection, TTFont

    if path.suffix.lower() in (".ttc", ".otc"):
        with TTCollection(path, lazy=True) as together:
            for one in together.fonts:
                yield from told(one)
        return
    with TTFont(path, lazy=True) as one:
        yield from told(one)


def told(font: Any) -> Iterator[tuple[str, str, int]]:
    names = font["name"]
    name = names.getDebugName(1)
    if not name or name.startswith("."):  # The system's own, which nothing names.
        return
    style = (names.getDebugName(2) or "Regular").strip().casefold()
    family = names.getDebugName(16) or name
    face = FACES.get(style)
    if face is None:
        # A thin one that says it's "Light" is a font of its own: "Gill Sans Light".
        if style not in name.casefold():
            name = f"{name} {style.title()}"
        face = 0
    yield name, family, face

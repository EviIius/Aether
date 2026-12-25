"""The pictures in Office files, as a page can show them. A Windows drawing becomes an SVG."""

from __future__ import annotations

import gzip
import io
import re
import struct
from functools import lru_cache

from ..errors import AppError
from .emf import Emf
from .metafile import NotDrawn
from .ooxml import Package, ended
from .wmf import PLACED, Wmf

TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}
DRAWINGS = {".emf", ".wmf", ".emz", ".wmz"}  # Windows' own: shown as SVG.
PICTURES = {*TYPES, *DRAWINGS}


# What some programs call any picture they paste.
NAMELESS = {".tmp", ".bin", ".dat", ""}
STARTS = {
    b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"GIF8": ".gif", b"BM": ".bmp",
    PLACED: ".wmf", b"\x01\x00\x09\x00": ".wmf", b"\x02\x00\x09\x00": ".wmf",
    b"\x1f\x8b": ".emz",
}  # fmt: skip


def ending(name: str) -> str:
    return name[name.rfind(".") :].lower() if "." in name else ""


def kind_of(name: str, data: bytes) -> str:
    """The kind of a picture, by its name or else by how it starts."""
    if ending(name) not in NAMELESS:
        return ending(name)
    if data[40:44] == b" EMF":
        return ".emf"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return next((kind for start, kind in STARTS.items() if data.startswith(start)), "")


def held(package: Package, name: str, folder: str, place: str) -> bytes:
    """A picture of a file by its part's name, if a page can show it."""
    if name.startswith(folder) and package.has(name):
        data = package.read(name)
        if kind_of(name, data) in PICTURES:
            return data
    raise AppError("not_found", f"That picture isn't in this {place}.", 404)


def put(package: Package, folder: str, name: str, data: bytes) -> str:
    """Puts a picture's file into a package, beside those there are, and says which part it is."""
    media, ending = (
        re.compile(re.escape(f"{folder}/media/image".lstrip("/")) + r"(\d+)\.\w+", re.I),
        name[name.rfind(".") + 1 :],
    )
    parts = (*package.infos, *package.changed)
    taken = [int(found[1]) for part in parts if (found := media.fullmatch(part))]
    part = f"{folder}/media/image{max(taken, default=0) + 1}.{ending}".lstrip("/")
    package.put(part, data)
    ended(package, ending, TYPES[f".{ending}"])
    return part


@lru_cache(maxsize=16)
def played(data: bytes) -> tuple[str, tuple[str, ...]]:
    """A drawing as SVG text, and what's written on it. Raises NotDrawn when there's nothing to
    play back."""
    try:
        if data[:2] == b"\x1f\x8b":  # .emz and .wmz are packed.
            with gzip.open(io.BytesIO(data)) as unpacked:
                data = unpacked.read(64 * 1024**2)
        player: Emf | Wmf
        if data[40:44] == b" EMF":
            player = Emf(data)
        elif data[:4] in (PLACED, b"\x01\x00\x09\x00", b"\x02\x00\x09\x00"):
            player = Wmf(data)
        else:
            raise NotDrawn("not a Windows drawing")
        return player.svg(), tuple(player.lines())
    except (struct.error, OSError, EOFError, ValueError, OverflowError) as exc:
        raise NotDrawn(str(exc)) from exc


def shown(name: str, data: bytes) -> tuple[bytes, str]:
    """A picture and its type, for a page."""
    kind = kind_of(name, data)
    if kind not in DRAWINGS:
        return data, TYPES.get(kind, "application/octet-stream")
    try:
        return played(data)[0].encode(), "image/svg+xml"
    except NotDrawn:
        raise AppError("not_found", "That drawing can only be seen in Office.", 404) from None


def written(package: Package, part: str) -> list[str] | None:
    """What's written on a picture in a file, which only a Windows drawing can say; None when a
    page can't show it."""
    if ending(part) not in PICTURES | NAMELESS or not package.has(part):
        return None
    if ending(part) not in DRAWINGS | NAMELESS:
        return []
    try:
        data = package.read(part)
        if (kind := kind_of(part, data)) not in DRAWINGS:
            return [] if kind in PICTURES else None
        return list(played(data)[1])
    except (NotDrawn, AppError):
        return None

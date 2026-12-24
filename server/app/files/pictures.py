"""The pictures in Office files, as a page can show them. A Windows drawing becomes an SVG."""

from __future__ import annotations

import gzip
import io
import struct
from functools import lru_cache

from ..errors import AppError
from .emf import Emf
from .metafile import NotDrawn
from .ooxml import Package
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


def ending(name: str) -> str:
    return name[name.rfind(".") :].lower() if "." in name else ""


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
    if ending(name) not in DRAWINGS:
        return data, TYPES.get(ending(name), "application/octet-stream")
    try:
        return played(data)[0].encode(), "image/svg+xml"
    except NotDrawn:
        raise AppError("not_found", "That drawing can only be seen in Office.", 404) from None


def written(package: Package, part: str) -> list[str] | None:
    """What's written on a picture in a file, which only a Windows drawing can say; None when a
    page can't show it."""
    if ending(part) not in PICTURES or not package.has(part):
        return None
    if ending(part) not in DRAWINGS:
        return []
    try:
        return list(played(package.read(part))[1])
    except (NotDrawn, AppError):
        return None

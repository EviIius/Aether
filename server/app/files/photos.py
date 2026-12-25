"""Pictures that are put into documents. One that's chosen, pasted or dropped is turned upright,
made no larger than a page needs and freed of what cameras write into theirs, such as where they
were. It's called by what's in it, and kept (`<data>/files/pictures/`) for as long as a document may
be open: each save makes all changes since then anew. Once that's done it's in the document."""

from __future__ import annotations

import hashlib
import io
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from ..errors import AppError

LIMIT = 40 * 1024**2
PIXELS = 100_000_000
LONGEST = 2400  # Pixels: enough for a page's width at 300 to the inch.
LARGE = 3 * 1024**2  # Of a PNG: a photo is much smaller as a JPEG.
STAYS = 30 * 86_400  # Seconds after it was in a save last.
NAME = re.compile(r"[0-9a-f]{32}\.(png|jpg)")
KINDS = {"PNG", "JPEG", "MPO", "GIF", "WEBP", "BMP", "TIFF"}
SPACES = {b"RGB ": ("RGB", "RGBA"), b"GRAY": ("L",)}  # What a colour profile is for.
TURN = 0x0112  # How a camera was held.


@dataclass(frozen=True)
class Photo:
    """A picture as it's kept, and how large it is by itself, in points."""

    name: str
    data: bytes
    width: float
    height: float


def unreadable() -> AppError:
    return AppError("image_unreadable", "Aether can't read that picture.", 422)


def taken(data: bytes) -> Photo:
    if len(data) > LIMIT:
        raise AppError("file_too_large", "Pictures can be up to 40 MB.", 413)
    try:
        with Image.open(io.BytesIO(data)) as opened:
            if opened.format not in KINDS:
                raise unreadable()
            wide, high = opened.size
            if wide * high > PIXELS:
                raise AppError("file_too_large", "That picture has too many pixels.", 413)
            if opened.getexif().get(TURN) in (5, 6, 7, 8):
                wide, high = high, wide
            photo, each = opened.format in ("JPEG", "MPO"), per_inch(opened)
            space = opened.info.get("icc_profile") or b""
            if photo:
                opened.draft("RGB", (LONGEST, LONGEST))  # Large ones are read at half their size.
            picture = plain(ImageOps.exif_transpose(opened))
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise unreadable() from None
    except Image.DecompressionBombError:
        raise AppError("file_too_large", "That picture has too many pixels.", 413) from None
    if max(picture.size) > LONGEST:
        picture.thumbnail((LONGEST, LONGEST), Image.Resampling.LANCZOS)
    if picture.mode not in SPACES.get(space[16:20], ()):
        space = b""
    kept, ending = written(picture, photo, space)
    name = f"{hashlib.sha256(kept).hexdigest()[:32]}.{ending}"
    return Photo(name, kept, wide * 72 / each, high * 72 / each)


def per_inch(opened: Image.Image) -> float:
    """How many of its pixels are an inch: on a sharp screen they're smaller. Cameras say 72 of
    any photo."""
    said = opened.info.get("dpi")
    found = float(said[0]) if isinstance(said, tuple) and said else 0.0
    return found if 96 < found <= 1200 else 96.0


def plain(picture: Image.Image) -> Image.Image:
    """As a page shows it, with nothing but its pixels: see-through only where one can see
    through it."""
    if picture.mode.startswith(("I", "F")):  # More than 256 grays.
        depth = np.asarray(picture, dtype=np.float32)
        most = 255 if depth.max(initial=0) <= 255 else 65_535
        return Image.fromarray((depth.clip(0, most) * (255 / most)).astype(np.uint8))
    if picture.has_transparency_data:
        clear = picture.convert("RGBA")
        solid = clear.getchannel("A").getextrema() == (255, 255)
        picture = clear.convert("RGB") if solid else clear
    elif picture.mode != "L":
        picture = picture.convert("L" if picture.mode == "1" else "RGB")
    picture.load()
    picture.info = {}
    return picture


def written(picture: Image.Image, photo: bool, space: bytes) -> tuple[bytes, str]:
    """The picture's file: a photo loses nothing one sees as a JPEG, and lines and letters do."""
    colours = {"icc_profile": space} if space else {}
    drawn = b""
    if not photo:
        out = io.BytesIO()
        picture.save(out, "PNG", **colours)
        drawn = out.getvalue()
        if picture.mode == "RGBA" or len(drawn) < LARGE:
            return drawn, "png"
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=88, optimize=True, **colours)
    if drawn and out.tell() * 3 > len(drawn):
        return drawn, "png"
    return out.getvalue(), "jpg"


class Photos:
    """The pictures that have been put into documents lately."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def keep(self, data: bytes) -> Photo:
        from .service import write

        photo = taken(data)
        self.clear()
        path = self.folder / photo.name
        if path.is_file():
            os.utime(path)
        else:
            write(path, photo.data)
        return photo

    def read(self, name: str) -> bytes:
        """One of them, for a page or to be written into a document."""
        path = self.folder / name
        if not NAME.fullmatch(name) or path.is_symlink() or not path.is_file():
            raise AppError("not_found", "That picture isn't here any more. Add it again.", 404)
        os.utime(path)
        return path.read_bytes()

    def clear(self) -> None:
        """Those that no document that's open can still ask for go."""
        old = time.time() - STAYS
        for path in self.folder.glob("*.*"):
            if NAME.fullmatch(path.name) and path.stat().st_mtime < old:
                path.unlink(missing_ok=True)

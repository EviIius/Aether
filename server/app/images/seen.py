"""A picture as a model is given it: the right way up, at most 2,048 pixels on its longer side, and
without what a phone writes into it (where it was taken, and with what). The picture itself stays
beside it, whole: that's what Jake opens, has edited and keeps (SPEC §F28)."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from ..errors import AppError
from .uploads import unreadable

SIDE = 2048
MOST = 100_000_000  # Pixels that are read at all, as for an iPhone's own format (uploads.py).
PLAIN = {"JPEG": {"jfif", "jfif_version", "jfif_unit", "jfif_density", "dpi", "progressive"}}


def small(data: bytes, side: int) -> Image.Image:
    """The right way up, at most so large. A photo isn't read whole for that."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            if opened.width * opened.height > MOST:
                raise AppError("file_too_large", "This picture is too large to show here.", 413)
            profile = opened.info.get("icc_profile")
            opened.draft("RGB", (side, side))
            image = ImageOps.exif_transpose(opened)
            if image.mode.startswith("I"):  # Gray in 16 bits: of those, the upper eight.
                image = Image.fromarray((np.asarray(image) >> 8).astype("uint8"))
            clear = image.mode in ("RGBA", "LA", "PA") or "transparency" in opened.info
            image = image.convert("RGBA" if clear else "RGB")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise unreadable() from None
    image.thumbnail((side, side), Image.Resampling.LANCZOS)
    image.info = {"icc_profile": profile} if profile else {}
    return image


def size_of(path: Path) -> tuple[int, int] | None:
    """How large a picture is as it's seen, without reading all of it."""
    try:
        with Image.open(path) as opened:
            sideways = opened.getexif().get(0x0112, 1) >= 5
            return (opened.height, opened.width) if sideways else opened.size
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None


def plain(data: bytes) -> bool:
    """Whether it can go to a model as it is: small, upright, and a picture and nothing else."""
    with Image.open(io.BytesIO(data)) as opened:
        about = set(opened.info) - {"icc_profile", "transparency", "gamma", "srgb"}
        small = opened.format in ("JPEG", "PNG") and max(opened.size) <= SIDE
        if small and not about - PLAIN.get(opened.format or "", {"dpi", "interlace"}):
            opened.load()  # All of it is there.
            return True
    return False


def for_models(data: bytes) -> tuple[bytes, str] | None:
    """What a model gets in the place of a picture, and the ending of such a file; nothing where
    it's that already."""
    try:
        if plain(data):
            return None
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise unreadable() from None
    image, out = small(data, SIDE), io.BytesIO()
    clear = image.mode == "RGBA"
    image.save(
        out, "PNG" if clear else "JPEG", quality=90, icc_profile=image.info.get("icc_profile")
    )
    return out.getvalue(), ".png" if clear else ".jpg"

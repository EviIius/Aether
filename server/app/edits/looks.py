"""How a picture, or the pages of a PDF, look: made small for the card under an answer, and for a
model that sees what its steps came to (SPEC §F28)."""

from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from ..craft.tool import Tools
from ..images.seen import small
from . import pages, photo

SIDE = 1024  # Pixels of a picture's longer side, for a model.
ACROSS = 3  # Pages beside each other on one picture,
MOST = 6  # so many at once,
CELL = 420  # each so wide.


def sent(image: Image.Image) -> tuple[bytes, str]:
    """A small picture as it goes to the app."""
    out, clear = io.BytesIO(), image.mode == "RGBA"
    profile = image.info.get("icc_profile")
    image.save(out, "WEBP" if clear else "JPEG", quality=86, icc_profile=profile)
    return out.getvalue(), "image/webp" if clear else "image/jpeg"


def for_model(image: Image.Image) -> bytes:
    """The same for a model. Where nothing is, it sees squares, as people do."""
    if image.mode == "RGBA":
        back = Image.new("RGB", image.size, "#ffffff")
        pen = ImageDraw.Draw(back)
        for y in range(0, image.height, 16):
            for x in range(y // 16 % 2 * 16, image.width, 32):
                pen.rectangle((x, y, x + 15, y + 15), fill="#d4d4d4")
        back.paste(image, mask=image.getchannel("A"))
        image = back
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=86)
    return out.getvalue()


def picture(data: bytes) -> bytes:
    return for_model(small(data, SIDE))


def sheet(data: bytes, numbers: list[int], tools: Tools) -> bytes:
    """Pages for a model: one of them large, or several beside each other, each with its number."""
    if len(numbers) == 1:
        (one,) = pages.drawn(data, numbers, 1000, tools)
        one.thumbnail((1000, 1400))
        return for_model(one)
    drawn = pages.drawn(data, numbers[:MOST], CELL, tools)
    font = ImageFont.truetype(str(photo.FONT), 24)
    gap, head, across = 12, 34, min(ACROSS, len(drawn))
    for one in drawn:
        one.thumbnail((CELL, int(CELL * 1.5)))
    rows = [drawn[at : at + across] for at in range(0, len(drawn), across)]
    highs = [max(one.height for one in row) + head for row in rows]
    size = (across * (CELL + gap) + gap, sum(highs) + gap * (len(rows) + 1))
    whole = Image.new("RGB", size, "#8a8f98")
    pen, y, n = ImageDraw.Draw(whole), gap, 0
    for row, high in zip(rows, highs, strict=True):
        for column, one in enumerate(row):
            x = gap + column * (CELL + gap)
            pen.text((x + 2, y + 2), f"Page {numbers[n]}", font=font, fill="#ffffff")
            whole.paste(one, (x, y + head))
            n += 1
        y += high + gap
    return for_model(whole)

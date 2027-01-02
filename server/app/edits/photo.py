"""A model's steps on a picture (SPEC §F28): what it may ask for, how that's done, and how it's
said on the card.

Every step is drafted in the picture as the model sees it, and kept by where that is in the
original: so any of them can be left out, and the others stay where they were meant. PhotoCraft
does what takes an eye for light and surroundings; where a picture ends and how large it is, is
plain arithmetic and done here."""

from __future__ import annotations

import io
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import Any, Literal

from fontTools.ttLib import TTFont
from PIL import (
    Image,
    ImageColor,
    ImageDraw,
    ImageFilter,
    ImageFont,
    ImageOps,
    UnidentifiedImageError,
)
from pydantic import Field

from ..agent.outcome import Step
from ..craft.tool import Tools
from ..errors import AppError
from .text import Change, Refused

FULL = 1000  # Places are told in thousandths of the picture.
MOST = 60_000_000  # Pixels: more than any phone takes.
SIDE = 12_000
FONT = Path(__file__).parents[1] / "office/fonts/Carlito-Bold.ttf"
SHAPES = {"square": 1.0}
KINDS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
MIMES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

Box = tuple[float, float, float, float]  # Left, top, right, bottom.


Act = Literal[
    "crop", "straighten", "rotate", "mirror", "resize", "light", "black_and_white", "sharpen",
    "blur", "hide", "erase", "cut_out", "write", "format",
]  # fmt: skip
Corner = Literal[
    "", "top_left", "top", "top_right", "center", "bottom_left", "bottom", "bottom_right"
]  # fmt: skip


class PictureStep(Step):
    """One step. Places are in the picture as it is before this call."""

    action: Act
    box: list[float] = Field(
        default_factory=list,
        max_length=4,
        description="Where: [left, top, right, bottom], each from 0 to 1000 across and down the "
        "picture as you see it now. What stays for crop; what's covered for hide, blur and erase; "
        "what to keep for cut_out, when there's more than one thing.",
    )
    what: str = Field(
        default="",
        max_length=80,
        description='What is in the box, in two or three words: "the license plate".',
    )
    shape: str = Field(
        default="", max_length=20, description='For crop: "square", "4:3", "3:4", "16:9" and so on.'
    )
    degrees: float = Field(
        default=0,
        ge=-360,
        le=360,
        description="For rotate, clockwise. Not for straighten: that measures by itself how "
        "crooked it is.",
    )
    way: Literal["", "sideways", "upside_down"] = Field(default="", description="For mirror.")
    width: int = Field(default=0, ge=0, le=SIDE, description="For resize, in pixels.")
    height: int = Field(default=0, ge=0, le=SIDE, description="For resize, in pixels.")
    auto: bool = Field(default=False, description="For light: set light and color by itself.")
    brightness: int = Field(default=0, ge=-100, le=100)
    contrast: int = Field(default=0, ge=-50, le=100)
    color: str = Field(
        default="",
        max_length=30,
        description='For light, how strong the colors are, from "-100" to "100". For write, the '
        'color of the words. For cut_out, what goes behind: a color such as "white" or '
        '"#f2efe8", "blur" for the old background out of focus, or nothing for see-through.',
    )
    warmth: int = Field(default=0, ge=-100, le=100, description="For light: warmer or cooler.")
    shadows: int = Field(default=0, ge=0, le=100, description="For light: lighten dark parts.")
    highlights: int = Field(default=0, ge=0, le=100, description="For light: calm bright parts.")
    haze: int = Field(default=0, ge=0, le=100, description="For light: cut through haze.")
    noise: int = Field(
        default=0, ge=0, le=100, description="For light: smooth the grain of a dark photo."
    )
    amount: int = Field(default=50, ge=1, le=100, description="For sharpen and blur.")
    text: str = Field(default="", max_length=300, description="For write.")
    at: Corner = Field(default="", description="For write, when there's no box.")
    size: Literal["small", "medium", "large"] = Field(default="medium", description="For write.")
    format: Literal["", "jpg", "png", "webp"] = Field(default="", description="For format.")
    megabytes: float = Field(
        default=0, ge=0, le=100, description="For format: the file is at most this large."
    )


# Where things are --------------------------------------------------------------------------------


@dataclass
class View:
    """What of the original is seen, and how it lies: a point of it at (x, y) is now at
    (a·x + b·y + c, d·x + e·y + f)."""

    width: float
    height: float
    to: tuple[float, float, float, float, float, float] = (1, 0, 0, 0, 1, 0)

    def then(
        self, by: tuple[float, float, float, float, float, float], width: float, height: float
    ) -> View:
        a, b, c, d, e, f = self.to
        p, q, r, s, t, u = by
        made = (
            p * a + q * d, p * b + q * e, p * c + q * f + r,
            s * a + t * d, s * b + t * e, s * c + t * f + u,
        )  # fmt: skip
        return View(width, height, made)

    def box(self, box: Box) -> Box:
        """A place in the original, as it lies now."""
        a, b, c, d, e, f = self.to
        corners = [(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
        xs = [a * x + b * y + c for x, y in corners]
        ys = [d * x + e * y + f for x, y in corners]
        return min(xs), min(ys), max(xs), max(ys)

    def back(self, box: Box) -> Box:
        """A place as it lies now, in the original."""
        a, b, c, d, e, f = self.to
        whole = a * e - b * d
        corners = [(x - c, y - f) for x in (box[0], box[2]) for y in (box[1], box[3])]
        xs = [(e * x - b * y) / whole for x, y in corners]
        ys = [(a * y - d * x) / whole for x, y in corners]
        return min(xs), min(ys), max(xs), max(ys)


def turned(view: View, degrees: float) -> View:
    """After turning it: by a quarter, or a little to straighten it, without empty corners."""
    w, h = view.width, view.height
    quarter = round(degrees) % 360
    if abs(degrees - round(degrees)) < 1e-9 and quarter % 90 == 0:
        if quarter == 90:
            return view.then((0, -1, h, 1, 0, 0), h, w)
        if quarter == 180:
            return view.then((-1, 0, w, 0, -1, h), w, h)
        if quarter == 270:
            return view.then((0, 1, 0, -1, 0, w), h, w)
        return view
    angle = math.radians(degrees)
    cos, sin = math.cos(angle), math.sin(angle)
    part = min(w / (w * abs(cos) + h * abs(sin)), h / (w * abs(sin) + h * abs(cos)))
    wide, high = w * part, h * part
    return view.then(
        (
            cos, -sin, wide / 2 - cos * w / 2 + sin * h / 2,
            sin, cos, high / 2 - sin * w / 2 - cos * h / 2,
        ),
        wide,
        high,
    )  # fmt: skip


def framed(view: View, box: Box | None, shape: float) -> Box:
    """What stays of it when it's cropped: the box, as far as it's in the picture, and made as
    wide for its height as it's to be."""
    w, h = view.width, view.height
    left, top, right, bottom = view.box(box) if box else (0.0, 0.0, w, h)
    left, top = max(0.0, left), max(0.0, top)
    right, bottom = min(w, right), min(h, bottom)
    if not shape:
        return left, top, right, bottom
    wide, high = right - left, bottom - top
    # Room is added around the box first. Where the picture ends, some of the box goes.
    if wide / high < shape:
        wide = min(w, high * shape)
    else:
        high = min(h, wide / shape)
    wide, high = min(wide, high * shape), min(high, wide / shape)
    x = min(max(0.0, (left + right - wide) / 2), w - wide)
    y = min(max(0.0, (top + bottom - high) / 2), h - high)
    return x, y, x + wide, y + high


def shape_of(said: str) -> float:
    said = said.strip().lower().replace("x", ":").replace("/", ":").replace(" ", "")
    if said in SHAPES:
        return SHAPES[said]
    wide, _, high = said.partition(":")
    try:
        found = float(wide) / float(high)
    except (ValueError, ZeroDivisionError):
        raise Refused(f'"{said}" isn\'t a shape: say "square" or "4:3"') from None
    if not 0.1 <= found <= 10:
        raise Refused(f'"{said}" is too narrow')
    return found


def seen(change: Change, size: tuple[int, int]) -> Box | None:
    """Where a step is, in pixels of the original."""
    if not change.get("box"):
        return None
    left, top, right, bottom = change["box"]
    return left * size[0], top * size[1], right * size[0], bottom * size[1]


GEOMETRY = ("crop", "straighten", "rotate", "mirror")


def moves(change: Change) -> bool:
    """Whether things in the picture are elsewhere after it."""
    fitted = change["action"] == "resize" and change["width"] and change["height"]
    return change["action"] in GEOMETRY or bool(fitted)


def looked(size: tuple[int, int], changes: list[Change]) -> View:
    """How the picture lies after these steps."""
    view = View(*size)
    for change in changes:
        if change["action"] == "rotate":
            view = turned(view, change["degrees"])
        elif change["action"] == "mirror":
            w, h = view.width, view.height
            sideways = change["way"] != "upside_down"
            view = view.then((-1, 0, w, 0, 1, 0) if sideways else (1, 0, 0, 0, -1, h), w, h)
        elif change["action"] == "crop":
            box = framed(view, seen(change, size), change.get("shape") or 0)
            view = view.then((1, 0, -box[0], 0, 1, -box[1]), box[2] - box[0], box[3] - box[1])
    return view


# What's drafted ----------------------------------------------------------------------------------


def strength(said: str) -> int:
    try:
        return max(-100, min(100, round(float(said or 0))))
    except ValueError:
        raise Refused(
            f'color is how strong the colors are, from -100 to 100, not "{said}"'
        ) from None


def ink(said: str, usual: str) -> str:
    """A color by its name or its number, as "#rrggbb"."""
    try:
        red, green, blue = ImageColor.getrgb(said.strip().lower() or usual)[:3]
    except ValueError:
        raise Refused(f'there\'s no color "{said}": say "white" or "#f2efe8"') from None
    return f"#{red:02x}{green:02x}{blue:02x}"


def drafted(step: PictureStep, size: tuple[int, int], view: View) -> Change:
    """A step as it's kept: only what it takes, and its place in the original."""
    change: Change = {"action": step.action}
    if step.what.strip():
        change["what"] = " ".join(step.what.split())
    if step.box:
        change["box"] = place(step, size, view)
    how: Callable[[PictureStep, Change], None] | None = HOW.get(step.action)
    if how:
        how(step, change)
    return change


def place(step: PictureStep, size: tuple[int, int], view: View) -> list[float]:
    if len(step.box) != 4:
        raise Refused("a box has four numbers: [left, top, right, bottom]")
    left, top, right, bottom = (max(0.0, min(float(FULL), one)) for one in step.box)
    if right - left < 2 or bottom - top < 2:
        raise Refused(f"the box {[round(one) for one in step.box]} has no room in it")
    now = (
        *(left / FULL * view.width, top / FULL * view.height),
        *(right / FULL * view.width, bottom / FULL * view.height),
    )
    was = view.back(now)
    return [round(max(0.0, min(1.0, one / size[n % 2])), 5) for n, one in enumerate(was)]


def crop(step: PictureStep, change: Change) -> None:
    if not step.box and not step.shape.strip():
        raise Refused("crop needs the box that stays, a shape, or both")
    if step.shape.strip():
        change["shape"] = shape_of(step.shape)
        change["said"] = step.shape.strip().lower()


def rotate(step: PictureStep, change: Change) -> None:
    if not step.degrees % 360:
        raise Refused("rotate needs degrees, clockwise")
    change["action"] = "rotate"  # Straightening is a small turn, once it's known how far.
    change["degrees"] = step.degrees % 360 if step.degrees % 90 == 0 else step.degrees


def leveled(step: PictureStep, image: Image.Image) -> PictureStep:
    """Straightening, by as much as the lines in the picture say it's crooked."""
    found = tilt(image)
    if found is None:  # What the model makes of it is better than nothing.
        if 0 < abs(step.degrees) <= MOST_CROOKED:
            return step
        raise Refused("there's no clear line to go by: rotate it by some degrees instead")
    if not found:
        raise Refused("its lines are level already")
    return step.model_copy(update={"degrees": -found})


MOST_CROOKED = 12.0  # Degrees. More is meant that way.


def tilt(image: Image.Image) -> float | None:
    """How far its lines are from level and upright, in degrees clockwise: the turn at which the
    most of its edges fall into straight rows. None when nothing in it is clear enough."""
    import numpy as np  # noqa: PLC0415 - only for this

    small = image.convert("L")
    small.thumbnail((900, 900), Image.Resampling.LANCZOS)
    a = np.asarray(small.filter(ImageFilter.GaussianBlur(1.0)), dtype=np.float32)
    if min(a.shape) < 20:
        return None
    across, down = a[1:-1, 2:] - a[1:-1, :-2], a[2:, 1:-1] - a[:-2, 1:-1]
    gx = across * 10 + (a[:-2, 2:] - a[:-2, :-2] + a[2:, 2:] - a[2:, :-2]) * 3
    gy = down * 10 + (a[2:, :-2] - a[:-2, :-2] + a[2:, 2:] - a[:-2, 2:]) * 3
    size = np.hypot(gx, gy) / 16
    strong = size > max(5.0, float(np.percentile(size, 85)))
    ys, xs = (one.astype(np.float32) for one in np.nonzero(strong))
    weight = np.minimum(size[strong], 60)
    angle = np.degrees(np.arctan2(gy[strong], gx[strong]))
    level = np.abs((angle % 180) - 90) < 45  # Brighter above than below, or the other way round.
    near = np.abs((angle + 45) % 90 - 45) <= MOST_CROOKED + 4
    if int(near.sum()) < 200:
        return None
    room = int(np.hypot(*a.shape)) + 2

    def rows(turn: float) -> float:
        cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        out = 0.0
        for mine, place in (
            (near & level, ys * cos - xs * sin),
            (near & ~level, xs * cos + ys * sin),
        ):
            found = np.bincount(
                (place[mine] + room).astype(np.int32), weights=weight[mine], minlength=3 * room
            )
            out += float((found * found).sum())
        return out

    turns = np.arange(-MOST_CROOKED, MOST_CROOKED + 0.01, 0.25)
    counts = np.array([rows(float(turn)) for turn in turns])
    most, usual = float(counts.max()), float(np.median(counts))
    if rows(0) >= 0.93 * most:
        return 0.0 if most > 1.5 * usual else None
    if most < 1.18 * usual:
        return None
    # Of several that are as good, the least: towers that lean together have more than one.
    tops = [
        float(turns[n])
        for n in range(1, len(turns) - 1)
        if counts[n] >= max(counts[n - 1], counts[n + 1], 0.95 * most)
    ]
    about = min(tops, key=abs) if tops else float(turns[counts.argmax()])
    found = max((rows(about + n / 20), about + n / 20) for n in range(-6, 7))
    return round(found[1], 1)


def resize(step: PictureStep, change: Change) -> None:
    if not step.width and not step.height:
        raise Refused("resize needs a width or a height in pixels")
    change |= {"width": step.width, "height": step.height}


LIGHT = ("brightness", "contrast", "warmth", "shadows", "highlights", "haze", "noise")


def light(step: PictureStep, change: Change) -> None:
    change |= {name: getattr(step, name) for name in LIGHT if getattr(step, name)}
    if colors := strength(step.color):
        change["colors"] = colors
    if step.auto:
        change["auto"] = True
    if len(change) == (2 if "what" in change else 1):
        raise Refused("light needs auto, or how much brighter, warmer and so on")


def area(step: PictureStep, change: Change) -> None:
    if not step.box:
        raise Refused(f"{step.action} needs the box it's about")


def cut_out(step: PictureStep, change: Change) -> None:
    behind = step.color.strip().lower()
    if behind in ("", "none", "transparent", "see-through"):
        return
    change["behind"] = behind if behind == "blur" else ink(behind, "white")


@cache
def letters() -> frozenset[int]:
    """What can be written on a picture."""
    with TTFont(FONT, lazy=True) as font:
        return frozenset(font.getBestCmap()) | {10}


def write(step: PictureStep, change: Change) -> None:
    words = "\n".join(" ".join(line.split()) for line in step.text.strip().splitlines())
    if not words:
        raise Refused("write needs the text")
    if odd := "".join(dict.fromkeys(one for one in words if ord(one) not in letters())):
        raise Refused(f"there are no letters here for {odd}: leave that out")
    change |= {"text": words, "size": step.size, "color": ink(step.color, "white")}
    if not step.box:
        change["at"] = step.at or "bottom"


def form(step: PictureStep, change: Change) -> None:
    if not step.format and not step.megabytes:
        raise Refused("format needs jpg, png or webp, or how many megabytes it may have")
    change |= {"format": step.format, "megabytes": step.megabytes}


HOW: dict[str, Callable[[PictureStep, Change], None]] = {
    "crop": crop,
    "rotate": rotate,
    "straighten": rotate,
    "mirror": lambda step, change: change.update(way=step.way or "sideways"),
    "resize": resize,
    "light": light,
    "sharpen": lambda step, change: change.update(amount=step.amount),
    "blur": lambda step, change: change.update(amount=step.amount),
    "hide": area,
    "erase": area,
    "cut_out": cut_out,
    "write": write,
    "format": form,
}


# How it's done -----------------------------------------------------------------------------------


@dataclass
class Made:
    """A picture after its steps."""

    data: bytes
    ending: str
    width: int
    height: int
    note: str = ""


def upright(data: bytes) -> Image.Image:
    """A picture as it's seen: phones keep which way is up beside it."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            if opened.width * opened.height > MOST:
                raise AppError("file_too_large", "This picture is too large to change here.", 413)
            image = ImageOps.exif_transpose(opened)
            image.info = {k: v for k, v in opened.info.items() if k in ("exif", "icc_profile")}
            if image.info.get("exif"):  # It lies the right way from now on.
                about = image.getexif()
                about.pop(0x0112, None)
                image.info["exif"] = about.tobytes()
            clear = image.mode in ("RGBA", "LA", "PA") or "transparency" in opened.info
            wanted = "RGBA" if clear else "RGB"
            if image.mode != wanted:
                info = image.info
                if image.mode in ("CMYK", "LAB", "YCbCr"):
                    info.pop("icc_profile", None)
                image = image.convert(wanted)
                image.info = info
            return image
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise AppError("image_unreadable", "This picture can't be read.", 422) from None


GPS = 0x8825
UNPLACED = "Where the photo was taken isn't in it any more."


def hides(changes: list[Change]) -> bool:
    """Whether something in it isn't for everyone: then it's going to be shown around."""
    return any(
        one["action"] == "hide" or one["action"] == "blur" and one.get("box") for one in changes
    )


def unplaced(image: Image.Image) -> bool:
    """Takes out where it was taken. Says whether that was in it."""
    about = Image.Exif()
    about.load(image.info.get("exif") or b"")
    if GPS not in about:
        return False
    del about[GPS]
    image.info = {**image.info, "exif": about.tobytes()}
    return True


def size_of(data: bytes) -> tuple[int, int]:
    """How large it's seen, without reading all of it."""
    with Image.open(io.BytesIO(data)) as opened:
        sideways = opened.getexif().get(0x0112, 1) >= 5
        return (opened.height, opened.width) if sideways else opened.size


Command = tuple[str, dict[str, Any]]


def commands(image: Image.Image, changes: list[Change]) -> list[Command]:
    """What PhotoCraft is told."""
    long = max(image.size)
    out: list[Command] = []
    for change in changes:
        box = seen(change, image.size)
        act, amount = change["action"], change.get("amount", 50) / 100
        inside: list[Command] = []
        if act == "light":
            inside = lit(change, image)
        elif act == "black_and_white":
            inside = [("image.adjustments.blackWhite", {})]
        elif act == "sharpen":
            how = {"amount": round(40 + 160 * amount), "radius": round(max(0.8, long / 2200), 2)}
            inside = [("filter.sharpen.unsharpMask", {**how, "threshold": 2})]
        elif act == "blur":
            radius = max(1.0, long * 0.03 * amount * amount + long * 0.001)
            if box:  # What's blurred on purpose, such as a number, can't be made out any more.
                radius = max(radius, 0.3 * min(box[2] - box[0], box[3] - box[1]))
            inside = [("filter.blur.gaussianBlur", {"radius": round(min(250, radius), 1)})]
        elif act == "hide":
            inside = [("edit.fill", {"contents": "black"})]
        elif act == "erase":
            inside = [("edit.fill", {"contents": "contentAware"})]
        if box and inside:
            # What's blacked out is so to its edge. Light goes over into what's around it.
            least = min(box[2] - box[0], box[3] - box[1])
            soft = {"light": 0.16 * least, "sharpen": 0.05 * least, "blur": 0.004 * long}
            edge = round(min(250, soft.get(act, 0)))
            room = 0.02 * max(box[2] - box[0], box[3] - box[1]) + 2 if act == "erase" else edge
            out += [("select.rect", {**frame(box, image.size, room), "feather": edge})]
            out += [*inside, ("select.deselect", {})]
        else:
            out += inside
    return out


def frame(box: Box, size: tuple[int, int], room: float) -> dict[str, int]:
    """A box in whole pixels, with so much room around it: a soft edge is half in, half out."""
    left, top, right, bottom = box[0] - room, box[1] - room, box[2] + room, box[3] + room
    x, y = max(0, math.floor(left)), max(0, math.floor(top))
    wide, high = min(size[0], math.ceil(right)) - x, min(size[1], math.ceil(bottom)) - y
    return {"x": x, "y": y, "width": max(1, wide), "height": max(1, high)}


RAW = "filter.cameraRaw"


def lit(change: Change, image: Image.Image) -> list[Command]:
    """Light and color, all at once, as a raw photo is developed."""
    out, how = by_itself(image) if change.get("auto") else ([], {})
    colors = change.get("colors", 0)
    for name, more in (
        ("exposure", change.get("brightness", 0) * 0.016),
        ("contrast", change.get("contrast", 0)),
        ("shadows", change.get("shadows", 0)),
        ("highlights", -change.get("highlights", 0)),
        ("temperature", change.get("warmth", 0)),
        ("vibrance", colors),
        ("saturation", colors * (0.25 if colors > 0 else 0.8)),
        ("dehaze", change.get("haze", 0)),
        ("noiseLuminance", change.get("noise", 0)),
        ("noiseColor", change.get("noise", 0)),
    ):
        if more:
            limit = 5 if name == "exposure" else 100
            how[name] = round(max(-limit, min(limit, how.get(name, 0) + more)), 2)
    return [*out, (RAW, how)] if how else out


def by_itself(image: Image.Image) -> tuple[list[Command], dict[str, float]]:
    """What a picture needs, by how much of it is dark and how much is bright. It's gentle: a warm
    evening stays warm, and a night stays a night."""
    small = image.convert("L")
    small.thumbnail((512, 512))
    counts, size = small.histogram(), small.width * small.height

    def at(part: float) -> float:
        """How bright it is where so much of the picture is darker."""
        found = 0
        for level, count in enumerate(counts):
            found += count
            if found >= part * size:
                return level / 255
        return 1.0

    if sum(count > size * 0.0004 for count in counts) < 48:  # A drawing, not a photo.
        return [], {"contrast": 8, "vibrance": 12}
    low, middle, high = at(0.005), at(0.5), at(0.995)
    burnt = sum(counts[252:]) > 0.01 * size  # White through and through: that stays white.
    out: list[Command] = []
    if high - low < 0.75:  # Washed out: first it gets most of the way from black to white.
        black, white = 0.8 * low, high + 0.8 * (1 - high) if high > 0.98 else high + 0.1
        levels = {"inBlack": round(255 * black), "inWhite": min(255, round(255 * white))}
        out = [("image.adjustments.levels", levels)]
        low, middle, high = (
            max(0.0, min(1.0, (one - black) / (min(1.0, white) - black)))
            for one in (low, middle, high)
        )
    aim = middle + 0.6 * (min(max(middle, 0.4), 0.6) - middle)
    exposure = 2.2 * math.log2(max(aim, 0.02) / max(middle, 0.02))
    # Where there's something bright already, it's dark on purpose.
    room = 2.2 * math.log2(0.97 / max(high, 0.05))
    exposure = max(0 if burnt else -0.8, min(exposure, 1.4, room + 0.5))
    gain = 2 ** (exposure / 2.2)
    bright = sum(counts[243:]) / size
    dark = sum(counts[: round(31 / gain)]) / size
    how = {
        "exposure": round(exposure, 2),
        "whites": round(max(0, min(50, (0.96 - min(1, high * gain)) * 170))),
        "blacks": -round(max(0, min(50, (low * gain - 0.03) * 190))),
        "highlights": 0 if burnt else -round(8 + min(30, 300 * bright)),
        "shadows": round(6 + min(30, 60 * dark)),
        "vibrance": 12,
        "clarity": 5,
    }
    return out, {name: value for name, value in how.items() if value}


def developed(image: Image.Image, told: list[Command], tools: Tools) -> Image.Image:
    """Through PhotoCraft and back, without losing anything on the way."""
    if not told:
        return image
    with tools.job() as folder:
        source, target = folder / "in.tif", folder / "out.tif"
        image.save(source, icc_profile=image.info.get("icc_profile"))
        says = ["run", source.name, "--no-gpu"]
        for name, how in told:
            says += ["--cmd", name, "--params", json.dumps(how)]
        tools.run("photocraft", [*says, "--out", target.name], folder)
        with Image.open(target) as done:
            out = done.convert(image.mode)
    out.info = image.info
    return out


def laid(image: Image.Image, view: View) -> Image.Image:
    """The part of it that's seen, as it's to lie."""
    size = (max(1, round(view.width)), max(1, round(view.height)))
    a, b, c, d, e, f = view.to
    turns: dict[tuple[int, ...], Image.Transpose | None] = {
        (1, 0, 0, 1): None,
        (0, -1, 1, 0): Image.Transpose.ROTATE_270,
        (-1, 0, 0, -1): Image.Transpose.ROTATE_180,
        (0, 1, -1, 0): Image.Transpose.ROTATE_90,
        (-1, 0, 0, 1): Image.Transpose.FLIP_LEFT_RIGHT,
        (1, 0, 0, -1): Image.Transpose.FLIP_TOP_BOTTOM,
        (0, 1, 1, 0): Image.Transpose.TRANSPOSE,
        (0, -1, -1, 0): Image.Transpose.TRANSVERSE,
    }
    lies = tuple(round(one) for one in (a, b, d, e))
    straight = all(abs(one - to) < 1e-9 for one, to in zip((a, b, d, e), lies, strict=True))
    if straight and lies in turns:  # Not a pixel of it changes.
        way = turns[lies]
        out = image.transpose(way) if way is not None else image
        whole = view.box((0, 0, *image.size))
        x = min(max(0, round(-whole[0])), out.width - 1)
        y = min(max(0, round(-whole[1])), out.height - 1)
        out = out.crop((x, y, min(out.width, x + size[0]), min(out.height, y + size[1])))
    else:
        part = a * e - b * d
        back = (
            e / part, -b / part, (b * f - c * e) / part,
            -d / part, a / part, (c * d - a * f) / part,
        )  # fmt: skip
        out = image.transform(size, Image.Transform.AFFINE, back, Image.Resampling.BICUBIC)
    out.info = image.info
    return out


def within(mask: Image.Image, box: Box | None) -> Image.Image:
    """Of what's in front, only what's in this box, or a little over its edge."""
    if box is None:
        return mask
    room = 0.03 * max(mask.size)
    kept = Image.new("L", mask.size, 0)
    place = (
        max(0, round(box[0] - room)),
        max(0, round(box[1] - room)),
        min(mask.width, round(box[2] + room)),
        min(mask.height, round(box[3] + room)),
    )
    kept.paste(mask.crop(place), place)
    return kept


def cut(image: Image.Image, mask: Image.Image, behind: str) -> Image.Image:
    """What's in front, without what was behind it."""
    front = image.convert("RGBA")
    front.putalpha(mask)
    if not behind:
        out = front
    else:
        if behind == "blur":
            back = image.convert("RGB").filter(ImageFilter.GaussianBlur(max(image.size) * 0.012))
        else:
            back = Image.new("RGB", image.size, behind)
        back.paste(front, mask=mask)
        out = back
    out.info = image.info
    return out


SIZES = {"small": 0.035, "medium": 0.06, "large": 0.105}


def written(image: Image.Image, change: Change, box: Box | None) -> Image.Image:
    """Words on a picture, as large as fits, with a soft shadow so that they're read on
    anything."""
    w, h = image.size
    edge = 0.045 * min(w, h)
    left, top, right, bottom = box or (edge, edge, w - edge, h - edge)
    wide, high = max(8.0, right - left), max(8.0, bottom - top)
    size = SIZES[change["size"]] * (w + h) / 2 if not box else high
    pen = ImageDraw.Draw(image)
    while True:
        font = ImageFont.truetype(str(FONT), max(8, round(size)))
        lines = wrapped(change["text"], font, wide)
        step = round(size * 1.16)
        widest = max(font.getlength(line) for line in lines)
        if size <= 9 or (len(lines) * step <= high and widest <= wide):
            break
        size *= 0.94
    at = change.get("at") or "center"
    tall = len(lines) * step
    y = top if "top" in at else bottom - tall if "bottom" in at else (top + bottom - tall) / 2
    places = []
    for line in lines:
        long = font.getlength(line)
        x = left if "left" in at else right - long if "right" in at else (left + right - long) / 2
        places.append(((round(x), round(y)), line))
        y += step
    info, base = image.info, image.convert("RGBA")
    dark = sum(ImageColor.getrgb(change["color"])[:3]) < 384
    shade = Image.new("RGBA", image.size, (255, 255, 255, 0) if dark else (0, 0, 0, 0))
    pen = ImageDraw.Draw(shade)
    for where, line in places:
        pen.text(where, line, font=font, fill=(255, 255, 255, 190) if dark else (0, 0, 0, 170))
    base.alpha_composite(shade.filter(ImageFilter.GaussianBlur(max(1.0, size * 0.09))))
    pen = ImageDraw.Draw(base)
    for where, line in places:
        pen.text(where, line, font=font, fill=change["color"])
    out = base if image.mode == "RGBA" else base.convert("RGB")
    out.info = info
    return out


def wrapped(text: str, font: ImageFont.FreeTypeFont, wide: float) -> list[str]:
    out = []
    for line in text.split("\n"):
        here = ""
        for word in line.split(" "):
            more = f"{here} {word}".strip()
            if here and font.getlength(more) > wide:
                out.append(here)
                more = word
            here = more
        out.append(here)
    return out


def sized(image: Image.Image, width: int, height: int) -> Image.Image:
    """As large as it's to be. With both sides told, what doesn't fit is cut off around it."""
    w, h = image.size
    if width and height:
        out = ImageOps.fit(image, (width, height), Image.Resampling.LANCZOS)
    else:
        part = width / w if width else height / h
        size = (width or max(1, round(w * part)), height or max(1, round(h * part)))
        out = image.resize(size, Image.Resampling.LANCZOS)
    out.info = image.info
    return out


def packed(image: Image.Image, ending: str, limit: float) -> Made:
    """The file: as good as it was, or as small as it has to be."""
    kind = KINDS[ending]
    about = {k: v for k, v in image.info.items() if k in ("exif", "icc_profile") and v}
    if kind == "JPEG" and image.mode != "RGB":
        flat = Image.new("RGB", image.size, "white")
        flat.paste(image, mask=image.getchannel("A"))
        image = flat

    def tried(shown: Image.Image, quality: int) -> bytes:
        out = io.BytesIO()
        if kind == "PNG":
            shown.save(out, kind, **about, compress_level=6)
        else:
            shown.save(out, kind, **about, quality=quality)
        return out.getvalue()

    data = tried(image, 93)
    most, shown = limit * 1_000_000, image
    while most and len(data) > most:
        for quality in (85, 76, 66, 55) if kind != "PNG" else ():
            data = tried(shown, quality)
            if len(data) <= most:
                break
        else:
            if min(shown.size) < 64:
                raise AppError("bad_input", "It can't be made that small.", 422)
            part = max(0.5, min(0.9, math.sqrt(most / len(data))))
            size = (max(1, round(shown.width * part)), max(1, round(shown.height * part)))
            shown = image.resize(size, Image.Resampling.LANCZOS)
            data = tried(shown, 85)
    return Made(data, ending, *shown.size)


def order(changes: list[Change]) -> list[Change]:
    """What's blacked out is black, whatever is done to the light. Words are written on what's left
    of the picture, and how large and what kind of file it is comes last."""
    late = {"hide": 1, "write": 2, "resize": 3, "format": 4}
    return sorted(changes, key=lambda change: late.get(change["action"], 0))


def render(data: bytes, ending: str, changes: list[Change], tools: Tools, front: Front) -> Made:
    """The picture with these steps done."""
    image = upright(data)
    size, steps = image.size, order(changes)
    note = UNPLACED if hides(steps) and unplaced(image) else ""
    out = developed(image, commands(image, steps), tools)
    for change in steps:
        if change["action"] == "cut_out":
            mask = within(front(image, tools), seen(change, size))
            out = cut(out, mask, change.get("behind", ""))
    view = looked(size, steps)
    out = laid(out, view)
    form: Change = {}
    for change in steps:
        box = seen(change, size)
        if change["action"] == "write":
            out = written(out, change, view.box(box) if box else None)
        elif change["action"] == "resize":
            out = sized(out, change["width"], change["height"])
        elif change["action"] == "format":
            form |= {key: change[key] for key in ("format", "megabytes") if change[key]}
    wanted = f".{form['format']}" if form.get("format") else ending
    if wanted not in KINDS or (out.mode == "RGBA" and KINDS[wanted] == "JPEG"):
        wanted = ".png"  # See-through, which a JPG can't be.
    return replace(packed(out, wanted, form.get("megabytes", 0)), note=note)


Front = Callable[[Image.Image, Tools], Image.Image]


def front(image: Image.Image, tools: Tools) -> Image.Image:
    """What's in front, as a mask: white where it is. Apple's Vision finds it on a Mac, and
    PhotoCraft where that can't."""
    from ..craft import subject

    found = subject.found(image)
    if found is not None:
        return found
    with tools.job() as folder:
        source, target = folder / "in.tif", folder / "out.png"
        image.convert("RGB").save(source)
        told = ["run", source.name, "--no-gpu", "--cmd", "layer.removeBackground", "--params", "{}"]
        tools.run("photocraft", [*told, "--out", target.name], folder)
        with Image.open(target) as done:
            return done.convert("RGBA").getchannel("A")


# How it's said -----------------------------------------------------------------------------------


def by(amount: float, more: str, less: str) -> str:
    return f"{more if amount > 0 else less} (+{amount})" if amount > 0 else f"{less} ({amount})"


def told(change: Change, size: tuple[int, int], before: list[Change]) -> str:
    """A step, as it stands on the card."""
    what = change.get("what", "")
    part = what or "a part"
    act = change["action"]
    if act == "crop":
        box = framed(looked(size, before), seen(change, size), change.get("shape") or 0)
        wide, high = round(box[2] - box[0]), round(box[3] - box[1])
        shape = f" ({change['said']})" if change.get("said") else ""
        to = f" to {what}" if what else ""
        return f"Crop{to}{shape}: {wide:,} × {high:,} pixels"
    if act == "rotate":
        turn = {90: "Turn to the right", 180: "Turn upside down", 270: "Turn to the left"}
        degrees = change["degrees"]
        return turn.get(degrees) or f"Turn by {degrees:g}° and trim the edges"
    if act == "light":
        return lightly(change) + (f" on {what}" if what and change.get("box") else "")
    if act == "blur":
        return f"Blur {part}" if change.get("box") else "Blur all of it"
    if act == "cut_out":
        behind = change.get("behind")
        named = {"#ffffff": "white", "#000000": "black"}.get(behind or "", behind)
        return (
            "Take the background away"
            if not behind
            else "Blur the background"
            if behind == "blur"
            else f"Put it on {named}"
        )
    if act == "write":
        where = f", {change['at'].replace('_', ' ')}" if change.get("at") else ""
        return f"Write “{change['text']}”{where}"
    if act == "resize":
        wide, high = change["width"], change["height"]
        if wide and high:
            return f"Make it {wide:,} × {high:,} pixels"
        return f"Make it {wide or high:,} pixels {'wide' if wide else 'high'}"
    if act == "format":
        kind = f"Save it as {change['format'].upper()}" if change["format"] else "Make the file"
        most = f"{change['megabytes']:g} MB" if change["megabytes"] else ""
        return kind + (
            f", at most {most}" if most and change["format"] else f" at most {most}" if most else ""
        )
    return {
        "mirror": "Turn it upside down like in water"
        if change.get("way") == "upside_down"
        else "Mirror it",
        "black_and_white": "Black and white",
        "sharpen": f"Sharpen {what}" if what and change.get("box") else "Sharpen",
        "hide": f"Black out {part}",
        "erase": f"Erase {part}",
    }[act]


def lightly(change: Change) -> str:
    said = ["Light and color by itself"] if change.get("auto") else []
    for name, more, less in (
        ("brightness", "brighter", "darker"),
        ("contrast", "more contrast", "less contrast"),
        ("colors", "stronger colors", "softer colors"),
        ("warmth", "warmer", "cooler"),
        ("shadows", "lighter shadows", ""),
        ("highlights", "calmer highlights", ""),
        ("haze", "less haze", ""),
        ("noise", "less grain", ""),
    ):
        if amount := change.get(name):
            said.append(by(amount, more, less))
    text = ", ".join(said)
    return text[0].upper() + text[1:]

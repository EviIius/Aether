"""Windows drawings (EMF and WMF) as SVG, so a page can show them: charts and tables pasted from
Excel, old clip art, the picture an embedded object leaves of itself.

Both are lists of calls to Windows' drawing functions: pick a pen, draw a polygon, write some
words. They're played back here into SVG; emf.py and wmf.py read the calls of the two kinds. What
only newer programs read (EMF+) comes with these calls beside it in nearly every file. A drawing
without any is left to be a labelled box.
"""

from __future__ import annotations

import base64
import io
import math
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from PIL import Image

from .symbols import signed, symbols

MOST_RECORDS = 200_000
MOST_OUTPUT = 12 * 1024**2
Matrix = tuple[float, float, float, float, float, float]
Dot = tuple[float, float]
ONE: Matrix = (1, 0, 0, 1, 0, 0)
# How a line is drawn, in widths of it: dash, dot, dash dot, dash dot dot.
DASHES = {1: "3 1", 2: "1 1", 3: "3 1 1 1", 4: "3 1 1 1 1 1"}
STOCK_BRUSH = {0: "#FFFFFF", 1: "#C0C0C0", 2: "#808080", 3: "#404040", 4: "#000000", 18: "#FFFFFF"}


class NotDrawn(Exception):
    """Nothing in it that can be played back."""


def times(one: Matrix, two: Matrix) -> Matrix:
    """First one, then two."""
    a, b, c, d, e, f = one
    k, m, n, o, p, q = two
    return (
        a * k + b * n,
        a * m + b * o,
        c * k + d * n,
        c * m + d * o,
        e * k + f * n + p,
        e * m + f * o + q,
    )


def short(value: float) -> str:
    return f"{round(value, 2):g}"


def tone(value: int) -> str:
    return f"#{value & 255:02X}{value >> 8 & 255:02X}{value >> 16 & 255:02X}"


@dataclass(frozen=True)
class Pen:
    color: str = "#000000"
    width: float = 0  # 0: as thin as can be.
    dash: str = ""
    cap: str = "round"
    join: str = "round"


@dataclass(frozen=True)
class Font:
    size: float = 12
    family: str = "Arial"
    bold: bool = False
    italic: bool = False
    under: bool = False
    struck: bool = False
    turn: float = 0  # Degrees, against the clock.
    letters: str = "cp1252"  # How the older kind writes them.


@dataclass(frozen=True)
class State:
    pen: Pen | None = Pen()
    # A colour, nothing, or a pattern of two: how much of it is in the paper's, the rest is ink.
    brush: str | float | None = "#FFFFFF"
    font: Font = Font()
    ink: str = "#000000"
    paper: str = "#FFFFFF"
    opaque: bool = True  # Words on paper of their own.
    align: int = 0
    winding: bool = False
    rop: int = 13
    world: Matrix = ONE
    mode: int = 1
    window: tuple[float, float, float, float] = (0, 0, 1, 1)
    view: tuple[float, float, float, float] = (0, 0, 1, 1)
    clip: str = ""
    at: Dot = (0, 0)


@dataclass
class Sheet:
    """What's been drawn so far."""

    out: list[str] = field(default_factory=list)
    defs: list[str] = field(default_factory=list)
    group: str = ""
    size: int = 0
    made: int = 0

    def put(self, text: str, clip: str) -> None:
        if clip != self.group:
            if self.group:
                self.out.append("</g>")
            if clip:
                self.out.append(f'<g clip-path="url(#{clip})">')
            self.group = clip
        self.out.append(text)
        self.made += 1
        self.size += len(text)
        if self.size > MOST_OUTPUT:
            raise NotDrawn("too much")

    def cut(self, path: str, rule: str, within: str) -> str:
        """A clip, inside the one there was."""
        name = f"c{len(self.defs)}"
        inside = f' clip-path="url(#{within})"' if within else ""
        self.defs.append(
            f'<clipPath id="{name}"{inside}><path d="{path}" clip-rule="{rule}"/></clipPath>'
        )
        return name

    def svg(self, box: tuple[float, float, float, float]) -> str:
        if not self.made:
            raise NotDrawn("nothing drawn")
        x, y, w, h = box
        body = "".join(self.out) + ("</g>" if self.group else "")
        defs = f"<defs>{''.join(self.defs)}</defs>" if self.defs else ""
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'viewBox="{short(x)} {short(y)} {short(w)} {short(h)}" width="{short(w)}" '
            f'height="{short(h)}" preserveAspectRatio="none">{defs}{body}</svg>'
        )


class Player:
    """The calls both kinds have."""

    def __init__(self) -> None:
        self.now = State()
        self.saved: list[State] = []
        self.sheet = Sheet()
        self.path: list[str] | None = None  # While one is being made.
        self.kept: str = ""  # The path that was made last.
        self.mask: tuple[tuple[float, ...], Image.Image] | None = None
        # What's written, with where it begins, how wide it is and how large its letters are.
        self.written: list[tuple[float, float, float, float, str]] = []

    # Where things are

    def matrix(self) -> Matrix:
        """From what a call says to the drawing."""
        now = self.now
        if now.mode in (7, 8):
            wx, wy, ww, wh = now.window
            vx, vy, vw, vh = now.view
            sx, sy = vw / (ww or 1), vh / (wh or 1)
            if now.mode == 7 and sx and sy:  # The same scale both ways.
                least = min(abs(sx), abs(sy))
                sx, sy = math.copysign(least, sx), math.copysign(least, sy)
            page: Matrix = (sx, 0, 0, sy, vx - wx * sx, vy - wy * sy)
        else:
            page = (1, 0, 0, 1, now.view[0] - now.window[0], now.view[1] - now.window[1])
        return times(now.world, page)

    def dot(self, x: float, y: float) -> Dot:
        a, b, c, d, e, f = self.matrix()
        return a * x + c * y + e, b * x + d * y + f

    def scale(self) -> float:
        a, b, c, d, _, _ = self.matrix()
        return math.sqrt(abs(a * d - b * c))

    # Drawing

    def draw(self, d: str, fill: bool = True, stroke: bool = True) -> None:
        now = self.now
        if self.path is not None:
            self.path.append(d)
            return
        if now.rop == 11 or not d:  # "Leave it as it is."
            return
        area = self.filling() if fill else ""
        look = f' fill="{area or "none"}"'
        if area and not now.winding:
            look += ' fill-rule="evenodd"'
        if stroke and now.pen:
            look += self.ruled(now.pen)
        elif not area:
            return
        self.sheet.put(f'<path d="{d}"{look}/>', now.clip)

    def filling(self) -> str:
        now = self.now
        if isinstance(now.brush, str) or now.brush is None:
            return now.brush or ""
        ink, paper = (
            [int(one[at : at + 2], 16) for at in (1, 3, 5)] for one in (now.ink, now.paper)
        )
        mixed = (round(i + (p - i) * now.brush) for i, p in zip(ink, paper, strict=True))
        return "#" + "".join(f"{one:02X}" for one in mixed)

    def area(self, d: str, shade: str) -> None:
        self.sheet.put(f'<path d="{d}" fill="{shade}"/>', self.now.clip)

    def ruled(self, pen: Pen) -> str:
        width = max(pen.width * self.scale(), 1)
        said = f' stroke="{pen.color}" stroke-width="{short(width)}"'
        if pen.dash:
            parts = " ".join(short(float(one) * width) for one in pen.dash.split())
            said += f' stroke-dasharray="{parts}"'
        if pen.cap != "butt" and width > 1.5:
            said += f' stroke-linecap="{pen.cap}"'
        return said + (f' stroke-linejoin="{pen.join}"' if width > 1.5 else "")

    def joined(self, dots: Sequence[Dot], closed: bool = False, go_on: bool = False) -> str:
        if not dots:
            return ""
        placed = [self.dot(*one) for one in dots]
        first = "L" if go_on else "M"
        text = first + "L".join(f"{short(x)} {short(y)}" for x, y in placed)
        return text + ("Z" if closed else "")

    def curved(self, dots: Sequence[Dot], go_on: bool = False) -> str:
        placed = [f"{short(x)} {short(y)}" for x, y in (self.dot(*one) for one in dots)]
        if go_on:
            return "C" + " ".join(placed[: len(placed) // 3 * 3])
        rest = placed[1 : 1 + (len(placed) - 1) // 3 * 3]
        return f"M{placed[0]}" + ("C" + " ".join(rest) if rest else "") if placed else ""

    def from_here(self) -> str:
        """Where a line that goes on begins: nowhere new while a path is being made."""
        if self.path:
            return ""
        x, y = self.dot(*self.now.at)
        return f"M{short(x)} {short(y)}"

    def oval(self, left: float, top: float, right: float, bottom: float) -> str:
        """As four curves, which any transform keeps right."""
        cx, cy, rx, ry = (
            (left + right) / 2,
            (top + bottom) / 2,
            (right - left) / 2,
            (bottom - top) / 2,
        )
        k = 0.5523
        dots = [
            (cx + rx, cy), (cx + rx, cy + k * ry), (cx + k * rx, cy + ry), (cx, cy + ry),
            (cx - k * rx, cy + ry), (cx - rx, cy + k * ry), (cx - rx, cy),
            (cx - rx, cy - k * ry), (cx - k * rx, cy - ry), (cx, cy - ry),
            (cx + k * rx, cy - ry), (cx + rx, cy - k * ry), (cx + rx, cy),
        ]  # fmt: skip
        return self.curved(dots) + "Z"

    def box(self, left: float, top: float, right: float, bottom: float) -> str:
        return self.joined(
            [(left, top), (right, top), (right, bottom), (left, bottom)], closed=True
        )

    def round_box(
        self, left: float, top: float, right: float, bottom: float, w: float, h: float
    ) -> str:
        x, y = min(abs(w), abs(right - left)) / 2, min(abs(h), abs(bottom - top)) / 2
        k = 0.4477
        steps = [
            ("L", [(left + x, top), (right - x, top)]),
            ("C", [(right - k * x, top), (right, top + k * y), (right, top + y)]),
            ("L", [(right, bottom - y)]),
            ("C", [(right, bottom - k * y), (right - k * x, bottom), (right - x, bottom)]),
            ("L", [(left + x, bottom)]),
            ("C", [(left + k * x, bottom), (left, bottom - k * y), (left, bottom - y)]),
            ("L", [(left, top + y)]),
            ("C", [(left, top + k * y), (left + k * x, top), (left + x, top)]),
        ]
        text = ""
        for kind, dots in steps:
            text += self.curved(dots, True) if kind == "C" else self.joined(dots, False, bool(text))
        return text + "Z"

    def arc(self, box: tuple[float, ...], ends: tuple[float, ...], kind: str) -> str:
        """Part of an oval, against the clock from one end to the other."""
        left, top, right, bottom = box
        cx, cy, rx, ry = (
            (left + right) / 2,
            (top + bottom) / 2,
            abs(right - left) / 2 or 1,
            abs(bottom - top) / 2 or 1,
        )
        first = math.atan2((ends[1] - cy) / ry, (ends[0] - cx) / rx)
        last = math.atan2((ends[3] - cy) / ry, (ends[2] - cx) / rx)
        sweep = (first - last) % (2 * math.pi) or 2 * math.pi
        count = max(2, math.ceil(sweep / 0.2))
        dots = [
            (
                cx + rx * math.cos(first - sweep * n / count),
                cy + ry * math.sin(first - sweep * n / count),
            )
            for n in range(count + 1)
        ]
        if kind == "pie":
            dots.append((cx, cy))
        return self.joined(dots, closed=kind != "arc")

    # Clips

    def clip_to(self, path: str, mode: int = 1) -> None:
        within = self.now.clip if mode == 1 else ""
        rule = "nonzero" if self.now.winding else "evenodd"
        self.now = replace(self.now, clip=self.sheet.cut(path, rule, within) if path else "")

    # Words

    def write(self, text: str, x: float, y: float, steps: list[float]) -> None:
        now, font = self.now, self.now.font
        if symbols(font.family):
            text, font = (
                "".join(signed(ch, font.family) for ch in text),
                replace(font, family="Arial"),
            )
        shown = "".join(ch if ch.isprintable() else " " for ch in text)
        if not shown.strip() and not now.opaque:
            return
        if now.align & 1:  # On from where the last words ended.
            x, y = now.at
        wide = sum(steps) if steps else len(shown) * font.size * 0.5
        turn = math.radians(font.turn)
        along, down = (math.cos(turn), -math.sin(turn)), (math.sin(turn), math.cos(turn))
        back = {2: 1.0, 6: 0.5}.get(now.align & 6, 0.0) * wide
        rise = {24: 0.0, 8: -0.21}.get(now.align & 24, 0.9) * font.size
        if now.align & 1:
            self.now = replace(now, at=(x + along[0] * wide, y + along[1] * wide))
        if not shown.strip():
            return
        x, y = x - along[0] * back + down[0] * rise, y - along[1] * back + down[1] * rise
        a, b, c, d, _, _ = self.matrix()
        e, f = self.dot(x, y)
        # Letters are never mirrored, whichever way the drawing counts.
        size = font.size * (math.hypot(c, d) or 1)
        stretch = (math.hypot(a, b) or 1) / (math.hypot(c, d) or 1)
        lean = math.degrees(math.atan2(b, a)) if a >= 0 or abs(b) > abs(a) else 0
        lean -= font.turn * (1 if d >= 0 else -1)
        places = ""
        if steps and len(steps) >= len(shown):
            at, listed = 0.0, []
            for step in steps[: len(shown)]:
                listed.append(short(at * (math.hypot(a, b) or 1) / stretch))
                at += step
            places = f' x="{" ".join(listed)}"'
        if abs(lean) < 1:
            self.written.append((e, f, wide * (math.hypot(a, b) or 1), size, shown))
        move = f"translate({short(e)} {short(f)})"
        if abs(lean) > 0.05:
            move += f" rotate({short(lean)})"
        if abs(stretch - 1) > 0.02:
            move += f" scale({stretch:.4g} 1)"
        family = quoteattr(
            f"{font.family}, {'Times, serif' if 'Times' in font.family else 'Arial, sans-serif'}"
        )
        look = f' font-family={family} font-size="{short(size)}" fill="{now.ink}"'
        if font.bold:
            look += ' font-weight="700"'
        if font.italic:
            look += ' font-style="italic"'
        lines = [
            name
            for name, there in (("underline", font.under), ("line-through", font.struck))
            if there
        ]
        if lines:
            look += f' text-decoration="{" ".join(lines)}"'
        self.sheet.put(
            f'<text transform="{move}"{places}{look} xml:space="preserve">{escape(shown)}</text>',
            now.clip,
        )

    def lines(self) -> list[str]:
        """What's written on it, line by line, with a tab where there's a gap: a table that was
        pasted as a picture reads like one."""
        rows: list[list[tuple[float, float, float, float, str]]] = []
        for one in sorted(self.written, key=lambda one: (one[1], one[0])):
            if rows and abs(rows[-1][0][1] - one[1]) < one[3] * 0.4:
                rows[-1].append(one)
            else:
                rows.append([one])
        said = []
        for row in rows:
            text, end = "", 0.0
            seen: list[tuple[float, float, float, float, str]] = []
            for one in sorted(row):
                x, _, wide, size, words = one
                if any(old[4] == words and abs(old[0] - x) < size * 0.3 for old in seen):
                    continue  # Its shadow.
                seen.append(one)
                gap = x - end if text else 0
                if gap > size * 1.2:
                    text = text.rstrip() + "\t"
                elif gap > size * 0.15 and not text.endswith(" ") and not words.startswith(" "):
                    text += " "
                text, end = text + words, max(end, x + wide)
            if text.strip():
                said.append(text.strip())
        return said

    # Pictures

    def show(
        self, picture: Image.Image | None, box: tuple[float, float, float, float], rop: int
    ) -> None:
        """A picture put on the drawing. One that's cut out comes as two: first where it isn't,
        then itself."""
        x, y, w, h = box
        if picture is None:
            # Only the brush, or black, or white.
            shade = {0xF00021: self.filling(), 0x42: "#000000", 0xFF0062: "#FFFFFF"}.get(rop)
            if shade:
                self.area(self.box(x, y, x + w, y + h), shade)
            return
        place = tuple(map(float, box))
        if rop == 0x008800C6:  # And: what's black in it is where the next one goes.
            self.mask = place, picture.convert("L")
            return
        if self.mask and rop in (0x00EE0086, 0x00660046):
            where, holes = self.mask
            if where == place:
                picture = picture.convert("RGBA")
                picture.putalpha(holes.resize(picture.size).point(lambda v: 255 - v))
        self.mask = None
        self.place(picture, box)

    def place(self, picture: Image.Image, box: tuple[float, float, float, float]) -> None:
        x, y, w, h = box
        out = io.BytesIO()
        picture.save(out, "PNG")
        data = base64.b64encode(out.getvalue()).decode()
        a, b, c, d, _, _ = self.matrix()
        e, f = self.dot(x, y)
        across, down = picture.size
        move = [a * w / across, b * w / across, c * h / down, d * h / down, e, f]
        self.sheet.put(
            f'<image width="{across}" height="{down}" preserveAspectRatio="none" '
            f'transform="matrix({" ".join(f"{one:.6g}" for one in move)})" '
            f'xlink:href="data:image/png;base64,{data}"/>',
            self.now.clip,
        )


def bitmap(info: bytes, bits: bytes, colours: int = 0) -> Image.Image | None:
    """A device-independent bitmap, which is a .bmp file without its first 14 bytes."""
    if len(info) < 16:
        return None
    size = struct.unpack_from("<I", info)[0]
    if size == 12:
        w, h, _, depth = struct.unpack_from("<HHHH", info, 4)
        packed = 0
    else:
        w, h, _, depth, packed = struct.unpack_from("<iiHHI", info, 4)
    if not w or not h or abs(w * h) > 40_000_000:
        return None
    if packed in (4, 5):  # A JPEG or PNG in it.
        return Image.open(io.BytesIO(bits)).convert("RGB")
    head = struct.pack("<2sIHHI", b"BM", 14 + len(info) + len(bits), 0, 0, 14 + len(info))
    picture = Image.open(io.BytesIO(head + info + bits))
    picture.load()
    if depth == 32 and picture.mode == "RGBA" and not picture.getchannel("A").getbbox():
        picture.putalpha(255)
    return picture if picture.mode in ("RGB", "RGBA", "L") else picture.convert("RGB")


def clear(info: bytes, bits: bytes) -> Image.Image | None:
    """A bitmap that says how clear each of its dots is."""
    w, h, _, depth = struct.unpack_from("<iiHH", info, 4)
    if depth != 32 or w <= 0 or len(bits) < abs(w * h) * 4 or abs(w * h) > 40_000_000:
        return None
    # Their colours are already as faint as they are.
    way = -1 if h > 0 else 1
    return Image.frombuffer("RGBa", (w, abs(h)), bits, "raw", "BGRa", 0, way).convert("RGBA")


def lettered(height: float) -> float:
    """The size of letters: a font's height is either theirs or, above zero, that of its lines."""
    return abs(height) if height < 0 else (height or 12) / 1.17


# Windows' alphabets by a font's number for them; the signs of a symbol font are only numbers.
LETTERS = {
    2: "latin-1", 128: "cp932", 129: "cp949", 134: "gbk", 136: "cp950", 161: "cp1253",
    162: "cp1254", 163: "cp1258", 177: "cp1255", 178: "cp1256", 186: "cp1257", 204: "cp1251",
    222: "cp874", 238: "cp1250",
}  # fmt: skip


def lines_of(style: int) -> tuple[str, str, str]:
    """A pen's dashes, the ends of its lines and their corners."""
    cap = {0x000: "round", 0x100: "square", 0x200: "butt"}.get(style & 0xF00, "round")
    join = {0x0000: "round", 0x1000: "bevel", 0x2000: "miter"}.get(style & 0xF000, "round")
    return DASHES.get(style & 15, ""), cap, join


def cropped(picture: Image.Image, part: Any, upwards: bool) -> Image.Image:
    """The part of a picture that's asked for. Some calls count its rows from the bottom."""
    x, y, w, h = part
    if w <= 0 or h <= 0 or (w, h) == picture.size and not x and not y:
        return picture
    top = picture.height - y - h if upwards else y
    box = (max(0, x), max(0, top), min(picture.width, x + w), min(picture.height, top + h))
    return picture.crop(box) if box[2] > box[0] and box[3] > box[1] else picture


def mean(picture: Image.Image | None) -> str:
    """A pattern as the one colour it looks like from afar."""
    if picture is None:
        return "#808080"
    red, green, blue = picture.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))  # type: ignore[misc]
    return f"#{red:02X}{green:02X}{blue:02X}"


def light(picture: Image.Image) -> float:
    """How much of a pattern of two colours is in the lighter one."""
    grey = picture.convert("L")
    return sum(grey.histogram()[128:]) / (grey.width * grey.height)


def stock(now: State, name: int) -> State:
    """What Windows has ready: a white brush, a black pen, no pen."""
    if name in STOCK_BRUSH:
        return replace(now, brush=STOCK_BRUSH[name])
    if name == 5:
        return replace(now, brush=None)
    if name in (6, 7, 8, 19):
        return replace(now, pen=None if name == 8 else Pen("#FFFFFF" if name == 6 else "#000000"))
    return replace(now, font=Font(12)) if 10 <= name <= 17 else now


def halves(data: bytes) -> tuple[bytes, bytes]:
    """A bitmap in one piece as what's said of it, its colours too, and its dots."""
    (size,) = struct.unpack_from("<I", data)
    if size == 12:
        (depth,) = struct.unpack_from("<H", data, 10)
        end = 12 + (3 << depth if depth <= 8 else 0)
        return data[:end], data[end:]
    depth, packed = struct.unpack_from("<HI", data, 14)
    (used,) = struct.unpack_from("<I", data, 32)
    end = (
        size
        + 4 * (used or (1 << depth if depth <= 8 else 0))
        + (12 if packed == 3 and size == 40 else 0)
    )
    return data[:end], data[end:]

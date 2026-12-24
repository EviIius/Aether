"""Windows drawings of the 32-bit kind (EMF): what Excel and PowerPoint leave of an object, and
what's pasted as an "enhanced metafile". The player is in metafile.py."""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from .metafile import (
    MOST_RECORDS,
    ONE,
    Dot,
    Font,
    Matrix,
    Pen,
    Player,
    bitmap,
    clear,
    cropped,
    lettered,
    light,
    lines_of,
    mean,
    stock,
    times,
    tone,
)


class Emf(Player):
    """The 32-bit kind."""

    def __init__(self, data: bytes) -> None:
        super().__init__()
        self.data = data
        self.things: dict[int, Any] = {}

    def svg(self) -> str:
        data = self.data
        bounds = struct.unpack_from("<4i", data, 8)
        frame = struct.unpack_from("<4i", data, 24)
        device, mm = struct.unpack_from("<2i", data, 72), struct.unpack_from("<2i", data, 80)
        # What's shown is the frame, in hundredths of a millimetre of the screen it was made for.
        left, top, right, bottom = (
            frame[n] * device[n % 2] / ((mm[n % 2] or 1) * 100) if device[n % 2] else frame[n]
            for n in range(4)
        )
        if right - left < 1 or bottom - top < 1:
            left, top, right, bottom = bounds[0], bounds[1], bounds[2] + 1, bounds[3] + 1
        at = 0
        for _ in range(MOST_RECORDS):
            if at + 8 > len(data):
                break
            kind, size = struct.unpack_from("<II", data, at)
            if size < 8 or at + size > len(data) or kind == 14:
                break
            call = CALLS.get(kind)
            if call:
                record = memoryview(data)[at : at + size]
                try:
                    call(self, record)
                except (struct.error, ValueError, OSError, KeyError, IndexError):
                    pass  # One call that can't be read leaves the others.
            at += size
        return self.sheet.svg((left, top, max(right - left, 1), max(bottom - top, 1)))

    # Points

    def dots(self, record: memoryview, at: int, count: int, wide: bool) -> list[Dot]:
        kind = "i" if wide else "h"
        listed = struct.unpack_from(f"<{count * 2}{kind}", record, at)
        return list(zip(listed[::2], listed[1::2], strict=True))

    def poly(self, record: memoryview, kind: str, wide: bool) -> None:
        (count,) = struct.unpack_from("<I", record, 24)
        dots = self.dots(record, 28, count, wide)
        if kind == "polygon":
            self.draw(self.joined(dots, closed=True))
        elif kind == "polyline":
            self.draw(self.joined(dots), fill=False)
        elif kind == "bezier":
            self.draw(self.curved(dots), fill=False)
        else:
            start = self.from_here()
            text = (
                self.curved(dots, True) if kind == "bezier_to" else self.joined(dots, False, True)
            )
            self.draw(start + text, fill=False)
            self.now = replace(self.now, at=dots[-1])

    def polys(self, record: memoryview, closed: bool, wide: bool) -> None:
        many, _ = struct.unpack_from("<II", record, 24)
        counts = struct.unpack_from(f"<{many}I", record, 32)
        at, parts = 32 + many * 4, []
        for count in counts:
            parts.append(self.joined(self.dots(record, at, count, wide), closed))
            at += count * (8 if wide else 4)
        self.draw("".join(parts), fill=closed)

    def move(self, record: memoryview) -> None:
        dot = struct.unpack_from("<2i", record, 8)
        self.now = replace(self.now, at=dot)
        if self.path is not None:
            self.path.append(self.joined([dot]))

    def line(self, record: memoryview) -> None:
        dot = struct.unpack_from("<2i", record, 8)
        start = self.from_here()
        self.now = replace(self.now, at=dot)
        self.draw(start + self.joined([dot], go_on=True), fill=False)

    def shape(self, record: memoryview, kind: str) -> None:
        left, top, right, bottom, *more = struct.unpack_from(
            f"<{(len(record) - 8) // 4}i", record, 8
        )
        if kind == "box":
            self.draw(self.box(left, top, right, bottom))
        elif kind == "oval":
            self.draw(self.oval(left, top, right, bottom))
        elif kind == "round":
            self.draw(self.round_box(left, top, right, bottom, more[0], more[1]))
        else:
            self.draw(
                self.arc((left, top, right, bottom), tuple(more[:4]), kind), fill=kind != "arc"
            )

    # Paths and clips

    def path_call(self, record: memoryview, kind: str) -> None:
        if kind == "begin":
            self.path = []
        elif kind == "close" and self.path:
            self.path.append("Z")
        elif kind == "end":
            self.kept, self.path = "".join(self.path or ()), None
        elif kind == "abort":
            self.kept, self.path = "", None
        elif kind == "clip":
            self.clip_to(self.kept, 1 if struct.unpack_from("<I", record, 8)[0] == 1 else 5)
            self.kept = ""
        elif kind in ("fill", "stroke", "both"):
            self.draw(self.kept, fill=kind != "stroke", stroke=kind != "fill")
            self.kept = ""

    def clip_box(self, record: memoryview) -> None:
        self.clip_to(self.box(*struct.unpack_from("<4i", record, 8)))

    def region(self, record: memoryview) -> None:
        size, mode = struct.unpack_from("<II", record, 8)
        if not size:
            self.now = replace(self.now, clip="")
            return
        if mode not in (1, 5):
            return
        (count,) = struct.unpack_from("<I", record, 16 + 8)
        boxes = struct.iter_unpack("<4i", record[48 : 48 + count * 16])
        # A region is in the drawing's own units, whatever calls are counted in.
        path = "".join(
            f"M{left} {top}H{right}V{bottom}H{left}Z" for left, top, right, bottom in boxes
        )
        self.clip_to(path or "M0 0Z", mode)

    # State

    def keep(self, record: memoryview) -> None:
        self.saved.append(self.now)

    def back(self, record: memoryview) -> None:
        (count,) = struct.unpack_from("<i", record, 8)
        count = -count if count < 0 else len(self.saved) - count + 1
        for _ in range(max(1, count)):
            if self.saved:
                self.now = self.saved.pop()

    def setting(self, record: memoryview, name: str) -> None:
        (value,) = struct.unpack_from("<I", record, 8)
        said: dict[str, Any] = {
            "ink": tone(value),
            "paper": tone(value),
            "opaque": value == 2,
            "winding": value == 2,
        }
        self.now = replace(self.now, **{name: said.get(name, value)})

    def window(self, record: memoryview, name: str, first: int) -> None:
        a, b = struct.unpack_from("<2i", record, 8)
        old = getattr(self.now, name)
        made: dict[str, Any] = {name: (a, b, *old[2:]) if first == 0 else (*old[:2], a, b)}
        self.now = replace(self.now, **made)

    def world(self, record: memoryview) -> None:
        matrix: Matrix = struct.unpack_from("<6f", record, 8)
        mode = struct.unpack_from("<I", record, 32)[0] if len(record) >= 36 else 4
        now = self.now.world
        made = {1: ONE, 2: times(matrix, now), 3: times(now, matrix)}.get(mode, matrix)
        self.now = replace(self.now, world=made)

    # Pens, brushes and fonts

    def pen(self, record: memoryview) -> None:
        name, style, width, _, value = struct.unpack_from("<IIiiI", record, 8)
        dash, cap, join = lines_of(style)
        self.things[name] = (
            None if style & 15 == 5 else Pen(tone(value), abs(width), dash, cap, join)
        )
        self.things[name] = ("pen", self.things[name])

    def wide_pen(self, record: memoryview) -> None:
        name, _, _, _, _, style, width, brush, value = struct.unpack_from("<9I", record, 8)
        dash, cap, join = lines_of(style)
        # One that isn't geometric is as thin as can be.
        size = width if style & 0x10000 else 0
        made = None if style & 15 == 5 or brush == 1 else Pen(tone(value), size, dash, cap, join)
        self.things[name] = ("pen", made)

    def brush(self, record: memoryview) -> None:
        name, style, value = struct.unpack_from("<3I", record, 8)
        self.things[name] = ("brush", None if style == 1 else tone(value))

    def pattern(self, record: memoryview, two: bool) -> None:
        name, _, off, size, bits, length = struct.unpack_from("<6I", record, 8)
        picture = bitmap(bytes(record[off : off + size]), bytes(record[bits : bits + length]))
        self.things[name] = ("brush", light(picture) if two and picture else mean(picture))

    def font(self, record: memoryview) -> None:
        name, height, _, turn, _, weight = struct.unpack_from("<Iiiiii", record, 8)
        italic, under, struck = record[32], record[33], record[34]
        face = bytes(record[40:104]).decode("utf-16-le", "ignore").split("\0")[0]
        self.things[name] = (
            "font",
            Font(lettered(height), face or "Arial", weight >= 600, bool(italic), bool(under),
                 bool(struck), turn / 10),
        )  # fmt: skip

    def pick(self, record: memoryview) -> None:
        (name,) = struct.unpack_from("<I", record, 8)
        if name & 0x80000000:
            self.now = stock(self.now, name & 0xFF)
        elif name in self.things:
            kind, thing = self.things[name]
            self.now = replace(self.now, **{kind: thing})

    def drop(self, record: memoryview) -> None:
        self.things.pop(struct.unpack_from("<I", record, 8)[0], None)

    # Words and pictures

    def words(self, record: memoryview, wide: bool) -> None:
        x, y, count, off, options = struct.unpack_from("<2i3I", record, 36)
        rect = struct.unpack_from("<4i", record, 56)
        (steps_at,) = struct.unpack_from("<I", record, 72)
        raw = bytes(record[off : off + count * (2 if wide else 1)])
        text = raw.decode("utf-16-le" if wide else "cp1252", "replace")
        steps: list[float] = []
        if steps_at and steps_at + count * 4 <= len(record):
            pairs = 2 if options & 0x2000 else 1
            steps = list(struct.unpack_from(f"<{count * pairs}i", record, steps_at))[::pairs]
        self.said(text, x, y, options, rect, steps)

    def few_words(self, record: memoryview) -> None:
        x, y, count, options, _ = struct.unpack_from("<2i3I", record, 8)
        at, rect = 36, (0, 0, 0, 0)
        if not options & 0x100:
            rect, at = struct.unpack_from("<4i", record, at), at + 16
        small = bool(options & 0x200)
        raw = bytes(record[at : at + count * (1 if small else 2)])
        self.said(
            raw.decode("latin-1" if small else "utf-16-le", "replace"),
            x,
            y,
            options & 0xFF,
            rect,
            [],
        )

    def said(
        self, text: str, x: int, y: int, options: int, rect: tuple[int, ...], steps: list[float]
    ) -> None:
        left, top, right, bottom = rect
        if options & 2 and right > left and bottom > top:
            self.area(self.box(left, top, right, bottom), self.now.paper)
        if options & 0x10:  # Numbers of the font's letters: for most of Windows' fonts so far off.
            text = "".join(
                chr(min(ord(one) + 29, 0x10FFFF)) if ord(one) > 2 else " " for one in text
            )
        kept = self.now.clip
        if options & 4 and right > left and steps and sum(steps) > right - left + 1:
            self.clip_to(self.box(left, top, right, bottom))
        self.write(text, x, y, steps)
        self.now = replace(self.now, clip=kept)

    def stretch(self, record: memoryview) -> None:
        x, y, sx, sy, sw, sh = struct.unpack_from("<6i", record, 24)
        off, size, bits, length, _, rop, w, h = struct.unpack_from("<6I2i", record, 48)
        self.copy(record, (x, y, w, h), (sx, sy, sw, sh), (off, size, bits, length), rop, True)

    def straight(self, record: memoryview) -> None:
        x, y, sx, sy, sw, sh, off, size, bits, length = struct.unpack_from("<6i4I", record, 24)
        self.copy(
            record, (x, y, sw, sh), (sx, sy, sw, sh), (off, size, bits, length), 0xCC0020, True
        )

    def blit(self, record: memoryview, kind: str) -> None:
        x, y, w, h, rop, sx, sy = struct.unpack_from("<4iI2i", record, 24)
        off, size, bits, length = struct.unpack_from("<4I", record, 84)
        sw, sh = struct.unpack_from("<2i", record, 100) if len(record) >= 108 else (w, h)
        if kind != "blit":
            rop = 0xCC0020
        if kind == "blend" and size and length:
            picture = clear(bytes(record[off : off + size]), bytes(record[bits : bits + length]))
            if picture is not None:
                self.show(cropped(picture, (sx, sy, sw, sh), False), (x, y, w, h), rop)
                return
        self.copy(record, (x, y, w, h), (sx, sy, sw, sh), (off, size, bits, length), rop, False)

    def copy(
        self, record: memoryview, to: Any, part: Any, held: Any, rop: int, upwards: bool
    ) -> None:
        off, size, bits, length = held
        picture = None
        if size and length:
            picture = bitmap(bytes(record[off : off + size]), bytes(record[bits : bits + length]))
            if picture is None:
                return
            picture = cropped(picture, part, upwards)
        x, y, w, h = map(float, to)
        self.show(picture, (x, y, w, h), rop)

    def shade(self, record: memoryview) -> None:
        """A gradient, from one corner's colour to the other's."""
        count, many, mode = struct.unpack_from("<3I", record, 24)
        corners = [struct.unpack_from("<2i4H", record, 36 + n * 16) for n in range(count)]
        at = 36 + count * 16
        for n in range(many if mode < 2 else 0):
            one, two = (corners[i] for i in struct.unpack_from("<2I", record, at + n * 8))
            name = f"g{len(self.sheet.defs)}"
            first, last = (
                "#" + "".join(f"{value >> 8:02X}" for value in corner[2:5]) for corner in (one, two)
            )
            way = 'x2="1" y2="0"' if mode == 0 else 'x2="0" y2="1"'
            self.sheet.defs.append(
                f'<linearGradient id="{name}" x1="0" y1="0" {way}><stop stop-color="{first}"/>'
                f'<stop offset="1" stop-color="{last}"/></linearGradient>'
            )
            d = self.box(one[0], one[1], two[0], two[1])
            self.sheet.put(f'<path d="{d}" fill="url(#{name})"/>', self.now.clip)


Call = Callable[[Emf, memoryview], None]
CALLS: dict[int, Call] = {
    2: lambda p, r: p.poly(r, "bezier", True),
    3: lambda p, r: p.poly(r, "polygon", True),
    4: lambda p, r: p.poly(r, "polyline", True),
    5: lambda p, r: p.poly(r, "bezier_to", True),
    6: lambda p, r: p.poly(r, "line_to", True),
    7: lambda p, r: p.polys(r, False, True),
    8: lambda p, r: p.polys(r, True, True),
    9: lambda p, r: p.window(r, "window", 2),
    10: lambda p, r: p.window(r, "window", 0),
    11: lambda p, r: p.window(r, "view", 2),
    12: lambda p, r: p.window(r, "view", 0),
    17: lambda p, r: p.setting(r, "mode"),
    18: lambda p, r: p.setting(r, "opaque"),
    19: lambda p, r: p.setting(r, "winding"),
    20: lambda p, r: p.setting(r, "rop"),
    22: lambda p, r: p.setting(r, "align"),
    24: lambda p, r: p.setting(r, "ink"),
    25: lambda p, r: p.setting(r, "paper"),
    27: Emf.move,
    30: Emf.clip_box,
    33: Emf.keep,
    34: Emf.back,
    35: Emf.world,
    36: Emf.world,
    37: Emf.pick,
    38: Emf.pen,
    39: Emf.brush,
    40: Emf.drop,
    42: lambda p, r: p.shape(r, "oval"),
    43: lambda p, r: p.shape(r, "box"),
    44: lambda p, r: p.shape(r, "round"),
    45: lambda p, r: p.shape(r, "arc"),
    46: lambda p, r: p.shape(r, "chord"),
    47: lambda p, r: p.shape(r, "pie"),
    54: Emf.line,
    59: lambda p, r: p.path_call(r, "begin"),
    60: lambda p, r: p.path_call(r, "end"),
    61: lambda p, r: p.path_call(r, "close"),
    62: lambda p, r: p.path_call(r, "fill"),
    63: lambda p, r: p.path_call(r, "both"),
    64: lambda p, r: p.path_call(r, "stroke"),
    67: lambda p, r: p.path_call(r, "clip"),
    68: lambda p, r: p.path_call(r, "abort"),
    75: Emf.region,
    76: lambda p, r: p.blit(r, "blit"),
    77: lambda p, r: p.blit(r, "blit"),
    80: Emf.straight,
    81: Emf.stretch,
    82: Emf.font,
    83: lambda p, r: p.words(r, False),
    84: lambda p, r: p.words(r, True),
    85: lambda p, r: p.poly(r, "bezier", False),
    86: lambda p, r: p.poly(r, "polygon", False),
    87: lambda p, r: p.poly(r, "polyline", False),
    88: lambda p, r: p.poly(r, "bezier_to", False),
    89: lambda p, r: p.poly(r, "line_to", False),
    90: lambda p, r: p.polys(r, False, False),
    91: lambda p, r: p.polys(r, True, False),
    93: lambda p, r: p.pattern(r, True),
    94: lambda p, r: p.pattern(r, False),
    95: Emf.wide_pen,
    108: Emf.few_words,
    114: lambda p, r: p.blit(r, "blend"),
    116: lambda p, r: p.blit(r, "clear"),
    118: Emf.shade,
}

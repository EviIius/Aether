"""Windows drawings of the older, 16-bit kind (WMF): clip art, equations, icons of attached files.
The same calls as in the newer kind, their numbers mostly the other way round. The player is in
metafile.py."""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from .metafile import (
    LETTERS,
    MOST_RECORDS,
    Dot,
    Font,
    Pen,
    Player,
    bitmap,
    cropped,
    halves,
    lettered,
    light,
    lines_of,
    mean,
    tone,
)

PLACED = b"\xd7\xcd\xc6\x9a"  # In front of a drawing that says how large it is.


def numbers(record: bytes, count: int, at: int = 0) -> tuple[int, ...]:
    return struct.unpack_from(f"<{count}h", record, at)


def dots(record: bytes, count: int, at: int) -> list[Dot]:
    listed = numbers(record, count * 2, at)
    return list(zip(listed[::2], listed[1::2], strict=True))


class Wmf(Player):
    def __init__(self, data: bytes) -> None:
        super().__init__()
        self.data = data
        self.things: dict[int, tuple[str, Any]] = {}
        self.now = replace(self.now, mode=8)
        self.first: tuple[float, float, float, float] | None = None

    def svg(self) -> str:
        data, at = self.data, 0
        box: tuple[float, float, float, float] | None = None
        if data[:4] == PLACED:
            left, top, right, bottom = struct.unpack_from("<4h", data, 6)
            box = min(left, right), min(top, bottom), abs(right - left), abs(bottom - top)
            self.now = replace(self.now, window=box, view=box)
            at = 22
        at += struct.unpack_from("<H", data, at + 2)[0] * 2
        for _ in range(MOST_RECORDS):
            if at + 6 > len(data):
                break
            size, kind = struct.unpack_from("<IH", data, at)
            if size < 3 or kind == 0:
                break
            call = CALLS.get(kind)
            if call:
                try:
                    call(self, data[at + 6 : at + size * 2])
                except (struct.error, ValueError, OSError, KeyError, IndexError):
                    pass  # One call that can't be read leaves the others.
            at += size * 2
        x, y, w, h = self.now.view if self.first or box else (0, 0, 1, 1)
        return self.sheet.svg((min(x, x + w), min(y, y + h), abs(w) or 1, abs(h) or 1))

    # State

    def window(self, record: bytes, size: bool) -> None:
        y, x = numbers(record, 2)
        old = self.now.window
        window = (*old[:2], x, y) if size else (x, y, *old[2:])
        self.now = replace(self.now, window=window)
        if size and not self.first and x and y:
            # The first one says how large the drawing is; later ones are other scales for it.
            self.first = window
            self.now = replace(self.now, view=(window[0], window[1], abs(x), abs(y)))
        elif not size and self.first and not self.sheet.made and old[2:] == self.first[2:]:
            self.now = replace(self.now, view=(x, y, abs(old[2]), abs(old[3])))

    def setting(self, record: bytes, name: str) -> None:
        (value,) = numbers(record, 1)
        made: dict[str, Any] = {name: value == 2 if name in ("opaque", "winding") else value}
        self.now = replace(self.now, **made)

    def colour(self, record: bytes, name: str) -> None:
        made: dict[str, Any] = {name: tone(struct.unpack_from("<I", record)[0])}
        self.now = replace(self.now, **made)

    def move(self, record: bytes) -> None:
        y, x = numbers(record, 2)
        self.now = replace(self.now, at=(x, y))

    def back(self, record: bytes) -> None:
        for _ in range(max(1, -numbers(record, 1)[0])):
            if self.saved:
                self.now = self.saved.pop()

    def clip(self, record: bytes) -> None:
        bottom, right, top, left = numbers(record, 4)
        self.clip_to(self.box(left, top, right, bottom))

    def unclip(self, record: bytes) -> None:
        self.now = replace(self.now, clip="")

    # Shapes

    def line(self, record: bytes) -> None:
        y, x = numbers(record, 2)
        self.draw(self.joined([self.now.at, (x, y)]), fill=False)
        self.now = replace(self.now, at=(x, y))

    def poly(self, record: bytes, closed: bool) -> None:
        listed = dots(record, numbers(record, 1)[0], 2)
        self.draw(self.joined(listed, closed), fill=closed)

    def polys(self, record: bytes) -> None:
        (many,) = struct.unpack_from("<H", record)
        counts = struct.unpack_from(f"<{many}H", record, 2)
        at, parts = 2 + many * 2, []
        for count in counts:
            parts.append(self.joined(dots(record, count, at), closed=True))
            at += count * 4
        self.draw("".join(parts))

    def shape(self, record: bytes, kind: str) -> None:
        more = {"box": 0, "oval": 0, "round": 2}.get(kind, 4)
        *said, bottom, right, top, left = numbers(record, more + 4)
        if kind == "box":
            self.draw(self.box(left, top, right, bottom))
        elif kind == "oval":
            self.draw(self.oval(left, top, right, bottom))
        elif kind == "round":
            self.draw(self.round_box(left, top, right, bottom, said[1], said[0]))
        else:
            y2, x2, y1, x1 = said
            ends = (float(x1), float(y1), float(x2), float(y2))
            path = self.arc((left, top, right, bottom), ends, kind)
            self.draw(path, fill=kind != "arc")

    # Pens, brushes and fonts take the first place that's free.

    def keep(self, kind: str, thing: Any) -> None:
        name = 0
        while name in self.things:
            name += 1
        self.things[name] = (kind, thing)

    def pen(self, record: bytes) -> None:
        style, width, _, value = struct.unpack_from("<HhhI", record)
        dash, cap, join = lines_of(style)
        none = style & 15 == 5
        self.keep("pen", None if none else Pen(tone(value), abs(width), dash, cap, join))

    def brush(self, record: bytes) -> None:
        style, value = struct.unpack_from("<HI", record)
        self.keep("brush", None if style == 1 else tone(value))

    def pattern(self, record: bytes) -> None:
        (style,) = struct.unpack_from("<H", record)
        picture = bitmap(*halves(record[4:]))
        (depth,) = struct.unpack_from("<H", record, 18)
        two = picture if style == 3 and depth == 1 else None
        self.keep("brush", light(two) if two else mean(picture))

    def font(self, record: bytes) -> None:
        height, _, turn, _, weight = numbers(record, 5)
        letters = LETTERS.get(record[13], "cp1252")
        face = record[18:].split(b"\0")[0].decode(letters, "ignore")
        look = weight >= 600, bool(record[10]), bool(record[11]), bool(record[12])
        self.keep("font", Font(lettered(height), face or "Arial", *look, turn / 10, letters))

    def pick(self, record: bytes) -> None:
        kind, thing = self.things.get(struct.unpack_from("<H", record)[0], ("", None))
        if kind:
            made: dict[str, Any] = {kind: thing}
            self.now = replace(self.now, **made)

    def drop(self, record: bytes) -> None:
        self.things.pop(struct.unpack_from("<H", record)[0], None)

    # Words and pictures

    def text(self, record: bytes) -> None:
        (count,) = numbers(record, 1)
        y, x = numbers(record, 2, 2 + count + count % 2)
        self.words(record[2 : 2 + count], x, y, [])

    def long_text(self, record: bytes) -> None:
        y, x, count, options = struct.unpack_from("<3hH", record)
        at = 8
        if options & 6:
            left, top, right, bottom = numbers(record, 4, at)
            at += 8
            if options & 2 and right > left and bottom > top:
                self.area(self.box(left, top, right, bottom), self.now.paper)
        raw = record[at : at + count]
        at += count + count % 2
        known = at + count * 2 <= len(record)
        self.words(raw, x, y, list(numbers(record, count, at)) if known else [])

    def words(self, raw: bytes, x: float, y: float, steps: list[float]) -> None:
        letters = self.now.font.letters
        text = raw.decode(letters, "replace")
        if steps and len(text) < len(raw):  # Two bytes to a letter, and a step for each of them.
            merged, at = [], 0
            for letter in text:
                size = len(letter.encode(letters, "replace"))
                merged.append(sum(steps[at : at + size]))
                at += size
            steps = merged
        self.write(text, x, y, steps)

    def picture(self, record: bytes, kind: str) -> None:
        (rop,) = struct.unpack_from("<I", record)
        if kind == "none" or len(record) < 60:  # Without one: the last numbers say where.
            h, w, y, x = numbers(record, 4, len(record) - 8)
            self.show(None, (x, y, w, h), rop)
            return
        at = 6 if kind == "stored" else 4
        if kind == "blit":
            sy, sx, h, w, y, x = numbers(record, 6, at)
            sh, sw, at = h, w, at + 12
        else:
            sh, sw, sy, sx, h, w, y, x = numbers(record, 8, at)
            at += 16
        picture = bitmap(*halves(record[at:]))
        if picture:
            # Only a stored one counts its rows from the bottom; the others were on a screen.
            part = cropped(picture, (sx, sy, sw, sh), kind == "stored")
            self.show(part, (x, y, w, h), rop)


CALLS: dict[int, Callable[[Wmf, bytes], None]] = {
    0x001E: lambda p, r: p.saved.append(p.now),
    0x00F7: lambda p, r: p.keep("", None),  # A palette: only its place counts.
    0x0102: lambda p, r: p.setting(r, "opaque"),
    0x0104: lambda p, r: p.setting(r, "rop"),
    0x0106: lambda p, r: p.setting(r, "winding"),
    0x0127: Wmf.back,
    0x012C: Wmf.unclip,
    0x012D: Wmf.pick,
    0x012E: lambda p, r: p.setting(r, "align"),
    0x0142: Wmf.pattern,
    0x01F0: Wmf.drop,
    0x01F9: lambda p, r: p.keep("brush", "#808080"),
    0x0201: lambda p, r: p.colour(r, "paper"),
    0x0209: lambda p, r: p.colour(r, "ink"),
    0x020B: lambda p, r: p.window(r, False),
    0x020C: lambda p, r: p.window(r, True),
    0x0213: Wmf.line,
    0x0214: Wmf.move,
    0x02FA: Wmf.pen,
    0x02FB: Wmf.font,
    0x02FC: Wmf.brush,
    0x02FD: lambda p, r: p.keep("", None),
    0x0324: lambda p, r: p.poly(r, True),
    0x0325: lambda p, r: p.poly(r, False),
    0x0416: Wmf.clip,
    0x0418: lambda p, r: p.shape(r, "oval"),
    0x041B: lambda p, r: p.shape(r, "box"),
    0x0521: Wmf.text,
    0x0538: Wmf.polys,
    0x061C: lambda p, r: p.shape(r, "round"),
    0x061D: lambda p, r: p.picture(r, "none"),
    0x06FE: lambda p, r: p.keep("", None),
    0x06FF: lambda p, r: p.keep("", None),  # A region.
    0x0817: lambda p, r: p.shape(r, "arc"),
    0x081A: lambda p, r: p.shape(r, "pie"),
    0x0830: lambda p, r: p.shape(r, "chord"),
    0x0940: lambda p, r: p.picture(r, "blit"),
    0x0A32: Wmf.long_text,
    0x0B41: lambda p, r: p.picture(r, "stretched"),
    0x0F43: lambda p, r: p.picture(r, "stored"),
}

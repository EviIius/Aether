"""Where a printed form wants something written (SPEC §F10).

A form without fields, scanned or printed, is a picture with words on it. Where its lines and
boxes (picture.py) leave room there's something to write: a line with nothing on it, an empty
box, the room under or beside a box's label, a cell of a table to be filled, a row of boxes
for one letter each, a square or a circle to tick. captions.py then says what belongs there.

The picture comes in shades of gray at PER_POINT pixels to a point, the words with their
places in points from the top left. Runs only in the worker process.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace

import numpy as np

from . import picture
from .picture import DARK, LIGHT, Gray, Ink, Mask, Rect, Shade, Stroke, inside, shrunk

PER_POINT = 2.0  # Pixels, as documents/ocr.py draws pages.
# All below in points.
LINE = 17.0  # The shortest line there's room to write on.
THICK = 2.6  # A thicker stroke is a bar.
ROOM = 13.0  # What writing takes above a line.
TICK = (5.0, 17.0)  # The sides of a square or circle to tick.
NEAR = 2.0  # Lines this close meet.
TILT = 0.0015  # A page further off level than this is straightened first.
FOOTER = re.compile(r"\bpage\s+\d+|\d+\s*/\s*\d+\s*$|\brev(ised|\.)|\bform\s+\w*\d", re.IGNORECASE)
PAIR = re.compile(r"[\[(][\s_]*[\])]")
ASKS = (":", "?", "#")


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    bold: bool = False

    @property
    def middle(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def center(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Blank:
    kind: str  # "text" or "checkbox"
    box: Rect
    lines: int = 1
    letters: int = 0  # Boxes for one letter each: how many.
    cell: Rect | None = None  # The box or table cell it's in.
    more: bool = False  # It goes on from the blank before it.


@dataclass
class Layout:
    """What a page holds, in points."""

    blanks: list[Blank]
    cells: dict[Rect, int]  # Every box, and the table it belongs to.
    words: list[Word]
    tilt: float = 0.0  # The slope of what should be level.


@dataclass
class Cell:
    """A box with what's in it, in pixels."""

    box: Rect
    words: list[Word] = field(default_factory=list)
    signs: list[Word] = field(default_factory=list)  # "+", "=", "%": it's still to be filled.
    ticks: list[Rect] = field(default_factory=list)
    room: Rect = (0, 0, 0, 0)  # Without a sign at its left or right end.
    empty: bool = False
    tint: float = 1.0  # 1 is the page's own paper.
    table: int = 0

    @property
    def open(self) -> bool:
        return self.empty or bool(self.ticks)


def rows_of(words: list[Word]) -> list[list[Word]]:
    """Words back into printed lines, from the top, each from the left."""
    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.middle, w.x0)):
        tall = word.y1 - word.y0
        row = next(
            (
                r
                for r in reversed(rows[-3:])
                if abs(r[0].middle - word.middle) <= 0.45 * min(r[0].y1 - r[0].y0, tall)
            ),
            None,
        )
        if row is None:
            rows.append([word])
        else:
            row.append(word)
    return [sorted(row, key=lambda w: w.x0) for row in rows]


def ticks(mask: Mask, dark: Ink, words: list[Word], p: float, exact: bool) -> list[Rect]:
    """Everything to tick, in pixels: squares, circles, and brackets with nothing in them.
    Words read from a picture may take a circle for a lone O; exact ones don't."""
    low, high = TICK[0] * p, TICK[1] * p

    def letter(box: Rect) -> bool:
        """The O of a word, or its D."""
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return any(
            inside((w.x0, w.y0, w.x1, w.y1), x, y, 1)
            and sum(c.isalnum() for c in w.text) > (0 if exact else 1)
            and w.x1 - w.x0 < 0.95 * (w.y1 - w.y0) * len(w.text)
            for w in words
        )

    found = [
        box
        for box in picture.squares(mask, dark, low, high)
        # Reading a picture may take a square into the word after it.
        if not letter(box) or (not exact and picture.sharp(mask, box))
    ]
    for box in picture.rings(mask, dark, low * 1.2, high):
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if letter(box) or any(inside(other, x, y) for other in found):
            continue
        size = box[2] - box[0]
        before = (box[0] - 0.2 * size, box[1], box[0] - 1, box[3])
        after = (box[2] + 1, box[1], box[2] + 1.2 * p, box[3])
        if dark.count(before) <= 1 and dark.count(after) <= 1:
            found.append(box)
    # "[ ]" and "( )" typed as text.
    for row in rows_of(words):
        for n, word in enumerate(row):
            match = PAIR.search(word.text)
            if match:
                each = (word.x1 - word.x0) / max(1, len(word.text))
                a, b = word.x0 + match.start() * each, word.x0 + match.end() * each
            elif word.text in ("[", "(") and n + 1 < len(row) and row[n + 1].text[:1] in ("]", ")"):
                end = row[n + 1]
                a, b = word.x0, end.x0 + (end.x1 - end.x0) / max(1, len(end.text))
            else:
                continue
            if 5 * p <= b - a <= 30 * p:
                size, x = min(word.y1 - word.y0, b - a) / 2, (a + b) / 2
                found.append((x - size, word.middle - size, x + size, word.middle + size))
    return found


# ------------------------------------------------------------------ boxes


def filled(
    boxes: list[Rect], marks: list[Rect], words: list[Word], dark: Ink, tints: Shade, p: float
) -> list[Cell]:
    """Boxes with what's in them and how they hang together."""
    found = []
    for box in boxes:
        within = [w for w in words if inside(box, w.center, w.middle)]
        cell = Cell(box, room=shrunk(box, p))
        if any(c.isalnum() for w in within for c in w.text):
            cell.words = within
        else:
            cell.signs = within
        cell.ticks = [t for t in marks if inside(box, (t[0] + t[2]) / 2, (t[1] + t[3]) / 2)]
        x0, y0, x1, y1 = cell.room
        for sign in cell.signs:
            if sign.center < (box[0] + box[2]) / 2:
                x0 = max(x0, sign.x1 + p)
            else:
                x1 = min(x1, sign.x0 - p)
        cell.room = (x0, y0, x1, y1)
        cell.empty = (
            not cell.words and not cell.ticks and dark.share(shrunk(cell.room, p / 2)) < 0.004
        )
        a, b, c, d = (round(v / 4) for v in shrunk(box, 2 * p))
        middle = tints[b : max(b + 1, d), a : max(a + 1, c)]
        cell.tint = float(np.median(middle)) if middle.size else 1.0
        found.append(cell)
    # Boxes that share sides are a table.
    groups: list[list[Cell]] = []
    for cell in sorted(found, key=lambda c: (c.box[1], c.box[0])):
        near = shrunk(cell.box, -NEAR * p)
        touching = [
            g
            for g in groups
            if any(
                near[0] <= o.box[2]
                and near[2] >= o.box[0]
                and near[1] <= o.box[3]
                and near[3] >= o.box[1]
                for o in g
            )
        ]
        groups = [g for g in groups if not any(g is t for t in touching)]
        groups.append([cell, *(o for g in touching for o in g)])
    for n, group in enumerate(groups):
        for cell in group:
            cell.table = n
    return found


def facts(table: list[Cell], p: float) -> bool:
    """Whether a table tells rather than asks: most of its cells are full, and where some
    are empty, others in the same column aren't."""
    columns: dict[int, list[Cell]] = defaultdict(list)
    for cell in table:
        columns[round(cell.box[0] / (3 * p))].append(cell)
    rows = len({round(c.box[1] / (3 * p)) for c in table})
    if len(table) < 6 or len(columns) * rows > 1.35 * len(table):
        return False  # Boxes of all sizes: a form, not a table.
    if sum(c.open for c in table) < 0.2 * len(table):
        return True
    asked = mixed = 0
    for column in columns.values():
        column.sort(key=lambda c: c.box[1])
        first = next((n for n, c in enumerate(column) if c.empty and n), None)
        if first is None:
            continue
        asked += 1
        # Two rows of heads at most, and a total under the blanks isn't a fact among them.
        before = sum(bool(c.words) for c in column[:first])
        after = sum(bool(c.words) and not c.ticks for c in column[first + 1 : -1])
        mixed += max(0, before - 2) + after >= 1
    return asked > 0 and mixed * 2 >= asked


def lines_in(room: float, p: float) -> int:
    return max(1, int(room / p // 15)) if room > 34 * p else 1


def boxed(cells: list[Cell], used: set[Rect], dark: Ink, p: float) -> list[Blank]:
    """Boxes to write in: empty ones, and the free part of those with a label."""
    found: list[Blank] = []
    tables: dict[int, list[Cell]] = defaultdict(list)
    by_row: dict[tuple[int, int], list[Cell]] = defaultdict(list)
    for cell in cells:
        tables[cell.table].append(cell)
        by_row[round(cell.box[1] / (3 * p)), round(cell.box[3] / (3 * p))].append(cell)
    telling = {n for n, table in tables.items() if facts(table, p)}
    # Where some boxes are white and others shaded, the shaded ones hold the headings.
    shaded = {
        n
        for n, table in tables.items()
        if min(c.tint for c in table) < 0.975 and max(c.tint for c in table) > 0.985
    }

    def next_to(cell: Cell, below: bool) -> Cell | None:
        x0, y0, x1, y1 = cell.box
        for other in tables[cell.table]:
            a0, b0, a1, b1 = other.box
            if below and max(abs(b0 - y1), abs(a0 - x0), abs(a1 - x1)) <= NEAR * p:
                return other
            if not below and max(abs(a0 - x1), abs(b0 - y0), abs(b1 - y1)) <= NEAR * p:
                return other
        return None

    # A column whose cells name the boxes after them has nothing to fill itself.
    naming: dict[tuple[int, int, int], list[bool]] = defaultdict(list)

    def column(cell: Cell) -> tuple[int, int, int]:
        return cell.table, round(cell.box[0] / (3 * p)), round(cell.box[2] / (3 * p))

    for cell in cells:
        if cell.words and not cell.ticks:
            after = next_to(cell, False)
            naming[column(cell)].append(after is not None and after.open)

    for row in by_row.values():
        named = [c for c in row if c.words]
        under = {id(c): next_to(c, True) for c in row}
        heads = [c for c in row if (o := under[id(c)]) and o.open]
        # The row that names the columns of a table to fill, its empty corner included.
        names = len(named) >= 2 and len(named) >= len(row) - 1 and len(heads) * 2 >= len(row)
        full = any(
            len(rows_of(c.words)) > 1 and c.box[3] - max(w.y1 for w in c.words) < 7 * p
            for c in named
        )
        for cell in row:
            x0, y0, x1, y1 = cell.box
            wide, tall, tells = x1 - x0, y1 - y0, cell.table in telling
            if cell.box in used or wide < 16 * p or tall < 9.5 * p or names:
                continue
            if (
                cell.table in shaded
                and cell.tint < 0.975
                and (cell.words or any(o.words and o.tint < 0.975 for o in row))
            ):
                continue
            if cell.empty:
                if (
                    not tells
                    and (tall < 260 * p or wide < 420 * p)
                    and cell.room[2] - cell.room[0] >= 12 * p
                ):
                    found.append(Blank("text", cell.room, lines_in(tall, p), cell=cell.box))
                continue
            label = rows_of(cell.words)
            if len(label) > 5 or not (label or cell.ticks) or (tells and full):
                continue
            whole = naming.get(column(cell), [])
            if not cell.ticks and sum(whole) * 2 > len(whole):
                continue
            parts = [(w.y0, w.y1) for w in cell.words] + [(t[1], t[3]) for t in cell.ticks]
            low, high = max(b for _, b in parts), min(a for a, _ in parts)
            below = under[id(cell)]
            head = below is not None and below.open
            if y1 - low >= high - y0:  # Under the label, or over one that stands below.
                room, zone = y1 - low, (x0 + p, low + 0.5 * p, x1 - p, y1 - p)
            else:
                room, zone = high - y0, (x0 + p, y0 + p, x1 - p, high - 0.5 * p)
            if room >= 9.5 * p and dark.share(zone) < 0.004:
                # A label keeps to one side of its box; a title stands in the middle.
                title = not cell.ticks and min(y1 - low, high - y0) > max(0.4 * room, 4 * p)
                if not (
                    (head and room < 24 * p)
                    or room < 0.28 * tall
                    or title
                    or (room > 260 * p and wide > 420 * p)
                ):
                    found.append(Blank("text", zone, lines_in(room, p), cell=cell.box))
                continue
            # Beside it, unless it's the head of a column.
            ends = max([w.x1 for w in cell.words] + [t[2] for t in cell.ticks])
            zone = (ends + 3 * p, y0 + p, x1 - p, y1 - p)
            if (
                len(label) == 1
                and not head
                and not cell.ticks
                and x1 - ends >= max(30 * p, 0.3 * wide)
                and dark.share(zone) < 0.004
                and (not tells or cell.words[-1].text.endswith(ASKS))
            ):
                found.append(Blank("text", zone, cell=cell.box))
    return found


def combs(
    boxes: list[Rect], marks: list[Rect], dark: Ink, p: float
) -> tuple[list[Blank], set[Rect]]:
    """One letter a box: narrow boxes of one size, side by side."""
    small = sorted(
        {
            b
            for b in boxes
            if TICK[0] * p <= b[2] - b[0] <= 26 * p
            and 9 * p <= b[3] - b[1] <= 34 * p
            and dark.share(shrunk(b, 1.5 * p)) < 0.02
        },
        key=lambda b: (round(b[1] / (3 * p)), b[0]),
    )
    found: list[Blank] = []
    used: set[Rect] = set()
    for box in small:
        if box in used:
            continue
        row, wide = [box], box[2] - box[0]
        for other in small:
            if (
                other not in used
                and abs(other[0] - row[-1][2]) <= 1.5 * p
                and abs(other[1] - box[1]) <= 1.5 * p
                and abs(other[3] - box[3]) <= 1.5 * p
                and abs((other[2] - other[0]) - wide) <= max(1.5 * p, 0.15 * wide)
            ):
                row.append(other)
        if len(row) >= 2:
            used.update(row)
            found.append(Blank("text", (row[0][0], box[1], row[-1][2], box[3]), letters=len(row)))
    # The same drawn as squares that don't touch.
    row = []
    for square in sorted(marks, key=lambda b: (round(b[1] / (4 * p)), b[0])):
        last = row[-1] if row else None
        if (
            last
            and 0 <= square[0] - last[2] <= 6 * p
            and abs(square[1] - last[1]) <= 1.5 * p
            and dark.count((last[2] + 1.5, last[1], square[0] - 1.5, last[3])) == 0
        ):
            row.append(square)
        else:
            row = [square]
        if len(row) >= 3:
            used.update(row)
            whole = Blank("text", (row[0][0], row[0][1], square[2], row[0][3]), letters=len(row))
            if len(row) > 3:
                found.pop()
            found.append(whole)
    return found, used


def toothed(line: Stroke, upright: list[Stroke], p: float) -> list[tuple[float, float, int]]:
    """A line with short strokes standing on it, one letter between each two: its groups as
    (from, to, letters). A taller stroke parts one group from the next."""
    stand = sorted(
        (v.at, line.at - v.start)
        for v in upright
        if line.start - NEAR * p <= v.at <= line.end + NEAR * p
        and abs(v.end - line.at) <= NEAR * p
        and line.at - v.start <= 34 * p
    )
    places = [line.start, *(x for x, _ in stand), line.end]
    places = [x for n, x in enumerate(places) if n == 0 or x - places[n - 1] > 3 * p]
    if len(places) < 4:
        return []
    steps = np.diff(places)
    pitch = float(np.median(steps))
    if not 8 * p <= pitch <= 26 * p or np.mean(np.abs(steps - pitch) < 0.18 * pitch) < 0.8:
        return []
    short = min(tall for _, tall in stand)
    parts = [x for x, tall in stand if tall > 1.4 * short and line.start + p < x < line.end - p]
    edges = [line.start, *parts, line.end]
    groups = [(a, b, round((b - a) / pitch)) for a, b in zip(edges, edges[1:], strict=False)]
    return [group for group in groups if group[2] >= 1]


# ------------------------------------------------------------------ lines


def leads(line: Stroke, words: list[Word], p: float) -> bool:
    """Whether dots only lead the eye, from a heading to its page or a text to its amount."""
    after = [
        w
        for w in words
        if -p <= w.x0 - line.end <= 60 * p and line.at - 10 * p < w.middle < line.at + 2 * p
    ]
    return bool(after) and not min(after, key=lambda w: w.x0).text.strip("().,").isalpha()


class Ruled:
    """Lines to write on: with room above them, and not the edge of a box, a rule that only
    parts one section from the next, or the line under a heading."""

    def __init__(
        self,
        level: list[Stroke],
        upright: list[Stroke],
        boxes: list[Rect],
        marks: list[Rect],
        words: list[Word],
        dark: Ink,
        p: float,
    ) -> None:
        self.level = sorted(level, key=lambda s: (s.at, s.start))
        self.upright, self.boxes, self.marks = upright, boxes, marks
        self.words, self.dark, self.p = words, dark, p
        left = min([w.x0 for w in words], default=0.0)
        right = max([w.x1 for w in words], default=float(dark.width))
        self.measure = max(right - left, 0.5 * dark.width)  # As wide as the text is.
        heights = [w.y1 - w.y0 for w in words]
        self.normal = float(np.median(heights)) if heights else 10 * p

    def on(self, line: Stroke, start: float, end: float) -> list[Word]:
        """The words standing on a line's height, between two places."""
        p = self.p
        return sorted(
            (
                w
                for w in self.words
                if line.at - 1.25 * ROOM * p < w.middle < line.at + 1.5 * p
                and w.x1 > start
                and w.x0 < end
            ),
            key=lambda w: w.x0,
        )

    def under(self, line: Stroke, reach: float = 13) -> list[Word]:
        p = self.p
        return [
            w
            for w in self.words
            if line.at < w.middle < line.at + reach * p and w.y0 > line.at - 1.5 * p
        ]

    def other(self, line: Stroke) -> bool:
        """Whether a line has another purpose."""
        p = self.p
        along = sum(
            max(0.0, min(line.end, box[2]) - max(line.start, box[0]))
            for box in self.boxes
            if abs(box[1] - line.at) <= NEAR * p or abs(box[3] - line.at) <= NEAR * p
        )
        if along > 0.3 * line.length:
            return True
        # The line under a row of choices is the row's, not a place to write.
        if any(line.start < t[0] < line.end and 0 < line.at - t[3] < 9 * p for t in self.marks):
            return True
        # The line over a page's footer.
        below = " ".join(w.text for w in self.under(line))
        if line.length > 0.6 * self.measure and FOOTER.search(below):
            return True
        # Through words, it strikes them or it's their letters' own strokes.
        through = [
            (max(w.x0, line.start), min(w.x1, line.end))
            for w in self.words
            if w.y0 - p < line.at < w.y1 - 0.1 * (w.y1 - w.y0)
        ]
        return sum(max(0.0, b - a) for a, b in through) > 0.6 * line.length

    def gaps(self, line: Stroke) -> list[tuple[float, float]]:
        """The parts of a line with nothing over them."""
        p = self.p
        strip = (line.start, line.at - ROOM * p, line.end, line.at - 2.4 * p)
        free = self.dark.gaps(strip, LINE * p)
        on = [w for w in self.on(line, line.start + p, line.end - p) if w.middle < line.at - p]
        if on:
            # Words on the line itself: it's still a place to write if they ask for it.
            free = [
                (a, b)
                for a, b in free
                if any(
                    w.text.rstrip("_").endswith((*ASKS, "$")) and -p <= a - w.x1 <= 14 * p
                    for w in on
                )
                or (
                    a - line.start > p
                    and line.end - b <= 2 * p
                    and b - a >= 0.45 * line.length
                    and line.length <= 0.7 * self.measure
                )
                or (a - line.start <= p and b - a >= 0.6 * line.length)
            ]
        return [(a if a - line.start <= 1 else a + 2 * p, b) for a, b in free]

    def rule(self, line: Stroke, a: float, b: float) -> bool:
        """Alone and as wide as the page: a rule, unless what's around it says what for."""
        p = self.p
        if line.length <= 0.8 * self.measure:
            return False
        if any(-p <= a - w.x1 <= 16 * p for w in self.on(line, 0, a + p)):
            return False
        below = self.under(line)
        if below:
            row = rows_of(below)[0]
            says = sum(w.x1 - w.x0 for w in row) < 0.45 * line.length
            if says and max(w.y1 - w.y0 for w in below) <= 0.95 * self.normal:
                return False
        return not any(
            line.at - 34 * p < w.middle < line.at - ROOM * p
            and w.text.endswith((":", "?"))
            # Unless its place to write is on its own row.
            and not any(
                o is not line and abs(o.at - w.y1) <= 7 * p and o.end > w.x1 for o in self.level
            )
            for w in self.words
        )

    def block(self, n: int, free: list[tuple[Stroke, float, float]], used: set[int]) -> list[int]:
        """Lines under each other, only the first with a label, are one place to write more."""
        p = self.p
        line, a, b = free[n]
        found, last = [n], line
        if b - a < 90 * p or any(w.x0 - b <= 14 * p for w in self.on(line, b, b + 14 * p)):
            return found
        for m in range(n + 1, len(free)):
            other, c, d = free[m]
            step = other.at - last.at
            if step > 42 * p:
                break
            if m in used or step < 13 * p or abs(d - b) > 45 * p:
                continue
            if abs(c - a) > 6 * p:
                continue
            between = (max(a, c), last.at + 1.6 * p, min(b, d), other.at - 1.6 * p)
            if not self.on(other, c - 260 * p, c + p) and self.dark.share(between) < 0.002:
                found.append(m)
                last = other
        return found

    def parted(self, box: Rect, line: Stroke) -> list[Rect]:
        """One line with a few names under it, far apart, is a place for each of them."""
        p = self.p
        under = sorted(
            (w for w in self.under(line, 11) if box[0] - p < w.x0 < box[2]), key=lambda w: w.x0
        )
        starts: list[float] = []
        end = -math.inf
        for word in under:
            if word.x0 - end > 26 * p:
                starts.append(word.x0)
            end = max(end, word.x1)
        if not 2 <= len(starts) <= 6 or starts[0] - box[0] > 90 * p:
            return [box]
        edges = [box[0], *(x - 6 * p for x in starts[1:]), box[2]]
        if min(np.diff(edges)) < 40 * p:
            return [box]
        return [
            (a, box[1], b - (0 if b == box[2] else 4 * p), box[3])
            for a, b in zip(edges, edges[1:], strict=False)
        ]

    def found(self) -> list[Blank]:
        p = self.p
        blanks: list[Blank] = []
        free: list[tuple[Stroke, float, float]] = []
        for line in self.level:
            if self.other(line):
                continue
            teeth = toothed(line, self.upright, p)
            for a, b, letters in teeth:
                over = (a + 2 * p, line.at - 16 * p, b - 2 * p, line.at - 10 * p)
                if self.dark.share(over) < 0.02:
                    box = (a, line.at - 18 * p, b, line.at)
                    blanks.append(Blank("text", box, letters=letters if letters > 1 else 0))
            if not teeth:
                free.extend((line, a, b) for a, b in self.gaps(line))
        used: set[int] = set()
        for n, (line, a, b) in enumerate(free):
            if n in used:
                continue
            block = self.block(n, free, used)
            more = self.goes_on(n, free)
            if len(block) == 1 and not more and self.rule(line, a, b):
                continue
            used.update(block)
            last = free[block[-1]][0]
            step = (last.at - line.at) / (len(block) - 1) if len(block) > 1 else ROOM * p
            top = line.at - min(step, 24 * p)
            above = [w.y1 for w in self.words if top < w.middle < line.at - ROOM * p]
            above = [y for y in above if y < line.at - 9 * p]
            top = max([top, *above]) if len(block) > 1 else top
            box = (min(free[m][1] for m in block), top, b, last.at - 0.3 * p)
            pieces = [box] if len(block) > 1 or more else self.parted(box, line)
            blanks.extend(Blank("text", piece, len(block), more=more) for piece in pieces)
        return blanks

    def goes_on(self, n: int, free: list[tuple[Stroke, float, float]]) -> bool:
        """Whether a line is the rest of the one above it, which starts after its label."""
        p = self.p
        line, a, b = free[n]
        if b - a < 90 * p or self.on(line, a - 260 * p, a + p) or self.under(line, 11):
            return False
        for other, c, d in free[:n]:
            step = line.at - other.at
            if 13 * p <= step <= 42 * p and abs(d - b) <= 45 * p and c - a > 6 * p:
                label = [w.x0 for w in self.on(other, a - 12 * p, c + p)]
                between = (c, other.at + 1.6 * p, min(b, d), line.at - 1.6 * p)
                if label and abs(min(label) - a) <= 10 * p and self.dark.share(between) < 0.002:
                    return True
        return False


# ------------------------------------------------------------------ all of it


def area(box: Rect) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def overlap(a: Rect, b: Rect) -> bool:
    """Whether two boxes are about the same place."""
    wide = min(a[2], b[2]) - max(a[0], b[0])
    tall = min(a[3], b[3]) - max(a[1], b[1])
    return wide > 0.35 * min(a[2] - a[0], b[2] - b[0]) and tall > 0.35 * min(
        a[3] - a[1], b[3] - b[1]
    )


def ordered(blanks: list[Blank]) -> list[Blank]:
    """As someone fills them in: line by line. Of two in one place, the smaller stays."""
    kept: list[Blank] = []
    for one in sorted(blanks, key=lambda b: (b.kind != "checkbox", area(b.box))):
        if not any(overlap(one.box, other.box) for other in kept):
            kept.append(one)
    kept.sort(key=lambda b: (b.box[3], b.box[0]))
    rows: list[list[Blank]] = []
    for one in kept:
        if rows and abs(one.box[3] - rows[-1][0].box[3]) < 7:
            rows[-1].append(one)
        else:
            rows.append([one])
    return [one for row in rows for one in sorted(row, key=lambda b: b.box[0])]


def turned(box: Rect, slope: float, middle: tuple[float, float]) -> Rect:
    """A box moved as its centre moves when the page is turned by a small slope."""
    angle = math.atan(slope)
    x, y = (box[0] + box[2]) / 2 - middle[0], (box[1] + box[3]) / 2 - middle[1]
    dx = x * math.cos(angle) + y * math.sin(angle) - x
    dy = -x * math.sin(angle) + y * math.cos(angle) - y
    return box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy


def seen(
    words: list[Word], ink: Mask, level: list[Stroke], upright: list[Stroke], p: float
) -> list[Word]:
    """The words that are there: reading a picture may take the crossing of lines for some."""
    letters = ink.copy()
    near = round(1.5 * p)
    for one in level:
        if one.length < 80 * p:
            continue  # It may be the letters' own.
        at = round(one.at)
        letters[max(0, at - near) : at + near + 1, round(one.start) : round(one.end)] = False
    for one in upright:
        if one.length >= 1.5 * ROOM * p:
            at = round(one.at)
            letters[round(one.start) : round(one.end), max(0, at - near) : at + near + 1] = False
    left = Ink(letters)
    return [w for w in words if left.share((w.x0, w.y0, w.x1, w.y1)) >= 0.04]


def look(gray: Gray, words: list[Word], exact: bool = True, per_point: float = PER_POINT) -> Layout:
    """A page's blanks and boxes, from its picture and the words on it (`exact` when they
    come from the file, not from reading the picture)."""
    p = per_point
    height, width = gray.shape
    printed = [
        Word(w.text, w.x0 * p, w.y0 * p, w.x1 * p, w.y1 * p, w.bold)
        for w in words
        if w.text.strip("_. \u2026-\u2013\u2014")  # Drawn with letters, a line is still a line.
    ]
    shade = picture.shades(gray)
    # In a scan a thin line blurs, and may break up.
    thick, gap = (THICK * p, 6) if exact else (1.4 * THICK * p, 7 * p)
    level = picture.drawn(shade, LINE * p, thick, gap)
    tilt = picture.tilt_of(level, p)
    if abs(tilt) > TILT:
        from PIL import Image  # noqa: PLC0415 - only for a page that's off level

        degrees = math.degrees(math.atan(tilt))
        image = Image.fromarray(gray)
        gray = np.asarray(image.rotate(degrees, Image.Resampling.BILINEAR, fillcolor=255))
        shade = picture.shades(gray)
        level = picture.drawn(shade, LINE * p, thick, gap)
        middle = (width / 2, height / 2)
        moved = [turned((w.x0, w.y0, w.x1, w.y1), tilt, middle) for w in printed]
        printed = [Word(w.text, *box) for w, box in zip(printed, moved, strict=True)]
    else:
        tilt = 0.0
    mask, ink = shade < LIGHT, shade < DARK
    # Dots between the parts of one number don't part it, and a line of dots is a line.
    for dots in picture.dotted(mask.T, 7.5 * p, round(2.6 * p), 1.8 * p):
        at = round(dots.at)
        ink[round(dots.start) : round(dots.end), max(0, at - 2) : at + 5] = False
    level += [
        dots
        for dots in picture.dotted(mask, 1.6 * LINE * p, round(2.6 * p), 1.8 * p)
        if not leads(dots, printed, p)
        # The rough edge of a line in a scan.
        and not any(
            abs(s.at - dots.at) <= 3 * p and s.start < dots.end and s.end > dots.start
            for s in level
        )
    ]
    dark, light = Ink(ink), Ink(mask)
    standing = picture.drawn(shade.T, 6.5 * p, thick)
    if not exact:
        printed = seen(printed, ink, level, standing, p)
    marks = ticks(mask, dark, printed, p, exact)
    # A square's own sides aren't those of a cell.
    upright = [
        s
        for s in standing
        if not any(
            min(abs(s.at - t[0]), abs(s.at - t[2])) <= 3
            and s.start >= t[1] - 3
            and s.end <= t[3] + 4
            for t in marks
        )
    ]
    sides = [s for s in upright if s.length >= 7.5 * p]
    picture.corners(level, sides, NEAR * p, 9 * p)
    sides += picture.ends_closed(level, sides, NEAR * p)
    boxes = picture.cells(level, sides, NEAR * p)
    soft, tints = picture.tinted(picture.shades(gray, 192), p)
    boxes += [t for t in soft if not any(overlap(t, b) for b in boxes)]
    boxes = [b for b in boxes if light.share(shrunk(b, 1.5 * p)) < 0.6]  # Gray: crossed out.
    blanks, used = combs(boxes, marks, dark, p)
    cells = filled(boxes, marks, printed, dark, tints, p)
    blanks += boxed(cells, used, dark, p)
    marks = [t for t in marks if t not in used]
    blanks += Ruled(level, upright, boxes, marks, printed, dark, p).found()
    blanks += [Blank("checkbox", box) for box in marks]

    def small(box: Rect) -> Rect:
        return box[0] / p, box[1] / p, box[2] / p, box[3] / p

    return Layout(
        ordered(
            [replace(b, box=small(b.box), cell=small(b.cell) if b.cell else None) for b in blanks]
        ),
        {small(c.box): c.table for c in cells},
        [Word(w.text, *small((w.x0, w.y0, w.x1, w.y1)), w.bold) for w in printed],
        tilt,
    )

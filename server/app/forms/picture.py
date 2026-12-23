"""What a page's picture shows: its lines, boxes, squares, circles and tinted fields
(SPEC §F10).

A scanned form is only a picture, and a printed one says no more about its boxes. This finds
straight strokes in shades of gray, the boxes they enclose, small shapes to tick, and light
fields without a border. It works on arrays, in pixels, and knows neither words nor PDFs.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

Mask = NDArray[np.bool_]
Gray = NDArray[np.uint8]
Shade = NDArray[np.float32]
Rect = tuple[float, float, float, float]  # x0, y0, x1, y1 from the top left.

LIGHT, DARK = 0.86, 0.62  # Shades of the paper: below the first is a line, the second ink.
STEEP = 0.09  # About 5 degrees: beyond it, it isn't a tilted page.


@dataclass
class Stroke:
    """A straight line, level or upright: where it is across, and from where to where."""

    at: float
    start: float
    end: float
    slope: float = 0.0

    @property
    def length(self) -> float:
        return self.end - self.start


def inside(box: Rect, x: float, y: float, slack: float = 0) -> bool:
    return box[0] - slack <= x <= box[2] + slack and box[1] - slack <= y <= box[3] + slack


def shrunk(box: Rect, by: float) -> Rect:
    return box[0] + by, box[1] + by, box[2] - by, box[3] - by


class Ink:
    """How much of a mask is set anywhere, asked quickly."""

    def __init__(self, ink: Mask) -> None:
        self.height, self.width = ink.shape
        self.sums = np.pad(ink.astype(np.int64), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        self.ink = ink

    def count(self, box: Rect) -> int:
        x0, y0 = min(self.width, max(0, round(box[0]))), min(self.height, max(0, round(box[1])))
        x1, y1 = min(self.width, round(box[2])), min(self.height, round(box[3]))
        if x1 <= x0 or y1 <= y0:
            return 0
        s = self.sums
        return int(s[y1, x1] - s[y0, x1] - s[y1, x0] + s[y0, x0])

    def share(self, box: Rect) -> float:
        size = max(1.0, (round(box[2]) - round(box[0])) * (round(box[3]) - round(box[1])))
        return self.count(box) / size

    def gaps(self, box: Rect, least: float) -> list[tuple[float, float]]:
        """Where nothing is printed from top to bottom of a strip, for `least` or more."""
        x0, y0 = max(0, round(box[0])), max(0, round(box[1]))
        x1, y1 = min(self.width, round(box[2])), min(self.height, round(box[3]))
        if x1 - x0 < least or y1 <= y0:
            return []
        taken = self.ink[y0:y1, x0:x1].sum(axis=0) > 1  # One dark pixel is dirt.
        edges = np.diff(np.pad(~taken, 1).astype(np.int8))
        starts, ends = np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0]
        return [
            (float(x0 + s), float(x0 + e))
            for s, e in zip(starts, ends, strict=True)
            if e - s >= least
        ]


def shades(gray: Gray, block: int = 32) -> NDArray[np.float32]:
    """Every pixel against the paper around it: 1 is paper, 0 is black. A scan is darker in
    one corner than in another, and a form may have tinted boxes. White on black isn't
    paper: a dark band stays dark all over."""
    height, width = gray.shape
    rows, columns = -(-height // block), -(-width // block)
    padded = np.pad(gray, ((0, rows * block - height), (0, columns * block - width)), mode="edge")
    tiles = padded.reshape(rows, block, columns, block).swapaxes(1, 2).reshape(rows, columns, -1)
    paper = np.percentile(tiles, 85, axis=2).astype(np.float32)
    page = float(np.percentile(paper, 90))
    around = np.pad(paper, 1, mode="edge")
    near = np.max(
        [
            around[1 + dy : rows + 1 + dy, 1 + dx : columns + 1 + dx]
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
        ],
        axis=0,
    )
    # A tile full of print takes its neighbours' word for what the paper looks like.
    paper = np.where(paper < near * 0.72, near, paper)
    paper = np.where(paper < page * 0.55, page, paper)
    full = np.repeat(np.repeat(paper, block, axis=0), block, axis=1)[:height, :width]
    return np.asarray(np.minimum(1, gray / np.maximum(full, 1)), dtype=np.float32)


def across(mask: Mask) -> NDArray[np.int32]:
    """How thick each dark pixel's stroke is, from top to bottom."""
    height = mask.shape[0]
    ink = mask.astype(np.int32)
    down, up = ink.copy(), ink.copy()
    for row in range(1, height):
        down[row] += down[row - 1] * ink[row]
    for row in range(height - 2, -1, -1):
        up[row] += up[row + 1] * ink[row]
    return np.asarray(down + up - ink, dtype=np.int32)


def spans(mask: Mask) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]:
    """Every run of dark pixels along a row: rows, starts, ends."""
    edges = np.diff(np.pad(mask, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    rows, starts = np.nonzero(edges == 1)
    return rows, starts, np.nonzero(edges == -1)[1]


def bridged(mask: Mask) -> Mask:
    """Specks of light in a line, up to two pixels wide, don't break it."""
    closed = mask.copy()
    closed[:, 1:-1] |= mask[:, :-2] & mask[:, 2:]
    closed[:, 1:-2] |= mask[:, :-3] & mask[:, 3:]
    closed[:, 2:-1] |= mask[:, :-3] & mask[:, 3:]
    return closed


def strokes(mask: Mask, least: float, thick: float, gap: float = 6) -> list[Stroke]:
    """The level lines of a picture. For the upright ones, turn it. Pieces less than a `gap`
    apart are one line."""
    depth = across(mask)
    rows, starts, ends = spans(bridged(mask))
    keep = ends - starts >= least
    # The tops of letters in a row look like a line too, but every letter's stem hangs from
    # it, and there's light between them.
    odd = np.pad((depth > thick) | (depth == 0), ((0, 0), (1, 0))).cumsum(axis=1)
    open_: list[list[Any]] = []  # [last row, start, end, parts]
    found: list[Stroke] = []

    def close(line: list[Any]) -> None:
        parts = np.array(line[3], dtype=float)
        size = parts[:, 2] - parts[:, 1]
        middle = (parts[:, 1] + parts[:, 2]) / 2
        row, x = np.average(parts[:, 0], weights=size), np.average(middle, weights=size)
        spread = np.average((middle - x) ** 2 + size**2 / 12, weights=size)
        drift = np.average((middle - x) * (parts[:, 0] - row), weights=size)
        slope = float(drift / spread) if spread else 0.0
        found.append(Stroke(float(row), float(line[1]), float(line[2]), slope))

    for row, start, end in zip(
        rows[keep].tolist(), starts[keep].tolist(), ends[keep].tolist(), strict=True
    ):
        if odd[row, end] - odd[row, start] > 0.2 * (end - start):
            continue
        still = []
        mine: list[Any] | None = None
        for line in open_:
            if row - line[0] > 2:
                close(line)
                continue
            if start <= line[2] + 6 and end >= line[1] - 6:
                if mine is None:
                    mine = line
                    line[0], line[1], line[2] = row, min(start, line[1]), max(end, line[2])
                    line[3].append((row, start, end))
                else:  # Two halves of one line have met.
                    mine[1], mine[2] = min(mine[1], line[1]), max(mine[2], line[2])
                    mine[3].extend(line[3])
                    continue
            still.append(line)
        open_ = still
        if mine is None:
            open_.append([row, start, end, [(row, start, end)]])
    for line in open_:
        close(line)
    # A line that dirt interrupts is still one line.
    joined: list[Stroke] = []
    for one in sorted(found, key=lambda s: (round(s.at / 3), s.start)):
        last = joined[-1] if joined else None
        if last and abs(last.at - one.at) <= 2.5 and -6 <= one.start - last.end <= gap:
            last.end = max(last.end, one.end)
        else:
            joined.append(one)
    return joined


def drawn(shade: Shade, least: float, thick: float, gap: float = 6) -> list[Stroke]:
    """All level lines of a picture. Beside a gray area a black line is only seen among the
    darker shades."""
    found = strokes(shade < LIGHT, least, thick, gap)
    if np.count_nonzero((shade < LIGHT) & (shade >= DARK)) > 0.012 * shade.size:
        for one in strokes(shade < DARK, least, thick, gap):
            if not any(
                abs(o.at - one.at) <= 3 and o.start <= one.start + 6 and o.end >= one.end - 6
                for o in found
            ):
                found = [
                    o
                    for o in found
                    if abs(o.at - one.at) > 3 or o.start < one.start - 6 or o.end > one.end + 6
                ]
                found.append(one)
    return found


def dotted(mask: Mask, least: float, gap: int, thick: float) -> list[Stroke]:
    """Level lines drawn as dots or short dashes: thin, evenly dark and light, and alone."""
    thin = mask & (across(mask) <= thick)
    closed = np.pad(thin, ((0, 0), (0, gap)))
    reach = closed.copy()
    for step in range(1, gap + 1):  # Dark within `gap` to the left...
        reach[:, step:] |= closed[:, :-step]
    ahead = closed[:, ::-1]  # ...and to the right.
    near = np.zeros_like(closed)
    for step in range(1, gap + 1):
        near[:, step:] |= ahead[:, :-step]
    filled = (reach & (near | ahead)[:, ::-1])[:, : mask.shape[1]]
    rows, starts, ends = spans(filled)
    keep = ends - starts >= least
    dark = np.pad(thin, ((0, 0), (1, 0))).cumsum(axis=1)
    edges = np.pad(
        np.diff(np.pad(thin, ((0, 0), (1, 0))).astype(np.int8), axis=1) == 1, ((0, 0), (1, 0))
    )
    begins = edges.cumsum(axis=1)
    everything = np.pad(mask, ((0, 0), (1, 0))).cumsum(axis=1)
    found: list[Stroke] = []
    for row, start, end in zip(
        rows[keep].tolist(), starts[keep].tolist(), ends[keep].tolist(), strict=True
    ):
        size = end - start
        share = (dark[row, end] - dark[row, start]) / size
        dots = int(begins[row, end] - begins[row, start])
        if not 0.12 <= share <= 0.8 or dots < max(5, size / (2.2 * gap)):
            continue
        # Letters have more above or below them; a line of dots has nothing near.
        off = round(thick) + 2
        near_ = [r for r in (row - off, row + off) if 0 <= r < mask.shape[0]]
        if any(everything[r, end] - everything[r, start] > 0.04 * size for r in near_):
            continue
        last = found[-1] if found else None
        if last and row - last.at <= thick + 1 and start < last.end and end > last.start:
            last.start, last.end = min(last.start, start), max(last.end, end)
            continue
        found.append(Stroke(float(row), float(start), float(end)))
    return found


def tilt_of(level: list[Stroke], p: float) -> float:
    """How far a scanned page is off level, from its long lines."""
    long = sorted((s.slope, s.length) for s in level if s.length >= 90 * p)
    total = sum(length for _, length in long)
    if total < 200 * p:
        return 0.0
    passed = 0.0
    for slope, length in long:
        passed += length
        if passed >= total / 2:
            return slope if abs(slope) <= STEEP else 0.0
    return 0.0


# ------------------------------------------------------------------ boxes


def ends_closed(level: list[Stroke], upright: list[Stroke], near: float) -> list[Stroke]:
    """The left and right sides many tables don't draw: where uprights part the row between
    two lines, the lines' own ends close it."""
    more: list[Stroke] = []
    rows = sorted(level, key=lambda s: s.at)
    for n, top in enumerate(rows):
        for bottom in rows[n + 1 :]:
            if bottom.at - top.at > 45 * near:
                break
            if min(top.end, bottom.end) - max(top.start, bottom.start) < 0.6 * top.length:
                continue
            between = [
                v
                for v in upright
                if v.start <= top.at + near
                and v.end >= bottom.at - near
                and top.start - near <= v.at <= top.end + near
            ]
            if not between:
                continue
            for x, other in ((top.start, bottom.start), (top.end, bottom.end)):
                if abs(x - other) <= 2 * near and all(abs(v.at - x) > 3 * near for v in between):
                    more.append(Stroke(x, top.at, bottom.at))
            break
    return more


def corners(level: list[Stroke], upright: list[Stroke], near: float, reach: float) -> None:
    """Boxes with round corners: where a line and a side both end just short of a corner,
    they go on to it."""
    for line in level:
        for end in ("start", "end"):
            x = getattr(line, end)
            for side in upright:
                gap = (x - side.at) if end == "start" else (side.at - x)
                if not -near <= gap <= reach:
                    continue
                for tip in ("start", "end"):
                    y = getattr(side, tip)
                    short = (y - line.at) if tip == "start" else (line.at - y)
                    if -near <= short <= reach and max(gap, short) > near:
                        setattr(line, end, min(x, side.at) if end == "start" else max(x, side.at))
                        setattr(side, tip, min(y, line.at) if tip == "start" else max(y, line.at))


def cells(level: list[Stroke], upright: list[Stroke], near: float) -> list[Rect]:
    """The smallest boxes that lines enclose."""
    level = sorted(level, key=lambda s: s.at)
    upright = sorted(upright, key=lambda s: s.at)
    crossed: dict[int, list[int]] = defaultdict(list)  # A level line's uprights, left to right.
    met: dict[int, set[int]] = defaultdict(set)
    for h, line in enumerate(level):
        for v, side in enumerate(upright):
            if (
                line.start - near <= side.at <= line.end + near
                and side.start - near <= line.at <= side.end + near
            ):
                crossed[h].append(v)
                met[v].add(h)
    found = []
    for h, top in enumerate(level):
        below = [v for v in crossed[h] if upright[v].end > top.at + 2 * near]
        for a, b in zip(below, below[1:], strict=False):
            left, right = upright[a], upright[b]
            if right.at - left.at < 2 * near:
                continue
            under = [k for k in met[a] & met[b] if level[k].at > top.at + 2 * near]
            if under:
                bottom = level[min(under, key=lambda k: level[k].at)]
                found.append((left.at, top.at, right.at, bottom.at))
    return found


def squares(mask: Mask, dark: Ink, low: float, high: float) -> list[Rect]:
    """Small squares to tick, also those that touch other lines: four straight sides with
    four corners, and only paper inside."""
    light = Ink(mask)
    rows, starts, ends = spans(bridged(mask))
    keep = (ends - starts >= low * 0.8) & (ends - starts <= high * 1.15)
    level = list(zip(rows[keep].tolist(), starts[keep].tolist(), ends[keep].tolist(), strict=True))
    by_place: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for run in level:
        by_place[run[1] // 4].append(run)
    found: list[Rect] = []
    for top, start, end in level:
        size = end - start
        if size < low or any(
            abs(x0 - start) < size * 0.6 and abs(y0 - top) < size * 0.6 for x0, y0, _, _ in found
        ):
            continue
        below = [
            row
            for place in (start // 4 - 1, start // 4, start // 4 + 1)
            for row, s, e in by_place[place]
            if 0.72 * size <= row - top <= 1.3 * size and abs(s - start) <= 3 and abs(e - end) <= 3
        ]
        if not below:
            continue
        bottom = min(below)
        left = mask[top : bottom + 1, max(0, start - 1) : start + 3].any(axis=1).mean()
        right = mask[top : bottom + 1, max(0, end - 3) : end + 1].any(axis=1).mean()
        rim = max(2, round(size * 0.22))
        middle = (start + rim, top + rim, end - rim, bottom - rim + 1)
        clear = dark.share(middle) < 0.04 and light.share(middle) < 0.12
        if left > 0.88 and right > 0.88 and clear and straight(mask, top, start, end, bottom):
            found.append((float(start), float(top), float(end), float(bottom)))
    return found


def straight(mask: Mask, top: int, start: int, end: int, bottom: int) -> bool:
    """Whether a shape's sides stand where its top ends: a round letter bulges."""
    third = max(1, (bottom - top) // 3)
    rows = mask[top + third : bottom - third + 1]

    def bulge(strip: Mask) -> float:
        """How far ink hangs on to a side, outwards."""
        return float(
            np.median(np.where(strip.all(axis=1), strip.shape[1], (~strip).argmax(axis=1)))
        )

    outside = rows[:, max(0, start - 5) : start][:, ::-1], rows[:, end : end + 5]
    return bulge(outside[0]) <= 1 and bulge(outside[1]) <= 2


def sharp(mask: Mask, box: Rect) -> bool:
    """Whether a shape has four inner corners: a square has, a D or an O hasn't."""
    x0, y0, x1, y1 = (round(v) for v in box)
    shape = mask[y0 : y1 + 1, x0:x1]
    if min(shape.shape) < 8:
        return False
    middle_row, middle_column = shape[shape.shape[0] // 2], shape[:, shape.shape[1] // 2]
    left, right = int((~middle_row).argmax()), int((~middle_row[::-1]).argmax())
    top, bottom = int((~middle_column).argmax()), int((~middle_column[::-1]).argmax())
    if max(left, right, top, bottom) > 0.3 * min(shape.shape):
        return False
    height, width = shape.shape
    return all(
        np.count_nonzero(shape[b : b + 2, a : a + 2]) <= 1
        for a in (left, width - right - 2)
        for b in (top, height - bottom - 2)
    )


def rings(mask: Mask, dark: Ink, low: float, high: float) -> list[Rect]:
    """Small closed shapes that stand alone and are empty inside: circles to tick, squares
    with round corners or a shadow. Letters such as O are among them (`ticks` knows)."""
    rows, starts, ends = spans(mask)
    if not len(rows):
        return []
    # Which runs touch one in the row above: a run overlaps those between two places.
    width = mask.shape[1] + 2
    first, last = rows * width + starts, rows * width + ends
    low_, high_ = (
        np.searchsorted(last, first - width, side="left"),
        np.searchsorted(first, last - width, side="right"),
    )
    counts = np.maximum(0, high_ - low_)
    mine = np.repeat(np.arange(len(rows)), counts)
    offset = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts)
    theirs = np.repeat(low_, counts) + offset
    label = np.arange(len(rows))
    while len(mine):
        least = np.minimum(label[mine], label[theirs])
        before = label.copy()
        np.minimum.at(label, mine, least)
        np.minimum.at(label, theirs, least)
        label = label[label]
        if np.array_equal(label, before):
            break
    names, part = np.unique(label, return_inverse=True)
    x0, y0 = np.full(len(names), 1 << 30), np.full(len(names), 1 << 30)
    x1, y1 = np.zeros(len(names), dtype=np.int64), np.zeros(len(names), dtype=np.int64)
    np.minimum.at(x0, part, starts)
    np.minimum.at(y0, part, rows)
    np.maximum.at(x1, part, ends)
    np.maximum.at(y1, part, rows + 1)
    wide, tall = x1 - x0, y1 - y0
    fits = (
        (np.minimum(wide, tall) >= low)
        & (np.maximum(wide, tall) <= high * 1.1)
        & (np.abs(wide - tall) <= 0.2 * np.maximum(wide, tall) + 1)
    )
    found = []
    for n in np.nonzero(fits)[0].tolist():
        a, b, c, d = int(x0[n]), int(y0[n]), int(x1[n]), int(y1[n])
        size = min(c - a, d - b)
        shape = mask[b:d, a:c]
        rim = 0.3 * size
        if dark.share((a + rim, b + rim, c - rim, d - rim)) > 0.02:
            continue
        # Closed all around: every row and column meets the outline on both sides.
        half_x, half_y = (c - a) // 2, (d - b) // 2
        sides = (
            shape[:, :half_x].any(axis=1).mean(),
            shape[:, -half_x:].any(axis=1).mean(),
            shape[:half_y].any(axis=0).mean(),
            shape[-half_y:].any(axis=0).mean(),
        )
        if min(sides) >= 0.97:
            found.append((float(a), float(b), float(c), float(d)))
    return found


def tinted(shade: Shade, p: float) -> tuple[list[Rect], Shade]:
    """Fields drawn as a light tint without a border, and the tint of every spot (a quarter
    of the picture's size)."""
    height, width = shade.shape[0] // 4 * 4, shade.shape[1] // 4 * 4
    small = shade[:height, :width].reshape(height // 4, 4, width // 4, 4).mean(axis=(1, 3))
    soft = np.asarray((small >= 0.8) & (small <= 0.972))
    rows, starts, ends = spans(bridged(soft))
    keep = ends - starts >= 22 * p / 4
    open_: list[list[int]] = []  # [first row, last row, start, end]
    done: list[list[int]] = []
    for row, start, end in zip(
        rows[keep].tolist(), starts[keep].tolist(), ends[keep].tolist(), strict=True
    ):
        mine = next(
            (
                o
                for o in open_
                if o[1] == row - 1 and abs(o[2] - start) <= 3 and abs(o[3] - end) <= 3
            ),
            None,
        )
        if mine:
            mine[1], mine[2], mine[3] = row, min(mine[2], start), max(mine[3], end)
        else:
            open_.append([row, row, start, end])
        done += [o for o in open_ if o[1] < row - 1]
        open_ = [o for o in open_ if o[1] >= row - 1]
    found = [
        (o[2] * 4.0, o[0] * 4.0, o[3] * 4.0, (o[1] + 1) * 4.0)
        for o in [*done, *open_]
        if (o[1] + 1 - o[0]) * 4 >= 9 * p
        # At the page's edge it's a scan's shadow.
        and min(o[2] * 4, o[0] * 4, width - o[3] * 4, height - (o[1] + 1) * 4) > 14 * p
    ]
    small = np.asarray(small, dtype=np.float32)
    return [box for box in found if stands_out(small, box)], small


def stands_out(small: Shade, box: Rect) -> bool:
    """Whether a tint is even and ends sharply on every side: a field, not a shadow."""
    x0, y0, x1, y1 = (round(v / 4) for v in box)
    inner = small[y0 + 1 : y1 - 1, x0 + 1 : x1 - 1]
    if inner.size < 4:
        return False
    tint = float(np.median(inner))
    around = (
        small[max(0, y0 - 2) : max(1, y0 - 1), x0:x1],
        small[y1 + 1 : y1 + 2, x0:x1],
        small[y0:y1, max(0, x0 - 2) : max(1, x0 - 1)],
        small[y0:y1, x1 + 1 : x1 + 2],
    )
    return float(np.percentile(np.abs(inner - tint), 80)) < 0.012 and all(
        side.size and float(np.median(side)) - tint > 0.018 for side in around
    )

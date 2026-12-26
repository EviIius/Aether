"""How much room words take on a slide: whether they fit their place, how much smaller they would
have to be, as PowerPoint makes them itself, and how wide the columns of a table are. Measured
with Carlito, which is as wide as Calibri."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import ImageFont

from .markdown import Run, plain
from .outline import Point

FONTS = Path(__file__).parent / "fonts"
LINE = 1.2207  # A line of Calibri for each point of its size.
MONO = 0.55  # A letter of Consolas is as wide, for each point of its size.
# How much smaller letters and the space between lines get, step by step.
STEPS = (
    *((1.0, 0.0), (0.925, 0.1), (0.85, 0.2), (0.775, 0.2), (0.7, 0.2), (0.625, 0.2)),
    *((0.55, 0.2), (0.475, 0.2), (0.4, 0.2)),
)
PADDING = 21.6  # What the cells of a table have on both sides, together.
LEAST = 0.7  # Rather than smaller than this, points go on with another slide.


@lru_cache(maxsize=2)
def font(bold: bool) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONTS / f"Carlito-{'Bold' if bold else 'Regular'}.ttf", 100)


@lru_cache(maxsize=4096)
def wide(word: str, bold: bool) -> float:
    """How wide a word is, for each point of its size."""
    return font(bold).getlength(word) / 100


@dataclass(frozen=True)
class Level:
    size: float
    left: float
    before: float
    line: float


@dataclass(frozen=True)
class Room:
    """A place on a slide, in points: where it is, how wide and high it is for words, and how
    they're written there, by their level."""

    box: tuple[float, float, float, float]
    w: float
    h: float
    levels: tuple[Level, ...]
    bold: bool = False

    def taller(self, more: float) -> Room:
        x, y, wide, high = self.box
        return replace(self, box=(x, y, wide, high + more), h=self.h + more)

    def small(self, size: float) -> Room:
        """With letters of this size."""
        levels = tuple(replace(one, size=size, before=size / 2) for one in self.levels)
        return replace(self, levels=levels)

    def lower(self, more: float) -> Room:
        """Begins as much lower, and ends where it did."""
        x, y, wide, high = self.box
        return replace(self, box=(x, y + more, wide, high - more), h=self.h - more)


def room(shape: dict[str, Any], sets: Sequence[list[dict[str, Any]]]) -> Room:
    """The place that a shape of a slide's model has for words."""
    left, top, right, bottom = shape["insets"]
    first = shape["paragraphs"][0]
    told = sets[shape["levels"]] if "levels" in shape else []
    levels = []
    for at in range(9):
        said = told[at] if at < len(told) else {}
        size = float((said.get("run") or {}).get("size") or (first["size"] if at == 0 else 18))
        if at == 0:
            size = float(first["size"])
        before = said.get("before") or {}
        line = said.get("line") or {}
        levels.append(
            Level(
                size,
                float(said.get("left") or (first.get("left") or 0 if at == 0 else 0)),
                float(before.get("points") or float(before.get("share") or 0) * size),
                float(line.get("share") or 1),
            )
        )
    x, y, w, h = (float(shape[key]) for key in ("x", "y", "w", "h"))
    strong = bool(first.get("bold"))
    return Room((x, y, w, h), w - left - right, h - top - bottom, tuple(levels), strong)


def lines(runs: list[Run], size: float, room: float, bold: bool = False, mono: bool = False) -> int:
    """How many lines words take in so much room."""
    room = max(room, size)  # There's none on some layouts.
    count = 0
    for part in split(runs):
        at = 0.0
        count += 1
        for word, strong in part:
            if mono:
                own = len(word) * MONO * size
            else:
                own = wide(word, strong or bold) * size
            if at and at + own > room:
                count += 1
                at = 0.0
            at += own + (MONO if mono else wide(" ", False)) * size
            while at > room * 1.02 + size and own > room:  # A word longer than a line.
                count += 1
                at -= room
                own -= room
    return count


def split(runs: list[Run]) -> list[list[tuple[str, bool]]]:
    """Its words, each with whether it's bold, line by line where lines are broken."""
    found: list[list[tuple[str, bool]]] = [[]]
    for run in runs:
        for at, line in enumerate(run.text.split("\n")):
            if at:
                found.append([])
            found[-1] += [(word, run.bold) for word in line.split()]
    return found


def height(points: Sequence[Point], place: Room, scale: float = 1, less: float = 0) -> float:
    """How high they are together."""
    total = 0.0
    for at, point in enumerate(points):
        level = place.levels[min(point.level, 8)]
        size = level.size * scale
        across = place.w - (level.left if point.sign or point.level else 0)
        count = lines(point.runs, size, across, place.bold, point.mono)
        total += count * size * LINE * max(level.line - less, 0.5)
        if at:
            total += level.before * scale
    return total


def fitted(points: Sequence[Point], place: Room) -> tuple[float, float]:
    """How much smaller they have to be to fit, and how much closer their lines."""
    for scale, less in STEPS:
        if height(points, place, scale, less) <= place.h:
            return scale, less
    return STEPS[-1]


def shared(points: list[Point], place: Room) -> list[list[Point]]:
    """The points in as few parts as there can be that are large enough each, cut where a new one
    begins and not within what belongs to it."""
    if fitted(points, place)[0] >= LEAST:
        return [points]
    starts = [at for at, point in enumerate(points) if at and point.level == 0]
    if not starts:
        return [points]
    whole = height(points, place)
    # The first part takes as much as it can, but the rest isn't to be a line or two.
    half = min(starts, key=lambda at: abs(height(points[:at], place) - whole / 2))
    return [*shared(points[:half], place), *shared(points[half:], place)]


def columns(cells: list[list[str]], room: float, size: float) -> list[float]:
    """How wide the columns of a table are, in points: each wide enough for its longest word, the
    rest by what they say."""
    pad = PADDING + 0.6
    need = [
        max(max((wide(text, True) for text in column), default=0) * size, 20) for column in cells
    ]
    least = [
        max((wide(word, True) * size for text in column for word in text.split()), default=20) + pad
        for column in cells
    ]
    if sum(need) + pad * len(need) <= room:  # Everything on one line: what's left is shared.
        extra = (room - sum(need) - pad * len(need)) / len(need)
        return [one + pad + extra for one in need]
    if sum(least) >= room:
        return [room * one / sum(least) for one in least]
    left = room - sum(least)
    more = [max(one + pad - low, 0) ** 0.7 for one, low in zip(need, least, strict=True)]
    return [low + left * one / (sum(more) or 1) for one, low in zip(more, least, strict=True)]


def rows(cells: list[list[list[Run]]], widths: list[float], size: float) -> list[float]:
    """How high each row is."""
    return [
        max(lines(cell, size, wide_ - PADDING) for cell, wide_ in zip(row, widths, strict=False))
        * size
        * LINE
        + 11
        for row in cells
    ]


def said(runs: list[Run]) -> str:
    return " ".join(plain(runs).split())

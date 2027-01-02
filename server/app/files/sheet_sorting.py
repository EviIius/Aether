"""Putting a sheet's rows in another order, as Excel does: numbers before words before TRUE and
FALSE, empty cells last either way. A row's formulas go on reading their own row; what hangs on
its cells, links and notes, goes along."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any
from unicodedata import combining, normalize
from xml.etree import ElementTree as ET

from ..errors import AppError
from .calc import Fault, Value
from .formula import Corner, letters, rewritten
from .rows import related, rewrite
from .sheet_cells import LOCKED, BadCell, position, q
from .sheet_grid import Box, Cells, named
from .sheet_ways import merged, overlap

if TYPE_CHECKING:
    from .sheet import Workbook

Key = tuple[int, bool]  # A column, and whether the largest comes first.


@dataclass(frozen=True)
class Places:
    """Rows of an area that changed places: where each was."""

    box: Box
    was: dict[int, int]

    def origin(self, r: int, c: int) -> tuple[int, int]:
        inside = self.box[1] <= c <= self.box[3]
        return (self.was.get(r, r), c) if inside else (r, c)


CALENDAR = (
    ("january february march april may june july august september october november december"),
    ("sunday monday tuesday wednesday thursday friday saturday"),
)


def bare(word: str) -> str:
    """A word as Excel puts it in order: accents, hyphens and apostrophes don't count."""
    if word.isascii() and "-" not in word and "'" not in word:
        return word
    plain = "".join(one for one in normalize("NFKD", word) if not combining(one))
    return plain.replace("-", "").replace("'", "").replace("\u2019", "")


def ranked(value: Value, calendar: tuple[str, ...] = ()) -> tuple[int, Any]:
    """Where a value stands among others."""
    if value is None or value == "":
        return 9, 0
    if isinstance(value, bool):
        return 3, value
    if isinstance(value, Fault):
        return 4, 0
    if isinstance(value, str):
        word = value.strip().casefold()
        if calendar:
            return 2, next((n for n, one in enumerate(calendar) if one.startswith(word[:3])), 99)
        return 2, (bare(word), word)
    return 1, value


def calendar_of(values: Iterable[Value]) -> tuple[str, ...]:
    """Months and days of the week have an order of their own, when they're all there is."""
    words = {v.strip().casefold().rstrip(".") for v in values if isinstance(v, str) and v.strip()}
    for said in CALENDAR:
        names = tuple(said.split())
        if len(words) > 1 and all(
            any(word in (name, name[:3], name[:4]) for name in names) for word in words
        ):
            return names
    return ()


def ordered(rows: dict[int, list[Value]], keys: list[Key]) -> list[int]:
    """The rows in their new order, by the values of each that count. What's alike stays as it
    stands."""
    out = sorted(rows)
    for n in range(len(keys) - 1, -1, -1):
        calendar = calendar_of(values[n] for values in rows.values())
        places = {r: ranked(values[n], calendar) for r, values in rows.items()}
        full = [r for r in out if places[r][0] < 9]
        empty = [r for r in out if places[r][0] == 9]
        if keys[n][1]:  # Backwards, and still what's alike in the order it has.
            full = sorted(full[::-1], key=lambda r: places[r])[::-1]
        else:
            full = sorted(full, key=lambda r: places[r])
        out = full + empty
    return out


def sort(book: Workbook, index: int, box: Box, keys: list[Key], last: Iterable[int] = ()) -> Places:
    """Sorts the rows of an area, without its heading, and puts some of them `last`. Gives where
    each of them was."""
    root, name = book.sheet_root(index), book.sheets[index][0]
    top, left, bottom, right = box
    if any(overlap(box, one) for one in merged(root)):
        raise AppError("bad_input", f"{named(box)} has merged cells: take them apart first.", 422)
    book.unshare(index)
    cells = Cells(root)
    values = {}
    for r in range(top, bottom + 1):
        row = cells.rows.get(r)
        if row is not None and row.get("hidden") in ("1", "true"):
            raise AppError("bad_input", "Some of its rows are hidden: show them first.", 422)
        line = cells.line(r)
        values[r] = [book.calculable(line[c], {}).value if c in line else None for c, _ in keys]
        for c, cell in line.items():
            if left <= c <= right:
                movable(cell, name, box, r)
    behind = set(last)
    order = sorted(ordered(values, keys) if keys else values, key=lambda r: r in behind)
    places = {was: top + n for n, was in enumerate(order)}
    found = Places(box, {now: was for was, now in places.items()})
    if all(was == now for was, now in places.items()):
        return found
    stay = patterned(cells, box)
    taken = {r: {c: one for c, one in cells.line(r).items() if left <= c <= right} for r in places}
    styles = {r: {c: one.get("s") for c, one in line.items()} for r, line in taken.items()}
    for r, line in taken.items():
        for cell in line.values():
            cells.row(r).remove(cell)
    for was, now in places.items():
        row = cells.row(now)
        for c, cell in taken[was].items():
            cell.set("r", f"{letters(c)}{now + 1}")
            formula = cell.find(q("f"))
            if formula is not None and formula.text:
                formula.text = followed(formula.text, name, was, now)
            row.append(cell)
        if stay:  # What a cell looks like goes by where it is.
            there = {position(cell.get("r") or "")[1]: cell for cell in taken[was].values()}
            for c, style in styles[now].items():
                empty = {"r": f"{letters(c)}{now + 1}"}
                dressed(there.pop(c) if c in there else ET.SubElement(row, q("c"), empty), style)
            for cell in there.values():
                dressed(cell, None)
        held = sorted(row.findall(q("c")), key=lambda one: position(one.get("r") or "A1")[1])
        row[:] = [*held, *(one for one in row if one.tag != q("c"))]
    along(book, index, box, places)
    return found


def dressed(cell: ET.Element, style: str | None) -> None:
    cell.attrib.pop("s", None)
    if style:
        cell.set("s", style)


def followed(formula: str, own: str, was: int, now: int) -> str:
    """A row's formula once the row is elsewhere. It reads its own cells there, and everything
    else where that is: a price on another sheet stays this row's."""

    def change(sheet: str | None, text: str) -> str:
        if sheet is not None and sheet.casefold() != own.casefold():
            return text
        corners = [Corner.read(part) for part in text.split(":")]
        return ":".join(
            str(replace(one, row=now) if one.row == was and not one.row_fixed else one)
            for one in corners
        )

    return rewritten(formula, change)


def movable(cell: ET.Element, own: str, box: Box, r: int) -> None:
    """Whether a cell can go to another row: a formula that reads the rows beside its own would
    come to something else there."""
    formula = cell.find(q("f"))
    if formula is None:
        return
    if formula.get("t") in LOCKED:
        raise AppError("cell_locked", f"{cell.get('r')} is part of an array formula.", 422)

    def check(sheet: str | None, text: str) -> str:
        for one in map(Corner.read, text.split(":")):
            away = one.row is not None and not one.row_fixed and one.row != r
            if away and sheet in (None, own) and box[0] <= (one.row or 0) <= box[2]:
                raise AppError(
                    "bad_input",
                    f"{cell.get('r')} reads another row of these ({text}): in another order it "
                    "would come to something else.",
                    422,
                )
        return text

    rewritten(formula.text or "", check)


def patterned(cells: Cells, box: Box) -> bool:
    """Whether the looks of the rows make a pattern, such as stripes: then they stay where they
    are, and only what the cells say moves."""
    top, left, bottom, right = box
    for c in range(left, right + 1):
        styles = [
            cell.get("s") or "" if (cell := cells.at(r, c)) is not None else ""
            for r in range(top, bottom + 1)
        ]
        if len(set(styles)) > 1 and any(a != b for a, b in zip(styles, styles[2:], strict=False)):
            return False
    return True


def along(book: Workbook, index: int, box: Box, places: dict[int, int]) -> None:
    """Links and notes on the cells that moved."""
    _, left, _, right = box

    def moved(ref: str) -> str:
        try:
            r, c = position(ref)
        except BadCell:
            return ref
        return f"{letters(c)}{places[r] + 1}" if r in places and left <= c <= right else ref

    def refs(root: ET.Element) -> None:
        for node in root.iter():
            if node.get("ref"):
                node.set("ref", moved(node.get("ref") or ""))

    links = book.sheet_root(index).find(q("hyperlinks"))
    if links is not None:
        refs(links)
    for kind, target in related(book, book.sheets[index][1]):
        if kind == "comments" or kind.endswith("threadedComment"):
            rewrite(book, target, refs)
        elif kind == "vmlDrawing":
            boxes(book, target, box, places)


def boxes(book: Workbook, part: str, box: Box, places: dict[int, int]) -> None:
    """The yellow boxes of old-style notes."""
    text = book.package.read(part).decode("utf-8", errors="replace")

    def one(match: re.Match[str]) -> str:
        shape = match.group(0)
        row = re.search(r"<x:Row>\s*(\d+)\s*</x:Row>", shape)
        column = re.search(r"<x:Column>\s*(\d+)\s*</x:Column>", shape)
        if row is None or column is None or int(row[1]) not in places:
            return shape
        if not box[1] <= int(column[1]) <= box[3]:
            return shape
        now = places[int(row[1])]
        by = now - int(row[1])

        def anchor(inner: re.Match[str]) -> str:
            sides = [int(side) for side in inner[1].split(",")]
            for at in (2, 6):
                sides[at] = max(0, sides[at] + by)
            return "<x:Anchor>" + ", ".join(map(str, sides)) + "</x:Anchor>"

        shape = shape.replace(row[0], f"<x:Row>{now}</x:Row>")
        return re.sub(r"<x:Anchor>\s*([\d,\s]+?)\s*</x:Anchor>", anchor, shape)

    moved = re.sub(r"<v:shape\s.*?</v:shape>", one, text, flags=re.S)
    book.package.put(part, moved.encode("utf-8"))

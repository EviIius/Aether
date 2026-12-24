"""Tables on a sheet ("Format as Table") and pivot tables: which of a style's parts each of their
cells belongs to, and the looks those parts bring."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from .formula import area
from .ooxml import Package, relationships
from .sheet_looks import Look, Looks, number, q

KINDS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
LEVELS = ("first", "second", "third")
Place = tuple[int, ...]


def corners(ref: str) -> tuple[int, int, int, int] | None:
    """ "A3:D20" as top, left, bottom, right from 0; None for whole rows and columns."""
    try:
        start, end = area(ref)
    except ValueError:
        return None
    if start.row is None or start.col is None or end.row is None or end.col is None:
        return None
    return start.row, start.col, end.row, end.col


@dataclass
class Painted:
    """A range that a style paints: a table, or a pivot table."""

    parts: dict[str, Look]
    top: int
    left: int
    bottom: int
    right: int
    header: int = 1  # So many rows of headings, and
    totals: int = 0  # of totals.
    first: bool = False  # The first column stands out; the last one does.
    last: bool = False
    rows: bool = False  # Bands of rows, of columns.
    cols: bool = False
    special: dict[int, str] = field(default_factory=dict)  # Rows of a pivot table: their part.
    hidden: list[int] = field(default_factory=list)  # Rows a filter hides: bands skip them.
    known: dict[Place, int] = field(default_factory=dict)

    def cells(self, low: int, far: int) -> Iterator[tuple[int, int]]:
        for r in range(self.top, min(self.bottom, low) + 1):
            for c in range(self.left, min(self.right, far) + 1):
                yield r, c

    def band(self, kind: str, at: int, last: bool) -> tuple[int, int, int]:
        """The band a row or column is in (0 none, 1 first, 2 second), and whether it begins or
        ends it."""
        sizes = [int(self.parts.get(f"{one}{kind}Stripe", {}).get("band", 1)) for one in LEVELS[:2]]
        spot = at % sum(sizes)
        which = 1 if spot < sizes[0] else 2
        inside = spot - (0 if which == 1 else sizes[0])
        return which, inside == 0, last or inside == sizes[which - 1] - 1

    def place(self, r: int, c: int) -> Place:
        """What of a cell's place counts: cells at like places look alike."""
        body, low = self.top + self.header, self.bottom - self.totals
        zone = 1 if r < body else 2 if r > low else 0
        row = col = (0, 0, 0)
        if zone == 0 and self.rows:
            seen = r - body - (sum(body <= one < r for one in self.hidden) if self.hidden else 0)
            row = self.band("Row", seen, r == low)
        if zone == 0 and self.cols:
            col = self.band("Column", c - self.left, c == self.right)
        ends = (r == self.top, r == self.bottom, c == self.left, c == self.right)
        heads = (r == body - 1, r == low + 1, r == body, r == low)
        kinds = LEVELS_OF.get(self.special.get(r, ""), 0)
        return (zone, *row, *col, *ends, *heads, kinds)

    def layer(self, r: int, c: int, looks: Looks) -> int:
        """What lies over a cell, as one of the workbook's layers."""
        place = self.place(r, c)
        if place not in self.known:
            self.known[place] = looks.layer(tuple(self.found(r, c, place)))
        return self.known[place]

    def found(self, r: int, c: int, place: Place) -> Iterator[Look]:
        zone, row, row_first, row_last, col, col_first, col_last = place[:7]
        top, bottom, left, right = place[7:11]
        head_ends, totals_begin, body_begins, body_ends = place[11:15]

        def part(name: str, t: int, b: int, le: int, ri: int) -> Iterator[Look]:
            look = self.parts.get(name)
            if look:
                yield edged(look, bool(t), bool(b), bool(le), bool(ri))

        yield from part("wholeTable", top, bottom, left, right)
        if col:
            name = f"{LEVELS[col - 1]}ColumnStripe"
            yield from part(name, body_begins, body_ends, col_first, col_last)
        if row:
            yield from part(f"{LEVELS[row - 1]}RowStripe", row_first, row_last, left, right)
        if self.last and right:
            yield from part("lastColumn", top, bottom, 1, 1)
        if self.first and left:
            yield from part("firstColumn", top, bottom, 1, 1)
        if r in self.special:
            yield from part(self.special[r], 1, 1, left, right)
        if zone == 1:
            yield from part("headerRow", top, head_ends, left, right)
            if left:
                yield from part("firstHeaderCell", 1, 1, 1, 1)
            if right:
                yield from part("lastHeaderCell", 1, 1, 1, 1)
        if zone == 2:
            yield from part("totalRow", totals_begin, bottom, left, right)
            if left:
                yield from part("firstTotalCell", 1, 1, 1, 1)
            if right:
                yield from part("lastTotalCell", 1, 1, 1, 1)


LEVELS_OF = {
    name: n
    for n, name in enumerate(
        (f"{level}{kind}" for level in LEVELS for kind in ("RowSubheading", "SubtotalRow")), 1
    )
}


def edged(look: Look, top: bool, bottom: bool, left: bool, right: bool) -> Look:
    """A part's look for one of its cells: the lines between its cells count inside of it."""
    lines = look.get("border")
    if not lines:
        return look
    sides = {
        "t": lines.get("t" if top else "h"),
        "b": lines.get("b" if bottom else "h"),
        "l": lines.get("l" if left else "v"),
        "r": lines.get("r" if right else "v"),
    }
    return {**look, "border": {side: line for side, line in sides.items() if line}}


def painted(package: Package, part: str, looks: Looks, hidden: Iterable[int]) -> list[Painted]:
    """A sheet's tables and pivot tables that have a style."""
    found = []
    for kind, target, external in relationships(package, part).values():
        if external or not package.has(target):
            continue
        if kind == KINDS + "table":
            one = table(package.xml(target), looks)
        elif kind == KINDS + "pivotTable":
            one = pivot(package.xml(target), looks)
        else:
            continue
        if one:
            one.hidden = sorted(r for r in hidden if one.top <= r <= one.bottom)
            found.append(one)
    return found


def table(node: ET.Element, looks: Looks) -> Painted | None:
    info, where = node.find(q("tableStyleInfo")), corners(node.get("ref") or "")
    parts = looks.table(info.get("name") or "") if info is not None else {}
    if info is None or where is None or not parts:
        return None
    return Painted(
        parts,
        *where,
        header=int(number(node.get("headerRowCount"), 1)),
        totals=int(number(node.get("totalsRowCount"))),
        first=info.get("showFirstColumn") == "1",
        last=info.get("showLastColumn") == "1",
        rows=info.get("showRowStripes") == "1",
        cols=info.get("showColumnStripes") == "1",
    )


def pivot(node: ET.Element, looks: Looks) -> Painted | None:
    info, spot = node.find(q("pivotTableStyleInfo")), node.find(q("location"))
    where = corners(spot.get("ref") or "") if spot is not None else None
    parts = looks.table(info.get("name") or "") if info is not None else {}
    if info is None or spot is None or where is None or not parts:
        return None
    header = int(number(spot.get("firstDataRow"), 1))
    items = node.find(q("rowItems"))
    fields = node.find(q("rowFields"))
    deepest = len(fields) - 1 if fields is not None else 0
    special: dict[int, str] = {}
    totals = 0
    for n, item in enumerate(items if items is not None else ()):
        kind, row = item.get("t") or "data", where[0] + header + n
        level = int(number(item.get("r"))) + max(1, len(item)) - 1
        if kind == "grand":
            totals = 1
        elif kind != "data":
            special[row] = f"{LEVELS[min(int(number(item.get('r'))), 2)]}SubtotalRow"
        elif level < deepest:
            special[row] = f"{LEVELS[min(level, 2)]}RowSubheading"
    return Painted(
        parts,
        *where,
        header=header if info.get("showColHeaders") != "0" else 0,
        totals=totals,
        first=info.get("showRowHeaders") != "0",
        last=info.get("showLastColumn") == "1" and node.get("rowGrandTotals") != "0",
        rows=info.get("showRowStripes") == "1",
        cols=info.get("showColStripes") == "1",
        special=special,
    )

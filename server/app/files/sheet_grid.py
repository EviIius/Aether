"""Putting things into a worksheet's XML where they belong: parts of it in the order Excel wants,
rows and cells in theirs, and the widths of its columns."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator
from xml.etree import ElementTree as ET

from .formula import letters
from .sheet_cells import position, q

# What a worksheet can hold, in the only order Excel takes.
ORDER = (
    "sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "sheetCalcPr",
    "sheetProtection", "protectedRanges", "scenarios", "autoFilter", "sortState",
    "dataConsolidate", "customSheetViews", "mergeCells", "phoneticPr", "conditionalFormatting",
    "dataValidations", "hyperlinks", "printOptions", "pageMargins", "pageSetup", "headerFooter",
    "rowBreaks", "colBreaks", "customProperties", "cellWatches", "ignoredErrors", "smartTags",
    "drawing", "legacyDrawing", "legacyDrawingHF", "drawingHF", "picture", "oleObjects",
    "controls", "webPublishItems", "tableParts", "extLst",
)  # fmt: skip
RANK = {tag: n for n, tag in enumerate(ORDER)}
Box = tuple[int, int, int, int]  # Top, left, bottom, right, from 0.


def rank(node: ET.Element) -> int:
    return RANK.get(node.tag.rsplit("}")[-1], len(ORDER))


def put_in(root: ET.Element, node: ET.Element) -> ET.Element:
    """Into a worksheet, after all that comes before it and after others of its kind."""
    mine = rank(node)
    at = next((n for n, other in enumerate(root) if rank(other) > mine), len(root))
    root.insert(at, node)
    return node


def part_of(root: ET.Element, tag: str) -> ET.Element:
    """One of a worksheet's parts, put there if it hasn't got it."""
    found = root.find(q(tag))
    return found if found is not None else put_in(root, ET.Element(q(tag)))


def named(box: Box) -> str:
    """ "B2:D9", or "B2" for a single cell."""
    top, left, bottom, right = box
    first = f"{letters(left)}{top + 1}"
    return first if box[:2] == box[2:] else f"{first}:{letters(right)}{bottom + 1}"


def fixed(box: Box) -> str:
    """ "$B$2:$D$9", as it stands in names and charts."""
    top, left, bottom, right = box
    first = f"${letters(left)}${top + 1}"
    return first if box[:2] == box[2:] else f"{first}:${letters(right)}${bottom + 1}"


def quoted(sheet: str) -> str:
    """A sheet's name as it stands in a formula."""
    plain = sheet.replace("_", "a").replace(".", "a")
    bare = plain.isascii() and plain.isalnum() and not plain[0].isdigit()
    # "Q1" and "RC" look like cells.
    looks_like = bare and plain[:3].rstrip("0123456789").isalpha() and plain[-1].isdigit()
    if bare and not looks_like and plain.upper() not in ("R", "C", "RC", "TRUE", "FALSE"):
        return sheet
    return "'" + sheet.replace("'", "''") + "'"


class Cells:
    """A sheet's rows and cells by their places, for putting things into many of them."""

    def __init__(self, root: ET.Element) -> None:
        self.root, self.data = root, part_of(root, "sheetData")
        self.rows: dict[int, ET.Element] = {int(row.get("r") or 0) - 1: row for row in self.data}
        self.order = sorted(self.rows)
        self.held: dict[int, dict[int, ET.Element]] = {}
        self.columns: dict[int, str] | None = None

    def row(self, r: int) -> ET.Element:
        if r not in self.rows:
            at = bisect_left(self.order, r)
            self.rows[r] = ET.Element(q("row"), {"r": str(r + 1)})
            self.data.insert(at, self.rows[r])
            self.order.insert(at, r)
        return self.rows[r]

    def line(self, r: int) -> dict[int, ET.Element]:
        """A row's cells by their columns."""
        if r not in self.held:
            row = self.rows.get(r)
            cells = row.findall(q("c")) if row is not None else []
            self.held[r] = {position(cell.get("r") or "A1")[1]: cell for cell in cells}
        return self.held[r]

    def at(self, r: int, c: int) -> ET.Element | None:
        return self.line(r).get(c)

    def cell(self, r: int, c: int) -> ET.Element:
        """A cell, put there if it isn't: with the look its row or its column has for it."""
        line = self.line(r)
        if c not in line:
            row = self.row(r)
            made = ET.Element(q("c"), {"r": f"{letters(c)}{r + 1}"})
            if style := self.usual(r, c):
                made.set("s", style)
            after = [column for column in line if column > c]
            row.insert(list(row).index(line[min(after)]) if after else len(row), made)
            line[c] = made
            if row.get("spans"):
                del row.attrib["spans"]  # Only a hint, and no longer right.
        return line[c]

    def usual(self, r: int, c: int) -> str:
        """The style of a cell that isn't in the file."""
        row = self.rows.get(r)
        if row is not None and row.get("customFormat") in ("1", "true"):
            return row.get("s") or ""
        if self.columns is None:
            self.columns = {
                n: col.get("style") or ""
                for col in self.root.findall(f"{q('cols')}/{q('col')}")
                if col.get("style")
                for n in range(int(col.get("min") or 1) - 1, min(int(col.get("max") or 1), 2000))
            }
        return self.columns.get(c, "")

    def over(self, box: Box, make: bool) -> Iterator[tuple[int, int, ET.Element]]:
        """The cells of an area: those that are there, or all of them."""
        top, left, bottom, right = box
        for r in range(top, bottom + 1) if make else [n for n in self.order if top <= n <= bottom]:
            if make:
                for c in range(left, right + 1):
                    yield r, c, self.cell(r, c)
            else:
                for c, cell in sorted(self.line(r).items()):
                    if left <= c <= right:
                        yield r, c, cell


def used(root: ET.Element) -> Box | None:
    """The area that has something in it."""
    spots = [
        position(cell.get("r") or "A1")
        for row in root.iterfind(f"{q('sheetData')}/{q('row')}")
        for cell in row.findall(q("c"))
        if len(cell)
    ]
    if not spots:
        return None
    rows, cols = [r for r, _ in spots], [c for _, c in spots]
    return min(rows), min(cols), max(rows), max(cols)


def widen(root: ET.Element, widths: dict[int, float]) -> None:
    """Gives columns their widths, in characters. What the file says of them besides stays."""
    if not widths:
        return
    holder = part_of(root, "cols")
    said: dict[int, dict[str, str]] = {}
    rest: list[tuple[int, int, dict[str, str]]] = []  # Stretches that none of them is in.
    for col in list(holder):
        first, last = int(col.get("min") or 1) - 1, int(col.get("max") or 1) - 1
        about = {k: v for k, v in col.attrib.items() if k not in ("min", "max")}
        mine = [c for c in widths if first <= c <= last]
        edge = first
        for c in sorted(mine):
            if c > edge:
                rest.append((edge, c - 1, about))
            said[c] = about
            edge = c + 1
        if edge <= last:
            rest.append((edge, last, about))
        holder.remove(col)
    for c, width in widths.items():
        about = {k: v for k, v in said.get(c, {}).items() if k not in ("bestFit", "hidden")}
        rest.append((c, c, {**about, "width": f"{width:.4f}", "customWidth": "1"}))
    for first, last, about in sorted(rest, key=lambda one: one[0]):
        ET.SubElement(holder, q("col"), {"min": str(first + 1), "max": str(last + 1), **about})

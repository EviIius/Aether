"""Putting more into the tables of a sheet: the same formula in every row of a column, a total below
them. What's put in looks like what's beside it, and a table of Excel's own grows with it."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

from ..errors import AppError
from .formula import filled
from .ooxml import relationships, serialize
from .sheet_cells import S, q
from .sheet_dress import Wardrobe, dress
from .sheet_grid import Box, Cells, named
from .sheet_tables import KINDS, corners
from .sheet_tabling import TOTALS, column, headings, total

if TYPE_CHECKING:
    from .sheet import Workbook

Key = tuple[int, int, int]
TYPED = (q("f"), q("v"), q("is"))


def fill(
    book: Workbook, wardrobe: Wardrobe, index: int, box: Box, text: str, beside: int | None
) -> set[Key]:
    """Types something into every cell of an area, a formula as it reads in each of them. The cells
    look like those of the column `beside` them, and numbers as what they're worked out from."""
    top, left, bottom, right = box
    root = book.sheet_root(index)
    if beside is not None:
        cells = Cells(root)
        for r in range(top, bottom + 1):
            other = cells.at(r, beside)
            style = other.get("s") if other is not None else None
            for c in range(left, right + 1) if style else ():
                cells.cell(r, c).set("s", style or "0")
        dress(wardrobe, cells, box, {"code": "General"}, None)
    book.set(index, top, left, text)
    cells = Cells(root)
    first = cells.at(top, left)
    if first is None:
        raise AppError("bad_input", "There's nothing to type.", 422)
    code = book.format_of(first)
    for r in range(top, bottom + 1):
        for c in range(left, right + 1):
            cell = cells.cell(r, c)
            if cell is first:
                continue
            for child in [child for child in cell if child.tag in TYPED]:
                cell.remove(child)
            cell.attrib.pop("t", None)
            if first.get("t"):
                cell.set("t", first.get("t") or "")
            for child in first:
                made = copy.deepcopy(child)
                if made.tag == q("f") and made.text:
                    made.text = filled(made.text, r - top, c - left)
                cell.append(made)
    if code != "General":
        dress(wardrobe, cells, box, {"code": code}, None)
    return {(index, r, c) for r in range(top, bottom + 1) for c in range(left, right + 1)}


def table_of(book: Workbook, index: int, box: Box) -> str:
    """The part of the table whose cells these are, if they're one's."""
    for kind, target, outside in relationships(book.package, book.sheets[index][1]).values():
        if kind == KINDS + "table" and not outside and book.package.has(target):
            where = corners(book.package.xml(target).get("ref") or "")
            if where and where[:2] == box[:2] and where[3] == box[3]:
                return target
    return ""


def grow(book: Workbook, index: int, box: Box) -> None:
    """A table takes in the column that was put beside it. `box` is the table as it was."""
    part = table_of(book, index, box)
    if not part:
        return
    raw = book.package.read(part)
    root = ET.fromstring(raw)
    top, left, bottom, right = corners(root.get("ref") or "") or box
    cells = Cells(book.sheet_root(index))
    name = headings(book, cells, top, left, right + 1)[-1]
    root.set("ref", named((top, left, bottom, right + 1)))
    buttons = root.find(q("autoFilter"))
    if buttons is not None and (where := corners(buttons.get("ref") or "")):
        buttons.set("ref", named((*where[:3], right + 1)))
    columns = root.find(q("tableColumns"))
    if columns is not None:
        numbers = [int(one.get("id") or 0) for one in columns]
        said = f'<tableColumn xmlns="{S}" id="{max([0, *numbers]) + 1}" name={quoteattr(name)}/>'
        columns.append(ET.fromstring(said))
        columns.set("count", str(len(columns)))
    book.package.put(part, serialize(raw, root, default=S))
    book.dirty.add(index)


def add_totals(book: Workbook, index: int, box: Box, does: dict[int, str]) -> set[Key]:
    """Gives a table the row below it as its total. `does` says what some of its columns do."""
    part = table_of(book, index, box)
    raw = book.package.read(part)
    root = ET.fromstring(raw)
    top, left, bottom, right = corners(root.get("ref") or "") or box
    if int(root.get("totalsRowCount") or 0):
        raise AppError("bad_input", "This table has a total already.", 422)
    cells, called = Cells(book.sheet_root(index)), root.get("displayName") or root.get("name") or ""
    root.set("ref", named((top, left, bottom + 1, right)))
    root.set("totalsRowCount", "1")
    root.attrib.pop("totalsRowShown", None)
    columns, typed = root.find(q("tableColumns")), set[Key]()
    for n, node in enumerate(columns if columns is not None else []):
        c, what = left + n, does.get(left + n, "")
        if what in TOTALS:
            node.set("totalsRowFunction", what)
            name = column(node.get("name") or "")
            total(cells, bottom + 1, c, f"SUBTOTAL({TOTALS[what]},{called}[{name}])")
        elif what:
            node.set("totalsRowLabel", what)
            book.write(cells.cell(bottom + 1, c), what)
        else:
            continue
        typed.add((index, bottom + 1, c))
    book.package.put(part, serialize(raw, root, default=S))
    book.dirty.add(index)
    return typed

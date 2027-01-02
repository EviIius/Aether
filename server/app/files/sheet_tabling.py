"""Making a table of an area, as Excel's "Format as Table" does: stripes, filter buttons, formulas
that name its columns. How tables are read and drawn is sheet_tables.py's business."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

from ..errors import AppError
from .ooxml import fit, related, relationships
from .ooxml import typed as typed_part
from .sheet_cells import CELL, S, q
from .sheet_grid import Box, Cells, named, part_of
from .sheet_tables import KINDS, corners
from .sheet_ways import filtered, merged, overlap

if TYPE_CHECKING:
    from .sheet import Workbook

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"
# What a totals row can say of a column, and the number SUBTOTAL has for it.
TOTALS = {"sum": 109, "average": 101, "count": 103, "countNums": 102, "min": 105, "max": 104}


def parts_of(book: Workbook) -> list[str]:
    names = {*book.package.infos, *book.package.changed}
    return [one for one in names if re.match(r"xl/tables/.+\.xml$", one) and book.package.has(one)]


def name_for(book: Workbook, wanted: str) -> str:
    """A name a table can have: one word that's no cell, and nobody else's."""
    bare = re.sub(r"\W+", "_", wanted, flags=re.ASCII).strip("_")
    if not bare or not bare[0].isalpha() or CELL.match(bare.upper()) or bare.upper() in ("R", "C"):
        bare = f"Table_{bare}".rstrip("_")
    taken = {name.casefold() for name in book.names()}
    for part in parts_of(book):
        root = book.package.xml(part)
        taken |= {(root.get(one) or "").casefold() for one in ("name", "displayName")}
    n, out = 1, bare
    while out.casefold() in taken:
        n += 1
        out = f"{bare}_{n}"
    return out[:250]


def make(
    book: Workbook,
    index: int,
    box: Box,
    name: str = "",
    style: str = "TableStyleMedium2",
    totals: dict[int, str] | None = None,
) -> str:
    """Makes a table whose first row is its heading. `totals` says for a last row that has them
    already what each of its columns does (sum, average…). Gives the table's name."""
    root = book.sheet_root(index)
    top, left, bottom, right = box
    if bottom <= top:
        raise AppError("bad_input", "A table needs a heading and a row below it.", 422)
    if any(overlap(box, one) for one in merged(root)):
        raise AppError("bad_input", f"{named(box)} has merged cells: take them apart first.", 422)
    for kind, target, outside in relationships(book.package, book.sheets[index][1]).values():
        if kind == KINDS + "table" and not outside:
            where = corners(book.package.xml(target).get("ref") or "")
            if where and overlap(where, box):
                raise AppError("bad_input", f"There's a table at {named(where)} already.", 422)
    buttons = root.find(q("autoFilter"))
    where = corners(buttons.get("ref") or "") if buttons is not None else None
    if where and overlap(where, box):  # It has its own.
        filtered(book, index, None)
    cells = Cells(root)
    heads = headings(book, cells, top, left, right)
    numbers = [int(book.package.xml(part).get("id") or 0) for part in parts_of(book)]
    number = max([0, *numbers]) + 1
    called = name_for(book, name or book.sheets[index][0])
    ends = bottom - (1 if totals else 0)
    columns = []
    for n, head in enumerate(heads):
        said = f'<tableColumn id="{n + 1}" name={quoteattr(head)}'
        does = (totals or {}).get(left + n, "")
        if does in TOTALS:
            said += f' totalsRowFunction="{does}"'
            total(cells, bottom, left + n, f"SUBTOTAL({TOTALS[does]},{called}[{column(head)}])")
        elif does:
            said += f" totalsRowLabel={quoteattr(does)}"
        columns.append(said + "/>")
    said = 'totalsRowCount="1"' if totals else 'totalsRowShown="0"'
    text = (
        f'<table xmlns="{S}" id="{number}" name="{called}" displayName="{called}" '
        f'ref="{named(box)}" {said}><autoFilter ref="{named((top, left, ends, right))}"/>'
        f'<tableColumns count="{len(columns)}">{"".join(columns)}</tableColumns>'
        f'<tableStyleInfo name="{style}" showFirstColumn="0" showLastColumn="0" '
        'showRowStripes="1" showColumnStripes="0"/></table>'
    )
    n = 1
    while book.package.has(f"xl/tables/table{n}.xml"):
        n += 1
    part = f"xl/tables/table{n}.xml"
    book.package.put(part, text.encode())
    typed_part(book.package, part, KIND)
    ident = related(book.package, book.sheets[index][1], f"/{part}", KINDS + "table")
    listed = part_of(root, "tableParts")
    ET.SubElement(listed, q("tablePart"), {f"{{{R}}}id": ident})
    listed.set("count", str(len(listed)))
    return called


def column(head: str) -> str:
    """A column's name as it stands in a formula."""
    return re.sub(r"(['\[\]#])", r"'\1", head)


def total(cells: Cells, r: int, c: int, formula: str) -> None:
    cell = cells.cell(r, c)
    for child in list(cell):
        cell.remove(child)
    cell.attrib.pop("t", None)
    ET.SubElement(cell, q("f")).text = formula


def headings(book: Workbook, cells: Cells, r: int, left: int, right: int) -> list[str]:
    """What the columns are called. Excel wants them as words, all different, and the same in the
    cells."""
    out: list[str] = []
    for c in range(left, right + 1):
        cell = cells.cell(r, c)
        value = book.calculable(cell, {}).value
        plain = isinstance(value, str) and cell.find(q("f")) is None
        said = fit(str(value)).strip() if isinstance(value, str) else book.seen(cell)
        said = said or f"Column{c - left + 1}"
        n, name = 1, said
        while name.casefold() in {one.casefold() for one in out}:
            n += 1
            name = f"{said}{n}"
        if not plain or name != value:
            book.write(cell, name)
        out.append(name.replace("\n", "_x000a_") if "\n" in name else name)
    return out

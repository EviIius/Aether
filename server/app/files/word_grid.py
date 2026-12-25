"""The cells of a Word table, put as the page has them now: rows and columns that came look like
those they were put beside, and cells over several of them go on being that. A new table is made
the same way, out of cells that are all new."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import number
from .word_dress import put
from .word_looks import q, val
from .word_tables import cells_of, rows_of
from .word_usual import made

MOST_ROWS, MOST_COLUMNS = 1000, 63  # Word itself has no more columns.
# The order Word requires inside w:tcPr (CT_TcPr).
TCPR_ORDER = [
    "cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd", "noWrap", "tcMar",
    "textDirection", "tcFitText", "vAlign", "hideMark", "headers", "cellIns", "cellDel",
    "cellMerge", "tcPrChange",
]  # fmt: skip
# What a new row doesn't take from the one it's like: that's said of one row only.
ONCE = {q(tag) for tag in ("tblHeader", "ins", "del", "trPrChange", "cnfStyle")}
# And a new cell not from the other.
OWN = {
    q(tag)
    for tag in (
        "gridSpan", "hMerge", "vMerge", "cellIns", "cellDel", "cellMerge", "tcPrChange",
    )
}  # fmt: skip


@dataclass
class Over:
    """A cell that goes on in the rows below: how many more, and those it had there."""

    cell: ET.Element
    left: int
    span: int
    below: list[ET.Element] = field(default_factory=list)


class Grids:
    """The tables of one document by their names: "t3" is the fourth in it, "t3.0.1" the second
    cell of its first row. `paragraph` makes one that's like another."""

    def __init__(self, tables: dict[str, ET.Element],
                 paragraph: Callable[[ET.Element | None], ET.Element]) -> None:  # fmt: skip
        self.tables, self.paragraph = tables, paragraph
        self.rows: dict[str, ET.Element] = {}
        self.cells: dict[str, ET.Element] = {}
        self.below: dict[ET.Element, list[ET.Element]] = {}
        # New cells, whose first paragraph only stands there until there's another.
        self.bare: dict[ET.Element, ET.Element] = {}
        for name, table in tables.items():
            above: dict[int, ET.Element] = {}
            for at, row in enumerate(rows_of(table)):
                self.rows[f"{name}.{at}"] = row
                now: dict[int, ET.Element] = {}
                column = start_of(row)
                for index, cell in enumerate(cells_of(row)):
                    self.cells[f"{name}.{at}.{index}"] = cell
                    merge = said(cell, "vMerge")
                    if merge is not None and val(merge) != "restart" and column in above:
                        self.below.setdefault(above[column], []).append(cell)
                        now[column] = above[column]
                    elif merge is not None:
                        now[column] = cell
                    column += span_of(cell)
                above = now

    def table(self, name: str) -> ET.Element:
        found = self.tables.get(name)
        if found is None:
            raise AppError("file_changed", "The document changed since it was opened.", 409)
        if not simple(found):
            raise AppError("paragraph_locked", "This table can only be changed in Word.", 422)
        return found

    def lay(self, table: ET.Element, op: dict[str, Any]) -> dict[str, ET.Element]:
        """Gives a table the rows and cells that are asked for, and says which ones are new."""
        lines, widths = op.get("rows"), op.get("widths")
        if not isinstance(lines, list) or not 1 <= len(lines) <= MOST_ROWS:
            raise AppError("bad_input", "A table has between 1 and 1,000 rows.", 422)
        wide = [min(1584.0, max(0.5, float(one))) for one in widths or ()][:MOST_COLUMNS]
        fresh: dict[str, ET.Element] = {}
        over: dict[int, Over] = {}
        rows: list[ET.Element] = []
        for line in lines:
            row = self.row(line)
            rows.append(row)
            self.fill(row, line.get("cells") or [], over, wide, fresh)
        first = next((n for n, one in enumerate(table) if one.tag == q("tr")), len(table))
        for one in table.findall(q("tr")):
            table.remove(one)
        for n, row in enumerate(rows):
            table.insert(first + n, row)
        if wide:
            ruled(table, wide)
        return fresh

    def row(self, line: dict[str, Any]) -> ET.Element:
        if known := line.get("is"):
            return self.known(self.rows, str(known))
        row = ET.Element(q("tr"))
        like = self.rows.get(str(line.get("like") or ""))
        for props in like.findall(q("trPr")) if like is not None else ():
            kept = copy.deepcopy(props)
            for child in [child for child in kept if child.tag in ONCE]:
                kept.remove(child)
            if len(kept):
                row.append(kept)
        return row

    @staticmethod
    def known(held: dict[str, ET.Element], name: str) -> ET.Element:
        if name not in held:
            raise AppError("file_changed", "The document changed since it was opened.", 409)
        return held[name]

    def fill(self, row: ET.Element, asked: list[dict[str, Any]], over: dict[int, Over],
             wide: list[float], fresh: dict[str, ET.Element]) -> None:  # fmt: skip
        """Puts the cells of a row in it, and those that only go on from above."""
        placed: list[ET.Element] = []
        waiting = list(asked)
        column = start_of(row)

        def put_in(cell: ET.Element, span: int, merge: str) -> None:
            nonlocal column
            shape(cell, span, merge, wide[column : column + span])
            placed.append(cell)
            column += span

        while waiting or column in over:
            at = column
            if (above := over.get(at)) is not None:
                put_in(self.goes_on(above), above.span, "continue")
                above.left -= 1
                if not above.left:
                    del over[at]
                continue
            item = waiting.pop(0)
            span = min(MOST_COLUMNS, max(1, int(item.get("span") or 1)))
            down = min(MOST_ROWS, max(1, int(item.get("down") or 1)))
            if known := item.get("is"):
                cell = self.known(self.cells, str(known))
            else:
                cell = self.cell(self.cells.get(str(item.get("like") or "")))
                fresh[str(item.get("id") or "")] = cell
            if down > 1:
                over[at] = Over(cell, down - 1, span, list(self.below.get(cell, ())))
            put_in(cell, span, "restart" if down > 1 else "")
            if column > MOST_COLUMNS:
                raise AppError("bad_input", "A table has 63 columns at most.", 422)
        for old in row.findall(q("tc")):
            row.remove(old)
        row.extend(placed)

    def cell(self, like: ET.Element | None) -> ET.Element:
        """An empty cell that looks like another, and so will what's typed into it."""
        cell = ET.Element(q("tc"))
        props = like.find(q("tcPr")) if like is not None else None
        kept = copy.deepcopy(props) if props is not None else ET.Element(q("tcPr"))
        for child in [child for child in kept if child.tag in OWN]:
            kept.remove(child)
        cell.append(kept)
        first = like.find(q("p")) if like is not None else None
        bare = self.paragraph(first)
        cell.append(bare)
        self.bare[cell] = bare
        return cell

    def enter(self, cell: ET.Element, first: ET.Element,
              parents: dict[ET.Element, ET.Element]) -> None:  # fmt: skip
        """Puts the first paragraph of its own into a new cell."""
        if (bare := self.bare.pop(cell, None)) is None:
            raise AppError("bad_input", "That isn't a new cell.", 422)
        cell.remove(bare)
        cell.append(first)
        parents[first] = cell

    def goes_on(self, above: Over) -> ET.Element:
        """What stands in the next row for a cell that goes on there."""
        if above.below:
            return above.below.pop(0)
        cell = self.cell(above.cell)
        self.bare.pop(cell)
        return cell


# What another table doesn't take from the one it's like: where that floats, and what it's called.
ALONE = {
    q(tag)
    for tag in (
        "tblpPr", "tblOverlap", "tblCaption", "tblDescription", "tblPrChange", "tblW",
    )
}  # fmt: skip
TBLPR_ORDER = [
    "tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize",
    "tblW", "jc", "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar",
    "tblLook", "tblCaption", "tblDescription", "tblPrChange",
]  # fmt: skip
SHOWS = {
    "val": "04A0", "firstRow": "1", "lastRow": "0", "firstColumn": "1", "lastColumn": "0",
    "noHBand": "0", "noVBand": "1",
}  # fmt: skip


def new_table(like: ET.Element | None, style: Callable[[], str]) -> ET.Element:
    """A table without anything in it yet: as another is, or of a style."""
    table = ET.Element(q("tbl"))
    props = like.find(q("tblPr")) if like is not None else None
    kept = copy.deepcopy(props) if props is not None else ET.Element(q("tblPr"))
    for child in [child for child in kept if child.tag in ALONE]:
        kept.remove(child)
    if props is None:
        put(kept, made("tblStyle", val=style()), TBLPR_ORDER)
        put(kept, made("tblLook", **SHOWS), TBLPR_ORDER)
    put(kept, made("tblW", w="0", type="dxa"), TBLPR_ORDER)
    table.append(kept)
    return table


def simple(table: ET.Element) -> bool:
    """Whether a table's rows and cells can be put in another order: not when some of them are in
    a control, or came in tracked changes."""
    direct = table.findall(q("tr"))
    return direct == rows_of(table) and all(
        row.findall(q("tc")) == cells_of(row)
        and said(row, "ins") is None
        and said(row, "del") is None
        for row in direct
    )


def said(node: ET.Element, name: str) -> ET.Element | None:
    """What a cell or a row says of itself."""
    return node.find(f"{q('tcPr' if node.tag == q('tc') else 'trPr')}/{q(name)}")


def span_of(cell: ET.Element) -> int:
    return max(1, int(number(val(said(cell, "gridSpan")), 1)))


def start_of(row: ET.Element) -> int:
    return max(0, int(number(val(said(row, "gridBefore")))))


def shape(cell: ET.Element, span: int, merge: str, wide: list[float]) -> None:
    """How many columns a cell has, whether it goes on below, and how wide that is."""
    props = cell.find(q("tcPr"))
    if props is None:
        props = ET.Element(q("tcPr"))
        cell.insert(0, props)
    for old in props.findall(q("gridSpan")) + props.findall(q("vMerge")):
        props.remove(old)
    if wide:
        put(props, made("tcW", w=str(round(sum(wide) * 20)), type="dxa"), TCPR_ORDER)
    if span > 1:
        put(props, made("gridSpan", val=str(span)), TCPR_ORDER)
    if merge:
        put(props, made("vMerge", val=merge), TCPR_ORDER)


def ruled(table: ET.Element, wide: list[float]) -> None:
    """The columns of a table."""
    grid = table.find(q("tblGrid"))
    if grid is None:
        grid = ET.Element(q("tblGrid"))
        props = table.find(q("tblPr"))
        table.insert(0 if props is None else list(table).index(props) + 1, grid)
    for old in grid.findall(q("gridCol")):
        grid.remove(old)
    for n, one in enumerate(wide):
        grid.insert(n, made("gridCol", w=str(round(one * 20))))
    # A share of the page's width would be that of other columns now.
    size = table.find(f"{q('tblPr')}/{q('tblW')}")
    if size is not None and val(size, "type") not in ("auto", "nil"):
        size.set(q("w"), str(round(sum(wide) * 20)))
        size.set(q("type"), "dxa")

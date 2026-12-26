"""The rows, columns and cells of a table on a slide, put as the page has them now. Rows and columns
that came look like those they were put beside, and cells over several of them go on being that. A
new table is made the same way, out of cells that are all new.

A cell that was there is called by its row and its column ("2.0" is the first one of the third row).
Every row has as many cells as there are columns: those that another one lies over are there too,
and say so."""

from __future__ import annotations

import copy
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import EMU, A, R, a, local, number
from .slide_model import P, p
from .slide_writing import changed, drop, first_props

MOST_ROWS, MOST_COLUMNS = 500, 75
LARGEST = 4032.0  # Points: as wide and as high as a slide can be.
JOINED = ("gridSpan", "rowSpan", "hMerge", "vMerge")
FRAME = (
    f'<p:graphicFrame xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"><p:nvGraphicFramePr><p:cNvPr/>'
    '<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/>'
    '</p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></p:xfrm><a:graphic>'
    f'<a:graphicData uri="{A.rpartition("/")[0]}/table"><a:tbl><a:tblPr firstRow="1" bandRow="1">'
    "<a:tableStyleId>{style}</a:tableStyleId></a:tblPr><a:tblGrid/></a:tbl></a:graphicData>"
    "</a:graphic></p:graphicFrame>"
)


def framed(style: str) -> ET.Element:
    """A new table without rows and columns yet, in one of the deck's styles."""
    return ET.fromstring(FRAME.replace("{style}", style))


@dataclass
class Over:
    """A cell that goes on in the rows below: which row of it comes next, and how many it has."""

    cell: ET.Element
    span: int
    down: int
    row: int = 1


class Grid:
    """`fresh` are the new cells once the table is laid, by the names the page gave them."""

    def __init__(self, table: ET.Element) -> None:
        self.table = table
        self.rows = table.findall(a("tr"))
        self.columns = table.findall(f"{a('tblGrid')}/{a('gridCol')}")
        self.cells: dict[str, ET.Element] = {}
        self.fresh: dict[str, ET.Element] = {}
        for r, row in enumerate(self.rows):
            for c, cell in enumerate(row.findall(a("tc"))):
                self.cells[f"{r}.{c}"] = cell
        # The cells that lie under others, by how far they are from where those begin.
        self.under: dict[ET.Element, dict[tuple[int, int], ET.Element]] = {}
        for r, row in enumerate(self.rows):
            for c, cell in enumerate(row.findall(a("tc"))):
                span, down = (int(number(cell.get(key), 1)) for key in ("gridSpan", "rowSpan"))
                if (span > 1 or down > 1) and not cell.get("hMerge") and not cell.get("vMerge"):
                    self.under[cell] = {
                        (y, x): self.cells[f"{r + y}.{c + x}"]
                        for y in range(down)
                        for x in range(span)
                        if (y or x) and f"{r + y}.{c + x}" in self.cells
                    }

    def lay(self, said: dict[str, Any]) -> tuple[float, float]:
        """Gives the table the rows, columns and cells that are asked for, and says how wide and how
        high it is."""
        lines, across = said.get("rows"), said.get("cols")
        if not isinstance(lines, list) or not 1 <= len(lines) <= MOST_ROWS:
            raise AppError("bad_input", f"A table has between 1 and {MOST_ROWS} rows.", 422)
        if not isinstance(across, list) or not 1 <= len(across) <= MOST_COLUMNS:
            raise AppError("bad_input", f"A table has between 1 and {MOST_COLUMNS} columns.", 422)
        columns = [self.column(one) for one in across]
        over: dict[int, Over] = {}
        rows = [self.row(one, len(columns), over) for one in lines]
        if over:
            raise changed()
        holder = self.table.find(a("tblGrid"))
        if holder is None:
            holder = ET.Element(a("tblGrid"))
            self.table.insert(len(self.table.findall(a("tblPr"))), holder)
        for old in holder.findall(a("gridCol")):
            holder.remove(old)
        for old in self.table.findall(a("tr")):
            self.table.remove(old)
        for at, one in enumerate(columns):
            holder.insert(at, one)
        first = list(self.table).index(holder) + 1
        for at, one in enumerate(rows):
            self.table.insert(first + at, one)
        wide, high = (
            sum(number(one.get(key)) for one in some) / EMU
            for some, key in ((columns, "w"), (rows, "h"))
        )
        return wide, high

    def column(self, said: dict[str, Any]) -> ET.Element:
        node = self.like(self.columns, said, "gridCol")
        node.set("w", size(said.get("w")))
        return node

    def row(self, said: dict[str, Any], across: int, over: dict[int, Over]) -> ET.Element:
        row = self.like(self.rows, said, "tr")
        for old in row.findall(a("tc")):
            row.remove(old)
        row.set("h", size(said.get("h")))
        waiting = list(said.get("cells") or [])
        placed: list[ET.Element] = []
        while len(placed) < across:
            at = len(placed)
            if above := over.get(at):
                placed += self.beneath(above.cell, above.span, above.down, above.row)
                above.row += 1
                if above.row == above.down:
                    del over[at]
                continue
            if not waiting:  # Some programs write rows that end before the table does.
                placed.append(another(None))
                continue
            item = waiting.pop(0)
            span = min(across - at, max(1, int(item.get("span") or 1)))
            down = min(MOST_ROWS, max(1, int(item.get("down") or 1)))
            cell = self.cell(item)
            for key in JOINED:
                cell.attrib.pop(key, None)
            for key, many in (("gridSpan", span), ("rowSpan", down)):
                if many > 1:
                    cell.set(key, str(many))
            placed += [cell, *self.beneath(cell, span, down, 0)]
            if down > 1:
                over[at] = Over(cell, span, down)
        if waiting or len(placed) != across:
            raise changed()
        for at, cell in enumerate(placed):
            row.insert(at, cell)
        return row

    @staticmethod
    def like(held: list[ET.Element], said: dict[str, Any], tag: str) -> ET.Element:
        """A row or a column that was there, or a new one like it."""

        def there(at: object) -> ET.Element | None:
            if at is None:
                return None
            if not isinstance(at, int) or not 0 <= at < len(held):
                raise changed()
            return held[at]

        if (known := there(said.get("is"))) is not None:
            return known
        node, like = ET.Element(a(tag)), there(said.get("like"))
        for more in like.findall(a("extLst")) if like is not None else ():
            node.append(copy.deepcopy(more))
        for one in node.iter():  # PowerPoint wants these to be unlike any other.
            if local(one) in ("rowId", "colId"):
                one.set("val", str(secrets.randbelow(2**32)))
        return node

    def cell(self, said: dict[str, Any]) -> ET.Element:
        if known := said.get("is"):
            if str(known) not in self.cells:
                raise changed()
            return self.cells[str(known)]
        name = str(said.get("id") or "")
        if not name.startswith("+") or name in self.fresh:
            raise changed()
        cell = self.fresh[name] = another(self.cells.get(str(said.get("like") or "")))
        return cell

    def beneath(self, cell: ET.Element, span: int, down: int, row: int) -> Iterator[ET.Element]:
        """What stands in one of the rows of a cell for the columns it lies over there."""
        held = self.under.get(cell, {})
        for at in range(0 if row else 1, span):
            found = held.get((row, at))
            one = another(cell) if found is None else found
            for key in JOINED:
                one.attrib.pop(key, None)
            if at:
                one.set("hMerge", "1")
            elif span > 1:
                one.set("gridSpan", str(span))
            if row:
                one.set("vMerge", "1")
            elif down > 1:
                one.set("rowSpan", str(down))
            yield one


def size(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= LARGEST:
        raise AppError("bad_input", "A table can't be of that size.", 422)
    return str(round(value * EMU))


def another(like: ET.Element | None) -> ET.Element:
    """An empty cell that looks like another one, and so will what's typed into it."""
    cell, words = ET.Element(a("tc")), ET.Element(a("txBody"))
    cell.append(words)
    was = like.find(a("txBody")) if like is not None else None
    for tag in ("bodyPr", "lstStyle"):
        kept = was.find(a(tag)) if was is not None else None
        words.append(copy.deepcopy(kept) if kept is not None else ET.Element(a(tag)))
    line, first = ET.SubElement(words, a("p")), was.find(a("p")) if was is not None else None
    end = None
    if first is not None:
        if (props := first.find(a("pPr"))) is not None:
            line.append(copy.deepcopy(props))
        end = first_props(first)
    if end is None:
        end = ET.Element(a("rPr"), {"lang": "en-US", "dirty": "0"})
    drop(end, "hlinkClick", "hlinkMouseOver")
    end.tag = a("endParaRPr")
    line.append(end)
    own = like.find(a("tcPr")) if like is not None else None
    cell.append(copy.deepcopy(own) if own is not None else ET.Element(a("tcPr")))
    return cell


def table_in(node: ET.Element) -> ET.Element | None:
    """The table of something on a slide, if that's one."""
    if node.tag != p("graphicFrame"):
        return None
    return next(node.iter(a("tbl")), None)

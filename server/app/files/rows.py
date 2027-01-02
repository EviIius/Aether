"""Rows and columns that come into a sheet or go from it, with everything that names cells by
their place moved along: formulas on every sheet, names, tables, rules, merged cells, charts,
pictures and notes. A new row looks like the one it comes after."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from ..errors import AppError
from .calc import Key
from .formula import REF_LOST, Grow, Shift, area, letters
from .ooxml import relationships, serialize, unprefixed
from .sheet_cells import position, q

if TYPE_CHECKING:
    from .sheet import Workbook

KIND = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
CHART = "http://schemas.openxmlformats.org/drawingml/2006/chart"
XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
XM = "http://schemas.microsoft.com/office/excel/2006/main"
MOST = 1000


def move(book: Workbook, index: int, shift: Shift) -> set[Key]:
    """Carry it out on the sheet `index`. Gives the formulas whose ranges got longer or
    shorter, by where they stand afterwards."""
    if not 0 < abs(shift.count) <= MOST:
        raise AppError("bad_input", f"Up to {MOST:,} rows at a time.", 422)
    name = book.sheets[index][0]
    parts = {kind: target for kind, target in related(book, book.sheets[index][1])}
    if "pivotTable" in parts:
        raise AppError(
            "sheet_locked", "This sheet has a pivot table. Add or remove rows in Excel.", 422
        )
    hit: set[Key] = set()
    for number, (own, _, _) in enumerate(book.sheets):
        root = book.sheet_root(number)
        if number != index and not mentions(root, name):
            continue
        book.unshare(number)
        book.dirty.add(number)
        for r, c, cell in cells(root):
            formula = cell.find(q("f"))
            if formula is None or not formula.text:
                continue
            below = number == index and (r if shift.rows else c) >= shift.at
            grow: Grow = "both" if below else ""  # A total takes in what's added above it.
            formula.text, differs = shift.formula(formula.text, name, own, grow)
            if formula.get("ref") and number == index:
                formula.set("ref", shift.reference(formula.get("ref") or ""))
            row, col = shift.place(r) if shift.rows else r, c if shift.rows else shift.place(c)
            place = (row, col) if number == index else (r, c)
            if differs and place[0] is not None and place[1] is not None:
                hit.add((number, place[0], place[1]))
        rules(root, shift, name, own, number == index)
    grid(book.sheet_root(index), shift)
    names(book, shift, name)
    for kind, target in related(book, book.sheets[index][1]):
        if kind == "table":
            table(book, target, shift)
        elif kind == "comments" or kind.endswith("threadedComment"):
            notes(book, target, shift)
        elif kind == "vmlDrawing":
            boxes(book, target, shift)
        elif kind == "drawing":
            pictures(book, target, shift)
    charts(book, shift, name)
    lists(book, shift, name)
    return hit


def mentions(root: ET.Element, sheet: str) -> bool:
    """Whether anything on a sheet names another one."""
    tags = (q("f"), q("formula"), q("formula1"), q("formula2"), q("f", XM))
    wanted = sheet.casefold().replace("'", "''")
    return any(node.tag in tags and wanted in (node.text or "").casefold() for node in root.iter())


def related(book: Workbook, part: str) -> list[tuple[str, str]]:
    return [
        (kind.rsplit("/", 1)[-1], target)
        for kind, target, external in relationships(book.package, part).values()
        if not external and book.package.has(target)
    ]


def cells(root: ET.Element) -> Iterator[tuple[int, int, ET.Element]]:
    data = root.find(q("sheetData"))
    for row in data if data is not None else []:
        for cell in row.findall(q("c")):
            r, c = position(cell.get("r") or "")
            yield r, c, cell


def grid(root: ET.Element, shift: Shift) -> None:
    """The cells themselves, with their sizes."""
    data = root.find(q("sheetData"))
    if data is None:
        return
    if shift.rows:
        there = {int(row.get("r") or 0) - 1: row for row in data}
        model = pattern(there, shift.at)
        for number, row in there.items():
            place = shift.place(number)
            if place is None:
                data.remove(row)
            elif place != number:
                renumber(row, place)
        if shift.count > 0 and model is not None:
            fresh = [blank(model, shift.at + step) for step in range(shift.count)]
            at = next(
                (n for n, row in enumerate(data) if int(row.get("r") or 0) > shift.at), len(data)
            )
            for step, row in enumerate(fresh):
                data.insert(at + step, row)
        return
    for row in data:
        found = {}
        for cell in row.findall(q("c")):
            found[place_of(cell)] = cell
        row.attrib.pop("spans", None)
        beside = found.get(shift.at - 1)
        if beside is None:
            beside = found.get(shift.at)
        for column, cell in found.items():
            place = shift.place(column)
            if place is None:
                row.remove(cell)
            else:
                cell.set("r", f"{letters(place)}{row.get('r')}")
        if shift.count > 0 and beside is not None and beside.get("s"):
            at = next(
                (
                    n
                    for n, cell in enumerate(row)
                    if cell.tag == q("c") and place_of(cell) >= shift.at
                ),
                len(row),
            )
            for step in range(shift.count):
                ref = f"{letters(shift.at + step)}{row.get('r')}"
                row.insert(at + step, ET.Element(q("c"), {"r": ref, "s": beside.get("s") or "0"}))
    widths(root, shift)


def place_of(cell: ET.Element) -> int:
    return position(cell.get("r") or "")[1]


def pattern(rows: dict[int, ET.Element], at: int) -> ET.Element | None:
    """The row a new one looks like: the one above, unless that's the header."""

    def filled(number: int) -> bool:
        row = rows.get(number)
        return row is not None and any(len(cell) for cell in row.findall(q("c")))

    if filled(at - 1) and (filled(at - 2) or not filled(at)):
        return rows[at - 1]
    return rows.get(at) if filled(at) else rows.get(at - 1)


def renumber(row: ET.Element, place: int) -> None:
    row.set("r", str(place + 1))
    for cell in row.findall(q("c")):
        cell.set("r", f"{letters(place_of(cell))}{place + 1}")


def blank(model: ET.Element, place: int) -> ET.Element:
    """A row that looks like another, with nothing in it."""
    kept = {
        k: v for k, v in model.attrib.items() if k in ("s", "customFormat", "ht", "customHeight")
    }
    row = ET.Element(q("row"), {"r": str(place + 1), **kept})
    for cell in model.findall(q("c")):
        if cell.get("s"):
            ref = f"{letters(place_of(cell))}{place + 1}"
            ET.SubElement(row, q("c"), {"r": ref, "s": cell.get("s") or "0"})
    return row


def widths(root: ET.Element, shift: Shift) -> None:
    holder = root.find(q("cols"))
    if holder is None:
        return
    for col in list(holder):
        found = shift.span(int(col.get("min") or 1) - 1, int(col.get("max") or 1) - 1)
        beside = shift.count > 0 and int(col.get("max") or 1) == shift.at
        if found is None:
            holder.remove(col)
            continue
        col.set("min", str(found[0] + 1))
        col.set("max", str(min(found[1] + 1 + (shift.count if beside else 0), 16_384)))
    if not len(holder):
        root.remove(holder)


def rules(root: ET.Element, shift: Shift, name: str, own: str, here: bool) -> None:
    """Merged cells, colour rules, lists to pick from, links, filters and breaks."""
    if here:
        for holder_tag, tag in (("mergeCells", "mergeCell"), ("hyperlinks", "hyperlink")):
            holder = root.find(q(holder_tag))
            for item in list(holder) if holder is not None else []:
                ref = shift.reference(item.get("ref") or "")
                single = tag == "mergeCell" and len(set(ref.split(":"))) < 2
                if ref == REF_LOST or single:
                    holder.remove(item)  # type: ignore[union-attr]
                else:
                    item.set("ref", ref)
            if holder is not None:
                if not len(holder):
                    root.remove(holder)
                elif holder.get("count"):
                    holder.set("count", str(len(holder)))
        for node in (root.find(q("autoFilter")), root.find(f"{q('autoFilter')}/{q('sortState')}")):
            if node is not None and node.get("ref"):
                ref = shift.reference(node.get("ref") or "", "end")
                if ref != REF_LOST:
                    node.set("ref", ref)
        breaks = root.find(q("rowBreaks" if shift.rows else "colBreaks"))
        for item in breaks if breaks is not None else []:
            place = shift.place(int(item.get("id") or 0) - 1)
            if place is not None:
                item.set("id", str(place + 1))
    parents = {child: parent for parent in root.iter() for child in parent}
    for node in list(root.iter()):
        if here and node.get("sqref") is not None and node.tag != q("selection"):
            kept = shift.places(node.get("sqref") or "")
            if kept:
                node.set("sqref", kept)
            elif node in parents:
                parents[node].remove(node)
        if here and node.tag == q("sqref", XM) and node.text:
            node.text = shift.places(node.text) or node.text
        elif node.text and node.tag in (q("formula"), q("formula1"), q("formula2"), q("f", XM)):
            node.text, _ = shift.formula(node.text, name, own, "both" if here else "")
    listing = root.find(q("dataValidations"))
    if listing is not None and here:
        if len(listing):
            listing.set("count", str(len(listing)))
        else:
            root.remove(listing)


def names(book: Workbook, shift: Shift, sheet: str) -> None:
    for node in book.root.findall(f"{q('definedNames')}/{q('definedName')}"):
        if node.text:
            node.text, _ = shift.formula(node.text, sheet, "\0", "both")


def table(book: Workbook, part: str, shift: Shift) -> None:
    def change(root: ET.Element) -> None:
        start, end = area(root.get("ref") or "A1")
        ends: Grow = "" if int(root.get("totalsRowCount") or 0) else "end"
        ref = shift.reference(root.get("ref") or "A1", ends)
        fits = ref != REF_LOST
        if fits and shift.rows:
            first, last = area(ref)
            header = start.row is None or shift.place(start.row) is not None
            fits = header and (last.row or 0) - (first.row or 0) >= 1
        elif fits:  # Its columns have names, which only Excel keeps right.
            first, last = area(ref)
            fits = (last.col or 0) - (first.col or 0) == (end.col or 0) - (start.col or 0)
        if not fits:
            raise AppError("sheet_locked", "That part of the table can only go in Excel.", 422)
        root.set("ref", ref)
        for node in root.iter():
            if node is not root and node.get("ref"):
                node.set("ref", shift.reference(node.get("ref") or "", "end"))

    rewrite(book, part, change)


def notes(book: Workbook, part: str, shift: Shift) -> None:
    def change(root: ET.Element) -> None:
        for holder in root.iter():
            for item in list(holder):
                if item.get("ref"):
                    ref = shift.reference(item.get("ref") or "")
                    if ref == REF_LOST:
                        holder.remove(item)
                    else:
                        item.set("ref", ref)

    rewrite(book, part, change)


def boxes(book: Workbook, part: str, shift: Shift) -> None:
    """The yellow boxes of old-style notes (VML, which isn't always tidy XML)."""
    text = book.package.read(part).decode("utf-8", errors="replace")
    tag = "Row" if shift.rows else "Column"

    def one(match: re.Match[str]) -> str:
        shape = match.group(0)
        found = re.search(rf"<x:{tag}>\s*(\d+)\s*</x:{tag}>", shape)
        if found is None:
            return shape
        place = shift.place(int(found[1]))
        if place is None:
            return ""
        by = place - int(found[1])

        def anchor(inner: re.Match[str]) -> str:
            sides = [int(side) for side in inner[1].split(",")]
            for index in (2, 6) if shift.rows else (0, 4):
                sides[index] = max(0, sides[index] + by)
            return "<x:Anchor>" + ", ".join(map(str, sides)) + "</x:Anchor>"

        shape = shape.replace(found[0], f"<x:{tag}>{place}</x:{tag}>")
        return re.sub(r"<x:Anchor>\s*([\d,\s]+?)\s*</x:Anchor>", anchor, shape)

    moved = re.sub(r"<v:shape\s.*?</v:shape>", one, text, flags=re.S)
    book.package.put(part, moved.encode("utf-8"))


def pictures(book: Workbook, part: str, shift: Shift) -> None:
    def change(root: ET.Element) -> None:
        for corner in (*root.iter(q("from", XDR)), *root.iter(q("to", XDR))):
            node = corner.find(q("row" if shift.rows else "col", XDR))
            if node is not None and node.text:
                place = shift.place(int(node.text))
                node.text = str(shift.at if place is None else place)

    rewrite(book, part, change)


def charts(book: Workbook, shift: Shift, sheet: str) -> None:
    """What charts draw, on whichever sheet they stand."""
    for part in [*book.package.infos, *book.package.changed]:
        if re.match(r"xl/charts/chart\d+\.xml$", part) and book.package.has(part):

            def change(root: ET.Element) -> None:
                for node in root.iter(q("f", CHART)):
                    if node.text:
                        node.text, _ = shift.formula(node.text, sheet, "\0", "both")

            rewrite(book, part, change)


def lists(book: Workbook, shift: Shift, sheet: str) -> None:
    """Where the lists are that pivot tables are made of."""
    for part in [*book.package.infos, *book.package.changed]:
        if "pivotCacheDefinition" in part and book.package.has(part) and part.endswith(".xml"):

            def change(root: ET.Element) -> None:
                for node in root.iter(q("worksheetSource")):
                    ref = node.get("ref")
                    if ref and (node.get("sheet") or "").casefold() == sheet.casefold():
                        moved = shift.reference(ref)
                        if moved and REF_LOST not in moved:
                            node.set("ref", moved)

            rewrite(book, part, change)


def rewrite(book: Workbook, part: str, change: Callable[[ET.Element], None]) -> None:
    raw = book.package.read(part)
    root = ET.fromstring(raw)
    before = copy.deepcopy(root)
    change(root)
    if ET.tostring(before) != ET.tostring(root):
        book.package.put(part, serialize(raw, root, unprefixed(raw)))

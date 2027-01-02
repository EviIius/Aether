"""How a sheet is looked at and worked with, written into its XML: headings that stay in view,
merged cells, filter buttons, the grid, lists to choose from."""

from __future__ import annotations

from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from ..errors import AppError
from .sheet_cells import q
from .sheet_grid import Box, fixed, named, part_of, put_in, quoted
from .sheet_tables import corners

if TYPE_CHECKING:
    from .sheet import Workbook

FILTERED = "_xlnm._FilterDatabase"
NAMES_BEFORE = (
    "fileVersion", "fileSharing", "workbookPr", "workbookProtection", "bookViews", "sheets",
    "functionGroups", "externalReferences",
)  # fmt: skip


def overlap(a: Box, b: Box) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def view_of(root: ET.Element) -> ET.Element:
    """How the sheet's main window shows it."""
    views = part_of(root, "sheetViews")
    found = views.find(q("sheetView"))
    if found is None:
        found = ET.SubElement(views, q("sheetView"), {"workbookViewId": "0"})
    return found


def freeze(root: ET.Element, rows: int, cols: int) -> None:
    """The first rows and columns stay in view. With none of both, everything moves again."""
    view = view_of(root)
    for old in view.findall(q("pane")):
        view.remove(old)
    for old in view.findall(q("selection")):  # They name the panes that were there.
        view.remove(old)
    view.attrib.pop("topLeftCell", None)
    if not rows and not cols:
        return
    from .formula import letters

    pane = "bottomRight" if rows and cols else "bottomLeft" if rows else "topRight"
    said = {"xSplit": str(cols)} if cols else {}
    said |= {"ySplit": str(rows)} if rows else {}
    first = f"{letters(cols)}{rows + 1}"
    said |= {"topLeftCell": first, "activePane": pane, "state": "frozen"}
    view.insert(0, ET.Element(q("pane"), said))
    view.insert(1, ET.Element(q("selection"), {"pane": pane, "activeCell": first, "sqref": first}))


def merge(root: ET.Element, box: Box) -> None:
    """Makes one cell of several. What the others say goes, as in Excel."""
    unmerge(root, box)
    holder = part_of(root, "mergeCells")
    ET.SubElement(holder, q("mergeCell"), {"ref": named(box)})
    holder.set("count", str(len(holder)))


def unmerge(root: ET.Element, box: Box) -> int:
    """Takes merged cells apart that lie in an area. Gives how many there were."""
    holder = root.find(q("mergeCells"))
    gone = 0
    for item in list(holder) if holder is not None else []:
        where = corners(item.get("ref") or "")
        if where and overlap(where, box):
            holder.remove(item)  # type: ignore[union-attr]
            gone += 1
    if holder is not None and gone:
        if len(holder):
            holder.set("count", str(len(holder)))
        else:
            root.remove(holder)
    return gone


def merged(root: ET.Element) -> list[Box]:
    found = root.findall(f"{q('mergeCells')}/{q('mergeCell')}")
    return [box for item in found if (box := corners(item.get("ref") or ""))]


def filtered(book: Workbook, index: int, box: Box | None) -> None:
    """Puts filter buttons over an area's columns, or takes the sheet's away: then all its rows are
    there again."""
    root, name = book.sheet_root(index), book.sheets[index][0]
    old = root.find(q("autoFilter"))
    if old is not None:
        where = corners(old.get("ref") or "")
        root.remove(old)
        sheet_data = root.find(q("sheetData"))
        for row in sheet_data if sheet_data is not None and where else []:
            if where and where[0] < int(row.get("r") or 0) - 1 <= where[2]:
                row.attrib.pop("hidden", None)
    spot = book.tab(index)
    names = book.root.find(q("definedNames"))
    for node in list(names) if names is not None else []:
        if node.get("name") == FILTERED and node.get("localSheetId") == str(spot):
            names.remove(node)  # type: ignore[union-attr]
    if box is None:
        if names is not None and not len(names):
            book.root.remove(names)
        return
    put_in(root, ET.Element(q("autoFilter"), {"ref": named(box)}))
    define(book, FILTERED, f"{quoted(name)}!{fixed(box)}", spot, hidden=True)


def define(book: Workbook, name: str, says: str, spot: int | None, hidden: bool = False) -> None:
    """Gives something in the workbook a name."""
    holder = book.root.find(q("definedNames"))
    if holder is None:
        at = sum(one.tag.rsplit("}")[-1] in NAMES_BEFORE for one in book.root)
        holder = ET.Element(q("definedNames"))
        book.root.insert(at, holder)
    said = {"name": name}
    if spot is not None:
        said["localSheetId"] = str(spot)
    if hidden:
        said["hidden"] = "1"
    ET.SubElement(holder, q("definedName"), said).text = says


def gridded(root: ET.Element, on: bool) -> None:
    view = view_of(root)
    if on:
        view.attrib.pop("showGridLines", None)
    else:
        view.set("showGridLines", "0")


def choices(root: ET.Element, box: Box, words: list[str], source: str = "") -> None:
    """A list to choose from in each cell of an area: these words, or the cells `source` names."""
    unlisted(root, box)
    said = source or '"' + ",".join(words) + '"'
    if not source and (len(said) > 257 or any("," in word or '"' in word for word in words)):
        raise AppError(
            "bad_input",
            "A list has at most 255 letters, and no commas in its words. Put the words into "
            "cells and name those.",
            422,
        )
    holder = part_of(root, "dataValidations")
    about = {
        "type": "list", "allowBlank": "1", "showInputMessage": "1", "showErrorMessage": "1",
        "sqref": named(box),
    }  # fmt: skip
    node = ET.SubElement(holder, q("dataValidation"), about)
    ET.SubElement(node, q("formula1")).text = said
    holder.set("count", str(len(holder)))


def unlisted(root: ET.Element, box: Box) -> None:
    """Takes away what may be typed into an area, where a rule is about nothing else."""
    holder = root.find(q("dataValidations"))
    for node in list(holder) if holder is not None else []:
        kept = []
        for ref in (node.get("sqref") or "").split():
            where = corners(ref)
            if where is None or not (
                box[0] <= where[0] and where[2] <= box[2]
                and box[1] <= where[1] and where[3] <= box[3]
            ):  # fmt: skip
                kept.append(ref)
        if not kept:
            holder.remove(node)  # type: ignore[union-attr]
        else:
            node.set("sqref", " ".join(kept))
    if holder is not None:
        if len(holder):
            holder.set("count", str(len(holder)))
        else:
            root.remove(holder)

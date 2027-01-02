"""A workbook's sheets themselves: new ones, other names for them, and taking one away."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from ..errors import AppError
from .formula import sheet_name, tokens
from .ooxml import reached, related, relationships, sweep, unrelated
from .ooxml import typed as typed_part
from .pivot_reading import Unknown, parts, source_of
from .rows import CHART, XM, mentions, rewrite
from .sheet_cells import S, q
from .sheet_grid import quoted

if TYPE_CHECKING:
    from .sheet import Workbook

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WORKSHEET = f"{R}/worksheet"
KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
NEW = (
    f'<worksheet xmlns="{S}" xmlns:r="{R}"><dimension ref="A1"/>'
    '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
    '<sheetFormatPr defaultRowHeight="15"/><sheetData/>'
    '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
    "</worksheet>"
).encode()
UNFIT = re.compile(r"[\[\]:*?/\\]")
LONGEST = 31


def name_for(book: Workbook, wanted: str, own: int | None = None) -> str:
    """A name that a sheet can have: what Excel doesn't take goes, and no two are alike."""
    name = " ".join(UNFIT.sub(" ", wanted).split()).strip("'")[:LONGEST].strip()
    if not name or name.casefold() == "history":
        raise AppError("bad_input", "A sheet needs a name of its own.", 422)
    taken = {
        one.casefold()
        for n, (one, _, _) in enumerate([*book.sheets, *book.charts])
        if n != own and n not in book.gone
    }
    if name.casefold() in taken:
        raise AppError("bad_input", f'There\'s a sheet "{name}" already.', 422)
    return name


def add(book: Workbook, wanted: str) -> int:
    """A new sheet behind the others. Gives its number."""
    name, package = name_for(book, wanted), book.package
    folder = book.part.rpartition("/")[0]
    n = 1
    while package.has(f"{folder}/worksheets/sheet{n}.xml".lstrip("/")):
        n += 1
    part = f"{folder}/worksheets/sheet{n}.xml".lstrip("/")
    package.put(part, NEW)
    typed_part(package, part, KIND)
    ident = related(package, book.part, f"worksheets/sheet{n}.xml", WORKSHEET)
    book.rels = relationships(package, book.part)
    holder = book.root.find(q("sheets"))
    assert holder is not None
    number = max([0, *(int(one.get("sheetId") or 0) for one in holder)]) + 1
    said = {"name": name, "sheetId": str(number), f"{{{R}}}id": ident}
    ET.SubElement(holder, q("sheet"), said)
    book.tabs.append((False, len(book.sheets)))
    book.sheets.append((name, part, False))
    index = len(book.sheets) - 1
    book.loaded[index] = NEW, ET.fromstring(NEW)
    book.dirty.add(index)
    return index


def node_of(book: Workbook, index: int) -> ET.Element:
    """A sheet in the workbook's list of them."""
    holder = book.root.find(q("sheets"))
    part = book.sheets[index][1]
    for one in holder if holder is not None else []:
        if book.rels.get(one.get(f"{{{R}}}id") or "", ("", "", True))[1] == part:
            return one
    raise AppError("bad_input", "That sheet isn't in this workbook.", 422)


def rename(book: Workbook, index: int, wanted: str) -> None:
    """Another name for a sheet, also everywhere it's named."""
    old, part, hidden = book.sheets[index]
    name = name_for(book, wanted, index)
    if name == old:
        return
    node_of(book, index).set("name", name)
    book.sheets[index] = name, part, hidden
    tags = (q("f"), q("formula"), q("formula1"), q("formula2"), q("f", XM))
    for number in range(len(book.sheets)):
        root = book.sheet_root(number)
        if mentions(root, old):
            book.dirty.add(number)
            for node in root.iter():
                if node.tag in tags and node.text:
                    node.text = renamed(node.text, old, name)
        for link in root.findall(f"{q('hyperlinks')}/{q('hyperlink')}"):
            if link.get("location"):
                book.dirty.add(number)
                link.set("location", renamed(link.get("location") or "", old, name))
    for node in book.root.findall(f"{q('definedNames')}/{q('definedName')}"):
        if node.text:
            node.text = renamed(node.text, old, name)
    for own in [*book.package.infos, *book.package.changed]:
        if re.match(r"xl/(charts/chart|pivotCache/pivotCacheDefinition)\d+\.xml$", own):
            if book.package.has(own):

                def change(root: ET.Element) -> None:
                    for node in root.iter(q("f", CHART)):
                        node.text = renamed(node.text or "", old, name)
                    for node in root.iter(q("worksheetSource")):
                        if (node.get("sheet") or "").casefold() == old.casefold():
                            node.set("sheet", name)

                rewrite(book, own, change)


def renamed(formula: str, old: str, new: str) -> str:
    """A formula that names a sheet, once that's called something else."""
    return "".join(
        f"{quoted(new)}!"
        if kind == "sheet" and sheet_name(text).casefold() == old.casefold()
        else text
        for kind, text in tokens(formula)
    )


def leave(book: Workbook, index: int) -> None:
    """Takes a sheet away, when nothing else counts on it. It goes at the very end (`swept`), so
    that the others keep their numbers while there's more to do."""
    name = book.sheets[index][0]
    left = [
        one for n, one in enumerate(book.sheets) if n != index and n not in book.gone and not one[2]
    ]
    if not left:
        raise AppError("bad_input", "A workbook needs at least one sheet.", 422)
    users = [
        own
        for n, (own, _, _) in enumerate(book.sheets)
        if n != index and n not in book.gone and mentions(book.sheet_root(n), name)
    ]
    for node in book.root.findall(f"{q('definedNames')}/{q('definedName')}"):
        own = (node.get("name") or "").startswith("_xlnm")
        if not own and any(
            kind == "sheet" and sheet_name(text).casefold() == name.casefold()
            for kind, text in tokens(node.text or "")
        ):
            users.append(f"the name {node.get('name')}")
    for there, part, cache in parts(book):
        if there != index and there not in book.gone and about(book, cache) == index:
            users.append(f"the pivot table {book.package.xml(part).get('name')}")
    if users:
        raise AppError("bad_input", f'"{name}" can\'t go: {", ".join(users)} counts with it.', 422)
    book.gone.add(index)


def about(book: Workbook, cache: str) -> int:
    """The sheet that has the list a pivot table is made of."""
    try:
        return source_of(book, book.package.xml(cache))[0]
    except Unknown:
        return -1


def swept(book: Workbook) -> None:
    """The sheets that were taken away go, with all that only they led to."""
    from .pivot_upkeep import loosen

    package = book.package
    before = reached(package)
    loosen(book, {cache for index, _, cache in parts(book) if index in book.gone})
    for index in sorted(book.gone, reverse=True):
        spot = book.tab(index)
        node = node_of(book, index)
        holder = book.root.find(q("sheets"))
        assert holder is not None
        unrelated(package, book.part, {node.get(f"{{{R}}}id") or ""})
        holder.remove(node)
        names = book.root.find(q("definedNames"))
        for one in list(names) if names is not None else []:
            local = one.get("localSheetId")
            if local == str(spot):
                names.remove(one)  # type: ignore[union-attr]
            elif local and int(local) > spot:
                one.set("localSheetId", str(int(local) - 1))
        if names is not None and not len(names):
            book.root.remove(names)
        view = book.root.find(f"{q('bookViews')}/{q('workbookView')}")
        for name in ("activeTab", "firstSheet") if view is not None else ():
            at = int(view.get(name) or 0)  # type: ignore[union-attr]
            if at >= spot and at:
                view.set(name, str(at - 1))  # type: ignore[union-attr]
    sweep(package, before)
    book.rels = relationships(package, book.part)


def tinted(root: ET.Element, color: str) -> None:
    """A color for a sheet's tab."""
    from .sheet_dress import shade
    from .sheet_grid import part_of

    props = part_of(root, "sheetPr")
    tab = props.find(q("tabColor"))
    if tab is None:
        tab = ET.Element(q("tabColor"))
        props.insert(0, tab)
    tab.attrib.clear()
    tab.attrib.update(shade(color))

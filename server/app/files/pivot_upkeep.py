"""Pivot tables that are there already: finding one by its name, taking it away, and working it out
again when its list has changed. Excel waits for "Refresh" with that; here it just happens."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from ..errors import AppError
from . import pivot_writing
from .calc import Key
from .ooxml import reached, relationships, serialize, sweep, unrelated
from .pivot_reading import OWN, Found, Unknown, parts, read, shows, source_of, understood
from .sheet_cells import S, q
from .sheet_dress import Wardrobe
from .sheet_grid import Box, Cells, named
from .sheet_pivoting import boxed, emptied, fill, written
from .sheet_tables import corners
from .sheet_tidy import Found as Table
from .sheet_tidy import Reading, fit

if TYPE_CHECKING:
    from .sheet import Workbook

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def by_name(book: Workbook, said: str) -> tuple[int, str, str, Box, str]:
    """A pivot table by its name, or by the sheet it's on."""
    word, there = said.strip().casefold(), []
    for index, part, cache in parts(book):
        if index in book.gone:
            continue
        box = whole(book, part)
        if box is None:
            continue
        name = book.package.xml(part).get("name") or ""
        there.append((index, part, cache, box, name))
        if word in (name.casefold(), book.sheets[index][0].casefold()):
            return there[-1]
    if len(there) == 1:
        return there[0]
    names = ", ".join(f'"{one[4]}" on {book.sheets[one[0]][0]}' for one in there) or "none"
    raise AppError("bad_input", f'There\'s no pivot table "{said}". There is: {names}.', 422)


def take_down(book: Workbook, index: int, part: str, cache: str) -> None:
    """Takes a pivot table off its sheet, with what only it needs."""
    _, _, _, box, _ = by_name(book, book.package.xml(part).get("name") or "")
    before = reached(book.package)
    for _, _, cell in Cells(book.sheet_root(index)).over(box, False):
        emptied(cell)
        cell.attrib.pop("s", None)
    sheet = book.sheets[index][1]
    links = relationships(book.package, sheet).items()
    unrelated(book.package, sheet, {name for name, (_, target, _) in links if target == part})
    loosen(book, {cache})
    sweep(book.package, before)
    book.dirty.add(index)


def loosen(book: Workbook, caches: set[str]) -> None:
    """Takes lists out of the workbook that no pivot table is made of any more."""
    used = {cache for index, _, cache in parts(book) if index not in book.gone}
    idle = caches - used
    names = {name for name, (_, target, _) in book.rels.items() if target in idle}
    for holder in [*book.root.iter(q("pivotCaches"))]:
        for one in list(holder):
            if one.get(f"{{{R}}}id") in names:
                holder.remove(one)
    empty = book.root.find(q("pivotCaches"))
    if empty is not None and not len(empty):
        book.root.remove(empty)
    unrelated(book.package, book.part, names)
    book.rels = relationships(book.package, book.part)


def outdated(book: Workbook, made: set[str], typed: set[Key]) -> list[Found]:
    """The pivot tables that say something else now that their lists have changed, where Aether
    understands them: as they come out now. `made` are the ones that were only just made."""
    mine = [one for one in parts(book) if one[0] not in book.gone]
    before: Workbook | None = None
    found_ = []
    for index, part, cache in mine:
        try:
            root = book.package.xml(cache)
            source_index, source_box = source_of(book, root)
        except Unknown:
            continue
        if source_index not in book.dirty:
            continue
        if part not in made:
            before = before or type(book)(book.data)
            if understood(before, index, part, cache) is None:
                continue
        if root.get("refreshedBy") == OWN:
            lengthen(book, cache, source_index, source_box, typed)
        try:
            found = read(book, index, part, cache)
        except (Unknown, AppError, IndexError, ValueError):
            continue
        if not shows(book, found):
            found_.append(found)
    return found_


def lengthen(book: Workbook, cache: str, index: int, box: Box, typed: set[Key]) -> None:
    """What's typed right below a list belongs to it, unless it's their total."""
    reading, (top, left, bottom, right) = Reading(book, index), box
    found = Table(left, right, head=top, first=top + 1)
    last = bottom
    while any((index, last + 1, c) in typed for c in range(left, right + 1)) and not reading.sums(
        found, last + 1
    ):
        last += 1
    if last == bottom:
        return
    raw = book.package.read(cache)
    root = ET.fromstring(raw)
    for said in root.iter(q("worksheetSource")):
        if said.get("ref"):
            said.set("ref", named((top, left, last, right)))
    book.package.put(cache, serialize(raw, root, default=S))


def again(book: Workbook, wardrobe: Wardrobe, found: Found) -> set[Key]:
    """Puts a pivot table's new numbers in the place of the old. One that Excel made keeps its
    parts, and works itself out when it's opened there."""
    old, index = found.box, found.index
    new = boxed(old[:2], found.worked.size)
    root = book.package.xml(found.part)
    if not found.own:
        if not same_lines(root, found) or new != old:
            return set()
        raw = book.package.read(found.cache)
        kept = ET.fromstring(raw)
        kept.set("refreshOnLoad", "1")
        book.package.put(found.cache, serialize(raw, kept, default=S))
        return fill(book, wardrobe, replace(found, captions=words_of(book, found)))
    cells = Cells(book.sheet_root(index))
    for r, c, cell in cells.over(new, False):
        if len(cell) and not (old[0] <= r <= old[2] and old[1] <= c <= old[3]):
            return set()  # There's no room: it stays as it was.
    differs = set()
    for r, c, cell in cells.over(old, False):
        if len(cell) and not (r <= new[2] and c <= new[3]):
            differs.add((index, r, c))
        emptied(cell)
        cell.attrib.pop("s", None)
    found.box = new
    written(book, wardrobe, found, int(root.get("cacheId") or 0))
    differs |= fill(book, wardrobe, found)
    fit(book, index, columns(book, found.part), 9, grow=True)
    return differs


def words_of(book: Workbook, found: Found) -> tuple[str, str]:
    """What one that Excel made calls its lines, in its own language."""
    cells, (top, left, _, _) = Cells(book.sheet_root(found.index)), found.box
    down = cells.at(top + found.worked.heading - 1, left)
    over = cells.at(top, left + 1)
    return (
        book.seen(down) if down is not None else found.captions[0],
        book.seen(over) if over is not None else found.captions[1],
    )


def same_lines(root: ET.Element, found: Found) -> bool:
    """Whether a pivot table still has the lines it had."""
    several = len(found.worked.ask.amounts) > 1
    for tag, lines, across in (
        ("rowItems", found.worked.down, False),
        ("colItems", found.worked.across, True),
    ):
        node = root.find(q(tag))
        said = ET.fromstring(f'<a xmlns="{S}">{pivot_writing.lines(lines, several, across)}</a>')
        if node is None or flat(node) != flat(said[0]):
            return False
    return True


def flat(node: ET.Element) -> list[tuple[str, str, str, tuple[str, ...]]]:
    return [
        (
            one.get("t") or "data",
            one.get("r") or "0",
            one.get("i") or "0",
            tuple(x.get("v") or "0" for x in one),
        )
        for one in node
    ]


def columns(book: Workbook, part: str) -> set[int]:
    """The columns a pivot table is in, with what's above it."""
    box = whole(book, part)
    return set(range(box[1], box[3] + 1)) if box else set()


def whole(book: Workbook, part: str) -> Box | None:
    """Where a pivot table is, with what's above it to choose by."""
    spot = book.package.xml(part).find(q("location"))
    box = corners(spot.get("ref") or "") if spot is not None else None
    if spot is None or box is None:
        return None
    pages = int(spot.get("rowPageCount") or 0)
    if not pages:
        return box
    return box[0] - pages - 1, box[1], box[2], max(box[3], box[1] + 1)


def body(book: Workbook, part: str) -> Box | None:
    """The lines of a pivot table under what its columns are called, without the grand totals."""
    spot = book.package.xml(part).find(q("location"))
    box = corners(spot.get("ref") or "") if spot is not None else None
    if spot is None or box is None:
        return None
    heading = int(spot.get("firstDataRow") or 1)
    return box[0] + heading - 1, box[1], box[2] - 1, box[3] - (1 if heading > 1 else 0)

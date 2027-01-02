"""Pivot tables on a sheet: reading the list one is made of, and putting it there. How one is worked
out is in pivots.py, how a file has it in pivot_writing.py, and how it follows its list in
pivot_upkeep.py."""

from __future__ import annotations

import re
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from . import pivot_writing, sheet_tabs
from .calc import Key, Value
from .number_format import is_date_format, shown
from .ooxml import fit, related, relationships
from .ooxml import typed as typed_part
from .pivot_reading import Found, alike, parts
from .pivots import DOES, SHARES, UNITS, Amount, Ask, Axis, Items, Source, Worked, apart, chosen
from .sheet_cells import position, q
from .sheet_dress import PRESETS, Wardrobe
from .sheet_grid import Box, Cells, named, used
from .sheet_looks import Look
from .sheet_tables import KINDS, corners
from .sheet_tidy import Reading
from .sheet_ways import freeze, gridded

if TYPE_CHECKING:
    from .sheet import Workbook

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ML = "application/vnd.openxmlformats-officedocument.spreadsheetml"
STYLE = "PivotStyleMedium9"  # A dark heading, and groups on a light ground.
CACHE = "xl/pivotCache/pivotCacheDefinition{}.xml"
MOST_KEPT = 300_000  # Cells of a list that's kept beside its pivot table.
HOME = (2, 0)  # Where one goes on a sheet of its own: below its title.
MOST_LEVELS, LONG = 3, 20  # Levels down, and rows before the heading stays in view.
# What comes after the list of caches in a workbook.
AFTER = ("smartTagPr", "smartTagTypes", "webPublishing", "fileRecoveryPr", "webPublishObjects",
         "extLst")  # fmt: skip


# The list


def list_in(book: Workbook, index: int, box: Box) -> Box:
    """The list in an area: from its heading to the last row before its total."""
    reading, area = Reading(book, index), used(book.sheet_root(index))
    if area is None:
        raise AppError("bad_input", "There's nothing on this sheet to sum up.", 422)
    top, left = max(box[0], area[0]), max(box[1], area[1])
    bottom, right = min(box[2], area[2]), min(box[3], area[3])
    while right > left and not any(
        reading.value(r, right) not in (None, "") for r in range(top, bottom + 1)
    ):
        right -= 1
    if right > left:
        found = reading.table((top, left, bottom, right))
        if found is None or found.head < 0:
            raise AppError("bad_input", "A pivot table needs a list with a heading.", 422)
        top, bottom = found.head, found.last
    while bottom > top and not reading.full(bottom, left, right):
        bottom -= 1
    if bottom <= top:
        raise AppError("bad_input", "A pivot table needs rows below the heading.", 422)
    return top, left, bottom, right


def gather(book: Workbook, index: int, box: Box) -> Source:
    """Reads a list: what its columns are called, and its rows."""
    reading, area = Reading(book, index), used(book.sheet_root(index)) or box
    top, left, last, right = box
    bottom = min(last, area[2])
    heads = headings(reading, top, left, right)
    wide = range(left, right + 1)
    records = [[reading.value(r, c) for c in wide] for r in range(top + 1, bottom + 1)]
    if last > bottom:  # It goes on below what's filled: that's a row of nothing.
        records.append([None for _ in wide])
    codes = [usual(reading, top + 1, bottom, c) for c in wide]
    dated = [is_date_format(code) for code in codes]
    return Source(heads, records, codes, dated, book.epoch1904)


def headings(reading: Reading, r: int, left: int, right: int) -> list[str]:
    """What a list's columns are called: each something, and no two the same."""
    out: list[str] = []
    for c in range(left, right + 1):
        cell = reading.cells.at(r, c)
        said = fit(reading.book.seen(cell)).strip() if cell is not None else ""
        if not said:
            where = named((r, c, r, c))
            raise AppError("bad_input", f"The column at {where} has no heading: give it one.", 422)
        name, n = said, 1
        while name.casefold() in {one.casefold() for one in out}:
            n += 1
            name = f"{said}{n}"
        out.append(name)
    return out


def usual(reading: Reading, first: int, last: int, c: int) -> str:
    """The number format most of a column's numbers have."""
    counted: dict[str, int] = {}
    for r in range(first, last + 1):
        value, cell = reading.value(r, c), reading.cells.at(r, c)
        if cell is not None and isinstance(value, float) and not isinstance(value, bool):
            code = reading.book.format_of(cell)
            counted[code] = counted.get(code, 0) + 1
    return max(counted, key=lambda code: counted[code]) if counted else "General"


def code_for(source: Source, column: int, does: str, share: str) -> str:
    """A number format for what a column comes to."""
    if share:
        return "0.0%"
    if does in ("count", "countNums"):
        return "#,##0"
    own = source.codes[column]
    if own not in ("General", "@", "0") and not (source.dated[column] and does == "sum"):
        return own
    values = [v for v in source.column(column) if isinstance(v, float)]
    whole = all(v.is_integer() for v in values)
    return "#,##0" if whole and does != "average" else "#,##0.00"


def table_at(book: Workbook, index: int, box: Box) -> str:
    """The name of the table that a list is, so that the pivot table grows with it."""
    for kind, target, outside in relationships(book.package, book.sheets[index][1]).values():
        if kind == KINDS + "table" and not outside and book.package.has(target):
            node = book.package.xml(target)
            where = corners(node.get("ref") or "")
            if where and node.get("headerRowCount") != "0":
                body = (*where[:2], where[2] - int(node.get("totalsRowCount") or 0), where[3])
                if body == box:
                    return node.get("displayName") or node.get("name") or ""
    return ""


# Putting it there


def free(book: Workbook, pattern: str) -> int:
    n = 1
    while book.package.has(pattern.format(n)):
        n += 1
    return n


def make(
    book: Workbook, wardrobe: Wardrobe, index: int, box: Box, edit: dict[str, Any]
) -> tuple[int, str]:
    """Makes a pivot table of the list in an area, as it's asked for: on a sheet of its own, or on
    one that's there. Gives that sheet and the table's part."""
    box = list_in(book, index, box)
    source = gather(book, index, box)
    ask = asked(source, edit)
    worked = Worked(source, ask)
    for n, one in enumerate(ask.amounts):
        code = one.code or code_for(source, one.column, one.does, one.share)
        ask.amounts[n] = replace(one, code=code, name=own_name(worked, n))
    title = str(edit.get("title") or "")
    if edit.get("instead"):
        from .pivot_upkeep import by_name, take_down

        old = by_name(book, str(edit["instead"]))
        where = old[3][:2]
        take_down(book, *old[:3])
        part = put(book, wardrobe, index, box, worked, old[0], where, old[4])
        above = Cells(book.sheet_root(old[0])).at(0, 0)
        if where == HOME and above is not None and len(above):  # Its title says what it was.
            book.write(above, title or called(worked))
        return old[0], part
    there = book.numbered(str(edit["on"])) if edit.get("on") else -1
    if there >= 0 and (edit.get("where") or used(book.sheet_root(there))):
        where = position(str(edit.get("where") or "A1").upper())
        return there, put(book, wardrobe, index, box, worked, there, where)
    if there < 0:
        there = sheet_tabs.add(book, str(edit.get("name") or "") or free_name(book, "Pivot"))
    titled(book, wardrobe, there, title or called(worked))
    part = put(book, wardrobe, index, box, worked, there, HOME)
    gridded(book.sheet_root(there), False)
    top = HOME[0] + (len(ask.pages) + 1 if ask.pages else 0) + worked.heading
    if len(worked.down) > LONG:
        freeze(book.sheet_root(there), top, 1)
    return there, part


def sized(book: Workbook, index: int, box: Box, edit: dict[str, Any]) -> tuple[int, int]:
    """How many rows and columns it will take."""
    source = gather(book, index, list_in(book, index, box))
    worked = Worked(source, asked(source, edit))
    pages = len(worked.ask.pages)
    return worked.size[0] + (pages + 1 if pages else 0), worked.size[1]


def free_name(book: Workbook, wanted: str) -> str:
    """A name for a new sheet that no other has."""
    taken = {name.casefold() for name, _, _ in [*book.sheets, *book.charts]}
    name, n = wanted, 1
    while name.casefold() in taken:
        n += 1
        name = f"{wanted} {n}"
    return name


def asked(source: Source, edit: dict[str, Any]) -> Ask:
    """What a pivot table is to show, from how it's asked for: columns go by their headings, and
    dates by a unit."""
    low = [" ".join(head.split()).casefold() for head in source.heads]

    def column(name: object) -> int:
        word = " ".join(str(name).split()).casefold()
        if word not in low:
            known = ", ".join(source.heads)
            raise AppError("bad_input", f'The list has no column "{name}". It has: {known}.', 422)
        return low.index(word)

    def axis(said: Any) -> list[Axis]:
        name, unit = (said, "") if isinstance(said, str) else (said[0], str(said[1] or ""))
        if not unit:
            return [Axis(column(name))]
        if unit not in UNITS:
            raise AppError("bad_input", f'Dates go by {", ".join(UNITS)}, not "{unit}".', 422)
        return apart(source, column(name), unit)

    def side(name: str) -> tuple[list[Axis], set[Axis]]:
        """One side, and the years that were asked for by themselves."""
        asked_ = edit.get(name) or []
        named = {Axis(column(one[0]), "years") for one in asked_ if one[1:] == ["years"]}
        return [one for said in asked_ for one in axis(said)], named

    (rows, down), (columns, across) = side("rows"), side("columns")
    # Months down and years across, or the other way round: a column's years stand once.
    rows = [one for one in rows if one not in across]
    columns = [one for one in columns if one not in {one for one in rows if one.by} | down]
    if not rows:
        rows, columns = columns, []
    if not rows:
        raise AppError("bad_input", "Say which column the rows go by.", 422)
    amounts = []
    for one in edit.get("values") or []:
        does, share = str(one.get("does") or "sum"), str(one.get("share") or "")
        if does not in DOES or (share and share not in SHARES):
            raise AppError("bad_input", f'A pivot table can\'t work out "{share or does}".', 422)
        name, code = str(one.get("name") or ""), str(one.get("code") or "")
        amounts.append(Amount(column(one["column"]), does, name, code, share))
    if not amounts:
        raise AppError("bad_input", "Say which column to add up or to count.", 422)
    sides = [*rows, *columns]
    if len(set(sides)) < len(sides):
        raise AppError("bad_input", "A column can go down or across, not both.", 422)
    if len(rows) > MOST_LEVELS or len(columns) > 2:
        raise AppError("bad_input", "That's too many levels: up to three down, two across.", 422)
    ask = Ask(rows, columns, amounts, most=edit.get("most"))
    if ask.most is not None and not 0 <= ask.most < len(amounts):
        ask.most = 0
    for said in edit.get("only") or []:
        name, unit, words = said
        mine = Axis(column(name), str(unit or ""))
        if words:
            items = Items(source, mine)
            ask.only[mine] = chosen(items, words, partial(worded, source, mine))
        if mine not in sides:
            if any(one.column == mine.column and not one.by for one in sides):
                raise AppError("bad_input", f'"{name}" is in the table already.', 422)
            ask.pages.append(mine)
    return ask


def worded(source: Source, axis: Axis, value: Value) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        return shown(value, source.codes[axis.column], source.epoch1904).text
    return str(value)


def own_name(worked: Worked, n: int) -> str:
    """What an amount is called: not like a column, which Excel doesn't take, nor like another."""
    name = worked.name(n)
    taken = {head.casefold() for head in worked.source.heads}
    taken |= {one.name.casefold() for one in worked.ask.amounts[:n]}
    while name.casefold() in taken:
        name += " "
    return name


def put(
    book: Workbook,
    wardrobe: Wardrobe,
    source_index: int,
    source_box: Box,
    worked: Worked,
    index: int,
    spot: tuple[int, int],
    name: str = "",
    style: str = STYLE,
) -> str:
    """Puts a pivot table on a sheet, with its top left corner at a cell. Gives its part."""
    package, ask = book.package, worked.ask
    above = len(ask.pages) + 1 if ask.pages else 0
    at = spot[0] + above, spot[1]
    box = boxed(at, worked.size)
    clear(book, index, (spot[0], at[1], box[2], max(box[3], at[1] + bool(ask.pages))))
    cache = f"xl/pivotCache/pivotCacheDefinition{free(book, CACHE)}.xml"
    part = f"xl/pivotTables/pivotTable{free(book, 'xl/pivotTables/pivotTable{}.xml')}.xml"
    package.put(cache, b"<a/>")  # So that what's said about it finds it.
    found = Found(
        part, cache, name or free_title(book), index, box, source_index, source_box, worked,
        (worked.caption(ask.rows), worked.caption(ask.columns)), style, True,
    )  # fmt: skip
    typed_part(package, cache, f"{ML}.pivotCacheDefinition+xml")
    number = listed(book, cache)
    written(book, wardrobe, found, number)
    typed_part(package, part, f"{ML}.pivotTable+xml")
    related(package, part, f"../{cache[3:]}", f"{KINDS}pivotCacheDefinition")
    related(package, book.sheets[index][1], f"../{part[3:]}", f"{KINDS}pivotTable")
    fill(book, wardrobe, found)
    return part


def boxed(at: tuple[int, int], size: tuple[int, int]) -> Box:
    return at[0], at[1], at[0] + size[0] - 1, at[1] + size[1] - 1


def free_title(book: Workbook) -> str:
    taken = {(book.package.xml(part).get("name") or "").casefold() for _, part, _ in parts(book)}
    n = 1
    while f"pivottable{n}" in taken:
        n += 1
    return f"PivotTable{n}"


def written(book: Workbook, wardrobe: Wardrobe, found: Found, number: int) -> None:
    """Writes the parts of a pivot table: its list as it is now, and what stands where."""
    package, worked = book.package, found.worked
    source, fields = worked.source, pivot_writing.Fields(worked)
    table = table_at(book, found.source_index, found.source_box)
    sheet = pivot_writing.said(book.sheets[found.source_index][0])
    where = f'ref="{named(found.source_box)}" sheet={sheet}'
    if table:
        where = f"name={pivot_writing.said(table)}"
    links = relationships(package, found.cache)
    ident = next((one for one, (kind, _, _) in links.items() if kind.endswith("Records")), "")
    beside = links[ident][1] if ident else ""
    if len(source.records) * len(source.heads) <= MOST_KEPT:
        if not ident:
            beside = found.cache.replace("Definition", "Records")
            last = beside.rpartition("/")[2]
            ident = related(package, found.cache, last, f"{KINDS}pivotCacheRecords")
            typed_part(package, beside, f"{ML}.pivotCacheRecords+xml")
        package.put(beside, pivot_writing.records(worked, fields))
    elif ident:  # Too long to be kept beside it, by now.
        package.put(beside, pivot_writing.no_records())
        ident = ""
    cache = pivot_writing.cache(worked, fields, where, wardrobe.number, ident)
    package.put(found.cache, cache)
    package.put(
        found.part,
        pivot_writing.table(
            worked, fields, found.name, number, found.box, found.captions, found.style,
            wardrobe.number,
        ),
    )  # fmt: skip


def listed(book: Workbook, cache: str) -> int:
    """Says in the workbook that there's a cache. Gives the number it's known by."""
    ident = related(book.package, book.part, cache[3:], f"{KINDS}pivotCacheDefinition")
    book.rels = relationships(book.package, book.part)
    holder = book.root.find(q("pivotCaches"))
    if holder is None:
        holder = ET.Element(q("pivotCaches"))
        later = [n for n, one in enumerate(book.root) if one.tag.rsplit("}")[-1] in AFTER]
        book.root.insert(later[0] if later else len(book.root), holder)
    numbers = [int(one.get("cacheId") or 0) for one in book.root.iter(q("pivotCache"))]
    number = max([0, *numbers]) + 1
    ET.SubElement(holder, q("pivotCache"), {"cacheId": str(number), f"{{{R}}}id": ident})
    return number


def clear(book: Workbook, index: int, box: Box) -> None:
    """Whether there's room: nothing that's there is written over."""
    for r, c, cell in Cells(book.sheet_root(index)).over(box, False):
        if len(cell):
            where = named((r, c, r, c))
            raise AppError(
                "bad_input",
                f"The pivot table needs {named(box)}, and {where} has something in it.",
                422,
            )


def emptied(cell: ET.Element) -> None:
    for child in list(cell):
        cell.remove(child)
    for name in ("t", "cm", "vm"):
        cell.attrib.pop(name, None)


def fill(book: Workbook, wardrobe: Wardrobe, found: Found) -> set[Key]:
    """Writes what it comes to into the cells. Gives those that say something else now."""
    from .sheet import put_value

    worked, index = found.worked, found.index
    cells, ask, source = Cells(book.sheet_root(index)), worked.ask, worked.source
    top, left = found.box[:2]
    differs: set[Key] = set()

    def write(r: int, c: int, value: Value, look: Look) -> None:
        cell = cells.cell(r, c)
        if not alike(book.calculable(cell, {}).value, value):
            differs.add((index, r, c))
        emptied(cell)
        if isinstance(value, str):
            book.write(cell, value)
        elif value is not None:
            put_value(cell, value)
        if look:
            cell.set("s", wardrobe.dressed(cell.get("s"), look))

    for n, axis in enumerate(ask.pages):
        r = top - 1 - len(ask.pages) + n
        only, items = ask.only.get(axis), worked.items[axis]
        said: Value = "(All)"
        if only is not None:
            said = items.said(min(only)) if len(only) == 1 else "(Multiple Items)"
        write(r, left, worked.caption([axis]), {})
        code = source.codes[axis.column] if isinstance(said, float) else ""
        look: Look = {"button": True, "align": "left", **({"code": code} if code else {})}
        write(r, left + 1, said, look)
    for spot in worked.spots(found.captions):
        look = {}
        if spot.kind == "corner":
            look = {"button": True, "b": True}
        elif spot.kind == "caption":
            look = {"b": True}
        elif spot.kind == "label":
            look = {"align": "left", "indent": spot.level}
        elif spot.kind == "over" or (spot.kind == "total" and spot.c):
            look = {"align": "right", "b": True}
        elif spot.kind == "amount":
            look = {"code": ask.amounts[spot.amount].code}
        if spot.axis and isinstance(spot.value, float) and not spot.axis.by:
            code = source.codes[spot.axis.column]
            if code != "General":
                look["code"] = code
        write(top + spot.r, left + spot.c, spot.value, look)
    book.dirty.add(index)
    return differs


def titled(book: Workbook, wardrobe: Wardrobe, index: int, title: str) -> None:
    """A title over a pivot table on a sheet of its own."""
    cell = Cells(book.sheet_root(index)).cell(0, 0)
    book.write(cell, title)
    cell.set("s", wardrobe.dressed(cell.get("s"), PRESETS["title"]))


def called(worked: Worked) -> str:
    """What a pivot table could be called: "Amount by Category and Month"."""
    ask, source = worked.ask, worked.source
    amounts = list(dict.fromkeys(source.heads[one.column] for one in ask.amounts))
    by = [one for side in (ask.rows, ask.columns) for one in worked.caption(side).split(" / ")]
    whole = f"{listed_(amounts[:2])} by {listed_([one for one in by if one])}"
    return re.sub(r"\s+", " ", whole)


def listed_(words: list[str]) -> str:
    return " and ".join(one for one in (", ".join(words[:-1]), words[-1]) if one)

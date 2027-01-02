"""Reading a pivot table back, so that it can be worked out again when its list has changed. Only
those that hold nothing besides what Aether knows, and only when working them out gives what they
show already: then it's understood, and nothing is guessed."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from ..errors import AppError
from .calc import Value
from .ooxml import relationships
from .pivots import DOES, SHARES, UNITS, Amount, Ask, Axis, Source, Worked
from .sheet_cells import q
from .sheet_grid import Box, Cells
from .sheet_tables import KINDS, corners

if TYPE_CHECKING:
    from .sheet import Workbook

OWN = "Aether"  # Who made it, as it says itself.
# What would make it look otherwise than Aether lays them out.
PLAIN = {"dataOnRows": "0", "gridDropZones": "0", "showHeaders": "1", "compact": "1",
         "rowGrandTotals": "1", "colGrandTotals": "1", "mergeItem": "0", "pageOverThenDown": "0",
         "pageWrap": "0"}  # fmt: skip
CAPTIONS = ("grandTotalCaption", "missingCaption", "errorCaption")
FIELD = {"compact": "1", "outline": "1", "subtotalTop": "1", "insertBlankRow": "0"}
ITEM = {"sd": "1", "f": "0", "c": "0"}
KNOWN = {"pivotFields", "rowFields", "rowItems", "colFields", "colItems", "pageFields", "location",
         "dataFields", "pivotTableStyleInfo", "formats", "chartFormats", "extLst"}  # fmt: skip
YES, NO = ("1", "true"), ("0", "false")


@dataclass
class Found:
    """A pivot table in a workbook."""

    part: str
    cache: str
    name: str
    index: int  # The sheet it's on,
    box: Box
    source_index: int  # and the one its list is on.
    source_box: Box
    worked: Worked
    captions: tuple[str, str]
    style: str
    own: bool


class Unknown(Exception):
    """It has something that Aether doesn't work out."""


def parts(book: Workbook) -> list[tuple[int, str, str]]:
    """The pivot tables of a workbook: their sheet, their part, and that of their cache."""
    found = []
    for index, (_, sheet, _) in enumerate(book.sheets):
        for kind, target, outside in relationships(book.package, sheet).values():
            if kind != KINDS + "pivotTable" or outside or not book.package.has(target):
                continue
            links = relationships(book.package, target).values()
            cache = next((t for k, t, o in links if k.endswith("Definition") and not o), "")
            if cache and book.package.has(cache):
                found.append((index, target, cache))
    return found


def set_to(node: ET.Element, usual: dict[str, str]) -> None:
    """Whether what a node says is what's usual, or nothing."""
    for name, plain in usual.items():
        value = node.get(name)
        if value is not None and (value in YES) != (plain in YES):
            raise Unknown(f"{name}={value}")


def whole(text: str | None, usual: int = 0) -> int:
    return int(text) if text and text.lstrip("-").isdigit() else usual


def source_of(book: Workbook, cache: ET.Element) -> tuple[int, Box]:
    """Where the list is that a cache was made of."""
    said = cache.find(f"{q('cacheSource')}/{q('worksheetSource')}")
    if said is None or any(name.endswith("}id") for name in said.attrib):
        raise Unknown("no list")
    if name := said.get("name"):
        for index, (_, sheet, _) in enumerate(book.sheets):
            for kind, target, outside in relationships(book.package, sheet).values():
                if kind == KINDS + "table" and not outside and book.package.has(target):
                    node = book.package.xml(target)
                    where = corners(node.get("ref") or "")
                    names = {(node.get(one) or "").casefold() for one in ("name", "displayName")}
                    if where and name.casefold() in names:
                        ends = whole(node.get("totalsRowCount"))
                        return index, (where[0], where[1], where[2] - ends, where[3])
        raise Unknown("no such table")
    where = corners(said.get("ref") or "")
    named = (said.get("sheet") or "").casefold()
    index = next((n for n, one in enumerate(book.sheets) if one[0].casefold() == named), -1)
    if where is None or index < 0 or index in book.gone:
        raise Unknown("no such sheet")
    return index, where


def grouped(cache: ET.Element) -> list[Axis]:
    """What each field of a cache goes by."""
    out = []
    for n, node in enumerate(cache.iter(q("cacheField"))):
        if node.get("formula"):
            raise Unknown("a field that's worked out")
        group = node.find(q("fieldGroup"))
        if group is None:
            out.append(Axis(n))
            continue
        said = group.find(q("rangePr"))
        unit = said.get("groupBy") or "" if said is not None else ""
        if said is None or unit not in UNITS or group.find(q("discretePr")) is not None:
            raise Unknown("its own groups")
        if said.get("autoStart") in NO or said.get("autoEnd") in NO:
            raise Unknown("its own span of dates")
        out.append(Axis(whole(group.get("base"), n), unit))
    return out


def read(book: Workbook, index: int, part: str, cache: str) -> Found:
    """One pivot table, worked out from its list as that is now."""
    from .sheet_pivoting import code_for, gather

    root, kept = book.package.xml(part), book.package.xml(cache)
    set_to(root, PLAIN)
    for name in CAPTIONS:
        if root.get(name):
            raise Unknown(name)
    if strange := {one.tag.rsplit("}")[-1] for one in root} - KNOWN:
        raise Unknown(", ".join(sorted(strange)))
    spot, style = root.find(q("location")), root.find(q("pivotTableStyleInfo"))
    box = corners(spot.get("ref") or "") if spot is not None else None
    if box is None:
        raise Unknown("no place")
    source_index, source_box = source_of(book, kept)
    source = gather(book, source_index, source_box)
    names = [one.get("name") or "" for one in kept.iter(q("cacheField"))]
    heads = [one.replace("\n", "_x000a_").casefold() for one in source.heads]
    if [one.casefold() for one in names[: len(heads)]] != heads:
        raise Unknown("other headings")
    axes = grouped(kept)
    fields = list(root.iterfind(f"{q('pivotFields')}/{q('pivotField')}"))

    def side(tag: str) -> list[int]:
        return [whole(one.get("x")) for one in root.iterfind(f"{q(tag)}/{q('field')}")]

    rows, columns = side("rowFields"), [n for n in side("colFields") if n != -2]
    if -2 in rows or not rows:
        raise Unknown("amounts down the side")
    ask = Ask([axes[n] for n in rows], [axes[n] for n in columns], [])
    for one in root.iter(q("dataField")):
        column, does = whole(one.get("fld")), one.get("subtotal") or "sum"
        share = one.get("showDataAs") or ""
        share = "" if share == "normal" else share
        if does not in DOES or (share and share not in SHARES) or column >= len(heads):
            raise Unknown(f"{does} {share}")
        code = book.looks.code(whole(one.get("numFmtId")))
        ask.amounts.append(
            Amount(
                column, does, one.get("name") or "",
                code if code != "General" else code_for(source, column, does, share), share,
            )
        )  # fmt: skip
    chosen = {whole(one.get("fld")): one.get("item") for one in root.iter(q("pageField"))}
    ask.pages = [axes[n] for n in chosen]
    quiet, orders = set(), {}
    words: dict[Axis, list[Value]] = {}
    for n in [*rows, *columns, *chosen]:
        node = fields[n]
        if n in rows and len(rows) > 1:
            set_to(node, FIELD)
        if any(name.endswith("Subtotal") and name != "defaultSubtotal" for name in node.attrib):
            raise Unknown("other subtotals")
        if node.get("defaultSubtotal") in NO:
            quiet.add(axes[n])
        scope = node.find(q("autoSortScope"))
        if scope is not None and n in rows:
            refs = list(scope.iter(q("reference")))
            if len(refs) != 1 or refs[0].get("field") != "4294967294":
                raise Unknown("its own order")
            if node.get("sortType") != "descending":
                raise Unknown("smallest first")
            ask.most = whole(next(refs[0].iter(q("x"))).get("v"))
        elif node.get("sortType") == "descending":
            raise Unknown("backwards")
        items = [one for one in node.iter(q("item")) if (one.get("t") or "data") == "data"]
        for one in items:
            set_to(one, ITEM)
            if one.get("n"):
                raise Unknown("other names")
        orders[n] = items
    ask.quiet = frozenset(quiet)
    worked = Worked(source, ask)
    for n, node in enumerate(kept.iter(q("cacheField"))):  # Months in the words it has for them.
        names_ = [
            one.get("v") or "" for one in node.iterfind(f"{q('fieldGroup')}/{q('groupItems')}/*")
        ]
        mine = worked.items.get(axes[n]) if axes[n].by else None
        if mine and len(names_) == len(mine.values):
            words[axes[n]] = list(names_)
            mine.values = list(names_)
    for n, items in orders.items():  # Those it hides.
        axis = axes[n]
        picked = chosen.get(n)
        shown = [one for one in items if one.get("h") not in YES]
        if picked is not None:
            shown = [items[whole(picked)]] if whole(picked) < len(items) else shown
        if len(shown) < len(items):
            ask.only[axis] = told(kept, n, shown, worked)
    if ask.only:
        worked = Worked(source, ask)
        for axis, values in words.items():
            worked.items[axis].values = values
    captions = (
        root.get("rowHeaderCaption") or "Row Labels",
        root.get("colHeaderCaption") or "Column Labels",
    )
    said = style.get("name") or "" if style is not None else ""
    own = kept.get("refreshedBy") == OWN
    return Found(
        part, cache, root.get("name") or "", index, box, source_index, source_box, worked,
        captions, said, own,
    )  # fmt: skip


def told(cache: ET.Element, n: int, shown: list[ET.Element], worked: Worked) -> frozenset[int]:
    """Which of a field's items are meant, by what the cache calls them."""
    from .pivots import same

    node = list(cache.iter(q("cacheField")))[n]
    axis = grouped(cache)[n]
    group = node.find(f"{q('fieldGroup')}/{q('groupItems')}")
    there = list(group if group is not None else node.find(q("sharedItems")) or [])
    items = worked.items[axis]
    at = {same(value): spot for spot, value in enumerate(items.values)}
    found = set()
    for one in shown:
        place = whole(one.get("x"))
        value = valued(there[place], worked.source) if place < len(there) else None
        if same(value) in at:  # Else it's one that the list doesn't have any more.
            found.add(at[same(value)])
    return frozenset(found)


def valued(node: ET.Element, source: Source) -> Value:
    """A value as a cache keeps it."""
    from datetime import datetime

    kind, said = node.tag.rsplit("}")[-1], node.get("v") or ""
    if kind == "m":
        return None
    if kind == "n":
        return float(said)
    if kind == "b":
        return said in YES
    if kind == "d":
        start = datetime(1904, 1, 1) if source.epoch1904 else datetime(1899, 12, 30)
        return (datetime.fromisoformat(said) - start).total_seconds() / 86_400
    return said


def alike(one: Value, other: Value) -> bool:
    if one in (None, "") or other in (None, ""):
        return one in (None, "") and other in (None, "")
    if isinstance(one, float) and isinstance(other, float):
        return math.isclose(one, other, rel_tol=1e-9, abs_tol=1e-9)
    return one == other


def shows(book: Workbook, found: Found) -> bool:
    """Whether the cells say what it comes to."""
    top, left, bottom, right = found.box
    if found.worked.size != (bottom - top + 1, right - left + 1):
        return False
    wanted = {(top + s.r, left + s.c): s for s in found.worked.spots(found.captions)}
    for r, c, cell in Cells(book.sheet_root(found.index)).over(found.box, False):
        value, spot = book.calculable(cell, {}).value, wanted.pop((r, c), None)
        if spot and spot.kind in ("corner", "total") and isinstance(value, str) and value:
            continue  # Excel says these in its own language.
        if not alike(spot.value if spot else None, value):
            return False
    return not any(spot.value not in (None, "") for spot in wanted.values())


def understood(book: Workbook, index: int, part: str, cache: str) -> Found | None:
    """A pivot table that Aether can keep up with its list."""
    try:
        found = read(book, index, part, cache)
    except (Unknown, AppError, IndexError, KeyError, ValueError, AssertionError, StopIteration):
        return None
    return found if shows(book, found) else None

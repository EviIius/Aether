"""Spreadsheets (.xlsx, .csv, .tsv) in Aether's file reader: read into a grid the app draws,
and edited cell by cell, keeping the rest of the workbook as it was.

A workbook's cells are shown as Excel shows them (shared strings, number and date formats,
bold, colours, fills, alignment, column widths, merged cells, frozen panes). An edit is what
Jake would type into Excel's formula bar: a number, a percentage, a date, TRUE or FALSE, text,
or a formula starting with "="; or rows and columns that come or go (rows.py). What rests on a
change is worked out again (calc.py), so totals are right in the reader and wherever the file
is only looked at. Excel still works everything out when it opens the file: the workbook is
marked for that and its calculation chain is dropped (Excel rebuilds it). A cell of an array
formula is left for Excel.
"""

from __future__ import annotations

import copy
import csv
import io
import math
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .calc import Book, Cell, Fault, Key, Table, Value, recalculated
from .drawing import theme_of
from .formula import Shift, area, letters, tokens
from .number_format import formatted, is_date_format, is_percent, shown
from .ooxml import Package, damaged, fit, related, relationships, resolve, serialize
from .ooxml import typed as typed_part
from .pictures import held
from .pivot_upkeep import again, outdated
from .rows import move
from .sheet_cells import (
    FORMULA,
    LOCKED,
    VALUE,
    BadCell,
    S,
    Shares,
    cells_of,
    formula_of,
    position,
    q,
    shared_formulas,
    unsolved,
)
from .sheet_looks import Looks
from .sheet_model import MAX_CELLS, MAX_COLS, MAX_ROWS, View, words_of
from .sheet_sorting import Places
from .sheet_steps import Came, Steps

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
WORKSHEET = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
CHARTSHEET = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chartsheet"
SHARED = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings"
STYLES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"
CALC_CHAIN = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/calcChain"
TABLE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/table"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
AMOUNTS = {"SUM", "AVERAGE", "MIN", "MAX", "MEDIAN", "SUMIF", "SUMIFS", "ROUND", "SUBTOTAL"}
NUMBER = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?([eE][+-]?\d+)?$")
SHEET_ML = "application/vnd.openxmlformats-officedocument.spreadsheetml"
NO_STYLES = (
    f'<styleSheet xmlns="{S}"><fonts count="1"><font><sz val="11"/><name val="Calibri"/>'
    '<family val="2"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/>'
    '</fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border>'
    "<left/><right/><top/><bottom/><diagonal/></border></borders>"
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
).encode()
# Workbook children that come before calcPr (CT_Workbook's order).
BEFORE_CALC = ("sheets", "functionGroups", "externalReferences", "definedNames")


MONTHS = {
    name: n for n, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)
}
DAYS = (
    (re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"), "ymd"),
    (re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})"), "mdy"),
    (re.compile(r"([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})"), "mdy"),
    (re.compile(r"(\d{1,2})[ -]([A-Za-z]{3,9})\.?[ -](\d{4})"), "dmy"),
)
CLOCK = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?")


def typed_moment(text: str) -> tuple[float, int] | None:
    """A date, a time or both as Excel's day count (from 1900) with the number format it
    gives them: 12/24/2026, 2026-12-24, Dec 24, 2026, 2:30 PM, 12/24/2026 14:30."""
    rest, day = text.strip(), 0.0
    for pattern, order in DAYS:
        match = pattern.match(rest)
        if match is None or (rest[match.end() :][:1].strip() and match.end() < len(rest)):
            continue
        parts = dict(zip(order, match.groups(), strict=True))
        month = parts["m"]
        number = int(month) if month.isdigit() else MONTHS.get(month[:3].lower(), 0)
        year = int(parts["y"])
        year += (2000 if year < 30 else 1900) if year < 100 else 0
        try:
            day = float((datetime(year, number, int(parts["d"])) - datetime(1899, 12, 30)).days)
        except ValueError:
            return None
        rest = rest[match.end() :].strip()
        break
    if not rest:
        return (day, 14) if day else None
    clock = CLOCK.fullmatch(rest)
    if clock is None:
        return None
    hours, minutes, seconds = int(clock[1]), int(clock[2]), int(clock[3] or 0)
    if clock[4]:
        if not 1 <= hours <= 12:
            return None
        hours = hours % 12 + (12 if clock[4].lower() == "pm" else 0)
    if minutes > 59 or seconds > 59 or (hours > 23 and (day or hours > 9999)):
        return None
    if hours > 23:  # So many hours in all: 37:30.
        return (hours * 3600 + minutes * 60 + seconds) / 86_400, 46
    return day + (hours * 3600 + minutes * 60 + seconds) / 86_400, 22 if day else 18 if clock[
        4
    ] else 20


def parse_input(text: str) -> tuple[str, str]:
    """What was typed, as Excel takes it: (kind, value) with kind formula, number, bool,
    text or empty."""
    stripped = text.strip()
    if not stripped:
        return "empty", ""
    if stripped.startswith("=") and len(stripped) > 1:
        return "formula", stripped[1:]
    if stripped.upper() in ("TRUE", "FALSE"):
        return "bool", "1" if stripped.upper() == "TRUE" else "0"
    percent = stripped.endswith("%")
    body = stripped[:-1].strip() if percent else stripped
    money = body.lstrip("+-")
    sign = "-" if body.startswith("-") else ""
    if money.startswith("$"):
        body = sign + money[1:]
    if NUMBER.match(body) and any(ch.isdigit() for ch in body):
        value = float(body.replace(",", ""))
        if percent:
            value /= 100
        if math.isfinite(value):
            return "number", plain_number(value)
    when = typed_moment(stripped)
    return ("number", plain_number(when[0])) if when else ("text", text)


def plain_number(value: float) -> str:
    return repr(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)


def input_format(text: str) -> int | None:
    """The number format Excel gives a General cell for what was typed: 25% is a
    percentage (0%, or 0.00% with decimals), $1,200 or $12.50 is currency, 12/24/2026 a date."""
    stripped = text.strip()
    if stripped.endswith("%"):
        return 10 if "." in stripped else 9
    if stripped.lstrip("+-").startswith("$"):
        return 7 if "." in stripped else 5
    when = typed_moment(stripped)
    return when[1] if when else None


class Workbook:
    """One .xlsx workbook, read for the reader and edited by cell."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.package = Package(data, "workbook")
        self.part = ""
        for kind, target, _ in relationships(self.package, "").values():
            if kind == OFFICE_DOCUMENT:
                self.part = target
        if not self.part or not self.package.has(self.part):
            raise damaged("workbook")
        self.raw = self.package.read(self.part)
        try:
            self.root = ET.fromstring(self.raw)
        except ET.ParseError:
            raise damaged("workbook") from None
        self.rels = relationships(self.package, self.part)
        self.epoch1904 = False
        props = self.root.find(q("workbookPr"))
        if props is not None and props.get("date1904") in ("1", "true"):
            self.epoch1904 = True
        self.sheets: list[tuple[str, str, bool]] = []
        self.charts: list[tuple[str, str, bool]] = []  # Sheets that are one chart.
        self.tabs: list[tuple[bool, int]] = []  # All in their order: whether a chart, and which.
        sheets = self.root.find(q("sheets"))
        for node in sheets if sheets is not None else []:
            kind, target, external = self.rels.get(node.get(q("id", R)) or "", ("", "", True))
            if kind in (WORKSHEET, CHARTSHEET) and not external and self.package.has(target):
                kin = self.charts if kind == CHARTSHEET else self.sheets
                self.tabs.append((kind == CHARTSHEET, len(kin)))
                hidden = node.get("state") in ("hidden", "veryHidden")
                kin.append((node.get("name") or "Sheet", target, hidden))
        if not self.tabs:
            raise damaged("workbook")
        self.rich: dict[int, ET.Element] = {}
        self.strings = self.shared()
        self.looks = self.read_looks()
        # While it's edited: the sheets as read, which of them changed, and the styles.
        self.loaded: dict[int, tuple[bytes, ET.Element]] = {}
        self.dirty: set[int] = set()
        self.gone: set[int] = set()  # Sheets that were taken away (sheet_tabs.py).
        self.came: list[Came] = []  # Where the operations are to be seen.
        self.formats_root: ET.Element | None = None
        self.formats_raw = b""
        self.styles_part = ""

    def tab(self, index: int) -> int:
        """Which tab a sheet is, counting those that are charts: names go by it."""
        return self.tabs.index((False, index))

    def shared(self) -> list[str]:
        """The words cells point at. Those with looks of their own are kept for the reader."""
        found = [t for k, t, e in self.rels.values() if k == SHARED and not e]
        if not found or not self.package.has(found[0]):
            return []
        items = self.package.xml(found[0]).findall(q("si"))
        self.rich = {n: item for n, item in enumerate(items) if item.find(q("r")) is not None}
        return [words_of(item) for item in items]

    def read_looks(self) -> Looks:
        def part(kind: str) -> ET.Element | None:
            found = next((t for k, t, e in self.rels.values() if k == kind and not e), "")
            return self.package.xml(found) if found and self.package.has(found) else None

        return Looks(part(STYLES), theme_of(part(THEME), {}))

    def model(self, bare: bool = False) -> dict[str, Any]:
        """The workbook for the reader. `bare` leaves out what tables and rules colour, for those
        who only read what it says."""
        view = View(self, bare)
        found = view.model()
        if view.unsolved and self.solve():
            return View(self, bare).model()
        return found

    def solve(self) -> bool:
        """Works out the formulas nobody has yet, as in a workbook a script wrote. Only for
        reading: the file isn't changed."""
        book = self.book()
        if book is None:
            return False
        results, _ = recalculated(book, book, set(), set(), lambda key: key)
        for index in {key[0] for key in results}:
            for r, c, cell in cells_of(self.sheet_root(index)):
                if (index, r, c) in results and unsolved(cell):
                    for old in cell.findall(q("v")):
                        cell.remove(old)
                    cell.attrib.pop("t", None)
                    put_value(cell, results[index, r, c])
        return bool(results)

    def solved(self) -> Workbook:
        """Itself, with a result for every formula that Aether can work out."""
        for index in range(len(self.sheets)):
            root = self.sheet_root(index)
            counts = next(root.iter(FORMULA), None) is not None
            if counts and any(unsolved(cell) for cell in root.iter(q("c"))):
                self.solve()
                break
        return self

    # Editing

    def apply(self, edits: list[dict[str, Any]]) -> bytes:
        """Edits in order, each on the workbook as the ones before left it. {"cell": "B7",
        "input": "12%"} types into a cell (an empty one with a "like" takes that cell's look);
        {"op": "insert_rows", "at": 13, "count": 2} puts two rows before the fourteenth, and
        delete_rows, insert_columns and delete_columns do as they say. All else that can be done
        to a sheet, its looks, charts, sorting, is in sheet_steps.py."""
        steps = Steps(self)
        if any(edit.get("op") in steps for edit in edits):
            self.solved()
        # What only looks otherwise, or is added beside the cells, leaves every result as it is.
        before = self.book() if any(edit.get("op") not in steps.QUIET for edit in edits) else None
        typed: set[Key] = set()
        filled: set[Key] = set()  # All that was typed, also what's settled.
        touched: set[Key] = set()
        moves: list[tuple[int, Shift]] = []
        for edit in edits[:20_000]:
            said = edit.get("sheet") or 0  # A new one only has a name.
            index = self.numbered(said) if isinstance(said, str) else int(said)
            if not 0 <= index < len(self.sheets):
                raise AppError("bad_input", "That sheet isn't in this workbook.", 422)
            if edit.get("op") in steps:
                if edit["op"] in steps.VALUES and (typed or touched or moves):
                    self.settle(before, typed, touched, moves)
                    filled |= typed
                    before, typed, touched, moves = self.book(), set(), set(), []
                steps.do(index, edit)
                typed |= steps.typed
                steps.typed = set()
                if steps.places:
                    self.replaced(before, index, steps.places)
                    before = self.book()
                continue
            if edit.get("op"):
                shift = shift_of(edit)
                hit = move(self, index, shift)
                typed, touched = moved(typed, index, shift), moved(touched, index, shift) | hit
                filled = moved(filled, index, shift)
                moves.append((index, shift))
                steps.moved(index, shift)
                continue
            r, c = position(str(edit.get("cell") or ""))
            if r >= MAX_ROWS or c >= MAX_COLS:
                raise AppError("bad_input", "That cell is beyond what Aether shows.", 422)
            self.set(
                index, r, c, str(edit.get("input") or "")[:32_767], str(edit.get("like") or "")
            )
            typed.add((index, r, c))
        self.settle(before, typed, touched, moves)
        if old := outdated(self, steps.pivots, filled | typed) if self.dirty else []:
            before = self.book()
            differs = {key for one in old for key in again(self, steps.wardrobe, one)}
            self.settle(before, differs, set(), [])
        self.came = steps.settled()
        steps.finish()
        for index in sorted(self.dirty - self.gone):
            raw, root = self.loaded[index]
            self.dimension(root)
            self.package.put(self.sheets[index][1], serialize(raw, root, default=S))
        if self.formats_root is not None:
            self.package.put(
                self.styles_part, serialize(self.formats_raw, self.formats_root, default=S)
            )
        if edits:
            self.recalculate()
        return self.package.save()

    def settle(
        self,
        before: Book | None,
        typed: set[Key],
        touched: set[Key],
        moves: list[tuple[int, Shift]],
    ) -> None:
        """What was typed or moved takes effect on the formulas that count with it."""
        self.widen_tables(typed)
        if before is not None:

            def origin(key: Key) -> Key | None:
                for index, shift in reversed(moves):
                    if key[0] == index:
                        place = shift.undone().place(key[1] if shift.rows else key[2])
                        if place is None:
                            return None
                        key = (index, place, key[2]) if shift.rows else (index, key[1], place)
                return key

            self.work_out(before, typed, touched, origin)

    def replaced(self, before: Book | None, index: int, places: Places) -> None:
        """After rows were sorted: what reads these cells reads others now."""
        top, left, bottom, right = places.box
        after = self.book()
        if before is None or after is None:
            return
        here = {
            key
            for key in after.cells
            if key[0] == index and top <= key[1] <= bottom and left <= key[2] <= right
        }
        came = {key for key in here if after.cells[key].formula}
        self.work_out(before, here - came, came, lambda key: (
            (index, *places.origin(key[1], key[2])) if key[0] == index else key
        ), came)  # fmt: skip

    def numbered(self, name: str) -> int:
        """Which sheet has a name."""
        low = name.strip().strip("'").casefold()
        for index, (one, _, _) in enumerate(self.sheets):
            if one.casefold() == low and index not in self.gone:
                return index
        raise AppError("bad_input", f'There\'s no sheet "{name}" in this workbook.', 422)

    def sheet_root(self, index: int) -> ET.Element:
        """A sheet's XML, read once. Every row and cell says where it stands."""
        if index not in self.loaded:
            raw = self.package.read(self.sheets[index][1])
            try:
                root = ET.fromstring(raw)
            except ET.ParseError:
                raise damaged("workbook") from None
            data = root.find(q("sheetData"))
            number = 0
            for row in data if data is not None else []:
                number = int(row.get("r") or number + 1)
                row.set("r", str(number))
                column = -1
                for cell in row.findall(q("c")):
                    column = position(cell.get("r") or "")[1] if cell.get("r") else column + 1
                    cell.set("r", f"{letters(column)}{number}")
            self.loaded[index] = raw, root
        return self.loaded[index][1]

    def unshare(self, index: int) -> None:
        """Formulas that cells share, written out in each of them."""
        root = self.sheet_root(index)
        shares = shared_formulas(root)
        for cell in root.iter(q("c")) if shares else []:
            formula = cell.find(q("f"))
            if formula is not None and formula.get("t") == "shared":
                formula.text = formula_of(cell, shares)
                for name in ("t", "ref", "si"):
                    formula.attrib.pop(name, None)

    def book(self) -> Book | None:
        """Everything there is to calculate with, or None for a workbook too large for that."""
        cells: dict[Key, Cell] = {}
        tables: dict[str, Table] = {}
        for index, (_, part, _) in enumerate(self.sheets):
            root = self.sheet_root(index)
            shares = shared_formulas(root)
            for cell in root.iter(q("c")):
                r, c = position(cell.get("r") or "A1")
                cells[index, r, c] = self.calculable(cell, shares)
            if len(cells) > MAX_CELLS:
                return None
            for kind, target, external in relationships(self.package, part).values():
                if kind == TABLE and not external and self.package.has(target):
                    node = self.package.xml(target)
                    found = table_of(node, index)
                    tables[(node.get("displayName") or node.get("name") or "").casefold()] = found
        names = {name.casefold(): text for name, text in self.names().items()}
        return Book([name for name, _, _ in self.sheets], cells, names, tables, self.epoch1904)

    def names(self) -> dict[str, str]:
        """What names stand for: an area, a number, a formula."""
        return {
            node.get("name") or "": node.text
            for node in self.root.findall(f"{q('definedNames')}/{q('definedName')}")
            if node.text and not (node.get("name") or "").startswith("_xlnm")
        }

    def calculable(self, cell: ET.Element, shares: Shares) -> Cell:
        kind, value = cell.get("t") or "n", cell.find(VALUE)
        raw = value.text or "" if value is not None else None
        words = formula_of(cell, shares)
        found: Value = None
        if kind == "inlineStr":
            node = cell.find(q("is"))
            found = "".join(t.text or "" for t in node.iter(q("t"))) if node is not None else ""
        elif raw is None:
            formula = cell.find(q("f"))
            given_up = formula is not None and formula.get("ca") == "1"
            return Cell(None, words, given_up)
        elif kind == "s":
            found = self.strings[int(raw)] if raw.isdigit() and int(raw) < len(self.strings) else ""
        elif kind == "b":
            found = raw == "1"
        elif kind == "e":
            found = Fault(raw)
        elif kind == "str":
            found = raw
        elif raw:
            try:
                found = float(raw)
            except ValueError:
                found = raw
        return Cell(found, words)

    def format_of(self, cell: ET.Element) -> str:
        """A cell's number format."""
        here, formats = int(cell.get("s") or 0), self.looks.formats
        return formats[here] if here < len(formats) else "General"

    def seen(self, cell: ET.Element) -> str:
        """What a cell shows."""
        value = self.calculable(cell, {}).value
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        if isinstance(value, float):
            return shown(value, self.format_of(cell), self.epoch1904).text
        return "" if value is None else str(value)

    def write(self, cell: ET.Element, text: str) -> None:
        """Puts words into a cell, whatever was in it."""
        for child in list(cell):
            cell.remove(child)
        for name in ("t", "cm", "vm"):
            cell.attrib.pop(name, None)
        put_words(cell, text)

    def work_out(
        self,
        before: Book,
        typed: set[Key],
        touched: set[Key],
        origin: Callable[[Key], Key | None],
        came: set[Key] | frozenset[Key] = frozenset(),
    ) -> None:
        """The formulas that rest on what changed, worked out and written into their cells.
        Where Aether can't, the old result goes: the reader shows the formula instead."""
        after = self.book()
        if after is None:
            return

        results, lost = recalculated(before, after, typed, touched, origin, came)
        for index in {key[0] for key in (*results, *lost)}:
            for r, c, cell in cells_of(self.sheet_root(index)):
                key = (index, r, c)
                if key not in results and key not in lost:
                    continue
                self.dirty.add(index)
                for gone in cell.findall(q("v")):
                    cell.remove(gone)
                cell.attrib.pop("t", None)
                formula = cell.find(q("f"))
                if key in lost:
                    if formula is not None:
                        formula.set("ca", "1")
                    continue
                if formula is not None and formula.get("ca") and key not in after.cells:
                    formula.attrib.pop("ca")
                put_value(cell, results[key])

    def widen_tables(self, typed: set[Key]) -> None:
        """What's typed right below a table becomes a row of it, as in Excel."""
        for index in {key[0] for key in typed}:
            for kind, target, external in relationships(
                self.package, self.sheets[index][1]
            ).values():
                if kind != TABLE or external or not self.package.has(target):
                    continue
                raw = self.package.read(target)
                node = ET.fromstring(raw)
                if int(node.get("totalsRowCount") or 0):
                    continue
                start, end = area(node.get("ref") or "A1")
                if end.row is None or start.col is None or end.col is None:
                    continue
                wide, last = range(start.col, end.col + 1), end.row
                there = {(r, c) for r, c, cell in cells_of(self.sheet_root(index)) if len(cell)}
                while any((index, last + 1, c) in typed and (last + 1, c) in there for c in wide):
                    last += 1
                if last > end.row:
                    ref = f"{letters(start.col)}{(start.row or 0) + 1}:{letters(end.col)}{last + 1}"
                    old = node.get("ref")
                    for part in node.iter():
                        if part.get("ref") == old:
                            part.set("ref", ref)
                    self.package.put(target, serialize(raw, node, default=S))

    def open_styles(self) -> ET.Element | None:
        """styles.xml, read once; it's written back with the rest."""
        if self.formats_root is None:
            found = [t for k, t, e in self.rels.values() if k == STYLES and not e]
            if found and self.package.has(found[0]):
                self.styles_part = found[0]
                self.formats_raw = self.package.read(found[0])
                try:
                    self.formats_root = ET.fromstring(self.formats_raw)
                except ET.ParseError:
                    return None
        return self.formats_root

    def styled(self) -> ET.Element:
        """styles.xml, also where the workbook had none."""
        root = self.open_styles()
        if root is None:
            self.styles_part = f"{self.part.rpartition('/')[0]}/styles.xml".lstrip("/")
            self.formats_raw = NO_STYLES
            root = self.formats_root = ET.fromstring(NO_STYLES)
            related(self.package, self.part, "styles.xml", STYLES)
            typed_part(self.package, self.styles_part, f"{SHEET_ML}.styles+xml")
            self.rels = relationships(self.package, self.part)
        return root

    def number_style(self, current: str | None, number: int) -> str | None:
        """The style index for a General cell's style with this number format, made in
        styles.xml if the workbook doesn't have it yet. None where the cell has a format."""
        styles = self.open_styles()
        cell_xfs = styles.find(q("cellXfs")) if styles is not None else None
        if cell_xfs is None:
            return None
        xfs = cell_xfs.findall(q("xf"))
        base_index = int(current or 0)
        if not xfs or base_index >= len(xfs):
            return None
        base = xfs[base_index]
        if self.looks.code(int(base.get("numFmtId") or 0)) != "General":
            return None
        same = ("fontId", "fillId", "borderId", "xfId")
        for index, xf in enumerate(xfs):
            if int(xf.get("numFmtId") or 0) == number and all(
                (xf.get(key) or "0") == (base.get(key) or "0") for key in same
            ):
                return str(index)
        made = copy.deepcopy(base)
        made.set("numFmtId", str(number))
        made.set("applyNumberFormat", "1")
        cell_xfs.append(made)
        cell_xfs.set("count", str(len(xfs) + 1))
        return str(len(xfs))

    def style_of(self, index: int, r: int, c: int) -> str | None:
        found = next((cell for y, x, cell in cells_of(self.sheet_root(index), r) if x == c), None)
        return found.get("s") if found is not None else None

    def set(self, index: int, r: int, c: int, text: str, like: str = "") -> None:
        root = self.sheet_root(index)
        self.dirty.add(index)
        data = root.find(q("sheetData"))
        if data is None:
            data = ET.SubElement(root, q("sheetData"))
        row = None
        for at, node in enumerate(data):
            number = int(node.get("r") or 0)
            if number == r + 1:
                row = node
                break
            if number > r + 1:
                row = ET.Element(q("row"), {"r": str(r + 1)})
                data.insert(at, row)
                break
        if row is None:
            row = ET.SubElement(data, q("row"), {"r": str(r + 1)})
        ref = f"{letters(c)}{r + 1}"
        cell = None
        for at, node in enumerate(row):
            if node.tag != q("c"):
                continue
            _, other = position(node.get("r") or ref)
            if other == c:
                cell = node
                break
            if other > c:
                cell = ET.Element(q("c"), {"r": ref})
                row.insert(at, cell)
                break
        if cell is None:
            cell = ET.SubElement(row, q("c"), {"r": ref})
        formula = cell.find(q("f"))
        if formula is not None and formula.get("t") in LOCKED:
            raise AppError(
                "cell_locked", f"{ref} is part of an array formula. Change it in Excel.", 422
            )
        if formula is not None and formula.get("t") == "shared":
            self.unshare(index)
        for child in list(cell):
            if child.tag in (q("f"), q("v"), q("is")):
                cell.remove(child)
        cell.attrib.pop("t", None)
        cell.attrib.pop("cm", None)
        cell.attrib.pop("vm", None)
        if like and cell.get("s") is None:
            style = self.style_of(index, *position(like))
            if style is not None:
                cell.set("s", style)
        kind, value = parse_input(text)
        if kind == "empty":
            if cell.get("s") is None:
                row.remove(cell)
            return
        if kind == "formula":
            node = ET.SubElement(cell, q("f"))
            node.text = value
            style = self.look_of_result(index, value, cell.get("s"))
            if style is not None:
                cell.set("s", style)
        elif kind == "number":
            if self.epoch1904 and typed_moment(text):
                value = plain_number(float(value) - 1462)
            here = int(cell.get("s") or 0)
            code = self.looks.formats[here] if here < len(self.looks.formats) else ""
            if is_percent(code) and NUMBER.match(text.strip()) and abs(float(value)) >= 1:
                value = plain_number(float(value) / 100)  # 15 in a cell of percentages is 15%.
            ET.SubElement(cell, q("v")).text = value
            wanted = input_format(text)
            if wanted is not None:
                style = self.number_style(cell.get("s"), wanted)
                if style is not None:
                    cell.set("s", style)
        elif kind == "bool":
            cell.set("t", "b")
            ET.SubElement(cell, q("v")).text = value
        else:
            put_words(cell, value)

    def look_of_result(self, index: int, formula: str, current: str | None) -> str | None:
        """A sum of prices is a price: a General cell takes its number format from the cells its
        formula names, as in Excel. Not from a percentage it's multiplied by, and the days
        between two dates are no date."""
        parts = [(kind, text) for kind, text in tokens(formula) if kind != "space"]
        if parts and parts[0][0] == "name" and parts[0][1].upper() not in AMOUNTS:
            return None
        if any(kind == "sheet" or (kind == "op" and text in "&/^=<>") for kind, text in parts):
            return None
        styles = self.open_styles()
        xfs = styles.findall(f"{q('cellXfs')}/{q('xf')}") if styles is not None else []
        found: list[int] = []
        for kind, text in parts:
            corner = area(text)[0] if kind in ("cell", "range") else None
            if corner is None or corner.row is None or corner.col is None:
                continue
            style = int(self.style_of(index, corner.row, corner.col) or 0)
            number = int(xfs[style].get("numFmtId") or 0) if style < len(xfs) else 0
            if self.looks.code(number) not in ("General", "@"):
                found.append(number)
        dates = [n for n in found if is_date_format(self.looks.code(n))]
        times = ("op", "*") in parts
        percent = [n for n in found if "%" in self.looks.code(n)]
        best = [n for n in found if n not in percent] or ([] if times else percent)
        if not best or (len(dates) > 1 and ("op", "-") in parts):
            return None
        return self.number_style(current, best[0])

    def dimension(self, root: ET.Element) -> None:
        node = root.find(q("dimension"))
        data = root.find(q("sheetData"))
        if node is None or data is None:
            return
        rows = [int(r.get("r") or 0) for r in data if r.get("r")]
        columns = [position(c.get("r") or "A1")[1] for r in data for c in r.findall(q("c"))]
        if rows and columns:
            node.set(
                "ref",
                f"A1:{letters(max(columns))}{max(rows)}" if max(rows) > 1 or max(columns) else "A1",
            )

    def recalculate(self) -> None:
        """Excel works the formulas out again on open; its calculation chain is dropped."""
        calc = self.root.find(q("calcPr"))
        if calc is None:
            calc = ET.Element(q("calcPr"))
            children = list(self.root)
            at = 0
            for index, child in enumerate(children):
                if child.tag.split("}")[-1] in BEFORE_CALC:
                    at = index + 1
            self.root.insert(at, calc)
        calc.set("fullCalcOnLoad", "1")
        chains = [(rid, t) for rid, (k, t, e) in self.rels.items() if k == CALC_CHAIN and not e]
        if chains:
            folder, _, name = self.part.rpartition("/")
            rels_part = f"{folder}/_rels/{name}.rels"
            raw = self.package.read(rels_part)
            root = ET.fromstring(raw)
            for item in list(root):
                if item.get("Type") == CALC_CHAIN:
                    root.remove(item)
            self.package.put(rels_part, serialize(raw, root, default=RELS))
            for _, target in chains:
                self.package.remove(target)
            raw_types = self.package.read("[Content_Types].xml")
            types = ET.fromstring(raw_types)
            for item in list(types):
                if (item.get("PartName") or "").lstrip("/") in {t for _, t in chains}:
                    types.remove(item)
            self.package.put("[Content_Types].xml", serialize(raw_types, types, default=TYPES))
        self.package.put(self.part, serialize(self.raw, self.root, default=S))


def image(data: bytes, name: str) -> bytes:
    """A picture on one of a workbook's sheets, by its part name."""
    return held(Package(data, "workbook"), name, "xl/media/", "workbook")


def put_words(cell: ET.Element, text: str) -> None:
    cell.set("t", "inlineStr")
    holder = ET.SubElement(cell, q("is"))
    node = ET.SubElement(holder, q("t"))
    node.text = fit(text)
    if text != text.strip() or "\n" in text:
        node.set(XML_SPACE, "preserve")


def put_value(cell: ET.Element, value: Value) -> None:
    node = ET.SubElement(cell, q("v"))
    if isinstance(value, bool):
        cell.set("t", "b")
        node.text = "1" if value else "0"
    elif isinstance(value, Fault):
        cell.set("t", "e")
        node.text = value.code
    elif isinstance(value, str):
        cell.set("t", "str")
        node.text = value
    else:
        node.text = plain_number(value or 0.0)


def table_of(node: ET.Element, sheet: int) -> Table:
    start, end = area(node.get("ref") or "A1")
    top, bottom = start.row or 0, end.row or 0
    header = node.get("headerRowCount") != "0"
    return Table(
        sheet,
        top + header,
        bottom - int(node.get("totalsRowCount") or 0),
        start.col or 0,
        [column.get("name") or "" for column in node.iter(q("tableColumn"))],
    )


def shift_of(edit: dict[str, Any]) -> Shift:
    """An edit that adds or removes rows or columns."""
    kinds = {
        "insert_rows": (1, True), "delete_rows": (-1, True),
        "insert_columns": (1, False), "delete_columns": (-1, False),
    }  # fmt: skip
    kind = kinds.get(str(edit.get("op")))
    at, count = int(edit.get("at", -1)), int(edit.get("count") or 1)
    if kind is None or at < 0 or count < 1 or at >= (MAX_ROWS if kind[1] else MAX_COLS):
        raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
    return Shift(at, count * kind[0], kind[1])


def moved(keys: set[Key], index: int, shift: Shift) -> set[Key]:
    """Places on a sheet after its rows moved; what went is left out."""
    out = set()
    for sheet, r, c in keys:
        place = shift.place(r if shift.rows else c) if sheet == index else r
        if sheet != index:
            out.add((sheet, r, c))
        elif place is not None:
            out.add((sheet, place, c) if shift.rows else (sheet, r, place))
    return out


# CSV and TSV


class Delimited:
    """A .csv or .tsv file as one sheet of text cells."""

    def __init__(self, data: bytes, suffix: str) -> None:
        try:
            self.text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            self.text = data.decode("latin-1")
        self.delimiter = "\t" if suffix == ".tsv" else ","
        if suffix != ".tsv":
            try:
                self.delimiter = (
                    csv.Sniffer().sniff(self.text[:65536], delimiters=",;\t|").delimiter
                )
            except csv.Error:
                pass
        self.newline = "\r\n" if "\r\n" in self.text[:65536] else "\n"
        self.rows = [
            list(row) for row in csv.reader(io.StringIO(self.text), delimiter=self.delimiter)
        ]

    def model(self) -> dict[str, Any]:
        cells: list[list[Any]] = []
        cols, wide = 0, max((len(row) for row in self.rows[:MAX_ROWS]), default=0)
        rows = min(len(self.rows), MAX_ROWS)
        for r, row in enumerate(self.rows[:MAX_ROWS]):
            if len(cells) > MAX_CELLS:
                rows = r
                break
            for c, value in enumerate(row[:MAX_COLS]):
                if value != "":
                    cells.append(
                        [r, c, value, value, 0, "n" if NUMBER.match(value.strip()) else "s"]
                    )
                    cols = max(cols, c + 1)
        more = {
            **({"rows": len(self.rows)} if len(self.rows) > rows else {}),
            **({"cols": wide} if wide > MAX_COLS else {}),
        }
        return {
            "kind": "sheet",
            "styles": [],
            "sheets": [
                {
                    "index": 0,
                    "name": "Sheet1",
                    "hidden": False,
                    "rows": rows,
                    "cols": cols,
                    "cells": cells,
                    "widths": {},
                    "heights": {},
                    "merged": [],
                    "frozen": [0, 0],
                    "truncated": bool(more),
                    **({"more": more} if more else {}),
                }
            ],
        }

    def apply(self, edits: list[dict[str, Any]]) -> bytes:
        for edit in edits[:20_000]:
            if int(edit.get("sheet") or 0) != 0:
                raise AppError("bad_input", "That sheet isn't in this file.", 422)
            if edit.get("op"):
                shift = shift_of(edit)
                at, fresh = shift.at, max(0, shift.count)
                gone = at - min(0, shift.count)
                if shift.rows:
                    self.rows[at:gone] = [[] for _ in range(fresh)]
                else:
                    self.rows = [
                        row[:at] + [""] * fresh + row[gone:] if len(row) > at else row
                        for row in self.rows
                    ]
                continue
            r, c = position(str(edit.get("cell") or ""))
            if r >= MAX_ROWS or c >= MAX_COLS:
                raise AppError("bad_input", "That cell is beyond what Aether shows.", 422)
            while len(self.rows) <= r:
                self.rows.append([])
            row = self.rows[r]
            while len(row) <= c:
                row.append("")
            row[c] = str(edit.get("input") or "")
        out = io.StringIO()
        writer = csv.writer(out, delimiter=self.delimiter, lineterminator=self.newline)
        for row in self.rows:
            while row and row[-1] == "":
                row.pop()
            writer.writerow(row)
        return out.getvalue().encode("utf-8")


__all__ = [
    "MAX_COLS",
    "MAX_ROWS",
    "BadCell",
    "Delimited",
    "Workbook",
    "formatted",
    "letters",
    "parse_input",
    "position",
    "resolve",
]

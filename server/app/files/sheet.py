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
from collections.abc import Iterator
from contextlib import suppress
from datetime import datetime, timedelta
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .calc import Book, Cell, Fault, Key, Table, Value, recalculated
from .formula import Shift, area, filled, letters, tokens
from .ooxml import Package, damaged, relationships, resolve, serialize
from .rows import move

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
WORKSHEET = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
SHARED = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings"
STYLES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
CALC_CHAIN = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/calcChain"
TABLE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/table"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAX_ROWS = 5000  # Shown per sheet; the rest stays in the file, untouched.
MAX_COLS = 200
MAX_CELLS = 400_000  # Read from a whole workbook, and
MAX_LETTERS = 40_000_000  # so many letters in them.
DATE_FORMATS = {14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47}
BUILTIN = {
    0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%",
    5: '"$"#,##0_);("$"#,##0)', 6: '"$"#,##0_);[Red]("$"#,##0)',
    7: '"$"#,##0.00_);("$"#,##0.00)', 8: '"$"#,##0.00_);[Red]("$"#,##0.00)',
    11: "0.00E+00", 14: "m/d/yyyy", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy",
    18: "h:mm AM/PM", 19: "h:mm:ss AM/PM", 20: "h:mm", 21: "h:mm:ss", 22: "m/d/yyyy h:mm",
    37: "#,##0 ;(#,##0)", 38: "#,##0 ;[Red](#,##0)", 39: "#,##0.00;(#,##0.00)",
    40: "#,##0.00;[Red](#,##0.00)", 45: "mm:ss", 46: "[h]:mm:ss", 47: "mmss.0", 49: "@",
}  # fmt: skip
LOCKED = ("array", "dataTable")
# Functions whose result is an amount of the same kind as what they're given.
AMOUNTS = {"SUM", "AVERAGE", "MIN", "MAX", "MEDIAN", "SUMIF", "SUMIFS", "ROUND", "SUBTOTAL"}
NUMBER = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?([eE][+-]?\d+)?$")
CELL = re.compile(r"^([A-Z]{1,3})(\d{1,7})$")
# Workbook children that come before calcPr (CT_Workbook's order).
BEFORE_CALC = ("sheets", "functionGroups", "externalReferences", "definedNames")


def q(tag: str, ns: str = S) -> str:
    return f"{{{ns}}}{tag}"


class BadCell(AppError):
    """What should name a cell doesn't."""


def position(ref: str) -> tuple[int, int]:
    """'B3' -> (row 2, column 1), both from 0."""
    match = CELL.match(ref.upper().replace("$", ""))
    if not match:
        raise BadCell("bad_input", f"“{ref[:20]}” isn't a cell.", 422)
    column = 0
    for char in match.group(1):
        column = column * 26 + ord(char) - 64
    return int(match.group(2)) - 1, column - 1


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
    if hours > 23 or minutes > 59 or seconds > 59:
        return None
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


def general(value: float) -> str:
    if value.is_integer() and abs(value) < 1e11:
        return str(int(value))
    shown = f"{value:.10g}"
    return shown if "e" not in shown else f"{value:.5E}"


def serial_date(value: float, epoch1904: bool) -> datetime:
    base = datetime(1904, 1, 1) if epoch1904 else datetime(1899, 12, 30)
    return base + timedelta(days=value)


def is_date_format(code: str) -> bool:
    plain = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", code)
    return bool(re.search(r"[dmyhs]", plain, re.I)) and not re.search(r"[0#?]", plain)


def formatted(value: float, code: str, epoch1904: bool) -> str:
    """A number as its format code shows it, for the formats people use: decimals,
    thousands, percentages, currency signs, negatives in brackets, dates and times."""
    sections = (code or "General").split(";")
    section = sections[1] if value < 0 and len(sections) > 1 else sections[0]
    shown = abs(value) if value < 0 and len(sections) > 1 else value
    if section in ("General", "@", ""):
        return general(value)
    if is_date_format(section):
        try:
            moment = serial_date(value, epoch1904)
        except (OverflowError, ValueError):
            return general(value)
        plain = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", section).lower()
        date = f"{moment.month}/{moment.day}/{moment.year}"
        if "mmm" in plain:
            date = (
                moment.strftime("%b ")
                + (f"{moment.day}, " if "d" in plain else "")
                + str(moment.year)
            )
        hour = moment.hour % 12 or 12
        clock = (
            f"{hour}:{moment.minute:02d} {'PM' if moment.hour >= 12 else 'AM'}"
            if "am/pm" in plain
            else f"{moment.hour}:{moment.minute:02d}"
        )
        has_date = bool(re.search(r"[dy]", plain))
        has_time = bool(re.search(r"h|s|:mm", plain))
        if has_date and has_time:
            return f"{date} {clock}"
        return clock if has_time else date
    clean = re.sub(
        r'"([^"]*)"|\\(.)|\[[^\]]*\]|_.|\*.', lambda m: m.group(1) or m.group(2) or "", section
    )
    percent = "%" in clean
    amount = shown * 100 if percent else shown
    match = re.search(r"\.([0#?]+)", clean)
    decimals = len(match.group(1)) if match else 0
    if "E+" in clean.upper():
        return f"{amount:.{decimals}E}"
    digits = re.search(r"[0#?][0#?,.]*", clean)
    grouped = bool(digits and "," in digits.group(0).split(".")[0])
    text = f"{amount:,.{decimals}f}" if grouped else f"{amount:.{decimals}f}"
    if not digits:
        return general(value)
    before, after = clean[: digits.start()], clean[digits.end() :]
    return f"{before}{text}{after}".strip()


class Workbook:
    """One .xlsx workbook, read for the reader and edited by cell."""

    def __init__(self, data: bytes) -> None:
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
        sheets = self.root.find(q("sheets"))
        for node in sheets if sheets is not None else []:
            kind, target, external = self.rels.get(node.get(q("id", R)) or "", ("", "", True))
            if kind == WORKSHEET and not external and self.package.has(target):
                self.sheets.append(
                    (
                        node.get("name") or "Sheet",
                        target,
                        node.get("state") in ("hidden", "veryHidden"),
                    )
                )
        if not self.sheets:
            raise damaged("workbook")
        self.strings = self.shared()
        self.letters = 0  # How many the cells read so far hold.
        self.custom: dict[int, str] = {}  # The workbook's own number formats.
        self.formats, self.styles = self.read_styles()
        # While it's edited: the sheets as read, which of them changed, and the styles.
        self.loaded: dict[int, tuple[bytes, ET.Element]] = {}
        self.dirty: set[int] = set()
        self.formats_root: ET.Element | None = None
        self.formats_raw = b""
        self.styles_part = ""

    def shared(self) -> list[str]:
        found = [t for k, t, e in self.rels.values() if k == SHARED and not e]
        if not found or not self.package.has(found[0]):
            return []
        root = self.package.xml(found[0])
        return [
            "".join(node.text or "" for node in item.iter(q("t")) if not in_phonetic(item, node))
            for item in root.findall(q("si"))
        ]

    def read_styles(self) -> tuple[list[str], list[dict[str, Any]]]:
        found = [t for k, t, e in self.rels.values() if k == STYLES and not e]
        if not found or not self.package.has(found[0]):
            return [], []
        root = self.package.xml(found[0])
        custom = self.custom = {
            int(node.get("numFmtId") or 0): node.get("formatCode") or "General"
            for node in root.findall(f"{q('numFmts')}/{q('numFmt')}")
        }
        fonts: list[dict[str, Any]] = []
        for font in root.findall(f"{q('fonts')}/{q('font')}"):
            color = font.find(q("color"))
            bold, italic = font.find(q("b")), font.find(q("i"))
            fonts.append(
                {
                    "b": bold is not None and bold.get("val") not in ("0", "false"),
                    "i": italic is not None and italic.get("val") not in ("0", "false"),
                    "u": font.find(q("u")) is not None,
                    "color": argb(color.get("rgb")) if color is not None else "",
                }
            )
        fills = []
        for fill in root.findall(f"{q('fills')}/{q('fill')}"):
            pattern = fill.find(q("patternFill"))
            color = pattern.find(q("fgColor")) if pattern is not None else None
            solid = pattern is not None and pattern.get("patternType") == "solid"
            fills.append(argb(color.get("rgb")) if solid and color is not None else "")
        formats: list[str] = []
        styles: list[dict[str, Any]] = []
        for xf in root.findall(f"{q('cellXfs')}/{q('xf')}"):
            number = int(xf.get("numFmtId") or 0)
            formats.append(custom.get(number) or BUILTIN.get(number, "General"))
            font_id = int(xf.get("fontId") or 0)
            looks: dict[str, Any] = fonts[font_id] if font_id < len(fonts) else {}
            fill_id = int(xf.get("fillId") or 0)
            align = xf.find(q("alignment"))
            style: dict[str, Any] = {k: v for k, v in looks.items() if v}
            if fill_id < len(fills) and fills[fill_id]:
                style["fill"] = fills[fill_id]
            if align is not None:
                if align.get("horizontal") in ("center", "right", "left"):
                    style["align"] = align.get("horizontal")
                if align.get("wrapText") in ("1", "true"):
                    style["wrap"] = True
            if number in DATE_FORMATS or is_date_format(formats[-1]):
                style["date"] = True
            styles.append(style)
        return formats, styles

    def model(self) -> dict[str, Any]:
        sheets = []
        total = self.letters = 0
        for index, (name, part, hidden) in enumerate(self.sheets):
            sheet = self.sheet_model(part, total)
            total += len(sheet["cells"])
            sheets.append({"index": index, "name": name, "hidden": hidden, **sheet})
        return {"kind": "sheet", "styles": self.styles, "sheets": sheets}

    def sheet_model(self, part: str, already: int) -> dict[str, Any]:
        root = self.package.xml(part)
        cells: list[list[Any]] = []
        rows = cols = 0
        truncated = False
        shares = shared_formulas(root)
        widths: dict[int, float] = {}
        heights: dict[int, float] = {}
        for col in root.findall(f"{q('cols')}/{q('col')}"):
            width = float(col.get("width") or 0)
            hidden = col.get("hidden") in ("1", "true")
            for index in range(
                int(col.get("min") or 1) - 1, min(int(col.get("max") or 1), MAX_COLS)
            ):
                widths[index] = 0 if hidden else round(width * 7 + 5)
        data = root.find(q("sheetData"))
        for row in data if data is not None else []:
            r = int(row.get("r") or 0) - 1 if row.get("r") else rows
            if r >= MAX_ROWS or already + len(cells) > MAX_CELLS or self.letters > MAX_LETTERS:
                truncated = True
                break
            if row.get("ht") and row.get("customHeight") in ("1", "true"):
                heights[r] = round(float(row.get("ht") or 15) * 4 / 3)
            if row.get("hidden") in ("1", "true"):
                heights[r] = 0
            column = -1
            for cell in row.findall(q("c")):
                ref = cell.get("r")
                try:
                    column = position(ref)[1] if ref else column + 1
                except BadCell:
                    continue
                if column >= MAX_COLS:
                    truncated = True
                    continue
                shown, typed, kind = self.cell(cell, formula_of(cell, shares))
                if shown == "" and typed == "" and cell.get("s") is None:
                    continue
                style = int(cell.get("s") or 0)
                cells.append([r, column, shown, typed, style, kind])
                rows, cols = max(rows, r + 1), max(cols, column + 1)
                self.letters += len(shown) + len(typed)
        merged = []
        for node in root.findall(f"{q('mergeCells')}/{q('mergeCell')}"):
            ref = node.get("ref") or ""
            if ":" in ref:
                with suppress(BadCell):
                    merged.append([n for corner in ref.split(":", 1) for n in position(corner)])
        frozen = [0, 0]
        pane = root.find(f"{q('sheetViews')}/{q('sheetView')}/{q('pane')}")
        if pane is not None and pane.get("state") in ("frozen", "frozenSplit"):
            frozen = [int(float(pane.get("ySplit") or 0)), int(float(pane.get("xSplit") or 0))]
        return {
            "rows": rows,
            "cols": cols,
            "cells": cells,
            "widths": {str(k): v for k, v in widths.items()},
            "heights": {str(k): v for k, v in heights.items()},
            "merged": merged,
            "frozen": frozen,
            "truncated": truncated,
        }

    def cell(self, cell: ET.Element, words: str = "") -> tuple[str, str, str]:
        """(shown, as typed, kind) for one cell, given its formula's words. Kinds: s text,
        n number, b TRUE/FALSE, e error, f formula, shared (an array formula, left for
        Excel)."""
        kind = cell.get("t") or "n"
        formula = cell.find(q("f"))
        value = cell.find(q("v"))
        raw = value.text if value is not None and value.text is not None else ""
        if kind == "d":  # A date in words, as Office's "Strict" files have them.
            with suppress(ValueError):
                raw = str((datetime.fromisoformat(raw) - datetime(1899, 12, 30)) / timedelta(1))
        style = int(cell.get("s") or 0)
        dated = style < len(self.styles) and bool(self.styles[style].get("date"))
        typed = ""
        if kind == "s":
            try:
                shown = self.strings[int(raw)]
            except (ValueError, IndexError):
                shown = ""
        elif kind == "inlineStr":
            node = cell.find(q("is"))
            shown = "".join(t.text or "" for t in node.iter(q("t"))) if node is not None else ""
        elif kind == "b":
            shown = "TRUE" if raw == "1" else "FALSE"
        elif kind in ("str", "e"):
            shown = raw
        elif raw:
            try:
                number = float(raw)
                code = self.formats[style] if style < len(self.formats) else "General"
                shown = formatted(number, code, self.epoch1904)
                typed = shown if dated else general(number)
            except (ValueError, OverflowError):
                shown = raw
        else:
            shown = ""
        if formula is not None:
            locked = formula.get("t") in LOCKED
            return shown, "=" + words if words else shown, "shared" if locked else "f"
        simple = {"s": "s", "inlineStr": "s", "str": "s", "b": "b", "e": "e"}.get(kind, "n")
        return shown, typed or shown, simple

    # Editing

    def apply(self, edits: list[dict[str, Any]]) -> bytes:
        """Edits in order, each on the workbook as the ones before left it. {"cell": "B7",
        "input": "12%"} types into a cell (an empty one with a "like" takes that cell's look);
        {"op": "insert_rows", "at": 13, "count": 2} puts two rows before the fourteenth, and
        delete_rows, insert_columns and delete_columns do as they say."""
        before = self.book()
        typed: set[Key] = set()
        touched: set[Key] = set()
        moves: list[tuple[int, Shift]] = []
        for edit in edits[:20_000]:
            index = int(edit.get("sheet") or 0)
            if not 0 <= index < len(self.sheets):
                raise AppError("bad_input", "That sheet isn't in this workbook.", 422)
            if edit.get("op"):
                shift = shift_of(edit)
                hit = move(self, index, shift)
                typed, touched = moved(typed, index, shift), moved(touched, index, shift) | hit
                moves.append((index, shift))
                continue
            r, c = position(str(edit.get("cell") or ""))
            if r >= MAX_ROWS or c >= MAX_COLS:
                raise AppError("bad_input", "That cell is beyond what Aether shows.", 422)
            self.set(
                index, r, c, str(edit.get("input") or "")[:32_767], str(edit.get("like") or "")
            )
            typed.add((index, r, c))
        self.widen_tables(typed)
        if before is not None:
            self.work_out(before, typed, touched, moves)
        for index in sorted(self.dirty):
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
        names = {
            (node.get("name") or "").casefold(): node.text
            for node in self.root.findall(f"{q('definedNames')}/{q('definedName')}")
            if node.text and not (node.get("name") or "").startswith("_xlnm")
        }
        return Book([name for name, _, _ in self.sheets], cells, names, tables, self.epoch1904)

    def calculable(self, cell: ET.Element, shares: Shares) -> Cell:
        kind, value = cell.get("t") or "n", cell.find(q("v"))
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

    def work_out(
        self, before: Book, typed: set[Key], touched: set[Key], moves: list[tuple[int, Shift]]
    ) -> None:
        """The formulas that rest on what changed, worked out and written into their cells.
        Where Aether can't, the old result goes: the reader shows the formula instead."""
        after = self.book()
        if after is None:
            return

        def origin(key: Key) -> Key | None:
            for index, shift in reversed(moves):
                if key[0] == index:
                    place = shift.undone().place(key[1] if shift.rows else key[2])
                    if place is None:
                        return None
                    key = (index, place, key[2]) if shift.rows else (index, key[1], place)
            return key

        results, lost = recalculated(before, after, typed, touched, origin)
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
        if self.code(int(base.get("numFmtId") or 0)) != "General":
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
            cell.set("t", "inlineStr")
            holder = ET.SubElement(cell, q("is"))
            node = ET.SubElement(holder, q("t"))
            node.text = re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
            if value != value.strip() or "\n" in value:
                node.set(XML_SPACE, "preserve")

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
            if self.code(number) not in ("General", "@"):
                found.append(number)
        dates = [n for n in found if n in DATE_FORMATS or is_date_format(self.code(n))]
        times = ("op", "*") in parts
        percent = [n for n in found if "%" in self.code(n)]
        best = [n for n in found if n not in percent] or ([] if times else percent)
        if not best or (len(dates) > 1 and ("op", "-") in parts):
            return None
        return self.number_style(current, best[0])

    def code(self, number: int) -> str:
        return self.custom.get(number) or BUILTIN.get(number, "General")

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


Shares = dict[str, tuple[str, int, int]]


def shared_formulas(root: ET.Element) -> Shares:
    """The formulas that cells of a sheet share, by number: the words, and where they stand."""
    found: Shares = {}
    for cell in root.iter(q("c")):
        formula = cell.find(q("f"))
        if formula is not None and formula.get("t") == "shared" and formula.text:
            found[formula.get("si") or ""] = (formula.text, *position(cell.get("r") or "A1"))
    return found


def formula_of(cell: ET.Element, shares: Shares) -> str:
    """The words of a cell's formula, also where it shares another cell's."""
    formula = cell.find(q("f"))
    if formula is None:
        return ""
    if formula.get("t") == "shared" and (formula.get("si") or "") in shares:
        text, r, c = shares[formula.get("si") or ""]
        row, column = position(cell.get("r") or "A1")
        return filled(text, row - r, column - c)
    return formula.text or ""


def cells_of(root: ET.Element, row: int | None = None) -> Iterator[tuple[int, int, ET.Element]]:
    """A sheet's cells with their places, or one row's."""
    data = root.find(q("sheetData"))
    for line in data if data is not None else []:
        if row is None or int(line.get("r") or 0) == row + 1:
            for cell in line.findall(q("c")):
                yield *position(cell.get("r") or "A1"), cell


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


def in_phonetic(item: ET.Element, node: ET.Element) -> bool:
    """Japanese reading hints (rPh) aren't the cell's text."""
    for phonetic in item.findall(q("rPh")):
        if any(t is node for t in phonetic.iter(q("t"))):
            return True
    return False


def argb(value: str | None) -> str:
    if not value or len(value) not in (6, 8):
        return ""
    rgb = value[-6:]
    return "" if rgb.upper() in ("000000",) and len(value) == 8 and value[:2] == "00" else f"#{rgb}"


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
        truncated = len(self.rows) > MAX_ROWS
        cols = 0
        for r, row in enumerate(self.rows[:MAX_ROWS]):
            if len(row) > MAX_COLS:
                truncated = True
            for c, value in enumerate(row[:MAX_COLS]):
                if value != "":
                    cells.append(
                        [r, c, value, value, 0, "n" if NUMBER.match(value.strip()) else "s"]
                    )
                    cols = max(cols, c + 1)
        return {
            "kind": "sheet",
            "styles": [],
            "sheets": [
                {
                    "index": 0,
                    "name": "Sheet1",
                    "hidden": False,
                    "rows": min(len(self.rows), MAX_ROWS),
                    "cols": cols,
                    "cells": cells,
                    "widths": {},
                    "heights": {},
                    "merged": [],
                    "frozen": [0, 0],
                    "truncated": truncated,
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


__all__ = ["Delimited", "Workbook", "letters", "position", "parse_input", "formatted", "resolve"]

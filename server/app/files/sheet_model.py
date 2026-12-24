"""A workbook as the reader shows it: the cells of each sheet with what they say and how they
look, their sizes, and what else lies on it.

A cell is a list: row, column, what it shows, what was typed, its style's number, its kind (s
words, n number, b TRUE or FALSE, e error, f formula, shared an array formula, left for Excel)
and, only when there's more to say, a dict:

- `t` the text with the room its format leaves (a tab where the cell's spare width goes), `c` its
  colour, `as` what a formula gave when that's no number (s, b, e), `runs` words with looks of
  their own;
- `fill`, `bar`, `icon`, `bare`: what a colour scale, a data bar or a set of icons puts there."""

from __future__ import annotations

import re
from contextlib import suppress
from datetime import datetime, timedelta
from time import monotonic
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from .calc import Calculator, Fault, Value
from .number_format import exact, general, read, shown
from .ooxml import relationships
from .sheet_cells import (
    LOCKED,
    BadCell,
    Shares,
    column_of,
    formula_of,
    shared_formulas,
    unsolved,
)
from .sheet_drawings import Kept, Sizes, areas, drawings, notes
from .sheet_lists import Box, lists_of, words_for
from .sheet_looks import Look, digit_width, font_of, named, number, q
from .sheet_rules import MOST, SECONDS, Rules, rules_of
from .sheet_tables import corners, painted

if TYPE_CHECKING:
    from .sheet import Workbook

MAX_ROWS = 20_000  # Shown per sheet; the rest stays in the file, untouched.
MAX_COLS = 200
CHARTS = 100_000  # Where the numbers of sheets that are charts begin: they have no cells.
MAX_CELLS = 400_000  # Read from a whole workbook, and
MAX_LETTERS = 40_000_000  # so many letters in them.
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ESCAPED = re.compile(r"_x([0-9A-Fa-f]{4})_")
C, V, F, IS, T, RUN, PHONETIC = (q(tag) for tag in ("c", "v", "f", "is", "t", "r", "rPh"))
KINDS = {"s": "s", "inlineStr": "s", "str": "s", "b": "b", "e": "e"}
FILLS = {V, F, IS}  # A cell with none of them says nothing.
Spot = tuple[int, int]


def unescaped(text: str) -> str:
    """Characters XML can't hold are written _x000D_ in Office's files."""

    def one(match: re.Match[str]) -> str:
        code = int(match[1], 16)
        return "" if code < 32 and code not in (9, 10) else chr(code)

    return ESCAPED.sub(one, text) if "_x" in text else text


def words_of(item: ET.Element) -> str:
    """What a string says, without Japanese reading hints."""
    if item.find(PHONETIC) is None:
        return unescaped("".join(node.text or "" for node in item.iter(T)))
    parts = [one for one in item if one.tag != PHONETIC]
    return unescaped("".join(t.text or "" for one in parts for t in one.iter(T)))


def typed_date(value: float, epoch1904: bool, elapsed: bool = False) -> str:
    """A date as the bar over the sheet has it, whatever its cell shows."""
    if elapsed and value >= 1:
        code = "[h]:mm:ss"
    elif 0 <= value < 1:
        code = "h:mm:ss AM/PM"
    else:
        code = "m/d/yyyy" if float(value).is_integer() else "m/d/yyyy h:mm:ss AM/PM"
    return shown(value, code, epoch1904).text


def filled(cell: ET.Element) -> bool:
    return any(part.tag in FILLS for part in cell)


def last_filled(data: ET.Element | None) -> int:
    """The number of the last row with something in it: many sheets have looks for rows far
    below what they say."""
    rows = list(data) if data is not None else []
    for at in range(len(rows) - 1, -1, -1):
        if any(filled(cell) for cell in rows[at]):
            return int(number(rows[at].get("r"), at + 1))
    return 0


class View:
    """One reading of a workbook."""

    def __init__(self, book: Workbook, bare: bool = False) -> None:
        self.book, self.looks, self.bare = book, book.looks, bare
        self.given = len(book.looks.formats)  # The styles that the file has.
        self.letters = 0
        self.until = monotonic() + SECONDS
        self.asked = MOST  # Cells the rules may still look at.
        self.digit = digit_width(self.looks.plain)
        self.rich: dict[int, list[list[Any]]] = {}  # Words with looks, as they're come upon.
        # For charts: every sheet's cells, with their values, and the rows and columns it hides.
        self.charted = any("/charts/" in name for name in book.package.infos)
        self.kept: dict[int, dict[Spot, tuple[Value, str, int]]] = {}
        self.hidden: dict[int, tuple[set[int], set[int]]] = {}
        self.calculator: Calculator | None = None
        self.sizes: list[Sizes] = []
        self.unsolved = False  # A formula has no result in the file.
        self.lists: list[tuple[int, list[Box], str]] = []  # Cells filled in from a list.

    def model(self) -> dict[str, Any]:
        sheets: list[dict[str, Any]] = []
        total = 0
        for index, (name, part, hidden) in enumerate(self.book.sheets):
            sheet = self.sheet(index, part, total)
            total += len(sheet["cells"])
            sheets.append({"index": index, "name": name, "hidden": hidden, **sheet})
        for (_, part, _), sheet, sizes in zip(self.book.sheets, sheets, self.sizes, strict=True):
            things = self.drawn(part, sizes)
            if things:
                sheet["drawings"] = things
        self.choices(sheets)
        views = self.book.root.find(f"{q('bookViews')}/{q('workbookView')}")
        active = int(number(views.get("activeTab"))) if views is not None else 0
        if not self.bare and self.book.charts:
            sheets = [self.chart(at) if chart else sheets[at] for chart, at in self.book.tabs]
        plain = {"font": self.looks.plain["font"], "size": self.looks.plain["size"]}
        if self.looks.ink != "#000000":
            plain["color"] = self.looks.ink
        return {
            "kind": "sheet",
            "styles": self.looks.styles,
            "plain": plain,
            "active": sheets[active if active < len(sheets) else 0]["index"] if sheets else 0,
            "sheets": sheets,
        }

    def choices(self, sheets: list[dict[str, Any]]) -> None:
        """What there is to choose where a cell has a drop-down list."""
        said: dict[int, dict[Spot, str]] = {}

        def seen(index: int, box: Box) -> list[str]:
            if index not in said:
                said[index] = {(cell[0], cell[1]): cell[2] for cell in sheets[index]["cells"]}
            top, left, bottom, right = box
            spots = ((r, c) for r in range(top, min(bottom, top + 2000) + 1)
                     for c in range(left, min(right, left + 20) + 1))  # fmt: skip
            return [said[index].get(spot, "") for spot in spots]

        names = [name for name, _, _ in self.book.sheets]
        for index, boxes, says in self.lists:
            here = (index, *boxes[0][:2])
            words = words_for(says, here, names, self.book.names(), seen, self.calculate)
            if words:
                sheets[index].setdefault("choices", []).append([boxes, words])

    def chart(self, at: int) -> dict[str, Any]:
        """A sheet that is one chart."""
        name, part, hidden = self.book.charts[at]
        nothing: dict[str, Any] = {"cells": [], "merged": [], "widths": {}, "heights": {}}
        return {
            "index": CHARTS + at,
            "name": name,
            "hidden": hidden,
            "chart": True,
            "rows": 0,
            "cols": 0,
            "frozen": [0, 0],
            "truncated": False,
            "drawings": self.drawn(part, Sizes(64, 20))[:1],
            **nothing,
        }

    # One sheet

    def sheet(self, index: int, part: str, already: int) -> dict[str, Any]:
        # Read already when formulas were worked out in it.
        loaded = self.book.loaded.get(index)
        root = loaded[1] if loaded else self.book.package.xml(part)
        sizes, col_styles = self.columns(root)
        cells: list[list[Any]] = []
        values: dict[Spot, Value] = {}
        ruled = root.find(q("conditionalFormatting")) is not None or any(root.iter(RULES))
        rows = cols = 0
        more: dict[str, int] = {}  # How far it goes, where that's beyond what's shown.
        shares = shared_formulas(root)
        hidden: list[int] = []
        row_styles: dict[str, int] = {}
        fitted: list[int] = []  # Rows that are as high as their words need.
        kept = self.kept[index] = {}
        data = root.find(q("sheetData"))
        styles, plain_size = self.looks.styles, self.looks.plain["size"]
        view = root.find(f"{q('sheetViews')}/{q('sheetView')}")
        noughts = view is not None and view.get("showZeros") in ("0", "false")
        painted_ones = [self.paints(style) for style in range(len(styles))]
        at = -1
        for row in data if data is not None else []:
            at = int(number(row.get("r"), at + 2)) - 1
            r = at
            if r >= MAX_ROWS or already + len(cells) > MAX_CELLS or self.letters > MAX_LETTERS:
                last = last_filled(data)
                if last > r:
                    more["rows"] = last
                break
            tall = row.get("ht")
            if row.get("hidden") in ("1", "true"):
                sizes.heights[r] = 0
                hidden.append(r)
            elif tall:
                sizes.heights[r] = round(number(tall, 15) * 4 / 3)
            if row.get("s") and row.get("customFormat") in ("1", "true"):
                style = int(number(row.get("s")))
                if self.paints(style):
                    row_styles[str(r)] = style
            largest, wraps = 0.0, False
            column = -1
            for cell in row.findall(C):
                ref = cell.get("r")
                try:
                    column = column_of(ref) if ref else column + 1
                except BadCell:
                    continue
                if column >= MAX_COLS:
                    if filled(cell):
                        more["cols"] = max(more.get("cols", 0), column + 1)
                    continue
                said = cell.get("s") or ""
                style = int(said) if said.isdigit() and int(said) < self.given else 0
                found = self.cell(cell, style, shares)
                value = found.pop()
                if noughts and value == 0 and value is not False:
                    found[0] = ""  # The sheet says to leave them out.
                    if len(found) > 3:
                        found[3].pop("t", None)
                text, typed = found[0], found[1]
                if ruled:
                    values[r, column] = value
                if self.charted:
                    kept[r, column] = value, text, style
                known = style < len(styles)
                if not text and not typed and not (known and painted_ones[style]):
                    continue
                cells.append([r, column, text, typed, style, *found[2:]])
                rows = r + 1
                if column >= cols:
                    cols = column + 1
                self.letters += len(text) + len(typed)
                if known and not tall:
                    look = styles[style]
                    largest = max(largest, look.get("size", 0))
                    wraps = wraps or bool(look.get("wrap"))
            if not tall and r not in sizes.heights:
                if largest > plain_size:
                    sizes.heights[r] = line_height(largest)
                if wraps:
                    fitted.append(r)
        if not self.bare:
            self.dressed(index, part, root, cells, values, hidden, rows, cols)
            self.lists += [(index, *one) for one in lists_of(root)]
        self.sizes.append(sizes)
        unseen = {c for c, width in sizes.widths.items() if not width}
        self.hidden[index] = set(hidden), unseen
        merged = [
            list(box)
            for node in root.findall(f"{q('mergeCells')}/{q('mergeCell')}")
            if (box := corners(node.get("ref") or "")) and box[:2] != box[2:]
        ]
        sheet: dict[str, Any] = {
            "rows": rows,
            "cols": cols,
            "cells": cells,
            "row": sizes.height,
            "col": sizes.width,
            "widths": {str(k): v for k, v in sizes.widths.items()},
            "heights": {str(k): v for k, v in sizes.heights.items()},
            "merged": merged,
            "frozen": self.frozen(root),
            "truncated": bool(more),
        }
        extras = {
            "more": more,
            "row_styles": row_styles,
            "col_styles": col_styles,
            "fitted": fitted,
            "notes": self.noted(part),
            "links": self.links(root, part),
            **self.seen(root),
        }
        return {**sheet, **{key: value for key, value in extras.items() if value not in ({}, [])}}

    def paints(self, style: int) -> bool:
        """Whether a cell with nothing in it is still something to see."""
        look = self.looks.styles[style] if style < len(self.looks.styles) else {}
        return "fill" in look or "border" in look

    def columns(self, root: ET.Element) -> tuple[Sizes, dict[str, int]]:
        said = root.find(q("sheetFormatPr"))
        said = said if said is not None else ET.Element("none")
        base = self.digit * number(said.get("baseColWidth"), 8) + 5
        width = said.get("defaultColWidth")
        sizes = Sizes(
            self.wide(number(width)) if width else -(-base // 8) * 8,
            round(number(said.get("defaultRowHeight"), 15) * 4 / 3),
        )
        if said.get("zeroHeight") in ("1", "true"):
            sizes.height = 0
        styles: dict[str, int] = {}
        for col in root.findall(f"{q('cols')}/{q('col')}"):
            first = int(number(col.get("min"), 1)) - 1
            last = min(int(number(col.get("max"), 1)), MAX_COLS)
            hidden = col.get("hidden") in ("1", "true")
            wide = 0 if hidden else self.wide(number(col.get("width")))
            style = int(number(col.get("style")))
            for index in range(first, last):
                if hidden or wide:
                    sizes.widths[index] = wide
                if style and self.paints(style):
                    styles[str(index)] = style
        return sizes, styles

    def wide(self, width: float) -> int:
        """A column's width in pixels: it's counted in digits of the workbook's plain font."""
        return int((256 * width + int(128 / self.digit)) / 256 * self.digit)

    # One cell

    def cell(self, cell: ET.Element, style: int, shares: Shares) -> list[Any]:
        """What it shows, what was typed, its kind, what more there is to it, and its value."""
        book, looks = self.book, self.looks
        kind = cell.get("t") or "n"
        formula, value = cell.find(F), cell.find(V)
        raw = value.text or "" if value is not None else ""
        code = looks.formats[style] if style < len(looks.formats) else "General"
        own = looks.own[style] if style < len(looks.own) else {}
        more: dict[str, Any] = {}
        found: Value = None
        text = typed = ""
        if kind == "d":  # A date in words, as Office's "Strict" files have them.
            with suppress(ValueError):
                raw = str((datetime.fromisoformat(raw) - datetime(1899, 12, 30)) / timedelta(1))
        if kind == "s":
            spot = int(raw) if raw.isdigit() else -1
            if 0 <= spot < len(book.strings):
                text = typed = book.strings[spot]
                if spot in book.rich:
                    if spot not in self.rich:
                        self.rich[spot] = self.runs(book.rich[spot])
                    if self.rich[spot]:
                        more["runs"] = self.rich[spot]
            found = text
        elif kind == "inlineStr":
            node = cell.find(IS)
            if node is not None:
                text = typed = words_of(node)
                runs = self.runs(node)
                if runs:
                    more["runs"] = runs
            found = text
        elif kind == "b":
            text = typed = "TRUE" if raw == "1" else "FALSE"
            found = raw == "1"
        elif kind == "e":
            text = typed = raw
            found = Fault(raw)
        elif kind == "str":
            text = typed = unescaped(raw)
            found = text
        elif raw:
            if code == "@":  # A number that's kept as text stands to the left, as words do.
                more["as"] = "s"
            try:
                number_ = found = float(raw)
                if code == "General":
                    text, typed = general(number_), exact(number_)
                else:
                    seen = shown(number_, code, book.epoch1904)
                    text = seen.text
                    typed = self.typed(number_, code, own)
                    if seen.laid:
                        more["t"] = seen.laid
                    if seen.colour:
                        more["c"] = looks.palette.shade(seen.colour)
            except (ValueError, OverflowError):
                text = typed = raw
        if isinstance(found, str) and text and code not in ("General", "@"):
            seen = shown(found, code)
            text = seen.text
            if seen.laid and "runs" not in more:
                more["t"] = seen.laid
            if seen.colour:
                more["c"] = looks.palette.shade(seen.colour)
        simple = KINDS.get(kind, "n")
        if formula is not None:
            words = formula_of(cell, shares)
            if simple != "n":
                more["as"] = simple
            locked = formula.get("t") in LOCKED
            typed = "=" + words if words else typed
            simple = "shared" if locked else "f"
            if unsolved(cell):
                self.unsolved = more["open"] = True
        return [text, typed, simple, *([more] if more else []), found]

    def typed(self, value: float, code: str, own: Look) -> str:
        """A number as it would be typed: a date with its year, a percentage with its sign."""
        if own.get("date"):
            elapsed = any(kind == "elapsed" for kind, _ in read(code)[0].pieces)
            return typed_date(value, self.book.epoch1904, elapsed)
        if own.get("percent"):
            return exact(round(value * 100, 10)) + "%"
        return exact(value)

    def runs(self, item: ET.Element) -> list[list[Any]]:
        """Words with looks of their own: [text, look]…, or nothing for plain ones."""
        found: list[list[Any]] = []
        special = False
        for one in item:
            if one.tag == T:
                found.append([unescaped(one.text or ""), {}])
            elif one.tag == RUN:
                text, props = one.find(T), one.find(q("rPr"))
                look: Look = {}
                if props is not None:
                    said = font_of(props)
                    colour = self.looks.palette.colour(said.pop("color", ""))
                    # What a run doesn't say it isn't: its letters are described in full.
                    look = {"b": False, "i": False, "u": False, "s": False, **said}
                    look["color"] = colour or "#000000"
                    special = True
                found.append([unescaped(text.text or "") if text is not None else "", look])
        return found if special else []

    # What lies over the cells

    def dressed(
        self,
        index: int,
        part: str,
        root: ET.Element,
        cells: list[list[Any]],
        values: dict[Spot, Value],
        hidden: list[int],
        rows: int,
        cols: int,
    ) -> None:
        """Tables, pivot tables and rules put their looks on the cells."""
        low, far = rows - 1, cols - 1
        under: dict[Spot, int] = {}
        for one in painted(self.book.package, part, self.looks, hidden):
            for spot in one.cells(low, far):
                under[spot] = one.layer(*spot, self.looks)
        rules = rules_of(root, self.looks, low, far) if values else []
        marks = {}
        if rules:
            tried = Rules(
                index, values, self.looks, self.calculate, self.book.epoch1904, self.until
            )
            self.asked = tried.apply(rules, self.asked)
            marks = tried.found
        if not under and not marks:
            return
        there: set[Spot] = set()
        for cell in cells:
            spot = cell[0], cell[1]
            there.add(spot)
            mark = marks.get(spot)
            over = self.looks.layer(tuple(reversed(mark.looks))) if mark and mark.looks else 0
            if over or spot in under:
                cell[4] = self.looks.over(cell[4], under.get(spot, 0), over)
            if mark:
                self.mark(cell, mark, values.get(spot))
        for spot in sorted({*under, *marks} - there):  # Empty ones that have a ground, or lines.
            mark = marks.get(spot)
            over = self.looks.layer(tuple(reversed(mark.looks))) if mark and mark.looks else 0
            style = self.looks.over(0, under.get(spot, 0), over)
            if self.paints(style):
                cells.append([*spot, "", "", style, "n"])

    def mark(self, cell: list[Any], mark: Any, value: Value) -> None:
        more: dict[str, Any] = cell[6] if len(cell) > 6 else {}
        if mark.code and isinstance(value, float):
            seen = shown(value, mark.code, self.book.epoch1904)
            cell[2] = seen.text
            more.pop("t", None)
            if seen.laid:
                more["t"] = seen.laid
        for key in ("fill", "bar", "icon", "bare"):
            if getattr(mark, key):
                more[key] = getattr(mark, key)
        if more and len(cell) == 6:
            cell.append(more)

    def calculate(self) -> Calculator | None:
        """For rules that ask a formula: the workbook as it was saved."""
        if self.calculator is None:
            book = self.book.book()
            if book is not None:
                cells = book.cells

                def look(key: tuple[int, int, int]) -> Value:
                    found = cells.get(key)
                    return found.value if found else None

                self.calculator = Calculator(book, look)
        return self.calculator

    # What else is on a sheet

    def numbers(self, ref: str, hidden: bool) -> list[Kept] | None:
        """The cells a chart stands on, those of hidden rows and columns only if it says so."""
        names = {name.casefold(): at for at, (name, _, _) in enumerate(self.book.sheets)}
        found: list[Kept] = []
        places = list(areas(ref)) or list(areas(self.book.names().get(ref.split("!")[-1], "")))
        for name, (top, left, bottom, right) in places:
            index = names.get(name.casefold())
            if index is None:
                return None
            rows, cols = self.hidden[index]
            for r in range(top, min(bottom, top + 4000) + 1):
                for c in range(left, min(right, left + 4000) + 1):
                    if hidden or not (r in rows or c in cols):
                        value, text, style = self.kept[index].get((r, c), (None, "", 0))
                        formats = self.looks.formats
                        found.append((value, text, formats[style] if style < len(formats) else ""))
        return found

    def drawn(self, part: str, sizes: Sizes) -> list[dict[str, Any]]:
        try:
            theme = self.looks.palette.theme
            return drawings(self.book.package, part, theme, sizes, self.numbers)
        except (ValueError, KeyError, IndexError, ZeroDivisionError):
            return []  # A drawing nobody can read leaves the sheet as it is.

    def noted(self, part: str) -> list[list[Any]]:
        found = notes(self.book.package, part, self.book.part)
        return [one for one in found if one[0] < MAX_ROWS and one[1] < MAX_COLS]

    def links(self, root: ET.Element, part: str) -> list[list[Any]]:
        """Cells that lead somewhere: their corners, and an address or a place in the workbook."""
        found: list[list[Any]] = []
        names = self.book.names()
        rels = relationships(self.book.package, part)
        for node in root.findall(f"{q('hyperlinks')}/{q('hyperlink')}")[:2000]:
            where = corners(node.get("ref") or "")
            _, target, external = rels.get(node.get(f"{{{R}}}id") or "", ("", "", False))
            place = node.get("location") or ""
            if target.startswith("#"):  # Written as an address, but it stays in this file.
                target, place, external = "", unquote(target[1:]), False
            if external and target.startswith(("http://", "https://", "mailto:")):
                leads = target + (f"#{place}" if place else "")
            else:
                leads = "#" + names.get(place, place) if place and not external else ""
            if where and leads and where[0] < MAX_ROWS and where[1] < MAX_COLS:
                found.append([*where, leads])
        return found

    def frozen(self, root: ET.Element) -> list[int]:
        pane = root.find(f"{q('sheetViews')}/{q('sheetView')}/{q('pane')}")
        if pane is None or pane.get("state") not in ("frozen", "frozenSplit"):
            return [0, 0]
        return [int(number(pane.get("ySplit"))), int(number(pane.get("xSplit")))]

    def seen(self, root: ET.Element) -> dict[str, Any]:
        """How it's looked at: whether it has its grid, the colour of its tab."""
        found: dict[str, Any] = {}
        view = root.find(f"{q('sheetViews')}/{q('sheetView')}")
        if view is not None and view.get("showGridLines") in ("0", "false"):
            found["grid"] = False
        tab = root.find(f"{q('sheetPr')}/{q('tabColor')}")
        colour = self.looks.palette.colour(named(tab))
        if colour:
            found["tab"] = colour
        return found


RULES = "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}conditionalFormatting"


def line_height(size: float) -> int:
    """How high Excel makes a row for letters of so many points."""
    return round(size * 5 / 3 + 1.5)

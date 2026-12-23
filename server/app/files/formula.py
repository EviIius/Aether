"""Excel formulas as text: finding the cells they name, and naming them again once rows or
columns come or go, or when a formula is filled down.

Formulas are read as the file stores them (English names, commas between arguments). What
isn't a reference is never touched: text in quotes, function names, names of tables.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal

MAX_ROW, MAX_COL = 1_048_576, 16_384
REF_LOST = "#REF!"
CELL = r"\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}"
TOKEN = re.compile(
    r'(?P<string>"(?:[^"]|"")*")'
    r"|(?P<error>\#(?:REF!|DIV/0!|N/A|NAME\?|NULL!|NUM!|VALUE!|SPILL!|CALC!))"
    r"|(?P<sheet>(?:'(?:[^']|'')+'|[A-Za-z_\\][\w.\\]*)!)"
    r"|(?P<table>[A-Za-z_\\]?[\w.\\]*\[(?:[^\[\]]|\[(?:[^\[\]]|\[[^\[\]]*\])*\])*\])"
    rf"|(?P<range>{CELL}:{CELL}(?![\w(.])|\$?[A-Za-z]{{1,3}}:\$?[A-Za-z]{{1,3}}(?![\w(.])"
    rf"|\$?\d{{1,7}}:\$?\d{{1,7}}(?![\w(.]))"
    rf"|(?P<cell>{CELL}(?![\w(.!\[]))"
    r"|(?P<name>[A-Za-z_\\][\w.\\?]*)"
    r"|(?P<number>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)"
    r"|(?P<space>\s+)"
    r"|(?P<op><>|<=|>=|.)",
    re.S,
)
CORNER = re.compile(r"(\$?)([A-Za-z]*)(\$?)(\d*)$")


def tokens(formula: str) -> Iterator[tuple[str, str]]:
    """The parts of a formula, as (kind, text)."""
    for match in TOKEN.finditer(formula):
        yield str(match.lastgroup), match.group(0)


def column(letters: str) -> int:
    """'A' -> 0, 'AA' -> 26."""
    index = 0
    for char in letters.upper():
        index = index * 26 + ord(char) - 64
    return index - 1


def letters(index: int) -> str:
    out = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        out = chr(65 + rest) + out
    return out


@dataclass(frozen=True)
class Corner:
    """A cell in a formula: its row and column from 0 (None for a whole column or row), and
    which of them stay put when it's filled down."""

    row: int | None
    col: int | None
    row_fixed: bool = False
    col_fixed: bool = False

    @classmethod
    def read(cls, text: str) -> Corner:
        match = CORNER.match(text)
        if match is None:
            raise ValueError(text)
        first, name, second, digits = match.groups()
        if not name:  # "$3" in "$3:$5"
            return cls(int(digits) - 1, None, bool(first or second), False)
        return cls(int(digits) - 1 if digits else None, column(name), bool(second), bool(first))

    def __str__(self) -> str:
        col = "" if self.col is None else ("$" if self.col_fixed else "") + letters(self.col)
        row = "" if self.row is None else ("$" if self.row_fixed else "") + str(self.row + 1)
        return col + row

    @property
    def exists(self) -> bool:
        return (self.row is None or 0 <= self.row < MAX_ROW) and (
            self.col is None or 0 <= self.col < MAX_COL
        )


Area = tuple[Corner, Corner]
Grow = Literal["", "end", "both"]


def area(text: str) -> Area:
    """A cell or a range as its two corners."""
    first, _, last = text.partition(":")
    start = Corner.read(first)
    return start, Corner.read(last) if last else start


def rewritten(formula: str, change: Callable[[str | None, str], str]) -> str:
    """A formula with each of its references replaced by what `change` makes of the sheet it
    names (None: its own) and the reference."""
    out: list[str] = []
    sheet: str | None = None
    for kind, text in tokens(formula):
        if kind in ("cell", "range"):
            text = change(sheet, text)
        out.append(text)
        sheet = sheet_name(text) if kind == "sheet" else None
    return "".join(out)


def sheet_name(text: str) -> str:
    """'Year 1'! -> Year 1"""
    name = text[:-1]
    return name[1:-1].replace("''", "'") if name.startswith("'") else name


def filled(formula: str, down: int, right: int) -> str:
    """The formula as it reads that many cells further down and to the right."""

    def one(corner: Corner) -> Corner:
        row = corner.row if corner.row is None or corner.row_fixed else corner.row + down
        col = corner.col if corner.col is None or corner.col_fixed else corner.col + right
        return Corner(row, col, corner.row_fixed, corner.col_fixed)

    def change(_: str | None, text: str) -> str:
        corners = [one(Corner.read(part)) for part in text.split(":")]
        return ":".join(map(str, corners)) if all(c.exists for c in corners) else REF_LOST

    return rewritten(formula, change) if down or right else formula


@dataclass(frozen=True)
class Shift:
    """Rows (or columns) that come before `at`, or with a negative count go from there on."""

    at: int
    count: int
    rows: bool = True

    def place(self, index: int) -> int | None:
        """Where a row stands afterwards, or None when it's gone."""
        if index < self.at:
            return index
        if self.count < 0 and index < self.at - self.count:
            return None
        return index + self.count

    def undone(self) -> Shift:
        return Shift(self.at, -self.count, self.rows)

    def span(self, start: int, end: int, grow: Grow = "") -> tuple[int, int] | None:
        """A stretch of rows afterwards: longer when some came inside it, shorter when some
        went, None when all of them did. Growing, it takes in the rows that come right after
        its last one ("end"), or before its first one as well ("both")."""
        if grow and self.count > 0 and start < end:
            if end == self.at - 1 or (grow == "both" and start == self.at):
                return start, end + self.count
        low, high = self.place(start), self.place(end)
        if low is None:
            low = self.at
        if high is None:
            high = self.at - 1
        return (low, high) if low <= high else None

    def ends(self, start: Corner, end: Corner) -> tuple[int, int] | None:
        """The rows (or columns) of a range, None for one that has all of them."""
        low, high = (start.row, end.row) if self.rows else (start.col, end.col)
        return None if low is None or high is None else (min(low, high), max(low, high))

    def reference(self, text: str, grow: Grow = "") -> str:
        """A cell or range ("B2:C9") as it's named afterwards, or #REF!."""
        start, end = area(text)
        there = self.ends(start, end)
        if there is None:  # Whole columns don't mind rows.
            return text
        found = self.span(*there, grow)
        if found is None:
            return REF_LOST

        def moved(corner: Corner) -> Corner:
            index = corner.row if self.rows else corner.col
            place = found[0] if index == there[0] else found[1]
            if self.rows:
                return Corner(place, corner.col, corner.row_fixed, corner.col_fixed)
            return Corner(corner.row, place, corner.row_fixed, corner.col_fixed)

        corners = [moved(start)] + ([moved(end)] if ":" in text else [])
        return ":".join(map(str, corners)) if all(c.exists for c in corners) else REF_LOST

    def size(self, text: str) -> int | None:
        """How many rows (or columns) a reference spans, None for all of them."""
        there = self.ends(*area(text)) if text != REF_LOST else (0, -1)
        return None if there is None else there[1] - there[0]

    def formula(self, text: str, sheet: str, own: str, grow: Grow = "") -> tuple[str, bool]:
        """A formula that stands on the sheet `own`, after the rows moved on `sheet`, and
        whether what it names got larger or smaller, which can change its result."""
        differs = False

        def change(named: str | None, reference: str) -> str:
            nonlocal differs
            if (named if named is not None else own).casefold() != sheet.casefold():
                return reference
            after = self.reference(reference, grow)
            differs = differs or self.size(after) != self.size(reference)
            return after

        return rewritten(text, change), differs

    def places(self, sqref: str, grow: Grow = "both") -> str:
        """A list of ranges ("A1:B2 D4"), as in a sheet's rules; what's gone is left out."""
        found = [self.reference(part, grow) for part in sqref.split()]
        return " ".join(part for part in found if part != REF_LOST)

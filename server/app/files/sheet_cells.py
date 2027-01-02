"""Cells and their names, and the formulas they share, in a sheet's XML."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import suppress
from xml.etree import ElementTree as ET

from ..errors import AppError
from .formula import filled

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
CELL = re.compile(r"^([A-Z]{1,3})(\d{1,7})$")
LOCKED = ("array", "dataTable")  # Formulas of many cells at once: Excel's to change.


def q(tag: str, ns: str = S) -> str:
    return f"{{{ns}}}{tag}"


FORMULA, VALUE = q("f"), q("v")


class BadCell(AppError):
    """What should name a cell doesn't."""


COLUMNS: dict[str, int] = {}


def position(ref: str) -> tuple[int, int]:
    """'B3' -> (row 2, column 1), both from 0."""
    name = ref.rstrip("0123456789")
    if name in COLUMNS and 0 < len(ref) - len(name) < 8:  # A sheet has many cells, few columns.
        return int(ref[len(name) :]) - 1, COLUMNS[name]
    match = CELL.match(ref.upper().replace("$", ""))
    if not match:
        raise BadCell("bad_input", f"“{ref[:20]}” isn't a cell.", 422)
    column = 0
    for char in match.group(1):
        column = column * 26 + ord(char) - 64
    COLUMNS[match.group(1)] = column - 1
    return int(match.group(2)) - 1, column - 1


def column_of(ref: str) -> int:
    """'B3' -> 1."""
    return position(ref)[1]


Shares = dict[str, tuple[str, int, int]]


def shared_formulas(root: ET.Element) -> Shares:
    """The formulas that cells of a sheet share, by number: the words, and where they stand."""
    found: Shares = {}
    for cell in root.iter(q("c")):
        formula = cell.find(q("f"))
        if formula is not None and formula.get("t") == "shared" and formula.text:
            with suppress(BadCell):
                found[formula.get("si") or ""] = (formula.text, *position(cell.get("r") or "A1"))
    return found


def formula_of(cell: ET.Element, shares: Shares) -> str:
    """The words of a cell's formula, also where it shares another cell's."""
    formula = cell.find(FORMULA)
    if formula is None:
        return ""
    if formula.get("t") == "shared" and (formula.get("si") or "") in shares:
        text, r, c = shares[formula.get("si") or ""]
        row, column = position(cell.get("r") or "A1")
        return filled(text, row - r, column - c)
    return formula.text or ""


def unsolved(cell: ET.Element) -> bool:
    """Whether a formula has no result yet, as in a workbook that a script wrote."""
    value = cell.find(VALUE)
    if cell.find(FORMULA) is None:
        return False
    return value is None or (not value.text and (cell.get("t") or "n") == "n")


def cells_of(root: ET.Element, row: int | None = None) -> Iterator[tuple[int, int, ET.Element]]:
    """A sheet's cells with their places, or one row's."""
    data = root.find(q("sheetData"))
    for line in data if data is not None else []:
        if row is None or int(line.get("r") or 0) == row + 1:
            for cell in line.findall(q("c")):
                yield *position(cell.get("r") or "A1"), cell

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


COLUMNS: dict[str, int] = {}


def column_of(ref: str) -> int:
    """'B3' -> 1, quickly: a sheet has many cells and few columns."""
    name = ref.rstrip("0123456789")
    known = COLUMNS.get(name)
    if known is None or len(name) == len(ref):
        known = COLUMNS[name] = position(ref)[1]
    return known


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
    formula = cell.find(q("f"))
    if formula is None:
        return ""
    if formula.get("t") == "shared" and (formula.get("si") or "") in shares:
        text, r, c = shares[formula.get("si") or ""]
        row, column = position(cell.get("r") or "A1")
        return filled(text, row - r, column - c)
    return formula.text or ""


def unsolved(cell: ET.Element) -> bool:
    """Whether a formula has no result yet, as in a workbook that a script wrote."""
    value = cell.find(q("v"))
    if cell.find(q("f")) is None:
        return False
    return value is None or (not value.text and (cell.get("t") or "n") == "n")


def cells_of(root: ET.Element, row: int | None = None) -> Iterator[tuple[int, int, ET.Element]]:
    """A sheet's cells with their places, or one row's."""
    data = root.find(q("sheetData"))
    for line in data if data is not None else []:
        if row is None or int(line.get("r") or 0) == row + 1:
            for cell in line.findall(q("c")):
                yield *position(cell.get("r") or "A1"), cell

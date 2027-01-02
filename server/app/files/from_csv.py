"""A workbook made of a CSV file, for what a CSV can't hold: looks, charts, pivot tables. Numbers
become numbers and dates become dates; what only looks like a number (007, a card's digits) stays
as it's written."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from ..errors import AppError
from ..office import xlsx
from .sheet import Delimited
from .sheet_model import MAX_CELLS

# The same rows make the same file, byte for byte: a draft knows by that whether they changed.
MADE = datetime(2026, 1, 1, tzinfo=UTC)
SLASHED = re.compile(
    r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})"
    r"(?:[ ,T]+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?)?$"
)
NAMED = re.compile(
    r"^(?:(\d{1,2})[ -]([A-Za-z]{3,9})\.?|([A-Za-z]{3,9})\.? (\d{1,2}),?)[ -](\d{4})$"
)
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def workbook_of(data: bytes, ending: str, name: str) -> bytes:
    """The rows of a CSV as an Excel workbook with one sheet."""
    rows = Delimited(data, ending).rows
    while rows and not any(cell.strip() for cell in rows[-1]):
        rows.pop()
    if not rows:
        raise AppError("bad_input", "This file is empty.", 422)
    wide = max(len(row) for row in rows)
    if wide * len(rows) > MAX_CELLS:
        raise AppError("file_too_large", f"Up to {MAX_CELLS:,} cells can be made a workbook.", 413)
    rows = [[*row, *[""] * (wide - len(row))] for row in rows]
    for c in range(wide):
        dates(rows, c)
    sheet = xlsx.sheet_name(name)
    return xlsx.written([(sheet, rows)], name, MADE)


def dates(rows: list[list[str]], c: int) -> None:
    """Writes the dates of a column the way that's read as dates, when it's all dates."""
    there = [(r, text) for r, row in enumerate(rows[1:], 1) if (text := row[c].strip())]
    slashed = [(r, match) for r, text in there if (match := SLASHED.match(text))]
    if there and len(slashed) * 10 >= len(there) * 9:
        # With a thirteenth first it's the day that comes first.
        first = any(int(match[1]) > 12 for _, match in slashed)
        for r, match in slashed:
            day, month = (match[1], match[2]) if first else (match[2], match[1])
            if when := iso(match[3], int(month), int(day), match):
                rows[r][c] = when
        return
    spelled = [(r, match) for r, text in there if (match := NAMED.match(text))]
    if there and len(spelled) * 10 >= len(there) * 9:
        for r, match in spelled:
            word = (match[2] or match[3])[:3].lower()
            month = MONTHS.index(word) + 1 if word in MONTHS else 0
            if when := iso(match[5], month, int(match[1] or match[4]), None):
                rows[r][c] = when


def iso(year: str, month: int, day: int, clock: re.Match[str] | None) -> str:
    whole = int(year) + ((2000 if int(year) < 50 else 1900) if len(year) == 2 else 0)
    hour, minute, second = 0, 0, 0
    if clock and clock[4]:
        hour, minute, second = int(clock[4]), int(clock[5]), int(clock[6] or 0)
        if clock[7]:
            hour = hour % 12 + (12 if clock[7].lower() == "pm" else 0)
    try:
        when = datetime(whole, month, day, hour, minute, second)
    except ValueError:
        return ""
    return when.strftime("%Y-%m-%d %H:%M:%S" if clock and clock[4] else "%Y-%m-%d")

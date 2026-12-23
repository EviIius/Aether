"""Dates as notes and titles write them: "December 22, 2026", "Tue 8 Dec 2026", "2026-12-08"."""

from __future__ import annotations

import re
from datetime import date

from .markdown import Block, Heading, Table, plain

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DAYS = (
    (re.compile(r"(?<!\d)(20\d\d)-(\d{1,2})-(\d{1,2})(?!\d)"), "ymd"),
    (re.compile(rf"\b{MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)\b", re.I), "mdy"),
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{MONTH},?\s+(20\d\d)\b", re.I), "dmy"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b"), "mdy"),
)
# The same with their weekday: "Sunday, December 6, 2026".
WEEKDAY = r"(?:\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?"
WHOLE = [re.compile(WEEKDAY + pattern.pattern, re.I) for pattern, _ in DAYS]


def day_in(text: str) -> date | None:
    """The first full date in a text."""
    first: tuple[int, date] | None = None
    for pattern, order in DAYS:
        for match in pattern.finditer(text):
            parts = dict(zip(order, match.groups(), strict=True))
            month = parts["m"].lower()[:3]
            number = MONTHS.index(month) + 1 if month in MONTHS else int(parts["m"])
            try:
                found = date(int(parts["y"]), number, int(parts["d"]))
            except ValueError:
                continue
            if first is None or match.start() < first[0]:
                first = (match.start(), found)
            break
    return first[1] if first else None


def undated(title: str) -> str:
    for pattern in WHOLE:
        title = pattern.sub("", title)
    title = re.sub(r"\(\s*[,;]?\s*\)|\[\s*\]", "", title)
    return re.sub(r"\s*[-–—,|·(]+\s*$", "", title).strip()


def dated(blocks: list[Block]) -> date | None:
    """The day notes give: in their table's date row, or their title."""
    table = next((block for block in blocks if isinstance(block, Table)), None)
    for row in table.rows if table else []:
        cells = [plain(cell) for cell in row]
        if len(cells) > 1 and "date" in cells[0].casefold() and (found := day_in(cells[1])):
            return found
    title = next((block for block in blocks if isinstance(block, Heading)), None)
    return day_in(plain(title.runs)) if title else None

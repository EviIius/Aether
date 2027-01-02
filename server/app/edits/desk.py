"""The workbook that a model's steps are read against: its sheets as the steps before leave them,
the tables on them with their headings, and the cells a step means (SPEC §F23)."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import Field

from ..agent.outcome import Step
from ..errors import AppError
from ..files import pivot_reading, sheet_tidy
from ..files.calc import Value
from ..files.formula import letters
from ..files.sheet import Workbook
from ..files.sheet_grid import Box, named, used
from ..files.sheet_steps import COLUMNS, ROWS, boxes
from ..files.sheet_tables import corners
from ..files.sheet_tabs import LONGEST, UNFIT
from ..files.sheet_ways import overlap
from .text import Refused

Act = Literal[
    "tidy", "format", "width", "freeze", "merge", "unmerge", "sort", "filter", "table",
    "highlight", "dropdown", "chart", "pivot", "add_column", "add_total", "delete_rows",
    "remove_duplicates", "add_sheet", "rename_sheet", "delete_sheet", "remove",
]  # fmt: skip


class SheetStep(Step):
    """One step, done on the sheet as the steps before it leave it."""

    action: Act
    cells: str = Field(
        default="",
        max_length=300,
        description='Which cells: "B2:D14", "C:C", or a column by its heading, "Amount". Empty '
        "for the whole table. For freeze, what stays in view: 1:1, or A1 for the first row and "
        "column.",
    )
    by: list[str] = Field(
        default_factory=list,
        max_length=6,
        description='For sort, headings in order: ["Region", "Amount desc"]. For '
        "remove_duplicates, the columns that have to be alike; empty for all.",
    )
    style: Literal[
        "", "title", "heading", "subheading", "total", "note", "good", "bad", "neutral", "plain"
    ] = Field(default="", description="For format and highlight: a ready look.")
    bold: bool | None = None
    italic: bool | None = None
    color: str = Field(default="", max_length=30, description="Of the letters: red, #1F4E79.")
    fill: str = Field(default="", max_length=30, description="Of the ground.")
    size: float = Field(default=0, ge=0, le=96)
    align: Literal["", "left", "center", "right"] = ""
    wrap: bool | None = None
    border: Literal["", "all", "outline", "top", "bottom", "none"] = ""
    number: str = Field(
        default="",
        max_length=60,
        description='For format: currency, percent, number, date, or a code such as "#,##0.0".',
    )
    width: float = Field(default=0, ge=0, le=255, description="In letters. 0 fits what's there.")
    when: str = Field(
        default="",
        max_length=200,
        description='For highlight, and for the rows to delete: "> 500", "between 1 and 5", '
        '"contains late", "= Paid", "one of Paid, Open", "duplicates", "top 10", "below average", '
        '"empty", "before today", or a formula for the first row, "=D2>C2".',
    )
    formula: str = Field(
        default="",
        max_length=1000,
        description='For add_column, for one row, with headings in brackets: "=[Price]*[Count]", '
        '"=[Amount]/SUM([Amount])".',
    )
    whole_row: bool = Field(default=False, description="Highlight the row, not just the cell.")
    show: Literal["", "colors", "bars", "icons"] = Field(
        default="", description="For highlight without when: every number by its size."
    )
    values: list[str] = Field(
        default_factory=list,
        max_length=60,
        description='For pivot and add_total, what to work out: ["Amount", "average of Amount", '
        '"count of Id", "share of Amount"]. For dropdown, what there is to choose.',
    )
    rows: list[str] = Field(
        default_factory=list, max_length=3, description="For pivot: the headings that go down."
    )
    columns: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="For pivot, the headings that go across. For chart, the columns to draw; "
        "empty for all.",
    )
    dates_by: Literal["", "month", "quarter", "year", "day"] = Field(
        default="", description="For pivot: how dates go together."
    )
    only: list[str] = Field(
        default_factory=list, max_length=6, description='For pivot, a filter: ["Status: Paid"].'
    )
    largest_first: bool = Field(default=False, description="For pivot.")
    kind: Literal["", "column", "bar", "line", "area", "pie", "doughnut", "scatter"] = Field(
        default="", description="Of a chart."
    )
    stacked: Literal["", "stacked", "percent"] = ""
    lines: list[str] = Field(
        default_factory=list,
        max_length=6,
        description="For chart: columns drawn as lines over the others, on a scale of their own.",
    )
    numbers: bool = Field(default=False, description="For chart: write the numbers on it.")
    title: str = Field(default="", max_length=120, description="Of a chart or a pivot table.")
    name: str = Field(
        default="",
        max_length=60,
        description="Of a sheet that's new or renamed, of a new column, or of a table.",
    )
    on: str = Field(
        default="",
        max_length=60,
        description="The sheet a chart or a pivot table goes on, also a new one. A pivot table "
        "gets a new sheet by itself.",
    )
    where: str = Field(default="", max_length=20, description="The cell it goes at, such as H2.")
    replaces: str = Field(
        default="",
        max_length=120,
        description="The title of the chart, or the sheet of the pivot table, that this one takes "
        "the place of.",
    )
    what: Literal["", "chart", "charts", "highlights", "filter", "dropdown", "pivot"] = Field(
        default="", description="For remove. Say which chart in title."
    )


# The workbook as it stands ------------------------------------------------------------------------


@dataclass
class Table:
    """A table on a sheet: its heading, its rows without their total, and what its columns are."""

    head: int
    last: int
    left: int
    right: int
    heads: dict[int, str]
    totals: list[int] = field(default_factory=list)
    title: str = ""  # Of a pivot table, on its sheet.

    @property
    def box(self) -> Box:
        return self.head, self.left, self.last, self.right

    @property
    def body(self) -> Box:
        return self.head + 1, self.left, self.last, self.right

    def down(self, column: int) -> Box:
        return self.head + 1, column, self.last, column


WORDS = {
    "heading": "head", "headings": "head", "header": "head", "headers": "head",
    "header row": "head", "heading row": "head", "first row": "head",
    "total": "total", "totals": "total", "total row": "total", "totals row": "total",
    "table": "table", "all": "table", "the table": "table", "everything": "table",
    "sheet": "sheet", "the sheet": "sheet", "whole sheet": "sheet",
}  # fmt: skip


class Desk:
    """A workbook as the changes so far leave it. `keys` says what changes call its sheets: the
    file's own by their number in it, those that a draft made by the name they had then."""

    def __init__(self, data: bytes, keys: dict[int, int | str] | None = None) -> None:
        self.data, self.book, self.keys = data, Workbook(data).solved(), keys or {}
        self.known: dict[int, list[Table]] = {}
        self.read: dict[int, sheet_tidy.Reading] = {}

    def index(self, name: str) -> int:
        there = [(n, one) for n, (one, _, hidden) in enumerate(self.book.sheets) if not hidden]
        wanted = name.strip().strip("'!").casefold()
        if not wanted:
            return there[0][0] if there else 0
        for n, one in there:
            if one.casefold() == wanted:
                return n
        if len(there) == 1 and wanted == "sheet1":  # A CSV's only one is called that.
            return there[0][0]
        names = ", ".join(f'"{one}"' for _, one in there)
        raise Refused(f'there is no sheet "{name}". The sheets are {names}')

    def key(self, index: int) -> int | str:
        return self.keys.get(index, index)

    def name(self, index: int) -> str:
        return str(self.book.sheets[index][0])

    def has(self, name: str) -> bool:
        both = [*self.book.sheets, *self.book.charts]
        return name.strip().casefold() in {one.casefold() for one, _, _ in both}

    def free(self, wanted: str) -> str:
        """A name for a new sheet that no other has."""
        base = " ".join(UNFIT.sub(" ", wanted).split()).strip("'")[:LONGEST].strip() or "Sheet"
        name, n = base, 1
        while self.has(name) or name.casefold() == "history":
            n += 1
            name = f"{base[: LONGEST - 3]} {n}"
        return name

    def reading(self, index: int) -> sheet_tidy.Reading:
        if index not in self.read:
            self.read[index] = sheet_tidy.Reading(self.book, index)
        return self.read[index]

    def tables(self, index: int) -> list[Table]:
        """The tables of a sheet, the largest first."""
        if index in self.known:
            return self.known[index]
        reading, found = self.reading(index), []
        pivots = []
        for there, part, _ in pivot_reading.parts(self.book):
            spot = self.book.package.xml(part).find(".//{*}location")
            box = corners(spot.get("ref") or "") if spot is not None and there == index else None
            if spot is None or box is None:
                continue
            pivots.append(box)
            head = box[0] + int(spot.get("firstDataRow") or 1) - 1
            across = int(spot.get("firstDataRow") or 1) > 1
            right = box[3] - (1 if across else 0)
            found.append(self.table(reading, head, box[2] - 1, box[1], right, [box[2]]))
            found[-1].title = reading.words(0, box[1]) if box[0] >= 2 else ""
        for area in sheet_tidy.regions(reading.cells):
            if any(overlap(area, one) for one in pivots):
                continue
            one_ = reading.table(area)
            if one_ and one_.head >= 0 and one_.last > one_.head:
                found.append(
                    self.table(reading, one_.head, one_.last, one_.left, one_.right, one_.totals)
                )
        found.sort(key=lambda t: -(t.last - t.head + 1) * (t.right - t.left + 1))
        self.known[index] = found
        return found

    @staticmethod
    def table(
        reading: sheet_tidy.Reading, head: int, last: int, left: int, right: int, totals: list[int]
    ) -> Table:
        while right > left and not reading.words(head, right):
            right -= 1
        heads = {c: reading.words(head, c) for c in range(left, right + 1)}
        return Table(
            head, last, left, right, heads, [r for r in totals if reading.full(r, left, right)]
        )


def close(said: str, heads: dict[int, str]) -> int | None:
    """The column a heading means, small slips included."""

    def bare(text: str) -> str:
        return re.sub(r"[\W_]+", " ", text.casefold()).strip()

    wanted = bare(said)
    plain = {c: bare(head) for c, head in heads.items()}
    for c, head in plain.items():
        if head and head == wanted:
            return c
    inside = [
        c for c, head in plain.items() if wanted and re.search(rf"\b{re.escape(wanted)}\b", head)
    ]
    if len(inside) == 1:
        return inside[0]
    near = difflib.get_close_matches(wanted, [one for one in plain.values() if one], 1, 0.8)
    return next((c for c, head in plain.items() if near and head == near[0]), None)


def refusal(said: str, table: Table) -> Refused:
    heads = ", ".join(f'"{one}"' for one in table.heads.values() if one)
    return Refused(f'there is no column "{said}". The headings are {heads}')


def column(said: str, table: Table) -> int:
    """A column by its heading, or by its letter."""
    found = close(said, table.heads)
    if found is not None:
        return found
    if re.fullmatch(r"\$?[A-Za-z]{1,2}", said.strip()):
        at = 0
        for letter in said.strip().strip("$").upper():
            at = at * 26 + ord(letter) - 64
        if table.left <= at - 1 <= table.right:
            return at - 1
    raise refusal(said, table)


@dataclass
class Spot:
    """Where a step is done."""

    desk: Desk
    index: int
    step: SheetStep
    near: Box | None = None  # A pivot table that was only just made: that's what's meant.
    dated: str = ""  # Which side of it has dates, "rows" or "columns".

    @property
    def sheet(self) -> str:
        return self.desk.name(self.index)

    def area(self) -> str:
        """What's asked for as cells, without a sheet's name before it."""
        said = self.step.cells.strip()
        if not said and self.step.columns and self.step.action not in ("chart", "pivot"):
            plain = all(re.fullmatch(r"[A-Z]{1,2}", one.strip()) for one in self.step.columns)
            said = ", ".join(f"{one}:{one}" if plain else one for one in self.step.columns)
        return said.rpartition("!")[2] if "!" in said else said

    def refs(self) -> list[Box]:
        """The cells, where they're named by their places."""
        said = self.area()
        parts = [one for one in re.split(r"[,;]\s*|\s+and\s+", said) if one.strip()]
        fits = [
            COLUMNS.match(one.strip())
            or ROWS.match(one.strip())
            or corners(one.replace("$", "").upper())
            for one in parts
        ]
        if not parts or not all(fits):
            return []
        try:
            return boxes(self.desk.book, self.index, ",".join(parts))
        except AppError as exc:
            raise Refused(exc.message) from None

    def table(self, wanted: list[str] | None = None) -> Table:
        """The table it's about: the one in the cells that are named, the one that has the columns,
        or the largest."""
        there = self.desk.tables(self.index)
        if not there:
            raise Refused(f'there is no table with a heading on "{self.sheet}"')
        areas = self.refs()
        if areas:
            for table in there:
                if any(overlap(table.box, area) for area in areas):
                    return self.cut(table, areas)
            raise Refused(f"there is no table with a heading at {self.area()}")
        asked = [one for one in wanted or [] if one.strip()]
        if self.near:
            there = sorted(there, key=lambda one: not overlap(one.box, self.near or one.box))
        for table in there:
            if asked and all(close(one, table.heads) is not None for one in asked):
                return table
        return there[0]

    def cut(self, table: Table, areas: list[Box]) -> Table:
        """A table as far as the cells that are named go, when those begin at its heading."""
        if len(areas) != 1 or areas[0][0] != table.head or areas[0][0] == areas[0][2]:
            return table
        _, left, bottom, right = areas[0]
        left, right = max(left, table.left), min(right, table.right)
        heads = {c: head for c, head in table.heads.items() if left <= c <= right}
        return Table(table.head, min(bottom, table.last), left, right, heads, table.totals)

    def called(self, areas: list[Box]) -> str:
        """Cells by their places, and whole columns by their headings."""
        if not all(COLUMNS.match(one.strip()) for one in re.split(r"[,;]\s*", self.area())):
            return ", ".join(named(one) for one in areas)
        heads = {
            c: head for table in self.desk.tables(self.index) for c, head in table.heads.items()
        }
        spots = [c for box in areas for c in range(box[1], min(box[3], box[1] + 20) + 1)]
        return ", ".join(heads.get(c) or f"column {letters(c)}" for c in spots)

    def chosen(self, usual: str = "table", rows: bool = False) -> tuple[list[Box], str]:
        """The cells a step is about, and how they're called. With `rows`, a whole column means its
        rows without the heading."""
        said = self.area()
        if areas := self.refs():
            if rows and (COLUMNS.match(said) or len(areas) == 1):
                for table in self.desk.tables(self.index):
                    top, left, bottom, right = areas[0]
                    if left >= table.left and right <= table.right and top <= table.head:
                        if bottom >= table.head:
                            words = [table.heads.get(c, "") for c in range(left, right + 1)]
                            box = (table.head + 1, left, min(bottom, table.last), right)
                            return [box], ", ".join(one for one in words if one) or said
            return areas, self.called(areas)
        word = WORDS.get(said.casefold() or usual, "")
        if word and any(
            said.casefold() == head.casefold()
            for table in self.desk.tables(self.index)
            for head in table.heads.values()
        ):
            word = ""  # A column that's called "Total".
        if not word:
            names = [one.strip() for one in re.split(r",|\s+and\s+|;", said) if one.strip()]
            table = self.table(names)
            spots = [column(one, table) for one in names]
            return [table.down(c) for c in spots], ", ".join(table.heads[c] for c in spots)
        if word == "sheet":
            area = used(self.desk.book.sheet_root(self.index))
            if area is None:
                raise Refused(f'"{self.sheet}" is empty')
            return [area], f'the sheet "{self.sheet}"'
        table = self.table()
        if word == "head":
            return [(table.head, table.left, table.head, table.right)], "the heading"
        if word == "total":
            if not table.totals:
                raise Refused("there is no total row")
            return [(r, table.left, r, table.right) for r in table.totals], "the total"
        return ([table.body] if rows else [table.box]), "the table"

    def values(self, areas: list[Box]) -> list[Value]:
        reading = self.desk.reading(self.index)
        out: list[Value] = []
        for top, left, bottom, right in areas:
            for r in range(top, min(bottom, top + 2000) + 1):
                out += [reading.value(r, c) for c in range(left, right + 1)]
        return [one for one in out if one not in (None, "")]


@dataclass
class Asked:
    """A step, read: what's to be done, and in words."""

    edits: list[dict[str, Any]]
    text: str
    kind: str = "change"  # Or "add", "remove".
    makes: str = ""  # A sheet that it adds.
    old: list[list[str]] = field(default_factory=list)  # Rows that go, with their heading.
    index: int | None = None  # The sheet it's done on, where that's another one than was said.


def at(areas: list[Box]) -> str:
    return ",".join(named(one) for one in areas)

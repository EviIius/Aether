"""Questions to spreadsheets, in SQL (SPEC §F23). Their tables are read into a database in memory,
so that totals are worked out over every row and not in a model's head. It can only be read from: a
question changes nothing, and reaches nothing but these tables."""

from __future__ import annotations

import difflib
import math
import re
import sqlite3
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import PurePath
from time import monotonic
from typing import Any

from ..errors import AppError
from ..files.calc import Value
from ..files.formula import letters
from ..files.from_csv import dates
from ..files.number_format import formatted, is_date_format, serial_date
from ..files.sheet import Delimited
from ..files.sheet_grid import used
from ..files.sheet_tidy import Found as Area
from ..office import xlsx
from .desk import Desk, Table
from .text import Refused

CELLS = 3_000_000  # Of all tables together.
SECONDS = 8.0
ROWS, LETTERS = 60, 8000  # Of a result, that are told.
COUNTED = 100_000
ALLOWED = {
    sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE,
}  # fmt: skip
PLAIN = re.compile(r"^(?:sheet|table|tabelle|feuil|hoja)\s*\d*$", re.I)  # Names that say nothing.


@dataclass
class Rows:
    """One table, as it goes into the database."""

    name: str
    heads: list[str]
    kinds: list[str]  # "number", "date" or "text"
    shown: list[str]  # How a number of each column is written in the file.
    rows: list[list[Any]]


@dataclass
class Found:
    heads: list[str]
    rows: list[tuple[Any, ...]]
    count: int  # Of all there are.
    sql: str  # As it was asked in the end.

    @property
    def single(self) -> str:
        """The one value it came to, if it's that."""
        alone = self.count == 1 and len(self.heads) == 1
        return worded(self.rows[0][0]) if alone else ""

    @property
    def nothing(self) -> bool:
        """Whether no row was like what was asked, also where a sum was asked of them."""
        return all(value is None for row in self.rows for value in row)


def counted(count: int) -> str:
    over = "over " if count >= COUNTED else ""
    return f"{over}{count:,} row{'' if count == 1 else 's'}"


def worded(value: Any) -> str:
    if value is None:
        return "empty"
    if isinstance(value, float):
        return f"{round(value, 6):,.12g}" if abs(value) < 1e15 else repr(value)
    return f"{value:,}" if isinstance(value, int) else " ".join(str(value).split())


# Reading the tables -------------------------------------------------------------------------------


def tables_of(data: bytes, name: str) -> list[Rows]:
    """The tables of a file, the largest of each sheet first. Titles and totals aren't part of
    them: a total that's counted along would double every sum."""
    ending = PurePath(name).suffix.lower()
    if ending in (".csv", ".tsv"):
        return of_csv(data, ending, PurePath(name).stem)
    desk, out = Desk(data), list[Rows]()
    for index, (sheet, _, hidden) in enumerate(desk.book.sheets):
        there = [] if hidden else desk.tables(index) or bare(desk, index)
        title = PurePath(name).stem if PLAIN.match(sheet) and len(desk.book.sheets) == 1 else sheet
        for n, table in enumerate(there, 1):
            out.append(of_table(desk, index, table, title if n == 1 else f"{title} {n}"))
    return out


def bare(desk: Desk, index: int) -> list[Table]:
    """A sheet without a heading: its columns have their letters."""
    box = used(desk.book.sheet_root(index))
    if box is None:
        return []
    top, left, bottom, right = box
    return [Table(top - 1, bottom, left, right, {})]


def of_table(desk: Desk, index: int, table: Table, name: str) -> Rows:
    reading, book = desk.reading(index), desk.book
    spots = list(range(table.left, table.right + 1))
    area = Area(table.left, table.right, first=table.head + 1, last=table.last)
    kinds = [{"words": "text"}.get(kind, kind) for c in spots for kind in [reading.kind(area, c)]]
    shown, rows = [""] * len(spots), list[list[Any]]()
    for r in range(table.head + 1, table.last + 1):
        line, row = reading.cells.line(r), list[Any]()
        for n, c in enumerate(spots):
            cell = line.get(c)
            value = None if cell is None else book.calculable(cell, {}).value
            if cell is not None and isinstance(value, float) and not isinstance(value, bool):
                code = book.format_of(cell)
                if is_date_format(code):
                    row.append(day(value, code, book.epoch1904))
                    continue
                shown[n] = shown[n] or formatted(value, code)
            row.append(plain(value))
        if any(one is not None for one in row):
            rows.append(row)
    heads = [table.heads.get(c, "") or letters(c) for c in spots]
    return Rows(name, heads, kinds, shown, rows)


def plain(value: Value) -> Any:
    """What a cell holds, as a database has it."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        whole = value.is_integer() and abs(value) < 1e15
        return int(value) if whole else value if math.isfinite(value) else None
    return (value.strip() or None) if isinstance(value, str) else None


def day(value: float, code: str, epoch: bool) -> str | None:
    try:
        when = serial_date(value, epoch)
    except (OverflowError, ValueError):
        return None
    if value < 1:
        return when.strftime("%H:%M")
    return when.strftime("%Y-%m-%d" if value == int(value) else "%Y-%m-%d %H:%M:%S")


def of_csv(data: bytes, ending: str, name: str) -> list[Rows]:
    rows = [row for row in Delimited(data, ending).rows if any(cell.strip() for cell in row)]
    if not rows:
        return []
    wide = max(len(row) for row in rows[:1000])
    rows = [[*row[:wide], *[""] * (wide - len(row))] for row in rows]
    kinds, shown, columns = list[str](), list[str](), list[list[Any]]()
    for c in range(wide):
        dates(rows, c)
        made, seen = list[Any](), {"n": 0, "s": 0, "d": 0}
        first = ""
        for row in rows[1:]:
            kind, value, form = xlsx.typed(row[c], set())
            if value is None:
                made.append(None)
            elif kind == "n" and form in (xlsx.DAY, xlsx.MOMENT):
                seen["d"] += 1
                made.append(row[c].strip().replace("T", " ").rstrip("Z"))
            elif kind == "n":
                seen["n"] += 1
                first = first or row[c].strip()
                made.append(plain(float(value)))
            else:
                seen["s"] += 1
                made.append(row[c].strip())
        most = max(seen, key=lambda one: seen[one])
        kinds.append({"n": "number", "d": "date"}.get(most, "text") if seen[most] else "text")
        shown.append(first if most == "n" else "")
        columns.append(made)
    heads = [cell.strip() for cell in rows[0]]
    return [Rows(name, heads, kinds, shown, [list(row) for row in zip(*columns, strict=True)])]


# Asking -------------------------------------------------------------------------------------------


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def snake(name: str) -> str:
    return re.sub(r"\W+", "_", name).strip("_").casefold()


def unlike(names: Iterable[str]) -> list[str]:
    """The names, each of them once."""
    out: list[str] = []
    for n, name in enumerate(names, 1):
        base = " ".join(name.split())[:80] or f"Column {n}"
        fresh, more = base, 1
        while fresh.casefold() in {one.casefold() for one in out}:
            more += 1
            fresh = f"{base} {more}"
        out.append(fresh)
    return out


class Tables:
    """A database in memory with the tables of some files. The first one is also called data."""

    def __init__(self, tables: Sequence[Rows]) -> None:
        if sum(len(one.rows) * len(one.heads) for one in tables) > CELLS:
            raise AppError("file_too_large", "These tables are too large to ask.", 413)
        self.tables = list(tables)
        self.heads = [unlike(one.heads) for one in tables]
        self.names = unlike(one.name for one in tables)
        self.base = base = sqlite3.connect(":memory:", check_same_thread=False)
        base.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)  # "Amout" is a slip, not a word.
        taken = {name.casefold() for name in self.names}
        for name, heads, one in zip(self.names, self.heads, self.tables, strict=True):
            kinds = {"number": "NUMERIC", "date": "TEXT"}
            columns = ", ".join(
                f"{quoted(head)} {kinds.get(kind, 'TEXT COLLATE NOCASE')}"
                for head, kind in zip(heads, one.kinds, strict=True)
            )
            base.execute(f"CREATE TABLE {quoted(name)} ({columns})")
            marks = ", ".join("?" * len(heads))
            base.executemany(f"INSERT INTO {quoted(name)} VALUES ({marks})", one.rows)  # noqa: S608
            for other in (snake(name), "data" if name == self.names[0] else ""):
                if other and other not in taken:
                    taken.add(other)
                    base.execute(f"CREATE VIEW {quoted(other)} AS SELECT * FROM {quoted(name)}")  # noqa: S608
        for called, does in PARTS.items():
            base.create_function(called, 1, does, deterministic=True)
        base.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2_000_000)
        base.set_authorizer(only_reading)

    def told(self) -> str:
        """The tables and their columns, for who asks."""
        out = []
        for n, (name, heads, one) in enumerate(
            zip(self.names, self.heads, self.tables, strict=True)
        ):
            columns = ", ".join(
                f"{quoted(head)} {kind}"
                + (f" (such as {look})" if look and kind == "number" else "")
                for head, kind, look in zip(heads, one.kinds, one.shown, strict=True)
            )
            also = ", also called data" if n == 0 else ""
            out.append(f"{quoted(name)} ({len(one.rows):,} rows{also}): {columns}")
        return "\n".join(out)

    def first(self, sql: str) -> str:
        """The first row of the tables a question is about, for who found nothing: dates and words
        are in there as they have to be asked for."""
        said = {snake(one) for one in re.findall(r"[\w-]+|\"[^\"]+\"", sql)}
        out = []
        for n, (name, heads, one) in enumerate(
            zip(self.names, self.heads, self.tables, strict=True)
        ):
            if one.rows and (snake(name) in said or n == 0 and "data" in said):
                row = ", ".join(
                    f"{quoted(head)} {worded(value)}"
                    for head, value in zip(heads, one.rows[0], strict=True)
                )
                out.append(f"The first row of {quoted(name)}: {row}")
        return "\n".join(out[:3])

    def ask(self, sql: str) -> Found:
        """What a question comes to. Slips in the names of tables and columns are put right."""
        sql = re.sub(r"^```\w*\s*|\s*```$", "", sql.strip()).strip().rstrip(";").strip()
        for _ in range(12):
            end = monotonic() + SECONDS
            self.base.set_progress_handler(lambda end=end: monotonic() > end, 20_000)  # type: ignore[misc]
            try:
                cursor = self.base.execute(sql)
                heads = [str(one[0]) for one in cursor.description or []]
                rows = cursor.fetchmany(ROWS)
                count = len(rows)
                while count < COUNTED and (more := cursor.fetchmany(5000)):
                    count += len(more)
                return Found(heads, rows, count, sql)
            except sqlite3.Error as exc:
                fixed = self.mended(sql, str(exc))
                if fixed is None or fixed == sql:
                    raise Refused(self.trouble(str(exc))) from None
                sql = fixed
        raise Refused("the names of its tables and columns aren't clear")

    def trouble(self, said: str) -> str:
        if "interrupted" in said:
            return "that takes too long: ask for less at once"
        if "not authorized" in said or "prohibited" in said:
            return "only SELECT is possible: nothing can be changed here"
        return f"{said.rstrip('.')}. This is SQLite"

    def mended(self, sql: str, said: str) -> str | None:
        """The question with a name put right that isn't there."""
        if match := re.search(r"no such table: (?:main\.)?(.+)$", said):
            there = self.closest(match[1], self.names)
            there = there or (self.names[0] if len(self.names) == 1 else None)
            return there and replaced(sql, match[1], quoted(there))
        match = re.search(r"no such column: \"?(.+?)\"?(?: - should this be .*)?$", said)
        if match is None:
            return None
        name = match[1].rpartition(".")[2].strip('"')
        every = [head for heads in self.heads for head in heads]
        if there := self.closest(name, every):
            return replaced(sql, name, quoted(there))
        if f'"{name}"' in sql:  # Words in the quotes that names have.
            return sql.replace(f'"{name}"', "'" + name.replace("'", "''") + "'")
        return None

    @staticmethod
    def closest(said: str, names: Sequence[str]) -> str | None:
        plain_ = {snake(name): name for name in reversed(names)}
        if snake(said) in plain_:
            return plain_[snake(said)]
        near = difflib.get_close_matches(snake(said), list(plain_), 1, 0.8)
        return plain_[near[0]] if near else None


def replaced(sql: str, name: str, by: str) -> str:
    """Every mention of a name outside of words in quotes."""
    bare_ = re.escape(name)
    pattern = re.compile(
        rf"('(?:[^']|'')*')|\"{bare_}\"|`{bare_}`|\[{bare_}\]|(?<![\w\"]){bare_}(?![\w\"])"
    )
    return pattern.sub(lambda match: match[1] or by, sql)


def only_reading(action: int, one: str | None, two: str | None, *_: str | None) -> int:
    if action == sqlite3.SQLITE_FUNCTION and str(two).casefold() == "load_extension":
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in ALLOWED else sqlite3.SQLITE_DENY


def part(start: int, end: int) -> Callable[[Any], Any]:
    def found(value: Any) -> int | None:
        text = str(value or "")[start:end]
        return int(text) if text.isdigit() else None

    return found


def quarter(value: Any) -> int | None:
    month = part(5, 7)(value)
    return None if month is None else (month + 2) // 3


# What other databases have and SQLite doesn't.
PARTS: dict[str, Callable[[Any], Any]] = {
    "year": part(0, 4), "month": part(5, 7), "day": part(8, 10), "quarter": quarter,
}  # fmt: skip


def told(found: Found) -> str:
    """A result as lines of text."""
    if not found.heads:
        return "Nothing."
    lines, size = [" | ".join(found.heads)], 0
    for row in found.rows:
        line = " | ".join(said(one) for one in row)
        size += len(line)
        if size > LETTERS:
            break
        lines.append(line)
    left = found.count - (len(lines) - 1)
    if not found.count:
        lines.append("(no rows)")
    elif left:
        over = "more than " if found.count >= COUNTED else ""
        lines.append(f"(and {over}{left:,} more rows that aren't shown: narrow it down)")
    return "\n".join(lines)


def said(value: Any) -> str:
    """A value as it's told to a model: numbers without commas."""
    if isinstance(value, float):
        return f"{round(value, 6):.15g}"
    return "" if value is None else " ".join(str(value).split())[:300]

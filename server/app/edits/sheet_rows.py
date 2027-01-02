"""Steps that change what's in a list (SPEC §F23): its order, rows that go, a new column with a
formula in every row, a total below."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from typing import Any
from xml.etree import ElementTree as ET

from ..files import sheet_filling, sheet_tidy
from ..files.calc import Calculator, Fault, Unknown, Value
from ..files.formula import filled, letters
from ..files.sheet_dress import PRESETS
from ..files.sheet_grid import named, used
from .cells import check_formula
from .desk import WORDS, Asked, Spot, Table, column
from .sheet_draws import amount, said_value
from .sheet_looks import code_for
from .sheet_tests import Told, in_row, rows_like
from .text import Refused

# The rows ---------------------------------------------------------------------------------------

DOWN = re.compile(
    r"^-|[\s,(:]+(?:desc(?:ending)?|largest(?: first)?|highest(?: first)?|biggest(?: first)?|"
    r"newest(?: first)?|latest(?: first)?|z\s*(?:-|to)\s*a|down|high to low)\)?\s*$",
    re.I,
)
UP = re.compile(
    r"[\s,(:]+(?:asc(?:ending)?|smallest(?: first)?|lowest(?: first)?|oldest(?: first)?|"
    r"earliest(?: first)?|a\s*(?:-|to)\s*z|up|low to high)\)?\s*$",
    re.I,
)


def sorted_by(spot: Spot) -> Asked:
    keys = [(UP.sub("", DOWN.sub("", one)).strip(), bool(DOWN.search(one))) for one in spot.step.by]
    if not keys and spot.area() and not spot.refs() and spot.area().casefold() not in WORDS:
        keys = [(one.strip(), False) for one in spot.area().split(",")]
        spot.step = spot.step.model_copy(update={"cells": ""})
    table = spot.table([one for one, _ in keys])
    if not keys:
        keys = [(table.heads[table.left], False)]
    by = [(column(one, table), down) for one, down in keys]
    words = []
    for c, down in by:
        found = sheet_tidy.Found(table.left, table.right, first=table.head + 1, last=table.last)
        kind = spot.desk.reading(spot.index).kind(found, c)
        how = {
            "number": ("smallest first", "largest first"),
            "date": ("oldest first", "newest first"),
            "words": ("A to Z", "Z to A"),
        }[kind][down]
        words.append(f"{table.heads[c]}, {how}")
    edit = {"op": "sort", "at": named(table.body), "by": [[c, down] for c, down in by]}
    return Asked([edit], f"Sort by {'; then by '.join(words)}")


def filtered(spot: Spot) -> Asked:
    table = spot.table()
    return Asked([{"op": "filter", "at": named(table.box)}], "Put filter buttons on the heading")


def tabled(spot: Spot) -> Asked:
    table = spot.table()
    name = spot.step.name or spot.step.title
    edit = {"op": "table", "at": named(table.box), "name": name}
    more = f' called "{name}"' if name else ""
    return Asked([edit], f"Make {named(table.box)} an Excel table{more}, with filters and stripes")


FEW = 40  # Places where rows go one after the other.


def without(first: int, last: int) -> list[dict[str, Any]]:
    """Takes rows out, from the last ones on: so many at once as the engine takes."""
    starts = reversed(range(first, last + 1, 1000))
    return [{"op": "delete_rows", "at": a, "count": min(1000, last - a + 1)} for a in starts]


def rid_of(
    spot: Spot, table: Table, gone: list[int]
) -> tuple[list[dict[str, Any]], list[list[str]]]:
    """Takes some of a table's rows out, and says what was in the first of them."""
    groups: list[list[int]] = []
    for r in gone:
        if groups and groups[-1][1] == r - 1:
            groups[-1][1] = r
        else:
            groups.append([r, r])
    reading, wide = spot.desk.reading(spot.index), range(table.left, table.right + 1)
    lines = [reading.cells.line(r) for r in gone]
    beside = any(len(cell) and c not in wide for line in lines for c, cell in line.items())
    edits: list[dict[str, Any]]
    if beside or len(groups) > FEW:  # All in one go, to the end of the list.
        edits = [{"op": "sort", "at": named(table.body), "by": [], "last": gone}]
        first, last = table.last - len(gone) + 1, table.last
        if beside:  # What's next to them stays where it is.
            edits.append({"op": "clear", "at": named((first, table.left, last, table.right))})
        else:
            edits += without(first, last)
    else:
        edits = [one for a, b in reversed(groups) for one in without(a, b)]
    old = [[table.heads[c] for c in wide]]
    return edits, old + [[reading.words(r, c) for c in wide] for r in gone[:12]]


def doubles(spot: Spot) -> Asked:
    """Rows that are there again go, and the first of them stays."""
    step = spot.step
    wanted = [UP.sub("", DOWN.sub("", one)).strip() for one in step.by or step.columns or step.rows]
    table = spot.table(wanted)
    every = list(range(table.left, table.right + 1))
    by = [column(one, table) for one in wanted] or every
    reading, seen, gone = spot.desk.reading(spot.index), set[tuple[str, ...]](), list[int]()
    for r in range(table.head + 1, table.last + 1):
        key = tuple(" ".join(reading.words(r, c).casefold().split()) for c in by)
        if not any(key):
            continue
        if key in seen:
            gone.append(r)
        seen.add(key)
    if not gone:
        raise Refused("no two rows are alike in " + ", ".join(table.heads[c] for c in by))
    edits, old = rid_of(spot, table, gone)
    count = f"{len(gone):,} duplicate row{'s' if len(gone) > 1 else ''}"
    same = f" (same {', '.join(table.heads[c] for c in by)})" if set(by) != set(every) else ""
    return Asked(edits, f"Remove {count}{same}", "remove", old=old)


def emptied(spot: Spot) -> Asked:
    """The rows between others that have nothing in them go."""
    box = used(spot.desk.book.sheet_root(spot.index))
    full = {r for r, line in spot.desk.reading(spot.index).cells.rows.items() if words_in(line)}
    gone = [r for r in range(box[0], box[2]) if r not in full] if box else []
    if not gone:
        raise Refused("there are no empty rows")
    groups = [(r, r) for r in gone]
    for n in range(len(groups) - 2, -1, -1):
        if groups[n][1] == groups[n + 1][0] - 1:
            groups[n : n + 2] = [(groups[n][0], groups[n + 1][1])]
    if len(groups) > 10 * FEW:
        raise Refused("there are empty rows in too many places")
    count = f"{len(gone):,} empty row{'s' if len(gone) > 1 else ''}"
    edits = [one for a, b in reversed(groups) for one in without(a, b)]
    return Asked(edits, f"Delete {count}", "remove")


def words_in(row: ET.Element) -> bool:
    return any(len(cell) for cell in row)


def struck(spot: Spot) -> Asked:
    """Rows that are as it's said go, or the ones that are named."""
    areas, when = spot.refs(), spot.step.when.strip().casefold()
    if when.startswith("duplicate"):  # The first of them stays.
        by = [] if areas or spot.area().casefold() in WORDS else spot.area().split(",")
        by = [one for one in by if one.strip()]
        return doubles(replace(spot, step=spot.step.model_copy(update={"by": by, "cells": ""})))
    if when in ("empty", "blank", "is empty", "are empty") and not spot.area():
        return emptied(spot)
    if when:
        told = rows_like(spot)
        table, gone = told.table, holding(spot, told)
        if not gone:
            raise Refused(f"there is no row where {told.words}")
        if len(gone) > table.last - table.head - 1:
            raise Refused(f"every row is one where {told.words}: nothing would be left")
        words = f"{len(gone):,} row{'s' if len(gone) > 1 else ''} where {told.words}"
    elif areas:
        table = spot.table()
        gone = sorted({r for box in areas for r in range(box[0], box[2] + 1)})
        gone = [r for r in gone if table.head < r <= table.last]
        named_ = [f"{a[0] + 1}–{a[2] + 1}" if a[0] < a[2] else str(a[0] + 1) for a in areas]
        words = f"row{'s' if len(gone) > 1 else ''} {', '.join(named_)}"
        if not gone:
            raise Refused(f"there is nothing in {words}")
    else:
        raise Refused('say which rows, such as when: "Status is Paid", or "empty" with a column')
    edits, old = rid_of(spot, table, gone)
    return Asked(edits, f"Delete {words}", "remove", old=old)


# More of a table --------------------------------------------------------------------------------

LONG = 4000  # Rows up to which each can be compared with all the others.


def holding(spot: Spot, told: Told) -> list[int]:
    """The rows that are as it's told."""
    table, formula = told.table, told.formula
    rows = range(table.head + 1, table.last + 1)
    if len(rows) > LONG and re.search(r"[A-Z]\$?\d+:\$?[A-Z]", formula(rows[0])):
        raise Refused(f"that can only be told of up to {LONG:,} rows")
    return [r for r, value in worked(spot, rows, table.right + 1, formula) if truly(value)]


def truly(value: Value) -> bool:
    return value is True or isinstance(value, float) and value != 0


def worked(
    spot: Spot, rows: Iterable[int], c: int, formula: Callable[[int], str]
) -> Iterator[tuple[int, Value]]:
    """What a formula comes to in some rows."""
    book = spot.desk.book.book()
    if book is None:
        raise Refused("this workbook is too large for that")
    calc = Calculator(book, lambda key: book.cells[key].value if key in book.cells else None)
    try:
        for r in rows:
            yield r, calc.work_out((spot.index, r, c), formula(r))
    except (Unknown, ValueError, IndexError) as exc:
        raise Refused(f"{formula(table_row(rows))} can't be worked out here") from exc


def table_row(rows: Iterable[int]) -> int:
    return next(iter(rows), 0)


def widened(spot: Spot) -> Asked:
    """A new column at the right of a table, with a formula in every row, or the same in one that's
    there."""
    step, name = spot.step, (spot.step.name or spot.step.title).strip()
    if not name:
        raise Refused("say in name what the column is called")
    wanted = [one.strip("@[] ") for one in re.findall(r"\[[^\[\]]+\]", step.formula)]
    table = spot.table(wanted)
    reading = spot.desk.reading(spot.index)
    formula, shown = in_row(step.formula, table) if step.formula.strip() else ("", "")
    first, value = table.head + 1, None
    if formula:
        check_formula(formula, name)
        value = next(worked(spot, [first], table.right + 1, lambda _: formula[1:]))[1]
        if isinstance(value, Fault) and value.code == "#NAME?":
            raise Refused(f"{formula} isn't a formula that can be worked out")
    there = next((c for c, head in table.heads.items() if head.casefold() == name.casefold()), None)
    words = f": {shown}" if formula else ""
    edits: list[dict[str, Any]] = []
    if there is not None:
        if not formula:
            raise Refused(f'there is a column "{name}" already')
        at_, text, kind = there, f'Fill the column "{table.heads[there]}"{words}', "change"
    else:
        at_, kind = table.right + 1, "add"
        rows = range(max(0, table.head - 1), max([table.last, *table.totals]) + 2)
        if any(reading.value(r, c) not in (None, "") for r in rows for c in (at_, at_ + 1)):
            edits.append({"op": "insert_columns", "at": at_, "count": 1})
        head = named((table.head, at_, table.head, at_))
        edits.append({"op": "fill", "at": head, "input": name, "beside": table.right})
        text = f'Add a column "{name}"{words}'
    body = named((first, at_, table.last, at_))
    fill: dict[str, Any] = {"op": "fill", "at": body, "input": formula}
    edits.append(fill if there is not None else {**fill, "beside": table.right})
    number = isinstance(value, float) and not isinstance(value, bool)
    if there is None:
        edits.append({"op": "grow", "at": named((*table.box[:2], table.box[2], table.right))})
        total = next((r for r in table.totals), None)
        summed_ = [c for c in table.heads if total is not None and reading.formula(total, c)]
        if number and total is not None and summed_ and not step.number:
            own = filled(reading.formula(total, summed_[0]), 0, at_ - summed_[0])
            where = named((total, at_, total, at_))
            edits.append({"op": "fill", "at": where, "input": f"={own}", "beside": table.right})
    if step.number:
        code = code_for(spot, step.number, [(first, at_, table.last, at_)])
        edits.append({"op": "look", "at": body, "look": {"code": code}})
    elif isinstance(value, float) and number:
        share = "/" in formula and abs(value) <= 1.5 and sheet_tidy.SHARE.search(name)
        code = "0.0%" if share else "#,##0.00" if odd(value) else ""
        edits += [{"op": "look", "at": body, "look": {"code": code}, "plain": True}] if code else []
    edits.append({"op": "widths", "at": f"{letters(at_)}:{letters(at_)}", "grow": True})
    return Asked(edits, text, kind)


def odd(value: float) -> bool:
    """Whether a number has more digits behind the point than anyone reads."""
    return abs(value * 100 - round(value * 100)) > 1e-6


def totaled(spot: Spot) -> Asked:
    """A row below a table that says what its columns come to: one for sums, one for averages."""
    step, asked = spot.step, [one for one in spot.step.values if one.strip()]
    plain = [re.sub(r"^\s*\w+ of ", "", one) for one in asked]
    table = spot.table(plain)
    if table.totals:
        raise Refused(f"there is a total already, in row {table.totals[-1] + 1}")
    found = sheet_tidy.Found(table.left, table.right, first=table.head + 1, last=table.last)
    reading = spot.desk.reading(spot.index)
    numeric = [c for c in table.heads if reading.kind(found, c) == "number"]
    sums: list[tuple[int, str]] = []
    for one in asked:
        what = amount(one, table, numeric)
        if "does" not in what:
            raise Refused("a share is for pivot or add_column")
        sums.append((column(what["column"], table), str(what["does"])))
    if not asked:
        sums = [
            (c, "sum") for c in numeric
            if c > table.left and not sheet_tidy.NAMED.search(table.heads[c])
            and not sheet_tidy.SHARE.search(table.heads[c])
        ]  # fmt: skip
    if not sums:
        raise Refused("there are no numbers to add up: say in values which columns")
    shown = [said_value({"column": table.heads[c], "does": one}) for c, one in sums]
    text, r, columns = (
        f"Add a total below: {', '.join(shown)}",
        table.last + 1,
        [c for c, _ in sums],
    )
    if sheet_filling.table_of(spot.desk.book, spot.index, table.box):
        if len(set(columns)) < len(columns):
            raise Refused("a column of this table can only have one total")
        labels = {} if table.left in columns else {table.left: step.name.strip() or "Total"}
        edit = {"op": "totals", "at": named(table.box), "does": {**labels, **dict(sums)}}
        return Asked([edit, *wider(columns)], text, "add")
    rows = list(dict.fromkeys(does for _, does in sums))
    wide, edits = range(max(0, table.left - 1), table.right + 2), list[dict[str, Any]]()
    if any(reading.value(r + len(rows), c) not in (None, "") for c in wide):
        edits.append({"op": "insert_rows", "at": r, "count": len(rows)})
    for n, does in enumerate(rows, r):
        mine = [c for c, one in sums if one == does]
        if table.left not in mine:
            label = (step.name.strip() if len(rows) == 1 else "") or NAMES.get(does, "Total")
            where = named((n, table.left, n, table.left))
            edits.append({"op": "fill", "at": where, "input": label})
        for c in mine:
            where, name = named((n, c, n, c)), {"count": "COUNTA"}.get(does, does.upper())
            area = f"{letters(c)}{table.head + 2}:{letters(c)}{table.last + 1}"
            edits.append({"op": "fill", "at": where, "input": f"={name}({area})"})
            if does == "average":
                look = {"code": "#,##0.00"}
                edits.append({"op": "look", "at": where, "look": look, "plain": True})
    row = named((r, table.left, r + len(rows) - 1, table.right))
    edits.append({"op": "look", "at": row, "look": dict(PRESETS["total"])})
    return Asked([*edits, *wider(columns)], text, "add")


NAMES = {"average": "Average", "count": "Count", "max": "Highest", "min": "Lowest"}


def wider(columns: Iterable[int]) -> list[dict[str, Any]]:
    """Columns as wide as they have to be for what's in them now, and not narrower than before."""
    at_ = ",".join(f"{letters(c)}:{letters(c)}" for c in columns)
    return [{"op": "widths", "at": at_, "grow": True}]

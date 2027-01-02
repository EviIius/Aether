"""Steps that draw what's in a list (SPEC §F23): charts and pivot tables. A list whose rows belong
together is added up before it's drawn."""

from __future__ import annotations

import difflib
import re
from dataclasses import replace
from typing import Any

from ..errors import AppError
from ..files import sheet_charting, sheet_pivoting, sheet_tidy
from ..files.chart_writing import KINDS as CHARTS
from ..files.number_format import serial_date
from ..files.pivots import NAMED as UNITS
from ..files.sheet_grid import named, used
from ..files.sheet_sorting import calendar_of
from ..files.sheet_steps import boxes
from ..files.sheet_tables import corners
from ..files.sheet_ways import overlap
from .desk import Asked, SheetStep, Spot, Table, at, close, column, refusal
from .text import Refused

# Charts and pivot tables ------------------------------------------------------------------------


def target(spot: Spot, edit: dict[str, Any]) -> tuple[str, str]:
    """Where something new goes: on which sheet, said in words, and the name of one it needs."""
    on = spot.step.on.strip().strip("'")
    if spot.step.where:
        if not corners(spot.step.where.replace("$", "").upper()):
            raise Refused(f'"{spot.step.where}" isn\'t a cell: say one such as H2')
        edit["where"] = spot.step.where.replace("$", "").upper()
    if not on or (spot.desk.has(on) and on.casefold() == spot.sheet.casefold()):
        return "", ""
    if spot.desk.has(on):
        edit["on"] = spot.desk.name(spot.desk.index(on))
        return f' on "{edit["on"]}"', ""
    edit["new"] = spot.desk.free(on)
    return f' on a new sheet "{edit["new"]}"', str(edit["new"])


def hanging(spot: Spot, said: str) -> tuple[int, sheet_charting.Hung]:
    """A chart by its title, on the sheet a step is about or on any other, or by its number."""
    book, word = spot.desk.book, said.strip().strip('"').casefold()
    order = [spot.index, *(n for n in range(len(book.sheets)) if n != spot.index)]
    there = [(n, one) for n in order for one in sheet_charting.hung(book, n)]
    for index, one in there:
        if word and one.title.casefold() == word:
            return index, one
    mine = [one for index, one in there if index == spot.index] or [one for _, one in there]
    digits = re.fullmatch(r"(?:the\s+)?(?:chart\s*)?(\d{1,2})", word)
    if digits and 0 < int(digits[1]) <= len(mine):
        return next(one for one in there if one[1] is mine[int(digits[1]) - 1])
    if len(mine) == 1 and re.fullmatch(r"(?:the\s+)?(?:\w+\s+)?(?:chart|graph)?", word):
        return next(one for one in there if one[1] is mine[0])
    near = difflib.get_close_matches(word, [one.title.casefold() for _, one in there], 1, 0.75)
    if near:
        return next(one for one in there if one[1].title.casefold() == near[0])
    if not there:
        raise Refused("there are no charts in this file")
    names = ", ".join(f'"{one.title}" on "{spot.desk.name(index)}"' for index, one in there)
    raise Refused(f'there is no chart "{said}". There is {names}')


TIMELY = re.compile(
    r"over time|trend|timeline|history|(?:by|per|each|every) (?:day|date|week|month|quarter|year)|"
    r"daily|weekly|monthly|quarterly|yearly|development",
    re.I,
)


def timely(step: SheetStep) -> bool:
    """Whether a chart is about how something goes on."""
    return step.kind in ("line", "area") or bool(TIMELY.search(step.title))


def charted(spot: Spot) -> Asked:
    step = spot.step
    wanted = [one for one in [*step.columns, *step.lines] if one.strip()]
    if not wanted and not step.cells and not step.replaces:
        wanted = mentioned(step.title, spot.desk.tables(spot.index))
    near = spot.near and [t for t in spot.desk.tables(spot.index) if overlap(t.box, spot.near)]
    if near:  # Of the pivot table that was only just made. What isn't one of its headings is known.
        wanted = [one for one in wanted if close(one, near[0].heads) is not None]
    areas = spot.refs()
    kind: str = step.kind or "column"
    edit: dict[str, Any] = {"op": "chart", "kind": kind, "stacked": step.stacked}
    edit["numbers"], title, label, moved = step.numbers, step.title, "", None
    if step.replaces:
        home, old = hanging(spot, step.replaces)
        edit["instead"] = old.title or step.replaces
        if home != spot.index and not step.on:
            edit["on"] = spot.desk.name(home)
        about = sheet_charting.drawn(spot.desk.book, old)
        if about and not wanted and not areas and spot.desk.has(about[0]):
            # Drawn another way: what it's about stays.
            title, areas = title or old.title, about[1]
            kind = step.kind or (old.kind if old.kind in CHARTS else kind)
            moved = spot.desk.index(about[0])
            edit["kind"], spot = kind, replace(spot, index=moved)
            if home != moved:
                edit["on"] = spot.desk.name(home)
            else:
                edit.pop("on", None)
    if areas and not wanted:
        edit["at"] = at(areas)
    else:
        named_ = [one for one in wanted if not SPAN.match(one)] or wanted
        table = near[0] if near else spot.table(named_)
        found = sheet_tidy.Found(table.left, table.right, first=table.head + 1, last=table.last)
        reading = spot.desk.reading(spot.index)
        kinds = {c: reading.kind(found, c) for c in range(table.left, table.right + 1)}
        dates = [c for c in kinds if kinds[c] == "date"]
        spots, unit = [], ""
        for one in wanted:
            c = close(one, table.heads)
            if c is None and dates and (match := SPAN.match(one.strip())):  # "Month"
                c, unit = dates[0], match[2].casefold()
            spots.append(column(one, table) if c is None else c)
        spots = sorted(set(spots))
        told = [c for c in spots if kinds[c] != "number"]
        if not told and not near:  # Only what's drawn was named: by what may be in the title.
            there = [close(one, table.heads) for one in mentioned(step.title, [table])]
            told = [c for c in there if c is not None and kinds[c] != "number"]
        numbers = [c for c in spots or kinds if kinds[c] == "number"]
        numbers = numbers or [c for c in kinds if kinds[c] == "number"]  # Only labels were named.
        others = [c for c in kinds if kinds[c] != "number"]
        across = next(iter(told or (dates if timely(step) else []) or others), None)
        if across is not None and dates and timely(step) and not set(told) & set(dates):
            if repeats(spot, table, across, kinds[across]):  # Each of them, as time goes on.
                across = dates[0]
        if kind == "scatter":
            across = None
        if across is not None:
            label = table.heads[across]
            if numbers and (unit or repeats(spot, table, across, kinds[across])):
                second = next((c for c in told if c != across), None)
                return summed(spot, table, edit, across, second, numbers, kinds[across], unit)
        picked = spots or list(kinds)
        if across is not None and across not in picked:
            picked = [across, *picked]
        if not any(kinds[c] == "number" for c in picked):
            picked += numbers
        edit["at"] = ",".join(joined(table, [c for c in picked if c == across or c in numbers
                                             or kind == "scatter" or c in spots]))  # fmt: skip
        title = title or (table.title if not spots else "")
    try:
        drawn = sheet_charting.about(
            spot.desk.book, spot.index, boxes(spot.desk.book, spot.index, str(edit["at"])), kind,
            None, tuple(step.lines),
        )  # fmt: skip
    except AppError as exc:
        raise Refused(exc.message) from None
    if len(drawn.series) < 2:  # There's nothing to put it on.
        step, edit["stacked"] = step.model_copy(update={"stacked": ""}), ""
    shown = [one.name for one in drawn.series if one.name]
    edit["title"] = title or titled(shown, label)
    edit["lines"] = [one for one in shown if any(close(w, {0: one}) == 0 for w in step.lines)]
    if near and spot.dated:  # Time goes from left to right.
        edit["by_rows"] = spot.dated == "columns"
    place, makes = target(spot, edit)
    return Asked([edit], chart_said(step, kind, edit["title"]) + place, "add", makes, index=moved)


def mentioned(title: str, tables: list[Table]) -> list[str]:
    """The headings a chart's title speaks of, where no columns are said: "Spending by category"."""
    for table in tables:
        heads = [head for head in table.heads.values() if len(head) > 1]
        found = [
            head
            for head in heads
            if re.search(rf"\b{re.escape(re.sub('y$', '', head))}(?:y|ies|e?s)?\b", title, re.I)
        ]
        if found:
            return found
    return []


def chart_said(step: SheetStep, kind: str, title: str) -> str:
    how = {"stacked": "Stacked ", "percent": "100% stacked "}.get(step.stacked, "")
    what = f"{how}{kind} chart"
    if step.replaces:
        what = f'Replace the chart "{step.replaces}" with a {what.lower()}'
        title = "" if title.casefold() == step.replaces.strip().casefold() else title
    return f"{what[0].upper()}{what[1:]}" + (f' "{title}"' if title else "")


SUMMED = re.compile(r"\b(totals?|sums?|by|per|each)\b", re.I)


def repeats(spot: Spot, table: Table, labels: int, kind: str) -> bool:
    """Whether the rows of a list have to be added up before they make a chart: the same label in
    many of them, or dates that come again or don't follow each other."""
    reading = spot.desk.reading(spot.index)
    rows = range(table.head + 1, table.last + 1)
    if kind == "date":
        days = [v for r in rows if isinstance(v := reading.value(r, labels), float)]
        return len(days) > 2 and any(b <= a for a, b in zip(days, days[1:], strict=False))
    there = [one.casefold() for r in rows if (one := reading.words(r, labels))]
    if SUMMED.search(spot.step.title):
        return len(set(there)) < len(there)
    return len(there) > 6 and len(set(there)) < 0.6 * len(there)


def summed(
    spot: Spot,
    table: Table,
    chart: dict[str, Any],
    across: int,
    second: int | None,
    numbers: list[int],
    kind: str,
    unit: str,
) -> Asked:
    """A chart of a list whose rows belong together: a pivot table adds them up, and the chart
    draws that."""
    step, heads, reading = spot.step, table.heads, spot.desk.reading(spot.index)
    label, word = heads[across], heads[across].lower()
    rows: list[Any] = [label]
    columns: list[Any] = [heads[second]] if second is not None else []
    pivot: dict[str, Any] = {"op": "pivot", "at": named(table.box)}
    there = [reading.value(r, across) for r in range(table.head + 1, table.last + 1)]
    if kind == "date":
        days = [one for one in there if isinstance(one, float)]
        years = (max(days) - min(days)) / 365 if days else 0
        unit = unit or ("month" if 0.17 < years <= 4 else "year" if years > 4 else "day")
        if unit != "day":
            rows, word = [[label, f"{unit}s"]], unit
            if not columns and unit != "year" and calendar_years(spot, days) > 1:
                columns = [[label, "years"]]  # A line for each year.
    elif not calendar_of(there) and not any(re.search(r"\d", str(one)) for one in there[:50]):
        pivot["most"] = 0  # The largest first, where there's no order of their own.
    if chart["kind"] in ("pie", "doughnut"):
        columns, numbers = [], numbers[:1]
    if columns:
        numbers = numbers[:1]
    if not columns and len(numbers) < 2:
        step, chart["stacked"] = step.model_copy(update={"stacked": ""}), ""
    values = [{"column": heads[c], "does": "sum"} for c in numbers]
    what = " and ".join(part for part in (", ".join(heads[c] for c in numbers[:-1]),
                                          heads[numbers[-1]]) if part)  # fmt: skip
    title = step.title or f"{what} by {word}"
    name = spot.desk.free(step.name or title)
    pivot |= {"rows": rows, "columns": columns, "values": values, "title": title, "name": name}
    chart |= {"of": "pivot", "title": title, "by_rows": False}
    place, _ = target(spot, chart)
    chart.pop("new", None)
    if step.on.strip().strip("'").casefold() == spot.sheet.casefold():
        chart["on"], place = spot.sheet, f' on "{spot.sheet}"'
    text = f"{chart_said(step, chart['kind'], title)}{place if 'on' in chart else ''}"
    return Asked([pivot, chart], f'{text}, added up on a new sheet "{name}"', "add", name)


def calendar_years(spot: Spot, days: list[float]) -> int:
    start, end = (serial_date(one, spot.desk.book.epoch1904) for one in (min(days), max(days)))
    return end.year - start.year + 1


def joined(table: Table, spots: list[int]) -> list[str]:
    """Columns of a table, those beside each other as one area."""
    runs: list[list[int]] = []
    for c in dict.fromkeys(spots):
        if runs and runs[-1][1] == c - 1:
            runs[-1][1] = c
        else:
            runs.append([c, c])
    return [named((table.head, a, table.last, b)) for a, b in runs]


def titled(shown: list[str], label: str) -> str:
    """A title for a chart that wasn't given one."""
    shown = [re.sub(r"^Sum of (?=\S)", "", one) for one in shown]
    if not shown or len(shown) > 3:
        return ""
    what = " and ".join(part for part in (", ".join(shown[:-1]), shown[-1]) if part)
    return f"{what} by {label.lower()}" if label else what


VALUE = re.compile(
    r"^(?:the\s+)?(sum|total|count|number|average|avg|mean|max(?:imum)?|highest|largest|min(?:imum)?|"
    r"lowest|smallest|share|percent(?:age)?|%)\s*(?:of|in|:)?\s*(?:the\s+)?(.*)$",
    re.I,
)
TURNED = re.compile(
    r"^(.+?)\s*[(:,]\s*(sum|count|average|avg|mean|max|min|share|percent|%)\)?$", re.I
)
WORKS = {
    "sum": "sum", "total": "sum", "count": "count", "number": "count", "average": "average",
    "avg": "average", "mean": "average", "max": "max", "maximum": "max", "highest": "max",
    "largest": "max", "min": "min", "minimum": "min", "lowest": "min", "smallest": "min",
}  # fmt: skip
SPAN = re.compile(
    r"^(.*?)[\s(,:]*(?:by|per|each|grouped by)?\s*\b(day|month|quarter|year)s?(?:ly)?\)?$", re.I
)


def amount(said: str, table: Table, numeric: list[int]) -> dict[str, Any]:
    """What's to be worked out: "average of Amount"."""
    plain = close(said, table.heads)
    does = ""
    if plain is None or not re.fullmatch(
        r"[\W_]*", re.sub(re.escape(table.heads[plain]), "", said, flags=re.I)
    ):
        if match := VALUE.match(said.strip()):
            does, rest = match[1].casefold(), match[2]
            plain = column(rest, table) if rest.strip() else (numeric[0] if numeric else table.left)
        elif match := TURNED.match(said.strip()):
            does, plain = match[2].casefold(), column(match[1], table)
    if plain is None:
        raise refusal(said, table)
    out: dict[str, Any] = {"column": table.heads[plain]}
    if does in ("share", "percent", "percentage", "%"):
        return {**out, "share": "percentOfTotal"}
    works = WORKS.get(does) or ("sum" if plain in numeric else "count")
    return {**out, "does": works}


def pivoted(spot: Spot) -> Asked:
    step = spot.step
    named_ = [one for one in [*step.rows, *step.columns] if one.strip()]
    table = spot.table([one for one in named_ if not SPAN.match(one)])
    found = sheet_tidy.Found(table.left, table.right, first=table.head + 1, last=table.last)
    reading = spot.desk.reading(spot.index)
    kinds = {c: reading.kind(found, c) for c in range(table.left, table.right + 1)}
    numeric = [c for c, kind in kinds.items() if kind == "number"]
    dates = [c for c, kind in kinds.items() if kind == "date"]

    def side(said: str, across: bool = False) -> Any:
        unit, c = "", close(said, table.heads)
        if c is None and (match := SPAN.match(said.strip())):
            unit = match[2].casefold()
            c = column(match[1], table) if match[1].strip() else (dates[0] if dates else None)
        if c is None:
            c = column(said, table)
        if c in dates:
            days = {v for r in range(table.head + 1, table.last + 1)
                    if isinstance(v := reading.value(r, c), float)}  # fmt: skip
            long = bool(days) and max(days) - min(days) > 45
            many = len(days) > (12 if across else 31)
            unit = unit or step.dates_by or ("month" if long or many else "day")
        else:
            unit = ""
        return table.heads[c] if unit in ("", "day") else [table.heads[c], f"{unit}s"]

    rows = [side(one) for one in step.rows if one.strip()]
    columns = [side(one, True) for one in step.columns if one.strip()]
    if not rows and not columns:
        raise Refused("say in rows which headings go down")
    asked = [one for one in step.values if one.strip()]
    if not asked:
        taken = {one if isinstance(one, str) else one[0] for one in [*rows, *columns]}
        left = [c for c in numeric if table.heads[c] not in taken]
        asked = [table.heads[left[-1]]] if left else [f"count of {table.heads[table.left]}"]
    values = [amount(one, table, numeric) for one in asked]
    edit: dict[str, Any] = {"op": "pivot", "at": named(table.box), "rows": rows, "values": values}
    edit["columns"] = columns
    only = []
    for one in step.only:
        name, _, words = one.partition(":") if ":" in one else one.partition("=")
        picked = [word.strip() for word in re.split(r",|\bor\b", words) if word.strip()]
        where = side(name)
        only.append([where if isinstance(where, str) else where[0],
                     "" if isinstance(where, str) else where[1], picked])  # fmt: skip
    if only:
        edit["only"] = only
    if step.largest_first:
        edit["most"] = 0
    by = [said_side(one) for one in [*rows, *columns]]
    what = " and ".join(part for part in (", ".join(said_value(v) for v in values[:-1]),
                                          said_value(values[-1])) if part)  # fmt: skip
    title = step.title or f"{what[0].upper()}{what[1:]} by {' and '.join(by)}"
    edit["title"] = title
    text = f"Pivot table: {what} by {' and '.join(by)}"
    if only:
        text += ", only " + "; ".join(f"{one[0]} {' or '.join(one[2])}" for one in only)
    if step.replaces:
        edit["instead"] = step.replaces
        return Asked([edit], f'{text}, in the place of the one on "{step.replaces}"', "add")
    # The list's own sheet only counts with a place: without, it's there to say what's added up.
    own = step.on.strip().strip("'").casefold() in ("", spot.sheet.casefold())
    if step.where and own:
        edit["on"] = spot.sheet
    there = spot.desk.index(step.on) if not own and spot.desk.has(step.on) else None
    near = None if there is None else used(spot.desk.book.sheet_root(there))
    if there is not None and near and not step.where:  # Where there's room for it.
        try:
            high, wide = sheet_pivoting.sized(spot.desk.book, spot.index, table.box, edit)
        except AppError as exc:
            raise Refused(exc.message) from None
        r, c = sheet_charting.room(spot.desk.book, there, near, wide * 80, high * 20)
        edit["where"] = named((r, c, r, c))
    place, makes = target(spot, edit)
    if "new" in edit:
        edit["name"] = edit.pop("new")
    elif "on" not in edit:
        edit["name"] = makes = spot.desk.free(step.name or step.title or "Pivot")
        place = f' on a new sheet "{makes}"'
    return Asked([edit], text + place, "add", makes)


def said_side(one: Any) -> str:
    return str(one) if isinstance(one, str) else UNITS[one[1]].lower()


def said_value(one: dict[str, Any]) -> str:
    does = {"count": "number of", "average": "average", "max": "highest", "min": "lowest"}
    if one.get("share"):
        return f"share of {one['column']}"
    return " ".join(
        part for part in (does.get(str(one.get("does")), ""), str(one["column"])) if part
    )

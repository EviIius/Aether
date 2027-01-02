"""Summing up a list by what its rows have in common, as a pivot table does: the lines down and
across, and the number where two of them meet. Only the working out; where it comes from and how a
file has it is sheet_pivoting.py's and pivot_writing.py's business."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import fsum

from ..errors import AppError
from .calc import Fault, Value
from .number_format import serial_date
from .sheet_sorting import calendar_of, ranked

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
UNITS = ("months", "quarters", "years")  # From fine to coarse.
NAMED = {"months": "Month", "quarters": "Quarter", "years": "Year"}
DOES = {
    "sum": "Sum", "count": "Count", "average": "Average", "max": "Max", "min": "Min",
    "countNums": "Count", "product": "Product",
}  # fmt: skip
SHARES = {"percentOfTotal", "percentOfRow", "percentOfCol"}
BLANK, GRAND = "(blank)", "Grand Total"
MOST_DOWN, MOST_ACROSS = 5_000, 200


@dataclass
class Source:
    """A list: what its columns are called, and its rows."""

    heads: list[str]
    records: list[list[Value]]
    codes: list[str]  # The number format of each column.
    dated: list[bool]
    epoch1904: bool = False

    def column(self, n: int) -> list[Value]:
        return [record[n] for record in self.records]


@dataclass(frozen=True)
class Axis:
    """A column that lines go by. Its dates can go together: by months, quarters or years."""

    column: int
    by: str = ""


@dataclass(frozen=True)
class Amount:
    """What's counted up: a column, and how. As a share, of all or of its row or column."""

    column: int
    does: str = "sum"
    name: str = ""
    code: str = ""
    share: str = ""


@dataclass
class Ask:
    """What a pivot table is to show."""

    rows: list[Axis]
    columns: list[Axis]
    amounts: list[Amount]
    only: dict[Axis, frozenset[int]] = field(default_factory=dict)  # Which of its items count.
    pages: list[Axis] = field(default_factory=list)  # What's above the table, to choose by.
    most: int | None = None  # The amount that puts the largest first.
    quiet: frozenset[Axis] = frozenset()  # Lines that say nothing of their own.


class Items:
    """What a column has, each once, in the order it's shown. It's kept in that order too: some
    programs take a place among these for one among those."""

    def __init__(self, source: Source, axis: Axis) -> None:
        self.axis = axis
        self.values: list[Value] = []
        self.of: list[int] = []  # Which of them each record has.
        if axis.by:
            self.grouped(source)
            return
        known: dict[object, Value] = {}
        for value in source.column(axis.column):
            known.setdefault(same(value), None if value == "" else value)
        calendar = calendar_of(known.values())
        keys = sorted(known, key=lambda key: ranked(known[key], calendar))
        self.values = [known[key] for key in keys]
        spot = {key: at for at, key in enumerate(keys)}
        self.of = [spot[same(value)] for value in source.column(axis.column)]

    def grouped(self, source: Source) -> None:
        """Dates by what they have in common. Before and after them stands what would be out of
        their span: that's how a file has it."""
        self.start, self.end = span(source, self.axis.column)
        by, first = self.axis.by, self.start.year
        last = (self.end - timedelta(days=1)).year
        names = {
            "months": MONTHS,
            "quarters": tuple(f"Qtr{n}" for n in range(1, 5)),
            "years": tuple(str(year) for year in range(first, last + 1)),
        }[by]
        self.values = [f"<{plain_date(self.start)}", *names, f">{plain_date(self.end)}"]
        for value in source.column(self.axis.column):
            assert isinstance(value, float)
            when = serial_date(value, source.epoch1904)
            at = {"months": when.month, "quarters": (when.month + 2) // 3}
            self.of.append(at.get(by, when.year - first + 1))

    def said(self, at: int) -> Value:
        """What stands for one of them."""
        value = self.values[at]
        return BLANK if value is None else value


def same(value: Value) -> object:
    """What makes two values the same one: not their capital letters."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value.casefold()
    return (type(value).__name__, value.code if isinstance(value, Fault) else value)


def plain_date(when: datetime) -> str:
    return f"{when.month}/{when.day}/{when.year}"


def span(source: Source, column: int) -> tuple[datetime, datetime]:
    """From the day of the first date to the day after the last."""
    days = []
    for n, value in enumerate(source.column(column)):
        if not isinstance(value, float) or isinstance(value, bool) or not source.dated[column]:
            what = "is empty" if value in (None, "") else "isn't a date"
            raise AppError(
                "bad_input",
                f'"{source.heads[column]}" can\'t go by dates: what it has in row {n + 2} of the '
                f"list {what}.",
                422,
            )
        days.append(value)
    low, high = (serial_date(float(int(v)), source.epoch1904) for v in (min(days), max(days)))
    return low, high + timedelta(days=1)


def apart(source: Source, column: int, unit: str) -> list[Axis]:
    """The lines for dates by a unit: under their years, when there's more than one."""
    start, end = span(source, column)
    many = start.year != (end - timedelta(days=1)).year
    return [*([Axis(column, "years")] if many and unit != "years" else []), Axis(column, unit)]


# The numbers


class Tally:
    """The values where two lines meet."""

    __slots__ = ("fault", "numbers", "seen")

    def __init__(self) -> None:
        self.seen, self.numbers = 0, list[float]()
        self.fault: Fault | None = None

    def add(self, value: Value) -> None:
        if value is None or value == "":
            return
        self.seen += 1
        if isinstance(value, Fault):
            self.fault = self.fault or value
        elif isinstance(value, float) and not isinstance(value, bool):
            self.numbers.append(value)

    def comes_to(self, does: str) -> Value:
        numbers = self.numbers
        if not self.seen:
            return None
        if does == "count":
            return float(self.seen)
        if does == "countNums":
            return float(len(numbers))
        if self.fault:
            return self.fault
        if does == "average":
            return tidy(fsum(numbers) / len(numbers)) if numbers else Fault("#DIV/0!")
        if does in ("max", "min"):
            return (max if does == "max" else min)(numbers, default=0.0)
        if does == "product":
            out = 1.0
            for one in numbers:
                out *= one
            return out if numbers else 0.0
        return tidy(fsum(numbers))


def tidy(value: float) -> float:
    """What Excel would show of it: 928.97, not 928.9699999999999."""
    return float(f"{value:.15g}")


Path = tuple[int, ...]


@dataclass(frozen=True)
class Line:
    """A row or a column of a pivot table."""

    path: Path  # The items it's about, from the outermost in; none for the total of all.
    kind: str = "data"  # "default" for what a group comes to, "grand" for all.
    amount: int = 0


@dataclass(frozen=True)
class Spot:
    """A cell, counted from the table's top left corner."""

    r: int
    c: int
    value: Value
    # "corner", "caption", "label" down the side, "over" the numbers, "amount", and "total" for
    # the words beside or over what all comes to.
    kind: str
    level: int = 0
    axis: Axis | None = None
    amount: int = -1


class Worked:
    """A pivot table, worked out."""

    def __init__(self, source: Source, ask: Ask) -> None:
        self.source, self.ask = source, ask
        axes = [*ask.rows, *ask.columns, *ask.pages, *ask.only]
        self.items = {axis: Items(source, axis) for axis in dict.fromkeys(axes)}
        for axis, most in [(a, MOST_DOWN) for a in ask.rows] + [
            (a, MOST_ACROSS) for a in ask.columns
        ]:
            count = len(self.items[axis].values)
            if count > most:
                name = source.heads[axis.column]
                raise AppError(
                    "bad_input",
                    f'"{name}" has {count:,} different values, too many to go by. Choose a column '
                    "that many rows have in common.",
                    422,
                )
        self.tallies: dict[tuple[Path, Path, int], Tally] = {}
        self.add_up()
        self.down = self.lines(ask.rows, False)
        self.across = self.lines(ask.columns, True)

    def add_up(self) -> None:
        ask, tallies = self.ask, self.tallies
        rows = [self.items[axis].of for axis in ask.rows]
        columns = [self.items[axis].of for axis in ask.columns]
        chosen = [(self.items[axis].of, items) for axis, items in ask.only.items()]
        counted = sorted({amount.column for amount in ask.amounts})
        for n, record in enumerate(self.source.records):
            if any(of[n] not in items for of, items in chosen):
                continue
            down = tuple(of[n] for of in rows)
            across = tuple(of[n] for of in columns)
            for i in range(len(down) + 1):
                for j in range(len(across) + 1):
                    for column in counted:
                        key = (down[:i], across[:j], column)
                        found = tallies.get(key)
                        if found is None:
                            found = tallies[key] = Tally()
                        found.add(record[column])

    def value(self, down: Path, across: Path, amount: int) -> Value:
        said = self.ask.amounts[amount]
        found = self.tallies.get((down, across, said.column))
        value = found.comes_to(said.does) if found else None
        if not said.share or not isinstance(value, float):
            return value
        whole = {"percentOfRow": (down, ()), "percentOfCol": ((), across)}.get(said.share, ((), ()))
        of = self.tallies[*whole, said.column].comes_to(said.does)
        if not isinstance(of, float) or not of:
            return Fault("#DIV/0!")
        return value / of

    def lines(self, axes: list[Axis], across: bool) -> list[Line]:
        """The lines of one side, in their order, with what groups and all of it come to."""
        depth, amounts = len(axes), range(len(self.ask.amounts))
        ways: set[Path] = {over if across else down for down, over, _ in self.tallies}
        children: dict[Path, list[int]] = {}
        for path in ways:
            if path:
                children.setdefault(path[:-1], []).append(path[-1])
        out: list[Line] = []

        def walk(path: Path) -> None:
            for at in self.ranked(path, children.get(path, []), across):
                one = (*path, at)
                if across:
                    if len(one) == depth:
                        out.extend(Line(one, "data", n) for n in amounts)
                        continue
                    walk(one)
                    if axes[len(path)] not in self.ask.quiet:
                        out.extend(Line(one, "default", n) for n in amounts)
                else:
                    out.append(Line(one))
                    walk(one)

        walk(())
        if across:
            out.extend(Line((), "grand" if depth else "data", n) for n in amounts)
        elif depth:
            out.append(Line((), "grand"))
        return out

    def ranked(self, path: Path, there: list[int], across: bool) -> list[int]:
        if across or self.ask.most is None:
            return sorted(there)
        most = self.ask.most

        def much(at: int) -> float:
            value = self.value((*path, at), (), most)
            return value if isinstance(value, float) else float("-inf")

        return sorted(sorted(there), key=much, reverse=True)

    # How it's laid out

    @property
    def heading(self) -> int:
        """How many rows its heading has."""
        depth = len(self.ask.columns)
        return 1 + depth + (1 if depth and len(self.ask.amounts) > 1 else 0)

    @property
    def size(self) -> tuple[int, int]:
        return self.heading + len(self.down), 1 + len(self.across)

    def name(self, n: int) -> str:
        """What an amount is called."""
        said = self.ask.amounts[n]
        if said.name:
            return said.name
        head = self.source.heads[said.column]
        return f"{'Share' if said.share else DOES[said.does]} of {head}"

    def caption(self, axes: Sequence[Axis]) -> str:
        """What the lines of one side go by: "Category / Account"."""
        names: list[str] = []
        for axis in axes:
            if axis.by == "years" and any(a.column == axis.column and a != axis for a in axes):
                continue  # It's the months that are in them.
            names.append(NAMED[axis.by] if axis.by else self.source.heads[axis.column])
        return " / ".join(names)

    def spots(self, captions: tuple[str, str]) -> Iterator[Spot]:
        """The cells. `captions` are what the lines down and the lines across are called."""
        ask, heading = self.ask, self.heading
        depth, several = len(ask.columns), len(ask.amounts) > 1
        low = heading - 1
        yield Spot(low, 0, captions[0], "corner")
        if depth:
            if not several:
                yield Spot(0, 0, self.name(0), "caption")
            yield Spot(0, 1, captions[1], "corner")
        before: Path = (-1,) * depth
        for n, line in enumerate(self.across, 1):
            if not depth:
                yield Spot(low, n, self.name(line.amount), "over", amount=line.amount)
                continue
            told = self.name(line.amount) if several else ""
            if line.kind == "grand":
                yield Spot(1, n, f"Total {told}" if several else GRAND, "total")
                continue
            if line.kind == "default":
                level = len(line.path) - 1
                said = self.worded(ask.columns[level], line.path[level])
                yield Spot(1 + level, n, f"{said} {told or 'Total'}", "over")
                continue
            for level in range(depth):
                if line.path[: level + 1] != before[: level + 1]:
                    axis = ask.columns[level]
                    value = self.items[axis].said(line.path[level])
                    yield Spot(1 + level, n, value, "over", axis=axis)
            before = line.path
            if several:
                yield Spot(low, n, told, "over", amount=line.amount)
        for r, row in enumerate(self.down, heading):
            level = len(row.path) - 1
            if row.kind == "grand":
                yield Spot(r, 0, GRAND, "total")
            else:
                axis = ask.rows[level]
                value = self.items[axis].said(row.path[level])
                yield Spot(r, 0, value, "label", level, axis)
                if axis in ask.quiet and level < len(ask.rows) - 1:
                    continue
            for c, line in enumerate(self.across, 1):
                value = self.value(row.path, line.path, line.amount)
                if value is not None:
                    yield Spot(r, c, value, "amount", amount=line.amount)

    def worded(self, axis: Axis, at: int) -> str:
        """An item in words, as in "2026 Total"."""
        value = self.items[axis].said(at)
        if isinstance(value, float) and not isinstance(value, bool):
            from .number_format import shown

            return shown(value, self.source.codes[axis.column], self.source.epoch1904).text
        return str(value)


def chosen(items: Items, words: Iterable[str], show: Callable[[Value], str]) -> frozenset[int]:
    """Which items some words name."""
    there = {show(items.said(n)).casefold(): n for n in range(len(items.values))}
    found = set()
    for word in words:
        if word.strip().casefold() not in there:
            known = ", ".join(show(items.said(n)) for n in range(min(12, len(items.values))))
            raise AppError(
                "bad_input", f'There\'s no "{word}" in that column. It has: {known}.', 422
            )
        found.add(there[word.strip().casefold()])
    return frozenset(found)

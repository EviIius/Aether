"""Working out a workbook's formulas, so a change shows in its totals right away: in the
reader, in what the model reads, and in viewers that never calculate (a phone's preview).

It knows the functions people use. What it doesn't know it leaves alone, and it checks itself
first: where it can't reproduce the result Excel saved, it isn't trusted with that cell
(`recalculated`). Excel works everything out again when the file is opened there.
"""

from __future__ import annotations

import math
import re
import statistics
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_UP, ROUND_UP, Decimal
from functools import lru_cache
from time import monotonic
from typing import Any

from .formula import Corner, area, sheet_name, tokens
from .number_format import formatted

Key = tuple[int, int, int]  # Sheet, row, column, all from 0.
SECONDS = 4.0  # A workbook that takes longer keeps the results it had.


class Unknown(Exception):
    """Something here that Aether can't work out."""


@dataclass(frozen=True)
class Fault:
    """An error value: #N/A, #DIV/0!…"""

    code: str


NA, VALUE, DIV, REF, NUM, NAME = (
    Fault(code) for code in ("#N/A", "#VALUE!", "#DIV/0!", "#REF!", "#NUM!", "#NAME?")
)
Value = float | str | bool | Fault | None


@dataclass
class Grid:
    """A range or a list of values, row by row. `at` is where a range stands."""

    rows: list[list[Value]]
    at: Key | None = None

    def flat(self) -> Iterator[Value]:
        for row in self.rows:
            yield from row


Result = Value | Grid


@dataclass
class Cell:
    value: Value = None
    formula: str = ""
    given_up: bool = False  # Aether couldn't work it out once: it stays Excel's.


@dataclass
class Table:
    """A table of the workbook: its columns by name, and where its data stands."""

    sheet: int
    top: int  # The first row of data.
    bottom: int
    left: int
    columns: list[str]
    header: int | None = None


@dataclass
class Book:
    """What there is to calculate with: every cell, and what names mean."""

    sheets: list[str]
    cells: dict[Key, Cell]
    names: dict[str, str] = field(default_factory=dict)
    tables: dict[str, Table] = field(default_factory=dict)
    epoch1904: bool = False


# Reading a formula --------------------------------------------------------------------

Node = tuple[Any, ...]
POWER = {
    "=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1,
    "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5,
}  # fmt: skip


@lru_cache(maxsize=20_000)
def parsed(formula: str) -> Node:
    parts = [(kind, text) for kind, text in tokens(formula) if kind != "space"]
    at = 0

    def peek() -> str:
        return parts[at][1] if at < len(parts) else ""

    def take(text: str = "") -> tuple[str, str]:
        nonlocal at
        if at >= len(parts) or (text and parts[at][1] != text):
            raise Unknown(formula)
        at += 1
        return parts[at - 1]

    def expression(low: int = 0) -> Node:
        left = unary()
        while POWER.get(peek(), 0) > low:
            op = take()[1]
            left = ("op", op, left, expression(POWER[op]))
        return left

    def unary() -> Node:
        if peek() in ("-", "+"):
            sign = take()[1]
            inner = unary()
            return ("minus", inner) if sign == "-" else inner
        node = primary()
        while peek() == "%":
            take()
            node = ("percent", node)
        return node

    def arguments() -> list[Node]:
        found: list[Node] = []
        while peek() != ")":
            found.append(("blank",) if peek() == "," else expression())
            if peek() == ",":
                take()
                if peek() == ")":
                    found.append(("blank",))
        take(")")
        return found

    def primary() -> Node:
        sheet: str | None = None
        kind, text = take()
        if kind == "sheet":
            sheet = sheet_name(text)
            kind, text = take()
        if kind in ("cell", "range"):
            return ("ref", sheet, *area(text), kind == "range")
        if kind == "number":
            return ("value", float(text))
        if kind == "string":
            return ("value", text[1:-1].replace('""', '"'))
        if kind == "error":
            return ("value", Fault(text))
        if kind == "table":
            return ("table", text)
        if kind == "name":
            if peek() == "(":
                take()
                name = text.upper().removeprefix("_XLFN.").removeprefix("_XLWS.")
                return ("call", name, arguments())
            if text.upper() in ("TRUE", "FALSE"):
                return ("value", text.upper() == "TRUE")
            return ("name", text)
        if text == "(":
            inner = expression()
            take(")")
            return inner
        if text == "{":
            rows: list[list[Node]] = [[]]
            while peek() != "}":
                rows[-1].append(unary())
                if peek() in (",", ";") and take()[1] == ";":
                    rows.append([])
            take("}")
            return ("list", rows)
        raise Unknown(formula)

    node = expression()
    if at != len(parts):
        raise Unknown(formula)
    return node


def references(node: Node) -> Iterator[Node]:
    """Every cell, range, name and table a formula rests on."""
    if node[0] in ("ref", "name", "table"):
        yield node
    for part in node[1:]:
        if isinstance(part, tuple) and part and isinstance(part[0], str):
            yield from references(part)
        elif isinstance(part, list):
            for item in part:
                for one in item if isinstance(item, list) else [item]:
                    yield from references(one)


# Values -------------------------------------------------------------------------------


def number(value: Value) -> float:
    if isinstance(value, Fault):
        raise Wrong(value)
    if value is None or value == "":
        return 0.0 if value is None else fail(VALUE)
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("$", "")
        percent = text.endswith("%")
        try:
            return float(text.rstrip("%")) / (100 if percent else 1)
        except ValueError:
            return fail(VALUE)
    return value


def power(x: float, y: float) -> float:
    if x == 0 and y < 0:
        return fail(DIV)
    result = x**y
    return result if isinstance(result, float) else fail(NUM)


class Wrong(Exception):
    """A formula whose result is an error value."""

    def __init__(self, fault: Fault) -> None:
        self.fault = fault


def fail(fault: Fault) -> float:
    raise Wrong(fault)


def text_of(value: Value) -> str:
    if isinstance(value, Fault):
        raise Wrong(value)
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return value
    return str(int(value)) if value.is_integer() and abs(value) < 1e15 else f"{value:.15g}"


def truth(value: Value) -> bool:
    if isinstance(value, str):
        if value.upper() in ("TRUE", "FALSE"):
            return value.upper() == "TRUE"
        raise Wrong(VALUE)
    return number(value) != 0


def rank(value: Value) -> tuple[int, Any]:
    """Excel's order: numbers, then text, then FALSE and TRUE."""
    if isinstance(value, bool):
        return 2, value
    if isinstance(value, str):
        return 1, value.casefold()
    return 0, float(f"{value or 0.0:.15g}")


def compared(op: str, left: Value, right: Value) -> bool:
    for value in (left, right):
        if isinstance(value, Fault):
            raise Wrong(value)
    if left is None:
        left = "" if isinstance(right, str) else False if isinstance(right, bool) else 0.0
    if right is None:
        right = "" if isinstance(left, str) else False if isinstance(left, bool) else 0.0
    a, b = rank(left), rank(right)
    return {
        "=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b,
    }[op]  # fmt: skip


def rounded(value: float, digits: float, how: str) -> float:
    if not math.isfinite(value):
        raise Wrong(NUM)
    step = Decimal(1).scaleb(-int(digits))
    return float((Decimal(repr(value)) / step).quantize(Decimal(1), rounding=how) * step)


def matcher(wanted: Value) -> Callable[[Value], bool]:
    """A condition as SUMIF and COUNTIF take it: ">=10", "Rent*", 5."""
    if isinstance(wanted, Fault):
        raise Wrong(wanted)
    if not isinstance(wanted, str):
        plain = 0.0 if wanted is None else wanted
        return lambda value: value is not None and rank(value) == rank(plain)
    found = re.match(r"(<>|<=|>=|=|<|>)?(.*)$", wanted, re.S)
    assert found is not None
    op, rest = found[1] or "=", found[2]
    amount = as_number(rest.replace(",", "").replace("$", "").rstrip("%"))
    if amount is not None:
        limit = amount / 100 if rest.endswith("%") else amount
        if op == "=":
            return lambda value: as_number(value) == limit
        if op == "<>":
            return lambda value: as_number(value) != limit
        return lambda value: isinstance(value, float) and compared(op, value, limit)
    if op not in ("=", "<>"):
        return lambda value: isinstance(value, str) and compared(op, value, rest)
    same = like(rest)
    return (lambda value: not same(value)) if op == "<>" else same


def like(text: str) -> Callable[[Value], bool]:
    """Whether a value is this text, whatever the case, with * and ? for what may vary."""
    if not text:
        return lambda value: value is None or value == ""
    pattern = re.compile(wild(text) + r"\Z", re.I | re.S)
    return lambda value: isinstance(value, str) and pattern.match(value) is not None


def as_number(value: Value) -> float | None:
    """A number, or text that is one."""
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return value if isinstance(value, float) else None


def wild(text: str) -> str:
    """Excel's * ? ~ as a regular expression."""
    out, escaped = "", False
    for char in text:
        if escaped:
            out, escaped = out + re.escape(char), False
        elif char == "~":
            escaped = True
        else:
            out += {"*": ".*", "?": "."}.get(char, re.escape(char))
    return out


# Working it out -----------------------------------------------------------------------

START = datetime(1899, 12, 30)


def serial(moment: datetime | date) -> float:
    if not isinstance(moment, datetime):
        moment = datetime(moment.year, moment.month, moment.day)
    return (moment - START) / timedelta(days=1)


def moment(value: float) -> datetime:
    try:
        return START + timedelta(days=value)
    except OverflowError:
        raise Wrong(NUM) from None


class Calculator:
    """One formula at a time, on the values `look` gives for the cells it names."""

    def __init__(self, book: Book, look: Callable[[Key], Value]) -> None:
        self.book, self.look = book, look
        self.index = {name.casefold(): i for i, name in enumerate(book.sheets)}
        self.edges: dict[int, tuple[int, int]] = {}
        for sheet, row, col in book.cells:
            low, right = self.edges.get(sheet, (0, 0))
            self.edges[sheet] = max(low, row), max(right, col)
        self.here: Key = (0, 0, 0)
        # So far down and right from the cell a formula is written for (a rule for many cells).
        self.shift = 0, 0

    def moved(self, corner: Corner) -> Corner:
        """A reference's corner, as it reads for the cell at hand."""
        row, col = corner.row, corner.col
        if row is not None and not corner.row_fixed:
            row += self.shift[0]
        if col is not None and not corner.col_fixed:
            col += self.shift[1]
        there = Corner(row, col)
        if not there.exists:
            raise Wrong(REF)
        return there

    def work_out(self, key: Key, formula: str) -> Value:
        """A formula's result. Raises Unknown for what it doesn't know."""
        self.here = key
        try:
            result = self.eval(parsed(formula.removeprefix("=")))
            if isinstance(result, Grid):
                if len(result.rows) == 1 and len(result.rows[0]) == 1:
                    result = result.rows[0][0]
                else:
                    raise Unknown(formula)
        except Wrong as exc:
            return exc.fault
        except (OverflowError, ZeroDivisionError):
            return NUM
        except RecursionError:
            raise Unknown(formula) from None
        if isinstance(result, float) and not math.isfinite(result):
            return NUM
        return 0.0 if result is None else result

    def box(self, node: Node) -> tuple[int, int, int, int, int]:
        """A reference as sheet, top, left, bottom, right (cut where the sheet ends)."""
        if node[0] == "name":
            meaning = self.book.names.get(node[1].casefold())
            inner = parsed(meaning) if meaning else ("blank",)
            if inner[0] != "ref":
                raise Unknown(node[1])
            return self.box(inner)
        if node[0] == "table":
            return self.table(node[1])
        _, named, start, end, _ = node
        if self.shift != (0, 0):
            start, end = self.moved(start), self.moved(end)
        sheet = self.here[0] if named is None else self.index.get(named.casefold(), -1)
        if sheet < 0:
            raise Unknown(str(named))
        low, right = self.edges.get(sheet, (0, 0))
        rows = (start.row, end.row) if start.row is not None else (0, low)
        cols = (start.col, end.col) if start.col is not None else (0, right)
        top, bottom = sorted(rows)
        left, right = sorted(cols)
        return sheet, top, left, bottom, right

    def table(self, text: str) -> tuple[int, int, int, int, int]:
        name, _, rest = text.partition("[")
        found = self.book.tables.get(name.casefold())
        if not name:
            sheet, row, col = self.here
            found = next(
                (
                    t
                    for t in self.book.tables.values()
                    if t.sheet == sheet
                    and t.top <= row <= t.bottom
                    and t.left <= col < t.left + len(t.columns)
                ),
                None,
            )
        if found is None:
            raise Unknown(text)
        wanted = rest[:-1].replace("[", "").replace("]", "")
        this_row = wanted.startswith("@") or "#This Row" in wanted
        wanted = wanted.lstrip("@").replace("#This Row,", "").replace("#Data,", "").strip()
        top, bottom = (self.here[1], self.here[1]) if this_row else (found.top, found.bottom)
        if wanted in ("", "#Data"):
            return found.sheet, top, found.left, bottom, found.left + len(found.columns) - 1
        names = [column.casefold() for column in found.columns]
        ends = [part.strip().casefold() for part in wanted.split(":")]
        if any(part not in names for part in ends) or not (found.top <= top <= found.bottom):
            raise Unknown(text)
        places = sorted(found.left + names.index(part) for part in ends)
        return found.sheet, top, places[0], bottom, places[-1]

    def grid(self, node: Node) -> Grid:
        sheet, top, left, bottom, right = self.box(node)
        low, far = self.edges.get(sheet, (0, 0))
        bottom, right = max(top, min(bottom, low)), max(left, min(right, far))
        if (bottom - top + 1) * (right - left + 1) > 400_000:
            raise Unknown("range")
        return Grid(
            [
                [self.look((sheet, r, c)) for c in range(left, right + 1)]
                for r in range(top, bottom + 1)
            ],
            (sheet, top, left),
        )

    def eval(self, node: Node) -> Result:
        kind = node[0]
        if kind == "value":
            return node[1]  # type: ignore[no-any-return]
        if kind == "blank":
            return None
        if kind == "ref" and not node[4]:
            sheet, top, left, _, _ = self.box(node)
            return self.look((sheet, top, left))
        if kind in ("ref", "table"):
            found = self.grid(node)
            if kind == "table" and len(found.rows) == 1 and len(found.rows[0]) == 1:
                return found.rows[0][0]
            return found
        if kind == "name":
            meaning = self.book.names.get(node[1].casefold())
            if meaning is None:
                raise Unknown(node[1])
            return self.eval(parsed(meaning))
        if kind == "minus":
            return self.each(self.eval(node[1]), lambda v: -number(v))
        if kind == "percent":
            return self.each(self.eval(node[1]), lambda v: number(v) / 100)
        if kind == "list":
            return Grid([[self.one(item) for item in row] for row in node[1]])
        if kind == "op":
            return self.both(node[1], self.eval(node[2]), self.eval(node[3]))
        run = FUNCTIONS.get(node[1])
        if run is None:
            raise Unknown(node[1])
        return run(self, node[2])

    def one(self, node: Node) -> Value:
        """A single value; a range of one cell counts."""
        found = self.eval(node)
        if isinstance(found, Grid):
            if len(found.rows) == 1 and len(found.rows[0]) == 1:
                return found.rows[0][0]
            raise Unknown("a range where one value belongs")
        return found

    def each(self, value: Result, work: Callable[[Value], Value]) -> Result:
        if isinstance(value, Grid):
            return Grid([[guarded(work, v) for v in row] for row in value.rows])
        return work(value)

    def both(self, op: str, left: Result, right: Result) -> Result:
        def work(a: Value, b: Value) -> Value:
            if op == "&":
                return text_of(a) + text_of(b)
            if op in ("=", "<>", "<", ">", "<=", ">="):
                return compared(op, a, b)
            x, y = number(a), number(b)
            if op == "+":
                return x + y
            if op == "-":
                # Excel takes a difference in the last digits for none at all.
                gone = x - y
                return 0.0 if abs(gone) < 1e-15 * max(abs(x), abs(y)) else gone
            if op == "*":
                return x * y
            if op == "/":
                return x / y if y else fail(DIV)
            return power(x, y)

        if not isinstance(left, Grid) and not isinstance(right, Grid):
            return work(left, right)
        a = left if isinstance(left, Grid) else Grid([[left]])
        b = right if isinstance(right, Grid) else Grid([[right]])
        height = max(len(a.rows), len(b.rows))
        width = max(len(a.rows[0]), len(b.rows[0]))

        def pick(grid: Grid, r: int, c: int) -> Value:
            row = grid.rows[0 if len(grid.rows) == 1 else r]
            return row[0 if len(row) == 1 else c]

        try:
            return Grid(
                [
                    [
                        guarded(lambda v: work(v[0], v[1]), (pick(a, r, c), pick(b, r, c)))
                        for c in range(width)
                    ]
                    for r in range(height)
                ]
            )
        except IndexError:
            raise Wrong(NA) from None

    def numbers(self, args: Iterable[Node]) -> list[float]:
        """The numbers among a function's arguments. In cells text and TRUE don't count."""
        found: list[float] = []
        for node in args:
            value = self.eval(node)
            if isinstance(value, Grid) or node[0] in ("ref", "name", "table"):
                for one in value.flat() if isinstance(value, Grid) else [value]:
                    if isinstance(one, Fault):
                        raise Wrong(one)
                    if isinstance(one, float):
                        found.append(one)
            elif value is not None or node[0] == "blank":
                found.append(number(value))
        return found

    def values(self, args: Iterable[Node]) -> list[Value]:
        found: list[Value] = []
        for node in args:
            value = self.eval(node)
            found.extend(value.flat() if isinstance(value, Grid) else [value])
        return found

    def whole(self, node: Node) -> Grid:
        found = self.eval(node)
        return found if isinstance(found, Grid) else Grid([[found]])


def guarded(work: Callable[[Any], Value], value: Any) -> Value:
    try:
        return work(value)
    except Wrong as exc:
        return exc.fault


# Functions ----------------------------------------------------------------------------

Function = Callable[[Calculator, list[Node]], Result]
FUNCTIONS: dict[str, Function] = {}


def function(*names: str) -> Callable[[Function], Function]:
    def keep(run: Function) -> Function:
        for name in names:
            FUNCTIONS[name] = run
        return run

    return keep


def total(name: str, work: Callable[[list[float]], float]) -> None:
    FUNCTIONS[name] = lambda calc, args: float(work(calc.numbers(args)))


def plain(name: str, work: Callable[..., Value], numeric: bool = True) -> None:
    """A function of single values."""

    def run(calc: Calculator, args: list[Node]) -> Result:
        given = [calc.one(node) for node in args]
        try:
            return work(*[number(v) for v in given] if numeric else [text_of(v) for v in given])
        except TypeError:
            raise Unknown(name) from None
        except ValueError:
            raise Wrong(NUM) from None

    FUNCTIONS[name] = run


def mean(found: list[float]) -> float:
    return math.fsum(found) / len(found) if found else fail(DIV)


total("SUM", math.fsum)
total("AVERAGE", mean)
total("MIN", lambda n: min(n, default=0.0))
total("MAX", lambda n: max(n, default=0.0))
total("PRODUCT", lambda n: math.prod(n) if n else 0.0)
total("MEDIAN", lambda n: statistics.median(n) if n else fail(NUM))
total("SUMSQ", lambda n: math.fsum(v * v for v in n))
for name in ("STDEV", "STDEV.S"):
    total(name, lambda n: statistics.stdev(n) if len(n) > 1 else fail(DIV))
for name in ("VAR", "VAR.S"):
    total(name, lambda n: statistics.variance(n) if len(n) > 1 else fail(DIV))
total("STDEV.P", lambda n: statistics.pstdev(n) if n else fail(DIV))
total("VAR.P", lambda n: statistics.pvariance(n) if n else fail(DIV))
plain("ABS", abs)
plain("INT", lambda x: float(math.floor(x)))
plain("SQRT", lambda x: math.sqrt(x))
plain("EXP", lambda x: math.exp(x))
plain("LN", lambda x: math.log(x))
plain("LOG10", lambda x: math.log10(x))
plain("LOG", lambda x, base=10.0: math.log(x) / math.log(base))
plain("POWER", power)
plain("SIGN", lambda x: float((x > 0) - (x < 0)))
plain("PI", lambda: math.pi)
plain("MOD", lambda x, y: x - y * math.floor(x / y) if y else fail(DIV))
plain("QUOTIENT", lambda x, y: float(math.trunc(x / y)) if y else fail(DIV))
plain("ROUND", lambda x, n=0.0: rounded(x, n, ROUND_HALF_UP))
plain("ROUNDUP", lambda x, n=0.0: rounded(x, n, ROUND_UP))
plain("ROUNDDOWN", lambda x, n=0.0: rounded(x, n, ROUND_DOWN))
plain("TRUNC", lambda x, n=0.0: rounded(x, n, ROUND_DOWN))
plain("EVEN", lambda x: math.copysign(math.ceil(abs(x) / 2) * 2, x))
plain("ODD", lambda x: math.copysign(math.ceil((abs(x) - 1) / 2) * 2 + 1, x or 1))


def stepped(how: str) -> Callable[..., Value]:
    def work(x: float, step: float = 1.0, _: float = 0.0) -> Value:
        if not step:
            return 0.0
        size = Decimal(repr(abs(step)))
        return float((Decimal(repr(x)) / size).quantize(Decimal(1), rounding=how) * size)

    return work


for name in ("CEILING", "CEILING.MATH"):
    plain(name, stepped(ROUND_CEILING))
for name in ("FLOOR", "FLOOR.MATH"):
    plain(name, stepped(ROUND_FLOOR))
plain("MROUND", stepped(ROUND_HALF_UP))
TEXTS: dict[str, Callable[[str], Value]] = {
    "UPPER": str.upper,
    "LOWER": str.lower,
    "PROPER": str.title,
    "TRIM": lambda s: re.sub(" +", " ", s).strip(" "),
    "LEN": lambda s: float(len(s)),
    "VALUE": lambda s: number(s) if s.strip() else fail(VALUE),
}
for name, change in TEXTS.items():
    plain(name, change, numeric=False)


@function("COUNT")
def count(calc: Calculator, args: list[Node]) -> Result:
    return float(sum(isinstance(v, float) for v in calc.values(args)))


@function("COUNTA")
def counta(calc: Calculator, args: list[Node]) -> Result:
    return float(sum(v is not None for v in calc.values(args)))


@function("COUNTBLANK")
def countblank(calc: Calculator, args: list[Node]) -> Result:
    return float(sum(v in (None, "") for v in calc.values(args)))


@function("IF")
def if_(calc: Calculator, args: list[Node]) -> Result:
    if not 1 <= len(args) <= 3:
        raise Unknown("IF")
    if truth(calc.one(args[0])):
        return calc.eval(args[1]) if len(args) > 1 else True
    return calc.eval(args[2]) if len(args) > 2 else False


@function("IFS")
def ifs(calc: Calculator, args: list[Node]) -> Result:
    for test, result in zip(args[::2], args[1::2], strict=False):
        if truth(calc.one(test)):
            return calc.eval(result)
    raise Wrong(NA)


@function("SWITCH")
def switch(calc: Calculator, args: list[Node]) -> Result:
    value = calc.one(args[0])
    rest = args[1:]
    while len(rest) > 1:
        if compared("=", value, calc.one(rest[0])):
            return calc.eval(rest[1])
        rest = rest[2:]
    if rest:
        return calc.eval(rest[0])
    raise Wrong(NA)


@function("CHOOSE")
def choose(calc: Calculator, args: list[Node]) -> Result:
    index = int(number(calc.one(args[0])))
    if not 1 <= index < len(args):
        raise Wrong(VALUE)
    return calc.eval(args[index])


@function("IFERROR", "IFNA")
def iferror(calc: Calculator, args: list[Node]) -> Result:
    try:
        value = calc.eval(args[0])
    except Wrong as exc:
        value = exc.fault
    if isinstance(value, Fault):
        return calc.eval(args[1]) if len(args) > 1 else ""
    return value


def logic(name: str, work: Callable[[list[bool]], bool]) -> None:
    def run(calc: Calculator, args: list[Node]) -> Result:
        found = [truth(v) for v in calc.values(args) if v is not None and not isinstance(v, str)]
        return work(found) if found else fail(VALUE)

    FUNCTIONS[name] = run


logic("AND", all)
logic("OR", any)
logic("XOR", lambda found: sum(found) % 2 == 1)


@function("NOT")
def not_(calc: Calculator, args: list[Node]) -> Result:
    return not truth(calc.one(args[0]))


def tells(name: str, work: Callable[[Value], bool]) -> None:
    def run(calc: Calculator, args: list[Node]) -> Result:
        try:
            return work(calc.one(args[0]))
        except Wrong as exc:
            return work(exc.fault)

    FUNCTIONS[name] = run


tells("ISBLANK", lambda v: v is None)
tells("ISNUMBER", lambda v: isinstance(v, float))
tells("ISTEXT", lambda v: isinstance(v, str))
tells("ISLOGICAL", lambda v: isinstance(v, bool))
tells("ISERROR", lambda v: isinstance(v, Fault))
tells("ISNA", lambda v: v == NA)


@function("NA")
def na(calc: Calculator, args: list[Node]) -> Result:
    raise Wrong(NA)


FUNCTIONS["TRUE"], FUNCTIONS["FALSE"] = lambda calc, args: True, lambda calc, args: False


# Counting and adding what fits


def fitting(calc: Calculator, pairs: list[Node]) -> tuple[list[bool], int, int]:
    """Which places of the given ranges meet every condition, with the ranges' size."""
    keep: list[bool] = []
    height = width = 0
    for where, wanted in zip(pairs[::2], pairs[1::2], strict=False):
        grid = calc.whole(where)
        test = matcher(calc.one(wanted))
        height, width = len(grid.rows), len(grid.rows[0])
        here = [test(v) for v in grid.flat()]
        if keep and len(keep) != len(here):
            raise Wrong(VALUE)
        keep = [a and b for a, b in zip(keep, here, strict=True)] if keep else here
    return keep, height, width


def chosen(calc: Calculator, where: Node, keep: list[bool], height: int, width: int) -> list[float]:
    """The numbers of a range that starts where `where` does and is as large as the test's."""
    node = where
    if where[0] == "ref":
        sheet, top, left, _, _ = calc.box(where)
        rows = [
            [calc.look((sheet, r, c)) for c in range(left, left + width)]
            for r in range(top, top + height)
        ]
        grid = Grid(rows)
    else:
        grid = calc.whole(node)
    found = []
    for value, kept in zip(grid.flat(), keep, strict=False):
        if kept:
            if isinstance(value, Fault):
                raise Wrong(value)
            if isinstance(value, float):
                found.append(value)
    return found


def single(name: str, work: Callable[[list[float]], float]) -> None:
    def run(calc: Calculator, args: list[Node]) -> Result:
        keep, height, width = fitting(calc, args[:2])
        return float(work(chosen(calc, args[2] if len(args) > 2 else args[0], keep, height, width)))

    FUNCTIONS[name] = run


def several(name: str, work: Callable[[list[float]], float]) -> None:
    def run(calc: Calculator, args: list[Node]) -> Result:
        return float(work(chosen(calc, args[0], *fitting(calc, args[1:]))))

    FUNCTIONS[name] = run


single("SUMIF", math.fsum)
single("AVERAGEIF", mean)
several("SUMIFS", math.fsum)
several("AVERAGEIFS", mean)
several("MAXIFS", lambda n: max(n, default=0.0))
several("MINIFS", lambda n: min(n, default=0.0))


@function("COUNTIF", "COUNTIFS")
def countifs(calc: Calculator, args: list[Node]) -> Result:
    return float(sum(fitting(calc, args)[0]))


@function("SUMPRODUCT")
def sumproduct(calc: Calculator, args: list[Node]) -> Result:
    grids = [list(calc.whole(node).flat()) for node in args]
    if len({len(grid) for grid in grids}) != 1:
        raise Wrong(VALUE)
    amounts = []
    for row in zip(*grids, strict=True):
        product = 1.0
        for value in row:
            if isinstance(value, Fault):
                raise Wrong(value)
            # On its own a list of TRUE and FALSE adds up to nothing.
            product *= value if isinstance(value, float) else 0.0
        amounts.append(product)
    return math.fsum(amounts)


@function("SUBTOTAL")
def subtotal(calc: Calculator, args: list[Node]) -> Result:
    names = "AVERAGE COUNT COUNTA MAX MIN PRODUCT STDEV STDEV.P SUM VAR VAR.P".split()
    kind = int(number(calc.one(args[0]))) % 100
    if not 1 <= kind <= len(names):
        raise Wrong(VALUE)
    return FUNCTIONS[names[kind - 1]](calc, args[1:])


@function("LARGE")
def large(calc: Calculator, args: list[Node]) -> Result:
    found, place = sorted(calc.numbers(args[:1]), reverse=True), int(number(calc.one(args[1])))
    return found[place - 1] if 1 <= place <= len(found) else fail(NUM)


@function("SMALL")
def small(calc: Calculator, args: list[Node]) -> Result:
    found, place = sorted(calc.numbers(args[:1])), int(number(calc.one(args[1])))
    return found[place - 1] if 1 <= place <= len(found) else fail(NUM)


@function("RANK", "RANK.EQ")
def rank_eq(calc: Calculator, args: list[Node]) -> Result:
    value, found = number(calc.one(args[0])), calc.numbers(args[1:2])
    up = len(args) > 2 and number(calc.one(args[2])) != 0
    if value not in found:
        raise Wrong(NA)
    return 1.0 + sum(one < value if up else one > value for one in found)


# Looking things up


def place_of(wanted: Value, found: list[Value], how: int) -> int:
    """Where a value stands in a list: exactly (0), or the last one not above it (1) or not
    below it (-1), in a sorted list."""
    if isinstance(wanted, Fault):
        raise Wrong(wanted)
    if how == 0:
        test = like(wanted) if isinstance(wanted, str) else matcher(wanted)
        for index, value in enumerate(found):
            if test(value):
                return index
        raise Wrong(NA)
    best = -1
    for index, value in enumerate(found):
        if value is None or isinstance(value, Fault) or rank(value)[0] != rank(wanted)[0]:
            continue
        if compared("<=" if how > 0 else ">=", value, wanted):
            best = index
        else:
            break
    return best if best >= 0 else int(fail(NA))


@function("MATCH")
def match(calc: Calculator, args: list[Node]) -> Result:
    how = int(number(calc.one(args[2]))) if len(args) > 2 else 1
    return 1.0 + place_of(calc.one(args[0]), list(calc.whole(args[1]).flat()), how)


def lookup(rows: bool) -> Function:
    def run(calc: Calculator, args: list[Node]) -> Result:
        wanted, grid = calc.one(args[0]), calc.whole(args[1])
        index = int(number(calc.one(args[2]))) - 1
        near = truth(calc.one(args[3])) if len(args) > 3 else True
        lines = grid.rows if rows else [list(column) for column in zip(*grid.rows, strict=True)]
        if not 0 <= index < len(lines[0]):
            raise Wrong(REF)
        return lines[place_of(wanted, [line[0] for line in lines], int(near))][index]

    return run


FUNCTIONS["VLOOKUP"], FUNCTIONS["HLOOKUP"] = lookup(True), lookup(False)


@function("XLOOKUP")
def xlookup(calc: Calculator, args: list[Node]) -> Result:
    if len(args) > 4 and number(calc.one(args[4])) != 0:
        raise Unknown("XLOOKUP")
    where, what = calc.whole(args[1]), calc.whole(args[2])
    try:
        index = place_of(calc.one(args[0]), list(where.flat()), 0)
    except Wrong as exc:
        if exc.fault == NA and len(args) > 3 and args[3][0] != "blank":
            return calc.eval(args[3])
        raise
    if len(where.rows) > 1 or len(what.rows) == len(where.rows) == 1 != len(what.rows[0]):
        found = what.rows[index] if len(where.rows) > 1 else [what.rows[0][index]]
        return Grid([found]) if len(found) > 1 else found[0]
    return what.rows[0][index]


@function("INDEX")
def index_(calc: Calculator, args: list[Node]) -> Result:
    grid = calc.whole(args[0])
    given = [int(number(calc.one(node))) for node in args[1:3]]
    if len(given) == 1 and len(grid.rows) == 1:
        given = [1, given[0]]
    row, col = given[0], given[1] if len(given) > 1 else 1
    if row == 0 or col == 0:
        if row:
            return Grid([grid.rows[row - 1]])
        return Grid([[line[col - 1]] for line in grid.rows]) if col else grid
    if row > len(grid.rows) or col > len(grid.rows[0]) or row < 0 or col < 0:
        raise Wrong(REF)
    return grid.rows[row - 1][col - 1]


FUNCTIONS["ROW"] = lambda calc, args: float((calc.box(args[0])[1] if args else calc.here[1]) + 1)
FUNCTIONS["COLUMN"] = lambda calc, args: float((calc.box(args[0])[2] if args else calc.here[2]) + 1)


def side(node_rows: bool) -> Function:
    def run(calc: Calculator, args: list[Node]) -> Result:
        _, top, left, bottom, right = calc.box(args[0])
        return float(bottom - top + 1 if node_rows else right - left + 1)

    return run


FUNCTIONS["ROWS"], FUNCTIONS["COLUMNS"] = side(True), side(False)

# Words


@function("CONCATENATE", "CONCAT")
def concat(calc: Calculator, args: list[Node]) -> Result:
    return "".join(text_of(v) for v in calc.values(args))


@function("TEXTJOIN")
def textjoin(calc: Calculator, args: list[Node]) -> Result:
    between, skip = text_of(calc.one(args[0])), truth(calc.one(args[1]))
    found = [text_of(v) for v in calc.values(args[2:])]
    return between.join(v for v in found if v or not skip)


@function("LEFT")
def left_(calc: Calculator, args: list[Node]) -> Result:
    size = int(number(calc.one(args[1]))) if len(args) > 1 else 1
    return text_of(calc.one(args[0]))[: max(0, size)]


@function("RIGHT")
def right_(calc: Calculator, args: list[Node]) -> Result:
    size = int(number(calc.one(args[1]))) if len(args) > 1 else 1
    return text_of(calc.one(args[0]))[-size:] if size > 0 else ""


@function("MID")
def mid(calc: Calculator, args: list[Node]) -> Result:
    start, size = (int(number(calc.one(node))) for node in args[1:3])
    return text_of(calc.one(args[0]))[start - 1 : start - 1 + size] if start > 0 else fail(VALUE)


@function("SUBSTITUTE")
def substitute(calc: Calculator, args: list[Node]) -> Result:
    text, old, new = (text_of(calc.one(node)) for node in args[:3])
    if len(args) < 4:
        return text.replace(old, new) if old else text
    parts, which = text.split(old), int(number(calc.one(args[3])))
    if not old or which >= len(parts):
        return text
    return old.join(parts[:which]) + new + old.join(parts[which:])


def finds(exact: bool) -> Function:
    def run(calc: Calculator, args: list[Node]) -> Result:
        wanted, text = text_of(calc.one(args[0])), text_of(calc.one(args[1]))
        start = int(number(calc.one(args[2]))) - 1 if len(args) > 2 else 0
        if exact:
            at = text.find(wanted, start)
        else:
            found = re.compile(wild(wanted), re.I).search(text, start)
            at = found.start() if found else -1
        return float(at + 1) if at >= 0 else fail(VALUE)

    return run


FUNCTIONS["FIND"], FUNCTIONS["SEARCH"] = finds(True), finds(False)


@function("TEXT")
def text_(calc: Calculator, args: list[Node]) -> Result:
    value = calc.one(args[0])
    if isinstance(value, str):
        return value
    return formatted(number(value), text_of(calc.one(args[1])), calc.book.epoch1904)


@function("REPT")
def rept(calc: Calculator, args: list[Node]) -> Result:
    return (text_of(calc.one(args[0])) * max(0, int(number(calc.one(args[1])))))[:32_767]


@function("EXACT")
def exact(calc: Calculator, args: list[Node]) -> Result:
    return text_of(calc.one(args[0])) == text_of(calc.one(args[1]))


# Dates


def day_of(year: float, month: float, day: float) -> float:
    year = year + 1900 if 0 <= year < 1900 else year
    months = int(year) * 12 + int(month) - 1
    return serial(date(months // 12, months % 12 + 1, 1)) + math.floor(day) - 1


def months_on(start: float, months: float, last: bool = False) -> float:
    begin = moment(math.floor(start))
    count = begin.year * 12 + begin.month - 1 + int(months)
    first = date(count // 12, count % 12 + 1, 1)
    after = date((count + 1) // 12, (count + 1) % 12 + 1, 1)
    end = (after - timedelta(days=1)).day
    return serial(first) + (end if last else min(begin.day, end)) - 1


def weekday(value: float, kind: float = 1) -> float:
    monday = moment(value).weekday()  # Monday is 0.
    if kind == 1:
        return float((monday + 1) % 7 + 1)
    return float(monday + 1) if kind == 2 else float(monday)


def between(start: float, end: float, unit: str) -> Value:
    a, b = moment(math.floor(start)), moment(math.floor(end))
    if a > b:
        raise Wrong(NUM)
    months = (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day)
    found = {"y": months // 12, "m": months, "d": (b - a).days, "ym": months % 12}.get(unit.lower())
    if found is None:
        raise Unknown("DATEDIF")
    return float(found)


plain("DATE", day_of)
plain("YEAR", lambda v: float(moment(v).year))
plain("MONTH", lambda v: float(moment(v).month))
plain("DAY", lambda v: float(moment(v).day))
plain("HOUR", lambda v: float(moment(v + 1e-9).hour))
plain("MINUTE", lambda v: float(moment(v + 1e-9).minute))
plain("WEEKDAY", weekday)
plain("EDATE", months_on)
plain("EOMONTH", lambda v, m: months_on(v, m, True))
plain("DAYS", lambda end, start: math.floor(end) - math.floor(start) + 0.0)
plain("TIME", lambda h, m, s: (h * 3600 + m * 60 + s) / 86_400 % 1)
plain("TODAY", lambda: serial(date.today()))
plain("NOW", lambda: serial(datetime.now()))


@function("DATEDIF")
def datedif(calc: Calculator, args: list[Node]) -> Result:
    start, end = (number(calc.one(node)) for node in args[:2])
    return between(start, end, text_of(calc.one(args[2])))


@function("NETWORKDAYS")
def networkdays(calc: Calculator, args: list[Node]) -> Result:
    start, end = (math.floor(number(calc.one(node))) for node in args[:2])
    off = {math.floor(v) for v in calc.numbers(args[2:3])}
    if abs(end - start) > 40_000:
        raise Unknown("NETWORKDAYS")
    days = range(min(start, end), max(start, end) + 1)
    found = sum(moment(day).weekday() < 5 and day not in off for day in days)
    return float(found if end >= start else -found)


# Money


def payment(
    rate: float, periods: float, present: float, future: float = 0, due: float = 0
) -> float:
    if not periods:
        return fail(NUM)
    if not rate:
        return -(present + future) / periods
    grown = power(1 + rate, periods)
    return -(present * grown + future) * rate / ((grown - 1) * (1 + rate * due))


def future_value(
    rate: float, periods: float, pay: float, present: float = 0, due: float = 0
) -> float:
    if not rate:
        return -(present + pay * periods)
    grown = power(1 + rate, periods)
    return -(present * grown + pay * (1 + rate * due) * (grown - 1) / rate)


def present_value(
    rate: float, periods: float, pay: float, future: float = 0, due: float = 0
) -> float:
    if not rate:
        return -(future + pay * periods)
    grown = power(1 + rate, periods)
    return -(future + pay * (1 + rate * due) * (grown - 1) / rate) / grown


plain("PMT", payment)
plain("FV", future_value)
plain("PV", present_value)


@function("NPV")
def npv(calc: Calculator, args: list[Node]) -> Result:
    rate = number(calc.one(args[0]))
    return math.fsum(v / (1 + rate) ** (n + 1) for n, v in enumerate(calc.numbers(args[1:])))


# A whole workbook ---------------------------------------------------------------------


MOVING = re.compile(r"\b(?:TODAY|NOW)\(", re.I)  # Another result every day.


def alike(a: Value, b: Value) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return type(a) is type(b) and a == b


def recalculated(
    before: Book,
    after: Book,
    changed: set[Key],
    touched: set[Key],
    origin: Callable[[Key], Key | None],
    came: set[Key] | frozenset[Key] = frozenset(),
) -> tuple[dict[Key, Value], set[Key]]:
    """The new results of the formulas that rest on the changed cells (or were `touched`: a
    range they name got longer or shorter), and which of those formulas Aether can't work
    out. A formula that was there before (`origin`: where) is tried on the old values first:
    only where that gives the saved result is it trusted with the new ones. Those that `came` to
    another place with the row they read keep their result where Aether can't work them out."""
    results: dict[Key, Value] = {}
    lost: set[Key] = set()
    affected: dict[Key, bool] = {}
    formulas = {key for key, cell in after.cells.items() if cell.formula}
    lines: dict[int, list[Key]] = {}
    for key in sorted(formulas | changed):
        lines.setdefault(key[0], []).append(key)
    stop = monotonic() + SECONDS

    def was(key: Key) -> Value:
        found = before.cells.get(key)
        return found.value if found else None

    def look(key: Key) -> Value:
        if key in lost:
            raise Unknown("rests on something unknown")
        if key in results:
            return results[key]
        found = after.cells.get(key)
        return found.value if found else None

    old, new = Calculator(before, was), Calculator(after, look)

    def needs(key: Key) -> list[Key]:
        """The formulas and changed cells among those a formula names."""
        new.here = key
        found: list[Key] = []
        try:
            named = list(references(parsed(after.cells[key].formula)))
        except Unknown:
            return found
        for node in named:
            try:
                sheet, top, left, bottom, right = new.box(node)
            except Unknown:  # A name it can't follow: when it matters, working out fails.
                continue
            if top == bottom and left == right:
                one = (sheet, top, left)
                if one in formulas or one in changed:
                    found.append(one)
                continue
            found.extend(
                k for k in lines.get(sheet, []) if top <= k[1] <= bottom and left <= k[2] <= right
            )
        return found

    def saved(key: Key) -> Cell | None:
        """The cell as it was before the changes."""
        place = origin(key)
        return before.cells.get(place) if place else None

    def settle(key: Key, on: list[Key]) -> None:
        cell = after.cells[key]
        fresh = key in changed
        hit = fresh or key in touched or cell.value is None
        affected[key] = hit = hit or any(affected.get(k, k in changed) for k in on)
        if not hit:
            return
        try:
            if cell.given_up:
                raise Unknown("left for Excel")
            earlier, place = None if fresh else saved(key), origin(key)
            if earlier and place and earlier.value is not None and not MOVING.search(cell.formula):
                rests = [one for k in on if (one := saved(k)) is not None and one.formula]
                if all(one.value is not None for one in rests) and not alike(
                    old.work_out(place, earlier.formula), earlier.value
                ):
                    raise Unknown("Excel had another result")
            results[key] = new.work_out(key, cell.formula)
        except Unknown:
            if key not in came:
                lost.add(key)

    for start in sorted(formulas):
        stack: list[tuple[Key, list[Key] | None]] = [(start, None)]
        path: set[Key] = set()  # The formulas waiting for this one.
        while stack:
            if monotonic() > stop:
                return results, lost
            key, on = stack.pop()
            if key in affected:
                continue
            if on is None:
                on = needs(key)
                waiting = [k for k in on if k in formulas and k not in affected]
                if waiting and any(k == key or k in path for k in waiting):  # It rests on itself.
                    affected[key] = True
                    lost.add(key)
                    continue
                if waiting:
                    path.add(key)
                    stack.append((key, on))
                    stack.extend((k, None) for k in waiting)
                    continue
            path.discard(key)
            settle(key, on)
    return results, lost


__all__ = ["Book", "Cell", "Fault", "Key", "Table", "Value", "recalculated"]

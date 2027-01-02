"""Making the tables of a sheet look right by themselves: a heading that stands out, fine lines
between the rows, numbers that read alike, a total that's seen as one, and columns as wide as
what's in them. What's marked by hand, with a color of its own, stays."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from ..office.fitting import wide
from .calc import Value
from .number_format import is_date_format
from .sheet_cells import q
from .sheet_dress import HAIR, PRESETS, Wardrobe, dress
from .sheet_grid import Box, Cells, widen
from .sheet_looks import DIGITS, Look, digit_width, number
from .sheet_ways import freeze, merged, overlap

if TYPE_CHECKING:
    from .sheet import Workbook

TOTAL = re.compile(r"\s*(grand |sub)?\s*(total|sum|average|balance|net)s?\b", re.I)
SUMS = re.compile(r"\b(SUM|SUBTOTAL|AVERAGE|COUNTA?|MAX|MIN)\(", re.I)
MONEY = re.compile(
    r"[$€£¥]|\b(usd|eur|amount|price|cost|rent|budget|actual|spent|spend|income|expenses?|revenue"
    r"|sales|salary|wages|pay|paid|fees?|balance|payments?|due|profit|loss|tax|total)\b", re.I
)  # fmt: skip
NAMED = re.compile(
    r"\b(year|id|no\.?|nr\.?|number|code|zip|phone|account|invoice|order|ref|sku|week|month|day"
    r"|quarter)\b|^#$", re.I
)  # fmt: skip
SHARE = re.compile(r"%|\b(percent|percentage|share|rate|margin|growth|change|ratio)\b", re.I)
MOST = 50_000  # Cells that are looked at one by one,
DEEP = 20_000  # and the rows in which tables begin.
NARROW, BROAD = 8.43, 46.0  # Characters.


def regions(cells: Cells) -> list[Box]:
    """The areas of a sheet that hang together, with empty cells around each."""
    full = {
        (r, c) for r in cells.order if r < DEEP for c, cell in cells.line(r).items() if len(cell)
    }
    found: list[Box] = []
    if len(full) > MOST:
        rows, cols = [r for r, _ in full], [c for _, c in full]
        return [deeper(cells, (min(rows), min(cols), max(rows), max(cols)))]
    while full:
        start = min(full)
        full.discard(start)
        ahead, area = [start], [start]
        while ahead:
            r, c = ahead.pop()
            for spot in ((r + i, c + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if spot in full:
                    full.discard(spot)
                    ahead.append(spot)
                    area.append(spot)
        rows, cols = [r for r, _ in area], [c for _, c in area]
        found.append(deeper(cells, (min(rows), min(cols), max(rows), max(cols))))
    return sorted(found)


def deeper(cells: Cells, box: Box) -> Box:
    """A long list, to its end."""
    top, left, bottom, right = box
    if bottom < DEEP - 1:
        return box
    for r in cells.order[bisect_right(cells.order, bottom) :]:
        line = cells.line(r)
        if r > bottom + 1 or not any(len(cell) for c, cell in line.items() if left <= c <= right):
            break
        bottom = r
    return top, left, bottom, right


@dataclass
class Found:
    """A table in an area: its titles, its heading, its rows and what they come to."""

    left: int
    right: int
    titles: list[tuple[int, int]] = field(default_factory=list)
    head: int = -1
    first: int = 0
    last: int = 0
    totals: list[int] = field(default_factory=list)


class Reading:
    """What the cells of a sheet hold, for finding out what they are."""

    def __init__(self, book: Workbook, index: int) -> None:
        self.book, self.cells = book, Cells(book.sheet_root(index))

    def value(self, r: int, c: int) -> Value:
        cell = self.cells.at(r, c)
        return None if cell is None else self.book.calculable(cell, {}).value

    def full(self, r: int, left: int, right: int) -> list[int]:
        """The columns of a row that say something."""
        line = self.cells.line(r)
        return [
            c for c in range(left, right + 1) if c in line and self.value(r, c) not in (None, "")
        ]

    def words(self, r: int, c: int) -> str:
        cell = self.cells.at(r, c)
        return "" if cell is None else " ".join(self.book.seen(cell).split())

    def formula(self, r: int, c: int) -> str:
        cell = self.cells.at(r, c)
        node = cell.find(q("f")) if cell is not None else None
        return node.text or "" if node is not None else ""

    def table(self, box: Box) -> Found | None:
        """The table in an area, when there's one."""
        top, left, bottom, right = box
        found = Found(left, right)
        r, full = top, []
        while r <= bottom and len(full := self.full(r, left, right)) <= 1:
            found.titles += [(r, c) for c in full]
            r += 1
        if r >= bottom or right == left:
            return None
        heads = [self.value(r, c) for c in self.full(r, left, right)]
        words = sum(isinstance(v, str) for v in heads)
        if words * 2 > len(heads):
            found.head, r = r, r + 1
        found.first, found.last = r, bottom
        while found.last > found.first and self.sums(found, found.last):
            found.totals.insert(0, found.last)
            found.last -= 1
        return found if found.head >= 0 or found.totals else None

    def sums(self, found: Found, r: int) -> bool:
        """Whether a row at the end is what the ones above it come to."""
        full = self.full(r, found.left, found.right)
        if not full:
            return True  # An empty one between the rows and their total.
        if TOTAL.match(self.words(r, full[0])):
            return True
        counted = [c for c in full if isinstance(self.value(r, c), float)]
        return bool(counted) and all(SUMS.search(self.formula(r, c)) for c in counted)

    def kind(self, found: Found, c: int) -> str:
        """Whether a column has numbers, dates or words."""
        rows = range(found.first, min(found.last, found.first + 200) + 1)
        values = [(r, v) for r in rows if (v := self.value(r, c)) not in (None, "")]
        floats = [r for r, v in values if isinstance(v, float) and not isinstance(v, bool)]
        if not floats or len(floats) * 2 < len(values):
            return "words"
        cell = self.cells.at(floats[0], c)
        dated = cell is not None and is_date_format(self.book.format_of(cell))
        return "date" if dated else "number"

    def same(self, found: Found, r: int, c: int) -> str:
        """The number format of the rows above, for a total that has none."""
        here, above = self.cells.at(r, c), self.cells.at(found.first, c)
        if here is None or above is None or self.book.format_of(here) != "General":
            return ""
        code = self.book.format_of(above)
        return code if isinstance(self.value(r, c), float) and not is_date_format(code) else ""

    def currency(self) -> str:
        """How the workbook writes money, when it does somewhere."""
        for code in self.book.looks.formats:
            if re.search(r"[$€£¥]", code):
                return code
        return ""

    def code(self, found: Found, c: int, currency: str) -> str | None:
        """A number format for a column whose numbers have none."""
        rows = range(found.first, min(found.last, found.first + 2000) + 1)
        values, plain = [], True
        for r in rows:
            value = self.value(r, c)
            if isinstance(value, float) and not isinstance(value, bool):
                values.append(value)
                cell = self.cells.at(r, c)
                plain = plain and cell is not None and self.book.format_of(cell) == "General"
        filled = sum(self.value(r, c) not in (None, "") for r in rows)
        if not values or not plain or len(values) * 10 < filled * 6:
            return None
        head = self.words(found.head, c) if found.head >= 0 else ""
        whole = all(v.is_integer() for v in values)
        if SHARE.search(head) and max(map(abs, values)) <= 1.5 and not whole:
            return "0.0%"
        if NAMED.search(head) or (whole and all(1900 <= v <= 2100 for v in values)):
            return None
        if MONEY.search(head) and currency:
            return currency
        sign = re.search(r"[$€£¥]", head)
        lead = f'"{sign[0]}"' if sign else ""
        if not whole and max(map(abs, values)) < 1:
            return None
        return f"{lead}#,##0" if whole else f"{lead}#,##0.00"


def tidy(book: Workbook, wardrobe: Wardrobe, index: int, box: Box | None) -> list[Box]:
    """Tidies the tables of a sheet, or those in an area. Gives where they are."""
    root = book.sheet_root(index)
    reading = Reading(book, index)
    done: list[Box] = []
    areas = [one for one in regions(reading.cells) if box is None or overlap(one, box)]
    currency, lone = reading.currency(), []
    plain = book.looks.plain
    letters_ = {"font": plain.get("font", "Calibri"), "size": plain.get("size", 11)}
    tables = []
    for area in areas:
        found = reading.table(area)
        if found is None:
            if area[0] == area[2] and area[1] == area[3]:
                lone.append(area[:2])  # Words by themselves: a title, when a table follows.
            continue
        above = [one for one in lone if one[0] < area[0] <= one[0] + 4]
        if not found.titles and above and isinstance(reading.value(*above[0]), str):
            found.titles = above
        tables.append(found)
        cells, left, right = reading.cells, found.left, found.right
        for n, (r, c) in enumerate(found.titles):
            dress(wardrobe, cells, (r, c, r, c), PRESETS["note" if n else "title"], None)
            if n == 0:
                high(cells, r, 26)
        kinds = {c: reading.kind(found, c) for c in range(left, right + 1)}
        for c in range(left, right + 1):
            code = reading.code(found, c, currency)
            look: Look = {**letters_, **({"code": code} if code else {})}
            head: Look = {**letters_, **PRESETS["heading"], "align": "", "indent": 0}
            if kinds[c] in ("number", "date"):
                head["align"] = "right"
                if c == left:  # What each row is stands at the left, also when it's a date.
                    look["align"] = head["align"] = "left"
            elif kinds.get(c - 1) in ("number", "date") and c - 1 > left:
                look["indent"] = head["indent"] = 1  # Words don't touch the number before them.
            if found.first <= found.last:
                dress(wardrobe, cells, (found.first, c, found.last, c), look, ("rows", HAIR))
            for r in found.totals:
                own = {**look, **PRESETS["total"]}
                if "code" not in own and (code := reading.same(found, r, c)):
                    own["code"] = code
                dress(wardrobe, cells, (r, c, r, c), own, None)
            if found.head >= 0:
                dress(wardrobe, cells, (found.head, c, found.head, c), head, None)
        if found.head >= 0:
            high(cells, found.head, 21)
        last = max([found.last, *found.totals])
        done.append((found.titles[0][0] if found.titles else max(found.head, 0), left, last, right))
    columns = {c for one in tables for c in range(one.left, one.right + 1)}
    if columns:
        fit(book, index, columns)
    if len(tables) == 1 and tables[0].head >= 0 and tables[0].last - tables[0].first > 14:
        if tables[0].head < 12:
            freeze(root, tables[0].head + 1, 0)
    return done


def high(cells: Cells, r: int, points: float) -> None:
    """A row's height, unless it was given a greater one."""
    row = cells.row(r)
    if number(row.get("ht")) < points:
        row.set("ht", f"{points:g}")
        row.set("customHeight", "1")


def fit(
    book: Workbook,
    index: int,
    columns: Iterable[int],
    least: float = NARROW,
    grow: bool = False,
) -> None:
    """Makes columns as wide as what's in them, or only those wider that are too narrow. Titles,
    which run over the cells beside them, don't count, and words that break go on breaking."""
    root = book.sheet_root(index)
    cells, looks = Cells(root), book.looks
    hidden = {
        n
        for col in root.findall(f"{q('cols')}/{q('col')}")
        if col.get("hidden") in ("1", "true")
        for n in range(int(number(col.get("min"), 1)) - 1, min(int(number(col.get("max"), 1)), 500))
    }
    wanted = set(columns) - hidden
    spans = merged(root)
    buttons = filtered_rows(root)
    digit = digit_width(looks.plain)
    longest: dict[int, float] = dict.fromkeys(wanted, 0.0)
    own = styles_of(book)
    for r in [*cells.order[:5000], *cells.order[5000:][-20:]]:  # A total is at the end.
        line = {c: cell for c, cell in cells.line(r).items() if len(cell)}
        if len(line) == 1 and len(wanted) > 1:
            continue
        for c in wanted & set(line):
            if any(overlap((r, c, r, c), span) for span in spans):
                continue
            look = own(line[c])
            text = book.seen(line[c])
            parts = text.split("\n")
            if look.get("wrap"):  # As wide as its longest word, and a good deal more.
                parts = [" ".join(text.split())[:22], *text.split()]
            size = float(look.get("size", looks.plain.get("size", 11))) * 4 / 3
            font = str(look.get("font", looks.plain.get("font", ""))).lower()
            share = DIGITS.get(font, 0.53) / DIGITS["calibri"]
            long = max((wide(one[:200], bool(look.get("b"))) for one in parts), default=0)
            room = long * size * share + 13 + (18 if r in buttons else 0)
            longest[c] = max(longest[c], room + 9 * float(look.get("indent", 0)))
    now = {
        n: number(col.get("width"))
        for col in root.findall(f"{q('cols')}/{q('col')}")
        for n in range(int(number(col.get("min"), 1)) - 1, min(int(number(col.get("max"), 1)), 500))
    }
    wide_ = {c: min(BROAD, max(least, one / digit)) for c, one in longest.items() if one}
    widen(root, {c: one for c, one in wide_.items() if not grow or one > now.get(c, 0)})


def filtered_rows(root: ET.Element) -> set[int]:
    """The rows with filter buttons in them."""
    from .sheet_tables import corners

    node = root.find(q("autoFilter"))
    where = corners(node.get("ref") or "") if node is not None else None
    return {where[0]} if where else set()


def styles_of(book: Workbook) -> Any:
    """What a cell's letters look like, also in a style that was only just made."""
    from .sheet_looks import font_of

    root = book.styled()
    xfs, fonts = root.find(q("cellXfs")), root.find(q("fonts"))
    known: dict[str, Look] = {}

    def look(cell: ET.Element) -> Look:
        style = cell.get("s") or "0"
        if style not in known:
            xf = xfs[int(style)] if xfs is not None and int(style) < len(xfs) else None
            at = int(number(xf.get("fontId"))) if xf is not None else 0
            letters = fonts[at] if fonts is not None and at < len(fonts) else None
            found = font_of(letters) if letters is not None else {}
            side = xf.find(q("alignment")) if xf is not None else None
            if side is not None:
                found["wrap"] = side.get("wrapText") in ("1", "true")
                found["indent"] = number(side.get("indent"))
            known[style] = found
        return known[style]

    return look

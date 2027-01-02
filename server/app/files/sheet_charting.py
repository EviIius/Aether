"""Charts on a sheet: which of some cells one is about, where it finds room, and putting it there.
What's in the file of it is chart_writing.py's business."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

from ..errors import AppError
from .calc import Value
from .chart_writing import KIND, C, Chart, Series, size_for, xml
from .drawing import A, number
from .number_format import is_date_format, is_percent
from .ooxml import reached, related, relationships, serialize, sweep, unrelated
from .ooxml import typed as typed_part
from .sheet_cells import q
from .sheet_drawings import PX, XDR, Kept, Sizes, areas, cached, corner
from .sheet_grid import Box, Cells, fixed, part_of, quoted, used
from .sheet_tables import KINDS as RELATED
from .sheet_tables import corners
from .slide_charts import KINDS as READ
from .slide_charts import said

if TYPE_CHECKING:
    from .sheet import Workbook

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DRAWN = "application/vnd.openxmlformats-officedocument.drawing+xml"
NOTHING = f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}"/>'.encode()
TOTAL = re.compile(r"\s*(grand |sub)?\s*totals?\b|\s*sum\b", re.I)
# Numbers that say which one it is, not how much.
COUNTED = re.compile(r"\b(year|month|week|day|quarter|date|period|no\.?|nr\.?|id)\b|^#$", re.I)
GAP, WIDE = 12, 900  # Pixels beside the cells, and how far right a chart still is in view.
SCREEN = 1200  # Two charts beside each other are, too.


def x(tag: str) -> str:
    return f"{{{XDR}}}{tag}"


@dataclass
class Hung:
    """A chart that's on a sheet."""

    title: str
    kind: str
    refs: list[str]  # What it draws: "Budget!$B$2:$B$13".
    row: int  # The cell it hangs from.
    col: int
    ident: str  # What its drawing calls it,
    part: str  # and its part of the file.
    anchor: ET.Element

    @property
    def box(self) -> Box:
        """The cells it lies over."""
        end = self.anchor.find(x("to"))
        if end is None:
            return self.row, self.col, self.row + 15, self.col + 7
        c, _, r, _ = corner(end)
        return self.row, self.col, r, c


# What it's about


class Lines:
    """Some cells as lines of a chart: each is a column of them, or a row when it's the other way
    round."""

    def __init__(self, book: Workbook, index: int, boxes: list[Box], by_rows: bool) -> None:
        self.book, self.index, self.by_rows = book, index, by_rows
        self.cells = Cells(book.sheet_root(index))
        spans = [(b[1], b[0], b[3], b[2]) if by_rows else b for b in boxes]
        self.top, self.bottom = spans[0][0], spans[0][2]
        self.across = [n for _, left, _, right in spans for n in range(left, right + 1)]

    def spot(self, along: int, line: int) -> tuple[int, int]:
        return (line, along) if self.by_rows else (along, line)

    def value(self, along: int, line: int) -> Value:
        cell = self.cells.at(*self.spot(along, line))
        return None if cell is None else self.book.calculable(cell, {}).value

    def code(self, along: int, line: int) -> str:
        cell = self.cells.at(*self.spot(along, line))
        return "General" if cell is None else self.book.format_of(cell)

    def ref(self, first: int, last: int, line: int) -> str:
        (r1, c1), (r2, c2) = self.spot(first, line), self.spot(last, line)
        return f"{quoted(self.book.sheets[self.index][0])}!{fixed((r1, c1, r2, c2))}"


def numeric(value: Value) -> bool:
    return isinstance(value, float) and not isinstance(value, bool)


def about(
    book: Workbook,
    index: int,
    boxes: list[Box],
    kind: str,
    by_rows: bool | None = None,
    lines_for: tuple[str, ...] = (),
) -> Chart:
    """Reads the cells a chart is to be about: a heading, what stands under the columns, and the
    rows of numbers. Totals at the end are left out, and columns without numbers."""
    first = boxes[0]
    rows, cols = first[2] - first[0] + 1, sum(b[3] - b[1] + 1 for b in boxes)
    if by_rows is None:  # As Excel takes it: what there are more of goes along.
        by_rows = cols > rows and len(boxes) == 1
    same = (1, 3) if by_rows else (0, 2)
    if any(b[n] != first[n] for b in boxes for n in same):
        raise AppError("bad_input", "The cells of a chart have to begin and end beside each "
                       "other.", 422)  # fmt: skip
    told = Lines(book, index, boxes, by_rows)
    top, bottom = told.top, told.bottom
    top = next((n for n in range(top, bottom + 1) if filled(told, n)), top)
    heads = headed(told, top, bottom)
    start = top + 1 if heads else top
    named = {line: told.value(top, line) for line in told.across} if heads else {}
    labels = labeling(told, start, bottom, named, kind)
    while bottom > start and (ends(told, bottom, labels) or not filled(told, bottom)):
        bottom -= 1
    series = []
    wanted = {one.strip().casefold() for one in lines_for}
    for line in told.across:
        values = [told.value(n, line) for n in range(start, bottom + 1)]
        there = [v for v in values if v not in (None, "")]
        if line == labels or sum(map(numeric, there)) * 2 <= len(there) or not there:
            continue
        name = book_words(book, told, top, line) if heads else ""
        if heads and TOTAL.match(name) and len(told.across) > 3 and name.casefold() not in wanted:
            continue
        code = next(
            (told.code(start + n, line) for n, v in enumerate(values) if numeric(v)), "General"
        )
        series.append(
            Series(
                name,
                told.ref(start, bottom, line),
                [float(v) if isinstance(v, float) and numeric(v) else None for v in values],
                code,
                told.ref(top, top, line) if heads else "",
                name.casefold() in wanted,
            )
        )
    if not series:
        raise AppError("bad_input", "There are no numbers in these cells to draw.", 422)
    chart = Chart(kind, series)
    if labels is not None:
        chart.labels_at = told.ref(start, bottom, labels)
        chart.labels = [under(told.value(n, labels)) for n in range(start, bottom + 1)]
        chart.labels_code = told.code(start, labels)
    if kind in ("column", "line") and not wanted:  # Shares beside amounts need their own scale.
        shares = [is_percent(one.code) for one in series]
        if any(shares) and not all(shares):
            chart.series = [
                replace(one, line=share) for one, share in zip(series, shares, strict=True)
            ]
    return chart


def under(value: Value) -> str | float | None:
    if value is None or value == "":
        return None
    return value if isinstance(value, float) and numeric(value) else str(value)


def book_words(book: Workbook, told: Lines, along: int, line: int) -> str:
    cell = told.cells.at(*told.spot(along, line))
    return "" if cell is None else " ".join(book.seen(cell).split())


def filled(told: Lines, along: int) -> bool:
    return any(told.value(along, line) not in (None, "") for line in told.across)


def headed(told: Lines, top: int, bottom: int) -> bool:
    """Whether the first row says what the columns are."""
    first = [told.value(top, line) for line in told.across]
    rest = first[1:] or first
    if any(isinstance(v, str) and v.strip() for v in rest):
        return True
    # Years or dates over the columns, with nothing or a word at the corner.
    corner_ = first[0]
    plain = corner_ is None or isinstance(corner_, str)
    counted = [v for v in rest if isinstance(v, float)]
    if bottom == top or not plain or len(counted) < len(rest):
        return False
    dates = is_date_format(told.code(top, told.across[-1]))
    return dates or all(v.is_integer() and 1900 <= v <= 2100 for v in counted)


def labeling(
    told: Lines, start: int, bottom: int, named: dict[int, Value], kind: str
) -> int | None:
    """The column that says what each row is: the first with words or dates, or with years."""
    for line in told.across:
        values = [told.value(n, line) for n in range(start, bottom + 1)]
        there = [v for v in values if v not in (None, "")]
        if not there:
            continue
        words = sum(isinstance(v, str) for v in there)
        if words * 2 > len(there) and kind != "scatter":
            return line
        if words:
            continue
        if kind == "scatter":
            return line
        says = named.get(line)
        if is_date_format(told.code(start, line)):
            return line
        if line == told.across[0] and isinstance(says, str) and COUNTED.search(says):
            return line
        if line == told.across[0] and said_years(there) and len(told.across) > 1:
            return line
    return None


def said_years(values: Sequence[Value]) -> bool:
    found = [v for v in values if isinstance(v, float)]
    return len(found) > 1 and all(v.is_integer() and 1900 <= v <= 2100 for v in found)


def ends(told: Lines, along: int, labels: int | None) -> bool:
    """Whether a row at the end is the total of those before it."""
    lines = [labels] if labels is not None else told.across[:1]
    return any(isinstance(v := told.value(along, n), str) and bool(TOTAL.match(v)) for n in lines)


# Where it goes


def sizes_of(book: Workbook, index: int) -> Sizes:
    from .sheet_model import View

    root = book.sheet_root(index)
    sizes, _ = View(book, True).columns(root)
    for row in root.iterfind(f"{q('sheetData')}/{q('row')}"):
        at = int(row.get("r") or 1) - 1
        if row.get("hidden") in ("1", "true"):
            sizes.heights[at] = 0
        elif row.get("ht"):
            sizes.heights[at] = round(number(row.get("ht"), 15) * 4 / 3)
    return sizes


def spread(sizes: Sizes, row: int, col: int, wide: float, high: float) -> tuple[int, int, int, int]:
    """Where a thing of so many pixels ends that begins at a cell: column, pixels into it, row,
    pixels into that."""
    c, r, left, down = col, row, wide, high
    while left > sizes.across(c) and c < col + 400:
        left -= sizes.across(c)
        c += 1
    while down > sizes.down(r) and r < row + 4000:
        down -= sizes.down(r)
        r += 1
    return c, int(left), r, int(down)


def taken(book: Workbook, index: int) -> list[Box]:
    """Where there's something on a sheet: cells with words or numbers, row by row, and things
    drawn on it."""
    found: list[Box] = []
    cells = Cells(book.sheet_root(index))
    for r in cells.order:
        columns = [c for c, cell in cells.line(r).items() if len(cell)]
        if columns:
            found.append((r, min(columns), r, max(columns)))
    for anchor in anchors(book, index):
        start, end = anchor.find(x("from")), anchor.find(x("to"))
        if start is not None and end is not None:
            (c1, _, r1, _), (c2, _, r2, _) = corner(start), corner(end)
            found.append((r1, c1, r2, c2))
    return found


def room(book: Workbook, index: int, near: Box, wide: int, high: int) -> tuple[int, int]:
    """The cell to hang a new thing from: beside the cells it's about, or below them when those
    reach far to the right. Where there's something drawn already, beside that as far as a window
    shows it, and else further down."""
    sizes, full = sizes_of(book, index), taken(book, index)

    def hits(row: int, col: int) -> list[Box]:
        c2, _, r2, _ = spread(sizes, row, col, wide, high)
        return [b for b in full if b[0] <= r2 and b[2] >= row and b[1] <= c2 and b[3] >= col]

    area = used(book.sheet_root(index)) or near
    right = sum(sizes.across(c) for c in range(near[3] + 1))
    beside = near[0], near[3] + 2
    below = near[2] + 2, near[1]
    tries = [beside, below] if right < WIDE else [below, beside]
    tries += [(near[0], area[3] + 2), (area[2] + 2, near[1])]
    for row, col in tries:
        for _ in range(40):
            hit = hits(row, col)
            if not hit:
                return row, col
            if all(b[0] == b[2] for b in hit):  # Cells: here it doesn't fit at all.
                break
            next_ = max(b[3] for b in hit) + 1
            edge = sum(sizes.across(c) for c in range(next_)) + wide
            if edge <= SCREEN and not hits(row, next_):
                return row, next_
            row = max(b[2] for b in hit if b[0] != b[2]) + 2  # Below what's drawn there.
    return area[2] + 2, near[1]


# Putting it there


def drawing_of(book: Workbook, index: int, make: bool = False) -> str:
    """The part with what's drawn on a sheet."""
    part, root = book.sheets[index][1], book.sheet_root(index)
    for kind, target, outside in relationships(book.package, part).values():
        if kind == RELATED + "drawing" and not outside and book.package.has(target):
            return target
    if not make:
        return ""
    n = 1
    while book.package.has(f"xl/drawings/drawing{n}.xml"):
        n += 1
    name = f"xl/drawings/drawing{n}.xml"
    book.package.put(name, NOTHING)
    typed_part(book.package, name, DRAWN)
    ident = related(book.package, part, f"../drawings/drawing{n}.xml", RELATED + "drawing")
    part_of(root, "drawing").set(f"{{{R}}}id", ident)
    book.dirty.add(index)
    return name


def anchors(book: Workbook, index: int) -> list[ET.Element]:
    part = drawing_of(book, index)
    return list(ET.fromstring(book.package.read(part))) if part else []


def hang(
    book: Workbook,
    index: int,
    chart: Chart,
    row: int,
    col: int,
    size: tuple[int, int] | None = None,
    instead: Hung | None = None,
) -> str:
    """Puts a chart on a sheet, hanging from a cell, or in the place of another one. Gives its
    part's name."""
    package = book.package
    part = drawing_of(book, index, make=True)
    n = 1
    while package.has(f"xl/charts/chart{n}.xml"):
        n += 1
    name = f"xl/charts/chart{n}.xml"
    themed = any(kind == RELATED + "theme" for kind, _, _ in book.rels.values())
    package.put(name, xml(chart, "" if themed else str(book.looks.plain.get("font", "Calibri"))))
    typed_part(package, name, KIND)
    ident = related(package, part, f"../charts/chart{n}.xml", RELATED + "chart")
    raw = package.read(part)
    root = ET.fromstring(raw)
    numbers = [int(number(one.get("id"))) for one in root.iter(x("cNvPr"))]
    number_ = max([1, *numbers]) + 1
    wide, high = size or size_for(chart)
    c2, x2, r2, y2 = spread(sizes_of(book, index), row, col, wide, high)

    def place(tag: str, c: int, dx: int, r: int, dy: int) -> str:
        return (
            f"<xdr:{tag}><xdr:col>{c}</xdr:col><xdr:colOff>{round(dx * PX)}</xdr:colOff>"
            f"<xdr:row>{r}</xdr:row><xdr:rowOff>{round(dy * PX)}</xdr:rowOff></xdr:{tag}>"
        )

    where = place("from", col, 0, row, 0) + place("to", c2, x2, r2, y2)
    says = quoteattr(f"{chart.kind.capitalize()} chart" + (f": {chart.title}" * bool(chart.title)))
    made = ET.fromstring(
        f'<xdr:twoCellAnchor xmlns:xdr="{XDR}" xmlns:a="{A}" xmlns:r="{R}" editAs="oneCell">'
        f'{where}<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr>'
        f'<xdr:cNvPr id="{number_}" name="Chart {number_ - 1}" descr={says}/>'
        '<xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr><xdr:xfrm><a:off x="0" y="0"/>'
        f'<a:ext cx="0" cy="0"/></xdr:xfrm><a:graphic><a:graphicData uri="{C}">'
        f'<c:chart xmlns:c="{C}" r:id="{ident}"/></a:graphicData></a:graphic>'
        "</xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>"
    )
    if instead is not None:  # As large as the one before, and where that is.
        for tag in ("from", "to"):
            old, new = instead.anchor.find(x(tag)), made.find(x(tag))
            if old is not None and new is not None:
                new[:] = list(old)
    root.append(made)
    package.put(part, serialize(raw, root))
    return name


def hung(book: Workbook, index: int) -> list[Hung]:
    """The charts on a sheet, from the top left on."""
    part, found = drawing_of(book, index), []
    links = relationships(book.package, part) if part else {}
    for anchor in anchors(book, index):
        node = next(anchor.iter(f"{{{C}}}chart"), None)
        ident = node.get(f"{{{R}}}id") or "" if node is not None else ""
        _, target, outside = links.get(ident, ("", "", True))
        start = anchor.find(x("from"))
        if outside or start is None or not book.package.has(target):
            continue
        root = book.package.xml(target)
        kinds = [one.tag.rsplit("}")[-1] for one in root.iter() if one.tag.endswith("Chart")]
        kind = next((READ[one] for one in kinds if one in READ), "")
        way = next(root.iter(f"{{{C}}}barDir"), None)
        if kind == "bar" and (way is None or way.get("val") != "bar"):
            kind = "column"
        heading = root.find(f"{{{C}}}chart/{{{C}}}title")
        names = [f for one in root.iter(f"{{{C}}}tx") for f in one.iter(f"{{{C}}}v")]
        title = said(heading) or (names[0].text or "" if len(names) == 1 else "")
        refs = [
            f.text or ""
            for tag in ("val", "yVal")
            for one in root.iter(f"{{{C}}}{tag}")
            for f in one.iter(f"{{{C}}}f")
        ]
        c, _, r, _ = corner(start)
        found.append(Hung(" ".join(title.split()), kind, refs, r, c, ident, target, anchor))
    return sorted(found, key=lambda one: (one.row, one.col))


def drawn(book: Workbook, one: Hung) -> tuple[str, list[Box]] | None:
    """The cells a chart is about, with its headings and its labels: the name of their sheet, and
    where they are. None when it's put together from here and there."""
    spots = set[tuple[str, Box]]()
    for ref in book.package.xml(one.part).iter(f"{{{C}}}f"):
        name, _, area = (ref.text or "").rpartition("!")
        box = corners(area.replace("$", ""))
        if box is None:
            return None
        spots.add((name.strip("'").replace("''", "'"), box))
    names = {name for name, _ in spots}
    if len(names) != 1:
        return None
    boxes = [box for _, box in spots]
    top, left = min(box[0] for box in boxes), min(box[1] for box in boxes)
    bottom, right = max(box[2] for box in boxes), max(box[3] for box in boxes)
    lines = [box for box in boxes if box[:2] != box[2:]]
    down = all(box[1] == box[3] for box in lines)
    if not down and not all(box[0] == box[2] for box in lines):
        return None
    runs: list[list[int]] = []
    for n in sorted({box[1 if down else 0] for box in boxes}):
        if runs and runs[-1][1] == n - 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return names.pop(), [(top, a, bottom, b) if down else (a, left, b, right) for a, b in runs]


def take_down(book: Workbook, index: int, one: Hung) -> None:
    """Takes a chart off a sheet, with its part of the file."""
    package = book.package
    part, before = drawing_of(book, index), reached(package)
    raw = package.read(part)
    root = ET.fromstring(raw)
    for anchor in list(root):
        node = next(anchor.iter(f"{{{C}}}chart"), None)
        if node is not None and node.get(f"{{{R}}}id") == one.ident:
            root.remove(anchor)
    package.put(part, serialize(raw, root))
    unrelated(package, part, {one.ident})
    if not len(root):  # Nothing's drawn there any more.
        sheet = book.sheet_root(index)
        node = sheet.find(q("drawing"))
        if node is not None:
            unrelated(package, book.sheets[index][1], {node.get(f"{{{R}}}id") or ""})
            sheet.remove(node)
            book.dirty.add(index)
    sweep(package, before)


def refreshed(book: Workbook, part: str) -> None:
    """Puts what the cells say now beside a chart: they may have changed since it was drawn."""
    if not book.package.has(part):
        return
    names = {name.casefold(): at for at, (name, _, _) in enumerate(book.sheets)}
    held: dict[int, Cells] = {}

    def numbers(ref: str, hidden: bool) -> list[Kept] | None:
        found: list[Kept] = []
        for name, (top, left, bottom, right) in areas(ref):
            index = names.get(name.casefold(), -1)
            if index < 0:
                return None
            if index not in held:
                held[index] = Cells(book.sheet_root(index))
            for r in range(top, bottom + 1):
                for c in range(left, right + 1):
                    cell = held[index].at(r, c)
                    if cell is None:
                        found.append((None, "", "General"))
                    else:
                        value = book.calculable(cell, {}).value
                        found.append((value, book.seen(cell), book.format_of(cell)))
        return found

    raw = book.package.read(part)
    root = ET.fromstring(raw)
    cached(root, numbers)
    book.package.put(part, serialize(raw, root))

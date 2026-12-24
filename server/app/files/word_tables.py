"""A Word table's look: what its style says of each cell by where it stands (the first row, every
other one, a corner), under what the table, its rows and its cells say themselves."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from .drawing import number
from .word_looks import (
    NOTHING,
    Said,
    Styles,
    Under,
    edges,
    ground,
    letters,
    on,
    over,
    paragraph_look,
    q,
    twips,
    val,
)

SIDES = ("left", "top", "right", "bottom")
INSETS = {"left": 5.4, "top": 0.0, "right": 5.4, "bottom": 0.0}
# The parts of a table a style can say something of, each lying over the ones before.
PARTS = (
    "wholeTable", "band1Vert", "band2Vert", "band1Horz", "band2Horz", "firstRow", "lastRow",
    "firstCol", "lastCol", "nwCell", "neCell", "swCell", "seCell",
)  # fmt: skip
LOOKS = {
    "firstRow": 0x20, "lastRow": 0x40, "firstColumn": 0x80, "lastColumn": 0x100,
    "noHBand": 0x200, "noVBand": 0x400,
}  # fmt: skip


@dataclass
class Part:
    """What's said of one part of a table: of its words, its lines, its ground."""

    paragraph: Said = field(default_factory=dict)
    letters: Said = field(default_factory=dict)
    lines: dict[str, Said] = field(default_factory=dict)
    fill: str | None = None
    insets: dict[str, float] = field(default_factory=dict)
    anchor: str | None = None


@dataclass
class Cell:
    """A cell as it stands in the table's grid."""

    node: ET.Element
    row: int
    column: int
    span: int
    merge: str = ""  # "restart" begins a cell that goes on below, "continue" is one of those.
    down: int = 1
    last: Cell | None = None  # The lowest of those it goes on in.
    lines: dict[str, tuple[int, Said]] = field(default_factory=dict)
    fill: str = ""
    insets: dict[str, float] = field(default_factory=dict)
    anchor: str = ""
    under: Under = NOTHING


def insets(node: ET.Element | None) -> dict[str, float]:
    """The room between a cell's edge and its words."""
    found = {}
    for one in node if node is not None else ():
        side = one.tag.rpartition("}")[2]
        side = {"start": "left", "end": "right"}.get(side, side)
        if side in SIDES and (val(one, "type") or "dxa") == "dxa" and val(one, "w") is not None:
            found[side] = twips(val(one, "w"))
    return found


class Table:
    """One table: its cells in their grid, each with its look."""

    def __init__(self, node: ET.Element, styles: Styles) -> None:
        self.node, self.styles = node, styles
        props = node.find(q("tblPr"))
        self.props: ET.Element = ET.Element(q("tblPr")) if props is None else props
        self.style = val(self.props.find(q("tblStyle"))) or styles.defaults.get("table", "")
        self.rows = [row for row in rows_of(node)]
        self.cells: list[list[Cell]] = []
        self.across = len(node.findall(f"{q('tblGrid')}/{q('gridCol')}"))
        self.parts = self.styled()
        self.lay()
        self.dress()

    def styled(self) -> dict[str, Part]:
        """The table's style and those it's based on, part by part."""
        found: dict[str, Part] = {name: Part() for name in PARTS}
        self.bands = [1, 1]  # How many rows, and columns, a band is.
        for _, style in self.styles.chain(self.style):
            if style.kind != "table":
                continue
            for node in (style.node, *style.node.findall(q("tblStylePr"))):
                kind = node.get(q("type")) if node is not style.node else "wholeTable"
                if kind in found:
                    self.read(node, found[kind or ""])
            props = style.node.find(q("tblPr"))
            for at, name in enumerate(("tblStyleRowBandSize", "tblStyleColBandSize")):
                size = val(props.find(q(name)) if props is not None else None)
                self.bands[at] = max(1, int(number(size, self.bands[at])))
        return found

    def read(self, node: ET.Element, part: Part) -> None:
        theme = self.styles.theme
        part.paragraph = over(part.paragraph, paragraph_look(node.find(q("pPr")), theme))
        part.letters = {**part.letters, **letters(node.find(q("rPr")), theme)}
        table, cell = node.find(q("tblPr")), node.find(q("tcPr"))
        for props, names in ((table, ("tblBorders", "tblCellMar")), (cell, ("tcBorders", "tcMar"))):
            if props is None:
                continue
            part.lines |= edges(props.find(q(names[0])), theme)
            part.insets |= insets(props.find(q(names[1])))
            shade = ground(props.find(q("shd")), theme)
            part.fill = part.fill if shade is None else shade
        anchor = val(cell.find(q("vAlign")) if cell is not None else None)
        part.anchor = anchor or part.anchor

    def shown(self, name: str) -> bool:
        """Whether the table wants a part of its style: its first row, its bands."""
        look = self.props.find(q("tblLook"))
        if look is None:
            return name in ("noHBand", "noVBand")
        said = look.get(q(name))
        if said is not None:
            return said in ("1", "true", "on")
        try:
            return bool(int(val(look) or "0", 16) & LOOKS[name])
        except ValueError:
            return False

    def lay(self) -> None:
        """Puts the cells in the grid: which columns each has, and how many rows."""
        for at, row in enumerate(self.rows):
            props = row.find(q("trPr"))
            before = val(props.find(q("gridBefore")) if props is not None else None)
            column, line = int(number(before)), []
            for node in cells_of(row):
                own = node.find(q("tcPr"))
                span = max(
                    1, int(number(val(own.find(q("gridSpan")) if own is not None else None), 1))
                )  # noqa: E501
                merge = own.find(q("vMerge")) if own is not None else None
                kind = "" if merge is None else val(merge) or "continue"
                line.append(Cell(node, at, column, span, kind))
                column += span
            self.across = max(self.across, column)
            self.cells.append(line)
        above: dict[int, Cell] = {}
        for line in self.cells:
            now: dict[int, Cell] = {}
            for cell in line:
                first = above.get(cell.column)
                if cell.merge == "continue" and first and first.span == cell.span:
                    first.down += 1
                    first.last = cell
                    now[cell.column] = first
                else:
                    # One that goes on from nothing is a cell of its own.
                    cell.merge = "restart" if cell.merge else ""
                    if cell.merge:
                        now[cell.column] = cell
            above = now

    def named(self, cell: Cell) -> list[tuple[str, tuple[int, int, int, int]]]:
        """The parts of the table a cell is in, each with the rows and columns that part has."""
        rows, columns = len(self.cells), self.across
        last = cell.column + cell.span
        first_row, first_column = self.shown("firstRow"), self.shown("firstColumn")
        last_row, last_column = self.shown("lastRow"), self.shown("lastColumn")
        found = [("wholeTable", (0, rows, 0, columns))]
        top, left = cell.row == 0 and first_row, cell.column == 0 and first_column
        end = cell.row == rows - 1 and last_row and not top
        right = last >= columns and last_column and not left
        if not self.shown("noVBand") and not left and not right:
            size, start = self.bands[1], int(first_column)
            band = (cell.column - start) // size
            box = (0, rows, start + band * size, start + (band + 1) * size)
            found.append((f"band{band % 2 + 1}Vert", box))
        if not self.shown("noHBand") and not top and not end:
            size, start = self.bands[0], int(first_row)
            band = (cell.row - start) // size
            box = (start + band * size, min(rows, start + (band + 1) * size), 0, columns)
            found.append((f"band{band % 2 + 1}Horz", box))
        found += [
            (name, box)
            for name, box, here in (
                ("firstRow", (0, 1, 0, columns), top),
                ("lastRow", (rows - 1, rows, 0, columns), end),
                ("firstCol", (0, rows, 0, cell.span), left),
                ("lastCol", (0, rows, cell.column, columns), right),
                ("nwCell", (0, 1, 0, cell.span), top and left),
                ("neCell", (0, 1, cell.column, columns), top and right),
                ("swCell", (rows - 1, rows, 0, cell.span), end and left),
                ("seCell", (rows - 1, rows, cell.column, columns), end and right),
            )
            if here
        ]
        return found

    def dress(self) -> None:
        theme = self.styles.theme
        own_lines = edges(self.props.find(q("tblBorders")), theme)
        own_room = insets(self.props.find(q("tblCellMar")))
        own_fill = ground(self.props.find(q("shd")), theme)
        for row, line in zip(self.rows, self.cells, strict=True):
            apart = row.find(q("tblPrEx"))
            row_lines = edges(apart.find(q("tblBorders")), theme) if apart is not None else {}
            row_room = insets(apart.find(q("tblCellMar"))) if apart is not None else {}
            for cell in line:
                cell.insets = dict(INSETS)
                parts = self.named(cell)
                for name, box in parts:
                    part = self.parts[name]
                    self.rule(cell, part.lines, box)
                    cell.insets |= part.insets
                    cell.fill = cell.fill if part.fill is None else part.fill
                    cell.anchor = part.anchor or cell.anchor
                    if name == "wholeTable":
                        self.rule(cell, {**own_lines, **row_lines}, box)
                        cell.insets |= {**own_room, **row_room}
                        cell.fill = cell.fill if own_fill is None else own_fill
                cell.under = self.under([name for name, _ in parts])
                props = cell.node.find(q("tcPr"))
                if props is None:
                    continue
                for side, one in edges(props.find(q("tcBorders")), theme).items():
                    if side in SIDES:
                        cell.lines[side] = 1, one
                cell.insets |= insets(props.find(q("tcMar")))
                shade = ground(props.find(q("shd")), theme)
                cell.fill = cell.fill if shade is None else shade
                cell.anchor = val(props.find(q("vAlign"))) or cell.anchor
        for line in self.cells:
            for cell in line:  # A cell over several rows ends as the lowest of them does.
                if cell.last and cell.last.lines.get("bottom", (0, {}))[0]:
                    cell.lines["bottom"] = cell.last.lines["bottom"]
        self.settle()

    def rule(self, cell: Cell, lines: dict[str, Said], box: tuple[int, int, int, int]) -> None:
        """A part's borders on one of its cells: the outer ones where the cell is at the part's
        edge, else those between its cells."""
        top, bottom, left, right = box
        for side, outer, inner in (
            ("top", cell.row <= top, "insideH"),
            ("bottom", cell.row + cell.down >= bottom, "insideH"),
            ("left", cell.column <= left, "insideV"),
            ("right", cell.column + cell.span >= right, "insideV"),
        ):
            said = lines.get(side if outer else inner)
            if said is not None:
                cell.lines[side] = 0, said

    def under(self, names: list[str]) -> Under:
        """What the table's style says of the words in a cell of these parts."""
        used = tuple(
            name for name in names if self.parts[name].paragraph or self.parts[name].letters
        )
        if not used:
            return NOTHING
        paragraph: Said = {}
        written: Said = {}
        for name in used:
            paragraph = over(paragraph, self.parts[name].paragraph)
            written |= self.parts[name].letters
        return Under((self.style, *used), paragraph, written)

    def settle(self) -> None:
        """Two cells have one line between them: the one a cell asks for goes before the
        table's, then the heavier."""
        shown = [cell for line in self.cells for cell in line if cell.merge != "continue"]
        places = {
            (cell.row + down, cell.column + across): cell
            for cell in shown
            for down in range(cell.down)
            for across in range(cell.span)
        }
        wanted: list[tuple[Cell, str, Said]] = []
        for cell in shown:
            rows = range(cell.row, cell.row + cell.down)
            columns = range(cell.column, cell.column + cell.span)
            for side, other, spots in (
                ("top", "bottom", [(cell.row - 1, at) for at in columns]),
                ("bottom", "top", [(cell.row + cell.down, at) for at in columns]),
                ("left", "right", [(at, cell.column - 1) for at in rows]),
                ("right", "left", [(at, cell.column + cell.span) for at in rows]),
            ):
                own = cell.lines.get(side, (0, {}))
                beside = [
                    places[spot].lines.get(other, (0, {})) for spot in spots if spot in places
                ]
                chosen = [heavier(own, one) for one in beside] or [own[1]]
                # Beside several cells that differ, each of those draws its own piece.
                same = all(one == chosen[0] for one in chosen)
                wanted.append((cell, side, chosen[0] if same else own[1]))
        for cell, side, ruled in wanted:
            cell.lines[side] = 1, ruled

    def widths(self, room: float) -> list[float]:
        """The columns' widths, as Word last had them or as the cells ask for."""
        grid = [
            max(0.0, twips(val(one, "w")))
            for one in self.node.findall(f"{q('tblGrid')}/{q('gridCol')}")
        ]
        grid += [0.0] * (self.across - len(grid))
        asked = [0.0] * len(grid)
        for line in self.cells:
            for cell in line:
                size = cell.node.find(f"{q('tcPr')}/{q('tcW')}")
                if cell.span == 1 and val(size, "type") == "dxa":
                    asked[cell.column] = max(asked[cell.column], twips(val(size, "w")))
        # A program that isn't Word may have changed the cells' widths and not the columns'.
        even = len({round(one) for one in grid}) == 1
        if all(asked) and (not any(grid) or (even and len({round(one) for one in asked}) > 1)):
            grid = asked
        if not any(grid):
            return []
        usual = sum(grid) / sum(1 for one in grid if one)
        grid = [one or asked[at] or usual for at, one in enumerate(grid)]
        size, whole = self.props.find(q("tblW")), sum(grid)
        said = val(size, "w") or ""
        if val(size, "type") == "pct" or said.endswith("%"):
            share = number(said.rstrip("%")) / (100 if said.endswith("%") else 5000)
            if share > 0 and abs(share * room - whole) > 0.04 * room:
                grid = [one * share * room / whole for one in grid]
        return [round(one, 2) for one in grid]

    def place(self) -> dict[str, Any]:
        """Where the table stands between the margins, or where on the page it's put."""
        apart = self.props.find(q("tblpPr"))
        if apart is not None:
            return {"at": put(apart)}
        side = val(self.props.find(q("jc"))) or ""
        side = {"start": "left", "end": "right"}.get(side, side)
        if side in ("center", "right"):
            return {"align": side}
        left = twips(val(self.props.find(q("tblInd")), "w"))
        if self.styles.version() < 15 and self.cells and self.cells[0]:
            # Older ones have their words, not their edge, in line with the text above.
            left -= self.cells[0][0].insets["left"]
        return {"left": round(left, 1)} if left else {}


def put(node: ET.Element) -> dict[str, Any]:
    """Where a table that text flows around is put, as a drawing's place is said."""
    found: dict[str, Any] = {"wrap": "square"}
    for axis, anchor, usual in (("x", "horzAnchor", "column"), ("y", "vertAnchor", "paragraph")):
        name = "tblp" + axis.upper()
        said = val(node, anchor) or ("text" if axis == "x" else "margin")
        found[f"from_{axis}"] = usual if said == "text" else said
        if side := val(node, name + "Spec"):
            found[f"side_{axis}"] = side
        else:
            found[axis] = round(twips(val(node, name)), 1)
    pad = [
        round(twips(val(node, side + "FromText")), 1) for side in ("left", "top", "right", "bottom")
    ]
    if any(pad):
        found["pad"] = pad
    return found


def heavier(own: tuple[int, Said], other: tuple[int, Said]) -> Said:
    (mine, line), (theirs, beside) = own, other
    if not line or not beside or mine == theirs:
        width = beside.get("w", 0)
        return line if line.get("w", 0) >= width else beside
    return line if mine > theirs else beside


def rows_of(table: ET.Element) -> list[ET.Element]:
    """A table's rows. Those that came in tracked changes or stand in a control count too."""
    found = []
    for one in table:
        if one.tag == q("tr"):
            found.append(one)
        elif one.tag in (q("ins"), q("customXml"), q("moveTo")):
            found += rows_of(one)
        elif one.tag == q("sdt"):
            content = one.find(q("sdtContent"))
            found += rows_of(content) if content is not None else []
    return found


def cells_of(row: ET.Element) -> list[ET.Element]:
    found = []
    for one in row:
        if one.tag == q("tc"):
            found.append(one)
        elif one.tag == q("customXml"):
            found += cells_of(one)
        elif one.tag == q("sdt"):
            content = one.find(q("sdtContent"))
            found += cells_of(content) if content is not None else []
    return found


def row_props(row: ET.Element) -> dict[str, Any]:
    """How high a row is, whether it's repeated on every page and may break over two."""
    props, found = row.find(q("trPr")), dict[str, Any]()
    if props is None:
        return found
    height = props.find(q("trHeight"))
    if height is not None and val(height):
        rule = val(height, "hRule")
        if rule != "auto":
            found["height"] = twips(val(height))
        if rule == "exact":
            found["exact"] = True
    if on(props.find(q("cantSplit"))):
        found["whole"] = True
    before = number(val(props.find(q("gridBefore"))))
    if before:
        found["from"] = int(before)
    return found

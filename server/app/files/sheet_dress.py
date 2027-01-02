"""New looks for a workbook's cells, written into its styles. Each is made from the one a cell has,
so whatever isn't asked for stays as it is.

A look is said as sheet_looks.py reads it: `b`, `i`, `u`, `s`, `font`, `size`, `color`, `fill`,
`align`, `valign`, `wrap`, `indent`, `border` (side -> its line and color, or None for no line)
and `code`, a number format. Colors go by name: "rgb:1F4E79", "theme:4:0.6", "" for none."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from .number_format import BUILTIN
from .ooxml import relationships
from .sheet_cells import q
from .sheet_grid import Box, Cells
from .sheet_looks import Look

if TYPE_CHECKING:
    from .sheet import Workbook

WHITE, INK, PALE, SOFT = "theme:0", "theme:1", "theme:0:-0.05", "theme:0:-0.15"
DEEP, LIGHT, DARK = "theme:4:-0.25", "theme:4:0.8", "theme:4:-0.5"
# The same where a workbook has no colors of its own.
BARE = {
    WHITE: "rgb:FFFFFF", INK: "rgb:1F2328", PALE: "rgb:F2F2F2", SOFT: "rgb:D9D9D9",
    DEEP: "rgb:2F5496", LIGHT: "rgb:DAE3F3", DARK: "rgb:1F3864", "theme:0:-0.5": "rgb:7F7F7F",
}  # fmt: skip
HAIR, RULE = ["thin", SOFT], ["thin", "theme:0:-0.5"]
# Looks that go together, by what a cell is.
PRESETS: dict[str, Look] = {
    "title": {"b": True, "size": 16, "color": DARK},
    "heading": {"b": True, "color": WHITE, "fill": DEEP, "valign": "center"},
    "subheading": {"b": True, "color": DARK, "fill": LIGHT, "valign": "center"},
    "total": {"b": True, "fill": PALE, "border": {"t": RULE}},
    "note": {"i": True, "color": "theme:0:-0.5"},
    "input": {"color": "rgb:0000FF"},  # As people in finance mark what's typed, not worked out.
    "good": {"color": "rgb:006100", "fill": "rgb:C6EFCE"},
    "bad": {"color": "rgb:9C0006", "fill": "rgb:FFC7CE"},
    "neutral": {"color": "rgb:7F6000", "fill": "rgb:FFEB9C"},
    "plain": {
        "b": False, "i": False, "u": False, "s": False, "color": "", "fill": "", "align": "",
        "border": dict.fromkeys("lrtb"),
    },
}  # fmt: skip
LISTS = ("numFmts", "fonts", "fills", "borders", "cellStyleXfs", "cellXfs", "cellStyles", "dxfs")
AFTER = (*LISTS, "tableStyles", "colors", "extLst")
# A font's parts in the order Excel writes them.
LETTERS = (
    "b", "i", "strike", "condense", "extend", "outline", "shadow", "u", "vertAlign", "sz",
    "color", "name", "family", "charset", "scheme",
)  # fmt: skip
SIDES = {"l": "left", "r": "right", "t": "top", "b": "bottom"}
ALIGNED = {"align": "horizontal", "valign": "vertical", "wrap": "wrapText", "indent": "indent"}
FIRST_OWN = 164  # Number formats below are Excel's.


def shade(name: str) -> dict[str, str]:
    """A color's attributes: "rgb:1F4E79", "theme:4:0.6"."""
    kind, value, *tint = name.split(":")
    said = {"rgb": "FF" + value.upper()} if kind == "rgb" else {kind: value}
    return {**said, "tint": tint[0]} if tint else said


def lettered(font: ET.Element, look: Look) -> ET.Element:
    """A font with what a look says of letters."""
    parts = {part.tag.rsplit("}")[-1]: copy.deepcopy(part) for part in font}
    for key, tag in (("b", "b"), ("i", "i"), ("s", "strike"), ("u", "u")):
        if key in look:
            parts.pop(tag, None)
            if look[key]:
                parts[tag] = ET.Element(q(tag))
    if "size" in look:
        parts["sz"] = ET.Element(q("sz"), {"val": f"{look['size']:g}"})
    if "color" in look:
        parts.pop("color", None)
        if look["color"]:
            parts["color"] = ET.Element(q("color"), shade(look["color"]))
    if look.get("font"):
        for tag in ("scheme", "family", "charset"):  # They'd say it's another one.
            parts.pop(tag, None)
        parts["name"] = ET.Element(q("name"), {"val": look["font"]})
    made = ET.Element(font.tag)
    made.extend(parts[tag] for tag in LETTERS if tag in parts)
    return made


def grounded(color: str) -> ET.Element:
    """A fill of one color, or none."""
    fill = ET.Element(q("fill"))
    pattern = ET.SubElement(fill, q("patternFill"), {"patternType": "solid" if color else "none"})
    if color:
        ET.SubElement(pattern, q("fgColor"), shade(color))
        ET.SubElement(pattern, q("bgColor"), {"indexed": "64"})
    return fill


def lined(border: ET.Element, lines: Look) -> ET.Element:
    """A border with some of its lines drawn, or taken away."""
    made = copy.deepcopy(border)
    for key, tag in SIDES.items():
        if key not in lines:
            continue
        side = made.find(q(tag))
        if side is None:  # They come in this order.
            order = [q(one) for one in ("start", "end", "left", "right", "top", "bottom")]
            at = sum(one.tag in order[: order.index(q(tag))] for one in made)
            side = ET.Element(q(tag))
            made.insert(at, side)
        side.clear()
        if lines[key]:
            kind, color = lines[key]
            side.set("style", kind)
            ET.SubElement(side, q("color"), shade(color) if color else {"auto": "1"})
    return made


class Wardrobe:
    """A workbook's styles, for making new ones from those there are."""

    def __init__(self, book: Workbook) -> None:
        self.book = book
        self.root = book.styled()
        self.known: dict[str, dict[str, int]] = {}
        self.made: dict[tuple[str, str], str] = {}
        rels = relationships(book.package, book.part).values()
        self.themed = any(kind.endswith("/theme") for kind, _, _ in rels)

    def said(self, look: Look) -> Look:
        """A look with colors this workbook has."""
        if self.themed:
            return look

        def bare(value: Any) -> Any:
            if isinstance(value, dict):
                return {key: bare(one) for key, one in value.items()}
            if isinstance(value, list):
                return [bare(one) for one in value]
            return BARE.get(value, value) if isinstance(value, str) else value

        return bare(look)  # type: ignore[no-any-return]

    def holder(self, tag: str) -> ET.Element:
        """One of the lists of styles.xml."""
        found = self.root.find(q(tag))
        if found is None:
            rank = AFTER.index(tag)
            later = [
                n
                for n, other in enumerate(self.root)
                if (name := other.tag.rsplit("}")[-1]) not in AFTER or AFTER.index(name) > rank
            ]
            found = ET.Element(q(tag), {"count": "0"})
            self.root.insert(later[0] if later else len(self.root), found)
        return found

    def kept(self, tag: str, node: ET.Element) -> int:
        """The number of an entry like this one: it's put into its list if it isn't there."""
        holder = self.holder(tag)
        if tag not in self.known:
            self.known[tag] = {}
            for n, one in enumerate(holder):
                self.known[tag].setdefault(ET.tostring(one, "unicode").strip(), n)
        words, known = ET.tostring(node, "unicode"), self.known[tag]
        if words not in known:
            known[words] = len(holder)
            holder.append(node)
            holder.set("count", str(len(holder)))
        return known[words]

    def number(self, code: str) -> int:
        """The number of a number format."""
        if code in ("", "General"):
            return 0
        found = next((n for n, one in self.book.looks.custom.items() if one == code), None)
        found = next((n for n, one in BUILTIN.items() if one == code), found)
        if found is None:
            holder = self.holder("numFmts")
            used = [int(one.get("numFmtId") or 0) for one in holder]
            found = max([FIRST_OWN - 1, *used]) + 1
            ET.SubElement(holder, q("numFmt"), {"numFmtId": str(found), "formatCode": code})
            holder.set("count", str(len(holder)))
            self.book.looks.custom[found] = code
        return found

    def listed(self, tag: str, spot: str | None) -> ET.Element:
        """An entry of one of the lists, or a plain one."""
        holder, at = self.holder(tag), int(spot or 0)
        if at < len(holder):
            return holder[at]
        return ET.Element(q({"fonts": "font", "borders": "border"}[tag]))

    def dressed(self, style: str | None, look: Look) -> str:
        """The number of a cell style like this one, with this look."""
        look = self.said(look)
        key = (style or "0", repr(sorted(look.items())))
        if key not in self.made:
            self.made[key] = self.make(int(key[0]), look)
        return self.made[key]

    def make(self, style: int, look: Look) -> str:
        cells = self.holder("cellXfs")
        if not len(cells):
            plain = {"numFmtId": "0", "fontId": "0", "fillId": "0", "borderId": "0", "xfId": "0"}
            ET.SubElement(cells, q("xf"), plain)
            cells.set("count", "1")
        xf = copy.deepcopy(cells[style if style < len(cells) else 0])
        if any(key in look for key in ("b", "i", "u", "s", "font", "size", "color")):
            font = lettered(self.listed("fonts", xf.get("fontId")), look)
            xf.set("fontId", str(self.kept("fonts", font)))
            xf.set("applyFont", "1")
        if "fill" in look:
            xf.set("fillId", str(self.kept("fills", grounded(look["fill"])) if look["fill"] else 0))
            xf.set("applyFill", "1")
        if look.get("border"):
            border = lined(self.listed("borders", xf.get("borderId")), look["border"])
            xf.set("borderId", str(self.kept("borders", border)))
            xf.set("applyBorder", "1")
        if "code" in look:
            xf.set("numFmtId", str(self.number(look["code"])))
            xf.set("applyNumberFormat", "1")
        if any(key in look for key in ALIGNED):
            self.align(xf, look)
        if look.get("button"):  # The one of a pivot table's captions.
            xf.set("pivotButton", "1")
        made = self.kept("cellXfs", xf)
        formats = self.book.looks.formats
        if made >= len(formats):  # What's typed after this goes by it.
            formats.append(self.book.looks.code(int(xf.get("numFmtId") or 0)))
        return str(made)

    def align(self, xf: ET.Element, look: Look) -> None:
        node = xf.find(q("alignment"))
        if node is None:
            node = ET.Element(q("alignment"))
            xf.insert(0, node)
        for key, name in ALIGNED.items():
            if key not in look:
                continue
            value: Any = look[key]
            if value in ("", False, None, 0):
                node.attrib.pop(name, None)
            else:
                node.set(name, "1" if value is True else str(value))
        if not node.attrib:
            xf.remove(node)
        xf.set("applyAlignment", "1")


def edged(box: Box, r: int, c: int, kind: str, line: list[str] | None) -> Look:
    """The lines of one cell of an area: `all` of them, its `outline`, the ones `inside`, or those
    on one side of it."""
    top, left, bottom, right = box
    at = {"t": r == top, "b": r == bottom, "l": c == left, "r": c == right}
    if kind == "all" or kind == "none":
        drawn = set(at)
    elif kind == "outline":
        drawn = {side for side, edge in at.items() if edge}
    elif kind == "inside":
        drawn = {side for side, edge in at.items() if not edge}
    elif kind == "rows":  # Between its rows, and below the last.
        drawn = {"b"}
    else:
        side = kind[:1]
        drawn = {side} if at.get(side) else set()
    return {side: None if kind == "none" else line for side in sorted(drawn)}


MOST = 60_000  # Cells that are made for a look, where the file has none.


def dress(
    wardrobe: Wardrobe, cells: Cells, box: Box, look: Look, edges: tuple[str, list[str]] | None
) -> None:
    """Gives the cells of an area a look, and lines. Cells that aren't in the file are put there,
    as they show a ground or a line also when they're empty."""
    top, left, bottom, right = box
    size = (bottom - top + 1) * (right - left + 1)
    for r, c, cell in cells.over(box, size <= MOST):
        mine = dict(look)
        if edges:
            lines = edged(box, r, c, *edges)
            if lines:
                mine["border"] = {**mine.get("border", {}), **lines}
        if mine:
            cell.set("s", wardrobe.dressed(cell.get("s"), mine))

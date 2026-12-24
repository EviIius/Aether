"""What lies on a sheet: charts, pictures and shapes, read as a slide's are (slide_model.py), each
with the cell it hangs from. And the notes on its cells."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import suppress
from typing import Any
from xml.etree import ElementTree as ET

from .calc import Value
from .drawing import EMU, A, Theme, a, local, number
from .formula import sheet_name
from .ooxml import Package, relationships
from .sheet_looks import q
from .sheet_tables import KINDS, corners
from .slide_charts import c
from .slide_model import MC, Layer, P, Reader, Walk, child, chosen

XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
THREADS = "http://schemas.microsoft.com/office/2017/10/relationships/threadedComment"
TC = "http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"
PEOPLE = "http://schemas.microsoft.com/office/2017/10/relationships/person"
PX = EMU * 0.75  # English Metric Units to a pixel.
MOST = 400  # Things drawn on one sheet.
PARTS = re.compile(r"(?:'(?:[^']|'')*'|[^,'])+")
Kept = tuple[Value, str, str]  # A cell for a chart: its value, as it's shown, its format.
# Words in a sheet's shapes are of eleven points unless they say otherwise.
WORDS = (
    f'<p:presentation xmlns:p="{P}" xmlns:a="{A}"><p:defaultTextStyle>'
    + "".join(f'<a:lvl{n}pPr><a:defRPr sz="1100"/></a:lvl{n}pPr>' for n in range(1, 10))
    + "</p:defaultTextStyle></p:presentation>"
)


class Sizes:
    """How wide a sheet's columns are and how high its rows, in pixels."""

    def __init__(self, width: float, height: float) -> None:
        self.width, self.height = width, height  # Those that don't say.
        self.widths: dict[int, float] = {}
        self.heights: dict[int, float] = {}

    def across(self, column: int) -> float:
        return self.widths.get(column, self.width)

    def down(self, row: int) -> float:
        return self.heights.get(row, self.height)

    def between(self, start: ET.Element, end: ET.Element) -> tuple[float, float]:
        """The width and height between two corners of an anchor."""
        (c1, x1, r1, y1), (c2, x2, r2, y2) = corner(start), corner(end)
        x1, x2 = min(x1, self.across(c1)), min(x2, self.across(c2))
        y1, y2 = min(y1, self.down(r1)), min(y2, self.down(r2))
        wide = sum(self.across(c) for c in range(c1, min(c2, c1 + 2000)))
        high = sum(self.down(r) for r in range(r1, min(r2, r1 + 20_000)))
        return wide + x2 - x1, high + y2 - y1


def corner(node: ET.Element) -> tuple[int, float, int, float]:
    """A corner of an anchor: the column and how far into it, the row and how far into it."""

    def said(name: str) -> float:
        found = node.find(f"{{{XDR}}}{name}")
        return number(found.text if found is not None else None)

    return int(said("col")), said("colOff") / PX, int(said("row")), said("rowOff") / PX


Numbers = Callable[[str, bool], list[Kept] | None]  # A reference, and whether hidden cells count.


def grounded(root: ET.Element) -> None:
    """A chart that doesn't say is on white, with a line around it: the cells don't show through,
    as a slide does."""
    props = root.find(c("spPr"))
    if props is None:
        props = ET.SubElement(root, c("spPr"))
    if not any(local(one).endswith("Fill") for one in props):
        fill = ET.SubElement(props, a("solidFill"))
        ET.SubElement(fill, a("schemeClr"), val="bg1")
    if props.find(a("ln")) is None:
        paint = ET.SubElement(ET.SubElement(props, a("ln"), w="9525"), a("solidFill"))
        ET.SubElement(paint, a("srgbClr"), val="A6A6A6")


def cached(root: ET.Element, numbers: Numbers) -> None:
    """Puts what the cells hold now in place of what was kept beside a chart: it may have been
    changed since, and some programs keep nothing."""
    visible = root.find(f"{c('chart')}/{c('plotVisOnly')}")
    hidden = visible is not None and visible.get("val") in ("0", "false")
    for kind, cache in (("numRef", "numCache"), ("strRef", "strCache")):
        for node in root.iter(c(kind)):
            found = numbers(node.findtext(c("f")) or "", hidden)
            if not found:
                continue
            old = node.find(c(cache))
            if old is not None:
                node.remove(old)
            made = ET.SubElement(node, c(cache))
            if kind == "numRef":
                code = next((one[2] for one in found if one[0] is not None), "General")
                ET.SubElement(made, c("formatCode")).text = code
            ET.SubElement(made, c("ptCount"), {"val": str(len(found))})
            for at, (value, text, _) in enumerate(found):
                plain = isinstance(value, float | int) and not isinstance(value, bool)
                said = repr(value) if plain and kind == "numRef" else text
                if value is not None and (plain or kind == "strRef"):
                    dot = ET.SubElement(made, c("pt"), {"idx": str(at)})
                    ET.SubElement(dot, c("v")).text = said


def areas(ref: str) -> Iterator[tuple[str, tuple[int, int, int, int]]]:
    """ "(Sheet1!$A$1:$A$3,'Year 1'!$C$2)": each area with its sheet's name."""
    for part in PARTS.findall(ref.strip().removeprefix("(").removesuffix(")")):
        name, _, place = part.rpartition("!")
        box = corners(place.replace("$", ""))
        if not name or box is None:
            return
        yield sheet_name(name + "!"), box


def drawings(
    package: Package, part: str, theme: Theme, sizes: Sizes, numbers: Numbers
) -> list[dict[str, Any]]:
    """The things on a sheet, from the back to the front: where each hangs ([row, pixels into it,
    column, pixels into it]), its size in points, and its shapes."""
    target = next(
        (
            t
            for k, t, e in relationships(package, part).values()
            if k == KINDS + "drawing" and not e
        ),
        "",
    )
    if not target or not package.has(target):
        return []
    layer = Layer(target, package.xml(target), relationships(package, target), None, theme)
    reader = Reader(package, root=ET.fromstring(WORDS))

    def fresh(root: ET.Element) -> None:
        grounded(root)
        cached(root, numbers)

    reader.fresh = fresh
    found = []
    for anchor in list(layer.root)[:MOST]:
        with suppress(ValueError, KeyError, IndexError, ZeroDivisionError):
            # One that nobody can read leaves the others as they are.
            if one := hung(anchor, reader, layer, theme, sizes):
                found.append(one)
    return found


def hung(
    anchor: ET.Element, reader: Reader, layer: Layer, theme: Theme, sizes: Sizes
) -> dict[str, Any] | None:
    thing = next((one for one in anchor if local(one) in KINDS_OF), None)
    start, size = anchor.find(f"{{{XDR}}}from"), anchor.find(f"{{{XDR}}}ext")
    end, spot = anchor.find(f"{{{XDR}}}to"), anchor.find(f"{{{XDR}}}pos")
    if thing is None:
        return None
    if start is not None and end is not None:
        wide, high = sizes.between(start, end)
    elif size is not None:
        wide, high = number(size.get("cx")) / PX, number(size.get("cy")) / PX
    else:
        return None
    column, x, row, y = corner(start) if start is not None else (0, 0.0, 0, 0.0)
    if spot is not None:
        x, y = number(spot.get("x")) / PX, number(spot.get("y")) / PX
    w, h = max(wide, 1) * 0.75, max(high, 1) * 0.75
    walk = Walk(reader, layer, theme, 0)
    newer = thing.find(f"{{{MC}}}Choice") if local(thing) == "AlternateContent" else None
    if newer is not None and (newer.get("Requires") or "").startswith("cx"):
        # A kind of chart older programs only have an apology for.
        walk.shapes = [{"type": "other", "x": 0, "y": 0, "w": w, "h": h, "label": "Chart"}]
    else:
        held = [thing] if local(thing) != "AlternateContent" else list(chosen(thing) or ())
        for one in held:
            stand(one, w, h)
        walk.tree(held)
    shapes = [shape for shape in walk.shapes if worth(shape)]
    if not shapes:
        return None
    at = [row, round(y, 1), column, round(x, 1)]
    return {"at": at, "w": round(w, 2), "h": round(h, 2), "shapes": shapes}


KINDS_OF = ("sp", "pic", "graphicFrame", "grpSp", "cxnSp", "AlternateContent")


def worth(shape: dict[str, Any]) -> bool:
    """Something to see: not a text box that's empty and has neither ground nor line."""
    if shape["type"] != "text":
        return True
    said = any(p.get("runs") for p in shape.get("paragraphs", ()))
    return said or any(key in shape for key in ("fill", "line", "image", "gradient", "paths"))


def stand(node: ET.Element, w: float, h: float) -> None:
    """Puts a thing where its anchor says, whatever it says itself: the anchor is what moves when
    rows and columns come and go."""
    props = child(node, "grpSpPr" if local(node) == "grpSp" else "spPr")
    xfrm = child(node, "xfrm") if local(node) == "graphicFrame" else child(props, "xfrm")
    if xfrm is None:
        if props is None:
            return
        xfrm = ET.Element(a("xfrm"))
        props.insert(0, xfrm)
    off, ext = xfrm.find(a("off")), xfrm.find(a("ext"))
    if off is None:
        off = ET.SubElement(xfrm, a("off"))
    if ext is None:
        ext = ET.SubElement(xfrm, a("ext"))
    turn = abs(number(xfrm.get("rot")) / 60_000) % 180
    if 45 <= turn < 135:  # The anchor is that of the thing as it lies there.
        x, y, w, h = (w - h) / 2, (h - w) / 2, h, w
    else:
        x, y = 0.0, 0.0
    off.set("x", str(round(x * EMU)))
    off.set("y", str(round(y * EMU)))
    ext.set("cx", str(round(w * EMU)))
    ext.set("cy", str(round(h * EMU)))


def notes(package: Package, part: str, book: str) -> list[list[Any]]:
    """The notes and comments on a sheet's cells: row, column, what it says, and by whom."""
    found: dict[tuple[int, int], list[list[str]]] = {}
    rels = relationships(package, part)
    for kind, target, external in rels.values():
        if kind != KINDS + "comments" or external or not package.has(target):
            continue
        root = package.xml(target)
        authors = [one.text or "" for one in root.iter(q("author"))]
        for node in root.iter(q("comment")):
            where = corners(node.get("ref") or "")
            text = "".join(t.text or "" for t in node.iter(q("t"))).strip()
            at = int(number(node.get("authorId")))
            name = authors[at] if 0 <= at < len(authors) else ""
            if text.startswith("[Threaded comment]"):
                name, text = "", text.split("Comment:", 1)[-1].strip()
            if where and text:
                text = text.removeprefix(f"{name}:").strip() if name else text
                found[where[0], where[1]] = [[text, name]]
    people = {
        one.get("id") or "": one.get("displayName") or ""
        for kind, target, external in relationships(package, book).values()
        if kind == PEOPLE and not external and package.has(target)
        for one in package.xml(target)
    }
    for kind, target, external in rels.values():
        if kind != THREADS or external or not package.has(target):
            continue
        threads: dict[tuple[int, int], list[list[str]]] = {}
        for node in package.xml(target):
            where, said = corners(node.get("ref") or ""), node.find(f"{{{TC}}}text")
            if where and said is not None and said.text:
                threads.setdefault((where[0], where[1]), []).append(
                    [said.text.strip(), people.get(node.get("personId") or "", "")]
                )
        found |= threads
    return [[r, c, lines] for (r, c), lines in sorted(found.items())]

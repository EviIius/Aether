"""Tables on slides: their rows and columns, and the look PowerPoint's table styles give them.

A style says how the whole table looks, then its bands, its first and last column, its first and
last row, and the corners; the table says which of these it wants. What a cell says itself comes
last. A deck brings the styles it uses along, except the ones every PowerPoint knows, which a
deck made by another program only names.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from .drawing import A, Theme, a, colour, fill, line, local, number, points

if TYPE_CHECKING:
    from .slide_model import Walk

ANCHOR = {"ctr": "middle", "b": "bottom"}
SIDES = {"left": "l", "right": "r", "top": "t", "bottom": "b"}
FLAGS = ("firstRow", "lastRow", "firstCol", "lastCol", "bandRow", "bandCol")
CORNERS = {
    ("firstRow", "firstCol"): "nwCell",
    ("firstRow", "lastCol"): "neCell",
    ("lastRow", "firstCol"): "swCell",
    ("lastRow", "lastCol"): "seCell",
}


def ruled(side: str, tone: str, width: int = 12_700) -> str:
    return (
        f'<a:{side}><a:ln w="{width}"><a:solidFill><a:schemeClr val="{tone}"/></a:solidFill>'
        f"</a:ln></a:{side}>"
    )


def part(name: str, tone: str = "", lines: str = "", ground: str = "", tint: int = 0) -> str:
    """One part of a style, as PowerPoint writes it. `tone` is the colour of its words, which are
    bold in every part but the whole table."""
    bold = "" if name == "wholeTbl" else ' b="on"'
    words = f'<a:tcTxStyle{bold}><a:schemeClr val="{tone}"/></a:tcTxStyle>' if tone else ""
    mixed = f'<a:tint val="{tint}"/>' if tint else ""
    filled = (
        f'<a:fill><a:solidFill><a:schemeClr val="{ground}">{mixed}</a:schemeClr></a:solidFill>'
        "</a:fill>"
        if ground
        else ""
    )
    return f"<a:{name}>{words}<a:tcStyle><a:tcBdr>{lines}</a:tcBdr>{filled}</a:tcStyle></a:{name}>"


def medium(accent: str) -> str:
    """Medium Style 2, which a new table has: bands in tints of a colour, white lines."""
    grid = "".join(ruled(s, "lt1") for s in (*SIDES, "insideH", "insideV"))
    return (
        part("wholeTbl", "dk1", grid, accent, 20_000)
        + part("band1H", "", "", accent, 40_000)
        + part("band1V", "", "", accent, 40_000)
        + part("firstCol", "lt1", "", accent)
        + part("lastCol", "lt1", "", accent)
        + part("lastRow", "lt1", ruled("top", "lt1", 38_100), accent)
        + part("firstRow", "lt1", ruled("bottom", "lt1", 38_100), accent)
    )


GRID = part("wholeTbl", "tx1", "".join(ruled(s, "tx1") for s in (*SIDES, "insideH", "insideV")))
BUILT_IN = {
    "{2D5ABB26-0587-4C30-8999-92F81FD0307C}": "",  # No style, no grid.
    "{5940675A-B579-460E-94D1-54222C63F5DA}": GRID,  # No style, table grid.
    "{073A0DAA-6AF3-43AB-8588-CEC1D06C72B9}": medium("dk1"),
    "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}": medium("accent1"),
    "{21E4AEA4-8DFA-4A89-87EB-49C32662AFE0}": medium("accent2"),
    "{F5AB1C69-6EDB-4FF4-983F-18BD219EF322}": medium("accent3"),
    "{00A15C55-8517-42AA-B614-E9B94910E393}": medium("accent4"),
    "{7DF18680-E054-41AD-8BC1-D1AEF772440D}": medium("accent5"),
    "{93296810-A885-4BE3-A3E7-6D5BEEA58F35}": medium("accent6"),
}


USUAL = "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"  # What PowerPoint gives a table by itself.


class Styles:
    """`usual` is the style that a deck's new tables have."""

    def __init__(self, root: ET.Element | None) -> None:
        self.known: dict[str, dict[str, ET.Element]] = {}
        said = root.get("def") if root is not None else None
        self.usual = said if said and re.fullmatch(r"\{[0-9A-Fa-f-]+\}", said) else USUAL
        for style in root if root is not None else ():
            parts = {local(one): one for one in style if len(one)}
            if parts:
                self.known[style.get("styleId") or ""] = parts

    def parts(self, ident: str) -> dict[str, ET.Element]:
        if ident not in self.known:
            written = BUILT_IN.get(ident, GRID if ident else "")
            self.known[ident] = {
                local(one): one for one in ET.fromstring(f'<x xmlns:a="{A}">{written}</x>')
            }
        return self.known[ident]

    def said(self, table: ET.Element) -> tuple[dict[str, ET.Element], set[str]]:
        """The style that a table has, and which parts of it."""
        props = table.find(a("tblPr"))
        named = props.find(a("tableStyleId")) if props is not None else None
        style = self.parts((named.text or "").strip() if named is not None else "")
        said = props.attrib if props is not None else {}
        return style, {flag for flag in FLAGS if said.get(flag) in ("1", "true", "on")}

    def bases(self, table: ET.Element, theme: Theme) -> Iterator[tuple[ET.Element, dict[str, Any]]]:
        """What the style says of the words in each cell."""
        style, wants = self.said(table)
        rows = table.findall(a("tr"))
        across = len(table.findall(f"{a('tblGrid')}/{a('gridCol')}"))
        for r, row in enumerate(rows):
            for c, cell in enumerate(row.findall(a("tc"))):
                yield cell, self.cell(style, wants, r, c, len(rows), across, theme)["run"]

    def read(self, table: ET.Element, walk: Walk, levels: list[dict[str, Any]]) -> dict[str, Any]:
        """A table's columns and rows. Its cells' words count as they come in the file."""
        style, wants = self.said(table)
        cols = [points(col.get("w")) for col in table.findall(f"{a('tblGrid')}/{a('gridCol')}")]
        listed = table.findall(a("tr"))
        rows = []
        for r, row in enumerate(listed):
            cells = []
            for c, cell in enumerate(row.findall(a("tc"))):
                look = self.cell(style, wants, r, c, len(listed), len(cols), walk.theme)
                own = cell.find(a("tcPr"))
                made = self.dressed(look, own, walk)
                if walk.editable:
                    made["levels"] = walk.reader.leveled(levels, walk.theme)
                    if look["run"]:
                        made["base"] = look["run"]
                made["paragraphs"] = walk.paragraphs(
                    cell.find(a("txBody")), levels, "t", base=look["run"]
                )
                if cell.get("hMerge") in ("1", "true") or cell.get("vMerge") in ("1", "true"):
                    continue  # Under the cell it was joined to.
                for key, name in (("gridSpan", "span"), ("rowSpan", "down")):
                    if number(cell.get(key), 1) > 1:
                        made[name] = int(number(cell.get(key)))
                cells.append(made)
            rows.append({"h": points(row.get("h")), "cells": cells})
        found: dict[str, Any] = {"cols": cols, "rows": rows}
        if "firstRow" in wants:
            found["head"] = True
        return found

    def cell(
        self,
        style: dict[str, ET.Element],
        wants: set[str],
        r: int,
        c: int,
        rows: int,
        cols: int,
        theme: Theme,
    ) -> dict[str, Any]:
        """What the style says about a cell by where it is."""
        top, left = r == 0, c == 0
        bottom, right = r == rows - 1, c == cols - 1
        here = [
            name
            for name, at in (
                ("firstCol", left),
                ("lastCol", right),
                ("firstRow", top),
                ("lastRow", bottom),
            )
            if at and name in wants
        ]
        # Which part, and whether the cell is at that part's top, bottom, left and right edge.
        parts = [("wholeTbl", top, bottom, left, right)]
        if "bandCol" in wants and not {"firstCol", "lastCol"} & set(here):
            band = (c - ("firstCol" in wants)) % 2 + 1
            parts.append((f"band{band}V", top, bottom, True, True))
        if "bandRow" in wants and not {"firstRow", "lastRow"} & set(here):
            band = (r - ("firstRow" in wants)) % 2 + 1
            parts.append((f"band{band}H", True, True, left, right))
        for name in here:
            across = name.endswith("Row")
            parts.append(
                (name, across or top, across or bottom, not across or left, not across or right)
            )
        for (row, col), corner in CORNERS.items():
            if row in here and col in here:
                parts.append((corner, True, True, True, True))
        look: dict[str, Any] = {"fill": None, "run": {}, "lines": {}}
        for name, *edges in parts:
            said = style.get(name)
            if said is None:
                continue
            words, ground = said.find(a("tcTxStyle")), said.find(a("tcStyle"))
            if words is not None:
                for key in ("b", "i"):
                    if words.get(key) in ("on", "off"):
                        look["run"][key] = words.get(key) == "on"
                tone = colour(words, theme)
                if tone:
                    look["run"]["color"] = tone
            if ground is None:
                continue
            filled = fill(ground.find(a("fill")), theme)
            if filled is not None:
                look["fill"] = filled
            borders = ground.find(a("tcBdr"))
            for (side, short), edge in zip(
                (("top", "t"), ("bottom", "b"), ("left", "l"), ("right", "r")), edges, strict=True
            ):
                inner = "insideH" if short in "tb" else "insideV"
                node = borders.find(a(side if edge else inner)) if borders is not None else None
                drawn = line(node.find(a("ln")), theme) if node is not None else None
                if drawn is not None:
                    look["lines"][short] = drawn
        return look

    def dressed(self, look: dict[str, Any], own: ET.Element | None, walk: Walk) -> dict[str, Any]:
        """The style's look with what the cell says itself."""
        said = fill(own, walk.theme, picture=walk.layer.picture)
        ground = said if said is not None else look["fill"] or {}
        lines = dict(look["lines"])
        for side, short in SIDES.items():
            drawn = (
                line(own.find(a(f"ln{side[0].upper()}")), walk.theme) if own is not None else None
            )
            if drawn is not None:
                lines[short] = {**lines.get(short, {}), **drawn} if drawn else {}
        attributes = own.attrib if own is not None else {}
        cell: dict[str, Any] = {
            "fill": ground.get("css", ""),
            "lines": {
                side: {"width": 1.0, **ruling}
                for side, ruling in lines.items()
                if ruling.get("color")
            },
            "anchor": ANCHOR.get(attributes.get("anchor") or "", "top"),
            "insets": [
                points(attributes.get(name), default)
                for name, default in (("marL", 7.2), ("marT", 3.6), ("marR", 7.2), ("marB", 3.6))
            ],
        }
        if ground.get("image"):
            cell["image"] = ground["image"]
        if attributes.get("vert") in ("vert", "vert270", "eaVert"):
            cell["turned"] = -90 if attributes["vert"] == "vert270" else 90
        return cell

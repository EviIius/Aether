"""Rules by which cells color themselves ("conditional formatting"), written into a sheet. How
they're read and tried is sheet_rules.py's business.

A rule is a dict: `kind` is Excel's name for it (cellIs, expression, containsText, top10…) with
what belongs to it, `look` what fitting cells look like (sheet_dress.py). `colorScale`, `dataBar`
and `iconSet` color every cell by its number."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from .formula import letters
from .sheet_cells import q
from .sheet_dress import Wardrobe, lettered, lined, shade
from .sheet_grid import Box, named, part_of, put_in
from .sheet_looks import Look, number
from .sheet_tables import corners

if TYPE_CHECKING:
    from .sheet import Workbook

X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
XM = "http://schemas.microsoft.com/office/excel/2006/main"
BARS = "{78C0D931-6437-407d-A8EE-F0AAD7539E65}"  # Excel's name for newer rules, in extLst.
SCALES = {
    "green_red": ("F8696B", "FFEB84", "63BE7B"),  # The more the better,
    "red_green": ("63BE7B", "FFEB84", "F8696B"),  # the less the better,
    "blue": ("FFFFFF", "5A8AC6"),  # and the more the stronger.
    "green": ("FFFFFF", "63BE7B"),
    "red": ("FFFFFF", "F8696B"),
}


def x(tag: str) -> str:
    return f"{{{X14}}}{tag}"


def partial(look: Look) -> ET.Element:
    """A look as a rule has it: only what it changes."""
    made = ET.Element(q("dxf"))
    if any(key in look for key in ("b", "i", "u", "s", "color")):
        made.append(lettered(ET.Element(q("font")), look))
    if look.get("fill"):
        pattern = ET.SubElement(ET.SubElement(made, q("fill")), q("patternFill"))
        ET.SubElement(pattern, q("bgColor"), shade(look["fill"]))
    if look.get("border"):
        made.append(lined(ET.Element(q("border")), look["border"]))
    return made


def rule(book: Workbook, wardrobe: Wardrobe, index: int, box: Box, said: dict[str, Any]) -> None:
    """Puts a rule on an area, before all others of the sheet, as Excel does."""
    root = book.sheet_root(index)
    newer = list(root.iter(x("cfRule")))
    for other in (*root.iter(q("cfRule")), *newer):
        if other.get("priority"):
            other.set("priority", str(int(number(other.get("priority"))) + 1))
    first = f"{letters(box[1])}{box[0] + 1}"
    node = ET.Element(q("cfRule"), {"type": said["kind"], "priority": "1"})
    if said.get("look"):
        node.set("dxfId", str(wardrobe.kept("dxfs", partial(said["look"]))))
    for name in ("operator", "text", "rank", "percent", "bottom", "aboveAverage", "timePeriod"):
        if name in said:
            node.set(name, str(said[name]))
    for words in written(said, first):
        ET.SubElement(node, q("formula")).text = words
    if said["kind"] == "colorScale":
        scaled(node, said.get("colors") or SCALES["green_red"])
    elif said["kind"] == "iconSet":
        icons(node, said.get("icons") or "3Arrows", bool(said.get("reverse")))
    elif said["kind"] == "dataBar":
        barred(root, node, box, said.get("color") or "A9C4EB")
    holder = put_in(root, ET.Element(q("conditionalFormatting"), {"sqref": named(box)}))
    holder.append(node)


def written(said: dict[str, Any], first: str) -> list[str]:
    """What a rule asks, as formulas for its first cell."""
    kind, text = said["kind"], str(said.get("text", "")).replace('"', '""')
    if kind == "containsText":
        return [f'NOT(ISERROR(SEARCH("{text}",{first})))']
    if kind == "notContainsText":
        return [f'ISERROR(SEARCH("{text}",{first}))']
    if kind == "beginsWith":
        return [f'LEFT({first},LEN("{text}"))="{text}"']
    if kind == "endsWith":
        return [f'RIGHT({first},LEN("{text}"))="{text}"']
    if kind in ("containsBlanks", "notContainsBlanks"):
        return [f"LEN(TRIM({first})){'=' if kind == 'containsBlanks' else '>'}0"]
    return list(said.get("formulas", []))


def scaled(node: ET.Element, colors: tuple[str, ...]) -> None:
    holder = ET.SubElement(node, q("colorScale"))
    middle = [{"type": "percentile", "val": "50"}] if len(colors) == 3 else []
    for stop in ({"type": "min"}, *middle, {"type": "max"}):
        ET.SubElement(holder, q("cfvo"), stop)
    for color in colors:
        ET.SubElement(holder, q("color"), shade(f"rgb:{color}"))


def icons(node: ET.Element, name: str, reverse: bool) -> None:
    holder = ET.SubElement(node, q("iconSet"), {"iconSet": name})
    if reverse:
        holder.set("reverse", "1")
    many = int(name[0]) if name[:1].isdigit() else 3
    for n in range(many):
        stop = {"type": "percent", "val": str(round(100 * n / many))}
        ET.SubElement(holder, q("cfvo"), stop)


def barred(root: ET.Element, node: ET.Element, box: Box, color: str) -> None:
    """Bars of one color, from nought, red where a number is below it. Programs of before 2010 get
    the plain bars of theirs."""
    holder = ET.SubElement(node, q("dataBar"))
    for kind in ("min", "max"):
        ET.SubElement(holder, q("cfvo"), {"type": kind})
    ET.SubElement(holder, q("color"), shade(f"rgb:{color}"))
    ident = "{" + str(uuid.uuid5(uuid.NAMESPACE_OID, f"{named(box)}:{color}")).upper() + "}"
    own = ET.SubElement(ET.SubElement(node, q("extLst")), q("ext"), {"uri": LINKED})
    ET.SubElement(own, x("id")).text = ident

    listed = extension(root, BARS, "conditionalFormattings")
    group = ET.SubElement(listed, x("conditionalFormatting"))
    newer = ET.SubElement(group, x("cfRule"), {"type": "dataBar", "id": ident})
    about = {"minLength": "0", "maxLength": "100", "gradient": "0"}
    bar = ET.SubElement(newer, x("dataBar"), about)
    ET.SubElement(bar, x("cfvo"), {"type": "autoMin"})
    ET.SubElement(bar, x("cfvo"), {"type": "autoMax"})
    ET.SubElement(bar, x("negativeFillColor"), {"rgb": "FFF4B0B0"})
    ET.SubElement(bar, x("axisColor"), {"rgb": "FF000000"})
    ET.SubElement(group, f"{{{XM}}}sqref").text = named(box)


LINKED = "{B025F937-C7B1-47D3-B67F-A62EFF666E3E}"  # What ties a rule to its newer self.


def extension(root: ET.Element, uri: str, tag: str) -> ET.Element:
    """One of the lists that Excel keeps for newer things, at the end of a sheet."""
    holder = part_of(root, "extLst")
    own = next((one for one in holder if one.get("uri") == uri), None)
    if own is None:
        own = ET.Element(q("ext"), {"uri": uri})
        holder.insert(0, own)  # They come in an order, and rules come first.
    found = own.find(x(tag))
    return found if found is not None else ET.SubElement(own, x(tag))


def unruled(root: ET.Element, box: Box | None) -> int:
    """Takes away the rules on an area, or all of the sheet's. Gives how many."""
    gone = 0
    for group in root.findall(q("conditionalFormatting")):
        left = outside(group.get("sqref") or "", box)
        if left:
            group.set("sqref", left)
        else:
            gone += len(group.findall(q("cfRule")))
            root.remove(group)
    for holder in list(root.iter(x("conditionalFormattings"))):
        for group in list(holder):
            where = group.find(f"{{{XM}}}sqref")
            left = outside((where.text or "") if where is not None else "", box)
            if left and where is not None:
                where.text = left
            else:
                holder.remove(group)
    tidied(root)
    return gone


def outside(sqref: str, box: Box | None) -> str:
    """What's left of some areas without another: of each, the rows above and below it, and what's
    beside it."""
    if box is None:
        return ""
    out: list[Box] = []
    for ref in sqref.split():
        one = corners(ref)
        if one is None:
            continue
        top, left, bottom, right = one
        if box[0] > bottom or box[2] < top or box[1] > right or box[3] < left:
            out.append(one)
            continue
        if top < box[0]:
            out.append((top, left, box[0] - 1, right))
        if bottom > box[2]:
            out.append((box[2] + 1, left, bottom, right))
        low, high = max(top, box[0]), min(bottom, box[2])
        if left < box[1]:
            out.append((low, left, high, box[1] - 1))
        if right > box[3]:
            out.append((low, box[3] + 1, high, right))
    return " ".join(named(one) for one in out)


def tidied(root: ET.Element) -> None:
    """Empty lists at the end of a sheet go: Excel takes them for damage."""
    holder = root.find(q("extLst"))
    if holder is None:
        return
    for own in list(holder):
        if len(own) and all(not len(one) for one in own):
            holder.remove(own)
    if not len(holder):
        root.remove(holder)

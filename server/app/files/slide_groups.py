"""Groups on a slide: things that are one from now on, and those that are taken apart again.

What comes out of a group is where it was seen in there, as large, as turned and as coloured as it
was. What goes into a new one is as it was, and so is what else says something of it."""

from __future__ import annotations

import copy
from xml.etree import ElementTree as ET

from .drawing import EMU, FILLS, A, R, a, local
from .slide_frames import Stand, box_of, grouped, said
from .slide_model import P, child, two_ways

HEAD = ("nvGrpSpPr", "grpSpPr", "extLst")
GROUP = (
    f'<p:grpSp xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"><p:nvGrpSpPr><p:cNvPr/><p:cNvGrpSpPr/>'
    "<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off/><a:ext/><a:chOff/><a:chExt/></a:xfrm>"
    "</p:grpSpPr></p:grpSp>"
)


def is_group(node: ET.Element) -> bool:
    return local(node) == "grpSp"


def parts_of(group: ET.Element) -> dict[int, ET.Element]:
    """What's in a group, from the lowest, each by where it is among all that the group says."""
    return {at: one for at, one in enumerate(group) if local(one) not in HEAD}


def forms(node: ET.Element) -> list[ET.Element]:
    """Something as it is; what's newer than most programs, as it is and as they show it."""
    return [one for branch in node for one in branch] if two_ways(node) else [node]


def place_of(node: ET.Element) -> ET.Element | None:
    """What says where something is, if it does."""
    kind = local(node)
    if kind == "graphicFrame":
        return child(node, "xfrm")
    return child(child(node, "grpSpPr" if kind == "grpSp" else "spPr"), "xfrm")


def seen(node: ET.Element) -> dict[str, float]:
    """Where it is on its slide, once it's in no group."""
    boxes = (box_of(place_of(one)) for one in forms(node))
    return next((box for box in boxes if box), {"x": 0, "y": 0, "w": 0, "h": 0, "rotate": 0})


def outside(node: ET.Element, group: ET.Element) -> None:
    """Has something that was in a group say itself what that said of it: where it is, and what it's
    filled with."""
    props = child(group, "grpSpPr")
    land = grouped(child(props, "xfrm"))
    said_of = list(props) if props is not None else []
    ground = next((one for one in said_of if local(one) in FILLS), None)
    for one in forms(node):
        xfrm = place_of(one)
        own = said(xfrm)
        if xfrm is not None and own is not None:
            write(xfrm, land(own), local(one) != "graphicFrame")
        inner = child(one, "grpSpPr") if is_group(one) else one
        for holds in list(inner.iter()) if inner is not None else ():
            for at, asks in enumerate(holds):
                if local(asks) == "grpFill":
                    holds[at] = ET.Element(a("noFill")) if ground is None else copy.deepcopy(ground)


def out_of(node: ET.Element, groups: list[ET.Element]) -> None:
    """The same for something from a group that may be in others: `groups`, from the innermost,
    which stay as they are."""
    around: ET.Element | None = None
    for group in reversed(groups):
        own = ET.Element(group.tag)
        own.extend(copy.deepcopy(one) for one in group if local(one) in HEAD)
        if around is not None:
            outside(own, around)
        around = own
    if around is not None:
        outside(node, around)


def write(xfrm: ET.Element, one: Stand, turns: bool) -> None:
    """Says where something is. PowerPoint doesn't turn tables, charts and diagrams."""
    for tag, sizes in (
        ("off", {"x": one.x - one.w / 2, "y": one.y - one.h / 2}),
        ("ext", {"cx": one.w, "cy": one.h}),
    ):
        for own in xfrm.findall(a(tag)):
            own.attrib |= {name: str(round(value)) for name, value in sizes.items()}
    turn = round(one.turn * 60_000) % (360 * 60_000)
    marks = {"rot": turn, "flipH": int(one.across), "flipV": int(one.over)}
    for name, value in marks.items() if turns else ():
        xfrm.attrib.pop(name, None)
        if value:
            xfrm.set(name, str(value))


def together(nodes: list[ET.Element], box: list[float], ident: int) -> ET.Element:
    """A group with some things in it, each as large as it is."""
    node = ET.fromstring(GROUP)
    about, xfrm = node[0][0], node[1][0]
    about.attrib |= {"id": str(ident), "name": f"Group {ident - 1}"}
    x, y, w, h = (str(round(one * EMU)) for one in box)
    for one in xfrm:
        one.attrib |= {"x": x, "y": y} if one.tag in (a("off"), a("chOff")) else {"cx": w, "cy": h}
    node.extend(nodes)
    return node

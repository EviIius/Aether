"""Shapes that are put on a slide, and the colours of those that are there.

A new one looks as the deck has its new shapes: PowerPoint keeps that in the theme when somebody has
"set as default" one of theirs. Otherwise it's in the theme's first accent colour, with words in its
middle that are seen on that; and lines, with an arrow or without, are in that colour, too."""

from __future__ import annotations

import copy
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .colours import contrast
from .drawing import EMU, A, R, Theme, a, fill, local, shapes
from .slide_model import OWN, P, child, p
from .slide_writing import FILLS, drop, solid, within
from .word_dress import put

SPACES = f'xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"'
PLACE = '<a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></a:xfrm>'


def styled(line: int, ground: int, ink: str) -> str:
    accent = '<a:schemeClr val="accent1"/>'
    return (
        f'<p:style><a:lnRef idx="{line}">{accent}</a:lnRef><a:fillRef idx="{ground}">{accent}'
        f'</a:fillRef><a:effectRef idx="0">{accent}</a:effectRef><a:fontRef idx="minor">'
        f'<a:schemeClr val="{ink}"/></a:fontRef></p:style>'
    )


FORM = f"{PLACE}<a:prstGeom><a:avLst/></a:prstGeom>"
RULED = f'<a:ln w="{3 * EMU // 2}"/>'  # One and a half points.
WORDS = (
    '<p:txBody><a:bodyPr rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="ctr"/>'
    '<a:endParaRPr lang="en-US"/></a:p></p:txBody>'
)
HEAD = f"<p:sp {SPACES}><p:nvSpPr><p:cNvPr/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
SHAPE = f"{HEAD}<p:spPr>{FORM}</p:spPr>{styled(0, 1, 'lt1')}{WORDS}</p:sp>"
# One that's only a line, though it isn't called that.
OPEN = f"{HEAD}<p:spPr>{FORM}{RULED}</p:spPr>{styled(1, 0, 'tx1')}{WORDS}</p:sp>"
LINE = (
    f"<p:cxnSp {SPACES}><p:nvCxnSpPr><p:cNvPr/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>"
    f"<p:spPr>{FORM}{RULED}</p:spPr>{styled(1, 0, 'tx1')}</p:cxnSp>"
)
OPENS = {"arc", *(f"{side}{sign}" for side in ("left", "right") for sign in ("Brace", "Bracket"))}
OPENS |= {"bracePair", "bracketPair"}
# What the page calls lines: their outline, which of their ends are arrows, and what PowerPoint
# calls them.
LINES = {
    "line": ("line", (), "Straight Connector"),
    "arrow": ("straightConnector1", ("tailEnd",), "Straight Arrow Connector"),
    "arrows": ("straightConnector1", ("headEnd", "tailEnd"), "Straight Arrow Connector"),
    "elbow": ("bentConnector3", ("tailEnd",), "Connector: Elbow"),
    "curve": ("curvedConnector3", ("tailEnd",), "Connector: Curved"),
}
NAMES = {
    "rect": "Rectangle",
    "roundRect": "Rectangle: Rounded Corners",
    "ellipse": "Oval",
    "triangle": "Isosceles Triangle",
    "diamond": "Diamond",
    "parallelogram": "Parallelogram",
    "hexagon": "Hexagon",
    "can": "Cylinder",
    "homePlate": "Arrow: Pentagon",
    "chevron": "Arrow: Chevron",
    "rightArrow": "Arrow: Right",
    "downArrow": "Arrow: Down",
    "leftRightArrow": "Arrow: Left-Right",
    "star5": "Star: 5 Points",
    "cloud": "Cloud",
    "cube": "Cube",
    "plus": "Cross",
    "rightBrace": "Right Brace",
    "flowChartDocument": "Flowchart: Document",
    "wedgeRoundRectCallout": "Speech Bubble: Rectangle with Corners Rounded",
}
# The order PowerPoint requires in what says how a shape looks, and in what says it of its line.
LOOK = [
    "xfrm", "custGeom", "prstGeom", *FILLS, "ln", "effectLst", "effectDag", "scene3d", "sp3d",
    "extLst",
]  # fmt: skip
RULE = [
    "noFill", "solidFill", "gradFill", "pattFill", "prstDash", "custDash", "round", "bevel",
    "miter", "headEnd", "tailEnd", "extLst",
]  # fmt: skip
WIDEST = 1584  # Points, for the line around something.


def called(form: str) -> str:
    """What PowerPoint would call a new one, before its number."""
    return LINES[form][2] if form in LINES else NAMES.get(form, "Shape")


def made(form: str, theme: Theme) -> ET.Element:
    """A new shape or line, by the name of its outline, without a place yet."""
    outline, ends, _ = LINES.get(form, (form, (), ""))
    if outline not in shapes():
        raise AppError("bad_input", "There's no such shape.", 422)
    ruled = form in LINES or form in OPENS
    node = ET.fromstring(LINE if form in LINES else OPEN if ruled else SHAPE)
    for one in node.iter(a("prstGeom")):
        one.set("prst", outline)
    usual = theme.defaults
    given = usual.find(a("lnDef" if ruled else "spDef")) if usual is not None else None
    props = child(node, "spPr")
    if given is not None:
        usually(node, given)
    if not ruled and (given is None or child(given, "style") is None):
        ground = (fill(props, theme) or {}).get("css") or theme.tone("accent1")
        seen = max(("lt1", "dk1"), key=lambda ink: readable(theme.tone(ink), ground, ink))
        for one in node.iterfind(f"{p('style')}/{a('fontRef')}/{a('schemeClr')}"):
            one.set("val", seen)
    for line in props.findall(a("ln")) if props is not None else ():
        for end in ends:
            put(line, ET.Element(a(end), {"type": "triangle"}), RULE)
    return node


def readable(ink: str, ground: str, name: str) -> float:
    """White words are taken as long as they're seen at all: that's how they look best on a
    colour."""
    if not ground.startswith("#"):
        return 1 if name == "lt1" else 0
    return 99 if name == "lt1" and contrast(ink, ground) > 2.2 else contrast(ink, ground)


def usually(node: ET.Element, given: ET.Element) -> None:
    """Has a new one look as the deck says that they do."""
    props, own = child(node, "spPr"), child(given, "spPr")
    if props is None:
        return
    for one in own if own is not None else ():
        name = local(one)
        # A picture would be one of the theme's.
        if name in LOOK[3:-1] and not any(key.startswith(f"{{{R}}}") for key in keys(one)):
            if name in FILLS:
                drop(props, *FILLS)
            put(props, copy.deepcopy(one), LOOK)
    if props.find(a("ln")) is None and local(node) == "cxnSp":
        put(props, ET.Element(a("ln")), LOOK)
    if (looks := child(given, "style")) is not None:
        was = child(node, "style")
        fresh = copy.deepcopy(looks)
        fresh.tag = p("style")
        if was is not None:
            node[list(node).index(was)] = fresh
    words, body = child(node, "txBody"), child(given, "bodyPr")
    if words is None:
        return
    if body is not None:
        words[0] = copy.deepcopy(body)
    levels = child(given, "lstStyle")
    usual = levels.find(a("defPPr")) if levels is not None else None
    if levels is not None and usual is not None:
        para = words.find(a("p"))
        letters = usual.find(a("defRPr"))
        said = ET.Element(a("pPr"), usual.attrib)
        said.extend(copy.deepcopy(one) for one in usual if one is not letters)
        end = ET.Element(a("endParaRPr"), {"lang": "en-US"})
        if letters is not None:
            end.attrib |= letters.attrib
            end.extend(copy.deepcopy(one) for one in letters)
        if para is not None:
            para[:] = [said, end]


def keys(node: ET.Element) -> set[str]:
    return {key for one in node.iter() for key in one.attrib}


def painted(node: ET.Element, said: dict[str, Any], tones: dict[str, str]) -> None:
    """Gives something another colour (`fill`), or a `line` around it in one, so many points wide
    (`width`); "" is none. `tones` is what the theme calls its colours."""
    props, kind = child(node, "spPr"), local(node)
    if props is None or kind not in OWN or ("fill" in said and kind != "sp"):
        raise AppError("bad_input", "That can only be coloured in PowerPoint.", 422)
    if "fill" in said:
        drop(props, *FILLS)
        put(props, solid(said["fill"], tones), LOOK)
    if "line" not in said and "width" not in said:
        return
    line = props.find(a("ln"))
    if line is None:
        line = ET.Element(a("ln"))
        put(props, line, LOOK)
    if "line" in said:
        drop(line, *FILLS)
        put(line, solid(said["line"], tones), RULE)
    if "width" in said:
        line.set("w", str(round(within(said["width"], 0, WIDEST) * EMU)))

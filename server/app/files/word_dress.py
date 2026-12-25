"""Giving a Word paragraph another look: a style, a side to stand at, a list and a level in it, how
far in it begins, how far apart its lines are, and a line under it. Only what's asked for changes;
what a paragraph then says is no more than what its style and its list don't say already."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .word_looks import LEVELS, NOTHING, Said, Under, paragraph_look, q, val
from .word_usual import Usual, made

Seen = Callable[[], Said]
# The order Word requires inside w:pPr (CT_PPr).
PPR_ORDER = [
    "pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
    "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
    "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
    "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc",
    "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
    "sectPr", "pPrChange",
]  # fmt: skip
# What a paragraph keeps when it's given another style: where it stands, and what ends with it.
STAYS = {q(tag) for tag in ("framePr", "bidi", "jc", "cnfStyle", "divId", "sectPr", "pPrChange")}
SIDES = {"left": "left", "center": "center", "right": "right", "justify": "both"}
TURNED = {"left": "right", "right": "left"}
# What letters can say of their look, by its name in the model.
SAYS = {
    "b": ("b", "bCs"), "i": ("i", "iCs"), "u": ("u",), "s": ("strike", "dstrike"),
    "size": ("sz", "szCs"), "font": ("rFonts",), "color": ("color",),
}  # fmt: skip
# A line across the page: the lower edge of a paragraph that has nothing in it.
RULE = {"val": "single", "sz": "6", "space": "1", "color": "A6A6A6"}
# How an indent on one side is said, in lengths and in letters.
LEFT = ("left", "start", "leftChars", "startChars")
FIRST = ("firstLine", "hanging", "firstLineChars", "hangingChars")


def put(props: ET.Element, element: ET.Element, order: list[str]) -> None:
    """A property where Word's schema wants it, in place of the one there is."""
    for found in props.findall(element.tag):
        props.remove(found)
    names = [child.tag.rpartition("}")[2] for child in props]
    rank = order.index(element.tag.rpartition("}")[2])
    at = next(
        (n for n, name in enumerate(names) if name not in order or order.index(name) > rank),
        len(names),
    )
    props.insert(at, element)


def properties(node: ET.Element) -> ET.Element:
    """A paragraph's own, which come first in it."""
    props = node.find(q("pPr"))
    if props is None:
        props = ET.Element(q("pPr"))
        node.insert(0, props)
    return props


def dress(node: ET.Element, look: dict[str, Any], usual: Usual, under: Under = NOTHING) -> None:
    """`under` is what the table it stands in says of it, before all else."""
    props = properties(node)

    def seen() -> Said:
        """How it looks as it is now."""
        styles = usual.styles
        ident = styles.known(val(props.find(q("pStyle"))))
        said = paragraph_look(props, styles.theme)
        return styles.lists.under(styles.look(ident, under).paragraph, said)

    if "style" in look:
        restyle(props, str(look["style"]), usual)
    if "plain" in look:
        unletter(node, look["plain"])
    if "list" in look:
        enlist(props, look["list"], usual, seen)
    if "left" in look or "first" in look:
        indent(props, look, seen)
    if "line" in look:
        apart(props, look["line"], seen)
    if "align" in look:
        turn(props, str(look["align"]), seen)
    if "rule" in look:
        for edges in props.findall(q("pBdr")):
            props.remove(edges)
        if look["rule"]:
            edges = made("pBdr")
            edges.append(made("bottom", **RULE))
            put(props, edges, PPR_ORDER)
    if not len(props):
        node.remove(props)


def unletter(node: ET.Element, names: object) -> None:
    """Has the letters of a paragraph say nothing more of some of their look. Those of links and
    of what stands in it keep theirs."""
    if not isinstance(names, list | tuple) or any(name not in SAYS for name in names):
        raise AppError("bad_input", "Letters can't look like that.", 422)
    said = {q(tag) for name in names for tag in SAYS[name]}
    for props in [props for run in runs_of(node) for props in run.findall(q("rPr"))]:
        for found in [child for child in props if child.tag in said]:
            props.remove(found)


def runs_of(node: ET.Element) -> Iterator[ET.Element]:
    for child in node:
        if child.tag == q("r"):
            yield child
        elif child.tag not in (q("pPr"), q("hyperlink")):
            yield from runs_of(child)


def restyle(props: ET.Element, ident: str, usual: Usual) -> None:
    """Another style, and nothing more of what the paragraph said of its own look, but the side it
    stands at."""
    plain = ident == usual.styles.usual
    if not plain and not usual.style(ident):
        raise AppError("bad_input", "That style isn't in this document.", 422)
    for child in list(props):
        if child.tag not in STAYS:
            props.remove(child)
    if not plain:
        put(props, made("pStyle", val=ident), PPR_ORDER)


def enlist(props: ET.Element, asked: object, usual: Usual, seen: Seen) -> None:
    """Into a list, at a level of it, or out of the one it's in."""
    styles = usual.styles
    for found in props.findall(q("numPr")):
        props.remove(found)
    unsaid(props, LEFT + FIRST)
    if asked is None:
        if seen().get("list"):  # Its style has one.
            put(props, listed_in("0"), PPR_ORDER)
        return
    if not (isinstance(asked, list | tuple) and len(asked) == 2 and isinstance(asked[1], int)):
        raise AppError("bad_input", "That isn't a list.", 422)
    ident, level = usual.listed(str(asked[0])), asked[1]
    if ident not in styles.lists.levels or not 0 <= level < LEVELS:
        raise AppError("bad_input", "That list isn't in this document.", 422)
    put(props, listed_in(ident, level), PPR_ORDER)


def listed_in(ident: str, level: int | None = None) -> ET.Element:
    found = ET.Element(q("numPr"))
    if level is not None:
        found.append(made("ilvl", val=str(level)))
    found.append(made("numId", val=ident))
    return found


def unsaid(props: ET.Element, names: tuple[str, ...]) -> None:
    """Has a paragraph say nothing of its own of some indents."""
    for indents in props.findall(q("ind")):
        for name in names:
            indents.attrib.pop(q(name), None)
        if not indents.attrib:
            props.remove(indents)


def indent(props: ET.Element, look: dict[str, Any], seen: Seen) -> None:
    """How far in its lines begin, and its first one from there. In points."""
    for key, names in (("left", LEFT), ("first", FIRST)):
        if key not in look:
            continue
        asked = max(-1500.0, min(1500.0, float(look[key])))
        unsaid(props, names)
        if abs(seen().get(key, 0.0) - asked) < 0.06:
            continue
        indents = props.find(q("ind"))
        if indents is None:
            indents = made("ind")
            put(props, indents, PPR_ORDER)
        name = "left" if key == "left" else "hanging" if asked < 0 else "firstLine"
        indents.set(q(name), str(round((asked if key == "left" else abs(asked)) * 20)))


def apart(props: ET.Element, asked: object, seen: Seen) -> None:
    """How far apart its lines are, against how far they are by themselves."""
    if not isinstance(asked, int | float) or not 0.5 <= asked <= 5:
        raise AppError("bad_input", "Lines can't be that far apart.", 422)
    room = props.find(q("spacing"))
    if room is not None:
        for name in ("line", "lineRule"):
            room.attrib.pop(q(name), None)
        if not room.attrib:
            props.remove(room)
    look = seen()
    if abs(look.get("line", 1) - asked) < 0.005 and not look.get("leading"):
        return
    if (room := props.find(q("spacing"))) is None:
        room = made("spacing")
        put(props, room, PPR_ORDER)
    room.set(q("line"), str(round(asked * 240)))
    room.set(q("lineRule"), "auto")


def turn(props: ET.Element, side: str, seen: Seen) -> None:
    """The side it stands at, as it's seen: for text from right to left, Word has it the other way
    round."""
    if side not in SIDES:
        raise AppError("bad_input", "Paragraphs can't stand there.", 422)
    for found in props.findall(q("jc")):
        props.remove(found)
    look = seen()
    if look.get("rtl"):
        side = TURNED.get(side, side)
    if (look.get("align") or "left") != side:
        put(props, made("jc", val=SIDES[side]), PPR_ORDER)

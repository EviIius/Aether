"""Giving a Word paragraph another look: a style, a side to stand at, a list and a level in it, or
how far in it begins. Only what's asked for changes; what a paragraph then says is no more than
what its style and its list don't say already."""

from __future__ import annotations

from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .word_looks import LEVELS, Said, Styles, paragraph_look, q, val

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


def made(tag: str, **said: str) -> ET.Element:
    """A property of Word's, with what it says."""
    element = ET.Element(q(tag))
    for key, value in said.items():
        element.set(q(key), value)
    return element


def properties(node: ET.Element) -> ET.Element:
    """A paragraph's own, which come first in it."""
    props = node.find(q("pPr"))
    if props is None:
        props = ET.Element(q("pPr"))
        node.insert(0, props)
    return props


def dress(node: ET.Element, look: dict[str, Any], styles: Styles) -> None:
    props = properties(node)
    if "style" in look:
        restyle(props, str(look["style"]), styles)
    if "list" in look:
        enlist(props, look["list"], styles)
    if "left" in look or "first" in look:
        indent(props, look, styles)
    if "align" in look:
        turn(props, str(look["align"]), styles)
    if not len(props):
        node.remove(props)


def seen(props: ET.Element, styles: Styles) -> Said:
    """How a paragraph with these properties looks."""
    ident = styles.known(val(props.find(q("pStyle"))))
    return styles.lists.under(styles.look(ident).paragraph, paragraph_look(props, styles.theme))


def restyle(props: ET.Element, ident: str, styles: Styles) -> None:
    """Another style, and nothing more of what the paragraph said of its own look, but the side it
    stands at."""
    if ident != styles.usual and ident not in styles.by_id:
        raise AppError("bad_input", "That style isn't in this document.", 422)
    for child in list(props):
        if child.tag not in STAYS:
            props.remove(child)
    if ident != styles.usual:
        put(props, made("pStyle", val=ident), PPR_ORDER)


def enlist(props: ET.Element, asked: object, styles: Styles) -> None:
    """Into a list, at a level of it, or out of the one it's in."""
    for found in props.findall(q("numPr")):
        props.remove(found)
    unsaid(props, LEFT + FIRST)
    if asked is None:
        if seen(props, styles).get("list"):  # Its style has one.
            put(props, listed_in("0"), PPR_ORDER)
        return
    if not (isinstance(asked, list | tuple) and len(asked) == 2 and isinstance(asked[1], int)):
        raise AppError("bad_input", "That isn't a list.", 422)
    ident, level = str(asked[0]), asked[1]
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


def indent(props: ET.Element, look: dict[str, Any], styles: Styles) -> None:
    """How far in its lines begin, and its first one from there. In points."""
    for key, names in (("left", LEFT), ("first", FIRST)):
        if key not in look:
            continue
        asked = max(-1500.0, min(1500.0, float(look[key])))
        unsaid(props, names)
        if abs(seen(props, styles).get(key, 0.0) - asked) < 0.06:
            continue
        indents = props.find(q("ind"))
        if indents is None:
            indents = made("ind")
            put(props, indents, PPR_ORDER)
        name = "left" if key == "left" else "hanging" if asked < 0 else "firstLine"
        indents.set(q(name), str(round((asked if key == "left" else abs(asked)) * 20)))


def turn(props: ET.Element, side: str, styles: Styles) -> None:
    """The side it stands at, as it's seen: for text from right to left, Word has it the other way
    round."""
    if side not in SIDES:
        raise AppError("bad_input", "Paragraphs can't stand there.", 422)
    for found in props.findall(q("jc")):
        props.remove(found)
    look = seen(props, styles)
    if look.get("rtl"):
        side = TURNED.get(side, side)
    if (look.get("align") or "left") != side:
        put(props, made("jc", val=SIDES[side]), PPR_ORDER)

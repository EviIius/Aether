"""Equations of a Word document, as MathML: a tag, its attributes and what's in it, or words."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree as ET

from .drawing import local

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
Tree = list[Any]
PIECES = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]|\s+|.", re.S)
# Signs that lie on a letter, by themselves.
ALONE = {
    "\u0300": "`", "\u0301": "\u00b4", "\u0302": "^", "\u0303": "~", "\u0304": "\u00af",
    "\u0305": "\u00af", "\u0306": "\u02d8", "\u0307": "\u02d9", "\u0308": "\u00a8",
    "\u030c": "\u02c7", "\u20d6": "\u2190", "\u20d7": "\u2192", "\u20e1": "\u2194",
}  # fmt: skip
DOUBLE = {"C": "\u2102", "H": "\u210d", "N": "\u2115", "P": "\u2119", "Q": "\u211a",
          "R": "\u211d", "Z": "\u2124"}  # fmt: skip


def m(tag: str) -> str:
    return f"{{{M}}}{tag}"


def equation(node: ET.Element) -> Tree:
    """One m:oMath."""
    return ["math", {}, *inside(node)]


def words(node: ET.Element) -> str:
    """The same without its shape, for whoever only reads."""
    return "".join(one.text or "" for one in node.iter(m("t")))


def said(node: ET.Element | None, props: str, tag: str, usual: str = "") -> str:
    held = node.find(f"{m(props)}/{m(tag)}") if node is not None else None
    return usual if held is None else held.get(m("val")) or ""


def told(node: ET.Element, props: str, tag: str) -> bool:
    held = node.find(f"{m(props)}/{m(tag)}")
    return held is not None and (held.get(m("val")) or "1") in ("1", "on", "true")


def inside(node: ET.Element | None) -> list[Tree]:
    out: list[Tree] = []
    for one in node if node is not None else ():
        name = local(one)
        if one.tag == m("r"):
            out += letters(one)
        elif one.tag.startswith(f"{{{M}}}") and name in SHAPES:
            out.append(SHAPES[name](one))
        elif name in ("ins", "moveTo", "smartTag", "sdt", "sdtContent", "customXml"):
            out += inside(one)
    return out


def group(node: ET.Element | None) -> Tree:
    held = inside(node)
    return held[0] if len(held) == 1 else ["mrow", {}, *held]


def part(node: ET.Element, tag: str) -> Tree:
    return group(node.find(m(tag)))


def sign(text: str, **attributes: str) -> Tree:
    return ["mo", attributes, text]


def letters(node: ET.Element) -> list[Tree]:
    text = "".join(one.text or "" for one in node.findall(m("t")))
    style = said(node, "rPr", "sty", "i")
    look = {"style": "font-weight:bold"} if style in ("b", "bi") else {}
    if told(node, "rPr", "nor"):
        return [["mtext", look, text]]
    script = said(node, "rPr", "scr")
    out: list[Tree] = []
    for piece in PIECES.findall(text):
        if piece.isspace():
            out.append(["mtext", {}, "\u00a0" * len(piece)])
        elif piece[0].isdigit():
            out.append(["mn", look, piece])
        elif not piece.isalpha():
            out.append(["mo", look, piece])
        elif script == "double-struck":
            out.append(["mi", look, DOUBLE.get(piece, piece)])
        elif style in ("p", "b"):  # Upright letters are a name together, like sin.
            last = out[-1] if out else None
            if last and last[0] == "mi":
                last[2] += piece
            else:
                out.append(["mi", {**look, "mathvariant": "normal"}, piece])
        else:
            out.append(["mi", look, piece])
    return out


def fraction(node: ET.Element) -> Tree:
    over, under = part(node, "num"), part(node, "den")
    kind = said(node, "fPr", "type", "bar")
    if kind in ("lin", "skw"):
        return ["mrow", {}, over, sign("/"), under]
    return ["mfrac", {"linethickness": "0"} if kind == "noBar" else {}, over, under]


def root(node: ET.Element) -> Tree:
    held = part(node, "e")
    if told(node, "radPr", "degHide") or not inside(node.find(m("deg"))):
        return ["msqrt", {}, held]
    return ["mroot", {}, held, part(node, "deg")]


def large(node: ET.Element) -> Tree:
    """A sum, a product, an integral, with its limits."""
    mark = said(node, "naryPr", "chr", "\u222b")
    under = said(node, "naryPr", "limLoc", "subSup" if mark in "\u222b\u222c\u222d\u222e" else "")
    beside = under == "subSup"
    low, high = not told(node, "naryPr", "subHide"), not told(node, "naryPr", "supHide")
    made = sign(mark, largeop="true", movablelimits="false")
    limits = [part(node, "sub")] * low + [part(node, "sup")] * high
    if limits:
        kinds = ("msubsup", "msub", "msup") if beside else ("munderover", "munder", "mover")
        made = [kinds[0 if low and high else 1 if low else 2], {}, made, *limits]
    return ["mrow", {}, made, part(node, "e")]


def fenced(node: ET.Element) -> Tree:
    first, last = said(node, "dPr", "begChr", "("), said(node, "dPr", "endChr", ")")
    between = said(node, "dPr", "sepChr", "|")
    out: list[Tree] = []
    for one in node.findall(m("e")):
        out += [sign(between)] * bool(out and between) + [group(one)]
    return [
        "mrow", {},
        *([sign(first, stretchy="true", form="prefix")] if first else []),
        *out,
        *([sign(last, stretchy="true", form="postfix")] if last else []),
    ]  # fmt: skip


def accented(node: ET.Element) -> Tree:
    mark = said(node, "accPr", "chr", "\u0302")
    return ["mover", {"accent": "true"}, part(node, "e"), sign(ALONE.get(mark, mark))]


def barred(node: ET.Element) -> Tree:
    if said(node, "barPr", "pos", "bot") == "top":
        return ["mover", {"accent": "true"}, part(node, "e"), sign("\u00af", stretchy="true")]
    return ["munder", {}, part(node, "e"), sign("_", stretchy="true")]


def braced(node: ET.Element) -> Tree:
    mark = sign(said(node, "groupChrPr", "chr", "\u23df"), stretchy="true")
    tag = "mover" if said(node, "groupChrPr", "pos", "bot") == "top" else "munder"
    return [tag, {}, part(node, "e"), mark]


def table(rows: list[list[ET.Element]], **attributes: str) -> Tree:
    made = [["mtr", {}, *[["mtd", {}, group(cell)] for cell in row]] for row in rows]
    return ["mtable", attributes, *made]


SHAPES: dict[str, Callable[[ET.Element], Tree]] = {
    "f": fraction,
    "rad": root,
    "nary": large,
    "d": fenced,
    "acc": accented,
    "bar": barred,
    "groupChr": braced,
    "sSup": lambda one: ["msup", {}, part(one, "e"), part(one, "sup")],
    "sSub": lambda one: ["msub", {}, part(one, "e"), part(one, "sub")],
    "sSubSup": lambda one: ["msubsup", {}, *(part(one, tag) for tag in ("e", "sub", "sup"))],
    "sPre": lambda one: [
        "mmultiscripts", {}, part(one, "e"), ["mprescripts", {}], part(one, "sub"),
        part(one, "sup"),
    ],
    "func": lambda one: [
        "mrow", {}, part(one, "fName"), sign("\u2061"), ["mspace", {"width": "0.17em"}],
        part(one, "e"),
    ],
    "limLow": lambda one: ["munder", {}, part(one, "e"), part(one, "lim")],
    "limUpp": lambda one: ["mover", {}, part(one, "e"), part(one, "lim")],
    "box": lambda one: part(one, "e"),
    "borderBox": lambda one: ["mrow", {"style": "border:1px solid;padding:0.15em"},
                              part(one, "e")],
    "phant": lambda one: part(one, "e") if said(one, "phantPr", "show", "1") in ("1", "on", "true")
    else ["mphantom", {}, part(one, "e")],
    "m": lambda one: table([row.findall(m("e")) for row in one.findall(m("mr"))]),
    "eqArr": lambda one: table([[row] for row in one.findall(m("e"))], displaystyle="true"),
}  # fmt: skip

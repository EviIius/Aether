"""A copy of something on a slide. For each place a layout has there's one placeholder, so what's
copied of one is a shape like any other: how it looks, which it has from its layout, its master and
the deck, it says itself."""

from __future__ import annotations

import copy
from xml.etree import ElementTree as ET

from .drawing import A, R, a, local
from .slide_model import FITS, Layer, Reader, child, holder, kind_of, listed, p
from .slide_writing import FILLS, LETTERS, PARAGRAPH, drop
from .word_dress import put

FORM = [
    "xfrm", "custGeom", "prstGeom", *FILLS, "ln", "effectLst", "effectDag", "scene3d", "sp3d",
    "extLst",
]  # fmt: skip
# Of these one has the say, whichever it is.
ONE = (
    ("custGeom", "prstGeom"),
    FILLS,
    ("effectLst", "effectDag"),
    ("buClrTx", "buClr"),
    ("buSzTx", "buSzPct", "buSzPts"),
    ("buFontTx", "buFont"),
    ("buNone", "buAutoNum", "buChar", "buBlip"),
    ("uLnTx", "uLn"),
    ("uFillTx", "uFill"),
)
RECT = f'<a:prstGeom xmlns:a="{A}" prst="rect"><a:avLst/></a:prstGeom>'
# Nothing, said aloud: where a plain text would say something and a placeholder doesn't.
NOTHING = (
    f'<a:pPr xmlns:a="{A}" marL="0" indent="0" algn="l" rtl="0">'
    '<a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="0"/></a:spcBef>'
    '<a:spcAft><a:spcPts val="0"/></a:spcAft><a:buNone/>'
    '<a:defRPr sz="1800" b="0" i="0" u="none" strike="noStrike" cap="none" spc="0" baseline="0">'
    '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/></a:defRPr>'
    "</a:pPr>"
)


def group(name: str) -> tuple[str, ...]:
    return next((names for names in ONE if name in names), (name,))


def lay(over: ET.Element, props: ET.Element, order: list[str]) -> None:
    """Has properties say what others say over them."""
    props.attrib |= over.attrib
    for one in over:
        own = props.find(one.tag) if local(one) == "defRPr" else None
        if own is not None:
            lay(one, own, LETTERS)
        elif local(one) in order:
            drop(props, *group(local(one)))
            put(props, copy.deepcopy(one), order)


def silent(plain: list[ET.Element]) -> ET.Element:
    """Nothing, in all that a plain text says at a level."""
    found = ET.fromstring(NOTHING)
    said = [one.find(a("defRPr")) for one in plain]
    for props, sources in ((found, plain), (found[-1], [one for one in said if one is not None])):
        for key in list(props.attrib):
            if not any(key in one.attrib for one in sources):
                del props.attrib[key]
        for one in list(props):
            if not any(
                child(source, name) is not None for source in sources for name in group(local(one))
            ):
                props.remove(one)
    return found


def styled(reader: Reader, layer: Layer, node: ET.Element, fresh: ET.Element) -> None:
    """Has a text say how each of its levels looks."""
    words, seat = child(fresh, "txBody"), holder(node)
    if words is None or seat is None:
        return
    styles = child(words, "lstStyle")
    if styles is None:
        styles = ET.Element(a("lstStyle"))
        words.insert(1, styles)
    letters = child(child(fresh, "style"), "fontRef")
    sources = reader.sources(layer, node, kind_of(seat))
    plain = reader.sources(layer, None, "")
    first = next((n for n, one in enumerate(styles) if local(one) != "defPPr"), len(styles))
    for number in range(1, 10):
        tag = a(f"lvl{number}pPr")
        level = silent([one for source in plain if (one := source.find(tag)) is not None])
        level.tag = tag
        for source in sources:
            if (said := source.find(tag)) is not None:
                lay(said, level, PARAGRAPH)
        own, run = styles.find(tag), level.find(a("defRPr"))
        if letters is not None and run is not None:  # The shape's style is nearer than those.
            drop(run, *(FILLS if len(letters) else ()))
            drop(run, *(("latin",) if letters.get("idx") in ("major", "minor") else ()))
        if own is not None:
            lay(own, level, PARAGRAPH)
            styles.remove(own)
        styles.insert(first + number - 1, level)


def freed(reader: Reader, layer: Layer, node: ET.Element, fresh: ET.Element) -> None:
    """Makes a shape of a copy of a placeholder. Where it is, it says already."""
    above = [one for _, one in reader.inherited(layer, holder(node))]
    styled(reader, layer, node, fresh)
    for props in fresh[0]:
        for one in list(props):
            if one.tag == p("ph"):
                props.remove(one)
            elif local(one).endswith("Locks"):
                one.attrib.pop("noGrp", None)
                if not one.attrib and not len(one):
                    props.remove(one)
    shape, body = child(fresh, "spPr"), child(child(fresh, "txBody"), "bodyPr")
    if local(fresh) != "sp" or shape is None:
        return
    bare = child(fresh, "style") is None
    for one in above:
        for found in listed(child(one, "spPr")):
            name = local(found)
            if name not in FORM[1:-1] or any(child(shape, tag) is not None for tag in group(name)):
                continue
            # A picture it's filled with is in another part than this.
            if bare and not any(
                key.startswith(f"{{{R}}}") for own in found.iter() for key in own.attrib
            ):
                put(shape, copy.deepcopy(found), FORM)
    if all(child(shape, name) is None for name in ONE[0]):
        put(shape, ET.fromstring(RECT), FORM)
    for one in above:
        said = child(child(one, "txBody"), "bodyPr")
        if body is None or said is None:
            continue
        for key, value in said.attrib.items():
            body.attrib.setdefault(key, value)
        fits = next((own for own in said if local(own) in FITS), None)
        if fits is not None and not any(local(own) in FITS for own in body):
            body.insert(int(child(body, "prstTxWarp") is not None), copy.deepcopy(fits))

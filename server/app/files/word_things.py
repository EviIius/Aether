"""What stands or floats among a Word document's words: pictures, shapes and text boxes, charts and
diagrams. They're read as a slide's are (slide_model.py). What Word drew before 2010 (VML) is put
into the same words first."""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Callable
from contextlib import suppress
from typing import Any
from xml.etree import ElementTree as ET

from .drawing import EMU, A, R, Theme, a, hexed, local, number, preset
from .ooxml import Package
from .slide_frames import as_is
from .slide_model import MC, Layer, P, Place, Reader, Walk, child, p
from .word_looks import KINDS, q

WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
VML = "urn:schemas-microsoft-com:vml"
OFFICE = "urn:schemas-microsoft-com:office:office"
IMAGE = KINDS + "image"
NEWER = {"wps", "wpg", "wpc", "wp14", "w14", "a14", "w15", "wp15", "wpi"}  # Kinds Aether knows.
# Letters in a shape have a look of their own, so a deck's defaults never show.
PLAIN = f'<p:presentation xmlns:p="{P}" xmlns:a="{A}"/>'
Rels = dict[str, tuple[str, str, bool]]
Words = Callable[[ET.Element], list[dict[str, Any]]]


def wp(tag: str) -> str:
    return f"{{{WP}}}{tag}"


def v(tag: str) -> str:
    return f"{{{VML}}}{tag}"


def current(node: ET.Element) -> list[ET.Element]:
    """Of something said in several ways, the newest that Aether knows."""
    for one in node.findall(f"{{{MC}}}Choice"):
        if set((one.get("Requires") or "").split()) <= NEWER:
            return list(one)
    other = node.find(f"{{{MC}}}Fallback")
    return list(other) if other is not None else []


class Drawn(Walk):
    """The shapes of one drawing. What's written in them are paragraphs of the document's kind."""

    words: Words

    def text(
        self,
        shape: dict[str, Any],
        places: list[Place],
        seat: str,
        room: tuple[float, float, float, float],
    ) -> None:
        super().text(shape, places, seat, room)
        held = child(places[0][1], "txbx")
        content = held.find(q("txbxContent")) if held is not None else None
        if content is not None and (blocks := self.words(content)):
            shape["blocks"] = blocks
            body = child(child(places[0][1], "txBody"), "bodyPr")
            if child(body, "spAutoFit") is not None:
                shape["fits"] = True  # As high as its words are.


class Things:
    """The drawings of one part of a document: its body, a header, a note."""

    def __init__(
        self, package: Package, part: str, rels: Rels, theme: Theme, reader: Reader, words: Words
    ) -> None:
        self.package, self.rels, self.theme, self.reader = package, rels, theme, reader
        self.words = words
        self.layer = Layer(part, ET.Element("part"), rels, None, theme)
        # The page it's on: its width and its height, whole and between the margins.
        self.page = (612.0, 468.0), (792.0, 648.0)

    def read(self, node: ET.Element) -> list[dict[str, Any]]:
        """The things in a run's drawing, picture or object: each with its size and its shapes,
        and where it's put when it floats."""
        return self.found(copy.deepcopy(node))  # It's put into other words, and stays as it was.

    def found(self, node: ET.Element) -> list[dict[str, Any]]:
        name = local(node)
        found: list[dict[str, Any]] = []
        if name == "AlternateContent":
            for one in current(node):
                found += self.found(one)
        elif name == "drawing":
            for one in node:
                with suppress(ValueError, KeyError, IndexError, ZeroDivisionError):
                    if local(one) in ("inline", "anchor") and (thing := self.newer(one)):
                        found.append(thing)
        elif name in ("pict", "object"):
            with suppress(ValueError, KeyError, IndexError, ZeroDivisionError):
                found += older(node, self)
        return found

    def newer(self, node: ET.Element) -> dict[str, Any] | None:
        size, data = node.find(wp("extent")), child(child(node, "graphic"), "graphicData")
        about = node.find(wp("docPr"))
        if data is None or (about is not None and about.get("hidden") in ("1", "true")):
            return None
        w, h = (
            max(number(size.get(side) if size is not None else None) / EMU, 0.0)
            for side in ("cx", "cy")
        )
        w, h = self.shared(node, "H", w), self.shared(node, "V", h)
        shapes = self.shapes(data, w, h)
        kind = (data.get("uri") or "").rsplit("/", 1)[-1]
        if not shapes and kind == "picture":  # One no page can show, or that's kept elsewhere.
            shapes = [{"type": "other", "x": 0, "y": 0, "w": w, "h": h, "label": "Picture"}]
        said = about.get("descr") if about is not None else ""
        if said and len(shapes) == 1 and shapes[0]["type"] == "picture":
            shapes[0].setdefault("alt", said[:400])
        found = {"w": round(w, 1), "h": round(h, 1), "shapes": shapes, **anchored(node)}
        if "at" not in found and kind == "picture" and [s["type"] for s in shapes] == ["picture"]:
            found["sizes"] = True  # It can be made larger or smaller here.
        return found

    def shared(self, node: ET.Element, way: str, said: float) -> float:
        """A width or a height that's a share of the page's, or of the room between its margins."""
        held = child(node, f"sizeRel{way}")
        share_ = (
            number(next((one.text for one in held if one.text), None)) if held is not None else 0
        )
        if held is None or share_ <= 0:
            return said
        whole, inside = self.page[way == "V"]
        return share_ / 100_000 * (whole if held.get("relativeFrom") == "page" else inside)

    def walk(self) -> Drawn:
        walk = Drawn(self.reader, self.layer, self.theme, 0)
        walk.words = self.words
        return walk

    def shapes(self, data: ET.Element, w: float, h: float) -> list[dict[str, Any]]:
        walk = self.walk()
        held = [adapted(one) for one in data if local(one) in SHAPES]
        if held:
            for one in held:
                if local(one) != "canvas":
                    put(one, w, h)
            walk.tree(part for one in held for part in (one if local(one) == "canvas" else [one]))
        else:
            frame = ET.Element(p("graphicFrame"))
            xfrm = ET.SubElement(frame, a("xfrm"))
            ET.SubElement(xfrm, a("off"), x="0", y="0")
            ET.SubElement(xfrm, a("ext"), cx=str(round(w * EMU)), cy=str(round(h * EMU)))
            graphic = ET.SubElement(frame, a("graphic"))
            graphic.append(data)
            walk.framed(frame, as_is)
        return [shape for shape in walk.shapes if seen(shape)]


SHAPES = ("wsp", "wgp", "wpc", "pic", "lockedCanvas")


def seen(shape: dict[str, Any]) -> bool:
    """Something to see: not an empty box without ground or line."""
    if shape["type"] != "text":
        return True
    said = "blocks" in shape or any(one.get("runs") for one in shape.get("paragraphs", ()))
    return said or any(shape.get(key) for key in ("fill", "line", "image", "gradient"))


def adapted(node: ET.Element) -> ET.Element:
    """A shape of Word's as a slide has it: the same parts, under the names it has there."""
    name = local(node)
    if name in ("wpc", "lockedCanvas"):
        made = ET.Element("canvas")
        made.extend(adapted(one) for one in node if local(one) in INSIDE)
        return made
    if name in ("wgp", "grpSp"):
        made = ET.Element(p("grpSp"))
        for one in node:
            inside = local(one) in INSIDE
            if inside or local(one) == "grpSpPr":
                made.append(adapted(one) if inside else one)
        return made
    if name == "AlternateContent":
        made = ET.Element(p("grpSp"))
        made.extend(adapted(one) for one in current(node) if local(one) in INSIDE)
        return made
    if name not in ("wsp", "sp"):
        return node
    line = any(local(one) == "cNvCnPr" for one in node)
    made = ET.Element(p("cxnSp" if line else "sp"))
    for one in node:
        if local(one) in ("spPr", "style", "txbx", "txBody"):
            made.append(one)
        elif local(one) == "txSp":
            made.extend(part for part in one if local(part) == "txBody")
        elif local(one) == "bodyPr":
            ET.SubElement(made, p("txBody")).append(one)
    return made


INSIDE = ("wsp", "wgp", "grpSp", "pic", "graphicFrame", "sp", "cxnSp", "AlternateContent")


def put(node: ET.Element, w: float, h: float) -> None:
    """Lays a shape over the whole of its drawing, which is what says how large it is."""
    if local(node) == "grpSp":
        xfrm = child(child(node, "grpSpPr"), "xfrm")
    else:
        props = child(node, "spPr")
        if props is None:
            return
        xfrm = child(props, "xfrm")
        if xfrm is None:
            xfrm = ET.Element(a("xfrm"))
            props.insert(0, xfrm)
    if xfrm is None:
        return
    for name, sides in (("off", {"x": 0.0, "y": 0.0}), ("ext", {"cx": w, "cy": h})):
        one = xfrm.find(a(name))
        if one is None:
            one = ET.SubElement(xfrm, a(name))
        for key, value in sides.items():
            one.set(key, str(round(value * EMU)))


# Where things float

WRAPS = {
    "wrapNone": "none", "wrapSquare": "square", "wrapTight": "square", "wrapThrough": "square",
    "wrapTopAndBottom": "above",
}  # fmt: skip


def anchored(node: ET.Element) -> dict[str, Any]:
    """Where a drawing that floats is put, and how the words go around it."""
    if local(node) != "anchor":
        return {}
    at: dict[str, Any] = {"wrap": "none"}
    simple = node.find(wp("simplePos"))
    if node.get("simplePos") in ("1", "true") and simple is not None:
        at |= {"x": number(simple.get("x")) / EMU, "from_x": "page",
               "y": number(simple.get("y")) / EMU, "from_y": "page"}  # fmt: skip
    else:
        for name, axis, usual in (("positionH", "x", "column"), ("positionV", "y", "paragraph")):
            said = child(node, name)
            at[f"from_{axis}"] = (said.get("relativeFrom") if said is not None else "") or usual
            for one in said if said is not None else ():
                if local(one) == "posOffset":
                    at[axis] = round(number(one.text) / EMU, 1)
                elif local(one) == "align":
                    at[f"side_{axis}"] = (one.text or "").strip()
    for one in node:
        if local(one) in WRAPS:
            at["wrap"] = WRAPS[local(one)]
            if one.get("wrapText") in ("left", "right", "largest"):
                at["beside"] = one.get("wrapText")
    pad = [round(number(node.get("dist" + side)) / EMU, 1) for side in "LTRB"]
    if any(pad) and at["wrap"] != "none":
        at["pad"] = pad
    if node.get("behindDoc") in ("1", "true"):
        at["behind"] = True
    at["z"] = int(number(node.get("relativeHeight")))
    return {"at": at}


# What Word drew before 2010

KIND_OF = (  # By Office's own number for a shape.
    "rect rect roundRect ellipse diamond triangle rtTriangle parallelogram trapezoid hexagon "
    "octagon plus star5 rightArrow rightArrow homePlate cube wedgeRoundRectCallout star16 arc "
    "line plaque can donut rect rect rect rect rect rect rect rect straightConnector1 "
    "bentConnector2 bentConnector3 bentConnector4 bentConnector5 curvedConnector2 "
    "curvedConnector3 curvedConnector4 curvedConnector5 callout1 callout2 callout3 "
    "accentCallout1 accentCallout2 accentCallout3 borderCallout1 borderCallout2 borderCallout3 "
    "accentBorderCallout1 accentBorderCallout2 accentBorderCallout3 ribbon ribbon2 chevron "
    "pentagon noSmoking star8 star16 star32 wedgeRectCallout wedgeRoundRectCallout "
    "wedgeEllipseCallout wave foldedCorner leftArrow downArrow upArrow leftRightArrow "
    "upDownArrow irregularSeal1 irregularSeal2 lightningBolt heart rect quadArrow "
    "leftArrowCallout rightArrowCallout upArrowCallout downArrowCallout leftRightArrowCallout "
    "upDownArrowCallout quadArrowCallout bevel leftBracket rightBracket leftBrace rightBrace "
    "leftUpArrow bentUpArrow bentArrow star24 stripedRightArrow notchedRightArrow blockArc "
    "smileyFace verticalScroll horizontalScroll circularArrow circularArrow uturnArrow "
    "curvedRightArrow curvedLeftArrow curvedUpArrow curvedDownArrow cloudCallout ellipseRibbon "
    "ellipseRibbon2 flowChartProcess flowChartDecision flowChartInputOutput "
    "flowChartPredefinedProcess flowChartInternalStorage flowChartDocument "
    "flowChartMultidocument flowChartTerminator flowChartPreparation flowChartManualInput "
    "flowChartManualOperation flowChartConnector flowChartPunchedCard flowChartPunchedTape "
    "flowChartSummingJunction flowChartOr flowChartCollate flowChartSort flowChartExtract "
    "flowChartMerge flowChartOfflineStorage flowChartOnlineStorage flowChartMagneticTape "
    "flowChartMagneticDisk flowChartMagneticDrum flowChartDisplay flowChartDelay"
).split()
LATER = {
    176: "flowChartAlternateProcess", 177: "flowChartOffpageConnector", 182: "leftRightUpArrow",
    183: "sun", 184: "moon", 185: "bracketPair", 186: "bracePair", 187: "star4",
    188: "doubleWave", 202: "rect",
}  # fmt: skip
UNITS = {"in": 72, "cm": 28.3465, "mm": 2.83465, "px": 0.75, "pc": 12, "pi": 12, "pt": 1}
TAGS = ("shape", "rect", "roundrect", "oval", "line", "group", "image", "polyline", "arc")
WRITTEN = range(136, 176)  # Words as a drawing: what WordArt was.


def length(value: str | None, default: float = 0, each: float = 1) -> float:
    """ "1.5pt" in points. Without a unit it's so many of the group's own."""
    found = re.match(r"\s*(-?[\d.]+)\s*(in|cm|mm|px|pc|pi|pt|f)?", value or "")
    if not found or found[1] in (".", "-"):
        return default
    return number(found[1]) * UNITS.get(found[2] or "", each)


def style_of(node: ET.Element) -> dict[str, str]:
    pairs = (one.partition(":") for one in (node.get("style") or "").split(";") if ":" in one)
    return {name.strip().lower(): value.strip() for name, _, value in pairs}


def told(node: ET.Element, name: str, default: bool) -> bool:
    value = node.get(name)
    return default if value is None else value.lower() in ("t", "true", "1", "on")


def thrown(node: ET.Element) -> tuple[float, float]:
    """How far a shape's shadow is from it."""
    said = node.find(v("shadow"))
    if said is None or not told(said, "on", False):
        return 0.0, 0.0
    return pair(said.get("offset") or "2pt,2pt", 1)


def older(node: ET.Element, things: Things) -> list[dict[str, Any]]:
    kinds = {one.get("id") or "": one for one in node.iter(v("shapetype"))}
    found = []
    for one in node:
        if one.tag.startswith(f"{{{VML}}}") and local(one) in TAGS:
            thing = Older(things, kinds).thing(one)
            if thing is not None:
                found.append(thing)
    return found


class Older:
    def __init__(self, things: Things, kinds: dict[str, ET.Element]) -> None:
        self.things, self.kinds = things, kinds

    def thing(self, node: ET.Element) -> dict[str, Any] | None:
        style = style_of(node)
        if style.get("visibility") == "hidden" or style.get("display") == "none":
            return None
        w, h = length(style.get("width")), length(style.get("height"))
        if node.get(f"{{{OFFICE}}}hr") == "t":  # A line across the text, as on a web page.
            share_ = number(node.get(f"{{{OFFICE}}}hrpct"), 0) / 1000 or (0 if w else 1.0)
            rule = {"h": max(h, 0.75), "color": f"#{coloured(node.get('fillcolor') or '#a0a0a0')}"}
            return {"rule": {**rule, **({"share": share_} if share_ else {"w": w})}, "shapes": []}
        if local(node) == "line":
            (x1, y1), (x2, y2) = (pair(node.get(end)) for end in ("from", "to"))
            w, h = abs(x2 - x1), abs(y2 - y1)
        w, h = self.shared(node, style, w, h)
        walk = self.things.walk()
        made = self.made(node, (0.0, 0.0, w, h), 1.0)
        if made is not None:
            walk.tree([made])
        shapes = [shape for shape in walk.shapes if seen(shape)]
        if art := self.art(node, w, h, style):
            shapes = [art]
        if not shapes and node.find(v("imagedata")) is not None:
            shapes = [{"type": "other", "x": 0, "y": 0, "w": w, "h": h, "label": "Picture"}]
        found = {"w": round(w, 1), "h": round(h, 1), "shapes": shapes}
        if style.get("position") in ("absolute", "relative"):
            found |= self.placed(node, style)
            self.shadowed(node, found)
        return found if shapes or (w and h) else None

    def shared(
        self, node: ET.Element, style: dict[str, str], w: float, h: float
    ) -> tuple[float, float]:
        """Sizes that are a share of the page's, with the shape's shadow, or of the room between
        its margins."""
        box, (dx, dy) = node.find(v("textbox")), thrown(node)
        fits = box is not None and style_of(box).get("mso-fit-shape-to-text") == "t"
        sizes = [w, h]
        for at, (way, away) in enumerate((("width", dx), ("height", dy))):
            part = length(style.get(f"mso-{way}-percent")) / 1000
            if part <= 0 or (at and fits):
                continue
            whole, inside = self.things.page[at]
            margin = style.get(f"mso-{way}-relative") == "margin"
            sizes[at] = part * inside if margin else part * whole - abs(away)
        return max(sizes[0], 1.0), max(sizes[1], 1.0)

    def shadowed(self, node: ET.Element, found: dict[str, Any]) -> None:
        """At the side of a page something stands there with its shadow."""
        for axis, away, size, room in zip(
            "xy", thrown(node), (found["w"], found["h"]), self.things.page, strict=True
        ):
            at = found["at"]
            side = at.get(f"side_{axis}")
            if (
                abs(away) < 10
                or at[f"from_{axis}"] != "page"
                or side in (None, "inside", "outside")
            ):
                continue
            free = room[0] - size - abs(away)
            start = {"center": free / 2, "right": free, "bottom": free}.get(side, 0)
            del at[f"side_{axis}"]
            at[axis] = round(start + max(0, -away), 1)

    def number(self, node: ET.Element) -> int:
        """Office's number for the kind of shape."""
        kind = node.get(f"{{{OFFICE}}}spt")
        if kind is None:
            ident = (node.get("type") or "").removeprefix("#")
            held = self.kinds.get(ident)
            kind = held.get(f"{{{OFFICE}}}spt") if held is not None else None
            if kind is None and (found := re.search(r"_t(\d+)$", ident)):
                kind = found[1]
        return int(number(kind, 1))

    def made(
        self, node: ET.Element, box: tuple[float, float, float, float], each: float
    ) -> ET.Element | None:
        """A drawing in the words a slide has for it."""
        style, name = style_of(node), local(node)
        x, y, w, h = box
        group = name == "group"
        made = ET.Element(p("grpSp" if group else "sp"))
        props = ET.SubElement(made, p("grpSpPr" if group else "spPr"))
        turn = length(style.get("rotation"))
        if (style.get("rotation") or "").endswith("fd"):
            turn /= 65_536
        xfrm = ET.SubElement(props, a("xfrm"), rot=str(round(turn * 60_000)))
        for axis, key in (("x", "flipH"), ("y", "flipV")):
            if axis in style.get("flip", ""):
                xfrm.set(key, "1")
        ET.SubElement(xfrm, a("off"), x=emu(x), y=emu(y))
        ET.SubElement(xfrm, a("ext"), cx=emu(w), cy=emu(h))
        if group:
            ox, oy = pair(node.get("coordorigin"), 1)
            wide, tall = pair(node.get("coordsize") or "1000,1000", 1)
            ET.SubElement(xfrm, a("chOff"), x=emu(ox), y=emu(oy))
            ET.SubElement(xfrm, a("chExt"), cx=emu(wide), cy=emu(tall))
            scale = w / wide if wide else 1.0
            for one in node:
                if not one.tag.startswith(f"{{{VML}}}") or local(one) not in TAGS:
                    continue
                inner = style_of(one)
                spot = tuple(length(inner.get(k)) for k in ("left", "top", "width", "height"))
                if local(one) == "line":
                    (x1, y1), (x2, y2) = (pair(one.get(end), 1) for end in ("from", "to"))
                    spot = min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)
                part = self.made(one, spot, scale)  # type: ignore[arg-type]
                if part is not None:
                    made.append(part)
            return made
        held = node.find(v("imagedata"))
        if held is not None and held.get(q("id", R)):
            return self.picture(node, held, xfrm)
        kind = {"rect": 1, "roundrect": 2, "oval": 3, "line": 20, "arc": 19}.get(name)
        kind = self.number(node) if kind is None else kind
        if name == "line":
            (x1, y1), (x2, y2) = (pair(node.get(end), 1) for end in ("from", "to"))
            if x2 < x1:
                xfrm.set("flipH", "1")
            if y2 < y1:
                xfrm.set("flipV", "1")
        form = LATER.get(kind) or (KIND_OF[kind] if kind < len(KIND_OF) else "rect")
        ET.SubElement(ET.SubElement(props, a("prstGeom"), prst=form), a("avLst"))
        flat = kind in (20, 32) or 33 <= kind <= 40
        self.dress(node, props, flat)
        self.shade(node, props)
        self.fill_in(node, made, style)
        return made

    def dress(self, node: ET.Element, props: ET.Element, flat: bool) -> None:
        """The ground and the line of a shape."""
        type_ = self.kinds.get((node.get("type") or "").removeprefix("#"))
        base = type_ if type_ is not None else ET.Element("none")
        fill, stroke = node.find(v("fill")), node.find(v("stroke"))
        filled = told(node, "filled", told(base, "filled", True)) and not flat
        if filled and (fill is None or told(fill, "on", True)):
            opaque = share(fill.get("opacity"), 1) if fill is not None else 1
            paint(props, node.get("fillcolor") or "white", opaque)
        else:
            ET.SubElement(props, a("noFill"))
        width = length(node.get("strokeweight"), 0.75, 1 / EMU)
        line = ET.SubElement(props, a("ln"), w=str(round(width * EMU)))
        if told(node, "stroked", told(base, "stroked", True)) and (
            stroke is None or told(stroke, "on", True)
        ):
            paint(line, node.get("strokecolor") or "black", 1)
            if stroke is not None:
                dash = DASHES.get((stroke.get("dashstyle") or "").lower())
                if dash:
                    ET.SubElement(line, a("prstDash"), val=dash)
                for end, tag in (("startarrow", "headEnd"), ("endarrow", "tailEnd")):
                    kind = ARROWS.get(stroke.get(end) or "")
                    if kind:
                        ET.SubElement(line, a(tag), type=kind)
        else:
            ET.SubElement(line, a("noFill"))

    def shade(self, node: ET.Element, props: ET.Element) -> None:
        """What a shape throws on the page."""
        said = node.find(v("shadow"))
        x, y = thrown(node)
        if said is None or not (x or y):
            return
        away, turn = math.hypot(x, y), math.degrees(math.atan2(y, x)) % 360
        cast = ET.SubElement(ET.SubElement(props, a("effectLst")), a("outerShdw"),
                             dist=emu(away), dir=str(round(turn * 60_000)))  # fmt: skip
        opaque = share(said.get("opacity"), 1)
        one = ET.SubElement(cast, a("srgbClr"), val=coloured(said.get("color") or "gray"))
        if opaque < 1:
            ET.SubElement(one, a("alpha"), val=str(round(opaque * 100_000)))

    def fill_in(self, node: ET.Element, made: ET.Element, style: dict[str, str]) -> None:
        """What's written in a shape."""
        box = node.find(v("textbox"))
        if box is None:
            return
        body = ET.SubElement(ET.SubElement(made, p("txBody")), a("bodyPr"))
        inset = (box.get("inset") or "").split(",")
        for at, side in enumerate(("lIns", "tIns", "rIns", "bIns")):
            said = inset[at] if at < len(inset) else ""
            body.set(side, emu(length(said, (7.2, 3.6)[at % 2])))
        if style_of(box).get("mso-fit-shape-to-text") == "t":
            ET.SubElement(body, a("spAutoFit"))
        anchor = style.get("v-text-anchor", "")
        body.set("anchor", {"middle": "ctr", "bottom": "b"}.get(anchor.split("-")[0], "t"))
        if "vertical" in style_of(box).get("layout-flow", ""):
            upward = style_of(box).get("mso-layout-flow-alt") == "bottom-to-top"
            body.set("vert", "vert270" if upward else "vert")
        held = ET.SubElement(made, "txbx")
        held.extend(box.findall(q("txbxContent")))

    def picture(self, node: ET.Element, held: ET.Element, xfrm: ET.Element) -> ET.Element:
        made = ET.Element(p("pic"))
        blip = ET.SubElement(made, p("blipFill"))
        image = ET.SubElement(blip, a("blip"), {q("embed", R): held.get(q("id", R)) or ""})
        cut = {
            side: str(round(100_000 * share(held.get(name), 0)))
            for side, name in zip("ltrb", CROPS, strict=True)
        }
        if any(one != "0" for one in cut.values()):
            ET.SubElement(blip, a("srcRect"), cut)
        if held.get("gain") and held.get("blacklevel"):  # Washed out, to lie under the words.
            ET.SubElement(image, a("alphaModFix"), amt="35000")
        props = ET.SubElement(made, p("spPr"))
        props.append(xfrm)
        ET.SubElement(ET.SubElement(props, a("prstGeom"), prst="rect"), a("avLst"))
        if told(node, "stroked", False):
            width = length(node.get("strokeweight"), 0.75, 1 / EMU)
            line = ET.SubElement(props, a("ln"), w=str(round(width * EMU)))
            paint(line, node.get("strokecolor") or "black", 1)
        said = held.get(f"{{{OFFICE}}}title") or node.get("alt")
        if said:
            ET.SubElement(ET.SubElement(made, p("nvPicPr")), p("cNvPr"), descr=said)
        return made

    def art(
        self, node: ET.Element, w: float, h: float, style: dict[str, str]
    ) -> dict[str, Any] | None:
        """Words drawn to fill their box, as those that lie across a page behind its text."""
        path = node.find(v("textpath"))
        if path is None or self.number(node) not in WRITTEN or not path.get("string"):
            return None
        said, fill = style_of(path), node.find(v("fill"))
        colour = coloured(node.get("fillcolor") or "black")
        found: dict[str, Any] = {
            "type": "art", "x": 0, "y": 0, "w": round(w, 1), "h": round(h, 1),
            "rotate": round(length(style.get("rotation")), 1), "text": path.get("string") or "",
            "fill": f"#{colour}", "fixed": True,
        }  # fmt: skip
        if font := said.get("font-family", "").strip("\"'"):
            found["font"] = font
        if "bold" in said.get("font-weight", ""):
            found["bold"] = True
        opacity = share(fill.get("opacity"), 1) if fill is not None else 1
        if opacity < 1:
            found["opacity"] = round(opacity, 3)
        return found

    def placed(self, node: ET.Element, style: dict[str, str]) -> dict[str, Any]:
        at: dict[str, Any] = {"wrap": "none"}
        start = pair(node.get("from")) if local(node) == "line" else (0.0, 0.0)
        end = pair(node.get("to")) if local(node) == "line" else (0.0, 0.0)
        for axis, name, edge, across, usual in (
            ("x", "horizontal", "left", 0, "column"),
            ("y", "vertical", "top", 1, "paragraph"),
        ):
            about = style.get(f"mso-position-{name}-relative", "text").replace("-area", "")
            about = {"text": usual, "char": "column", "line": "line"}.get(about, about)
            at[f"from_{axis}"] = about
            side = style.get(f"mso-position-{name}", "absolute")
            if side != "absolute":
                at[f"side_{axis}"] = side
            else:
                away = length(style.get(f"margin-{edge}")) + length(style.get(edge))
                at[axis] = round(away + min(start[across], end[across]), 1)
        wrap = next((one for one in node if local(one) == "wrap"), None)
        if wrap is not None:
            kind = wrap.get("type") or "none"
            at["wrap"] = {"topAndBottom": "above", "none": "none"}.get(kind, "square")
            if wrap.get("side") in ("left", "right", "largest"):
                at["beside"] = wrap.get("side")
            at["pad"] = [
                round(length(style.get(f"mso-wrap-distance-{side}"), usual), 1)
                for side, usual in (("left", 9), ("top", 0), ("right", 9), ("bottom", 0))
            ]
        level = int(number(style.get("z-index")))
        if level < 0:
            at["behind"] = True
        at["z"] = level
        return {"at": at}


CROPS = ("cropleft", "croptop", "cropright", "cropbottom")
DASHES = {
    "dash": "dash", "1 1": "sysDot", "dot": "dot", "shortdash": "sysDash", "shortdot": "sysDot",
    "dashdot": "dashDot", "longdash": "lgDash", "longdashdot": "lgDashDot",
    "longdashdotdot": "lgDashDotDot", "shortdashdot": "sysDashDot",
    "shortdashdotdot": "sysDashDotDot",
}  # fmt: skip
ARROWS = {
    "block": "triangle", "classic": "stealth", "oval": "oval", "diamond": "diamond",
    "open": "arrow",
}  # fmt: skip


def emu(points: float) -> str:
    return str(round(points * EMU))


def pair(value: str | None, each: float = 0.75) -> tuple[float, float]:
    """ "10.5pt,3in": without a unit it's pixels, or so many of the group's own."""
    parts = (value or "").split(",") + ["", ""]
    return length(parts[0], 0, each), length(parts[1], 0, each)


def share(value: str | None, default: float) -> float:
    """ ".5", "50%" or "32768f": a part of the whole."""
    found = re.match(r"(-?[\d.]+)(f|%)?", value or "")
    if not found:
        return default
    return number(found[1]) / {"f": 65_536, "%": 100}.get(found[2] or "", 1)


def coloured(value: str) -> str:
    """ "#4f81bd [3204]" or "silver" as six figures."""
    word = value.split("[")[0].strip()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", word):
        word = "#" + "".join(2 * char for char in word[1:])
    if hexed(word.removeprefix("#")):
        return word.removeprefix("#").upper()
    named = {"window": (1.0, 1.0, 1.0), "windowtext": (0.0, 0.0, 0.0)}.get(word.lower())
    rgb = named or preset(word.lower())
    return "".join(f"{round(255 * part):02X}" for part in rgb) if rgb else "000000"


def paint(node: ET.Element, colour: str, opaque: float) -> None:
    one = ET.SubElement(ET.SubElement(node, a("solidFill")), a("srgbClr"), val=coloured(colour))
    if opaque < 1:
        ET.SubElement(one, a("alpha"), val=str(round(opaque * 100_000)))


def loose(run: ET.Element) -> bool:
    """Whether all a run holds hangs from its paragraph without standing among its words: a
    drawing that floats, or the sign of a comment."""
    held = [one for one in run if local(one) not in ("rPr", "lastRenderedPageBreak")]
    return bool(held) and all(local(one) == "commentReference" or floats(one) for one in held)


def floats(node: ET.Element) -> bool:
    name = local(node)
    if name == "AlternateContent":
        held = current(node)
        return bool(held) and all(map(floats, held))
    if name == "drawing":
        return len(node) > 0 and all(local(one) == "anchor" for one in node)
    shapes = [one for one in node if local(one) in TAGS] if name == "pict" else []
    return bool(shapes) and all(style_of(one).get("position") == "absolute" for one in shapes)


def reader_for(package: Package) -> Reader:
    """What the drawings of all parts share."""
    return Reader(package, root=ET.fromstring(PLAIN))

"""A deck as the page draws it: what stands where on every slide, with the look it takes from
its layout, its master and the deck's theme, as PowerPoint has it.

A shape says little about itself. What it leaves out comes from its placeholder in the layout,
then in the master, then from the master's text styles; its fill, line and text colour may come
from the theme's ready-made styles. What a layout and a master draw themselves (a bar, a logo)
is on every slide, under its own shapes.

Every paragraph that can be typed into has an id, and `places` knows which element it is, so
that an edit finds the one that was read. Text boxes count s0p0, s0p1, …; the cells of tables
s0t0, s0t1, …

While it's typed into, a paragraph can go to another level or say something else of its look, and
the page has to show that by itself. So it also gets what the nine levels of its text say
(`levels`, each set of them once in a deck), and what the paragraph (`own`) and its runs (`own`)
say themselves.

What stands on a slide by itself has a name too (`thing`: s0o3), which all shapes of a group share:
it's what is moved, copied or taken away (slide_things.py).
"""

from __future__ import annotations

import io
import json
import math
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from PIL import Image

from . import slide_charts, slide_tables
from .drawing import (
    EMU,
    R,
    Theme,
    a,
    colour,
    css,
    fill,
    filled,
    inside,
    line,
    local,
    number,
    outline,
    placed,
    points,
    theme_of,
    variant,
    varied,
)
from .ooxml import Package, relationships
from .pictures import NAMELESS, PICTURES, ending, written
from .symbols import signed, symbols

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
VML, VML_OFFICE = "urn:schemas-microsoft-com:vml", "urn:schemas-microsoft-com:office:office"
KINDS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
LAYOUT, MASTER, THEME = KINDS + "slideLayout", KINDS + "slideMaster", KINDS + "theme"
IMAGE, NOTES, CHART = KINDS + "image", KINDS + "notesSlide", KINDS + "chart"
SLIDE, HYPERLINK = KINDS + "slide", KINDS + "hyperlink"
DIAGRAM = "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing"
SHARED = (IMAGE, SLIDE, HYPERLINK, "")  # Parts that more than one thing can lean on.
FURNITURE = {"dt", "ftr", "sldNum", "hdr"}
TITLES = {"title", "ctrTitle"}
# The colours there are to choose from on a slide, by what its theme calls them; and those that
# have lighter and darker variants beside them.
ACCENTS = tuple(f"accent{n}" for n in range(1, 7))
PALETTE = ("bg1", "tx1", "bg2", "tx2", *ACCENTS)
VARIED = ("bg1", "tx1", *ACCENTS)
ALIGN = {"ctr": "center", "r": "right", "just": "justify", "dist": "justify"}
ANCHOR = {"ctr": "middle", "b": "bottom"}
Frame = tuple[float, float, float, float]  # Where a group's children land: x, y and scale.
WHOLE: Frame = (0.0, 0.0, 1.0, 1.0)  # On the slide itself.
PLACE = ("x", "y", "w", "h", "rotate", "flip")
OWN = ("sp", "pic", "cxnSp")  # What has colours and lines of its own.
FITS = ("normAutofit", "spAutoFit", "noAutofit")
Place = tuple["Layer", ET.Element]  # A shape and the layer it's in.


def p(tag: str) -> str:
    return f"{{{P}}}{tag}"


@dataclass
class Layer:
    """A slide, its layout or its master, with the one above it."""

    part: str
    root: ET.Element
    rels: dict[str, tuple[str, str, bool]]
    above: Layer | None
    theme: Theme
    seats: list[ET.Element] = field(default_factory=list)  # Its placeholders.

    def chain(self) -> Iterator[Layer]:
        layer: Layer | None = self
        while layer:
            yield layer
            layer = layer.above

    def picture(self, rid: str) -> str:
        """A picture's part, when it's one a page can show."""
        kind, target, external = self.rels.get(rid, ("", "", True))
        known = ending(target) in PICTURES | NAMELESS
        return target if kind == IMAGE and not external and known else ""


def holder(shape: ET.Element) -> ET.Element | None:
    for props in shape:
        if local(props) in ("nvSpPr", "nvPicPr", "nvGraphicFramePr"):
            return props.find(f"{p('nvPr')}/{p('ph')}")
    return None


def kind_of(seat: ET.Element) -> str:
    """What a master has a placeholder for: titles, bodies, and each kind of furniture."""
    kind = seat.get("type") or "obj"
    return "title" if kind in TITLES else kind if kind in FURNITURE else "body"


def matching(shapes: list[ET.Element], seat: ET.Element, master: bool) -> ET.Element | None:
    """The placeholder that another one takes its look from: a layout's by its number, and else by
    its kind. A master's only by its kind, as numbers mean something else there: 2 is the date, and
    in a layout the right one of two."""
    index, kind = seat.get("idx"), seat.get("type") or "obj"
    seats = [(shape, own) for shape in shapes if (own := holder(shape)) is not None]
    for same in (
        [shape for shape, own in seats if index and own.get("idx") == index and not master],
        [shape for shape, own in seats if (own.get("type") or "obj") == kind],
        [shape for shape, own in seats if kind_of(own) == kind_of(seat)],
    ):
        if same:
            return same[0]
    return None


def child(node: ET.Element | None, name: str) -> ET.Element | None:
    """By its name alone: a diagram's shapes are in a namespace of their own."""
    for one in node if node is not None else ():
        if local(one) == name:
            return one
        if local(one) == "AlternateContent":
            inside = child(chosen(one), name)
            if inside is not None:
                return inside
    return None


def prompt(places: list[Place]) -> str:
    """What a layout asks for in a placeholder, when it's something of its own."""
    for _, shape in places:
        seat = holder(shape)
        if seat is None or seat.get("hasCustomPrompt") not in ("1", "true"):
            continue
        for para in shape.iter(a("p")):
            if words := "".join(one.text or "" for one in para.iter(a("t"))).strip():
                return words
    return ""


def two_ways(node: ET.Element) -> bool:
    return local(node) == "AlternateContent"


def chosen(node: ET.Element) -> ET.Element | None:
    """Something newer than most programs, or only a Mac's: what they show in its place."""
    other = node.find(f"{{{MC}}}Fallback")
    return other if other is not None and len(other) else node.find(f"{{{MC}}}Choice")


@dataclass
class Text:
    """What a paragraph's words look like when they say nothing: what each of the nine levels
    says, and over that a table's style."""

    levels: list[dict[str, Any]]
    base: dict[str, Any]

    def letters(self, level: int) -> dict[str, Any]:
        return {**self.levels[level]["run"], **self.base}


@dataclass
class Thing:
    """What stands on a slide by itself: a shape, a picture, a table, a group with all that's in
    it."""

    layer: Layer
    tree: ET.Element  # What it's in, beside the others.
    node: ET.Element
    box: dict[str, Any]  # Where it is, as the page was told.
    once: bool = False  # There can't be another like it.

    def nodes(self) -> list[ET.Element]:
        """Something newer than most programs is there more than once: as it is, and as they show
        it."""
        if not two_ways(self.node):
            return [self.node]
        return [one for branch in self.node for one in branch]


class Reader:
    """A deck's parts, or (with a `root` in the deck's stead) those that shapes on a sheet need."""

    def __init__(
        self, package: Package, presentation: str = "", root: ET.Element | None = None
    ) -> None:
        self.package = package
        self.presentation = package.xml(presentation) if root is None else root
        self.first = int(number(self.presentation.get("firstSlideNum"), 1))
        # Puts the numbers a chart stands on into it, when the sheet they're on is at hand.
        self.fresh: Callable[[ET.Element], None] | None = None
        self.layers: dict[str, Layer] = {}
        self.places: dict[str, tuple[str, ET.Element, ET.Element]] = {}
        self.texts: dict[str, Text] = {}
        self.things: dict[str, Thing] = {}
        self.tones: dict[str, dict[str, str]] = {}  # What its theme calls a slide's colours.
        self.palettes: dict[int, tuple[Theme, dict[str, str]]] = {}
        self.order: list[str] = []  # Its slides, where they may lead to each other.
        self.sets: list[list[dict[str, Any]]] = []  # What the page gets of their levels.
        self.known: dict[str, int] = {}
        self.own: dict[str, Layer] = {}  # The slides themselves, by their parts.
        self.looks: dict[tuple[Any, ...], tuple[list[dict[str, Any]], tuple[Any, ...]]] = {}
        self.sizes: dict[str, tuple[float, float]] = {}
        styles = next(
            (
                target
                for kind, target, external in relationships(package, presentation).values()
                if kind.endswith("/tableStyles") and not external and package.has(target)
            ),
            "",
        )
        self.tables = slide_tables.Styles(package.xml(styles) if styles else None)

    # Layers

    def layer(self, part: str, kept: bool = True) -> Layer:
        if part in self.layers:
            return self.layers[part]
        root, rels = self.package.xml(part), relationships(self.package, part)
        above = next(
            (
                self.layer(target)
                for kind, target, external in rels.values()
                if kind in (LAYOUT, MASTER)
                and not external
                and target != part
                and self.package.has(target)
                and not root.tag.endswith("sldMaster")
            ),
            None,
        )
        if above:
            swap = root.find(f"{p('clrMapOvr')}/{a('overrideClrMapping')}")
            theme = above.theme.mapped(dict(swap.attrib)) if swap is not None else above.theme
        else:
            mapping = root.find(p("clrMap"))
            target = next((t for k, t, e in rels.values() if k == THEME and not e), "")
            theme = theme_of(
                self.package.xml(target) if target and self.package.has(target) else None,
                dict(mapping.attrib) if mapping is not None else {},
            )
        seats = [
            shape
            for shape in root.iter(p("sp"))
            if above is not None or root.tag.endswith("sldMaster")
            if holder(shape) is not None
        ]
        layer = Layer(part, root, rels, above, theme, seats)
        if kept:
            self.layers[part] = layer
        return layer

    def inherited(self, layer: Layer, seat: ET.Element | None) -> list[Place]:
        """A placeholder's own places in the layers above, the nearest first."""
        found: list[Place] = []
        above = layer.above
        while above and seat is not None:
            match = matching(above.seats, seat, above.above is None)
            if match is not None:
                found.append((above, match))
                own = holder(match)
                seat = own if own is not None else seat
            above = above.above
        return found

    # A slide

    def slide(self, index: int, part: str, name: str = "") -> dict[str, Any]:
        """`name` is what it's called in the names of what's on it: its number, or a new one's name
        on the page."""
        name = name or str(index)
        layer = self.layer(part, kept=False)
        self.own[part] = layer
        shapes: list[dict[str, Any]] = []
        layers = list(layer.chain())
        for number_, one in enumerate(layers[1:], 1):  # What stands behind: the layout, the master.
            if any(below.root.get("showMasterSp") == "0" for below in layers[:number_]):
                break
            back = Walk(self, one, layer.theme, index, name)
            back.tree(one.root.find(f"{p('cSld')}/{p('spTree')}"))
            shapes = back.shapes + shapes
        own = Walk(self, layer, layer.theme, index, name, editable=True)
        things = own.things(layer.root.find(f"{p('cSld')}/{p('spTree')}"))
        slide: dict[str, Any] = {
            "index": index,
            "layout": layer.above.part if layer.above else "",
            "background": "#FFFFFF",
            "shapes": shapes + own.shapes,
            "things": things,
            "notes": self.notes(layer),
            # What a new text box is like.
            "plain": self.leveled(self.levels(layer, None, "", {}), layer.theme),
        }
        back_ground = self.background(layers)
        if "css" in back_ground:
            slide["background"] = back_ground["css"]
        if "image" in back_ground:
            size = self.presentation.find(p("sldSz"))
            w, h = (
                points(size.get(key) if size is not None else None, 720) for key in ("cx", "cy")
            )
            image = slide["image"] = back_ground["image"]
            slide |= placed(back_ground["node"], w, h, lambda: self.measured(image))
        if layer.root.get("show") == "0":
            slide["hidden"] = True
        tones = self.palette(layer.theme)
        self.tones[part] = {tone: name for name, tone in reversed(tones.items())}
        slide["links"] = layer.theme.tone("hlink")
        slide["major"] = layer.theme.major
        slide["palette"] = list(tones.values())
        return slide

    def palette(self, theme: Theme) -> dict[str, str]:
        """The colours of a theme by what it calls them: "accent1", and then five rows of variants,
        "accent1 40 60" with how much of its light one has and how much more."""
        if id(theme) not in self.palettes:
            tones = {name: theme.tone(name) for name in PALETTE}
            for at in range(5):
                for name in VARIED:
                    share, more = varied(tones[name])[at]
                    tones[f"{name} {share} {more}"] = variant(tones[name], share, more)
            self.palettes[id(theme)] = theme, tones
        return self.palettes[id(theme)][1]

    def background(self, layers: list[Layer]) -> dict[str, Any]:
        theme = layers[0].theme
        for layer in layers:
            node = layer.root.find(f"{p('cSld')}/{p('bg')}")
            if node is None:
                continue
            said = fill(node.find(p("bgPr")), theme, picture=layer.picture)
            if said is not None:
                return said
            style = node.find(p("bgRef"))
            if style is not None:
                own, at = colour(style, theme), int(number(style.get("idx")))
                known = theme.backgrounds if at > 1000 else theme.fills
                at = at - 1001 if at > 1000 else at - 1
                if 0 <= at < len(known):
                    look = filled(known[at], theme, own)
                    return look or ({"css": own} if own else {})
                return {"css": own} if own else {}
        return {}

    def notes(self, layer: Layer) -> str:
        target = next((t for k, t, e in layer.rels.values() if k == NOTES and not e), "")
        if not target or not self.package.has(target):
            return ""
        for shape in self.package.xml(target).iter(p("sp")):
            seat = holder(shape)
            if seat is not None and seat.get("type") == "body":
                return "\n".join(
                    "".join(t.text or "" for t in para.iter(a("t"))) for para in shape.iter(a("p"))
                ).strip()
        return ""

    # How text looks when it doesn't say

    def sources(self, layer: Layer, shape: ET.Element | None, seat: str) -> list[ET.Element]:
        """What says how the nine levels of a text look, from the farthest to the nearest: the
        master's style for titles, bodies or the rest, what the deck says, then the placeholder's
        in the master and the layout."""
        master = list(layer.chain())[-1]
        styles = master.root.find(p("txStyles"))
        name = {"title": "titleStyle", "body": "bodyStyle"}.get(seat, "otherStyle")
        sources = [styles.find(p(name)) if styles is not None else None]
        if not seat:
            sources.append(self.presentation.find(p("defaultTextStyle")))
        above = [] if shape is None else self.inherited(layer, holder(shape))
        sources += [child(child(one, "txBody"), "lstStyle") for _, one in reversed(above)]
        return [one for one in sources if one is not None and len(one)]

    def levels(
        self, layer: Layer, shape: ET.Element | None, seat: str, style: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """The nine levels of a text: those above it, the letters of the shape's `style`, then
        what it says itself."""
        said = self.sources(layer, shape, seat)

        def level(source: ET.Element, at: int) -> dict[str, Any]:
            return look(source.find(a(f"lvl{at}pPr")), layer.theme)

        # Most shapes share these; what they were made of is kept, so its ids stay its own.
        key = (id(layer.theme), *map(id, said), *style.items())
        if key not in self.looks:
            made = [
                merged([*(level(one, at) for one in said), {"run": style}]) for at in range(1, 10)
            ]
            self.looks[key] = made, (layer.theme, *said)
        shared, _ = self.looks[key]
        own = child(child(shape, "txBody"), "lstStyle")
        if own is None or not len(own):
            return shared
        return [merged([one, level(own, at)]) for at, one in enumerate(shared, 1)]

    def lettered(
        self, layer: Layer, node: ET.Element, seat: str, theme: Theme
    ) -> list[dict[str, Any]]:
        """The levels of what's written in a shape, whose style may name a colour and a font."""
        style = child(node, "style")
        letters = style.find(a("fontRef")) if style is not None else None
        idx = letters.get("idx") if letters is not None else ""
        named = {
            "color": colour(letters, theme),
            "font": {"major": theme.major, "minor": theme.minor}.get(idx or "", ""),
        }
        return self.levels(layer, node, seat, {key: value for key, value in named.items() if value})

    def leveled(self, levels: list[dict[str, Any]], theme: Theme) -> int:
        """Which of the deck's sets these levels are."""
        ink = {"color": theme.tone("tx1")}
        said = [told_of({**one, "run": {**ink, **one["run"]}}) for one in levels]
        name = json.dumps(said, sort_keys=True)
        if name not in self.known:
            self.known[name] = len(self.sets)
            self.sets.append(said)
        return self.known[name]

    def measured(self, part: str) -> tuple[float, float]:
        """A picture's own size in points."""
        if part not in self.sizes:
            try:
                with Image.open(io.BytesIO(self.package.read(part))) as picture:
                    dpi = picture.info.get("dpi") or (96, 96)
                    across, down = (float(one) if float(one) > 1 else 96.0 for one in dpi)
                    self.sizes[part] = picture.width * 72 / across, picture.height * 72 / down
            except (OSError, ValueError, TypeError, Image.DecompressionBombError):
                self.sizes[part] = 0.0, 0.0
        return self.sizes[part]


ALIKE = ("b", "i", "u", "size")  # What a run looks like without saying so, as told to the page.


def same(one: Any, other: Any) -> bool:
    return bool(one == (other or (False if isinstance(one, bool) else 18.0)))


def level_of(props: ET.Element | None) -> int:
    return min(8, max(0, int(number(props.get("lvl") if props is not None else None))))


def link_name(click: ET.Element) -> str:
    """What a link is called: by its place in the slide's relations, or by what it does."""
    return click.get(f"{{{R}}}id") or click.get("action") or "-"


def merged(looks: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"run": {}}
    for one in looks:
        if one:
            run = {**out["run"], **one.get("run", {})}
            out = {**out, **one, "run": run}
    return out


def told_of(one: dict[str, Any], font: str = "") -> dict[str, Any]:
    """What a level or a paragraph says of its look, as the page gets it: with signs that any font
    has. `font` is the one its sign is in when it doesn't say."""
    said = {key: value for key, value in one.items() if key != "run" or value}
    own = one.get("bullet_font") or ""
    if "char" in (sign := one.get("bullet") or {}):
        said["bullet"] = {"char": signed(sign["char"], own or font)}
    if symbols(own):
        said["bullet_font"] = None
    return said


FOLLOWS = {"buClrTx": "bullet_color", "buSzTx": "bullet_size", "buFontTx": "bullet_font"}


def look(props: ET.Element | None, theme: Theme) -> dict[str, Any]:
    """What a paragraph's properties say, and only that."""
    if props is None:
        return {}
    found: dict[str, Any] = {}
    if props.get("algn"):
        found["align"] = ALIGN.get(props.get("algn") or "", "left")
    if props.get("rtl") is not None:
        found["rtl"] = props.get("rtl") in ("1", "true")
    for key, name in (("marL", "left"), ("indent", "indent")):
        if props.get(key) is not None:
            found[name] = points(props.get(key))
    for key, name in (("lnSpc", "line"), ("spcBef", "before"), ("spcAft", "after")):
        space = props.find(a(key))
        share = space.find(a("spcPct")) if space is not None else None
        fixed = space.find(a("spcPts")) if space is not None else None
        if share is not None:
            found[name] = {"share": round(number(share.get("val")) / 100_000, 3)}
        elif fixed is not None:
            found[name] = {"points": number(fixed.get("val")) / 100}
    for one in props:
        name = local(one)
        if name == "buNone":
            found["bullet"] = {}
        elif name == "buChar":
            found["bullet"] = {"char": one.get("char") or "•"}
        elif name == "buAutoNum":
            found["bullet"] = {
                "count": one.get("type") or "arabicPeriod",
                "from": int(number(one.get("startAt"), 1)),
            }
        elif name == "buBlip":
            found["bullet"] = {"char": "•"}
        elif name == "buFont":
            found["bullet_font"] = theme.font(one.get("typeface"))
        elif name == "buClr":
            found["bullet_color"] = colour(one, theme)
        elif name == "buSzPct":
            found["bullet_size"] = round(number(one.get("val"), 100_000) / 100_000, 2)
        elif name in FOLLOWS:  # Like the words after it, whatever a level above says.
            found[FOLLOWS[name]] = None
        elif name == "defRPr":
            found["run"] = run_look(one, theme)
    return found


def run_look(props: ET.Element | None, theme: Theme) -> dict[str, Any]:
    """What a run's properties say, and only that."""
    if props is None:
        return {}
    found: dict[str, Any] = {}
    for key in ("b", "i"):
        if props.get(key) is not None:
            found[key] = props.get(key) in ("1", "true")
    if props.get("u") is not None:
        found["u"] = props.get("u") != "none"
    if props.get("strike") not in (None, "noStrike"):
        found["s"] = True
    if props.get("sz"):
        found["size"] = number(props.get("sz")) / 100
    if props.get("cap") is not None:
        found["caps"] = props.get("cap")
    if props.get("spc") is not None:
        found["spacing"] = number(props.get("spc")) / 100
    raised = number((props.get("baseline") or "0").rstrip("%"))
    if raised:
        found["va"] = "sup" if raised > 0 else "sub"
    said = fill(props, theme)
    if said and said.get("css"):
        # Letters in one colour: of a gradient the one nearest its middle.
        stops = said.get("stops") or [(50, said["css"])]
        found["color"] = min(stops, key=lambda one: abs(one[0] - 50))[1]
    latin = props.find(a("latin"))
    font = theme.font(latin.get("typeface") if latin is not None else None)
    if font:
        found["font"] = font
    marked = props.find(a("highlight"))
    if marked is not None:
        found["hl"] = colour(marked, theme)
    return found


class Walk:
    """The shapes of one layer, in the order they lie on each other."""

    def __init__(
        self,
        reader: Reader,
        layer: Layer,
        theme: Theme,
        index: int,
        name: str = "",
        editable: bool = False,
    ) -> None:
        self.reader, self.layer, self.theme, self.index = reader, layer, theme, index
        self.name, self.editable = name or str(index), editable
        # What the layout and the master draw. A diagram isn't typed into either, but says
        # something of its own.
        self.design = layer.root.tag in (p("sldLayout"), p("sldMaster"))
        self.shapes: list[dict[str, Any]] = []
        self.counts = {"p": 0, "t": 0}
        self.thing = ""  # What the shapes that are read now are, or are part of.

    def things(self, tree: ET.Element | None) -> list[dict[str, Any]]:
        """All that stands on the slide itself, each under its name. Says of those that are more
        than a shape where they are, and what can't be done to one."""
        said = []
        for at, node in enumerate(listed(tree)):
            before = len(self.shapes)
            self.thing = f"s{self.name}o{at}"
            self.tree([node])
            shapes = self.shapes[before:]
            if tree is None or not shapes:
                continue
            thing: dict[str, Any] = {}
            diagram = "fixed" in shapes[0]  # Nothing else on the slide itself is.
            if diagram or len(shapes) > 1 or local(node) == "grpSp":
                box = self.whole(node)
                thing["box"] = box or union(shapes)
                # Its shapes stay as large as they are.
                if diagram or not box or not box["w"] or not box["h"]:
                    thing["stiff"] = True
            if any(
                local(one).endswith("Locks") and one.get("noMove") == "1" for one in node.iter()
            ):
                thing["still"] = True
            if once := not self.alone(node):
                thing["once"] = True
            place = {key: shapes[0][key] for key in PLACE if key in shapes[0]}
            found = Thing(self.layer, tree, node, thing.get("box") or place, once)
            self.reader.things[self.thing] = found
            # A sheet of Excel's, say, or a chart of a kind that few programs know: seen by its
            # picture, it has no colours and lines of its own.
            if shapes[0]["type"] == "picture" and any(
                local(one) not in OWN for one in found.nodes()
            ):
                thing["plain"] = True
            if thing:
                said.append({"id": self.thing, **thing})
        self.thing = ""
        self.held()
        return said

    def held(self) -> None:
        """Says of the lines what they hold on to at either end: where that goes they go too."""
        names = {
            one.get("id"): name
            for name, thing in self.reader.things.items()
            if thing.layer is self.layer
            for one in thing.node.iter()
            if local(one) == "cNvPr"
        }
        for shape in self.shapes:
            thing = self.reader.things.get(shape.get("thing", ""))
            if shape["type"] != "line" or thing is None or local(thing.node) != "cxnSp":
                continue
            for one in thing.node.iter():
                if one.tag in (a("stCxn"), a("endCxn")) and one.get("id") in names:
                    shape["start" if one.tag == a("stCxn") else "end"] = names[one.get("id")]

    def whole(self, node: ET.Element) -> dict[str, Any] | None:
        """Where a group or a diagram is."""
        shown = next(iter(listed(chosen(node))), None) if two_ways(node) else node
        props = child(shown, "grpSpPr")
        return box_of(child(props if props is not None else shown, "xfrm"), WHOLE)

    def alone(self, node: ET.Element) -> bool:
        """Whether something needs nothing but pictures beside it, so that there can be another
        like it. A chart has its numbers in a file of its own."""
        named = (
            value
            for one in node.iter()
            for key, value in one.attrib.items()
            if key.startswith(f"{{{R}}}") and value
        )
        return all(self.layer.rels.get(name, ("",))[0] in SHARED for name in named)

    def tree(self, node: Iterable[ET.Element] | None, frame: Frame = WHOLE) -> None:
        for one in node if node is not None else ():
            name = local(one)
            if name == "grpSp":
                xfrm = child(child(one, "grpSpPr"), "xfrm")
                self.tree(one, group_frame(xfrm, frame) if xfrm is not None else frame)
            elif name == "sp":
                self.shape(one, frame)
            elif name == "cxnSp":
                self.line(one, frame)
            elif name == "pic":
                self.picture(one, frame)
            elif name == "graphicFrame":
                self.framed(one, frame)
            elif two_ways(one):
                self.tree(chosen(one), frame)

    def add(self, shape: dict[str, Any]) -> None:
        if self.thing:
            shape["thing"] = self.thing
        if not self.editable:
            shape["fixed"] = True
            if self.design:
                shape["design"] = True
        self.shapes.append(shape)

    def shape(self, node: ET.Element, frame: Frame) -> None:
        seat = holder(node)
        if seat is not None and not self.editable:
            return  # A layout's own placeholders are only there to be filled.
        kind = (seat.get("type") or "body") if seat is not None else ""
        places = [(self.layer, node), *self.reader.inherited(self.layer, seat)]
        box = self.box(places, frame)
        shape: dict[str, Any] = {
            "type": "text",
            **(box or {"x": 0, "y": 0, "w": 0, "h": 0, "rotate": 0}),
            "placeholder": kind,
        }
        self.dress(shape, places)
        room = self.room(shape, places, frame)
        self.text(shape, places, kind_of(seat) if seat is not None else "", room)
        if box is None and not shape["paragraphs"]:
            return
        if asked := prompt(places[1:]) if self.editable else "":
            shape["prompt"] = asked
        self.add(shape)

    def box(self, places: list[Place], frame: Frame) -> dict[str, Any] | None:
        boxes = (box_of(child(child(one, "spPr"), "xfrm"), frame) for _, one in places)
        return next((box for box in boxes if box), None)

    def room(
        self, shape: dict[str, Any], places: list[Place], frame: Frame
    ) -> tuple[float, float, float, float]:
        """How much further in than its box a shape has its words. A diagram's shapes say it
        themselves, and may turn the words back upright."""
        box = box_of(child(places[0][1], "txXfrm"), frame)
        if box and box["rotate"]:
            shape["upright"] = box["rotate"]
        if box is None or shape["rotate"]:
            return inside(self.form(places), shape["w"], shape["h"])
        return (
            box["x"] - shape["x"],
            box["y"] - shape["y"],
            shape["x"] + shape["w"] - box["x"] - box["w"],
            shape["y"] + shape["h"] - box["y"] - box["h"],
        )

    def form(self, places: list[Place]) -> ET.Element | None:
        """What says which shape it is."""
        props = (child(one, "spPr") for _, one in places)
        return next((one for one in props if one is not None and has_form(one)), None)

    def grounded(self, shape: dict[str, Any], said: dict[str, Any], w: float, h: float) -> None:
        """What a shape, a cell or a chart is filled with."""
        shape["fill"] = said.get("css", "")
        if said.get("stops"):
            shape["gradient"] = {key: said[key] for key in said if key != "css"}
        if image := said.get("image"):
            shape["image"] = image
            shape |= placed(said["node"], w, h, lambda: self.reader.measured(image))
            if "opacity" in said:
                shape["opacity"] = said["opacity"]

    def dress(self, shape: dict[str, Any], places: list[Place]) -> None:
        """Fill, line, outline and shadow. The nearest place that says something of one of them
        counts, first in its own words, then by the theme's style it names."""
        ground: dict[str, Any] | None = None
        thrown: tuple[ET.Element | None, str] | None = None
        for layer, node in places:
            props, style = child(node, "spPr"), child(node, "style")
            if ground is None:
                ground = fill(props, self.theme, picture=layer.picture)
            if ground is None and style is not None:
                ground = styled(style.find(a("fillRef")), self.theme)
            effects = child(props, "effectLst")
            if thrown is None and effects is not None:
                thrown = child(effects, "outerShdw"), ""
            if thrown is None and style is not None:  # The theme's, too, may throw a shadow.
                ref = style.find(a("effectRef"))
                at = int(number(ref.get("idx") if ref is not None else None))
                if 0 < at <= len(self.theme.effects):
                    effects = child(self.theme.effects[at - 1], "effectLst")
                    thrown = child(effects, "outerShdw"), colour(ref, self.theme)
        self.grounded(shape, ground or {}, shape["w"], shape["h"])
        ruled: dict[str, Any] = {}
        for _, node in reversed(places):
            style = child(node, "style")
            named = ruled_by(style.find(a("lnRef")), self.theme) if style is not None else None
            ruled = ruled if named is None else named
            own = line(child(child(node, "spPr"), "ln"), self.theme)
            if own is not None:  # `{}`: no line.
                ruled = {**ruled, **own} if own else {}
        if ruled.get("color"):
            shape["line"] = {"width": 0.75, **ruled}
        shape |= outline(self.form(places), shape["w"], shape["h"])
        if thrown and thrown[0] is not None:
            shape["shadow"] = shadow(thrown[0], self.theme, thrown[1])

    def text(
        self,
        shape: dict[str, Any],
        places: list[Place],
        seat: str,
        room: tuple[float, float, float, float],
    ) -> None:
        """What's written in a shape, and how it sits there."""
        node = places[0][1]
        said: dict[str, str] = {}
        fitted: ET.Element | None = None
        for _, one in reversed(places):
            own = child(child(one, "txBody"), "bodyPr")
            if own is None:
                continue
            said |= dict(own.attrib)
            fitted = next((one for one in own if local(one) in FITS), fitted)
        shape["anchor"] = ANCHOR.get(said.get("anchor") or "", "top")
        insets = [
            points(said.get(side), default)
            for side, default in (("lIns", 7.2), ("tIns", 3.6), ("rIns", 7.2), ("bIns", 3.6))
        ]
        shape["insets"] = [round(i + r, 2) for i, r in zip(insets, room, strict=True)]
        if said.get("wrap") == "none":
            shape["wrap"] = False
        if said.get("vert") in ("vert", "vert270", "eaVert"):
            shape["turned"] = -90 if said["vert"] == "vert270" else 90
        if int(number(said.get("numCol"), 1)) > 1:
            shape["columns"] = int(number(said.get("numCol")))
        tighter = 0.0
        if fitted is not None and local(fitted) == "spAutoFit":
            shape["grows"] = True  # It's as high as its words.
        if fitted is not None and local(fitted) == "normAutofit":
            shape["scale"] = round(number(fitted.get("fontScale"), 100_000) / 100_000, 3)
            tighter = number(fitted.get("lnSpcReduction")) / 100_000
            if tighter:
                shape["tighter"] = tighter
        levels = self.reader.lettered(self.layer, node, seat, self.theme)
        if self.editable:
            shape["levels"] = self.reader.leveled(levels, self.theme)
        shape["paragraphs"] = self.paragraphs(
            child(node, "txBody"), levels, "p", title=seat == "title", tighter=tighter
        )

    def paragraphs(
        self,
        body: ET.Element | None,
        levels: list[dict[str, Any]],
        count: str,
        title: bool = False,
        tighter: float = 0,
        base: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """`base` is what a table's style says of the words in its cells."""
        found = []
        counted: dict[int, int] = {}
        for para in body.findall(a("p")) if body is not None else ():
            ident = f"s{self.name}{count}{self.counts[count]}"
            self.counts[count] += 1
            one = self.paragraph(para, levels, title, tighter, base or {}, counted)
            if self.editable and body is not None:
                one["id"] = ident
                self.reader.places[ident] = (self.layer.part, body, para)
                self.reader.texts[ident] = Text(levels, base or {})
            else:
                one["id"], one["locked"] = "", True
            found.append(one)
        return found

    def paragraph(
        self,
        node: ET.Element,
        levels: list[dict[str, Any]],
        title: bool,
        tighter: float,
        base: dict[str, Any],
        counted: dict[int, int],
    ) -> dict[str, Any]:
        props = node.find(a("pPr"))
        level = level_of(props)
        own_look = look(props, self.theme)
        said = merged([levels[level], own_look])
        shared: dict[str, Any] = {"color": self.theme.tone("tx1"), **said["run"], **base}
        runs: list[dict[str, Any]] = []
        locked = False
        for part in node:
            name = local(part)
            if name in ("r", "fld"):
                own = part.find(a("rPr"))
                text = "".join(t.text or "" for t in part.findall(a("t")))
                if name == "fld":
                    locked = True
                    if (part.get("type") or "") == "slidenum":
                        text = str(self.index + self.reader.first)
                runs.append({"text": text, **run_look(own, self.theme), **self.linked(own)})
                if name == "fld" and (part.get("type") or "") == "slidenum":
                    runs[-1]["field"] = "slide"  # Another one once the slide is elsewhere.
            elif name == "br":
                # A line without words is as high as the break that ends it.
                size = run_look(part.find(a("rPr")), self.theme).get("size")
                if runs and (size is None or size == runs[-1].get("size")):
                    runs[-1] = {**runs[-1], "text": runs[-1]["text"] + "\n"}
                else:
                    runs.append({"text": "\n", **({"size": size} if size else {})})
            elif name not in ("pPr", "endParaRPr"):
                locked = True
        end = node.find(a("endParaRPr"))
        if not runs and end is not None and end.get("sz"):
            shared["size"] = number(end.get("sz")) / 100
        usual = shared.get("size", 18.0)
        if self.editable:
            for run in runs:
                alike = [key for key in ALIKE if key in run and same(run[key], shared.get(key))]
                if alike:
                    run["own"] = alike
        for key in ("b", "i", "u"):  # Every run says whether it's bold, by itself or not.
            for run in runs:
                if shared.get(key):
                    run.setdefault(key, True)
                elif not run.get(key):
                    run.pop(key, None)
        # Lines are as high as their largest words, whatever the paragraph would have.
        size = max([run.get("size", usual) for run in runs if run["text"].strip()] or [usual])
        if size != usual:
            for run in runs:
                run.setdefault("size", usual)
        found: dict[str, Any] = {
            "align": said.get("align", "left"),
            "level": level,
            "bullet": "",
            "size": size,
            "title": title,
            "runs": runs,
            "locked": locked,
            "left": max(0.0, said.get("left", 0.0)),
            "indent": said.get("indent", 0.0),
            **{key: shared[key] for key in ("color", "font", "caps", "spacing") if key in shared},
            **{name: True for key, name in (("b", "bold"), ("i", "italic")) if shared.get(key)},
        }
        if said.get("rtl"):
            found["rtl"] = True
        if self.editable:
            if own_look:
                found["own"] = told_of(own_look, levels[level].get("bullet_font") or "")
            if not runs and (ends := run_look(end, self.theme)):
                found["end"] = ends
        for key in ("before", "after"):
            space = said.get(key) or {}
            found[key] = round(space.get("points", space.get("share", 0) * size * 1.2), 1)
        spaced = said.get("line") or {}
        if "points" in spaced:
            found["leading"] = spaced["points"]
        else:
            found["line"] = round(spaced.get("share", 1) - tighter, 3)
        self.bullet(found, said, counted, any(run["text"] for run in runs))
        return found

    def linked(self, own: ET.Element | None) -> dict[str, str]:
        """The colour of a link, and where it goes: a page on the web, or another slide."""
        click = own.find(a("hlinkClick")) if own is not None else None
        if click is None:
            return {}
        plain = any(local(one) == "hlinkClr" and one.get("val") == "tx" for one in click.iter())
        found = {} if plain else {"color": self.theme.tone("hlink")}
        name = click.get(f"{{{R}}}id") or ""
        _, target, external = self.layer.rels.get(name, ("", "", False))
        if external and re.match(r"(https?|mailto|tel):", target):
            found["link"] = target
        if self.editable:
            found["rid"] = link_name(click)
            jump = re.search(r"jump=(next|previous|first|last)slide", click.get("action") or "")
            if target in self.reader.order:
                found["link"] = f"#slide-{self.reader.order.index(target) + 1}"
            elif jump:
                found["link"] = f"#{jump[1]}"
        return found

    def bullet(
        self, found: dict[str, Any], said: dict[str, Any], counted: dict[int, int], words: bool
    ) -> None:
        """The sign in front of a paragraph, or its number. An empty one shows none."""
        sign, level = said.get("bullet") or {}, found["level"]
        for deeper in [key for key in counted if key > level]:
            del counted[deeper]
        if "count" not in sign:
            counted.pop(level, None)
        if not sign:
            return
        if "count" in sign:
            if words:
                counted[level] = counted.get(level, sign["from"] - 1) + 1
            found["bullet"] = numbered(counted.get(level, sign["from"]), sign["count"])
            found["count"] = [sign["count"], sign["from"]]  # The page counts on from there.
        else:
            found["bullet"] = signed(sign["char"], said.get("bullet_font") or "")
        # It looks like the first words after it, except in what's said of it.
        first: dict[str, Any] = next((run for run in found["runs"] if run["text"].strip()), {})
        size = first.get("size", found["size"]) / found["size"] * (said.get("bullet_size") or 1)
        looks = {
            "bullet_color": said.get("bullet_color") or first.get("color"),
            "bullet_size": round(size, 2) if abs(size - 1) > 0.01 else None,
            "bullet_font": None if symbols(own := said.get("bullet_font") or "") else own,
            "bullet_bold": first.get("b"),
            "bullet_italic": first.get("i"),
        }
        found |= {key: value for key, value in looks.items() if value}

    def line(self, node: ET.Element, frame: Frame) -> None:
        box = self.box([(self.layer, node)], frame)
        if not box:
            return
        shape: dict[str, Any] = {"type": "line", **box}
        self.dress(shape, [(self.layer, node)])
        if "paths" not in shape:
            shape["paths"] = [{"d": f"M0 0 L{box['w']} {box['h']}", "fill": False, "stroke": True}]
        self.add(shape)

    def picture(self, node: ET.Element, frame: Frame) -> None:
        box = self.box(
            [(self.layer, node), *self.reader.inherited(self.layer, holder(node))], frame
        )
        if not box:
            return
        blip = child(node, "blipFill")
        embed = blip.find(a("blip")) if blip is not None else None
        rid = (embed.get(f"{{{R}}}embed") if embed is not None else "") or ""
        shape: dict[str, Any] = {"type": "picture", **box}
        self.dress(shape, [(self.layer, node)])
        if not self.shown(shape, self.layer.picture(rid)):
            if self.editable:  # The deck's own design does without a box.
                self.add({"type": "other", **box, "label": "Picture"})
            return
        cut = blip.find(a("srcRect")) if blip is not None else None
        if cut is not None and any(number(cut.get(side)) for side in "ltrb"):
            shape["cut"] = [round(number(cut.get(side)) / 100_000, 4) for side in "ltrb"]
        faint = embed.find(a("alphaModFix")) if embed is not None else None
        if faint is not None:
            shape["opacity"] = round(number(faint.get("amt"), 100_000) / 100_000, 3)
        described = child(child(node, "nvPicPr"), "cNvPr")
        if described is not None and described.get("descr"):
            shape["alt"] = (described.get("descr") or "")[:400]
        self.add(shape)

    def shown(self, shape: dict[str, Any], part: str) -> bool:
        """Whether a page can show a picture. What's written on a Windows drawing, as a table
        pasted from Excel is, comes with it."""
        words = written(self.reader.package, part)
        if words is None:
            return False
        shape["image"] = part
        if words:
            shape["says"] = words
        return True

    def framed(self, node: ET.Element, frame: Frame) -> None:
        """A table, a chart, a diagram, or something from another program."""
        box = box_of(child(node, "xfrm"), frame)
        if not box:
            box = self.box(self.reader.inherited(self.layer, holder(node)), frame)
        data = child(child(node, "graphic"), "graphicData")
        if not box or data is None:
            return
        table = data.find(a("tbl"))
        if table is not None:
            levels = self.reader.levels(self.layer, None, "", {})
            self.add({"type": "table", **box, **self.reader.tables.read(table, self, levels)})
            return
        kind = (data.get("uri") or "").rsplit("/", 1)[-1]
        if kind == "diagram" and (self.diagram(box) or self.outlined(data, box)):
            return
        if kind == "chart" and self.chart(data, box):
            return
        for held in data.iter():  # What another program drew comes with a picture of it.
            if local(held) == "pic":
                self.picture(held, frame)
                return
            shape = {"type": "picture", **box}
            if held.get("spid") and self.shown(shape, self.legacy(held.get("spid") or "")):
                self.add(shape)
                return
        labels = {"chart": "Chart", "chartex": "Chart", "diagram": "Diagram"}
        self.add({"type": "other", **box, "label": labels.get(kind, "Object")})

    def legacy(self, ident: str) -> str:
        """The picture of an object in the drawing PowerPoint 2007 kept beside the slide."""
        package = self.reader.package
        for kind, part, external in self.layer.rels.values():
            if not kind.endswith("/vmlDrawing") or external or not package.has(part):
                continue
            for shape in package.xml(part).iter(f"{{{VML}}}shape"):
                held = shape.find(f"{{{VML}}}imagedata")
                if held is not None and ident in (
                    shape.get("id"),
                    shape.get(f"{{{VML_OFFICE}}}spid"),
                ):
                    rid = held.get(f"{{{VML_OFFICE}}}relid") or ""
                    _, target, away = relationships(package, part).get(rid, ("", "", True))
                    return "" if away else target
        return ""

    def chart(self, data: ET.Element, box: dict[str, Any]) -> bool:
        ref = child(data, "chart")
        rid = (ref.get(f"{{{R}}}id") if ref is not None else "") or ""
        kind, target, external = self.layer.rels.get(rid, ("", "", True))
        if kind != CHART or external or not self.reader.package.has(target):
            return False
        package = self.reader.package
        root, rels = package.xml(target), relationships(package, target)
        if self.reader.fresh:
            self.reader.fresh(root)
        swap = next((one for one in root if local(one) == "clrMapOvr"), None)
        theme = self.theme.mapped(dict(swap.attrib)) if swap is not None else self.theme
        # A chart that came from another file may have kept that one's colours.
        own_theme = next((t for k, t, e in rels.values() if k.endswith("/themeOverride")), "")
        if own_theme and package.has(own_theme):
            theme = theme_of(package.xml(own_theme), dict(swap.attrib) if swap is not None else {})
        chart = slide_charts.read(root, theme, box["w"], box["h"])
        if chart is None:
            return False
        shape: dict[str, Any] = {"type": "chart", **box, "chart": chart, "label": "Chart"}
        own = Layer(target, root, rels, None, theme)
        Walk(self.reader, own, theme, self.index).dress(shape, [(own, root)])
        self.add(shape)
        return True

    def outlined(self, data: ET.Element, box: dict[str, Any]) -> bool:
        """A diagram nobody kept a drawing of: what it says, as a list."""
        ref = child(data, "relIds")
        rid = (ref.get(f"{{{R}}}dm") if ref is not None else "") or ""
        _, target, external = self.layer.rels.get(rid, ("", "", True))
        if external or not self.reader.package.has(target):
            return False
        model = self.reader.package.xml(target)
        nodes = {
            one.get("modelId") or "": child(one, "t")
            for one in listed(child(model, "ptLst"))
            if one.get("type", "node") in ("node", "asst")
        }
        links = [
            (one.get("srcId") or "", number(one.get("srcOrd")), one.get("destId") or "")
            for one in listed(child(model, "cxnLst"))
            if one.get("type", "parOf") == "parOf"
        ]
        below = {dest for _, _, dest in links if dest in nodes}
        said: list[dict[str, Any]] = []

        def walk(ident: str, level: int) -> None:
            body = nodes.pop(ident, None)
            words = " ".join(
                "".join(t.text or "" for t in para.iter(a("t"))).strip()
                for para in (body.iter(a("p")) if body is not None else ())
            ).strip()
            if words:
                said.append(point(words, level, self.theme))
            for _, _, dest in sorted(link for link in links if link[0] == ident):
                walk(dest, level + bool(words))

        for ident in [one for one in nodes if one not in below]:
            walk(ident, 0)
        for source, _, dest in sorted(links):  # Those that hang from the diagram as a whole.
            if source not in below and dest in nodes:
                walk(dest, 0)
        if not said:
            return False
        shape: dict[str, Any] = {
            "type": "text",
            **box,
            "thing": self.thing,
            "fill": "rgba(127, 127, 127, 0.1)",
            "anchor": "middle",
            "insets": [14.4, 7.2, 14.4, 7.2],
            "paragraphs": fitted(said, box["w"] - 28.8, box["h"] - 14.4),
            "fixed": True,
        }
        self.shapes.append(shape)
        return True

    def diagram(self, box: dict[str, float]) -> bool:
        """SmartArt: PowerPoint keeps the shapes it drew for it beside it."""
        drawings = [t for k, t, e in self.layer.rels.values() if k == DIAGRAM and not e]
        before = sum(1 for shape in self.shapes if shape.get("diagram"))
        if before >= len(drawings) or not self.reader.package.has(drawings[before]):
            return False
        part = drawings[before]
        layer = Layer(
            part,
            self.reader.package.xml(part),
            relationships(self.reader.package, part),
            self.layer.above,
            self.layer.theme,
        )
        walk = Walk(self.reader, layer, self.theme, self.index)
        walk.tree(child(layer.root, "spTree"), (box["x"], box["y"], 1.0, 1.0))
        if not walk.shapes:
            return False
        for shape in walk.shapes:
            shape |= {"diagram": before + 1, "thing": self.thing}
        # One mark for each diagram is enough to count them by.
        for shape in walk.shapes[1:]:
            shape.pop("diagram")
        self.shapes += walk.shapes
        return True


def listed(node: ET.Element | None) -> list[ET.Element]:
    return list(node) if node is not None else []


def point(words: str, level: int, theme: Theme) -> dict[str, Any]:
    """One of a list Aether makes itself."""
    return {
        "align": "left",
        "level": level,
        "bullet": "•",
        "size": max(12.0, 18.0 - 2 * level),
        "title": False,
        "runs": [{"text": words}],
        "locked": True,
        "left": 18.0 * (level + 1),
        "indent": -18.0,
        "color": theme.tone("tx1"),
        "font": theme.minor,
        "before": 6.0,
        "after": 0.0,
        "line": 1.0,
        "id": "",
    }


def fitted(said: list[dict[str, Any]], width: float, height: float) -> list[dict[str, Any]]:
    """Such a list with letters so small that it has room."""
    share = 1.0
    while share > 0.35:
        high = 0.0
        for one in said:
            size, room = one["size"] * share, max(24.0, width - one["left"] * share)
            lines = -(-len(one["runs"][0]["text"]) * size * 0.52 // room) or 1
            high += lines * size * 1.2 + one["before"] * share
        if high <= height:
            break
        share -= 0.05
    keys = ("size", "left", "indent", "before")
    return [{**one, **{key: round(one[key] * share, 1) for key in keys}} for one in said]


def styled(ref: ET.Element | None, theme: Theme) -> dict[str, Any] | None:
    """A fill out of the theme's, in the colour the shape names."""
    at = int(number(ref.get("idx") if ref is not None else None))
    if ref is None or not at:
        return None
    own = colour(ref, theme)
    known = theme.backgrounds if at > 1000 else theme.fills
    at = at - 1001 if at > 1000 else at - 1
    if 0 <= at < len(known):
        return filled(known[at], theme, own)
    return {"css": own} if own else None


def ruled_by(ref: ET.Element | None, theme: Theme) -> dict[str, Any] | None:
    at = int(number(ref.get("idx") if ref is not None else None))
    if ref is None or not at:
        return None
    own = colour(ref, theme)
    known = line(theme.lines[at - 1], theme, own) if at <= len(theme.lines) else None
    return {"color": own, **(known or {})} if own or known else None


def has_form(props: ET.Element) -> bool:
    return props.find(a("prstGeom")) is not None or props.find(a("custGeom")) is not None


def shadow(node: ET.Element, theme: Theme, own: str = "") -> str:
    far, turn = points(node.get("dist")), math.radians(number(node.get("dir")) / 60_000)
    x, y, soft = far * math.cos(turn), far * math.sin(turn), points(node.get("blurRad"))
    return f"{x:.1f}pt {y:.1f}pt {soft:.1f}pt {colour(node, theme, own) or css((0, 0, 0), 0.4)}"


def box_of(xfrm: ET.Element | None, frame: Frame) -> dict[str, Any] | None:
    if xfrm is None:
        return None
    off, ext = xfrm.find(a("off")), xfrm.find(a("ext"))
    if off is None or ext is None:
        return None
    found: dict[str, Any] = {
        "x": round(frame[0] + number(off.get("x")) / EMU * frame[2], 1),
        "y": round(frame[1] + number(off.get("y")) / EMU * frame[3], 1),
        "w": round(number(ext.get("cx")) / EMU * frame[2], 1),
        "h": round(number(ext.get("cy")) / EMU * frame[3], 1),
        "rotate": round(number(xfrm.get("rot")) / 60_000, 1),
    }
    flipped = "".join(
        side for side, key in (("h", "flipH"), ("v", "flipV")) if xfrm.get(key) in ("1", "true")
    )
    return {**found, "flip": flipped} if flipped else found


def union(shapes: list[dict[str, Any]]) -> dict[str, Any]:
    """The box around some shapes."""
    left, top = min(one["x"] for one in shapes), min(one["y"] for one in shapes)
    right, bottom = (
        max(one["x"] + one["w"] for one in shapes),
        max(one["y"] + one["h"] for one in shapes),
    )
    return {
        "x": left,
        "y": top,
        "w": round(right - left, 1),
        "h": round(bottom - top, 1),
        "rotate": 0,
    }


def group_frame(xfrm: ET.Element, frame: Frame) -> Frame:
    """Where a group's children land: its own place, scaled from its children's space."""
    off, ext = xfrm.find(a("off")), xfrm.find(a("ext"))
    inner, size = xfrm.find(a("chOff")), xfrm.find(a("chExt"))
    if off is None or ext is None or inner is None or size is None:
        return frame
    sx = number(ext.get("cx"), 1) / max(number(size.get("cx"), 1), 1)
    sy = number(ext.get("cy"), 1) / max(number(size.get("cy"), 1), 1)
    ox = frame[0] + (number(off.get("x")) - number(inner.get("x")) * sx) / EMU * frame[2]
    oy = frame[1] + (number(off.get("y")) - number(inner.get("y")) * sy) / EMU * frame[3]
    return ox, oy, frame[2] * sx, frame[3] * sy


def numbered(count: int, kind: str) -> str:
    """ "alphaLcPeriod" and 3: "c."."""
    if kind.startswith("alpha"):
        text, rest = "", max(count, 1)
        while rest:
            rest, digit = divmod(rest - 1, 26)
            text = chr(97 + digit) + text
    elif kind.startswith("roman"):
        text, rest = "", max(count, 1)
        for value, sign in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"),
                            (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"),
                            (4, "iv"), (1, "i")):  # fmt: skip
            times, rest = divmod(rest, value)
            text += sign * times
    else:
        text = str(count)
    if "Uc" in kind:
        text = text.upper()
    if kind.endswith("ParenBoth"):
        return f"({text})"
    if kind.endswith("ParenR"):
        return f"{text})"
    return text if kind.endswith("Plain") else f"{text}."


def told(slide: dict[str, Any]) -> Iterator[str]:
    """What a slide says, line by line, as a model reads it: its shapes in order, a table's rows
    with tabs between the cells, a chart's numbers, what's written on a drawing. The deck's own
    design, the same on every slide, is left out."""

    def words(paragraphs: list[dict[str, Any]]) -> Iterator[str]:
        for paragraph in paragraphs:
            text = "".join(run.get("text", "") for run in paragraph["runs"]).strip()
            if text:
                yield text

    for shape in slide["shapes"]:
        if shape.get("design"):
            continue
        yield from words(shape.get("paragraphs", []))
        for row in shape.get("rows", []):
            cells = [" / ".join(words(cell["paragraphs"])) for cell in row["cells"]]
            if any(cells):
                yield "\t".join(cells)
        if "chart" in shape:
            yield from slide_charts.rows(shape["chart"])
        yield from shape.get("says", ())

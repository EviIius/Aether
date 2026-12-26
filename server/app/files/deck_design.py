"""The design of a deck, for new presentations to have: its masters, layouts, fonts and colours, and
what stands at the foot of its slides.

What's kept of a deck is a deck again, with one slide that has nothing on it but that foot. It gets
the layouts with cards and steps that Aether's own design has (house_deck.py), made of its Title and
Content one: with its title, its pictures and lines, and its colours."""

from __future__ import annotations

import copy
import posixpath
import re
from collections import Counter
from datetime import datetime
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .blank_deck import NS
from .blank_parts import HEAD, properties
from .drawing import EMU, R, Theme, a, local
from .house_deck import LIGHTER, STYLE, Frame, colour, specials, table_style
from .ooxml import (
    CONTENT_TYPES,
    TYPED,
    leads,
    reached,
    related,
    relationships,
    resolve,
    serialize,
    typed,
    unrelated,
)
from .slide_listing import TITLES, Listing, layouts, listed
from .slide_model import FURNITURE, LAYOUT, MASTER, P, holder, p
from .slides import Deck

PML = "application/vnd.openxmlformats-officedocument.presentationml"
NOWHERE = AppError(
    "slide_layout_missing", "This deck has no layout with a title and a place for words.", 422
)
# What a deck has that's about its slides, or that new ones shouldn't have.
LEFT_OUT = ("/vbaProject", "/thumbnail", "/commentAuthors", "/authors", "/tags")
# No style with no grid, and one with a grid: their cells have a look by themselves.
UNSTYLED = ("{2D5ABB26-0587-4C30-8999-92F81FD0307C}", "{5940675A-B579-460E-94D1-54222C63F5DA}")
TINT = '<a:lumMod val="20000"/><a:lumOff val="80000"/>'
RAISED = '<a:lumMod val="85000"/><a:lumOff val="15000"/>'


def taken(data: bytes) -> bytes:
    """What's kept of a deck for its design."""
    deck = Deck(data)
    if not any(
        usable(deck.package.xml(str(one["id"]))) for one in layouts(deck.package, deck.part)
    ):
        raise NOWHERE
    if not deck.slides:
        raise AppError("bad_input", "This deck has no slides.", 422)
    listing = Listing(deck.package, deck.part, deck.slides)
    listing.before = reached(deck.package)
    ordered(deck, listing)
    learned(deck, listing)
    kept, style = with_foot(deck), tabled(deck)
    listing.only(kept)
    emptied(deck, kept)
    parted(deck, listing)
    enriched(deck, listing, style)
    listing.save()
    return deck.package.save()


def usable(layout: ET.Element) -> bool:
    """Whether a layout has a title and a place for words."""
    kinds = {
        seat.get("type") or ""
        for shape in layout.iter(p("sp"))
        if (seat := holder(shape)) is not None
    }
    return bool(kinds & set(TITLES)) and bool(kinds & {"", "obj", "body"})


def seats(root: ET.Element) -> dict[str, ET.Element]:
    """The date, the footer and the number that a slide has."""
    found = {}
    for shape in root.iter(p("sp")):
        seat = holder(shape)
        if seat is not None and (seat.get("type") or "") in FURNITURE:
            found[seat.get("type") or ""] = shape
    return found


def with_foot(deck: Deck) -> str:
    """The last slide with a footer and a number, or with one of them."""
    most, best = -1, deck.slides[-1]
    for part in reversed(deck.slides):
        count = len({"ftr", "sldNum"} & set(seats(deck.package.xml(part))))
        if count > most:
            most, best = count, part
        if count == 2:
            break
    return best


def tabled(deck: Deck) -> str:
    """The style that most tables of a deck have, if that is one."""
    found = Counter(
        style
        for part in deck.slides
        for style in re.findall(
            r"<a:tableStyleId>\s*({[0-9A-F-]+})", deck.package.read(part).decode("utf-8", "replace")
        )
        if style not in UNSTYLED
    )
    return found.most_common(1)[0][0] if found else ""


def emptied(deck: Deck, part: str) -> None:
    """Leaves nothing on a slide but its foot. A date that somebody wrote was that day's."""
    raw = deck.package.read(part)
    root = ET.fromstring(raw)
    root.attrib.pop("show", None)
    own = root.find(p("cSld"))
    tree = own.find(p("spTree")) if own is not None else None
    if own is None or tree is None:
        return
    foot = [copy.deepcopy(shape) for shape in seats(root).values()]
    for one in [one for one in own if one is not tree]:
        own.remove(one)
    for one in [one for one in tree if local(one) not in ("nvGrpSpPr", "grpSpPr")]:
        tree.remove(one)
    for shape in foot:
        seat = holder(shape)
        if seat is not None and seat.get("type") == "dt":
            if not any(
                (one.get("type") or "").startswith("datetime") for one in shape.iter(a("fld"))
            ):
                continue
        tree.append(shape)
    for one in [one for one in root if local(one) not in ("cSld", "clrMapOvr")]:
        root.remove(one)
    deck.package.put(part, serialize(raw, root))
    others = {
        name for name, (kind, _, _) in relationships(deck.package, part).items() if kind != LAYOUT
    }
    unrelated(deck.package, part, others)


def parted(deck: Deck, listing: Listing) -> None:
    """Takes out what was about the slides: their sections and shows, what's in the file's own
    picture, and macros."""
    package = deck.package
    for part in ("", deck.part):
        names = {
            name
            for name, (kind, _, _) in relationships(package, part).items()
            if kind.endswith(LEFT_OUT)
        }
        unrelated(package, part, names)
    root = listing.root
    for one in list(root):
        if local(one) in ("custShowLst", "photoAlbum", "custDataLst"):
            root.remove(one)
        if local(one) == "extLst":
            for ext in list(one):
                if any(local(inner) == "sectionLst" for inner in ext):
                    one.remove(ext)
            if not len(one):
                root.remove(one)
    raw = package.read(CONTENT_TYPES)
    types = ET.fromstring(raw)
    for one in types:
        if package.at(resolve("", one.get("PartName") or "")) == deck.part:
            one.set("ContentType", f"{PML}.presentation.main+xml")
    package.put(CONTENT_TYPES, serialize(raw, types, default=TYPED))


# Which layout is which, and where its words are


def ordered(deck: Deck, listing: Listing) -> None:
    """Has the master that most slides have, and the layouts that most have, come first: decks
    collect others over the years, some by the same name."""
    used = Counter(listing.above(slide, LAYOUT) for slide in deck.slides)
    masters = listed(deck.package, deck.part, "sldMasterIdLst", MASTER)
    held = {one: listed(deck.package, one, "sldLayoutIdLst", LAYOUT) for one in masters}
    by_use = sorted(masters, key=lambda one: -sum(used[layout] for layout in held[one]))
    arranged(deck, deck.part, listing.root, "sldMasterIdLst", by_use)
    for master, some in held.items():
        raw = deck.package.read(master)
        root = ET.fromstring(raw)
        arranged(deck, master, root, "sldLayoutIdLst", sorted(some, key=lambda one: -used[one]))
        deck.package.put(master, serialize(raw, root))


def arranged(deck: Deck, part: str, root: ET.Element, name: str, order: list[str]) -> None:
    """Puts what a part lists into this order."""
    held = root.find(p(name))
    places = {target: rid for rid, (_, target, _) in relationships(deck.package, part).items()}
    if held is None:
        return
    nodes = {one.get(f"{{{R}}}id"): one for one in held}
    found = [node for one in order if (node := nodes.get(places.get(one, ""))) is not None]
    for node in found:
        held.remove(node)
    for at, node in enumerate(found):
        held.insert(at, node)


def learned(deck: Deck, listing: Listing) -> None:
    """Where a layout's own place for words is small and the slides have it larger, each by itself,
    the layout gets what's usual among them."""
    known = list(layouts(deck.package, deck.part))
    base = called(known, ("obj", "tx")) or roomiest(deck, known)
    own = [slide for slide in deck.slides if base and listing.above(slide, LAYOUT) == base]
    boxes = [largest(bodies(deck.package.xml(slide))) for slide in own]
    found = sorted((box for box in boxes if box), key=lambda box: box[2] * box[3])
    if len(found) * 2 <= len(own):
        return
    usual = found[len(found) // 2]
    told = Deck(deck.package.save()).drafts([{"op": "new_slide", "id": "+1", "layout": base}])
    room = max((one["w"] * one["h"] for one in words(told)), default=0)
    if usual[2] * usual[3] < 1.3 * room * EMU**2:
        return
    raw = deck.package.read(base)
    root = ET.fromstring(raw)
    shapes = bodies(root)
    most = largest(shapes)
    place = next((one for one in shapes if boxed(one) == most), shapes[0])
    props = place.find(p("spPr"))
    if props is None:
        return
    for old in props.findall(a("xfrm")):
        props.remove(old)
    x, y, w, h = (str(one) for one in usual)
    frame = ET.Element(a("xfrm"))
    ET.SubElement(frame, a("off"), {"x": x, "y": y})
    ET.SubElement(frame, a("ext"), {"cx": w, "cy": h})
    props.insert(0, frame)
    deck.package.put(base, serialize(raw, root))


def bodies(root: ET.Element) -> list[ET.Element]:
    """The places for words of a slide or a layout."""
    return [
        shape
        for shape in root.iter(p("sp"))
        if (seat := holder(shape)) is not None and (seat.get("type") or "") in ("", "obj", "body")
    ]


def largest(shapes: list[ET.Element]) -> tuple[int, int, int, int] | None:
    return max(filter(None, map(boxed, shapes)), key=lambda box: box[2] * box[3], default=None)


def boxed(shape: ET.Element) -> tuple[int, int, int, int] | None:
    """Where something is that says so itself."""
    frame = shape.find(f"{p('spPr')}/{a('xfrm')}")
    off = frame.find(a("off")) if frame is not None else None
    ext = frame.find(a("ext")) if frame is not None else None
    if off is None or ext is None:
        return None
    x, y, w, h = (
        int(one.get(key) or 0) for one, key in ((off, "x"), (off, "y"), (ext, "cx"), (ext, "cy"))
    )
    return x, y, w, h


def words(told: dict[str, Any], name: str = "+1") -> list[dict[str, Any]]:
    """The places for words of a new slide, as the page gets them."""
    return [
        shape
        for shape in told["slides"][name]["shapes"]
        if shape.get("placeholder") in ("", "obj", "body") and not shape.get("fixed")
    ]


# PowerPoint's own are known by their type. Those that somebody made may only have a name.
CALLED = {
    "title": r"title slide|cover|opening|front page",
    "obj": r"title,? (?:and|\+|&) (?:content|text|bullets?)|^content\b",
    "secHead": r"section|divider|transition|chapter",
    "twoObj": r"two (?:content|columns?)",
    "twoTxTwoObj": r"comparison",
}


def called(known: list[dict[str, Any]], kinds: tuple[str, ...]) -> str:
    """The layout of one of these kinds, the best first, by its type or by its name."""
    for kind in kinds:
        for one in known:
            if one["type"] == kind:
                return str(one["id"])
    for kind in kinds:
        for one in known:
            if kind in CALLED and not one["type"] and re.search(CALLED[kind], one["name"], re.I):
                return str(one["id"])
    return ""


def roomiest(deck: Deck, known: list[dict[str, Any]]) -> str:
    """Of layouts with a title the one with the largest place for words."""
    some = [str(one["id"]) for one in known if usable(deck.package.xml(str(one["id"])))]
    ops = [{"op": "new_slide", "id": f"+{at}", "layout": name} for at, name in enumerate(some)]
    if not ops:
        return ""
    told = Deck(deck.package.save()).drafts(ops)

    def room(at: int) -> float:
        return max((shape["w"] * shape["h"] for shape in words(told, f"+{at}")), default=0)

    return some[max(range(len(some)), key=room)]


# Cards and steps


def enriched(deck: Deck, listing: Listing, style: str = "") -> None:
    """Adds the layouts that office/pptx.py picks for what's named or numbered, and says how new
    tables look: in this `style`, else like Aether's own in the deck's colours."""
    package = deck.package
    known = list(layouts(package, deck.part))
    if any(one["name"] == "Three Cards" and not one["type"] for one in known):
        return
    base = called(known, ("obj", "tx")) or roomiest(deck, known)
    master = listing.above(base, MASTER) if base else ""
    if not base or not master or (frame := framed(deck, base)) is None:
        return
    dressed(deck, frame, style)
    numbers = [
        int(one.get("id") or 0)
        for root in (
            listing.root,
            *(package.xml(one) for one in listed(package, deck.part, "sldMasterIdLst", MASTER)),
        )
        for one in root.iter()
        if local(one) in ("sldMasterId", "sldLayoutId")
    ]
    last = max([2**31, *numbers])
    raw = package.read(master)
    root = ET.fromstring(raw)
    order = root.find(p("sldLayoutIdLst"))
    if order is None:
        return
    for name, (behind, places) in specials(frame).items():
        last += 1
        fresh = listing.free(base)
        package.put(fresh, like(package.read(base), name, behind, places))
        package.put(leads(fresh), package.read(leads(base)))  # The same master, and its pictures.
        typed(package, fresh, f"{PML}.slideLayout+xml")
        target = posixpath.relpath(fresh, posixpath.dirname(master))
        said = {"id": str(last), f"{{{R}}}id": related(package, master, target, LAYOUT)}
        ET.SubElement(order, p("sldLayoutId"), said)
    package.put(master, serialize(raw, root))


def dressed(deck: Deck, frame: Frame, style: str) -> None:
    package = deck.package
    kinds = relationships(package, deck.part).values()
    part = next((target for kind, target, _ in kinds if kind.endswith("/tableStyles")), "")
    if not part or not package.has(part):
        return
    raw = package.read(part)
    root = ET.fromstring(raw)
    if not style:
        style = STYLE
        for one in [one for one in root if one.get("styleId") == STYLE]:
            root.remove(one)
        root.append(ET.fromstring(f"<x {NS}>{table_style(frame)}</x>")[0])
    root.set("def", style)
    package.put(part, serialize(raw, root))


def like(base: bytes, name: str, behind: str, places: str) -> bytes:
    """A layout with other places for words than another one. All else is as there."""
    root = ET.fromstring(base)
    for key in ("type", "matchingName"):
        root.attrib.pop(key, None)
    root.attrib |= {"preserve": "1", "userDrawn": "1"}
    own = root.find(p("cSld"))
    tree = own.find(p("spTree")) if own is not None else None
    if own is None or tree is None:
        raise NOWHERE
    own.set("name", name)
    for one in own.findall(p("extLst")):  # It's another one than that.
        own.remove(one)
    title = None
    for parent in list(tree.iter()):
        for shape in [one for one in parent if one.tag == p("sp")]:
            seat = holder(shape)
            if seat is None or (seat.get("type") or "") in FURNITURE:
                continue
            if (seat.get("type") or "") in TITLES:
                title = shape
            else:
                parent.remove(shape)
    children = list(tree)
    at = children.index(title) if title in children else len(children)
    last = max((int(one.get("id") or 0) for one in tree.iter(p("cNvPr"))), default=1)
    for shapes, down in ((places, 1), (behind, 0)):  # Those over the title first: `at` stays so.
        for step, shape in enumerate(ET.fromstring(f"<x {NS}>{shapes}</x>")):
            for one in shape.iter(p("cNvPr")):
                last += 1
                one.set("id", str(last))
            tree.insert(at + down + step, shape)
    return serialize(base, root)


def framed(deck: Deck, layout: str) -> Frame | None:
    """Where the words of a layout are, and which of the theme's colours do for cards on it."""
    told = Deck(deck.package.save()).drafts([{"op": "new_slide", "id": "+1", "layout": layout}])
    places = words(told)
    if not places:
        return None
    body = max(places, key=lambda shape: shape["w"] * shape["h"])
    left, top, right, bottom = body["insets"]
    box = (body["x"] + left, body["y"] + top, body["w"] - left - right, body["h"] - top - bottom)
    if box[2] < deck.width / 2 or box[3] < deck.height * 0.28:
        return None  # There's no room for cards.
    x, y, w, h = (round(one * EMU) for one in box)
    card, name, number = tones(deck.reader().layer(layout).theme)
    each = deck.width / 960
    line = colour(number, LIGHTER)
    return Frame((x, y, w, h), each, colour(*card), colour(name), colour(number), line)


def tones(theme: Theme) -> tuple[tuple[str, str], str, str]:
    """The colours of a card, of the names on it, and of the ground that a number stands on."""
    paper, ink = theme.tone("bg1"), theme.tone("tx1")
    some = {name: theme.tone(name) for name in ("bg2", "tx2", "accent1", "accent2", "tx1")}
    if contrast(paper, "#FFFFFF") > 4:  # A dark deck.
        card, ground = ("bg1", RAISED), mixed(paper, "#FFFFFF", 0.15)
    elif 1.04 < contrast(some["bg2"], paper) < 1.5 and contrast(some["bg2"], ink) > 7:
        card, ground = ("bg2", ""), some["bg2"]
    else:
        card, ground = ("accent1", TINT), mixed(paper, some["accent1"], 0.2)
    read = [one for one in ("accent1", "tx2", "accent2") if contrast(some[one], ground) >= 4.5]
    seen = [one for one in ("accent1", "tx2", "accent2") if contrast(some[one], paper) >= 3]
    return card, (read or ["tx1"])[0], (seen or ["tx1"])[0]


def light(tone: str) -> float:
    parts = [int(tone[at : at + 2], 16) / 255 for at in (1, 3, 5)]
    r, g, b = (one / 12.92 if one <= 0.04045 else ((one + 0.055) / 1.055) ** 2.4 for one in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: str, other: str) -> float:
    if not one or not other:
        return 1
    low, high = sorted((light(one), light(other)))
    return (high + 0.05) / (low + 0.05)


def mixed(one: str, other: str, share: float) -> str:
    """A bit of the other in one."""
    parts = [(int(one[at : at + 2], 16), int(other[at : at + 2], 16)) for at in (1, 3, 5)]
    return "#" + "".join(f"{round(low + (high - low) * share):02X}" for low, high in parts)


# A new deck


def begun(design: bytes, title: str = "", moment: datetime | None = None) -> bytes:
    """A deck in a design with one empty title slide."""
    deck = Deck(design)
    listing = Listing(deck.package, deck.part, deck.slides)
    known = list(layouts(deck.package, deck.part))
    first = called(known, ("title",)) or str(known[0]["id"])
    listing.put(listing.fresh(first), len(listing.slides))
    listing.only(listing.slides[-1])
    entitled(deck, title, moment)
    listing.save()
    return deck.package.save()


def entitled(deck: Deck, title: str, moment: datetime | None) -> None:
    """Says what a new deck is called and when it was made, not what the one was whose design it
    has."""
    said = properties(title, "Microsoft Office PowerPoint", moment)
    for name, xml in said.items():
        if deck.package.has(name):
            deck.package.put(name, f"{HEAD}{xml}".encode())


__all__ = ["P", "begun", "entitled", "taken"]

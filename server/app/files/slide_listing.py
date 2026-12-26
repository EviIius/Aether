"""The slides of a deck as it lists them: new ones from a layout or like another one, some taken
away, and all of them in another order.

A slide like another has charts, diagrams and notes of its own, and shares its pictures and its
layout. With one that goes goes all that only it had, and what led to it, from another slide or in a
custom show, does so no more. A deck's sections go on holding what stands between their first slide
and the next section's."""

from __future__ import annotations

import copy
import io
import posixpath
import re
import secrets
from collections.abc import Iterator
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from ..errors import AppError
from .drawing import EMU, A, R, local
from .ooxml import (
    CONTENT_TYPES,
    RELATED,
    Package,
    damaged,
    ended,
    fit,
    leads,
    reached,
    related,
    relationships,
    resolve,
    serialize,
    sweep,
    typed,
    unrelated,
)
from .slide_model import FURNITURE, LAYOUT, MASTER, SLIDE, P, holder, p

SLIDE_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
RELS_TYPE = "application/vnd.openxmlformats-package.relationships+xml"
P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
MOST = 400
TITLES = ("title", "ctrTitle")
# What a slide has for itself, and a copy of it too, by the end of how it leads there. All else
# more than one can lean on.
OWN = {
    *("chart", "chartEx", "chartUserShapes", "chartStyle", "chartColorStyle", "themeOverride"),
    *("package", "oleObject", "vmlDrawing", "control", "activeXControlBinary", "ctrlProp"),
    *("diagramData", "diagramLayout", "diagramQuickStyle", "diagramColors", "diagramDrawing"),
    *("notesSlide", "customXml", "tags"),
}
REMARKS = "comments"  # They're about the slide they were made on.


class Listing:
    """`slides` are the parts of a deck's slides in their order, and `part` is what lists them."""

    def __init__(self, package: Package, part: str, slides: list[str]) -> None:
        self.package, self.part, self.slides = package, part, list(slides)
        self.folder = posixpath.dirname(part)
        self.raw = package.read(part)
        self.root = ET.fromstring(self.raw)
        found = self.root.find(p("sldIdLst"))
        if found is None:  # A deck without slides. They're listed after the masters.
            found = ET.Element(p("sldIdLst"))
            masters = [at for at, one in enumerate(self.root) if local(one).endswith("MasterIdLst")]
            self.root.insert(max(masters, default=-1) + 1, found)
        self.list = found
        places = {
            name: target
            for name, (kind, target, outside) in relationships(package, part).items()
            if kind == SLIDE and not outside
        }
        wanted = set(slides)
        self.nodes = [one for one in found if places.get(one.get(f"{{{R}}}id") or "") in wanted]
        if len(self.nodes) != len(slides):
            raise damaged("presentation")
        self.before: set[str] | None = None  # What led somewhere before a slide went.

    def save(self) -> None:
        self.package.put(self.part, serialize(self.raw, self.root))
        if self.before is not None:
            sweep(self.package, self.before)

    # New ones

    def put(self, part: str, at: int) -> None:
        """Lists a slide as the one at this place."""
        if len(self.slides) >= MOST:
            raise AppError("file_too_large", "This deck has as many slides as it can.", 413)
        ended(self.package, "rels", RELS_TYPE)  # A few files say it of each of them.
        target = posixpath.relpath(part, self.folder or ".")
        taken = {int(one.get("id") or 0) for one in self.list}
        last = max({255, *taken}) + 1
        ident = last if last < 2**31 else next(n for n in range(256, 2**31) if n not in taken)
        rid = related(self.package, self.part, target, SLIDE)
        node = ET.Element(p("sldId"), {"id": str(ident), f"{{{R}}}id": rid})
        beside = self.nodes[at] if at < len(self.nodes) else None
        places = list(self.list)
        self.list.insert(places.index(beside) if beside is not None else len(places), node)
        self.slides.insert(at, part)
        self.nodes.insert(at, node)

    def fresh(
        self,
        layout: str,
        after: str = "",
        title: str = "",
        points: Any = (),
        beside: ET.Element | None = None,
    ) -> str:
        """A new slide with a layout's own placeholders: empty, ready to type into, or with a title
        and points. It has a number, a date and a footer if the one it comes after does, or those
        of `beside`."""
        part = self.free("ppt/slides/slide1.xml")
        size = self.root.find(p("sldSz"))
        w, h = ((size.get(key) if size is not None else None) for key in ("cx", "cy"))
        room = int(w or 960 * EMU), int(h or 540 * EMU)
        if beside is None and after:
            beside = self.package.xml(after)
        self.package.put(part, blank(self.package.xml(layout), room, title, list(points), beside))
        typed(self.package, part, SLIDE_TYPE)
        related(self.package, part, posixpath.relpath(layout, "ppt/slides"), LAYOUT)
        return part

    def usual(self, part: str) -> str:
        """The Title and Content layout of a slide's master, else the slide's own layout. A first
        slide has the first one there is."""
        if not part:
            return next((one["id"] for one in layouts(self.package, self.part)), "")
        own = self.above(part, LAYOUT)
        master = self.above(own, MASTER) if own else ""
        for kind, target, outside in relationships(self.package, master).values() if master else ():
            if kind == LAYOUT and not outside and self.package.has(target):
                if self.package.xml(target).get("type") == "obj":
                    return target
        return own

    def above(self, part: str, kind: str) -> str:
        for one, target, outside in relationships(self.package, part).values():
            if one == kind and not outside and self.package.has(target):
                return target
        return ""

    def like(self, part: str) -> str:
        """Another slide like this one."""
        made = self.twin(part, {})
        raw = self.package.read(made)
        root = ET.fromstring(raw)
        if marks := list(root.iter(f"{{{P14}}}creationId")):
            for one in marks:
                one.set("val", str(secrets.randbelow(2**32)))
            self.package.put(made, serialize(raw, root))
        return made

    def twin(self, part: str, made: dict[str, str]) -> str:
        """Another part like this one, with all that it has for itself."""
        if part in made:
            return made[part]
        fresh = made[part] = self.free(part)
        self.package.put(fresh, self.package.read(part))
        said = self.said(part)
        if said:
            typed(self.package, fresh, said)
        if not self.package.has(leads(part)):
            return fresh
        folder = posixpath.dirname(part)
        raw = self.package.read(leads(part))
        root = ET.fromstring(raw)
        for one in list(root):
            if one.get("TargetMode") == "External":
                continue
            kind = (one.get("Type") or "").rpartition("/")[2]
            target = self.package.at(resolve(folder, one.get("Target") or ""))
            if kind == REMARKS:
                root.remove(one)
            elif target in made or (kind in OWN and self.package.has(target)):
                # What's in there may lead back: notes say whose they are.
                one.set("Target", posixpath.relpath(self.twin(target, made), folder or "."))
        self.package.put(leads(fresh), serialize(raw, root, default=RELATED))
        return fresh

    def said(self, part: str) -> str:
        """What the file says a part is, when that isn't told by its ending."""
        for one in self.package.xml(CONTENT_TYPES):
            name = one.get("PartName")
            if name and self.package.at(resolve("", name)) == part:
                return one.get("ContentType") or ""
        return ""

    def free(self, like: str) -> str:
        """The next name for a part of that kind which nothing has."""
        stem, ending = posixpath.splitext(like)
        stem = re.sub(r"\d+$", "", stem)
        taken = {name.lower() for name in (*self.package.infos, *self.package.changed)}
        number = 1
        while f"{stem}{number}{ending}".lower() in taken:
            number += 1
        return f"{stem}{number}{ending}"

    # Away, and elsewhere

    def drop(self, part: str) -> None:
        """Takes a slide away, and all that leads to it."""
        if len(self.slides) <= 1:
            raise AppError("last_slide", "A deck keeps at least one slide.", 422)
        if self.before is None:
            self.before = reached(self.package)
        at = self.slides.index(part)
        node = self.nodes.pop(at)
        self.slides.pop(at)
        self.list.remove(node)
        name = node.get(f"{{{R}}}id") or ""
        for show in self.root.iter(p("sldLst")):
            for one in list(show):
                if one.get(f"{{{R}}}id") == name:
                    show.remove(one)
        unrelated(self.package, self.part, {name})
        for other in self.before - {part, self.part}:
            self.unlink(other, {part})

    def only(self, part: str) -> None:
        """Takes all slides away but one, which has no words that lead to them."""
        gone = {one for one in self.slides if one != part}
        if not gone:
            return
        if self.before is None:
            self.before = reached(self.package)
        names = set()
        for slide, node in list(zip(self.slides, self.nodes, strict=True)):
            if slide in gone:
                self.list.remove(node)
                names.add(node.get(f"{{{R}}}id") or "")
        self.nodes = [self.nodes[self.slides.index(part)]]
        self.slides = [part]
        unrelated(self.package, self.part, names)
        for other in self.before - gone - {self.part}:
            self.unlink(other, gone)

    def unlink(self, part: str, gone: set[str]) -> None:
        """Words that led to a slide are only words now."""
        names = {
            name
            for name, (kind, target, outside) in relationships(self.package, part).items()
            if kind == SLIDE and target in gone and not outside
        }
        if not names:
            return
        raw = self.package.read(part)
        root = ET.fromstring(raw)
        for one in list(root.iter()):
            for link in list(one):
                if local(link).startswith("hlink") and link.get(f"{{{R}}}id") in names:
                    one.remove(link)
        self.package.put(part, serialize(raw, root))
        unrelated(self.package, part, names)

    def order(self, parts: list[str]) -> None:
        """Puts the slides in this order, all of them."""
        nodes = dict(zip(self.slides, self.nodes, strict=True))
        if sorted(parts) != sorted(self.slides):
            raise AppError("file_changed", "The deck changed since it was opened.", 409)
        places = [at for at, one in enumerate(self.list) if one in self.nodes]
        self.slides, self.nodes = list(parts), [nodes[part] for part in parts]
        for at, node in zip(places, self.nodes, strict=True):
            self.list[at] = node

    def sections(self) -> None:
        """Sections follow each other, each from its first slide on. One that was put between those
        of another belongs to that now, and so does a new one. For when all are in their place."""
        order = [node.get("id") or "" for node in self.nodes]
        for listing in self.root.iter(f"{{{P14}}}sectionLst"):
            held: list[ET.Element] = []
            for section in listing:
                found = section.find(f"{{{P14}}}sldIdLst")
                if found is None:
                    found = ET.Element(f"{{{P14}}}sldIdLst")
                    section.insert(0, found)
                held.append(found)
            if not held or [one.get("id") for some in held for one in some] == order:
                continue
            was = {one.get("id") or "": at for at, some in enumerate(held) for one in some}
            known = [was.get(ident) for ident in order]
            stays = rising(known)
            now = min((known[at] or 0 for at in stays), default=0)
            for some in held:
                for one in list(some):
                    some.remove(one)
            for at, ident in enumerate(order):
                if at in stays:
                    now = known[at] or 0
                ET.SubElement(held[now], f"{{{P14}}}sldId", {"id": ident})


def rising(numbers: list[int | None]) -> set[int]:
    """The places of as many of them as there can be that don't fall."""
    best: dict[int, tuple[int, int]] = {}  # How many end there, and which one comes before.
    for at, number in enumerate(numbers):
        if number is None:
            continue
        most, last = 0, -1
        for one, (many, _) in best.items():
            if (numbers[one] or 0) <= number and many > most:
                most, last = many, one
        best[at] = most + 1, last
    found = set()
    at = max(best, key=lambda one: best[one][0], default=-1)
    while at >= 0:
        found.add(at)
        at = best[at][1]
    return found


def layouts(package: Package, part: str) -> Iterator[dict[str, Any]]:
    """The layouts that a deck's new slides can have, by its masters."""
    for number, master in enumerate(listed(package, part, "sldMasterIdLst", MASTER)):
        for layout in listed(package, master, "sldLayoutIdLst", LAYOUT):
            yield {"id": layout, "master": number, **named(package.read(layout))}


def listed(package: Package, part: str, name: str, kind: str) -> list[str]:
    """What a part leads to of a kind, in the order it lists them."""
    rels = relationships(package, part)
    found = package.xml(part).find(p(name))
    order = [one.get(f"{{{R}}}id") or "" for one in found] if found is not None else list(rels)
    some = (rels.get(one, ("", "", True)) for one in order)
    return [to for own, to, outside in some if own == kind and not outside and package.has(to)]


def named(raw: bytes) -> dict[str, str]:
    """What a layout is called, and which of PowerPoint's own it is. Both are said at its start."""
    kind = ""
    for _, one in ET.iterparse(io.BytesIO(raw), ("start",)):
        if local(one) == "sldLayout":
            kind = one.get("type") or ""
        elif local(one) == "cSld":
            return {"name": one.get("name") or "Layout", "type": kind}
    return {"name": "Layout", "type": kind}


def blank(
    layout: ET.Element,
    room: tuple[int, int],
    title: str = "",
    points: list[str] | None = None,
    beside: ET.Element | None = None,
) -> bytes:
    """A slide with a layout's own placeholders, empty or with these words (one paragraph for each
    line; two spaces in front put one a level lower)."""
    shapes = []
    number = 2
    lines = [line for line in points or [] if line.strip()]
    furniture = {
        (seat.get("type") or ""): shape
        for shape in (beside.iter(p("sp")) if beside is not None else ())
        if (seat := holder(shape)) is not None and seat.get("type") in FURNITURE
    }
    kept: dict[str, ET.Element] = {}
    for shape in layout.iter(p("sp")):
        seat = holder(shape)
        kind = (seat.get("type") or "") if seat is not None else ""
        if seat is None or (kind in FURNITURE and kind not in furniture):
            continue
        attrs = "".join(
            f" {key}={quoteattr(value)}"
            for key, value in seat.attrib.items()
            if key != "hasCustomPrompt"
        )
        known = shape.find(f"{p('nvSpPr')}/{p('cNvPr')}")
        label = quoteattr((known.get("name") if known is not None else "") or "Placeholder")
        text: list[str] = []
        if kind in TITLES:
            text, title = [title] if title else [], ""
        elif kind in ("", "obj", "body", "subTitle"):
            text, lines = lines, []
        elif kind in FURNITURE:
            kept[str(number)] = furniture[kind]
        shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name={label}/>'
            '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            f"<p:nvPr><p:ph{attrs}/></p:nvPr></p:nvSpPr><p:spPr/>" + body_of(text) + "</p:sp>"
        )
        number += 1
    left = [line for line in [title, *lines] if line]
    if left:  # The layout has no place for them: a text box where the content goes.
        width, height = room
        shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Text"/><p:cNvSpPr txBox="1"/>'
            f'<p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{width * 7 // 100}" '
            f'y="{height * 27 // 100}"/><a:ext cx="{width * 86 // 100}" '
            f'cy="{height * 60 // 100}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
            "</a:prstGeom><a:noFill/></p:spPr>" + body_of(left) + "</p:sp>"
        )
    raw = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<p:sld xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}"><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        + "".join(shapes)
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    ).encode()
    if not kept:
        return raw
    root = ET.fromstring(raw)
    for shape in root.iter(p("sp")):  # The same number, date and footer as the slide before.
        known = shape.find(f"{p('nvSpPr')}/{p('cNvPr')}")
        words = kept.get((known.get("id") if known is not None else "") or "")
        said = words.find(p("txBody")) if words is not None else None
        if said is None:
            continue
        for old in shape.findall(p("txBody")):
            shape.remove(old)
        fresh = copy.deepcopy(said)
        for one in list(fresh.iter()):
            for link in list(one):
                if local(link).startswith("hlink"):
                    one.remove(link)
        shape.append(fresh)
    return serialize(raw, root)


def body_of(lines: list[str]) -> str:
    """A shape's text: a paragraph for each line, or one empty one to type into."""
    paragraphs = []
    for line in lines:
        text = fit(line.strip())
        level = ' lvl="1"' if line.startswith(("  ", "\t")) else ""
        paragraphs.append(
            f'<a:p><a:pPr{level}/><a:r><a:rPr lang="en-US" dirty="0"/>'
            f"<a:t>{escape(text)}</a:t></a:r></a:p>"
        )
    empty = '<a:p><a:endParaRPr lang="en-US" dirty="0"/></a:p>'
    return "<p:txBody><a:bodyPr/><a:lstStyle/>" + ("".join(paragraphs) or empty) + "</p:txBody>"

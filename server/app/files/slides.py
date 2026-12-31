"""PowerPoint decks (.pptx) in Aether's file reader: the text edited paragraph by paragraph, what
stands on the slides moved, added and taken away (slide_things.py), and slides added, removed and
moved (slide_listing.py). How a slide looks is read in slide_model.py.

Editing rewrites a paragraph's runs, and every word that was there keeps its size, colour, font
and link, with bold, italic and underline as asked (slide_writing.py); a paragraph with a field (a
slide number, a date) is shown but locked. Charts, video and what a layout or master draws are left
as they are.
"""

from __future__ import annotations

import copy
import json
import re
import secrets
from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import R, a, points
from .ooxml import Package, damaged, reached, relationships, serialize, sweep, unrelated
from .pictures import held
from .slide_listing import MOST, Listing, layouts
from .slide_model import SLIDE, Reader, p
from .slide_things import KINDS, Things
from .slide_writing import Pen, changed, first_props

OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
# By where the slides are, one after the other, as a model says it.
STRUCTURE = {"add_slide", "delete_slide", "move_slide"}
# By what they're called, as the page says it.
ARRANGED = {"drop_slide", "order_slides"}


class Deck:
    """`find` gives a picture's file by its name, for those that are put on a slide."""

    def __init__(self, data: bytes, find: Callable[[str], bytes] | None = None) -> None:
        self.package, self.find = Package(data, "presentation"), find
        self.part = ""
        for kind, target, _ in relationships(self.package, "").values():
            if kind == OFFICE_DOCUMENT:
                self.part = target
        if not self.part or not self.package.has(self.part):
            raise damaged("presentation")
        root = self.package.xml(self.part)
        rels = relationships(self.package, self.part)
        size = root.find(p("sldSz"))
        self.width = points(size.get("cx") if size is not None else "12192000")
        self.height = points(size.get("cy") if size is not None else "6858000")
        self.slides: list[str] = []
        listing = root.find(p("sldIdLst"))
        for node in listing if listing is not None else []:
            kind, target, external = rels.get(node.get(f"{{{R}}}id") or "", ("", "", True))
            if kind == SLIDE and not external and self.package.has(target):
                self.slides.append(target)
        if len(self.slides) > MOST:
            raise AppError("file_too_large", "This deck has too many slides to open here.", 413)
        # What an edit calls them: by their numbers as the deck was opened, and new ones "+1".
        self.names = {str(at): part for at, part in enumerate(self.slides)}

    # Reading

    def model(self) -> dict[str, Any]:
        reader = self.reader()
        return {
            "kind": "slides",
            "size": {"width": self.width, "height": self.height},
            "slides": [reader.slide(index, part) for index, part in enumerate(self.slides)],
            "levels": reader.sets,
            "layouts": list(layouts(self.package, self.part)),
            "first": reader.first,
        }

    def reader(self) -> Reader:
        reader = Reader(self.package, self.part)
        reader.order = self.slides
        return reader

    def image(self, name: str) -> bytes:
        return held(self.package, name, "ppt/media/", "deck")

    # Editing

    def apply(self, ops: list[dict[str, Any]]) -> bytes:
        """New slides first, then what's on them, by the names it had as the deck was read, and
        then slides taken away and put in order."""
        made = [op for op in ops if op.get("op") == "new_slide"]
        slides = [op for op in ops if op.get("op") in STRUCTURE]
        arranged = [op for op in ops if op.get("op") in ARRANGED]
        text = [op for op in ops if op.get("op") not in {"new_slide", *STRUCTURE, *ARRANGED}]
        for some, work in (
            (made, self.make),
            (text, self.edit),
            (slides, self.restructure),
            (arranged, self.arrange),
        ):
            if some:
                work(some)
        if made or slides or arranged:
            listing = self.listing()
            listing.sections()
            listing.save()
        return self.package.save()

    def edit(self, ops: list[dict[str, Any]]) -> None:
        # The same walk that gave everything its name says which element that is.
        reader = self.reader()
        for name, part in self.told(ops).items():
            reader.slide(0, part, name)
        pen, things = Pen(self.package, reader, ops), self.things(reader)
        things.begin(ops)
        pen.props |= things.props
        pen.ends |= things.ends
        pen.letters |= {name: [] for name in things.ends}
        texts = dict(reader.texts)
        made: dict[str, tuple[str, ET.Element, ET.Element]] = {}
        kin: dict[str, str] = {}  # What each that was put in is like.

        def find(name: object) -> tuple[str, ET.Element, ET.Element]:
            found = made.get(str(name)) or reader.places.get(str(name))
            if found is None:
                raise changed()
            return found

        for op in ops[:5000]:
            kind, ident = op.get("op"), str(op.get("id") or "")
            if kind in KINDS:
                continue
            if kind == "insert":
                part, body, at = self.spot(op, find, things)
                into = str(op.get("into") or "")
                beside = str(op.get("before") or op.get("after") or into)
                like = str(op.get("like") or beside)
                if like not in reader.places and like not in reader.texts and like not in made:
                    like = into or kin.get(beside, beside)  # What it's like has gone since.
                kin[ident] = like
                runs = [pen.known(run, like) for run in op.get("runs") or []]
                own = texts.get(into)  # Or it's another cell.
                model = (made.get(like) or reader.places.get(like) or (None, None, None))[2]
                fresh = ET.Element(a("p"))
                if like in reader.texts:  # As that was, and with what's said of this one.
                    pen.dress(fresh, like, op.get("look") or {})
                elif model is not None and (props := model.find(a("pPr"))) is not None:
                    fresh.append(copy.deepcopy(props))
                base = first_props(model) if model is not None else None
                if "runs" not in op and model is not None:
                    fresh = copy.deepcopy(model)  # One that can't be typed into.
                else:
                    pen.write(part, fresh, runs, own or texts.get(like), base=base)
                body.insert(at, fresh)
                made[ident] = part, body, fresh
                if own or like in texts:
                    texts[ident] = own or texts[like]
                things.touched.add(part)
                continue
            part, body, para = find(op.get("after") if kind == "add_row" else ident)
            if kind == "set":
                if not self.editable(para):
                    raise AppError("paragraph_locked", "That text can't be edited here.", 422)
                pen.write(part, para, op.get("runs") or [], texts.get(ident))
            elif kind == "look":
                pen.dress(para, ident, op.get("look") or {})
            elif kind == "delete":
                if len(body.findall(a("p"))) <= 1:
                    pen.write(part, para, [])
                else:
                    body.remove(para)
            elif kind == "add_row":
                body, fresh = self.add_row(reader, pen, part, body, op.get("cells") or [])
                made[ident] = part, body, fresh
            elif kind == "delete_row":
                self.delete_row(reader.own[part].root, body)
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
            things.touched.add(part)
        things.end(ops)
        before = reached(self.package)
        for part in things.touched:
            was = self.package.read(part)
            self.package.put(part, serialize(was, reader.own[part].root))
            unrelated(self.package, part, self.unnamed(part, was))
        sweep(self.package, before)

    def told(self, ops: list[dict[str, Any]]) -> dict[str, str]:
        """The slides that edits say anything of, by what they're called."""
        names = set(re.findall(r"\bs(\+?\d+)[opt]\d", json.dumps(ops)))
        names |= {str(op["slide"]) for op in ops if "slide" in op}
        return {name: part for name, part in self.names.items() if name in names}

    def unnamed(self, part: str, was: bytes) -> set[str]:
        """What a slide had and has no more: a picture's file goes with the picture."""
        rels, now = relationships(self.package, part), self.package.read(part)
        said = {name: f'"{name}"'.encode() for name in rels}
        gone = {name for name, one in said.items() if one in was and one not in now}
        for name in list(gone):
            kind, target, _ = rels[name]
            if kind.endswith("/diagramData"):  # It says itself where it's drawn.
                drawn = re.search(rb'relId="(\w+)"', self.package.read(target))
                gone |= {drawn[1].decode()} & rels.keys() if drawn else set()
        return gone

    def things(self, reader: Reader) -> Things:
        return Things(self.package, reader, self.names, self.find)

    def looks(self, ops: list[dict[str, Any]]) -> dict[str, list[Any]]:
        """How the shapes will look of what some edits put somewhere: an arrow that's made longer
        has another outline, and a chart room for more marks. They aren't made. Of a group that's
        taken apart, it's all that came out (`parts`), and which lines hold on to that (`held`)."""
        if made := [op for op in ops if op.get("op") == "new_slide"]:
            self.make(made)
        wanted = self.told(ops)
        reader = self.reader()
        for name, part in wanted.items():
            reader.slide(0, part, name)
        things = self.things(reader)
        things.begin([op for op in ops if op.get("op") != "new_slide"])
        for part in wanted.values():
            self.package.put(part, serialize(self.package.read(part), reader.own[part].root))
        fresh, found = self.reader(), dict[str, list[Any]]()
        told = {part: (name, fresh.slide(0, part, name)) for name, part in wanted.items()}
        if any("shape" in op for op in ops):  # What's written in those is at their own levels.
            found["levels"] = fresh.sets
        asked = {str(op.get("id") or "") for op in ops if op.get("op") in KINDS[:2]}
        names = things.called({part: name for part, (name, _) in told.items()})
        for place, name in names.items():
            if name in asked:
                shapes = told[things.known[name].layer.part][1]["shapes"]
                found[name] = [one for one in shapes if one.get("thing") == place]
        if things.apart:
            found |= things.came_out(names, [slide for _, slide in told.values()])
        return found

    def drafts(self, ops: list[dict[str, Any]]) -> dict[str, Any]:
        """How new slides will look, by what the page calls them. They aren't made."""
        self.make(ops)
        reader = self.reader()
        names = [name for name in self.names if name.startswith("+")]
        slides = {name: reader.slide(len(self.slides), self.names[name], name) for name in names}
        return {"slides": slides, "levels": reader.sets}

    def spot(
        self,
        op: dict[str, Any],
        find: Callable[[object], tuple[str, ET.Element, ET.Element]],
        things: Things,
    ) -> tuple[str, ET.Element, int]:
        """Where a new paragraph goes: beside another one, or as the first `into` something that's
        new itself, in place of what's in there."""
        if into := str(op.get("into") or ""):
            if into not in things.bodies:
                raise changed()
            part, body = things.bodies[into]
            for para in body.findall(a("p")):
                body.remove(para)
            return part, body, len(body)
        part, body, beside = find(op.get("before") or op.get("after"))
        return part, body, list(body).index(beside) + (0 if op.get("before") else 1)

    def row_of(self, root: ET.Element, body: ET.Element) -> tuple[ET.Element, ...]:
        """The frame, the table and the row a cell's words stand in."""
        for frame in root.iter(p("graphicFrame")):
            for table in frame.iter(a("tbl")):
                for row in table.findall(a("tr")):
                    if any(cell.find(a("txBody")) is body for cell in row):
                        if any(cell.get("rowSpan") or cell.get("vMerge") for cell in row):
                            raise AppError(
                                "paragraph_locked",
                                "Rows with merged cells can only be changed in PowerPoint.",
                                422,
                            )
                        return frame, table, row
        raise AppError("bad_input", "That isn't in a table.", 422)

    def add_row(
        self,
        reader: Reader,
        pen: Pen,
        part: str,
        body: ET.Element,
        cells: list[list[dict[str, Any]]],
    ) -> tuple[ET.Element, ET.Element]:
        """A row after the one these words stand in, which it looks like; after the first one it
        looks like the row below."""
        frame, table, row = self.row_of(reader.own[part].root, body)
        rows = table.findall(a("tr"))
        at = rows.index(row)
        model = rows[1] if at == 0 and len(rows) > 1 else row
        if model is not row:
            self.row_of(reader.own[part].root, first_body(model))
        texts = {id(one[2]): reader.texts[ident] for ident, one in reader.places.items()}
        fresh = copy.deepcopy(model)
        places = fresh.findall(a("tc"))
        if len(cells) > len(places):
            raise AppError("bad_input", f"That table has {len(places)} columns.", 422)
        for index, (cell, like) in enumerate(zip(places, model.findall(a("tc")), strict=True)):
            words, was = cell.find(a("txBody")), like.find(a("txBody"))
            if words is None or was is None:
                continue
            first, *others = words.findall(a("p"))
            for other in others:
                words.remove(other)
            text = texts.get(id(was.find(a("p"))))
            pen.write(part, first, cells[index] if index < len(cells) else [], text)
        for mark in fresh.iter():
            if mark.tag.endswith("}rowId"):  # PowerPoint wants these to be unlike any other.
                mark.set("val", str(secrets.randbelow(2**32)))
        table.insert(list(table).index(row) + 1, fresh)
        grown(frame, int(model.get("h") or 0))
        made = first_body(fresh)
        return made, made.findall(a("p"))[0]

    def delete_row(self, root: ET.Element, body: ET.Element) -> None:
        frame, table, row = self.row_of(root, body)
        if len(table.findall(a("tr"))) > 1:
            table.remove(row)
            grown(frame, -int(row.get("h") or 0))
            return
        for holder in root.iter():
            if frame in list(holder):
                holder.remove(frame)
                return

    # Slides added, removed and moved

    def listing(self) -> Listing:
        return Listing(self.package, self.part, self.slides)

    def make(self, ops: list[dict[str, Any]]) -> None:
        """New slides, at the end for now: from a layout, or like one that was there when the deck
        was opened, and as that was."""
        listing = self.listing()
        for op in ops:
            name = str(op.get("id") or "")
            if not name.startswith("+") or name in self.names:
                raise changed()
            if "like" in op:
                part = listing.like(self.named(op["like"]))
            else:
                last = listing.slides[-1] if listing.slides else ""
                after = self.named(op["after"]) if "after" in op else last
                part = listing.fresh(self.layout(op, listing.usual(after)), after)
            listing.put(part, len(listing.slides))
            self.names[name] = part
        listing.save()
        self.slides = listing.slides

    def layout(self, op: dict[str, Any], usual: str) -> str:
        """The layout that's asked for, or the one a slide has when none is."""
        asked = str(op.get("layout") or usual)
        if not asked:
            raise AppError("slide_layout_missing", "This deck has no layout to add from.", 422)
        if asked != usual and all(one["id"] != asked for one in layouts(self.package, self.part)):
            raise changed()
        return asked

    def arrange(self, ops: list[dict[str, Any]]) -> None:
        """Takes slides away, and puts those that stay in their order."""
        listing = self.listing()
        for op in ops:
            if op.get("op") == "drop_slide":
                part = self.named(op.get("slide"))
                if part not in listing.slides:
                    raise changed()
                listing.drop(part)
        for op in ops:
            if op.get("op") == "order_slides":
                listing.order([self.named(name) for name in op.get("all") or []])
        listing.save()
        self.slides = listing.slides

    def named(self, name: object) -> str:
        """The part of a slide, by the number it had when the deck was opened, or by the name the
        page gave a new one."""
        found = self.names.get(str(name))
        if found is None:
            raise changed()
        return found

    def restructure(self, ops: list[dict[str, Any]]) -> None:
        """One after the other, by where the slides are then."""
        listing = self.listing()
        for op in ops[:100]:
            kind, count = op.get("op"), len(listing.slides)
            if kind == "add_slide":
                after = max(-1, min(int(op.get("after", count - 1)), count - 1))
                beside = listing.slides[max(after, 0)] if count else ""
                layout = self.layout({}, listing.usual(beside))
                words = str(op.get("title") or ""), op.get("points") or []
                listing.put(listing.fresh(layout, beside, *words), after + 1)
            elif kind == "delete_slide":
                index = int(op.get("slide", -1))
                if not 0 <= index < count:
                    raise changed()
                listing.drop(listing.slides[index])
            elif kind == "move_slide":
                index, to = int(op.get("slide", -1)), int(op.get("to", -1))
                if not (0 <= index < count and 0 <= to < count):
                    raise changed()
                parts = list(listing.slides)
                parts.insert(to, parts.pop(index))
                listing.order(parts)
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
        listing.save()
        self.slides = listing.slides

    def editable(self, para: ET.Element) -> bool:
        return all(child.tag in (a("pPr"), a("r"), a("br"), a("endParaRPr")) for child in para)


def first_body(row: ET.Element) -> ET.Element:
    found = next(row.iter(a("txBody")), None)
    if found is None or not found.findall(a("p")):
        raise AppError("bad_input", "That row has no words.", 422)
    return found


def grown(frame: ET.Element, height: int) -> None:
    """A table's frame is as high as its rows."""
    size = frame.find(f"{p('xfrm')}/{a('ext')}")
    if size is not None:
        size.set("cy", str(max(0, int(size.get("cy") or 0) + height)))

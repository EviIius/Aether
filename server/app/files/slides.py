"""PowerPoint decks (.pptx) in Aether's file reader: the text edited paragraph by paragraph,
and slides added, removed and moved. How a slide looks is read in slide_model.py.

Editing rewrites a paragraph's runs, and every word that was there keeps its size, colour, font
and link, with bold, italic and underline as asked; a paragraph with a field (a slide number, a
date) is shown but locked. Charts, video and what a layout or master draws are left as they are.
"""

from __future__ import annotations

import copy
import posixpath
import re
import secrets
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from ..errors import AppError
from .drawing import EMU, A, R, a, points
from .ooxml import Package, damaged, relationships, resolve, serialize
from .slide_model import LAYOUT, MASTER, NOTES, PICTURES, P, Reader, p
from .words import Dressed, dressed, origins

OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
SLIDE_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
STRUCTURE = {"add_slide", "delete_slide", "move_slide"}
# Placeholders a new slide leaves to the master (dates, footers, slide numbers).
FURNITURE = {"dt", "ftr", "sldNum", "hdr"}
MAX_SLIDES = 400
NOTHING = (False, False)  # Neither bold nor italic.


class Deck:
    def __init__(self, data: bytes) -> None:
        self.package = Package(data, "presentation")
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
        if len(self.slides) > MAX_SLIDES:
            raise AppError("file_too_large", "This deck has too many slides to open here.", 413)

    # Reading

    def model(self) -> dict[str, Any]:
        reader = Reader(self.package, self.part)
        return {
            "kind": "slides",
            "size": {"width": self.width, "height": self.height},
            "slides": [reader.slide(index, part) for index, part in enumerate(self.slides)],
        }

    def image(self, name: str) -> bytes:
        if not name.startswith("ppt/media/") or name[name.rfind(".") :].lower() not in PICTURES:
            raise AppError("not_found", "That picture isn't in this deck.", 404)
        try:
            return self.package.read(name)
        except KeyError:
            raise AppError("not_found", "That picture isn't in this deck.", 404) from None

    # Editing

    def apply(self, ops: list[dict[str, Any]]) -> bytes:
        """Text edits by paragraph id first (ids are as the deck was read), then slides added,
        removed or moved, in order."""
        text = [op for op in ops if op.get("op") not in STRUCTURE]
        slides = [op for op in ops if op.get("op") in STRUCTURE]
        if text:
            self.edit_text(text)
        if slides:
            self.restructure(slides)
        return self.package.save()

    def edit_text(self, ops: list[dict[str, Any]]) -> None:
        # The same walk that gave the paragraphs their ids says which element each one is.
        reader = Reader(self.package, self.part)
        for number, part in enumerate(self.slides):
            reader.slide(number, part)
        index_of, bold = reader.places, reader.marked
        changed: set[str] = set()
        made: dict[str, tuple[str, ET.Element, ET.Element]] = {}
        for op in ops[:5000]:
            kind = op.get("op")
            ident = str(
                (
                    op.get("before") or op.get("after")
                    if kind in ("insert", "add_row")
                    else op.get("id")
                )
                or ""
            )
            found = made.get(ident) or index_of.get(ident)
            if found is None:
                raise AppError("file_changed", "The deck changed since it was opened.", 409)
            part, body, para = found
            if kind == "set":
                if not self.editable(para):
                    raise AppError("paragraph_locked", "That text can't be edited here.", 422)
                self.write(para, op.get("runs") or [], marked=bold.get(ident, NOTHING))
            elif kind == "insert":
                like = str(op.get("like") or "")
                if like not in made and like not in index_of:
                    like = ident
                model = (made.get(like) or index_of.get(like) or found)[2]
                fresh = ET.Element(a("p"))
                props = model.find(a("pPr"))
                if props is not None:
                    fresh.append(copy.deepcopy(props))
                look = bold.get(like, NOTHING)
                self.write(fresh, op.get("runs") or [], base=first_props(model), marked=look)
                children = list(body)
                body.insert(children.index(para) + (0 if op.get("before") else 1), fresh)
                made[str(op.get("id"))] = (part, body, fresh)
                bold[str(op.get("id"))] = look
            elif kind == "delete":
                paragraphs = body.findall(a("p"))
                if len(paragraphs) <= 1:
                    self.write(para, [])
                else:
                    body.remove(para)
            elif kind == "add_row":
                body, fresh = self.add_row(reader, part, body, op.get("cells") or [])
                made[str(op.get("id"))] = (part, body, fresh)
            elif kind == "delete_row":
                self.delete_row(reader.roots[part], body)
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
            changed.add(part)
        for part in changed:
            self.package.put(part, serialize(self.package.read(part), reader.roots[part]))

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
        self, reader: Reader, part: str, body: ET.Element, cells: list[list[dict[str, Any]]]
    ) -> tuple[ET.Element, ET.Element]:
        """A row after the one these words stand in, which it looks like; after the first one it
        looks like the row below."""
        frame, table, row = self.row_of(reader.roots[part], body)
        rows = table.findall(a("tr"))
        at = rows.index(row)
        model = rows[1] if at == 0 and len(rows) > 1 else row
        if model is not row:
            self.row_of(reader.roots[part], first_body(model))
        looks = {id(one[2]): reader.marked[ident] for ident, one in reader.places.items()}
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
            look = looks.get(id(was.find(a("p"))), NOTHING)
            self.write(first, cells[index] if index < len(cells) else [], marked=look)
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

    def restructure(self, ops: list[dict[str, Any]]) -> None:
        pres_raw = self.package.read(self.part)
        pres = ET.fromstring(pres_raw)
        folder, _, name = self.part.rpartition("/")
        rels_part = f"{folder}/_rels/{name}.rels" if folder else f"_rels/{name}.rels"
        rels_raw = self.package.read(rels_part)
        rels = ET.fromstring(rels_raw)
        types_raw = self.package.read("[Content_Types].xml")
        types = ET.fromstring(types_raw)
        listing = pres.find(p("sldIdLst"))
        if listing is None:
            raise damaged("presentation")
        slides = list(self.slides)
        nodes = self.slide_nodes(listing, rels, folder)
        for op in ops[:100]:
            kind = op.get("op")
            if kind == "add_slide":
                if len(slides) >= MAX_SLIDES:
                    raise AppError("file_too_large", "This deck has as many slides as it can.", 413)
                after = max(-1, min(int(op.get("after", len(slides) - 1)), len(slides) - 1))
                model = slides[after] if after >= 0 else (slides[0] if slides else "")
                layout = self.layout_for_new(model)
                if not layout:
                    raise AppError(
                        "slide_layout_missing", "This deck has no layout to add from.", 422
                    )
                taken = {n for n in self.package.order} | set(self.package.changed)
                number = 1
                while f"ppt/slides/slide{number}.xml" in taken:
                    number += 1
                part = f"ppt/slides/slide{number}.xml"
                self.package.put(
                    part, self.new_slide(layout, str(op.get("title") or ""), op.get("points") or [])
                )
                self.package.put(
                    f"ppt/slides/_rels/slide{number}.xml.rels",
                    (
                        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
                        f'<Relationships xmlns="{RELS}"><Relationship Id="rId1" Type="{LAYOUT}" '
                        f"Target={quoteattr(posixpath.relpath(layout, 'ppt/slides'))}/>"
                        "</Relationships>"
                    ).encode(),
                )
                ids = [item.get("Id") or "" for item in rels]
                serial = 1 + max(
                    [int(m.group(1)) for i in ids if (m := re.fullmatch(r"rId(\d+)", i))] or [0]
                )
                rid = f"rId{serial}"
                ET.SubElement(
                    rels,
                    f"{{{RELS}}}Relationship",
                    {"Id": rid, "Type": SLIDE, "Target": posixpath.relpath(part, folder or ".")},
                )
                ident = 1 + max([int(n.get("id") or 0) for n in listing] or [255])
                node = ET.Element(p("sldId"), {"id": str(max(ident, 256)), f"{{{R}}}id": rid})
                listing.insert(after + 1, node)
                nodes.insert(after + 1, node)
                slides.insert(after + 1, part)
                ET.SubElement(
                    types,
                    f"{{{TYPES}}}Override",
                    {"PartName": f"/{part}", "ContentType": SLIDE_TYPE},
                )
            elif kind == "delete_slide":
                index = int(op.get("slide", -1))
                if not 0 <= index < len(slides):
                    raise AppError("file_changed", "The deck changed since it was opened.", 409)
                if len(slides) <= 1:
                    raise AppError("last_slide", "A deck keeps at least one slide.", 422)
                part = slides.pop(index)
                node = nodes.pop(index)
                listing.remove(node)
                link = node.get(f"{{{R}}}id")
                for relation in list(rels):
                    if relation.get("Id") == link:
                        rels.remove(relation)
                gone = {part}
                for k, target, external in relationships(self.package, part).values():
                    if k == NOTES and not external:
                        gone.add(target)
                for member in list(gone):
                    owner, _, leaf = member.rpartition("/")
                    gone.add(f"{owner}/_rels/{leaf}.rels")
                for member in gone:
                    if self.package.has(member):
                        self.package.remove(member)
                for override in list(types):
                    if (override.get("PartName") or "").lstrip("/") in gone:
                        types.remove(override)
            elif kind == "move_slide":
                index = int(op.get("slide", -1))
                to = int(op.get("to", -1))
                if not (0 <= index < len(slides) and 0 <= to < len(slides)):
                    raise AppError("file_changed", "The deck changed since it was opened.", 409)
                node = nodes.pop(index)
                slides.insert(to, slides.pop(index))
                nodes.insert(to, node)
                listing.remove(node)
                listing.insert(to, node)
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
        self.slides = slides
        self.package.put(self.part, serialize(pres_raw, pres))
        self.package.put(rels_part, serialize(rels_raw, rels, default=RELS))
        self.package.put("[Content_Types].xml", serialize(types_raw, types, default=TYPES))

    def slide_nodes(self, listing: ET.Element, rels: ET.Element, folder: str) -> list[ET.Element]:
        """The sldId elements in the same order as `self.slides`."""
        targets = {
            item.get("Id"): resolve(folder, item.get("Target") or "")
            for item in rels
            if item.get("Type") == SLIDE
        }
        nodes = [
            node for node in listing if targets.get(node.get(f"{{{R}}}id")) in set(self.slides)
        ]
        if len(nodes) != len(self.slides):
            raise damaged("presentation")
        return nodes

    def layout_for_new(self, model: str) -> str:
        """The Title and Content layout of the slide's master, else the slide's own layout."""
        if not model:
            return ""
        own = next(
            (t for k, t, e in relationships(self.package, model).values() if k == LAYOUT and not e),
            "",
        )
        if not own or not self.package.has(own):
            return ""
        master = next(
            (t for k, t, e in relationships(self.package, own).values() if k == MASTER and not e),
            "",
        )
        if master and self.package.has(master):
            for k, target, external in relationships(self.package, master).values():
                if k == LAYOUT and not external and self.package.has(target):
                    if self.package.xml(target).get("type") == "obj":
                        return target
        return own

    def new_slide(self, layout: str, title: str = "", points: list[str] | None = None) -> bytes:
        """A slide with the layout's own placeholders: empty, ready to type into, or with a
        title and points, one paragraph each (two spaces in front put one a level lower)."""
        root = self.package.xml(layout)
        shapes = []
        number = 2
        lines = [line for line in points or [] if line.strip()]
        for shape in root.iter(p("sp")):
            ph = shape.find(f"{p('nvSpPr')}/{p('nvPr')}/{p('ph')}")
            kind = (ph.get("type") or "") if ph is not None else ""
            if ph is None or kind in FURNITURE:
                continue
            attrs = "".join(f" {key}={quoteattr(value)}" for key, value in ph.attrib.items())
            named = shape.find(f"{p('nvSpPr')}/{p('cNvPr')}")
            label = quoteattr((named.get("name") if named is not None else "") or "Placeholder")
            text: list[str] = []
            if kind in ("title", "ctrTitle"):
                text, title = [title] if title else [], ""
            elif kind in ("", "obj", "body", "subTitle"):
                text, lines = lines, []
            shapes.append(
                f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name={label}/>'
                '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                f"<p:nvPr><p:ph{attrs}/></p:nvPr></p:nvSpPr><p:spPr/>" + body_of(text) + "</p:sp>"
            )
            number += 1
        left = [line for line in [title, *lines] if line]
        if left:  # The layout has no place for them: a text box where the content goes.
            width, height = int(self.width * EMU), int(self.height * EMU)
            shapes.append(
                f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Text"/><p:cNvSpPr txBox="1"/>'
                f'<p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{width * 7 // 100}" '
                f'y="{height * 27 // 100}"/><a:ext cx="{width * 86 // 100}" '
                f'cy="{height * 60 // 100}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
                "</a:prstGeom><a:noFill/></p:spPr>" + body_of(left) + "</p:sp>"
            )
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
            f'<p:sld xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}"><p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            + "".join(shapes)
            + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
        ).encode()

    def editable(self, para: ET.Element) -> bool:
        return all(child.tag in (a("pPr"), a("r"), a("br"), a("endParaRPr")) for child in para)

    def write(
        self,
        para: ET.Element,
        runs: list[dict[str, Any]],
        base: ET.Element | None = None,
        marked: tuple[bool, bool] = NOTHING,
    ) -> None:
        """Replace a paragraph's text, keeping the look of every word that was there. `marked`:
        whether its words are bold and italic when they say nothing."""
        there = looks(para)
        if base is None:
            base = first_props(para)
        end = para.find(a("endParaRPr"))
        for child in list(para):
            if child.tag not in (a("pPr"), a("endParaRPr")):
                para.remove(child)
        if end is not None:
            para.remove(end)
        wanted = [(str(item.get("text") or "")[:20_000], item) for item in runs[:2000]]
        was = origins("".join(char for char, _, _ in there), "".join(text for text, _ in wanted))
        at = 0
        for text, item in wanted:
            for piece, props in dressed(text, was[at : at + len(text)], there, "", base):
                for number, line in enumerate(piece.split("\n")):
                    if number:
                        para.append(ET.Element(a("br")))
                    if line:
                        para.append(self.run(line, props, item, marked))
            at += len(text)
        if end is not None:
            para.append(end)

    def run(
        self,
        text: str,
        base: ET.Element | None,
        item: dict[str, Any],
        marked: tuple[bool, bool] = NOTHING,
    ) -> ET.Element:
        run = ET.Element(a("r"))
        props = copy.deepcopy(base) if base is not None else ET.Element(a("rPr"), {"lang": "en-US"})
        for key, already in zip(("b", "i"), marked, strict=True):
            if bool(item.get(key)) == already:  # As it is when nothing is said.
                if props.get(key) not in (None, "1" if already else "0"):
                    props.set(key, "1" if already else "0")
            else:
                props.set(key, "1" if item.get(key) else "0")
        if item.get("u"):
            props.set("u", "sng")
        elif props.get("u") not in (None, "none"):
            props.set("u", "none")
        run.append(props)
        node = ET.SubElement(run, a("t"))
        node.text = "".join(ch for ch in text if ch.isprintable() or ch == "\t")
        return run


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


def body_of(lines: list[str]) -> str:
    """A shape's text: a paragraph for each line, or one empty one to type into."""
    paragraphs = []
    for line in lines:
        text = "".join(ch for ch in line.strip() if ch.isprintable())
        level = ' lvl="1"' if line.startswith(("  ", "\t")) else ""
        paragraphs.append(
            f'<a:p><a:pPr{level}/><a:r><a:rPr lang="en-US" dirty="0"/>'
            f"<a:t>{escape(text)}</a:t></a:r></a:p>"
        )
    empty = '<a:p><a:endParaRPr lang="en-US" dirty="0"/></a:p>'
    return "<p:txBody><a:bodyPr/><a:lstStyle/>" + ("".join(paragraphs) or empty) + "</p:txBody>"


def looks(para: ET.Element) -> list[Dressed]:
    """Every character of a paragraph's text with the properties of the run it's in."""
    found: list[Dressed] = []
    for child in para:
        if child.tag == a("r"):
            text = "".join(t.text or "" for t in child.findall(a("t")))
        elif child.tag == a("br"):
            text = "\n"
        else:
            continue
        found.extend((char, child.find(a("rPr")), "") for char in text)
    return found


def first_props(para: ET.Element) -> ET.Element | None:
    for run in para.findall(a("r")):
        props = run.find(a("rPr"))
        if props is not None:
            return copy.deepcopy(props)
    end = para.find(a("endParaRPr"))
    if end is not None:
        props = copy.deepcopy(end)
        props.tag = a("rPr")
        return props
    return None

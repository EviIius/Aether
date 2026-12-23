"""PowerPoint decks (.pptx) in Aether's file reader: each slide's text boxes, pictures and
fills, placed where PowerPoint places them, with the text editable paragraph by paragraph.

A shape without its own position takes its placeholder's from the slide layout, then the
master. Colours come from the deck's theme. Editing rewrites a paragraph's runs, and every
word that was there keeps its size, colour, font and link, with bold, italic and underline as
asked; a paragraph with a field (a slide number, a date) is shown but locked. Tables, charts,
SmartArt and video are shown as boxes, left as they are.
"""

from __future__ import annotations

import copy
import posixpath
import re
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from ..errors import AppError
from .ooxml import Package, damaged, relationships, resolve, serialize
from .words import Dressed, dressed, origins

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
LAYOUT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"
MASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster"
THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"
IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
NOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
SLIDE_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
STRUCTURE = {"add_slide", "delete_slide", "move_slide"}
# Placeholders a new slide leaves to the master (dates, footers, slide numbers).
FURNITURE = {"dt", "ftr", "sldNum", "hdr"}
EMU = 12_700  # per point
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
MAX_SLIDES = 400


def p(tag: str) -> str:
    return f"{{{P}}}{tag}"


def a(tag: str) -> str:
    return f"{{{A}}}{tag}"


def points(value: str | None) -> float:
    try:
        return round(int(value or 0) / EMU, 1)
    except ValueError:
        return 0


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
        self.themes: dict[str, dict[str, str]] = {}

    # Reading

    def model(self) -> dict[str, Any]:
        slides = []
        for index, part in enumerate(self.slides):
            slides.append(self.slide(index, part))
        return {
            "kind": "slides",
            "size": {"width": self.width, "height": self.height},
            "slides": slides,
        }

    def chain(self, part: str) -> tuple[list[tuple[str, ET.Element]], dict[str, str]]:
        """The slide, its layout and its master (part, root), and the master's theme colours."""
        found = [(part, self.package.xml(part))]
        current = part
        for kind in (LAYOUT, MASTER):
            rels = relationships(self.package, current)
            target = next((t for k, t, e in rels.values() if k == kind and not e), "")
            if not target or not self.package.has(target):
                break
            found.append((target, self.package.xml(target)))
            current = target
        colours: dict[str, str] = {}
        rels = relationships(self.package, current)
        theme = next((t for k, t, e in rels.values() if k == THEME and not e), "")
        if theme and self.package.has(theme):
            if theme not in self.themes:
                scheme = self.package.xml(theme).find(f".//{a('clrScheme')}")
                table: dict[str, str] = {}
                for child in scheme if scheme is not None else []:
                    name = child.tag.split("}")[-1]
                    rgb = child.find(a("srgbClr"))
                    system = child.find(a("sysClr"))
                    if rgb is not None:
                        table[name] = rgb.get("val") or ""
                    elif system is not None:
                        table[name] = system.get("lastClr") or ""
                self.themes[theme] = table
            colours = self.themes[theme]
        return found, colours

    def colour(self, node: ET.Element | None, scheme: dict[str, str]) -> str:
        if node is None:
            return ""
        rgb = node.find(a("srgbClr"))
        if rgb is not None and rgb.get("val"):
            return f"#{rgb.get('val')}"
        named = node.find(a("schemeClr"))
        if named is not None:
            key = {"tx1": "dk1", "tx2": "dk2", "bg1": "lt1", "bg2": "lt2"}.get(
                named.get("val") or "", named.get("val") or ""
            )
            value = scheme.get(key, "")
            return f"#{value}" if value else ""
        return ""

    def slide(self, index: int, part: str) -> dict[str, Any]:
        chain, scheme = self.chain(part)
        root = chain[0][1]
        shapes: list[dict[str, Any]] = []
        counter = [0]
        tree = root.find(f"{p('cSld')}/{p('spTree')}")
        placeholders = self.placeholders(chain[1:])
        self.walk(tree, index, part, shapes, counter, placeholders, scheme, (0.0, 0.0, 1.0, 1.0))
        background = ""
        for _, layer in chain:
            fill = layer.find(f"{p('cSld')}/{p('bg')}/{p('bgPr')}/{a('solidFill')}")
            if fill is not None:
                background = self.colour(fill, scheme)
                break
        notes = ""
        rels = relationships(self.package, part)
        target = next((t for k, t, e in rels.values() if k == NOTES and not e), "")
        if target and self.package.has(target):
            notes_root = self.package.xml(target)
            for shape in notes_root.iter(p("sp")):
                ph = shape.find(f"{p('nvSpPr')}/{p('nvPr')}/{p('ph')}")
                if ph is not None and ph.get("type") == "body":
                    notes = "\n".join(
                        "".join(t.text or "" for t in para.iter(a("t")))
                        for para in shape.iter(a("p"))
                    ).strip()
        return {
            "index": index,
            "background": background or "#FFFFFF",
            "shapes": shapes,
            "notes": notes,
        }

    def placeholders(self, layers: list[tuple[str, ET.Element]]) -> list[dict[str, Any]]:
        """The layout's placeholders, then the master's: where a slide's placeholder sits and
        how its text looks when the slide doesn't say (box, size, anchor, alignment, bullet)."""
        found: list[dict[str, Any]] = []
        for _, root in layers:
            for shape in root.iter(p("sp")):
                ph = shape.find(f"{p('nvSpPr')}/{p('nvPr')}/{p('ph')}")
                if ph is None:
                    continue
                props = shape.find(f"{p('txBody')}/{a('bodyPr')}")
                level = shape.find(f"{p('txBody')}/{a('lstStyle')}/{a('lvl1pPr')}")
                bullet: str | None = None
                if level is not None:
                    if level.find(a("buNone")) is not None:
                        bullet = ""
                    elif level.find(a("buChar")) is not None:
                        bullet = level.find(a("buChar")).get("char") or "•"  # type: ignore[union-attr]
                found.append(
                    {
                        "type": ph.get("type") or "body",
                        "idx": ph.get("idx") or "",
                        "xfrm": shape.find(f"{p('spPr')}/{a('xfrm')}"),
                        "size": self.default_size(shape),
                        "anchor": (props.get("anchor") if props is not None else "") or "",
                        "align": (level.get("algn") if level is not None else "") or "",
                        "bullet": bullet,
                    }
                )
        return found

    def default_size(self, shape: ET.Element) -> float:
        level = shape.find(f".//{a('lstStyle')}/{a('lvl1pPr')}/{a('defRPr')}")
        if level is not None and level.get("sz"):
            return int(level.get("sz") or 0) / 100
        return 0

    def walk(
        self,
        tree: ET.Element | None,
        index: int,
        part: str,
        shapes: list[dict[str, Any]],
        counter: list[int],
        placeholders: list[dict[str, Any]],
        scheme: dict[str, str],
        frame: tuple[float, float, float, float],
    ) -> None:
        if tree is None:
            return
        for node in tree:
            tag = node.tag
            if tag == p("grpSp"):
                xfrm = node.find(f"{p('grpSpPr')}/{a('xfrm')}")
                inner = frame
                if xfrm is not None:
                    inner = group_frame(xfrm, frame)
                self.walk(node, index, part, shapes, counter, placeholders, scheme, inner)
            elif tag == p("sp"):
                shapes.append(self.shape(node, index, counter, placeholders, scheme, frame))
            elif tag == p("pic"):
                shapes.append(self.picture(node, part, frame))
            elif tag in (p("graphicFrame"), p("cxnSp")):
                box = self.box(
                    node.find(p("xfrm"))
                    if tag == p("graphicFrame")
                    else node.find(f"{p('spPr')}/{a('xfrm')}"),
                    frame,
                )
                if box:
                    shapes.append(
                        {
                            "type": "other",
                            **box,
                            "label": framed(node) if tag == p("graphicFrame") else "",
                        }
                    )

    def box(
        self, xfrm: ET.Element | None, frame: tuple[float, float, float, float]
    ) -> dict[str, float] | None:
        if xfrm is None:
            return None
        off, ext = xfrm.find(a("off")), xfrm.find(a("ext"))
        if off is None or ext is None:
            return None
        return {
            "x": round(frame[0] + int(off.get("x") or 0) / EMU * frame[2], 1),
            "y": round(frame[1] + int(off.get("y") or 0) / EMU * frame[3], 1),
            "w": round(int(ext.get("cx") or 0) / EMU * frame[2], 1),
            "h": round(int(ext.get("cy") or 0) / EMU * frame[3], 1),
            "rotate": round(int(xfrm.get("rot") or 0) / 60000, 1),
        }

    def shape(
        self,
        node: ET.Element,
        index: int,
        counter: list[int],
        placeholders: list[dict[str, Any]],
        scheme: dict[str, str],
        frame: tuple[float, float, float, float],
    ) -> dict[str, Any]:
        ph = node.find(f"{p('nvSpPr')}/{p('nvPr')}/{p('ph')}")
        kind = (ph.get("type") or "body") if ph is not None else ""
        box = self.box(node.find(f"{p('spPr')}/{a('xfrm')}"), frame)
        size = 18.0
        inherited: dict[str, Any] = {"anchor": "", "align": "", "bullet": None}
        if ph is not None:
            idx = ph.get("idx") or ""
            matches = [
                item
                for item in placeholders
                if (idx and item["idx"] == idx) or (not idx and item["type"] == kind)
            ] or [item for item in placeholders if item["type"] == kind]
            if box is None:
                box = next(
                    (self.box(m["xfrm"], frame) for m in matches if m["xfrm"] is not None), None
                )
            found_size = next((m["size"] for m in matches if m["size"]), 0)
            size = found_size or (40 if kind in ("title", "ctrTitle") else size)
            for key in ("anchor", "align"):
                inherited[key] = next((m[key] for m in matches if m[key]), "")
            inherited["bullet"] = next(
                (m["bullet"] for m in matches if m["bullet"] is not None), None
            )
        fill = self.colour(node.find(f"{p('spPr')}/{a('solidFill')}"), scheme)
        line = node.find(f"{p('spPr')}/{a('ln')}")
        border = self.colour(line.find(a("solidFill")), scheme) if line is not None else ""
        body = node.find(p("txBody"))
        anchor = "top"
        paragraphs: list[dict[str, Any]] = []
        if body is not None:
            props = body.find(a("bodyPr"))
            anchor = {"ctr": "middle", "b": "bottom"}.get(
                (props.get("anchor") if props is not None else "") or inherited["anchor"], "top"
            )
            for para in body.findall(a("p")):
                paragraphs.append(
                    self.paragraph(para, f"s{index}p{counter[0]}", size, scheme, kind, inherited)
                )
                counter[0] += 1
        return {
            "type": "text",
            **(box or {"x": 0, "y": 0, "w": self.width, "h": 0, "rotate": 0}),
            "placeholder": kind,
            "fill": fill,
            "border": border,
            "anchor": anchor,
            "paragraphs": paragraphs,
        }

    def paragraph(
        self,
        node: ET.Element,
        ident: str,
        size: float,
        scheme: dict[str, str],
        kind: str,
        inherited: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        inherited = inherited or {}
        props = node.find(a("pPr"))
        runs: list[dict[str, Any]] = []
        locked = False
        for child in node:
            tag = child.tag
            if tag == a("r"):
                rpr = child.find(a("rPr"))
                text = "".join(t.text or "" for t in child.findall(a("t")))
                run: dict[str, Any] = {"text": text}
                if rpr is not None:
                    if rpr.get("b") == "1":
                        run["b"] = True
                    if rpr.get("i") == "1":
                        run["i"] = True
                    if rpr.get("u") not in (None, "none"):
                        run["u"] = True
                    if rpr.get("sz"):
                        run["size"] = int(rpr.get("sz") or 0) / 100
                    colour = self.colour(rpr.find(a("solidFill")), scheme)
                    if colour:
                        run["color"] = colour
                    latin = rpr.find(a("latin"))
                    if (
                        latin is not None
                        and latin.get("typeface")
                        and not (latin.get("typeface") or "").startswith("+")
                    ):
                        run["font"] = latin.get("typeface")
                runs.append(run)
            elif tag == a("br"):
                if runs:
                    runs[-1] = {**runs[-1], "text": runs[-1]["text"] + "\n"}
                else:
                    runs.append({"text": "\n"})
            elif tag == a("fld"):
                locked = True
                runs.append({"text": "".join(t.text or "" for t in child.findall(a("t")))})
            elif tag in (a("pPr"), a("endParaRPr")):
                continue
            else:
                locked = True
        bullet: str | None = None
        if props is not None:
            char = props.find(a("buChar"))
            if props.find(a("buNone")) is not None:
                bullet = ""
            elif char is not None:
                bullet = char.get("char") or "•"
            elif props.find(a("buAutoNum")) is not None:
                bullet = "#"
        if bullet is None:
            bullet = inherited.get("bullet")
        if bullet is None:
            bullet = "•" if kind == "body" else ""
        return {
            "id": ident,
            "align": {"ctr": "center", "r": "right", "just": "justify"}.get(
                (props.get("algn") if props is not None else "") or inherited.get("align") or "",
                "left",
            ),
            "level": int((props.get("lvl") if props is not None else "0") or 0),
            "bullet": bullet,
            "size": size,
            "title": kind in ("title", "ctrTitle"),
            "runs": runs,
            "locked": locked,
        }

    def picture(
        self, node: ET.Element, part: str, frame: tuple[float, float, float, float]
    ) -> dict[str, Any]:
        box = self.box(node.find(f"{p('spPr')}/{a('xfrm')}"), frame) or {
            "x": 0,
            "y": 0,
            "w": 0,
            "h": 0,
            "rotate": 0,
        }
        blip = node.find(f"{p('blipFill')}/{a('blip')}")
        rid = blip.get(f"{{{R}}}embed") if blip is not None else ""
        kind, target, external = relationships(self.package, part).get(rid or "", ("", "", True))
        ext = target[target.rfind(".") :].lower() if "." in target else ""
        return {
            "type": "picture",
            **box,
            "image": target if kind == IMAGE and not external and ext in PICTURES else "",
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
        touched: dict[str, tuple[bytes, ET.Element]] = {}
        index_of: dict[str, tuple[str, ET.Element, ET.Element]] = {}
        for number, part in enumerate(self.slides):
            raw = self.package.read(part)
            try:
                root = ET.fromstring(raw)
            except ET.ParseError:
                raise damaged("presentation") from None
            touched[part] = (raw, root)
            count = 0
            tree = root.find(f"{p('cSld')}/{p('spTree')}")
            for shape in tree.iter(p("sp")) if tree is not None else []:
                body = shape.find(p("txBody"))
                if body is None:
                    continue
                for para in body.findall(a("p")):
                    index_of[f"s{number}p{count}"] = (part, body, para)
                    count += 1
        changed: set[str] = set()
        made: dict[str, tuple[str, ET.Element, ET.Element]] = {}
        for op in ops[:5000]:
            kind = op.get("op")
            ident = str(
                (op.get("before") or op.get("after") if kind == "insert" else op.get("id")) or ""
            )
            found = made.get(ident) or index_of.get(ident)
            if found is None:
                raise AppError("file_changed", "The deck changed since it was opened.", 409)
            part, body, para = found
            if kind == "set":
                if not self.editable(para):
                    raise AppError("paragraph_locked", "That text can't be edited here.", 422)
                self.write(para, op.get("runs") or [])
            elif kind == "insert":
                like = str(op.get("like") or "")
                model = (made.get(like) or index_of.get(like) or found)[2]
                fresh = ET.Element(a("p"))
                props = model.find(a("pPr"))
                if props is not None:
                    fresh.append(copy.deepcopy(props))
                self.write(fresh, op.get("runs") or [], base=first_props(model))
                children = list(body)
                body.insert(children.index(para) + (0 if op.get("before") else 1), fresh)
                made[str(op.get("id"))] = (part, body, fresh)
            elif kind == "delete":
                paragraphs = body.findall(a("p"))
                if len(paragraphs) <= 1:
                    self.write(para, [])
                else:
                    body.remove(para)
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
            changed.add(part)
        for part in changed:
            raw, root = touched[part]
            self.package.put(part, serialize(raw, root))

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
        self, para: ET.Element, runs: list[dict[str, Any]], base: ET.Element | None = None
    ) -> None:
        """Replace a paragraph's text, keeping the look of every word that was there."""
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
                        para.append(self.run(line, props, item))
            at += len(text)
        if end is not None:
            para.append(end)

    def run(self, text: str, base: ET.Element | None, item: dict[str, Any]) -> ET.Element:
        run = ET.Element(a("r"))
        props = copy.deepcopy(base) if base is not None else ET.Element(a("rPr"), {"lang": "en-US"})
        for key in ("b", "i"):
            if item.get(key):
                props.set(key, "1")
            elif props.get(key) == "1":
                props.set(key, "0")
            else:
                props.attrib.pop(key, None)
        if item.get("u"):
            props.set("u", "sng")
        elif props.get("u") not in (None, "none"):
            props.set("u", "none")
        run.append(props)
        node = ET.SubElement(run, a("t"))
        node.text = "".join(ch for ch in text if ch.isprintable() or ch == "\t")
        return run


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


def framed(node: ET.Element) -> str:
    """What a frame on a slide holds: a table, a chart, a diagram."""
    data = node.find(f"{a('graphic')}/{a('graphicData')}")
    uri = (data.get("uri") if data is not None else "") or ""
    kinds = {"table": "Table", "chart": "Chart", "chartex": "Chart", "diagram": "Diagram"}
    return kinds.get(uri.rsplit("/", 1)[-1], "Object")


def group_frame(
    xfrm: ET.Element, frame: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    """Where a group's children land: its own place, scaled from its children's space."""
    off, ext = xfrm.find(a("off")), xfrm.find(a("ext"))
    child_off, child_ext = xfrm.find(a("chOff")), xfrm.find(a("chExt"))
    if off is None or ext is None or child_off is None or child_ext is None:
        return frame

    def num(node: ET.Element, key: str, default: int = 0) -> int:
        try:
            return int(node.get(key) or default)
        except ValueError:
            return default

    sx = num(ext, "cx", 1) / max(num(child_ext, "cx", 1), 1)
    sy = num(ext, "cy", 1) / max(num(child_ext, "cy", 1), 1)
    ox = frame[0] + (num(off, "x") - num(child_off, "x") * sx) / EMU * frame[2]
    oy = frame[1] + (num(off, "y") - num(child_off, "y") * sy) / EMU * frame[3]
    return (ox, oy, frame[2] * sx, frame[3] * sy)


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

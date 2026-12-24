"""Word documents (.docx) in Aether's file reader: read into what the app draws as pages
(word_model.py), and edited by paragraph, keeping the rest of the document exactly as it was.

A paragraph holding anything Aether can't write back faithfully (fields like page numbers,
tracked changes, pictures among its words, equations, footnote marks) is shown but locked.

Edits are operations on paragraphs by id: set its text and runs, insert one after another (that
looks like it, or like any other), or delete one; and on the table row a paragraph stands in:
add one after it, or delete it. A set keeps the paragraph's properties, its bookmarks and what
floats beside it, and every word that was there keeps its font, size and colour (a new one takes
its neighbour's); bold, italic, underline and strikethrough are written only where they differ
from the paragraph's style.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import R
from .ooxml import Package, damaged, fit, relationships, serialize
from .pictures import held
from .word_looks import NOTHING, Said, Styles, Under, on, q, val
from .word_model import MAX_DEPTH, Model, fixed, walked
from .word_tables import Table, cells_of, rows_of
from .word_things import loose
from .words import Dressed, dressed, origins

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
MAX_PARAGRAPHS = 20_000

# The order Word requires inside w:rPr (CT_RPr); new elements go in their place.
RPR_ORDER = [
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike",
    "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden",
    "color", "spacing", "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
    "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout",
    "specVanish", "oMath",
]  # fmt: skip
FLAGS = {"b": ("b", "bCs"), "i": ("i", "iCs"), "s": ("strike",), "u": ("u",)}


# What marks a stretch of a paragraph (bookmarks, comments, permissions) keeps marking it.
OPENING = {q("bookmarkStart"), q("commentRangeStart"), q("permStart")}
CLOSING = {q("bookmarkEnd"), q("commentRangeEnd"), q("permEnd")}
SPECIAL = {
    q("tab"): "\t", q("br"): "\n", q("cr"): "\n", q("noBreakHyphen"): "\u2011",
    q("softHyphen"): "\u00ad",
}  # fmt: skip
BREAKS = {"page": "\f", "column": "\v"}  # Where a new page or column begins.
SIGNS = {
    "\t": ("tab", ""), "\n": ("br", ""), "\f": ("br", "page"), "\v": ("br", "column"),
    "\u2011": ("noBreakHyphen", ""), "\u00ad": ("softHyphen", ""),
}  # fmt: skip


class Word:
    """One Word document, read for the reader and edited by paragraph."""

    def __init__(self, data: bytes) -> None:
        self.package = Package(data, "Word document")
        self.part = main_part(self.package)
        self.raw = self.package.read(self.part)
        try:
            self.root = ET.fromstring(self.raw)
        except ET.ParseError:
            raise damaged("Word document") from None
        body = self.root.find(q("body"))
        if body is None:
            raise damaged("Word document")
        self.body = body
        self.rels = relationships(self.package, self.part)
        self.styles = Styles(self.package, self.part)
        self.paragraphs: dict[str, ET.Element] = {}
        self.names: dict[ET.Element, str] = {}  # The same, the other way round.
        self.parents: dict[ET.Element, ET.Element] = {}
        self.tables: dict[ET.Element, dict[ET.Element, Under]] = {}

    # Reading

    def model(self) -> dict[str, Any]:
        self.index()
        return Model(self.package, self.part, self.root, self.styles, self.names).read()

    def index(self) -> None:
        self.paragraphs.clear()
        self.parents = {child: parent for parent in self.root.iter() for child in parent}
        for count, node in enumerate(walked(self.body)):
            if count >= MAX_PARAGRAPHS:
                raise AppError("file_too_large", "This document is too long to open here.", 413)
            self.paragraphs[f"p{count}"] = node
        self.names = {node: ident for ident, node in self.paragraphs.items()}

    def image(self, name: str) -> bytes:
        return held(self.package, name, "word/media/", "document")

    # Editing

    def apply(self, ops: list[dict[str, Any]]) -> bytes:
        self.index()
        self.forget_turns(ops)
        self.emptied(ops)
        made: dict[str, ET.Element] = {}

        def find(ident: str) -> ET.Element:
            node = made.get(ident)
            if node is None:
                node = self.paragraphs.get(ident)
            if node is None:
                raise AppError("file_changed", "The document changed since it was opened.", 409)
            return node

        for op in ops:
            kind = op.get("op")
            if kind == "set":
                node = find(str(op.get("id")))
                if fixed(node):
                    raise AppError("paragraph_locked", "That paragraph can't be edited here.", 422)
                self.write(node, op.get("runs") or [])
            elif kind == "insert":
                before = op.get("before")
                named = before or op.get("after")
                beside = find(str(named)) if named else None
                out = min(int(op.get("outside") or 0), MAX_DEPTH)
                model = find(str(op["like"])) if op.get("like") else None if out else beside
                fresh = self.another(model, whole=bool(op.get("like")))
                look = main_run_props(model) if model is not None else None
                self.write(fresh, op.get("runs") or [], look)
                self.put(fresh, beside, bool(before), out)
                made[str(op.get("id"))] = fresh
            elif kind == "add_row":
                made[str(op.get("id"))] = self.add_row(
                    find(str(op.get("after"))), op.get("cells") or []
                )
            elif kind == "delete_row":
                self.delete_row(find(str(op.get("id"))))
            elif kind == "delete":
                self.delete(find(str(op.get("id"))))
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
        self.package.put(self.part, serialize(self.raw, self.root))
        return self.package.save()

    def delete(self, node: ET.Element) -> None:
        """Takes a paragraph out, and the control it's all of. The last one of a cell stays, and one
        that's all of its section: they're only emptied."""
        gone, holder = node, self.parents.get(node)
        while holder is not None and holder.tag == q("sdtContent") and len(holder) == 1:
            gone = self.parents[holder]
            holder = self.parents.get(gone)
        if holder is None:
            return
        at = list(holder).index(gone)
        # Word can't read a cell that doesn't end with a paragraph of its own.
        ends = holder.tag == q("tc") and at == len(holder) - 1
        if (ends and holder[at - 1].tag != q("p")) or (
            ends_section(node) and not handed_back(node, holder)
        ):
            self.write(node, [])
        else:
            holder.remove(gone)

    def forget_turns(self, ops: list[dict[str, Any]]) -> None:
        """Where Word last had its pages end says nothing any more of what comes after a change."""
        order = {ident: n for n, ident in enumerate(self.paragraphs)}
        said = (str(op.get(key)) for op in ops for key in ("id", "after", "before"))
        first = min((order[ident] for ident in said if ident in order), default=len(order))
        for node in list(self.paragraphs.values())[first:]:
            for run in node.iter(q("r")):
                for hint in run.findall(q("lastRenderedPageBreak")):
                    run.remove(hint)

    def emptied(self, ops: list[dict[str, Any]]) -> None:
        """A row goes when all its paragraphs do, and a table with its last row."""
        named = [self.paragraphs.get(str(o.get("id"))) for o in ops if o.get("op") == "delete"]
        gone = {node for node in named if node is not None}
        rows = {one: None for node in gone for one in self.over(node, "tr")}
        whole = [row for row in rows if (shown := shown_in(row)) and shown <= gone]
        for row in whole:
            table, holder = next(iter(self.over(row, "tbl")), None), self.parents.get(row)
            if table is None or holder is None:
                continue
            if any(merge_of(cell) is not None for cell in cells_of(row)) and any(
                one not in whole for one in rows_of(table)
            ):
                continue  # Its cells go on in other rows.
            holder.remove(row)
            if not rows_of(table) and (around := self.parents.get(table)) is not None:
                around.remove(table)

    def over(self, node: ET.Element, name: str) -> list[ET.Element]:
        """The rows, or the tables, that something stands in, from the inside out."""
        found: list[ET.Element] = []
        at: ET.Element | None = node
        while at is not None:
            if at.tag == q(name):
                found.append(at)
            at = self.parents.get(at)
        return found

    def put(self, fresh: ET.Element, beside: ET.Element | None, before: bool, out: int) -> None:
        """Puts a new paragraph before or after another, or `out` tables further out beside the
        one that's in. With nothing to put it beside, it's the document's first."""
        if beside is None:
            self.body.insert(0, fresh)
            self.parents[fresh] = self.body
            return
        around = self.over(beside, "tbl")
        at = around[min(out, len(around)) - 1] if out and around else beside
        parent = self.parents.get(at)
        if parent is None:
            raise damaged("Word document")
        parent.insert(list(parent).index(at) + (0 if before else 1), fresh)
        if not before and at is beside:
            hand_on(beside, fresh)
        self.parents[fresh] = parent

    def another(self, model: ET.Element | None, whole: bool) -> ET.Element:
        """A new, empty paragraph with a paragraph's properties. After a heading comes text,
        unless it's to look like the heading (`whole`)."""
        fresh = ET.Element(q("p"))
        ppr = model.find(q("pPr")) if model is not None else None
        if ppr is not None:
            kept = copy.deepcopy(ppr)
            style = kept.find(q("pStyle"))
            gone = kept.findall(q("sectPr"))
            if not whole:
                gone += kept.findall(q("outlineLvl"))
                if style is not None and self.styles.look(val(style) or "").heading:
                    gone.append(style)
            for child in gone:
                kept.remove(child)
            fresh.append(kept)
        return fresh

    def row_of(self, node: ET.Element) -> tuple[ET.Element, ET.Element]:
        """The table a paragraph stands in, and its row there."""
        at: ET.Element | None = node
        while at is not None and at.tag != q("tr"):
            at = self.parents.get(at)
        table = self.parents.get(at) if at is not None else None
        if at is None or table is None or table.tag != q("tbl"):
            raise AppError("bad_input", "That isn't in a table.", 422)
        if any(merge_of(cell) is not None for cell in at.findall(q("tc"))):
            raise AppError(
                "paragraph_locked", "Rows with merged cells can only be changed in Word.", 422
            )
        return table, at

    def add_row(self, node: ET.Element, cells: list[list[dict[str, Any]]]) -> ET.Element:
        """A row after the one a paragraph stands in, which it looks like; after the header it
        looks like the row below."""
        table, row = self.row_of(node)
        rows = table.findall(q("tr"))
        at = rows.index(row)
        header = on(row.find(f"{q('trPr')}/{q('tblHeader')}")) or at == 0
        model = rows[at + 1] if header and len(rows) > at + 1 else row
        self.row_of(next(model.iter(q("p"))))
        fresh = copy.deepcopy(model)
        for gone in fresh.findall(q("trPr")):
            for mark in gone.findall(q("tblHeader")):
                gone.remove(mark)
        places = fresh.findall(q("tc"))
        if len(cells) > len(places):
            raise AppError("bad_input", f"That table has {len(places)} columns.", 422)
        for index, cell in enumerate(places):
            first = next(iter(cell.findall(q("p"))), None)
            if first is None:
                first = ET.SubElement(cell, q("p"))
            base = main_run_props(first)
            for child in list(cell):
                if child is not first and child.tag != q("tcPr"):
                    cell.remove(child)
            for child in list(first):
                if child.tag != q("pPr"):
                    first.remove(child)
            self.write(first, cells[index] if index < len(cells) else [], base)
        for part in fresh.iter():
            for name in [n for n in part.attrib if n.endswith(("}paraId", "}textId"))]:
                del part.attrib[name]  # Word wants these to be unlike any other.
        table.insert(list(table).index(row) + 1, fresh)
        self.parents[fresh] = table
        self.parents.update({child: parent for parent in fresh.iter() for child in parent})
        return next(fresh.iter(q("p")))

    def delete_row(self, node: ET.Element) -> None:
        table, row = self.row_of(node)
        if len(table.findall(q("tr"))) > 1:
            table.remove(row)
            return
        holder = self.parents.get(table)
        if holder is not None:
            holder.remove(table)

    def around(self, node: ET.Element) -> Under:
        """What the style of the table a paragraph stands in says of its words."""
        at: ET.Element | None = node
        while at is not None and at.tag != q("tc"):
            at = self.parents.get(at)
        table = at
        while table is not None and table.tag != q("tbl"):
            table = self.parents.get(table)
        if at is None or table is None:
            return NOTHING
        if table not in self.tables:
            cells = Table(table, self.styles).cells
            self.tables[table] = {cell.node: cell.under for line in cells for cell in line}
        return self.tables[table].get(at, NOTHING)

    def write(
        self, node: ET.Element, runs: list[dict[str, Any]], base: ET.Element | None = None
    ) -> None:
        """Replace a paragraph's runs, keeping its properties, its bookmarks and comments at their
        words, and the look of every word that was there."""
        ppr = node.find(q("pPr"))
        style_id = val(ppr.find(q("pStyle")) if ppr is not None else None) or ""
        style_look = self.styles.look(style_id, self.around(node)).letters
        there = looks(node)
        if base is None:
            base = first_run_props(node)
        link_props: dict[str, ET.Element | None] = {}
        for link in node.findall(q("hyperlink")):
            first = link.find(q("r"))
            link_props[link_key(link)] = first.find(q("rPr")) if first is not None else None
        wanted = [(str(item.get("text") or "")[:20_000], item) for item in runs[:2000]]
        fresh = "".join(text for text, _ in wanted)
        was = origins("".join(char for char, _, _ in there), fresh)
        marks = marked(node, was, len(fresh))
        for child in list(node):
            if child.tag != q("pPr"):
                node.remove(child)
        group: ET.Element | None = None
        group_key = ""
        at = 0
        for text, item in parted(wanted, marks):
            for mark in marks.pop(at, []):
                (node if group is None else group).append(mark)
            key = str(item.get("rid") or item.get("anchor") or "")
            plain = link_props.get(key, base) if key else base
            for piece, props in dressed(text, was[at : at + len(text)], there, key, plain):
                run = ET.Element(q("r"))
                rpr = self.run_props(props, style_look, item)
                if len(rpr):
                    run.append(rpr)
                add_text(run, piece)
                if key and (item.get("rid") in self.rels or item.get("anchor")):
                    if group is None or group_key != key:
                        group = ET.SubElement(node, q("hyperlink"))
                        group_key = key
                        if item.get("rid"):
                            group.set(q("id", R), str(item["rid"]))
                        else:
                            group.set(q("anchor"), str(item["anchor"]))
                    group.append(run)
                else:
                    group, group_key = None, ""
                    node.append(run)
            at += len(text)
        for _, left in sorted(marks.items()):
            node.extend(left)

    def run_props(self, base: ET.Element | None, style: Said, item: dict[str, Any]) -> ET.Element:
        rpr = copy.deepcopy(base) if base is not None else ET.Element(q("rPr"))
        rstyle = val(rpr.find(q("rStyle")))
        effective = self.styles.letters_in(rstyle, style) if rstyle else style
        for key, tags in FLAGS.items():
            for tag in tags:
                for found in rpr.findall(q(tag)):
                    rpr.remove(found)
            want = bool(item.get(key))
            if want == bool(effective.get(key)):
                continue
            for tag in tags[:1]:
                element = ET.Element(q(tag))
                if key == "u":
                    element.set(q("val"), "single" if want else "none")
                elif not want:
                    element.set(q("val"), "0")
                place(rpr, element)
        return rpr


def ends_section(node: ET.Element) -> bool:
    return node.find(f"{q('pPr')}/{q('sectPr')}") is not None


def handed_back(node: ET.Element, parent: ET.Element) -> bool:
    """Has a section end with the paragraph before its last one, if it has that."""
    at = list(parent).index(node)
    before = parent[at - 1] if at else None
    if before is None or before.tag != q("p") or ends_section(before):
        return False
    hand_on(node, before)
    return True


def hand_on(last: ET.Element, fresh: ET.Element) -> None:
    """A section ends with its last paragraph. What's put in after that one belongs to it too, and
    ends it now."""
    ends = last.find(f"{q('pPr')}/{q('sectPr')}")
    if ends is None:
        return
    was, props = last.find(q("pPr")), fresh.find(q("pPr"))
    if props is None:
        props = ET.Element(q("pPr"))
        fresh.insert(0, props)
    if was is not None:
        was.remove(ends)
    change = props.find(q("pPrChange"))  # Only this comes after it.
    props.insert(len(props) if change is None else list(props).index(change), ends)


def merge_of(cell: ET.Element) -> ET.Element | None:
    """What a cell says of being one with those above and below it."""
    return cell.find(f"{q('tcPr')}/{q('vMerge')}")


def shown_in(row: ET.Element) -> set[ET.Element]:
    """The paragraphs of a row that the reader shows: not those of cells that go on from above."""
    own = [c for c in cells_of(row) if (one := merge_of(c)) is None or val(one) == "restart"]
    return {node for cell in own for node in walked(cell)}


def link_key(link: ET.Element) -> str:
    return link.get(q("id", R)) or link.get(q("anchor")) or ""


def looks(paragraph: ET.Element) -> list[Dressed]:
    """Every character of a paragraph's text with the properties of the run it's in."""
    return [one for child in paragraph for one in said(child)]


def said(child: ET.Element) -> list[Dressed]:
    """The same of one run, or of a link."""
    found: list[Dressed] = []
    link = child.tag == q("hyperlink")
    for run in child if link else [child]:
        if run.tag != q("r"):
            continue
        props = run.find(q("rPr"))
        for part in run:
            text = part.text or "" if part.tag == q("t") else SPECIAL.get(part.tag, "")
            if part.tag == q("br"):
                text = BREAKS.get(val(part, "type") or "", text)
            found.extend((char, props, link_key(child) if link else "") for char in text)
    return found


def marked(paragraph: ET.Element, was: list[int], size: int) -> dict[int, list[ET.Element]]:
    """What isn't text in a paragraph (where a bookmark or a comment begins and ends, what floats
    beside it), by the place in the new text it belongs to: a comment stays with its words. `was`
    says which character each new one comes from."""
    found: dict[int, list[ET.Element]] = {}
    old = 0
    for child in paragraph:
        sign = child.tag == q("r") and loose(child)
        if child.tag in OPENING:
            at = next((n for n, one in enumerate(was) if one >= old), size)
        elif child.tag in CLOSING or (sign and child.find(q("commentReference")) is not None):
            at = next((n + 1 for n in range(len(was) - 1, -1, -1) if was[n] < old), 0)
        elif sign:
            at = 0
        else:
            old += len(said(child))
            continue
        found.setdefault(at, []).append(child)
    return found


def parted(
    wanted: list[tuple[str, dict[str, Any]]], marks: dict[int, list[ET.Element]]
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Runs cut where something stands between two of their letters."""
    at = 0
    for text, item in wanted:
        stops = [0, *(n - at for n in sorted(marks) if 0 < n - at < len(text)), len(text)]
        for start, end in zip(stops, stops[1:], strict=False):
            yield text[start:end], item
        at += len(text)


def first_run_props(paragraph: ET.Element) -> ET.Element | None:
    """The properties of a paragraph's first run of text, outside links."""
    for run in paragraph.findall(q("r")):
        if run.find(q("t")) is not None:
            props = run.find(q("rPr"))
            return copy.deepcopy(props) if props is not None else None
    for run in paragraph.iter(q("r")):
        props = run.find(q("rPr"))
        if props is not None and props.find(q("rStyle")) is None:
            return copy.deepcopy(props)
    mark = paragraph.find(f"{q('pPr')}/{q('rPr')}")
    if mark is not None:
        kept = copy.deepcopy(mark)
        for tag in ("ins", "del", "moveFrom", "moveTo", "rPrChange"):
            for found in kept.findall(q(tag)):
                kept.remove(found)
        return kept
    return None


def main_run_props(paragraph: ET.Element) -> ET.Element | None:
    """How most of a paragraph looks: a new one like it doesn't start with its lead-in's bold."""
    longest, found = 0, None
    for run in paragraph.findall(q("r")):
        size = sum(len(text.text or "") for text in run.findall(q("t")))
        if size > longest:
            longest, found = size, run.find(q("rPr"))
    if not longest:
        return first_run_props(paragraph)
    return copy.deepcopy(found) if found is not None else None


def place(rpr: ET.Element, element: ET.Element) -> None:
    """Insert a property where Word's schema wants it."""
    name = element.tag.split("}")[-1]
    rank = RPR_ORDER.index(name) if name in RPR_ORDER else len(RPR_ORDER)
    for index, child in enumerate(list(rpr)):
        other = child.tag.split("}")[-1]
        if (RPR_ORDER.index(other) if other in RPR_ORDER else len(RPR_ORDER)) > rank:
            rpr.insert(index, element)
            return
    rpr.append(element)


def add_text(run: ET.Element, text: str) -> None:
    """Text into a run: tabs and line breaks as Word's own elements."""
    piece = ""

    def flush() -> None:
        nonlocal piece
        if words := fit(piece):
            node = ET.SubElement(run, q("t"))
            node.text = words
            if words != words.strip():
                node.set(XML_SPACE, "preserve")
        piece = ""

    for char in text:
        if char in SIGNS:
            flush()
            tag, kind = SIGNS[char]
            sign = ET.SubElement(run, q(tag))
            if kind:
                sign.set(q("type"), kind)
        else:
            piece += char
    flush()


def main_part(package: Package) -> str:
    for kind, target, _ in relationships(package, "").values():
        if kind == OFFICE_DOCUMENT:
            return target
    if package.has("word/document.xml"):
        return "word/document.xml"
    raise damaged("Word document")

"""Word documents (.docx) in Aether's file reader: read into what the app draws as pages
(word_model.py), and edited by paragraph, keeping the rest of the document exactly as it was.

What stands among a paragraph's words and isn't typed (pictures, fields, equations, the signs of
notes, tracked changes; word_pieces.py) stays as it is, wherever the page has it. Paragraphs that
a field goes on through, as a table of contents does, are shown but locked.

Edits are operations on paragraphs by id: set its text and runs, insert one after another (that
looks like it, or like any other), or delete one; and on the table row a paragraph stands in:
add one after it, or delete it. A set keeps the paragraph's properties, its bookmarks and what
floats beside it, and every word that was there keeps its font, size and colour (a new one takes
its neighbour's); bold, italic, underline and strikethrough are written only where they differ
from the paragraph's style.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .ooxml import Package, damaged, relationships, serialize
from .pictures import held
from .word_dress import dress
from .word_looks import NOTHING, Styles, Under, on, q, val
from .word_model import MAX_DEPTH, Model, walked
from .word_pieces import MARKS, Pieces, across
from .word_tables import Table, cells_of, rows_of
from .word_usual import Usual
from .word_writing import (
    Source,
    Writer,
    Writing,
    first_run_props,
    main_run_props,
    name_of,
)

OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
MAX_PARAGRAPHS = 20_000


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
        self.fields: set[ET.Element] = set()  # Those that a field goes through.
        self.tables: dict[ET.Element, dict[ET.Element, Under]] = {}
        self.usual = Usual(self.styles)
        self.writer = Writer(body, self.styles, self.rels, self.around)
        self.likes: dict[str, ET.Element] = {}
        self.within: list[tuple[ET.Element, ET.Element]] = []  # Controls that go around words.

    # Reading

    def model(self) -> dict[str, Any]:
        self.index()
        read = Model(self.package, self.part, self.root, self.styles, self.names, self.fields)
        return read.read()

    def index(self) -> None:
        self.paragraphs.clear()
        self.parents = {child: parent for parent in self.root.iter() for child in parent}
        for count, node in enumerate(walked(self.body)):
            if count >= MAX_PARAGRAPHS:
                raise AppError("file_too_large", "This document is too long to open here.", 413)
            self.paragraphs[f"p{count}"] = node
        self.names = {node: ident for ident, node in self.paragraphs.items()}
        self.fields = across(self.paragraphs.values())

    def image(self, name: str) -> bytes:
        return held(self.package, name, "word/media/", "document")

    # Editing

    def apply(self, ops: list[dict[str, Any]]) -> bytes:
        """Makes the edits. Words are written last, when every paragraph is there: some take their
        look from others, which may be gone by then."""
        self.index()
        self.forget_turns(ops)
        self.gather(ops)
        self.emptied(ops)
        made: dict[str, ET.Element] = {}
        waiting: list[Writing] = []

        def find(ident: str) -> ET.Element:
            node = made.get(ident)
            if node is None:
                node = self.paragraphs.get(ident)
            if node is None:
                raise AppError("file_changed", "The document changed since it was opened.", 409)
            return node

        for op in ops:
            kind, ident = op.get("op"), str(op.get("id"))
            if kind == "set":
                node = find(ident)
                if node in self.fields or not Pieces(node).whole:
                    raise AppError("paragraph_locked", "That paragraph can't be edited here.", 422)
                waiting.append(
                    Writing(node, op.get("runs") or [], first_run_props(node), ident,
                            holds=op.get("holds") or ())
                )  # fmt: skip
            elif kind == "look":
                node = find(ident)
                dress(node, op.get("look") or {}, self.usual, self.around(node))
            elif kind == "insert":
                made[ident] = self.insert(op, find, waiting)
            elif kind == "add_row":
                self.writer.compose(waiting)
                waiting = []
                made[ident] = self.add_row(find(str(op.get("after"))), op.get("cells") or [])
            elif kind == "delete_row":
                self.delete_row(find(ident))
            elif kind == "delete":
                self.delete(find(ident))
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
        self.writer.compose(waiting)
        self.enclose()
        self.package.put(self.part, serialize(self.raw, self.root))
        self.usual.keep()
        return self.package.save()

    def insert(
        self, op: dict[str, Any], find: Callable[[str], ET.Element], waiting: list[Writing]
    ) -> ET.Element:
        """A new paragraph beside another: like one that was there, with a look that's said, or as
        one comes after that other."""
        before, look = op.get("before"), op.get("look") or {}
        named = before or op.get("after")
        beside = find(str(named)) if named else None
        out = min(int(op.get("outside") or 0), MAX_DEPTH)
        like = str(op.get("like") or "")
        # As that one was when the document was opened, whatever has been said of it since.
        model = self.likes.get(like) if like else None if out or look else beside
        if model is None and like:
            model = find(like)
        fresh = self.another(model, whole=bool(like))
        # Words after a heading aren't bold as it is.
        style_of = self.writer.style_of
        alike = model is not None and style_of(fresh) == style_of(model)
        base = main_run_props(model) if model is not None and alike else None
        self.put(fresh, beside, bool(before), out)
        if look:
            dress(fresh, look, self.usual, self.around(fresh))
        holds = op.get("holds") or ()
        waiting.append(Writing(fresh, op.get("runs") or [], base, like=like, holds=holds))
        return fresh

    def gather(self, ops: list[dict[str, Any]]) -> None:
        """The paragraphs as they were opened that words of the edits come from, and those that
        new ones look like."""
        runs = [run for op in ops for run in op.get("runs") or []]
        named = {name[0] for run in runs if (name := name_of(run))}
        named |= {str(run["kept"]).rpartition("#")[0] for run in runs if run.get("kept")}
        named |= {str(ident) for op in ops for ident in op.get("holds") or ()}
        kept = {str(op.get("id")) for op in ops if op.get("op") == "set"}
        likes = {str(op.get("like")) for op in ops if op.get("like")}
        self.writer.gone = {str(op.get("id")) for op in ops if op.get("op") == "delete"}
        self.writer.sources = {
            ident: Source(self.paragraphs[ident])
            for ident in sorted(named | kept | likes)
            if ident in self.paragraphs
        }
        self.likes = {
            ident: copy.deepcopy(self.paragraphs[ident])
            for ident in likes
            if ident in self.paragraphs
        }

    def delete(self, node: ET.Element) -> None:
        """Takes a paragraph out, and the control it's all of. The last one of a cell stays, only
        emptied, if there's no other to end it, and so does one that ends a section after a table.
        A section goes with all that's in it."""
        gone, holder = node, self.parents.get(node)
        while holder is not None and holder.tag == q("sdtContent") and len(holder) == 1:
            gone = self.parents[holder]
            holder = self.parents.get(gone)
        if holder is None:
            return
        at = list(holder).index(gone)
        between: list[ET.Element] = []
        while at - 1 - len(between) >= 0 and holder[at - 1 - len(between)].tag in MARKS:
            between.insert(0, holder[at - 1 - len(between)])
        above = holder[at - 1 - len(between)] if at > len(between) else None
        if holder.tag == q("tc") and gone is holder[-1] and above is not None:
            above = self.let_out(above)
        follows = above is not None and above.tag == q("p")
        # Word can't read a cell that doesn't end with a paragraph of its own.
        if (holder.tag == q("tc") and gone is holder[-1] and not follows) or (
            ends_section(node) and not follows and above is not None
        ):
            self.writer.compose([Writing(node, [])])
            return
        if follows and above is not None and gone is holder[-1]:
            for mark in between:
                holder.remove(mark)
                above.append(mark)
        if ends_section(node):
            if follows and above is not None and not ends_section(above):
                hand_on(node, above)
            else:
                self.leave(node)
        holder.remove(gone)

    def let_out(self, control: ET.Element) -> ET.Element:
        """The last of the paragraphs in a control, put after it: a cell can end with that. When
        it's the only one, the control goes around its words instead."""
        content = control.find(q("sdtContent")) if control.tag == q("sdt") else None
        if content is None or not len(content):
            return control
        last, holder = self.let_out(content[-1]), self.parents[control]
        if last.tag != q("p"):
            return control
        content.remove(last)
        holder.insert(list(holder).index(control) + 1, last)
        self.parents[last] = holder
        if not len(content):
            holder.remove(control)
            self.within.append((control, last))
        return last

    def enclose(self) -> None:
        """Puts controls around the words of what was let out of them, once those are written."""
        for control, node in self.within:
            content = control.find(q("sdtContent"))
            words = [one for one in node if one.tag != q("pPr")]
            if content is None or not words:
                continue
            for one in words:
                node.remove(one)
            content.extend(words)
            node.append(control)
        self.within.clear()

    def leave(self, node: ET.Element) -> None:
        """A section goes with its last paragraph. The next one has its headers, where it doesn't
        say others."""
        own = node.find(f"{q('pPr')}/{q('sectPr')}")
        all_ = list(self.body.iter(q("sectPr")))
        if own is None or own not in all_[:-1]:
            return
        heir = all_[all_.index(own) + 1]
        for tag in (q("footerReference"), q("headerReference")):
            there = {val(one, "type") or "default" for one in heir.findall(tag)}
            for one in own.findall(tag)[::-1]:
                if (val(one, "type") or "default") not in there:
                    heir.insert(0, one)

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
        """A row goes when all its paragraphs do and none comes in their place, and a table with
        its last row."""
        named = [self.paragraphs.get(str(o.get("id"))) for o in ops if o.get("op") == "delete"]
        gone = {node for node in named if node is not None}
        beside = [
            self.paragraphs.get(str(op.get("before") or op.get("after")))
            for op in ops
            if op.get("op") == "insert" and not op.get("outside")
        ]
        kept = {row for node in beside if node is not None for row in self.over(node, "tr")}
        rows = {one: None for node in gone for one in self.over(node, "tr") if one not in kept}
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
            runs = cells[index] if index < len(cells) else []
            self.writer.compose([Writing(first, runs, base)])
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


def ends_section(node: ET.Element) -> bool:
    return node.find(f"{q('pPr')}/{q('sectPr')}") is not None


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


def main_part(package: Package) -> str:
    for kind, target, _ in relationships(package, "").values():
        if kind == OFFICE_DOCUMENT:
            return target
    if package.has("word/document.xml"):
        return "word/document.xml"
    raise damaged("Word document")

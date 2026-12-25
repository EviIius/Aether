"""A Word document as the page draws it: its paragraphs and tables with their whole look, the
pages they stand on, what's at the top and the foot of each, and the things that float there.

Lengths are in points. A paragraph's runs say only what's unlike the paragraph: the font, the size
or the colour it doesn't share. Those of the body have the ids an edit names them by; what's in a
header, a note or a text box is only shown.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import R, local, number
from .ooxml import Package, relationships
from .symbols import symbols
from .word_grid import new_table, simple
from .word_looks import (
    KINDS,
    LISTED,
    NOTHING,
    Look,
    Said,
    Styles,
    Under,
    counted,
    dark,
    edge,
    letters,
    listed,
    look_json,
    on,
    paragraph_look,
    q,
    tone,
    twips,
    val,
)
from .word_pieces import MARKS, WORDS, Pieces, unseen
from .word_remarks import Remarks
from .word_runs import Runs, Story, bare, merged, seen
from .word_tables import Cell, Table, cells_of, row_props, rows_of
from .word_things import Things, reader_for
from .word_usual import PATTERNS, Usual, pattern

MAX_DEPTH = 50  # Tables in tables.
AUTO = 14.0  # The room around a paragraph from a web page.
# Around paragraphs, tables, rows or cells, without being one.
AROUND = {q("customXml"), q("ins"), q("moveTo")}
# What a table's style can say of the paragraphs in it, by its name here.
SHAPED = {
    "align", "before", "after", "line", "leading", "exact", "left", "right", "first", "keep",
    "whole", "contextual",
}  # fmt: skip
Block = dict[str, Any]


def held_in(container: ET.Element) -> Iterator[ET.Element]:
    """The paragraphs and tables in something, also those in a control or a mark of its own."""
    for one in container:
        if one.tag in (q("p"), q("tbl")):
            yield one
        elif one.tag == q("sdt"):
            content = one.find(q("sdtContent"))
            if content is not None:
                yield from held_in(content)
        elif one.tag in AROUND:
            yield from held_in(one)


def walked(container: ET.Element, depth: int = 0) -> Iterator[ET.Element]:
    """The paragraphs the reader shows, in order: the body's, and those in its tables."""
    if depth > MAX_DEPTH:
        raise AppError("file_too_large", "The tables in this document go too deep.", 413)
    for one in held_in(container):
        if one.tag == q("p"):
            yield one
            continue
        for row in rows_of(one):
            for cell in cells_of(row):
                yield from walked(cell, depth + 1)


# What a cell looks like, whatever is in it.
FRAME = ("fill", "lines", "insets", "anchor", "turned", "under")


def tables_in(container: ET.Element) -> Iterator[ET.Element]:
    """The tables the reader shows, each before those in its cells."""
    for one in held_in(container):
        if one.tag == q("tbl"):
            yield one
            for row in rows_of(one):
                for cell in cells_of(row):
                    yield from tables_in(cell)


@dataclass
class Place:
    """Where words stand: how wide it is there, and on what ground."""

    room: float
    ground: str = ""
    under: Under = NOTHING


@dataclass
class Page:
    """The pages of one section."""

    node: ET.Element | None
    above: bool = False  # The room for the binding is over the text, not beside it.
    width: float = 612.0
    height: float = 792.0
    edges: dict[str, float] = field(default_factory=dict)
    columns: list[tuple[float, float]] = field(default_factory=list)  # Width and room after.

    def __post_init__(self) -> None:
        node = self.node if self.node is not None else ET.Element("none")
        size, margins = node.find(q("pgSz")), node.find(q("pgMar"))
        self.width = twips(val(size, "w"), 612) or 612.0
        self.height = twips(val(size, "h"), 792) or 792.0
        for side, usual in (
            ("top", 72), ("right", 72), ("bottom", 72), ("left", 72), ("header", 36),
            ("footer", 36), ("gutter", 0),
        ):  # fmt: skip
            self.edges[side] = twips(val(margins, side), usual)
        self.edges["top" if self.above else "left"] += self.edges.pop("gutter")
        cols = node.find(q("cols"))
        count = max(1, min(45, int(number(val(cols, "num"), 1))))
        room = max(36.0, self.width - self.edges["left"] - self.edges["right"])
        own = cols.findall(q("col")) if cols is not None else []
        if own and len(own) >= count > 1 and not on_said(cols, "equalWidth", True):
            self.columns = [(twips(val(one, "w")), twips(val(one, "space"))) for one in own[:count]]
        else:
            gap = twips(val(cols, "space"), 36)
            self.columns = [((room - gap * (count - 1)) / count, gap)] * count

    @property
    def room(self) -> float:
        return max(24.0, self.columns[0][0])

    @property
    def size(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """Its width and its height, whole and between the margins."""
        top, right, bottom, left = (self.edges[side] for side in ("top", "right", "bottom", "left"))
        return (self.width, self.width - left - right), (self.height, self.height - top - bottom)

    def told(self) -> dict[str, float]:
        return {
            "width": round(self.width, 1),
            "height": round(self.height, 1),
            **{side: round(abs(one), 1) for side, one in self.edges.items()},
        }


def on_said(node: ET.Element | None, name: str, usual: bool) -> bool:
    said = val(node, name)
    return usual if said is None else said in ("1", "true", "on")


class Model:
    """One document, read for the page."""

    def __init__(self, package: Package, part: str, root: ET.Element, styles: Styles,
                 names: dict[ET.Element, str], fields: set[ET.Element]) -> None:  # fmt: skip
        """`names` are those of the paragraphs that can be changed, but for the ones that `fields`
        go through."""
        self.package, self.part, self.root = package, part, root
        self.styles, self.names, self.fields = styles, names, fields
        body = root.find(q("body"))
        self.body: ET.Element = body if body is not None else ET.Element(q("body"))
        self.reader = reader_for(package)
        self.pages: list[Page] = []
        self.ends: list[int] = []
        self.parts: dict[str, list[Block]] = {}
        self.notes: list[dict[str, Any]] = []
        self.numbered = {"foot": 0, "end": 0}
        self.kept: dict[str, dict[str, ET.Element]] = {}
        # What the page needs to go on from here by itself: the styles of the paragraphs, the lists
        # they're in, and what tables say of the words in their cells.
        self.used: set[str] = set()
        self.enlisted: dict[str, None] = {}
        self.unders: dict[tuple[Any, ...], Under] = {}
        self.anchors: set[str] = set()  # What links go to that stay in the document.
        self.remarks = Remarks(package, part, root)
        tab = styles.setting("defaultTabStop")
        self.tab = twips(val(tab), 36) or 36.0

    def read(self) -> dict[str, Any]:
        """What the page gets. A document's sections are those that end in a paragraph's
        properties, and the last, which ends with the body."""
        nodes = [
            one
            for block in held_in(self.body)
            if block.tag == q("p") and (one := block.find(f"{q('pPr')}/{q('sectPr')}")) is not None
        ]
        above = bool(on(self.styles.setting("gutterAtTop")))
        self.pages = [Page(one, above) for one in [*nodes, self.body.find(q("sectPr"))]]
        story = self.story(self.part)
        blocks = self.blocks(self.body, story, Place(self.pages[0].room), body=True)
        self.ends.append(len(blocks))
        base = self.styles.look("").letters
        found: dict[str, Any] = {
            "kind": "word",
            "page": self.pages[0].told(),
            "base": {"font": base.get("font", ""), "size": base.get("size", 11)},
            "tab": self.tab,
            "blocks": blocks,
            "sections": self.sections(),
            "styles": self.choices(),
        }
        found |= self.styles.lists.told(self.enlisted, {kind: pattern(kind) for kind in PATTERNS})
        found["fresh"]["table"] = self.sample(story)
        found["fresh"]["link"] = look_json(self.styles.letters_in(Usual(self.styles).linked(), {}))
        if self.anchors:
            found["places"] = self.places()
        if self.unders:
            found["unders"] = [self.partly(one) for one in self.unders.values()]
        if self.parts:
            found["parts"] = self.parts
        if self.notes:
            found["notes"] = self.notes
            found["counting"] = {kind: self.counting(kind) for kind in ("foot", "end")}
        if self.remarks.threads:
            found["remarks"] = self.remarks.threads
        if self.remarks.people:
            found["people"] = self.remarks.people
        if on(self.styles.setting("evenAndOddHeaders")):
            found["facing"] = True
        if self.styles.wants("doNotUseHTMLParagraphAutoSpacing"):
            found["adds"] = True  # The room under one paragraph and that over the next.
        ground = self.ground()
        if ground:
            found["ground"] = ground
        return found

    def places(self) -> dict[str, str]:
        """The paragraphs that links in the document go to: the one a bookmark is in, or before."""
        found: dict[str, str] = {}
        waiting: list[str] = ["_top"]

        def walk(node: ET.Element, inside: str) -> None:
            for one in node:
                if one.tag == q("bookmarkStart"):
                    if (name := val(one, "name") or "") in self.anchors:
                        found.update({name: inside} if inside else {})
                        waiting.extend([] if inside else [name])
                    continue
                ident = self.names.get(one, "") if one.tag == q("p") else ""
                if ident:
                    found.update((name, ident) for name in waiting if name in self.anchors)
                    waiting.clear()
                walk(one, ident or inside)

        walk(self.body, "")
        return found

    def sample(self, story: Story) -> dict[str, Any]:
        """The look of a new table: of the cells in its first row and in the others, and where
        it begins."""
        node = new_table(None, Usual(self.styles).ruled)
        for _ in range(2):
            row = ET.SubElement(node, q("tr"))
            row.extend(ET.Element(q("tc")) for _ in range(2))
        table = self.table(node, story, Place(self.pages[0].room))
        rows = [
            [{key: cell[key] for key in FRAME if key in cell} for cell in row["cells"]]
            for row in table["rows"]
        ]
        return {"rows": rows, **{key: table[key] for key in ("left",) if key in table}}

    def choices(self) -> list[dict[str, Any]]:
        """The styles a paragraph can have here, each with how one looks that says nothing else.
        Those Word has without the document saying so are among them (word_usual.py)."""
        styles, found = self.styles, []
        Usual(styles).offer()
        for ident in styles.offered(self.used):
            style, look, base, _ = self.dressed(ident, None, Place(self.pages[0].room))
            named = styles.by_id.get(ident)
            name = val(named.node.find(q("name"))) if named else None
            one: dict[str, Any] = {"id": ident, "name": name or ident or "Normal"}
            if base.get("vanish"):
                one["hidden"] = True  # Words that are given it would be gone.
            if (after := styles.follows(ident)) != ident:
                one["next"] = after
            if styles.named(ident) == LISTED:
                one["listed"] = True
            if look.get("list"):
                self.enlisted[look["list"]] = None
            one |= {"look": self.shape(ident, style, look, base), "says": styles.says(ident)}
            found.append(one)
        return found

    def partly(self, under: Under) -> Block:
        """What a table's style says of the words in a cell, as one of a paragraph's look."""
        whole = self.shape(self.styles.usual, Look({}, {}), under.paragraph, under.letters)
        own = {key: whole.get(key, 0) for key in under.paragraph if key in SHAPED}
        look = {key: whole["look"].get(key, False) for key in under.letters if key != "vanish"}
        return {**own, **({"look": look} if look else {})}

    def ground(self) -> str:
        """The colour of the paper, when Word shows it."""
        if not on(self.styles.setting("displayBackgroundShape")):
            return ""
        return tone(self.root.find(q("background")), self.styles.theme, "color") or ""

    def story(self, part: str) -> Story:
        rels = relationships(self.package, part)
        theme = self.styles.theme
        story = Story(part, rels, None)  # type: ignore[arg-type]
        story.things = Things(
            self.package, part, rels, theme, self.reader,
            lambda content: self.blocks(content, story_in(story), Place(144.0)),
        )  # fmt: skip
        return story

    # Sections

    def sections(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        heads: dict[str, dict[str, str]] = {"head": {}, "foot": {}}
        for page, end in zip(self.pages, self.ends, strict=True):
            node = page.node if page.node is not None else ET.Element("none")
            one: dict[str, Any] = {"to": end, "page": page.told()}
            # What a section doesn't say of its headers it has from the one before.
            for key, tag in (("head", "headerReference"), ("foot", "footerReference")):
                own = {
                    val(ref, "type") or "default": self.repeated(ref.get(q("id", R)) or "")
                    for ref in node.findall(q(tag))
                }
                heads[key] = {**heads[key], **{kind: name for kind, name in own.items() if name}}
                if heads[key]:
                    one[key] = heads[key]
            if on(node.find(q("titlePg"))):
                one["first"] = True
            kind = val(node.find(q("type"))) or "nextPage"
            if kind != "nextPage":
                one["start"] = kind
            if len(page.columns) > 1:
                one["columns"] = [[round(w, 1), round(gap, 1)] for w, gap in page.columns]
                if on_said(node.find(q("cols")), "sep", False):
                    one["ruled"] = True
            numbers = node.find(q("pgNumType"))
            if numbers is not None:
                counts = {
                    "from": int(number(val(numbers, "start"), 1)) if val(numbers, "start") else 0,
                    "kind": val(numbers, "fmt") or "",
                }
                one["count"] = {key: value for key, value in counts.items() if value}
            anchor = val(node.find(q("vAlign")))
            if anchor in ("center", "bottom"):
                one["anchor"] = anchor
            grid = node.find(q("docGrid"))
            if val(grid, "type") in ("lines", "linesAndChars", "snapToChars"):
                one["grid"] = round(twips(val(grid, "linePitch")), 2)
            borders = node.find(q("pgBorders"))
            if borders is not None and (lines := self.around(borders)):
                one["lines"] = lines
            found.append(one)
        return found

    def around(self, node: ET.Element) -> dict[str, Any]:
        """The border around a page."""
        found = {local(one): line for one in node if (line := edge(one, self.styles.theme))}
        if found and val(node, "offsetFrom") == "page":
            return {**found, "page": True}
        return found

    def repeated(self, rid: str) -> str:
        """A header or footer, read once: the name of its part."""
        _, target, external = relationships(self.package, self.part).get(rid, ("", "", True))
        if external or not self.package.has(target):
            return ""
        if target not in self.parts:
            self.parts[target] = []
            room = self.pages[0].width - self.pages[0].edges["left"] - self.pages[0].edges["right"]
            self.parts[target] = self.blocks(
                self.package.xml(target), self.story(target), Place(room)
            )
        return target

    # Blocks

    def blocks(
        self, container: ET.Element, story: Story, place: Place, body: bool = False
    ) -> list[Block]:
        out: list[Block] = []
        if body:
            story.things.page = self.pages[0].size
        for one in held_in(container):
            if one.tag == q("p"):
                out.append(self.paragraph(one, story, place))
                if body and one.find(f"{q('pPr')}/{q('sectPr')}") is not None:
                    self.ends.append(len(out))
                    place = Place(self.pages[len(self.ends)].room)
                    story.things.page = self.pages[len(self.ends)].size
            else:
                out.append(self.table(one, story, place))
        return out

    def table(self, node: ET.Element, story: Story, place: Place) -> Block:
        table = Table(node, self.styles)
        widths = table.widths(place.room)
        rows: list[dict[str, Any]] = []
        for row, line in zip(table.rows, table.cells, strict=True):
            header = row.find(f"{q('trPr')}/{q('tblHeader')}")
            cells = [self.cell(cell, widths, story, place) for cell in line]
            rows.append({"cells": cells, "header": on(header) is True, **row_props(row)})
        found = {"type": "table", "widths": widths, "rows": rows, **table.place()}
        if name := self.names.get(node):
            found["id"] = name
            if not simple(node):
                found["fixed"] = True
        return found

    def cell(self, cell: Cell, widths: list[float], story: Story, place: Place) -> dict[str, Any]:
        found: dict[str, Any] = {
            "span": cell.span,
            "merged": cell.merge == "continue",
            "fill": cell.fill,
        }
        room = sum(widths[cell.column : cell.column + cell.span]) or place.room / 2
        left, right = cell.insets["left"], cell.insets["right"]
        inside = Place(max(12.0, room - left - right), cell.fill or place.ground, cell.under)
        if cell.under.paragraph or cell.under.letters:
            self.unders.setdefault(cell.under.key, cell.under)
            found["under"] = list(self.unders).index(cell.under.key)
        # The words of a cell that only goes on from above aren't shown, but keep their ids.
        found["blocks"] = self.blocks(cell.node, story, inside)
        if cell.merge == "continue":
            return found
        if cell.down > 1:
            found["down"] = cell.down
        lines = {side: line for side, (_, line) in cell.lines.items() if line}
        if lines:
            found["lines"] = lines
        insets = [cell.insets[side] for side in ("left", "top", "right", "bottom")]
        if insets != [5.4, 0.0, 5.4, 0.0]:
            found["insets"] = [round(one, 2) for one in insets]
        if cell.anchor in ("center", "bottom"):
            found["anchor"] = cell.anchor
        turned = val(cell.node.find(f"{q('tcPr')}/{q('textDirection')}")) or ""
        if turned.startswith(("btLr", "tbRl", "lrTbV", "tbLrV", "tb", "rl")):
            found["turned"] = -90 if turned == "btLr" else 90
        return found

    def paragraph(self, node: ET.Element, story: Story, place: Place) -> Block:
        styles, ppr = self.styles, node.find(q("pPr"))
        ident = styles.known(val(ppr.find(q("pStyle")) if ppr is not None else None))
        style, look, base, plain = self.dressed(ident, ppr, place)
        runs: list[dict[str, Any]] = []
        things: list[dict[str, Any]] = []
        name, kept = self.names.get(node, ""), {}
        locked = not name or node in self.fields
        if not locked and mixed(node):
            held = Pieces(node)
            locked = not held.whole
            if not locked:
                kept = {
                    each: f"{name}#{n}" for n, one in enumerate(held.kept) for each in one.nodes
                }
        Runs(self, story, base, plain, runs, things, kept).read(node)
        if not styles.wants("ulTrailSpace"):
            bare(runs)
        mark = self.ending(ppr.find(q("rPr")) if ppr is not None else None, base)
        if node in self.names:
            self.used.add(ident)
            if look.get("list"):
                self.enlisted[look["list"]] = None
        sign = styles.lists.sign(look) if look.get("list") else None
        # An empty paragraph is as high as the letters of its mark.
        own = base if any(run.get("text") for run in seen(runs)) else {**base, **mark}
        found: Block = {
            "type": "p",
            "id": name,
            **self.shape(ident, style, look, own),
            "runs": merged(runs),
            "locked": locked,
        }
        ended = ppr.find(f"{q('rPr')}/{q('del')}") if ppr is not None else None
        if ended is not None and all(run.get("gone") for run in seen(runs) if run.get("text")):
            found["gone"] = True  # Its end was taken out with all its words.
        if sign is not None:
            self.signed(found, sign, look, {**base, **mark}, base)
        if own is base and (end := unlike(look_json({**base, **mark}), look_json(base))):
            found["end"] = end
        if things:
            found["things"] = things
        return found

    def ending(self, rpr: ET.Element | None, base: Said) -> Said:
        """How the mark at a paragraph's end looks, as far as it says so."""
        ident = val(rpr.find(q("rStyle"))) if rpr is not None else None
        style = self.styles.letters_in(ident, base) if ident in self.styles.by_id else {}
        return {**style, **letters(rpr, self.styles.theme)}

    def dressed(
        self, ident: str, ppr: ET.Element | None, place: Place
    ) -> tuple[Look, Said, Said, str]:
        """What a paragraph's style and it itself say: the style, how the paragraph looks, how its
        letters do, and the colour of those that have none."""
        styles = self.styles
        style = styles.look(ident, place.under)
        look = styles.lists.under(style.paragraph, paragraph_look(ppr, styles.theme))
        plain = "#FFFFFF" if dark(look.get("fill") or place.ground) else ""
        base = {**style.letters, "color": style.letters.get("color") or plain}
        return style, look, base, plain

    def shape(self, ident: str, style: Look, look: Said, base: Said) -> Block:
        """How a paragraph looks, whatever its words and those around it. What it has to do with
        its neighbours (the room between two of a kind, a box around several) is the page's to
        work out, as they change while it's typed into."""
        outline = look.get("outline", 9)
        found: Block = {
            "heading": outline + 1 if outline < 6 and not style.heading else style.heading,
            "align": aligned(look),
            "before": round(look.get("before", 0), 1),
            "after": round(look.get("after", 0), 1),
            "line": round(look.get("line", 1), 3),
            "left": round(look.get("left", 0), 1),
            "first": round(look.get("first", 0), 1),
            "marker": "",
            "level": int(look.get("level", 0)) if look.get("list") else 0,
            "look": look_json(base),
        }
        if ident != self.styles.usual:
            found["style"] = ident
        if look.get("list"):
            found["list"] = look["list"]
        # As a web page has it around a paragraph.
        for bit, side in enumerate(("before", "after"), 1):
            if look.get(side + "_auto"):
                found[side], found["auto"] = AUTO, found.get("auto", 0) + bit
        for key in ("right", "leading"):
            if look.get(key):
                found[key] = round(look[key], 1)
        for key in ("exact", "keep", "whole", "fresh", "rtl", "contextual"):
            if look.get(key) and (key != "exact" or "leading" in found):
                found[key] = True
        if look.get("widow") is False:
            found["alone"] = True  # A line of it may stand alone on a page.
        if look.get("grid") is False:
            found["free"] = True  # Its lines don't keep to those the pages have.
        if look.get("fill"):
            found["fill"] = look["fill"]
        lines = {side: line for side, line in look.get("lines", {}).items() if line}
        if lines:
            found["lines"] = lines
        tabs = [[at, *((kind, leader) if leader else (kind,))] for at, kind, leader in listed(look)]
        if tabs:
            found["tabs"] = tabs
        if (frame := look.get("frame")) is not None and (said := framed(frame)):
            found["frame"] = said
        return found

    def signed(self, found: Block, sign: tuple[str, Any], look: Said, mark: Said,
               base: Said) -> None:  # fmt: skip
        """The sign of a list, how it looks, and how far from its start the words begin."""
        text, level = sign
        found["marker"] = text
        if not text:
            return
        own = {**mark, **level.letters}
        if level.kind == "bullet" and symbols(own.get("font", "")):
            own["font"] = ""  # It's a sign any font has now.
        own = {key: value for key, value in look_json(own).items() if key != "u"}
        said = unlike(own, look_json(base))
        if level.then == "tab":
            left, first = look.get("left", 0), look.get("first", 0)
            start = left + first
            stops = [at for at, kind, _ in listed(look) if kind not in ("bar",)]
            if first < 0:
                stops.append(left)
            wide = breadth(text) * float(own.get("size") or base.get("size") or 11)
            gap = min((at - start for at in stops if at - start > wide), default=0.0)
            usual = self.tab * (1 + (start + wide) // self.tab) - start
            said["gap"] = round(gap or usual, 1)
        elif level.then == "space":
            said["gap"] = 0
        if level.side in ("right", "end", "center"):
            said["side"] = "center" if level.side == "center" else "right"
        found["sign"] = said

    # Notes

    def note(self, node: ET.Element) -> str:
        """The sign of a note, which is read when its sign is met."""
        kind = "foot" if local(node) == "footnoteReference" else "end"
        name = f"{kind}notes"
        if name not in self.kept:
            root = self.styles.part(name)
            tag = q(f"{kind}note")
            self.kept[name] = {
                one.get(q("id")) or "": one
                for one in (root.findall(tag) if root is not None else ())
                if (one.get(q("type")) or "normal") == "normal"
            }
        held = self.kept[name].get(node.get(q("id")) or "")
        if held is None:
            return ""
        if on_said(node, "customMarkFollows", False):
            sign = ""
        else:
            self.numbered[kind] += 1
            sign = counted(self.numbered[kind], self.counting(kind))
        target = next(
            (t for k, t, e in relationships(self.package, self.part).values()
             if k == KINDS + name and not e),
            f"word/{name}.xml",
        )  # fmt: skip
        story = self.story(target)
        story.note = sign
        blocks = self.blocks(held, story, Place(self.pages[0].room))
        self.notes.append(
            {"mark": sign, "blocks": blocks, **({"end": True} if kind == "end" else {})}
        )
        return sign

    def counting(self, kind: str) -> str:
        """How notes are numbered: 1, 2, 3, or i, ii, iii."""
        tag = f"{kind}notePr"
        held = [page.node.find(q(tag)) for page in self.pages if page.node is not None]
        for one in (*held, self.styles.setting(tag)):
            said = val(one.find(q("numFmt"))) if one is not None else None
            if said:
                return said
        return "decimal" if kind == "foot" else "lowerRoman"


def unlike(own: Said, other: Said) -> Said:
    """What some letters are that others aren't."""
    said = {key: value for key, value in own.items() if value != other.get(key)}
    return said | {key: False for key in ("b", "i") if other.get(key) and not own.get(key)}


def breadth(sign: str) -> float:
    """About how wide a list's sign is, for its size."""
    return sum(0.28 if char in ".,:;()[] ijl" else 0.7 if char.isupper() else 0.5 for char in sign)


def story_in(story: Story) -> Story:
    """What's in a text box is a text of its own, with the pictures of the part it's in."""
    return Story(story.part, story.rels, story.things, note=story.note)


def aligned(look: Said) -> str:
    side = str(look.get("align") or "")
    if not look.get("rtl"):
        return side
    return {"left": "right", "right": "left", "": "right"}.get(side, side)


def framed(node: ET.Element) -> dict[str, Any] | None:
    """A paragraph in a box of its own: a large first letter, or one put somewhere else."""
    drop = val(node, "dropCap")
    if drop in ("drop", "margin"):
        return {"drop": max(1, int(number(val(node, "lines"), 3))), "margin": drop == "margin"}
    found: dict[str, Any] = {}
    for axis, usual in (("x", "text"), ("y", "text")):
        side, away = val(node, f"{axis}Align"), val(node, axis)
        anchor = val(node, "hAnchor" if axis == "x" else "vAnchor") or usual
        if side and side != "inline":
            found[f"side_{axis}"] = side
            if axis == "y" and anchor == "text":
                anchor = "margin"  # A paragraph has no foot to put something at.
        elif away is not None:
            found[axis] = round(twips(away), 1)
        found[f"from_{axis}"] = {"text": "column" if axis == "x" else "paragraph"}.get(
            anchor, anchor
        )
    if val(node, "w"):
        found["w"] = round(twips(val(node, "w")), 1)
    if val(node, "h"):
        found["h"] = round(twips(val(node, "h")), 1)
    room = [round(twips(val(node, side)), 1) for side in ("hSpace", "vSpace")]
    if any(room):
        found["pad"] = [room[0], room[1], room[0], room[1]]
    wrap = val(node, "wrap") or "auto"
    found["wrap"] = {"none": "above", "notBeside": "above"}.get(wrap, "square")
    return found


# What an edit can write back


def mixed(node: ET.Element) -> bool:
    """Whether a paragraph has more in it than its letters and what marks them."""
    for one in node:
        if one.tag == q("hyperlink"):
            if mixed(one):
                return True
        elif one.tag == q("r"):
            if any(part.tag not in WORDS for part in one) or unseen(one.find(q("rPr"))):
                return True
        elif one.tag != q("pPr") and one.tag not in MARKS:
            return True
    return False

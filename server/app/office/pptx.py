"""An answer as a PowerPoint presentation. office/outline.py reads its slides, and each is made of
a layout of the deck they're put into: Aether's own (files/house_deck.py), or one whose design was
taken (files/deck_design.py). What doesn't fit is written smaller, as PowerPoint does it, or goes on
with another slide."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import datetime
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from ..files import blank_deck, house_deck, slide_notes
from ..files.deck_design import NOWHERE, called, entitled, roomiest
from ..files.drawing import EMU, A, R, a
from ..files.ooxml import fit, related, serialize
from ..files.pictures import put
from ..files.slide_listing import Listing, layouts
from ..files.slide_model import FURNITURE, HYPERLINK, IMAGE, P, holder, p
from ..files.slide_things import PICTURE, known_as
from ..files.slides import Deck
from . import flows
from .fitting import Room, columns, fitted, height, room, rows, said, shared
from .markdown import Run, Table
from .outline import LISTED, Kind, Page, Point, pages

MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
# The layouts for a kind of slide, by PowerPoint's own names for them, the best first.
LAYOUTS: dict[Kind, tuple[str, ...]] = {
    "title": ("title", "ctrTitle"),
    "part": ("secHead", "title"),
    "points": ("obj", "tx", "txAndObj"),
    "sides": ("twoTxTwoObj", "twoObj"),
    "table": ("obj", "tx"),
    "figure": ("obj", "tx"),
}
# Those of Aether's own design have a name only: for a few points, and by how many cards or steps
# there are.
OWN = {
    ("points", 0): "Key Points",
    **{("cards", n): f"{name} Cards" for n, name in ((3, "Three"), (4, "Four"), (6, "Six"))},
    **{("steps", n): f"{name} Steps" for n, name in ((3, "Three"), (4, "Four"), (5, "Five"))},
}
FEW = 5  # As many points are few, if none has any under it.
SIGNS = {"open": "\u00a8", "done": "\u00fe"}  # The boxes to check that Wingdings has.
TITLES = ("title", "ctrTitle")
SEATS = ("", "obj", "body", "subTitle")  # The places for words, but for the title.
STYLE = "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"  # Medium Style 2 - Accent 1.
TABLES = "ppt/tableStyles.xml"
SIZES = (18, 16, 14, 12, 11, 10)  # Of a table's letters.
CITED = re.compile(r"((?:\s?\[\d{1,3}\](?!\())+)")
NUMBER = re.compile(r"^[($€£]*[-+−–]?[$€£]?\d[\d,. ]*(?:%|[KMB]n?|k)?\)?$")
MONO = "Consolas"
QUIET = 16  # The size of a list of sources.
APART = 24.0  # Between a table and what's said over or under it, in points.
PADDED = {"marL": "137160", "marR": "137160"}  # Of a table's cells.
FOOT = (
    f'<p:sld xmlns:a="{A}" xmlns:p="{P}"><p:sp><p:nvSpPr><p:cNvPr id="2" name="Footer"/>'
    '<p:cNvSpPr/><p:nvPr><p:ph type="ftr"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/>'
    '<a:lstStyle/><a:p><a:r><a:rPr lang="en-US" dirty="0"/><a:t>{title}</a:t></a:r></a:p>'
    '</p:txBody></p:sp><p:sp><p:nvSpPr><p:cNvPr id="3" name="Number"/><p:cNvSpPr/><p:nvPr>'
    '<p:ph type="sldNum"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p>'
    '<a:fld id="{{8D1F0B72-5C3E-4A19-8E47-92A6C4D3B502}}" type="slidenum"><a:rPr lang="en-US" '
    'dirty="0"/><a:t>{number}</a:t></a:fld><a:endParaRPr lang="en-US" dirty="0"/></a:p>'
    "</p:txBody></p:sp></p:sld>"
)


def build(content: str, title: str, moment: datetime, design: bytes | None = None) -> bytes:
    """`design`: a deck whose layouts are used, and the foot of its slides. They aren't in what's
    made."""
    if design is None:
        house = house_deck.house(fit(title))
        return Talk(blank_deck.deck(title, house, moment), title).made(pages(content, title))
    talk = Talk(design, title)
    talk.foot = talk.package.xml(talk.deck.slides[0])
    entitled(talk.deck, title, moment)
    return talk.made(pages(content, title))


class Talk:
    """A presentation that's being made, slide by slide."""

    def __init__(self, base: bytes, title: str) -> None:
        self.deck = Deck(base)
        self.package = self.deck.package
        self.listing = Listing(self.package, self.deck.part, self.deck.slides)
        self.title = title
        # The slide whose date, footer and number the others have. There's none in Aether's own.
        self.foot: ET.Element | None = None
        self.known = list(layouts(self.package, self.deck.part))
        self.roomy = ""  # The layout for words where none is known by its type or name.
        self.layouts = {kind: self.layout(kind) for kind in LAYOUTS}
        self.own = {
            kind: str(one["id"])
            for kind, name in OWN.items()
            for one in self.known
            if one["name"] == name and not one["type"]
        }
        self.order: dict[str, list[int]] = {}
        self.rooms = self.measured(base)
        if len(self.rooms[self.layouts["points"]]) < 2 or not self.rooms[self.layouts["title"]]:
            raise NOWHERE

    def style(self) -> str:
        """The look that new tables of a deck have."""
        raw = self.package.read(TABLES) if self.package.has(TABLES) else b""
        said = re.search(rb'<a:tblStyleLst[^>]*\bdef="([^"]+)"', raw)
        return said[1].decode() if said else STYLE

    def beneath(self, number: int) -> ET.Element | None:
        """What stands at the foot of a slide."""
        if self.foot is None:
            return ET.fromstring(FOOT.format(title=escape(fit(self.title)), number=number))
        first = int(self.listing.root.get("firstSlideNum") or 1)
        for one in self.foot.iter(a("fld")):
            if one.get("type") == "slidenum" and (text := one.find(a("t"))) is not None:
                text.text = str(number + first - 1)
        return self.foot

    def layout(self, kind: Kind) -> str:
        """The layout for a kind of slide."""
        if not self.known:
            raise NOWHERE
        if found := called(self.known, LAYOUTS[kind]):
            return found
        first = called(self.known, LAYOUTS["title"]) or str(self.known[0]["id"])
        if kind in ("title", "part"):
            return first
        if not self.roomy:
            own = set(OWN.values())
            others = [one for one in self.known if one["name"] not in own and one["id"] != first]
            self.roomy = roomiest(self.deck, others) or first
        return self.roomy

    @staticmethod
    def seats(root: ET.Element) -> list[ET.Element]:
        """The places for words of a slide or a layout, but for its title."""
        return [
            shape
            for shape in root.iter(p("sp"))
            if (seat := holder(shape)) is not None and (seat.get("type") or "") in SEATS
        ]

    def measured(self, base: bytes) -> dict[str, list[Room]]:
        """How much room each layout has for words: the title's first, then the others in the
        order they're filled."""
        names = sorted({*self.layouts.values(), *self.own.values()})
        ops = [
            {"op": "new_slide", "id": f"+{n}", "layout": name} for n, name in enumerate(names, 1)
        ]
        told = Deck(base).drafts(ops)
        found = {}
        for n, name in enumerate(names, 1):
            title: list[Room] = []
            others: list[Room] = []
            for shape in told["slides"][f"+{n}"]["shapes"]:
                kind = shape.get("placeholder")
                if kind is None or shape.get("fixed") or kind in FURNITURE:
                    continue
                if kind in TITLES:
                    title.append(room(shape, told["levels"]))
                elif kind in SEATS:
                    others.append(room(shape, told["levels"]))
            self.order[name] = self.arranged(name, others)
            found[name] = [*title[:1], *(others[at] for at in self.order[name])]
        return found

    def arranged(self, name: str, rooms: list[Room]) -> list[int]:
        """The places of a layout in the order they're filled. A deck may list them otherwise."""
        root = self.package.xml(name)
        held = [seat for shape in self.seats(root) if (seat := holder(shape)) is not None]
        kinds = [seat.get("type") or "" for seat in held]
        by_number = sorted(range(len(rooms)), key=lambda at: int(held[at].get("idx") or 0))
        by_size = sorted(by_number, key=lambda at: -rooms[at].box[2] * rooms[at].box[3])

        def left(at: int) -> float:
            return rooms[at].box[0]

        kind = root.get("type") or ""
        if kind in LAYOUTS["title"] or kind in LAYOUTS["part"]:
            return sorted(by_number, key=lambda at: kinds[at] != "subTitle")
        if kind == "twoTxTwoObj" and len(rooms) == 4:
            pairs = [
                [at for at in by_number if (kinds[at] == "body") is over] for over in (True, False)
            ]
            if [len(pair) for pair in pairs] == [2, 2]:  # A name, and what's under it, twice.
                heads, unders = (sorted(pair, key=left) for pair in pairs)
                return [at for pair in zip(heads, unders, strict=True) for at in pair]
        if kind == "twoObj":
            return [*sorted(by_size[:2], key=left), *by_size[2:]]
        return by_number if name in self.own.values() else by_size

    # Slides

    def made(self, found: list[Page]) -> bytes:
        for page in found:
            if page.kind in ("cards", "steps") and self.count(page) not in self.own:
                page = replace(page, kind="points", sides=[])
            for number, part in enumerate(self.parted(page)):
                self.add(part, page.notes if number == 0 else "")
        for slide in self.deck.slides:
            self.listing.drop(slide)
        self.listing.sections()
        self.listing.save()
        return self.package.save()

    def parted(self, page: Page) -> list[Page]:
        """A page, or as many as its points or the rows of its table need."""
        places = self.rooms[self.of(page)]
        if page.kind == "points" and len(places) > 1:
            parts = shared(page.points, places[1].small(QUIET) if quiet(page) else places[1])
            return [replace(page, points=points) for points in parts]
        if page.kind == "table" and page.table and len(places) > 1:
            high = places[1].box[3] - self.beside(page, places[1])
            cells = [page.table.header, *page.table.rows]
            _, _, tall = laid(cells, places[1].box[2], high)
            if sum(tall) <= high * 1.02 or len(page.table.rows) < 2:
                return [page]
            # As many rows as there's room for, under the same header.
            some, count = tall[0], 0
            for one in tall[1:]:
                if some + one > high and count:
                    break
                some, count = some + one, count + 1
            first = replace(page.table, rows=page.table.rows[:count])
            rest = replace(page.table, rows=page.table.rows[count:])
            return [
                replace(page, table=first),
                *self.parted(replace(page, points=[], table=rest)),
            ]
        return [page]

    @staticmethod
    def count(page: Page) -> tuple[str, int]:
        return page.kind, len(page.sides)

    def of(self, page: Page) -> str:
        """The layout of a slide."""
        own = self.own.get(self.count(page))
        if own is None or quiet(page):
            return self.layouts[page.kind]
        if page.kind != "points":
            return own
        few = 1 < len(page.points) <= FEW and all(
            point.sign and not point.level for point in page.points
        )
        if few and fitted(page.points, self.rooms[own][1])[0] == 1:
            return own
        return self.layouts["points"]

    @staticmethod
    def beside(page: Page, place: Room) -> float:
        """How much of its place the points over or under a table or a figure take."""
        return height(page.points, place) + APART if page.points else 6.0

    def add(self, page: Page, notes: str) -> None:
        number = len(self.listing.slides) - len(self.deck.slides) + 1
        beside = None if page.kind in ("title", "part") else self.beneath(number)
        part = self.listing.fresh(self.of(page), beside=beside)
        raw = self.package.read(part)
        root = ET.fromstring(raw)
        places = self.rooms[self.of(page)]
        write = Writer(lambda address: related(self.package, part, address, HYPERLINK, True))
        heading = next(
            (
                shape
                for shape in root.iter(p("sp"))
                if (seat := holder(shape)) is not None and seat.get("type") in TITLES
            ),
            None,
        )
        if heading is not None:
            write.fill(heading, [Point(plainly(page.title), sign="")], places[0], bare=True)
        there = self.seats(root)
        seats = [there[at] for at in self.order[self.of(page)]]
        if page.kind == "table" and page.table:
            self.table(root, page, seats, places, write)
        elif page.kind == "figure":
            self.figure(root, part, page, seats, places, write)
        elif page.kind in ("sides", "cards", "steps"):
            self.sides(page, seats, places[1:], write)
        elif seats and page.points:
            bare = page.kind in ("title", "part")
            write.fill(seats[0], page.points, places[1], bare, QUIET if quiet(page) else 0)
        if (tree := root.find(f"{p('cSld')}/{p('spTree')}")) is not None:
            for shape in tree.findall(p("sp")):  # "Click to add text" is for people.
                seat = holder(shape)
                if seat is None or (seat.get("type") or "") in FURNITURE:
                    continue
                if not any(one.text for one in shape.iter(a("t"))):
                    tree.remove(shape)
        self.package.put(part, serialize(raw, root))
        self.listing.put(part, len(self.listing.slides))
        if notes:
            slide_notes.note(self.listing, part, notes)

    def sides(self, page: Page, seats: list[ET.Element], places: list[Room], write: Writer) -> None:
        """Two of them beside each other, or cards or steps, each with its name over it where
        there's a place for that."""
        if len(seats) >= 2 * len(page.sides):
            names = [[Point(plainly(side.title), sign="")] for side in page.sides]
            most = max(height(name, places[2 * at]) for at, name in enumerate(names))
            # A name on two lines has what's under it begin lower, on all of them.
            more = min(max(0.0, most - places[0].h), places[0].box[3])
            for at, side in enumerate(page.sides):
                over, under = places[2 * at], places[2 * at + 1]
                if more:
                    over, under = over.taller(more), under.lower(more)
                    write.stand(seats[2 * at], over)
                    write.stand(seats[2 * at + 1], under)
                write.fill(seats[2 * at], names[at], over, bare=True)
                write.fill(seats[2 * at + 1], side.points, under, bare=page.kind != "sides")
            return
        for seat, place, side in zip(seats, places, page.sides, strict=False):
            title = Point([replace(run, bold=True) for run in side.title], sign="")
            write.fill(seat, [title, *side.points], place)

    def table(
        self,
        root: ET.Element,
        page: Page,
        seats: list[ET.Element],
        places: list[Room],
        write: Writer,
    ) -> None:
        """Lays a table where the points of a slide would be, or under a few of them."""
        tree = root.find(f"{p('cSld')}/{p('spTree')}")
        if tree is None or page.table is None or len(places) < 2:
            return
        less = self.beside(page, places[1])
        cells = [page.table.header, *page.table.rows]
        x, y, wide, high = places[1].box
        _, _, tall = laid(cells, wide, high - less)
        top = self.along(tree, page, seats, places[1], write, sum(tall))
        box = x, y + top, wide
        tree.append(write.table(free(tree), cells, page.table, box, high - less, self.style()))

    def figure(
        self,
        root: ET.Element,
        part: str,
        page: Page,
        seats: list[ET.Element],
        places: list[Room],
        write: Writer,
    ) -> None:
        """A drawn flow, as the Word documents have them, as large as there's room for."""
        from . import figures

        flow = flows.parse(page.figure)
        if flow and said(page.title).casefold() == flow.title.strip().casefold():
            flow = replace(flow, title="")  # The slide says it already.
        done = figures.png(flow) if flow else None
        tree = root.find(f"{p('cSld')}/{p('spTree')}")
        if tree is None or len(places) < 2:
            return
        if flow is None or done is None:
            if seats:
                lines = [Point([Run(line)], sign="") for line in page.figure.split("\n") if line]
                write.fill(seats[0], [*page.points, *lines], places[1])
            return
        x, y, wide, high = places[1].box
        w, h = 6.5 * 72, done[1] * 72
        size = min(wide / w, (high - self.beside(page, places[1])) / h)
        top = self.along(tree, page, seats, places[1], write, h * size)
        node, ident = ET.fromstring(PICTURE), free(tree)
        for one in node.iter(p("cNvPr")):
            words = "; ".join(item.text for item in flow.items)
            one.attrib |= {"id": str(ident), "name": f"Figure {ident - 1}"}
            one.set("descr", fit(f"{flows.default_caption(flow)}. {words}"[:600]))
        media = put(self.package, "ppt", "figure.png", done[0])
        for blip in node.iter(a("blip")):
            blip.set(f"{{{R}}}embed", known_as(self.package, part, IMAGE, media))
        for tag, spot in (
            ("off", {"x": x + (wide - w * size) / 2, "y": y + top}),
            ("ext", {"cx": w * size, "cy": h * size}),
        ):
            for one in node.iter(a(tag)):
                one.attrib |= {name: str(round(value * EMU)) for name, value in spot.items()}
        tree.append(node)

    def along(
        self,
        tree: ET.Element,
        page: Page,
        seats: list[ET.Element],
        place: Room,
        write: Writer,
        tall: float,
    ) -> float:
        """Has what's said over or under a table or a figure be there, and says how far down that
        begins."""
        own = self.beside(page, place)
        for at, seat in enumerate(seats):
            if at or not page.points:
                tree.remove(seat)
                continue
            write.fill(seat, page.points, place)
            stands = place.lower(6 + tall + APART / 2) if page.under else place
            write.stand(seat, stands.taller(own - APART / 2 - stands.box[3]))
        return own if page.points and not page.under else 6


def quiet(page: Page) -> bool:
    """Sources are there to be looked up."""
    return page.kind == "points" and bool(LISTED.match(said(page.title)))


def free(tree: ET.Element) -> int:
    """A number for something new on a slide."""
    return max(int(one.get("id") or 0) for one in tree.iter(p("cNvPr"))) + 1


def laid(
    cells: list[list[list[Run]]], wide: float, high: float
) -> tuple[int, list[float], list[float]]:
    """How large the letters of a table can be for it to fit, how wide its columns are, and how
    high its rows."""
    texts = [[said(row[c]) if c < len(row) else "" for row in cells] for c in range(len(cells[0]))]
    for size in SIZES:
        widths = columns(texts, wide, size)
        tall = [max(one, size * 1.9) for one in rows(cells, widths, size)]
        if sum(tall) <= high or size == 14:  # Rather than smaller it goes on with another slide.
            break
    # Where there's room its rows are a little further apart.
    more = min((high - sum(tall)) / len(tall), size * 0.5)
    return size, widths, [one + more for one in tall] if more > 0 else tall


def hanging(size: float) -> int:
    """How far numbers of that size stand in front of the words, as PowerPoint has it."""
    steps = ((20, 342900), (23, 400050), (26, 457200), (31, 514350))
    return next((far for most, far in steps if size <= most), 571500)


def plainly(runs: list[Run]) -> list[Run]:
    """A title is bold as its layout has it, or not."""
    return [replace(run, bold=False, code=False) for run in runs]


class Writer:
    """Writes words into the places of a slide. `link` gives an address its name there."""

    def __init__(self, link: Callable[[str], str]) -> None:
        self.link = link
        self.links: dict[str, str] = {}

    def fill(
        self,
        shape: ET.Element,
        points: Iterable[Point],
        place: Room,
        bare: bool = False,
        size: int = 0,
    ) -> None:
        """`bare`: a title or what's under one, which has no signs to do without. `size`: of its
        letters, where that isn't what its layout has."""
        body = shape.find(p("txBody"))
        if body is None:
            return
        for old in body.findall(a("p")):
            body.remove(old)
        some = list(points)
        first = 1  # Of the numbers that follow each other.
        for at, point in enumerate(some):
            before = some[at - 1] if at else None
            if point.sign == "number" and (before is None or before.sign != "number"):
                first = point.number
            letters = size or place.levels[min(point.level, 8)].size
            body.append(self.paragraph(point, first, bare, size, hanging(letters)))
        scale, less = fitted(some, place.small(size) if size else place)
        if scale == 1:
            return
        props = body.find(a("bodyPr"))
        if props is not None:
            for old in list(props):
                props.remove(old)
            smaller = {"fontScale": str(round(scale * 100_000))}
            if less:
                smaller["lnSpcReduction"] = str(round(less * 100_000))
            ET.SubElement(props, a("normAutofit"), smaller)

    def paragraph(self, point: Point, first: int, bare: bool, size: int, hang: int) -> ET.Element:
        """`hang`: how far a number stands in front of the words."""
        node = ET.Element(a("p"))
        said = {"lvl": str(min(point.level, 8))} if point.level else {}
        if point.sign == "" and not bare:
            props = ET.SubElement(node, a("pPr"), {"marL": "0", "indent": "0", **said})
            ET.SubElement(props, a("buNone"))
        elif point.sign == "number":
            props = ET.SubElement(node, a("pPr"), {"marL": f"{hang}", "indent": f"-{hang}", **said})
            if point.level:
                props.attrib.pop("marL")
                props.attrib.pop("indent")
            ET.SubElement(props, a("buFont"), {"typeface": "+mj-lt"})
            start = {"startAt": str(first)} if first > 1 and not point.level else {}
            ET.SubElement(props, a("buAutoNum"), {"type": "arabicPeriod", **start})
        elif point.sign in SIGNS:
            hang += 57150
            props = ET.SubElement(node, a("pPr"), {"marL": f"{hang}", "indent": f"-{hang}", **said})
            symbol = {"typeface": "Wingdings", "pitchFamily": "2", "charset": "2"}
            ET.SubElement(props, a("buFont"), symbol)
            ET.SubElement(props, a("buChar"), {"char": SIGNS[point.sign]})
        elif said:
            ET.SubElement(node, a("pPr"), said)
        if size:
            own = node.find(a("pPr"))
            before = ET.Element(a("spcBef"))
            ET.SubElement(before, a("spcPts"), {"val": str(size * 50)})
            (ET.SubElement(node, a("pPr")) if own is None else own).insert(0, before)
        self.runs(node, point.runs, mono=point.mono, **({"sz": f"{size}00"} if size else {}))
        return node

    def runs(self, node: ET.Element, runs: Iterable[Run], mono: bool = False, **more: str) -> None:
        for run in runs:
            for at, piece in enumerate(CITED.split(run.text) if not run.code else [run.text]):
                if at % 2:  # Where it's from, small and raised.
                    numbers = ", ".join(re.findall(r"\d+", piece))
                    self.run(
                        node, replace(run, text=numbers, link=None), False, {"baseline": "30000"}
                    )
                elif piece:
                    self.run(node, replace(run, text=piece), mono or run.code, more)

    def run(self, node: ET.Element, run: Run, mono: bool, more: dict[str, str]) -> None:
        for at, line in enumerate(run.text.split("\n")):
            if at:
                ET.SubElement(node, a("br"))
            if not line:
                continue
            look = {"lang": "en-US", **more}
            look |= {"b": "1"} if run.bold else {}
            look |= {"i": "1"} if run.italic else {}
            look |= {"strike": "sngStrike"} if run.strike else {}
            own = ET.SubElement(node, a("r"))
            props = ET.SubElement(own, a("rPr"), {**look, "dirty": "0"})
            if mono:
                ET.SubElement(props, a("latin"), {"typeface": MONO})
                ET.SubElement(props, a("cs"), {"typeface": MONO})
            if run.link:
                name = self.links.get(run.link) or self.link(run.link)
                self.links[run.link] = name
                ET.SubElement(props, a("hlinkClick"), {f"{{{R}}}id": name})
            ET.SubElement(own, a("t")).text = fit(line)

    @staticmethod
    def stand(shape: ET.Element, place: Room) -> None:
        """Has a place be elsewhere than its layout has it."""
        props = shape.find(p("spPr"))
        if props is None:
            return
        x, y, wide, high = (str(round(one * EMU)) for one in place.box)
        frame = ET.Element(a("xfrm"))
        ET.SubElement(frame, a("off"), {"x": x, "y": y})
        ET.SubElement(frame, a("ext"), {"cx": wide, "cy": high})
        props.insert(0, frame)

    def table(
        self,
        ident: int,
        cells: list[list[list[Run]]],
        table: Table,
        box: tuple[float, float, float],
        high: float,
        style: str,
    ) -> ET.Element:
        size, widths, tall = laid(cells, box[2], high)
        x, y, w = (round(one * EMU) for one in box)
        frame = ET.fromstring(
            f'<p:graphicFrame xmlns:p="{P}" xmlns:a="{A}"><p:nvGraphicFramePr>'
            f'<p:cNvPr id="{ident}" name="Table {ident - 1}"/><p:cNvGraphicFramePr>'
            '<a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
            f'<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{round(sum(tall) * EMU)}"/>'
            f'</p:xfrm><a:graphic><a:graphicData uri="{A.rpartition("/")[0]}/table">'
            f'<a:tbl><a:tblPr firstRow="1" bandRow="1"><a:tableStyleId>{style}</a:tableStyleId>'
            "</a:tblPr><a:tblGrid/></a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
        )
        grid, body = next(frame.iter(a("tblGrid"))), next(frame.iter(a("tbl")))
        for wide in widths:
            ET.SubElement(grid, a("gridCol"), {"w": str(round(wide * EMU))})
        numeric = [
            c > 0  # What the rows are about is on the left, also when it's a year.
            and len(cells) > 1
            and all(NUMBER.match(said(row[c]) or "0") for row in cells[1:] if c < len(row))
            for c in range(len(widths))
        ]
        for at, (row, one) in enumerate(zip(cells, tall, strict=True)):
            line = ET.SubElement(body, a("tr"), {"h": str(round(one * EMU))})
            for c in range(len(widths)):
                cell = ET.SubElement(line, a("tc"))
                text = ET.SubElement(cell, a("txBody"))
                ET.SubElement(text, a("bodyPr"))
                ET.SubElement(text, a("lstStyle"))
                words = ET.SubElement(text, a("p"))
                side = table.align[c] if c < len(table.align) else None
                align = {"right": "r", "center": "ctr"}.get(side or "", "r" if numeric[c] else "")
                if align:
                    ET.SubElement(words, a("pPr"), {"algn": align})
                own = row[c] if c < len(row) else []
                strong = [replace(run, bold=True, code=False) for run in own]
                self.runs(words, own if at else strong, sz=f"{size}00")
                if not own:
                    ET.SubElement(words, a("endParaRPr"), {"lang": "en-US", "sz": f"{size}00"})
                ET.SubElement(cell, a("tcPr"), {**PADDED, "anchor": "ctr"})
        return frame

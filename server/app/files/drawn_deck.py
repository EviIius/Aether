"""The design of a deck whose slides were drawn by hand, as scripts and AI assistants make them: text
boxes and shapes on an empty layout, anew on each slide. Its layouts say nothing of how it looks, so
that's read from the slides themselves: what stands on most of them, where their titles are and
what those look like, where the rest begins and ends, how its words and its first slide look, and
which colours it has.

What comes of it is a deck with a master and layouts that draw all this, for deck_design.py to go on
with."""

# ruff: noqa: E501 - XML parts read better whole.
from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from functools import cached_property
from hashlib import sha256
from statistics import median_low
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from . import blank_deck, house_deck
from .blank_deck import FOOT, NS, Design, group, placeholder, prompt, theme
from .colours import apart, contrast, light, mixed, strong
from .drawing import EMU, R, a, local
from .house_deck import STYLE, Frame, colour, ground, table_style
from .ooxml import Package, serialize
from .pictures import put
from .slide_listing import Listing, layouts
from .slide_model import FURNITURE, IMAGE, THEME, Layer, Reader, Thing, chosen, holder, p, two_ways
from .slide_things import known_as
from .slides import Deck

Box = tuple[float, float, float, float]  # In points.
MOST = 40  # So many slides say how a deck looks.
SAID = ("size", "font", "color")  # What a paragraph says of its letters.
NEAR = 2.5  # What's so close is at the same place.
NONE = (0.0, 0.0, 0.0, 0.0)
TONE = re.compile(r"#[0-9A-F]{6}")
SIDES = {"left": "l", "center": "ctr", "right": "r", "justify": "just"}
ANCHORS = {"top": "t", "middle": "ctr", "bottom": "b"}
PICTURED = ("picture", "chart", "table", "other")
ASKED = prompt("Click to add title")
WORDS = prompt("Click to add text", "Second level", "Third level", "Fourth level", "Fifth level")


def usual[T](values: Iterable[T]) -> T | None:
    """What there's most of; of as many the first."""
    found = Counter(values).most_common(1)
    return found[0][0] if found else None


@dataclass(frozen=True)
class Look:
    """How words look, and how they stand in their box."""

    font: str
    size: float
    tone: str
    bold: bool = False
    italic: bool = False
    caps: str = ""
    spacing: float = 0
    align: str = "left"
    anchor: str = "top"


@dataclass
class Item:
    """Something on a slide: a shape, a picture, a table, or a group with all that's in it."""

    thing: Thing
    shapes: list[dict[str, Any]]
    kinds: tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        x, y, w, h = (self.thing.box[key] for key in ("x", "y", "w", "h"))
        self.box: Box = x, y, w, h
        said = [(shape, words) for shape in self.shapes if (words := written(shape))]
        self.text = "\n".join(words for _, words in said)
        # The shape in it with the largest letters.
        self.head = max((one for one, _ in said), key=lambda one: look_of(one).size, default=None)
        self.look = look_of(self.head) if self.head else None

    def at(self, other: Item) -> bool:
        return all(abs(one - two) <= NEAR for one, two in zip(self.box, other.box, strict=True))

    def like(self, other: Item) -> bool:
        """Whether it's the same thing once more, but for a number in it."""
        return self.at(other) and self.kinds == other.kinds and bare(self.text) == bare(other.text)


def written(shape: dict[str, Any]) -> str:
    lines = (
        "".join(run.get("text", "") for run in paragraph["runs"])
        for paragraph in shape.get("paragraphs") or ()
    )
    return "\n".join(lines).strip()


def bare(text: str) -> str:
    return re.sub(r"\d+", "#", text)


def look_of(shape: dict[str, Any]) -> Look:
    """How the largest of a shape's words look; of those as large the most."""
    found: Counter[Look] = Counter()
    for paragraph in shape.get("paragraphs") or ():
        for run in paragraph["runs"]:
            found[look_in(run, paragraph, shape)] += len(run.get("text", "").strip())
    some = [one for one in found if found[one]] or list(found)
    return max(some, key=lambda one: (one.size, found[one]))


def look_in(run: dict[str, Any], paragraph: dict[str, Any], shape: dict[str, Any]) -> Look:
    said = {**paragraph, **run}
    tone = TONE.search(said.get("color") or "")
    return Look(
        *(said.get("font") or "", round(said.get("size") or 18, 1), tone[0] if tone else ""),
        *(bool(said.get("b")), bool(said.get("i")), said.get("caps") or ""),
        *(round(said.get("spacing") or 0, 1), paragraph.get("align") or "left"),
        shape.get("anchor") or "top",
    )


class Page:
    """A slide as it was drawn."""

    def __init__(self, reader: Reader, at: int, part: str, room: tuple[float, float]) -> None:
        self.at = at
        said = reader.slide(at, part)
        for shape in said["shapes"]:
            levels = reader.sets[shape["levels"]] if "levels" in shape else []
            for paragraph in shape.get("paragraphs") or ():
                level = levels[paragraph["level"]]["run"] if levels else {}
                plain = {**level, **{key: paragraph[key] for key in SAID}}
                paragraph["runs"] = [{**plain, **run} for run in paragraph["runs"]]
        self.layer = reader.own[part]
        self.back = said["background"] if not said.get("image") else ""
        kept: dict[str, list[dict[str, Any]]] = {}
        # The colour that most of it stands on, which may be that of a sheet on its background.
        self.paper = next(iter(TONE.findall(self.back)), "")
        for shape in said["shapes"]:
            fill = TONE.search(shape.get("fill") or "") if shape["type"] == "text" else None
            if fill and shape["w"] * shape["h"] > 0.6 * room[0] * room[1]:
                self.paper = fill[0]
            if name := shape.get("thing"):
                kept.setdefault(name, []).append(shape)
        package = reader.package
        self.items = [
            Item(reader.things[name], shapes, tuple(kind(shape, package) for shape in shapes))
            for name, shapes in kept.items()
        ]


def kind(shape: dict[str, Any], package: Package) -> Any:
    """What a shape is, but for its words and its place."""
    line = shape.get("line")
    image = shape.get("image")
    seen = sha256(package.read(image)).hexdigest() if image and package.has(image) else ""
    return shape["type"], shape.get("fill"), line.get("color") if line else "", seen


@dataclass
class Number:
    """The number of a slide as it's written there: what stands before and after it, and what the
    first slide is counted as."""

    item: Item
    before: str
    after: str
    first: int


@dataclass
class Cover:
    """A slide with a title and little else: the first one, or one between parts."""

    layer: Layer
    ground: ET.Element | None
    behind: list[Item]
    bared: list[Item]  # The ground that words of its own stand on, without them.
    title: Look
    place: Box
    under: Look
    room: Box


class Drawn:
    """What the slides of a deck have in common. `title` is None where that's too little."""

    def __init__(self, deck: Deck) -> None:
        self.deck = deck
        self.wide, self.high = deck.width, deck.height
        reader = deck.reader()
        room = (self.wide, self.high)
        pages = [Page(reader, at, part, room) for at, part in enumerate(deck.slides[:MOST])]
        self.title: Look | None = None
        if len(pages) < 2:
            return
        # Those that say how one looks have the ground that most have.
        self.paper = usual(page.paper for page in pages[1:]) or ""
        self.pages = [page for page in pages[1:] if page.paper == self.paper]
        self.others = [page for page in pages[1:] if page.paper != self.paper]
        self.standing = self.stands()
        titles = self.titles()
        if titles is None:
            return
        # The first slide may be one like all others.
        first = pages[0]
        own = next((one for one in first.items if self.placed(one, titles[0])), None)
        self.first = None if own and first.paper == self.paper else first
        if own and self.first is None:
            titles.append(own)
        looks = [one.look for one in titles if one.look]
        self.title = Look(
            **{key: usual(getattr(one, key) for one in looks) for key in vars(looks[0])}  # type: ignore[arg-type]
        )
        self.titled = titles
        self.standing = [item for item in self.standing if not self.said_on(item)]
        if not self.paper:  # A picture. Its words are seen on it.
            self.paper = "#000000" if light(self.title.tone or "#000000") > 0.4 else "#FFFFFF"

    # What stands on most of them

    def stands(self) -> list[Item]:
        """What is on most slides at the same place, as the slide has it that has most of that."""
        least = max(2, -(-len(self.pages) * 3 // 5))
        best: list[Item] = []
        for page in self.pages[:6]:
            some = [
                item
                for item in page.items
                if (not item.text or self.aside(item))
                and (
                    sum(any(item.like(one) for one in other.items) for other in self.pages) >= least
                    if len(self.pages) > 1
                    else self.edging(item)
                )
            ]
            if len(some) > len(best):
                best = some
        return best

    def aside(self, item: Item) -> bool:
        """Whether something is at an edge of the slides. What's in their middle is what they say,
        also when they say it again."""
        x, y, w, h = item.box
        across, down = (x + w / 2) / self.wide, (y + h / 2) / self.high
        return not (0.1 < across < 0.9 and 0.14 < down < 0.86)

    def said_on(self, item: Item) -> bool:
        """Whether it's a card: what's written on it is another thing on each slide."""
        x, y, w, h = item.box
        if item.text or w * h > 0.45 * self.wide * self.high:
            return False

        def on(other: Item) -> bool:
            across, down = other.box[0] + other.box[2] / 2, other.box[1] + other.box[3] / 2
            return x <= across <= x + w and y <= down <= y + h

        if any(on(title) for title in self.titled):
            return False
        pages = [page for page in self.pages if any(item.like(one) for one in page.items)]
        written_on = [
            page
            for page in pages
            if any(one.text and on(one) and not self.stood(one) for one in page.items)
        ]
        return len(written_on) * 2 >= len(pages)

    def edging(self, item: Item) -> bool:
        """With a single slide to go by: what's at its edge, or at its foot."""
        x, y, w, h = item.box
        if item.text:
            return y > 0.86 * self.high
        return min(x, y, self.wide - x - w, self.high - y - h) <= 1 or y > 0.88 * self.high

    def stood(self, item: Item) -> bool:
        return any(item.like(one) for one in self.standing)

    def number(self) -> Number | None:
        """What counts the slides, if something does."""
        for item in self.standing:
            found = [
                (page, one)
                for page in self.pages
                for one in page.items
                if item.like(one) and re.search(r"\d", one.text)
            ]
            fields = [run for shape in item.shapes for run in runs(shape) if run.get("field")]
            if len(found) < 2 and not fields:
                continue
            for at in range(len(re.findall(r"\d+", item.text))):
                off = {int(re.findall(r"\d+", one.text)[at]) - page.at for page, one in found}
                if len(off) == 1 and (first := off.pop()) in (0, 1):
                    digits = list(re.finditer(r"\d+", item.text))[at]
                    before, after = item.text[: digits.start()], item.text[digits.end() :]
                    # "2 / 6" and "Page 2 of 6" were about that deck.
                    after = "" if re.search(r"\d", after) else after
                    return Number(item, before, after, first)
        return None

    def footer(self, number: Number | None) -> Item | None:
        """The words at the foot of the slides."""
        some = [
            item
            for item in self.standing
            if item.look
            and item.box[1] > 0.85 * self.high
            and not (number and item is number.item)
            and len(item.shapes) == 1
            and not item.shapes[0].get("fill")
            and "\n" not in item.text
        ]
        return max(some, key=lambda one: len(one.text), default=None)

    # Titles

    def titles(self) -> list[Item] | None:
        """The titles: words that are others on each slide, at the same place on most of them. Of
        two such places it's the one with the larger letters."""
        words = [
            [
                item
                for item in page.items
                if item.look
                and item.head
                and item.head["y"] < 0.45 * self.high
                and len(item.text) < 200
                and not self.stood(item)
            ]
            for page in self.pages
        ]
        least = max(1, -(-len(self.pages) // 2))
        best: list[Item] = []
        for some in words[:6]:
            for item in some:
                found = [
                    one
                    for others in words
                    if (one := next((one for one in others if self.placed(one, item)), None))
                ]
                if len(found) < least:
                    continue
                rank = (len(found), item.look.size if item.look else 0)
                if not best or rank > (len(best), best[0].look.size if best[0].look else 0):
                    best = found
        return best if best and self.heading(best[0]) else None

    def heading(self, item: Item) -> bool:
        """Whether words are written like a title: larger than all else that's on most slides, and
        with a single slide to go by where titles are."""
        if not item.look or not item.head:
            return False
        others = Counter[float]()
        for page in self.pages:
            for one in page.items:
                if one.look and not self.placed(one, item) and not self.stood(one):
                    others[one.look.size] += len(one.text)
        if others and item.look.size < 1.12 * others.most_common(1)[0][0]:
            return False
        if len(self.pages) > 1 and others:
            return True
        low, wide = item.head["y"] + item.head["h"] / 2, item.head["w"]
        return bool(low < 0.3 * self.high and wide > 0.4 * self.wide)

    @staticmethod
    def placed(item: Item, other: Item) -> bool:
        """Whether two titles are at the same place. A box may be as wide as its words."""
        one, two = item.head, other.head
        if not one or not two or not item.look or not other.look:
            return False
        across = (
            abs(one["x"] - two["x"]),
            abs(one["x"] + one["w"] - two["x"] - two["w"]),
            abs(one["x"] + one["w"] / 2 - two["x"] - two["w"] / 2),
        )
        down = abs(one["y"] - two["y"]), abs(one["y"] + one["h"] / 2 - two["y"] - two["h"] / 2)
        return min(across) <= 5 and min(down) <= 5 and abs(item.look.size - other.look.size) <= 6

    def place(self) -> Box:
        """Where titles are: as wide as the widest, and to the edge of what's under them."""
        heads = [item.head for item in self.titled if item.head]
        x = median_low([one["x"] for one in heads])
        y = median_low([one["y"] for one in heads])
        high = median_low([one["h"] for one in heads])
        end = max(one["x"] + one["w"] for one in heads)
        if self.panel:
            side, _, room, _ = self.panel
            end = min(end, side + room - max(8, (x - side) / 2)) if x >= side else end
        elif self.title and self.title.align == "left":
            left, _, wide, _ = self.area
            beside = [
                item.box[0]
                for item in self.standing
                if item.box[0] > x + 0.3 * self.wide
                and item.box[1] < y + high
                and item.box[1] + item.box[3] > y
            ]
            far = min([left + wide, *(one - 8 for one in beside)])
            end = max(end, far) if not beside else min(max(end, far), far)
        return x, y, end - x, high

    @cached_property
    def panel(self) -> Box | None:
        """A side of the slides that's there for their titles."""
        heads = [item.head for item in self.titled if item.head]
        x = median_low([one["x"] + one["w"] / 2 for one in heads])
        y = median_low([one["y"] + one["h"] / 2 for one in heads])
        for item in self.standing:
            left, top, wide, high = item.box
            if any(shape.get("fill") for shape in item.shapes) and high > 0.6 * self.high:
                if wide < 0.6 * self.wide and left <= x <= left + wide and top <= y <= top + high:
                    return item.box
        return None

    # What's under them

    def content(self, page: Page) -> list[Item]:
        """What a slide has to say, without what's over its title or on a side with that."""
        title = next((one for one in page.items if any(one is own for own in self.titled)), None)
        found = []
        for item in page.items:
            if item is title or self.stood(item):
                continue
            if self.panel:
                side, _, room, _ = self.panel
                if side <= item.box[0] + item.box[2] / 2 <= side + room:
                    continue
            if title and title.head:
                x, y, w, h = item.box
                head = title.head
                over = y + h <= head["y"] + head["h"] + 4
                if over and x < head["x"] + head["w"] and x + w > head["x"]:
                    continue
            found.append(item)
        return found

    @cached_property
    def area(self) -> Box:
        """Where slides have what they say."""
        edges = []
        for page in self.pages:
            boxes = [inner(shape) for item in self.content(page) for shape in item.shapes]
            boxes = [box for box in boxes if box[2] < 0.97 * self.wide]
            if boxes:
                edges.append(
                    (
                        min(x for x, _, _, _ in boxes),
                        min(y for _, y, _, _ in boxes),
                        max(x + w for x, _, w, _ in boxes),
                        max(y + h for _, y, _, h in boxes),
                    )
                )
        heads = [inner(item.head) for item in self.titled if item.head]
        start = median_low([x for x, _, _, _ in heads])
        under = median_low([y + h for _, y, _, h in heads])
        left = usual(round(one[0] / 3) * 3 for one in edges) if edges else None
        lefts = [one[0] for one in edges if left is not None and abs(one[0] - left) <= 3]
        x = min(lefts) if lefts else start
        if self.title and self.title.align == "left" and abs(x - start) <= 14 and not self.panel:
            x = start
        x = min(max(x, 0.02 * self.wide), 0.6 * self.wide)
        end = max((one[2] for one in edges), default=0)
        if self.title and self.title.align == "center" and edges:
            x = max(0.02 * self.wide, min(x, self.wide - end, *(one[0] for one in edges)))
        tall = [i.box[0] for i in self.standing if i.box[3] > 0.4 * self.high and i.box[0] > x]
        margin = x - (self.panel[0] + self.panel[2]) if self.panel else x
        end = max(end, self.wide - margin) if 0 < margin < 0.2 * self.wide else end
        end = min([end, 0.98 * self.wide, *(one - 10 for one in tall)])
        top = median_low([one[1] for one in edges]) if edges else under + 0.05 * self.high
        if not self.panel:
            top = min(max(top, under + 6), under + 0.12 * self.high)
        low = [i.box[1] for i in self.standing if i.box[1] > 0.8 * self.high]
        bottom = min([0.94 * self.high, *(one - 0.02 * self.high for one in low)])
        return x, top, end - x, bottom - top

    def words(self) -> Look:
        """How what's written under the titles looks."""
        found: Counter[Look] = Counter()
        lists: Counter[float] = Counter()
        for page in self.pages:
            for item in self.content(page):
                for shape in item.shapes:
                    for paragraph in shape.get("paragraphs") or ():
                        for run in paragraph["runs"]:
                            letters = len(run.get("text", "").strip())
                            look = look_in(run, paragraph, shape)
                            if not letters or look.size < 9 or look.bold:
                                continue
                            found[look] += letters
                            if shape["w"] > 0.4 * self.wide and not shape.get("fill"):
                                lists[look.size] += letters
        fonts: Counter[str] = Counter()
        tones: Counter[str] = Counter()
        for look, letters in found.items():
            fonts[look.font] += letters
            if look.tone and contrast(look.tone, self.paper) >= 4.5:
                tones[look.tone] += letters
        dark = light(self.paper) < 0.18
        share = (1 + self.wide / 960) / 2
        size = (lists or Counter({18 * share: 1})).most_common(1)[0][0]
        return Look(
            fonts.most_common(1)[0][0] if fonts else self.title.font if self.title else "Calibri",
            min(max(size, 14 * share), 24 * share),
            tones.most_common(1)[0][0] if tones else "#FFFFFF" if dark else "#222222",
        )

    # Slides with a title and little else

    def cover(self, page: Page) -> Cover | None:
        words = [
            item
            for item in page.items
            if item.look and item.head and not self.stood(item) and len(item.text) < 300
        ]
        if not words:
            return None

        def size(item: Item) -> float:
            return item.look.size if item.look else 0

        title = max(words, key=lambda one: (size(one), -one.box[1]))
        head, look = title.head, title.look
        if not head or not look:
            return None
        low = head["y"] + head["h"] / 2
        under = [
            item
            for item in words
            if item is not title and item.head and item.head["y"] >= low and size(item) < look.size
        ]
        second = max(under, key=size, default=None)
        kept = [one for one in (title, second) if one]
        dropped = [item for item in words if all(item is not one for one in kept)]
        behind = [
            item
            for item in page.items
            if (not item.text or self.stood(item)) and not self.left_over(item, kept, dropped)
        ]
        size_two = max(12.0, round(look.size * 0.45))
        plain = second.look if second and second.look else None
        less = plain or replace(look, size=size_two, bold=False, anchor="top")
        place, room = self.stacked(title, second, less)
        return Cover(
            layer=page.layer,
            ground=ground_of(page.layer),
            behind=behind,
            bared=[item for item in kept if any(shape.get("fill") for shape in item.shapes)],
            title=replace(look, anchor="bottom"),
            place=place,
            under=replace(less, anchor="top"),
            room=room,
        )

    def left_over(self, item: Item, kept: list[Item], dropped: list[Item]) -> bool:
        """What would have nothing to say without what was on it: a photo of something, or the
        ground of words that aren't kept."""
        x, y, w, h = item.box
        share = w * h / (self.wide * self.high)
        if any(shape["type"] in PICTURED for shape in item.shapes):
            only = all(shape["type"] in ("picture", "text") for shape in item.shapes)
            return not only or 0.12 < share < 0.9

        def on(other: Item) -> bool:
            across, down, wide, high = other.box
            return x <= across + wide / 2 <= x + w and y <= down + high / 2 <= y + h

        return share < 0.25 and any(map(on, dropped)) and not any(map(on, kept))

    def stacked(self, title: Item, second: Item | None, less: Look) -> tuple[Box, Box]:
        """The places for a title and for what's under it. A title grows up from where it stands, to
        two lines at least, and what's under it down."""
        look = title.look or less
        x, y, w, h = standing(title)
        ends = y + h
        start = max(0.04 * self.high, min(y, ends - 2.5 * look.size))
        if look.align == "left" and x < 0.3 * self.wide:  # As far from the right as from the left.
            w = max(w, min(self.wide - 2 * x, 0.86 * self.wide))
        elif look.align == "center":
            middle = x + w / 2
            w = max(w, min(0.8 * self.wide, 2 * min(middle, self.wide - middle)))
            x = middle - w / 2
        place = x, start, w, max(ends - start, look.size * 1.3)
        if second is None:
            across, below, wide = x, ends + 0.02 * self.high, w
        else:
            across, below, wide, _ = standing(second)
            if less.align == look.align:
                if less.align == "center":
                    across -= (max(w, wide) - wide) / 2
                wide = max(w, wide)
        deep = min(3.2 * less.size, 0.95 * self.high - below)
        return place, (across, below, wide, max(deep, 1.6 * less.size))

    # Colours

    def tones(self, ink: str) -> dict[str, str]:
        """The colours of a theme: what's written and on what, the ground of cards, what titles are
        written in, and six more by how many slides have them."""
        used: Counter[str] = Counter()
        cards: Counter[str] = Counter()
        area = self.wide * self.high
        for page in [*self.pages, *self.others, *([self.first] if self.first else [])]:
            fills = {one for item in page.items for shape in item.shapes for one in filled(shape)}
            inks = {item.look.tone for item in page.items if item.look}
            used.update({tone: 2 for tone, _ in fills})
            used.update({tone: 1 for tone in inks})
            if page.paper == self.paper:
                cards.update(
                    tone
                    for tone, room in fills
                    if 0.01 < room / area < 0.45 and 1.02 < contrast(tone, self.paper) < 1.6
                )
        title = self.title.tone if self.title else ink
        lively = [tone for tone, _ in used.most_common() if tone and strong(tone, self.paper)]
        first = next((tone for tone in lively if tone != title), "") or next(iter(lively), "")
        plain = title if title and contrast(title, self.paper) >= 4.5 else ""
        deep = [tone for tone in lively if contrast(tone, self.paper) >= 4.5]
        pale = mixed(self.paper, first or ink, 0.12 if light(self.paper) < 0.18 else 0.08)
        spare = [f"#{blank_deck.COLOURS[f'accent{n}']}" for n in range(1, 7)]
        accents: list[str] = []
        for one in [first, *lively, *spare]:
            if one and all(apart(one, other) for other in accents):
                accents.append(one)
        return {
            **{"bg1": self.paper, "tx1": ink, "tx2": plain or next(iter(deep), ink)},
            "bg2": cards.most_common(1)[0][0] if cards else pale,
            **{f"accent{n}": one for n, one in enumerate([*accents, *spare][:6], 1)},
        }

    def header(self) -> str:
        """What the header of its tables stands on."""
        fills = (
            (shape["rows"][0]["cells"][0] or {}).get("fill")
            for page in self.pages
            for item in page.items
            for shape in item.shapes
            if shape["type"] == "table" and shape["rows"] and shape["rows"][0]["cells"]
        )
        return usual(fill for fill in fills if fill and contrast(fill, self.paper) > 2.5) or ""


def filled(shape: dict[str, Any]) -> Iterator[tuple[str, float]]:
    """The colours of a shape, or of the cells of a table, and how much room those have."""
    if tone := TONE.search(shape.get("fill") or ""):
        yield tone[0], shape["w"] * shape["h"]
    for row in shape.get("rows") or ():
        for cell in row["cells"]:
            if cell and (own := TONE.search(cell.get("fill") or "")):
                yield own[0], 0


def runs(shape: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for paragraph in shape.get("paragraphs") or ():
        yield from paragraph["runs"]


def inner(shape: dict[str, Any]) -> Box:
    """A shape's box, or that of its words where nothing shows the box itself."""
    x, y, w, h = shape["x"], shape["y"], shape["w"], shape["h"]
    if shape["type"] != "text" or shape.get("fill") or shape.get("line") or "insets" not in shape:
        return x, y, w, h
    left, top, right, bottom = shape["insets"]
    return x + left, y + top, w - left - right, h - top - bottom


def standing(item: Item) -> Box:
    """Where the words themselves are in their box, more or less."""
    head = item.head or {}
    x, y, w, h = head["x"], head["y"], head["w"], head["h"]
    left, top, right, bottom = head["insets"]
    wide, look = max(1.0, w - left - right), look_of(head)
    # A letter is about half as wide as it's high.
    lines = sum(-(-len(line) * look.size * 0.5 // wide) for line in item.text.split("\n"))
    tall = max(1, lines) * look.size * 1.2
    spare = h - top - bottom - tall
    return x + left, y + top + {"top": 0, "middle": spare / 2}.get(look.anchor, spare), wide, tall


def ground_of(layer: Layer) -> ET.Element | None:
    """What a slide has as its background, itself or from its layout or its master."""
    for one in layer.chain():
        node = one.root.find(f"{p('cSld')}/{p('bg')}")
        if node is not None:
            return node
    return None


# As a deck with layouts


def drawn(deck: Deck) -> bool:
    """Whether most slides have what they say in boxes of their own, and not in a layout's places.
    Titles may be in theirs, where those are PowerPoint's plain ones and they say themselves how
    they look."""
    some = deck.slides[1 : MOST + 1]
    plain = bare_design(deck)
    own = 0
    for part in some:
        seats = {
            seat.get("type") or "": shape
            for shape in deck.package.xml(part).iter(p("sp"))
            if (seat := holder(shape)) is not None and seat.get("type") not in FURNITURE
            if any((one.text or "").strip() for one in shape.iter(a("t")))
        }
        own += (
            not seats
            or plain
            and seats.keys() <= {"title", "ctrTitle"}
            and all(
                any(run.get("sz") or len(run) for run in shape.iter(a("rPr")))
                for shape in seats.values()
            )
        )
    return len(some) > 0 and own * 5 >= len(some) * 3


def bare_design(deck: Deck) -> bool:
    """Whether a deck has the design that PowerPoint starts with, or a script."""
    layer = deck.reader().layer(deck.slides[-1])
    return layer.theme.colours.get("accent1") in STOCK and not any(some for _, some in art(layer))


def redrawn(deck: Deck) -> bytes | None:
    """A deck that has a hand-drawn one's look in its layouts, with an empty title slide and one that
    has what stands at the foot of the others."""
    try:
        found = Drawn(deck)
        return Redraw(found).made() if found.title else None
    except (ArithmeticError, LookupError, TypeError, ValueError):
        return None  # Whatever somebody's deck is made like, it may still have layouts.


class Redraw:
    def __init__(self, found: Drawn) -> None:
        self.found = found
        self.title = found.title or Look("Calibri", 28, "")
        self.words = found.words()
        self.area = found.area
        self.tones = found.tones(self.words.tone)
        self.number = found.number()
        self.footer = found.footer(self.number)
        # None: the first slide is like all others.
        self.cover = found.cover(found.first) if found.first else None
        between = [page for page in found.others if few(page, found)]
        # The last slide often only says thanks. It will do where there's no other.
        self.part = next((one for page in between if (one := found.cover(page))), None)

    # Looks and places

    def said(self, tone: str) -> str:
        """A colour as the theme calls it, if it does."""
        for name in ("tx1", "bg1", "tx2", "bg2", *(f"accent{n}" for n in range(1, 7))):
            if self.tones[name] == tone:
                return colour(name)
        return (
            f'<a:solidFill><a:srgbClr val="{tone[1:]}"/></a:solidFill>' if tone else colour("tx1")
        )

    def face(self, font: str, major: bool = False) -> str:
        """A font, unless it's what the theme has there."""
        known = self.title.font if major else self.words.font
        return f"<a:latin typeface={quoteattr(font)}/>" if font and font != known else ""

    def letters(self, look: Look, major: bool = False) -> str:
        """What a level says of its letters."""
        more = "".join(
            f' {key}="{value}"'
            for key, value in (
                ("b", int(look.bold)),
                ("i", int(look.italic)),
                ("cap", look.caps),
                ("spc", round(look.spacing * 100) or ""),
            )
            if value != ""
        )
        return (
            f'<a:defRPr sz="{round(look.size * 100)}"{more}>{self.said(look.tone)}'
            f"{self.face(look.font, major)}</a:defRPr>"
        )

    def style(self, look: Look, major: bool = False) -> str:
        side = SIDES.get(look.align, "l")
        return (
            f'<a:lstStyle><a:lvl1pPr marL="0" indent="0" algn="{side}"><a:buNone/>'
            f"{self.letters(look, major)}</a:lvl1pPr></a:lstStyle>"
        )

    def seat(
        self,
        ident: int,
        name: str,
        ph: str,
        box: Box,
        look: Look,
        words: str = "",
        insets: tuple[float, ...] = NONE,
        major: bool = False,
    ) -> str:
        """A place for words with its own look."""
        edges = " ".join(
            f'{key}="{round(value * EMU)}"'
            for key, value in zip(("lIns", "tIns", "rIns", "bIns"), insets, strict=True)
        )
        body = f'<a:bodyPr {edges} anchor="{ANCHORS.get(look.anchor, "t")}"><a:normAutofit/></a:bodyPr>'
        more = {"paragraphs": words} if words else {}
        return placeholder(ident, name, ph, emu(box), body, self.style(look, major), **more)

    def insets(self) -> tuple[float, ...]:
        heads = [tuple(item.head["insets"]) for item in self.found.titled if item.head]
        return usual(heads) or NONE

    # Its parts

    def made(self) -> bytes:
        found = self.found
        head = self.head()
        some = [self.fronted("title", "Title Slide", self.cover, "ctrTitle", "subTitle")]
        some += [layout("obj", "Title and Content", self.titled(), content(3, 'idx="1"'))]
        if self.part:
            some += [self.fronted("secHead", "Section Header", self.part, "title", "body")]
        x, y, wide, high = self.area
        gap = 18 * found.wide / 960
        half = (wide - gap) / 2
        some += [
            layout(
                *("twoObj", "Two Content", self.titled()),
                content(3, 'sz="half" idx="1"', (x, y, half, high)),
                content(4, 'sz="half" idx="2"', (x + half + gap, y, half, high)),
            ),
            layout("titleOnly", "Title Only", self.titled()),
            layout("blank", "Blank"),
        ]
        frame = Frame(card=colour("bg2"), number=colour(head))
        size = round(found.wide * EMU), round(found.high * EMU)
        words = self.footer.text if self.footer else ""
        some = [house_deck.footed(one, words) for one in some]
        look = Design(self.theme(), some, self.master, table_style(frame), STYLE, size)
        deck = Deck(blank_deck.deck("", look))
        known = {one["type"]: str(one["id"]) for one in layouts(deck.package, deck.part)}
        listing = Listing(deck.package, deck.part, deck.slides)
        self.paint(deck.package, "ppt/slideMasters/slideMaster1.xml", None)
        for name, cover in (("title", self.cover), ("secHead", self.part)):
            if cover:
                self.paint(deck.package, known[name], cover)
        if self.number and self.number.first == 0:
            listing.root.set("firstSlideNum", "0")
        listing.put(listing.fresh(known["obj"], beside=self.foot()), 1)
        listing.save()
        return deck.package.save()

    def head(self) -> str:
        """Which of the theme's colours the header of a table stands on."""
        own = self.found.header()
        for name in ("tx2", "accent1", "accent2", "accent3"):
            if own == self.tones[name]:
                return name
        return "tx2" if contrast(self.tones["tx2"], self.tones["bg1"]) >= 4.5 else "accent1"

    def theme(self) -> str:
        dark = light(self.tones["bg1"]) < light(self.tones["tx1"])
        slots = {"bg1": "dk1", "tx1": "lt1", "bg2": "dk2", "tx2": "lt2"} if dark else ROLES
        names = {name: slots.get(name, name) for name in self.tones}
        colours = {names[name]: tone[1:] for name, tone in self.tones.items()}
        link = next(
            (
                self.tones[one]
                for one in ("accent1", "tx2", "accent2")
                if contrast(self.tones[one], self.tones["bg1"]) >= 4.5
            ),
            self.tones["tx1"],
        )
        order = ("dk1", "lt1", "dk2", "lt2", *(f"accent{n}" for n in range(1, 7)))
        said = {name: colours[name] for name in order} | {"hlink": link[1:], "folHlink": link[1:]}
        made = theme("Aether", said, escape(self.title.font), escape(self.words.font))
        master = list(self.found.pages[0].layer.chain())[-1]
        target = next(
            (one for way, one, out in master.rels.values() if way == THEME and not out), ""
        )
        package = self.found.deck.package
        own = package.xml(target).find(f".//{a('fmtScheme')}") if package.has(target) else None
        if own is None or any(
            key.startswith(f"{{{R}}}") for one in own.iter() for key in one.attrib
        ):
            return made
        # Shapes name the styles of the theme by their number.
        before, _, rest = made.partition("<a:fmtScheme")
        after = rest.partition("</a:fmtScheme>")[2]
        return before + ET.tostring(own, encoding="unicode") + after

    def master(self, count: int) -> str:
        listed = "".join(
            f'<p:sldLayoutId id="{2147483649 + n}" r:id="rId{n + 1}"/>' for n in range(count)
        )
        steps = "".join(self.level(n) for n in range(1, 10))
        dark = light(self.tones["bg1"]) < light(self.tones["tx1"])
        words = prompt("Click to edit Master text styles")
        return (
            f"<p:sldMaster {NS}><p:cSld>{ground('bg1')}<p:spTree>{group()}"
            + self.seat(
                *(2, "Title Placeholder", 'type="title"', self.found.place(), self.title),
                *(prompt("Click to edit Master title style"), self.insets(), True),
            )
            + placeholder(
                *(3, "Text Placeholder", 'type="body" idx="1"', emu(self.area)),
                '<a:bodyPr vert="horz" lIns="0" tIns="0" rIns="0" bIns="0" rtlCol="0">'
                "<a:normAutofit/></a:bodyPr>",
                paragraphs=words,
            )
            + self.footers()
            + f"</p:spTree></p:cSld>{mapping(dark)}<p:sldLayoutIdLst>{listed}</p:sldLayoutIdLst>"
            f"<p:txStyles><p:titleStyle>{self.heading()}</p:titleStyle>"
            f"<p:bodyStyle>{steps}</p:bodyStyle><p:otherStyle>{blank_deck.boxes()}</p:otherStyle>"
            "</p:txStyles></p:sldMaster>"
        )

    def heading(self) -> str:
        return (
            f'<a:lvl1pPr algn="{SIDES.get(self.title.align, "l")}" defTabSz="914400" rtl="0" '
            'eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:lnSpc><a:spcPct val="95000"/></a:lnSpc>'
            '<a:spcBef><a:spcPct val="0"/></a:spcBef><a:buNone/>'
            f'<a:defRPr sz="{round(self.title.size * 100)}" b="{int(self.title.bold)}" kern="1200">'
            f'{self.said(self.title.tone)}<a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/>'
            '<a:cs typeface="+mj-cs"/></a:defRPr></a:lvl1pPr>'
        )

    def level(self, n: int) -> str:
        """A point in one of the nine levels."""
        size = max(self.words.size - 2 * (n - 1), min(self.words.size, 11))
        hang = round(size * 1.1) * EMU
        return (
            f'<a:lvl{n}pPr marL="{hang * n}" indent="-{hang}" algn="l" defTabSz="914400" rtl="0" '
            'eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:lnSpc><a:spcPct val="100000"/></a:lnSpc>'
            f'<a:spcBef><a:spcPts val="{round(size * (50 if n == 1 else 25))}"/></a:spcBef>'
            '<a:buFont typeface="Arial" panose="020B0604020202020204"/><a:buChar char="&#8226;"/>'
            f'<a:defRPr sz="{round(size * 100)}" kern="1200">{colour("tx1")}'
            '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/>'
            f"</a:defRPr></a:lvl{n}pPr>"
        )

    def titled(self) -> str:
        return placeholder(2, "Title", 'type="title"', paragraphs=ASKED)

    def fronted(self, kind: str, name: str, cover: Cover | None, title: str, under: str) -> str:
        """A layout with a title and a line under it: on a ground of its own, or on what all the
        slides have."""
        words = prompt("Click to add subtitle" if kind == "title" else "Click to add text")
        x, y, wide, high = self.area
        room, look = (x, y, wide, 0.4 * high), self.words
        heading = placeholder(2, "Title", f'type="{title}"', paragraphs=ASKED)
        if cover:
            room, look = cover.room, cover.under
            place, large = cover.place, cover.title
            heading = self.seat(2, "Title", f'type="{title}"', place, large, ASKED, major=True)
        return layout(
            *(kind, name, heading),
            self.seat(3, "Subtitle", f'type="{under}" idx="1"', room, look, words),
            alone=cover is not None,
        )

    # The foot of the slides

    def footers(self) -> str:
        """The date, the footer and the number, where the slides have those. What they haven't is
        where PowerPoint puts it."""
        wide, high = self.found.wide, self.found.high
        quiet = Look(self.words.font, 10, mixed(self.tones["bg1"], self.tones["tx1"], 0.6))
        low, tall = 0.927 * high, 0.053 * high
        places: dict[str, tuple[Box, Look, tuple[float, ...]]] = {
            "dt": ((0.69 * wide, low, 0.2 * wide, tall), replace(quiet, align="right"), NONE),
            "ftr": ((self.area[0], low, 0.5 * wide, tall), quiet, NONE),
            "sldNum": ((0.9 * wide, low, 0.06 * wide, tall), replace(quiet, align="right"), NONE),
        }
        for name, item in (("ftr", self.footer), ("sldNum", self.number and self.number.item)):
            if item and item.look and item.head:
                x, y, w, h = (item.head[key] for key in ("x", "y", "w", "h"))
                places[name] = (x, y, w, h), item.look, tuple(item.head["insets"])
        return "".join(
            self.seat(4 + at, name, f'{ph} idx="{2 + at}"', box, look, words, insets)
            for at, ((name, ph, words), (box, look, insets)) in enumerate(
                zip(FOOT, places.values(), strict=True)
            )
        )

    def foot(self) -> ET.Element:
        """What new slides have at their foot, as a slide has it."""
        parts = ""
        if self.footer:
            words = (
                f'<a:r><a:rPr lang="en-US" dirty="0"/><a:t>{escape(self.footer.text)}</a:t></a:r>'
            )
            parts += footed("ftr", words)
        if self.number:
            before, after = (
                f'<a:r><a:rPr lang="en-US" dirty="0"/><a:t>{escape(one)}</a:t></a:r>' if one else ""
                for one in (self.number.before, self.number.after)
            )
            count = (
                '<a:fld id="{8D1F0B72-5C3E-4A19-8E47-92A6C4D3B502}" type="slidenum">'
                '<a:rPr lang="en-US" dirty="0"/><a:t>2</a:t></a:fld>'
            )
            parts += footed("sldNum", before + count + after)
        return ET.fromstring(f"<p:sld {NS}>{parts}</p:sld>")

    # What's drawn behind the words

    def paint(self, package: Package, part: str, cover: Cover | None) -> None:
        """Puts what stands on the slides behind the places of a layout or of the master."""
        found = self.found
        layer = cover.layer if cover else found.pages[0].layer
        brush = Brush(found.deck.package, package, part)
        shapes = [one for back in art(layer) for one in brush.nodes(*back)]
        if cover:
            behind, bared = cover.behind, cover.bared
        else:
            seats = [one for one in (self.footer, self.number and self.number.item) if one]
            behind = [item for item in found.standing if all(item is not one for one in seats)]
            bared = [
                item for item in found.titled[:1] if any(one.get("fill") for one in item.shapes)
            ]
        for item in behind:
            shapes += brush.nodes(item.thing.layer, [item.thing.node])
        for item in bared:
            shapes += brush.nodes(item.thing.layer, [item.thing.node], empty=True)
        plain = found.pages[0].back == found.paper  # The master has that already.
        back = cover.ground if cover else None if plain else ground_of(layer)
        backs = brush.nodes(layer, [back]) if back is not None else []
        raw = package.read(part)
        root = ET.fromstring(raw)
        slide = root.find(p("cSld"))
        tree = slide.find(p("spTree")) if slide is not None else None
        if slide is None or tree is None:
            return
        last = max((int(one.get("id") or 0) for one in tree.iter(p("cNvPr"))), default=1)
        for step, shape in enumerate(shapes):
            for one in shape.iter(p("cNvPr")):
                last += 1
                one.set("id", str(last))
            tree.insert(2 + step, shape)
        if backs:
            for old in slide.findall(p("bg")):
                slide.remove(old)
            slide.insert(0, backs[0])
        package.put(part, serialize(raw, root))


# What accent 1 is in PowerPoint's own themes, from 2007 on.
STOCK = ("4F81BD", "5B9BD5", "4472C4", "156082")
ROLES = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}


def few(page: Page, found: Drawn) -> bool:
    """Whether a slide has a title and little else."""
    said = [item for item in page.items if item.text and not found.stood(item)]
    more = any(shape["type"] in PICTURED[1:] for item in page.items for shape in item.shapes)
    return 0 < len(said) <= 4 and not more


def emu(box: Box) -> tuple[int, int, int, int]:
    x, y, w, h = (round(one * EMU) for one in box)
    return x, y, w, h


def mapping(dark: bool) -> str:
    plain = blank_deck.mapping()
    if not dark:
        return plain
    return plain.replace(
        'bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2"', 'bg1="dk1" tx1="lt1" bg2="dk2" tx2="lt2"'
    )


def layout(kind: str, name: str, *shapes: str, alone: bool = False) -> str:
    """`alone`: without what the master draws."""
    made = blank_deck.layout(kind, name, *shapes)
    return made.replace(' preserve="1"', ' preserve="1" showMasterSp="0"', 1) if alone else made


def content(ident: int, ph: str, box: Box | None = None) -> str:
    return placeholder(
        ident, "Content Placeholder", ph, emu(box) if box else None, paragraphs=WORDS
    )


def footed(kind: str, words: str) -> str:
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="{kind}"/><p:cNvSpPr/><p:nvPr><p:ph type="{kind}"/>'
        "</p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>"
        f"<a:p>{words}</a:p></p:txBody></p:sp>"
    )


def art(layer: Layer) -> list[tuple[Layer, list[ET.Element]]]:
    """What a slide's master and its layout draw behind it, the farthest first."""
    found: list[tuple[Layer, list[ET.Element]]] = []
    below = layer
    for one in list(layer.chain())[1:]:
        if below.root.get("showMasterSp") == "0":
            break
        tree = one.root.find(f"{p('cSld')}/{p('spTree')}")
        shapes = [
            node
            for node in (tree if tree is not None else ())
            if local(node) not in ("nvGrpSpPr", "grpSpPr", "extLst") and holder(node) is None
        ]
        found.insert(0, (one, shapes))
        below = one
    return found


class Brush:
    """Takes what's drawn in one deck into a part of another, with its pictures, and in colours of
    its own instead of its theme's."""

    def __init__(self, source: Package, package: Package, part: str) -> None:
        self.source, self.package, self.part = source, package, part
        self.taken: dict[str, str] = {}

    def nodes(
        self, layer: Layer, nodes: Iterable[ET.Element], empty: bool = False
    ) -> list[ET.Element]:
        """`empty`: without its words."""
        some: list[ET.Element] = []
        for node in nodes:
            shown = chosen(node) if two_ways(node) else [node]
            some += list(shown) if shown is not None else []
        return [made for node in some if (made := self.node(layer, node, empty)) is not None]

    def node(self, layer: Layer, node: ET.Element, empty: bool) -> ET.Element | None:
        if holder(node) is not None and node.find(f"{p('spPr')}/{a('xfrm')}") is None:
            return None  # It's where its layout has it.
        node = copy.deepcopy(node)
        for parent in list(node.iter()):
            for one in list(parent):
                if local(one) in GONE or (local(one) == "ph" and one.tag == p("ph")):
                    parent.remove(one)
                elif empty and one.tag == a("p"):
                    parent.remove(one)
        for body in node.iter(p("txBody")) if empty else ():
            ET.SubElement(ET.SubElement(body, a("p")), a("endParaRPr"), {"lang": "en-US"})
        for one in node.iter():
            for key, value in list(one.attrib.items()):
                if key.startswith(f"{{{R}}}") and value:
                    kind, target, outside = layer.rels.get(value, ("", "", True))
                    if kind != IMAGE or outside or not self.source.has(target):
                        return None  # A chart, a film: they'd say something.
                    if target not in self.taken:
                        name, data = target.rpartition("/")[2], self.source.read(target)
                        self.taken[target] = put(self.package, "ppt", name, data)
                    named = known_as(self.package, self.part, IMAGE, self.taken[target])
                    one.set(key, named)
            if one.tag == a("schemeClr") and one.get("val") != "phClr":
                tone = layer.theme.named(one.get("val") or "")
                one.tag = a("srgbClr")
                one.set("val", tone or "000000")
        return node


# What isn't about how something looks, or leads elsewhere.
GONE = ("hlinkClick", "hlinkHover", "hlinkMouseOver", "custDataLst", "extLst")

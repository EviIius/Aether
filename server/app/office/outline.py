"""The slides of a presentation, read from an answer: its `#` title with a line under it, a `##`
heading for each slide with its points or a table, `Notes:` for what's said to it, and another `#`
where a new part begins. Models keep to that mostly, so other ways to say the same are read, too."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from .markdown import (
    Block,
    Callout,
    Code,
    Heading,
    ListBlock,
    Paragraph,
    Run,
    Table,
    parse,
    plain,
)

Kind = Literal["title", "part", "points", "sides", "cards", "steps", "table", "figure"]
Sign = Literal["bullet", "number", "open", "done", ""]

# What's said to a slide comes on a line of its own, often right after its last point.
SAID = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+)?[*_]{0,2}(?:speaker[ \t]+|presenter[ \t]+)?notes?[*_]{0,2}[ \t]*:"
    r"[*_]{0,2}[ \t]*",
    re.I | re.M,
)
NUMBERED = re.compile(r"^\s*slide\s+\d+\s*(?:[:.)–—-]\s*|$)", re.I)
# "Title: …" and "Subtitle: …" as some write them.
LABEL = re.compile(r"^\s*(?:sub)?title\s*:\s*", re.I)
FENCED = re.compile(r"(^[ \t]*```.*?(?:^[ \t]*```[ \t]*$|\Z))", re.M | re.S)
# "Let me know if you'd like it shorter."
OFFER = re.compile(
    r"\s*(?:let me know|feel free|would you like|do you want|want me to|i hope|just (?:say|tell)"
    r"|if you(?:'|’)?d? (?:like|want)|i can (?:also|make|add))\b",
    re.I,
)
MARK = "\u241e"  # Stands for "Notes:" while the answer is read.
SUBTITLE = 160  # Letters of a line under the title. What's longer is no subtitle.
SHORT = 3  # As many points still have room over a table.
# "Shed: a fixed structure on site": a name, and what's said of it.
NAMED = re.compile(r"^(.{2,36}?)(?:\s*:|\s+[–—-])\s+(?=\S)")
LISTED = re.compile(r"\s*(?:sources|references|further reading)\b", re.I)  # Never on cards.
CARDS = (3, 4, 6)  # As many of those are on cards.
STEPS = (3, 4, 5)  # Numbered, as many are steps.
LONGEST = 150  # Letters that still fit one.


@dataclass
class Point:
    """A paragraph: a point in a list, or plain words."""

    runs: list[Run]
    level: int = 0
    sign: Sign = "bullet"
    number: int = 1
    mono: bool = False


@dataclass
class Side:
    title: list[Run]
    points: list[Point] = field(default_factory=list)


@dataclass
class Page:
    kind: Kind
    title: list[Run]
    points: list[Point] = field(default_factory=list)  # Of a title or a part: what's under it.
    sides: list[Side] = field(default_factory=list)  # Or cards.
    table: Table | None = None
    figure: str = ""  # What a drawn flow says (office/flows.py).
    notes: str = ""
    under: bool = False  # Its points come under its table or figure, not over it.


def written(content: str) -> bool:
    """Whether an answer has slides, and isn't a question back or a sentence about them."""
    return any(isinstance(block, Heading) for block in parse(content))


def pages(content: str, title: str) -> list[Page]:
    """The slides that an answer has. `title` is for one that has none itself."""
    # Not in a drawn flow, which has notes of its own.
    parts = [
        part if at % 2 else SAID.sub(f"\n{MARK}", part)
        for at, part in enumerate(FENCED.split(content))
    ]
    blocks: list[Block] = alone(
        [
            block
            for block in parse("".join(parts))
            if isinstance(block, Heading | Paragraph | ListBlock | Table | Code | Callout)
        ]
    )
    headings = [block.level for block in blocks if isinstance(block, Heading)]
    # Each slide has a heading of this level, those over it begin the deck and its parts.
    rest = headings[1:]
    level = next((n for n in range(2, 7) if n in rest), headings[0] if headings else 2)
    if rest.count(1) > rest.count(level):
        level = 1
    made: list[Page] = []
    for at, (heading, inside) in enumerate(cut(blocks, level)):
        if at == 0:
            first, more = opening(heading, inside, title)
            made.append(first)
            if more:
                made += slides(first.title, more)
        elif heading and heading.level < level:
            words, notes = notes_of(inside)
            made.append(Page("part", named(heading.runs), points_of(words)[:2], notes=notes))
        elif heading:
            words, notes = notes_of(inside)
            if not words and not notes and at == 1 and not made[0].points:
                made[0].points = [Point(named(heading.runs), sign="")]
                continue
            if not words:  # "Questions?"
                made.append(Page("part", named(heading.runs), notes=notes))
                continue
            some = slides(named(heading.runs), words)
            some[0].notes = notes
            made += some
    return made


def alone(blocks: list[Block]) -> list[Block]:
    """The slides without what a model says before and after them, though it was told not to."""
    first = next((at for at, block in enumerate(blocks) if isinstance(block, Heading)), 0)
    heading = blocks[first] if blocks else None
    if isinstance(heading, Heading) and heading.level == 1:
        if all(isinstance(block, Paragraph) for block in blocks[:first]):
            blocks = blocks[first:]
    if len(blocks) > 2 and isinstance(last := blocks[-1], Paragraph):
        if OFFER.match(plain(last.runs)):
            blocks = blocks[:-1]
    return blocks


def cut(blocks: Sequence[Block], level: int) -> Iterator[tuple[Heading | None, list[Block]]]:
    """An answer in its parts: a heading that begins a slide or more, and what's under it."""
    heading: Heading | None = None
    inside: list[Block] = []
    for at, block in enumerate(blocks):
        if isinstance(block, Heading) and block.level <= level:
            if at:
                yield heading, inside
            heading, inside = block, []
        else:
            inside.append(block)
    yield heading, inside


def opening(heading: Heading | None, inside: list[Block], title: str) -> tuple[Page, list[Block]]:
    """The first slide, with a line under its title, and what's said beyond that: it's on a slide
    of its own."""
    words, notes = notes_of(inside)
    under: list[Point] = []
    if words and isinstance(words[0], Paragraph) and len(plain(words[0].runs)) <= SUBTITLE:
        under, words = [Point(unlabelled(words[0].runs), sign="")], words[1:]
    said = named(heading.runs) if heading else [Run(title)]
    return Page("title", said, under, notes=notes), words


def named(runs: list[Run]) -> list[Run]:
    """A heading without what only counts the slides: "Slide 3: Water early"."""
    runs = unlabelled(runs)
    if not runs or not (match := NUMBERED.match(runs[0].text)):
        return runs
    left = [replace(runs[0], text=runs[0].text[match.end() :]), *runs[1:]]
    return unlabelled([run for run in left if run.text] or runs)


def unlabelled(runs: list[Run]) -> list[Run]:
    if runs and (match := LABEL.match(runs[0].text)) and match.end() < len(plain(runs)):
        left = [replace(runs[0], text=runs[0].text[match.end() :]), *runs[1:]]
        return [run for run in left if run.text]
    return runs


def notes_of(blocks: list[Block]) -> tuple[list[Block], str]:
    """What's on a slide, and what's said to it."""
    words: list[Block] = []
    said: list[str] = []
    for block in blocks:
        text = plain(block.runs) if isinstance(block, Paragraph) else ""
        if text.startswith(MARK):
            said.append(text[len(MARK) :].strip())
        else:
            words.append(block)
    return words, "\n".join(one for one in said if one)


def slides(title: list[Run], blocks: list[Block]) -> list[Page]:
    """What's under one heading: a slide, or a few if there are tables or figures among it."""
    heads = [block for block in blocks if isinstance(block, Heading)]
    whole = [block for block in blocks if isinstance(block, Table) or drawn(block)]
    if len(heads) == 2 and not whole and isinstance(blocks[0], Heading):
        sides = [
            Side(heading.runs, points_of(inside))
            for heading, inside in cut(blocks, 6)
            if heading is not None
        ]
        if all(side.points for side in sides):
            return [Page("sides", title, sides=sides)]
    if not whole:
        points = points_of(blocks)
        some = [] if LISTED.match(plain(title)) else cards(points)
        if len(some) in STEPS and all(point.sign == "number" for point in points):
            return [Page("steps", title, points, some)]
        if len(some) in CARDS:
            for side, point in zip(some, points, strict=True):
                if point.sign == "number":
                    side.title = [Run(f"{point.number}. "), *side.title]
            return [Page("cards", title, points, some)]
        return [Page("points", title, points)]
    made: list[Page] = []
    before: list[Block] = []
    for block in blocks:
        if block not in whole:
            before.append(block)
            continue
        points = points_of(before)
        if len(points) > SHORT:
            made.append(Page("points", title, points))
            points = []
        if isinstance(block, Table):
            made.append(Page("table", title, points, table=block))
        elif isinstance(block, Code):
            made.append(Page("figure", title, points, figure=block.text))
        before = []
    after = points_of(before)
    if after and len(after) <= SHORT and not made[-1].points:
        made[-1].points, made[-1].under = after, True
    elif after:
        made.append(Page("points", title, after))
    return made


def drawn(block: Block) -> bool:
    return isinstance(block, Code) and block.language.casefold() == "flow"


def cards(points: list[Point]) -> list[Side]:
    """Points that each name something and say a little about it, if all of them do."""
    found = []
    for point in points:
        whole = plain(point.runs)
        match = NAMED.match(whole)
        if point.level or not point.sign or not match or len(whole) > LONGEST:
            return []
        if len(match[1].split()) > 5 or whole.count(match[1]) > 1:
            return []
        rest = after(point.runs, match.end())
        found.append(Side([Run(match[1].strip())], [Point(capital(rest), sign="")]))
    return found


def after(runs: list[Run], count: int) -> list[Run]:
    """What comes after so many letters."""
    left = []
    for run in runs:
        if count < len(run.text):
            left.append(replace(run, text=run.text[count:]))
        count = max(0, count - len(run.text))
    return left


def capital(runs: list[Run]) -> list[Run]:
    first = runs[0]
    return [replace(first, text=first.text[:1].upper() + first.text[1:]), *runs[1:]]


def points_of(blocks: list[Block]) -> list[Point]:
    found: list[Point] = []
    for block in blocks:
        if isinstance(block, ListBlock):
            for item in block.items:
                sign: Sign = "number" if item.ordered else "bullet"
                if item.checked is not None:
                    sign = "done" if item.checked else "open"
                found.append(Point(item.runs, item.level, sign, item.number))
        elif isinstance(block, Paragraph):
            runs = [replace(run, italic=True) for run in block.runs] if block.quote else block.runs
            found.append(Point(runs, sign=""))
        elif isinstance(block, Heading):
            found.append(Point([replace(run, bold=True) for run in block.runs], sign=""))
        elif isinstance(block, Code):
            lines = block.text.rstrip("\n").split("\n")
            found += [Point([Run(line or " ")], sign="", mono=True) for line in lines]
        elif isinstance(block, Callout):
            if block.title:
                found.append(Point([Run(block.title, bold=True)], sign=""))
            found += points_of(block.blocks)
    return [point for point in found if plain(point.runs).strip()]

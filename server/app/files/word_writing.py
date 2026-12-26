"""Words written back into the paragraphs of a Word document. What's written keeps the look it had
in the file, letter by letter: a run that was there, moved or not, says which letter of the opened
document it looks like, and one that doesn't say is compared with what was there. Bold, italic,
underline and strikethrough are written only where they differ from the paragraph's style; the
size, font and colour as they've been set. What stands between the letters (bookmarks, comments,
what floats) stays with those it was beside, what's kept among them goes where the page has it,
and links, controls and tags go around the words they were around."""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from itertools import groupby
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import R
from .ooxml import fit
from .word_dress import PPR_ORDER, properties, put
from .word_looks import HEX, HIGHLIGHT, Said, Styles, Under, letters, q, val
from .word_pictures import Pictures, change
from .word_pieces import KEPT, Letter, Pieces, link_key, shell
from .word_usual import made
from .words import origins

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAX_RUNS = 2000
Trace = tuple[str, int]  # A letter of the opened document: its paragraph, and its place in there.
# Words, how they look, what's around them, and whether they were in a link.
Look = tuple[str, ET.Element | None, tuple[ET.Element, ...], bool]

# The order Word requires inside w:rPr (CT_RPr); new elements go in their place.
RPR_ORDER = [
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike",
    "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden",
    "color", "spacing", "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
    "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout",
    "specVanish", "oMath",
]  # fmt: skip
FLAGS = {"b": ("b", "bCs"), "i": ("i", "iCs"), "s": ("strike",), "u": ("u",)}
# What else can be set of letters, and what says it.
INKS = {
    "size": ("sz", "szCs"), "color": ("color",), "hl": ("highlight", "shd"), "font": ("rFonts",),
}  # fmt: skip
MARKERS = {colour: name for name, colour in HIGHLIGHT.items()}
CHANGES = {q(tag) for tag in ("ins", "del", "moveFrom", "moveTo")}
HIDDEN = {q(tag) for tag in ("vanish", "specVanish", "webHidden")}
# What letters say for themselves only.
LINES = {
    q(tag) for tag in ("u", "strike", "dstrike", "vertAlign", "position", "highlight", "shd")
}  # fmt: skip
SIGNS = {
    "\t": ("tab", ""), "\n": ("br", ""), "\f": ("br", "page"), "\v": ("br", "column"),
    "\u2011": ("noBreakHyphen", ""), "\u00ad": ("softHyphen", ""),
}  # fmt: skip


class Source:
    """A paragraph as it was opened."""

    def __init__(self, node: ET.Element) -> None:
        held = Pieces(node)
        self.letters, self.marks, self.text = held.letters, held.marks, held.text
        # What's kept in it, by the place it has among the letters.
        self.kept = [at for at, letter in enumerate(self.letters) if letter.kept]


@dataclass
class Nest:
    """What's written into: a paragraph, and the links, controls and tags in it that are open.
    `known` are those that have been written already, here or in another paragraph."""

    node: ET.Element
    known: set[ET.Element]
    open: list[tuple[object, ET.Element, ET.Element]] = field(default_factory=list)
    # What was made of each of those that were there, and what's written in it.
    made: dict[ET.Element, list[ET.Element]] = field(default_factory=dict)
    said: dict[ET.Element, str] = field(default_factory=dict)

    def write(self, nodes: Iterable[ET.Element], text: str = "") -> None:
        (self.open[-1][1] if self.open else self.node).extend(nodes)
        for _, _, one in self.open:
            self.said[one] += text

    def enter(self, around: tuple[ET.Element, ...], link: ET.Element | None, key: str) -> None:
        """Opens what words are to be in, as far as it isn't open already. A `link` they have by
        its `key` is one of those around them, or goes inside them all."""
        wanted: list[tuple[object, ET.Element]] = []
        for one in around:
            if one.tag != q("hyperlink"):
                wanted.append((one, one))
            elif link is not None and link_key(one) == key:
                wanted.append((key, one))
                link = None
        if link is not None:
            wanted.append((key, link))
        same = 0
        while same < min(len(self.open), len(wanted)) and self.open[same][0] == wanted[same][0]:
            same += 1
        del self.open[same:]
        for name, one in wanted[same:]:
            outside, inside = shell(one, one in self.known)
            self.known.add(one)
            self.write([outside])
            self.open.append((name, inside, one))
            self.made.setdefault(one, []).append(outside)
            self.said.setdefault(one, "")

    def close(self) -> None:
        """A control that something was typed into doesn't ask for it any more."""
        for one, all_ in self.made.items():
            content = one.find(q("sdtContent"))
            if content is None or self.said[one] == Pieces(content).text:
                continue
            for said in [said for each in all_ for said in each.findall(q("sdtPr"))]:
                for asks in said.findall(q("showingPlcHdr")):
                    said.remove(asks)


@dataclass
class Writing:
    """Words that are to stand in a paragraph: how those look that come from nowhere, and which
    paragraph it was, if it isn't a new one, or which it's like. What floated beside those it
    `holds` hangs from it now."""

    node: ET.Element
    runs: list[dict[str, Any]]
    base: ET.Element | None = None
    own: str = ""
    like: str = ""
    holds: Iterable[str] = ()

    def __post_init__(self) -> None:
        self.runs = self.runs[:MAX_RUNS]


class Writer:
    """Writes into the paragraphs of one document. `sources` are those it had when it was opened,
    as far as the edits say anything of them, and `gone` the ones that are to be no more."""

    def __init__(self, body: ET.Element, styles: Styles, rels: dict[str, Any],
                 around: Callable[[ET.Element], Under],
                 link: Callable[[str], tuple[str, str]], pictures: Pictures) -> None:  # fmt: skip
        self.body, self.styles, self.rels, self.around = body, styles, rels, around
        self.pictures = pictures
        self.link = link  # What an address is called in the file, and the style of its letters.
        self.sources: dict[str, Source] = {}
        self.gone: set[str] = set()
        self.taken: set[int] = set()  # What's kept is written once,
        self.enclosed: set[ET.Element] = set()  # and what's around words has one name.

    def style_of(self, node: ET.Element) -> str:
        return self.styles.known(val(node.find(f"{q('pPr')}/{q('pStyle')}")))

    def compose(self, waiting: list[Writing]) -> None:
        """Writes words into paragraphs in place of those they had, and keeps the paragraphs' own
        properties, the look of every word that was there, and what stands between them."""
        traces = [self.traced(one) for one in waiting]
        marks = self.placed(waiting, traces)
        for one, trace, held in zip(waiting, traces, marks, strict=True):
            self.fill(one, trace, held)

    def traced(self, one: Writing) -> list[Trace | None]:
        """For each letter of new words the one that was there whose place it takes, of the
        paragraph its run is from. A run that doesn't say goes with those beside it."""
        names = [(name_of(run) or ("", 0))[0] for run in one.runs]
        froms: list[str] = []
        for name in names:
            before = froms[-1] if froms else one.own or next(filter(None, names), "")
            froms.append(name if name in self.sources else before)
        found: list[Trace | None] = []
        for source, group in groupby(zip(froms, one.runs, strict=True), key=lambda two: two[0]):
            fresh = "".join(said_in(run) for _, run in group)
            was = origins(self.sources[source].text, fresh) if source in self.sources else []
            found += [(source, at) for at in was] if was else [None] * len(fresh)
        at = 0
        for run in one.runs:
            if kept := str(run.get("kept") or ""):
                found[at] = None if kept.startswith("+") else self.named(kept)
            at += len(said_in(run))
        return found

    def named(self, name: str) -> Trace:
        """Which letter of the opened document something is that's kept: "p5#2" is the third."""
        ident, _, index = name.rpartition("#")
        source = self.sources.get(ident)
        if source is None or not index.isdigit() or int(index) >= len(source.kept):
            raise AppError("file_changed", "The document changed since it was opened.", 409)
        return ident, source.kept[int(index)]

    def placed(
        self, waiting: list[Writing], traces: list[list[Trace | None]]
    ) -> list[dict[int, list[ET.Element]]]:
        """What stands between the letters of paragraphs, by the place in the new words it belongs
        to. A comment stays with its words where those go on in another paragraph, and so does
        what hangs from one that isn't there any more."""
        found: list[dict[int, list[ET.Element]]] = [{} for _ in waiting]
        order = {node: at for at, node in enumerate(self.body.iter(q("p")))}
        turns = sorted(range(len(waiting)), key=lambda at: order.get(waiting[at].node, 0))
        owners = {one.own: at for at, one in enumerate(waiting) if one.own}
        holders = {ident: at for at, one in enumerate(waiting) for ident in one.holds}
        for ident, source in self.sources.items():
            if not source.marks or not (ident in owners or ident in self.gone):
                continue
            there = [
                (at, n, trace[1])
                for at in turns
                for n, trace in enumerate(traces[at])
                if trace and trace[0] == ident
            ]
            own = owners.get(ident, there[0][0] if there else holders.get(ident))
            if own is None:
                continue
            for kind, old, mark in source.marks:
                place = (own, 0)
                if kind == "hangs":
                    place = (holders.get(ident, own), 0)
                elif kind == "opens":
                    place = (own, len(traces[own]))
                    place = next(((at, n) for at, n, was in there if was >= old), place)
                elif kind == "closes":
                    place = next(((at, n + 1) for at, n, was in there[::-1] if was < old), place)
                found[place[0]].setdefault(place[1], []).append(mark)
        return found

    def fill(
        self, one: Writing, trace: list[Trace | None], marks: dict[int, list[ET.Element]]
    ) -> None:
        node = one.node
        style_look = self.styles.look(self.style_of(node), self.around(node)).letters
        links = {link_key(link): link for link in node.iter(q("hyperlink"))}
        link_props = {
            key: first.find(q("rPr"))
            for key, link in links.items()
            if (first := link.find(q("r"))) is not None
        }
        for child in list(node):
            if child.tag != q("pPr"):
                node.remove(child)
        bare = self.bare(one)  # Before there are words in it.
        if one.runs and not any(said_in(run) for run in one.runs):
            self.finish(one, style_look)
        elif (end := node.find(f"{q('pPr')}/{q('rPr')}")) is not None:
            show(end)  # Word has words go on in the next paragraph where one ends hidden.
        nest = Nest(node, self.enclosed)
        at = 0
        for text, item in parted([(said_in(run), run) for run in one.runs], marks):
            nest.write(marks.pop(at, []))
            key, style = str(item.get("rid") or item.get("anchor") or ""), ""
            if key.startswith("+"):  # One that was made on the page.
                key, style = self.link(key[1:])
                item = {**item, "rid": key}
            link = None
            if key and (item.get("rid") in self.rels or item.get("anchor")):
                link = links.get(key)
                if link is None:
                    link = ET.Element(q("hyperlink"))
                    link.set(q("id", R) if item.get("rid") else q("anchor"), key)
            traces = trace[at : at + len(text)]
            at += len(text)
            if str(item.get("kept") or "").startswith("+"):  # A picture that was put in.
                nest.enter((), link, key)
                nest.write([self.pictures.run(item)], KEPT)
                continue
            if item.get("kept"):
                held = self.letter(traces[0]) if traces and traces[0] else None
                if held and held.kept and id(held.kept) not in self.taken:
                    self.taken.add(id(held.kept))
                    change(held.kept.nodes, item)
                    nest.enter(held.around, link, key)
                    nest.write(held.kept.out(), KEPT)
                continue
            plain = link_props.get(key, one.base) if key else one.base
            if is_plain(item):
                plain = bare
            pieces = self.dressed(text, traces, item, key, plain, bool(style))
            for piece, props, around, linked in pieces:
                run = ET.Element(q("r"))
                if style and not linked:
                    props = self.inside(props, style)
                rpr = self.run_props(props, style_look, item)
                if len(rpr):
                    run.append(rpr)
                add_text(run, piece)
                nest.enter(around, link, key)
                nest.write([run], piece)
        for _, left in sorted(marks.items()):
            node.extend(left)
        nest.close()

    def finish(self, one: Writing, style: Said) -> None:
        """Has a paragraph without any words end as those looked that it had: it's as high as that,
        and what's written in it later looks so."""
        item = one.runs[0]
        letter = self.letter(named) if (named := name_of(item)) else None
        if letter and not letter.link and not letter.kept:
            base = letter.props
        elif is_plain(item) and (item.get("set") or any(item.get(key) for key in FLAGS)):
            base = self.bare(one)
        else:
            return
        props = properties(one.node)
        mark = props.find(q("rPr"))
        fresh = self.run_props(base, style, item)
        # Tracked changes say there whether its end was put in or taken out.
        for kept in [child for child in (mark if mark is not None else ()) if child.tag in CHANGES]:
            fresh.insert(0, kept)
        if mark is not None:
            props.remove(mark)
        if len(fresh):
            put(props, fresh, PPR_ORDER)
        elif not len(props):
            one.node.remove(props)

    def inside(self, props: ET.Element | None, style: str) -> ET.Element:
        """What letters say that a new link is made of: they look as links do, whatever colour
        they had. Of another style of their own they keep the font and the size."""
        rpr = copy.deepcopy(props) if props is not None else ET.Element(q("rPr"))
        if self.styles.letters_in(style, {}).get("color"):
            for found in rpr.findall(q("color")):
                rpr.remove(found)
        if (was := val(rpr.find(q("rStyle")))) and was != style:
            said = self.styles.letters_in(was, {})
            for key in ("size", "font"):
                if said.get(key) and rpr.find(q(INKS[key][0])) is None:
                    for element in inked(key, said[key]):
                        put(rpr, element, RPR_ORDER)
        put(rpr, made("rStyle", val=style), RPR_ORDER)
        return rpr

    def dressed(self, text: str, trace: list[Trace | None], item: dict[str, Any], key: str,
                plain: ET.Element | None, new: bool) -> list[Look]:  # fmt: skip
        """A run's words in pieces with the same properties, and the same around them: those each
        letter had. Where that's not how the page showed the run, it's as the letter that the run
        was drawn like. Letters from another link, or from nowhere, are `plain`; in a `new` one
        they're those that were there before."""
        shown, bare = plain, is_plain(item)
        linked = bool(key) and not new
        named = None if bare else name_of(item)

        def fit(letter: Letter) -> bool:
            return not letter.kept and (new or letter.link == key)

        if named and (letter := self.letter(named)) and fit(letter):
            shown, linked = letter.props, bool(letter.link)
        else:
            named = None
        out: list[Look] = []
        fits: dict[int, bool] = {}
        for at, char in enumerate(text):
            props, within = shown, linked
            was = trace[at] if at < len(trace) else None
            letter = self.letter(was) if was else None
            around = letter.around if letter else ()
            if letter and not bare and fit(letter):
                own = letter.props
                if named and id(own) not in fits:
                    fits[id(own)] = self.alike(own, shown)
                if not named or fits[id(own)]:
                    props, within = own, bool(letter.link)
            if out and out[-1][1:] == (props, around, within):
                out[-1] = (out[-1][0] + char, props, around, within)
            else:
                out.append((char, props, around, within))
        return out

    def bare(self, one: Writing) -> ET.Element | None:
        """What letters say that look as their paragraph: nothing, but in one that had no words,
        which is drawn as its end looks. Beside something that's kept there, it's only that in
        what a paragraph can say for all of them."""
        was = self.sources.get(one.own or one.like)
        if was is None or any(not letter.kept or letter.kept.said for letter in was.letters):
            return None
        props = first_run_props(one.node)
        for found in [
            child for child in (props if props is not None else ()) if child.tag in LINES
        ]:
            if was.letters and props is not None:
                props.remove(found)
        return props

    def letter(self, at: Trace) -> Letter | None:
        held = self.sources.get(at[0])
        return held.letters[at[1]] if held and 0 <= at[1] < len(held.letters) else None

    def alike(self, one: ET.Element | None, other: ET.Element | None) -> bool:
        """Whether letters with these properties look the same, whatever else those say."""
        if one is other:
            return True
        first, second = (
            {**letters(rpr, self.styles.theme), "": val(rpr.find(q("rStyle")))}
            if rpr is not None
            else {"": None}
            for rpr in (one, other)
        )
        return first == second

    def run_props(self, base: ET.Element | None, style: Said, item: dict[str, Any]) -> ET.Element:
        rpr = copy.deepcopy(base) if base is not None else ET.Element(q("rPr"))
        show(rpr)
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
                put(rpr, element, RPR_ORDER)
        asked = item.get("set") or {}
        dye(rpr, asked)
        if rstyle:
            level(rpr, asked, effective, style)
        return rpr


def level(rpr: ET.Element, asked: dict[str, Any], own: Said, around: Said) -> None:
    """Letters whose own style says what they shouldn't have any more: they say what their
    paragraph does."""
    for key in ("size", "font", "color"):
        if key in asked and asked[key] in (None, "") and own.get(key) != around.get(key):
            plain = around.get(key)
            if key == "color" and not plain:
                put(rpr, made("color", val="auto"), RPR_ORDER)
            elif plain:
                for element in inked(key, plain):
                    put(rpr, element, RPR_ORDER)


def dye(rpr: ET.Element, asked: dict[str, Any]) -> None:
    """Has letters say what's been set of them on the page. Where that's nothing (any more),
    they're as their paragraph has them."""
    for key, tags in INKS.items():
        if key not in asked:
            continue
        for found in [child for child in rpr if child.tag in {q(tag) for tag in tags}]:
            rpr.remove(found)
        if asked[key] not in (None, ""):
            for element in inked(key, asked[key]):
                put(rpr, element, RPR_ORDER)


def inked(key: str, value: object) -> list[ET.Element]:
    if key == "size" and isinstance(value, int | float) and 1 <= value <= 400:
        return [made(tag, val=str(round(value * 2))) for tag in INKS[key]]
    if key == "font" and isinstance(value, str) and len(value) <= 80 and value.isprintable():
        return [made("rFonts", ascii=value, hAnsi=value, cs=value)]
    if key in ("color", "hl") and isinstance(value, str) and (found := HEX.match(value)):
        colour = found[1].upper()
        if key == "color":
            return [made("color", val=colour)]
        if name := MARKERS.get(f"#{colour}"):
            return [made("highlight", val=name)]
        return [made("shd", val="clear", color="auto", fill=colour)]
    raise AppError("bad_input", "Letters can't look like that.", 422)


def show(rpr: ET.Element) -> None:
    """What's typed is seen, also beside something hidden."""
    for found in [child for child in rpr if child.tag in HIDDEN]:
        rpr.remove(found)


def said_in(run: dict[str, Any]) -> str:
    return KEPT if run.get("kept") else str(run.get("text") or "")[:20_000]


def is_plain(run: dict[str, Any]) -> bool:
    """Whether a run looks as its paragraph does, and says nothing itself."""
    return run.get("as") == "-"


def name_of(run: dict[str, Any]) -> Trace | None:
    """Which letter of the opened document a run looks like: "p5:17"."""
    ident, _, at = str(run.get("as") or "").rpartition(":")
    return (ident, int(at)) if ident and at.isdigit() else None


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
        for found in [child for child in kept if child.tag in {*CHANGES, q("rPrChange")}]:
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

"""Words written back into the paragraphs of a Word document. What's written keeps the look it had
in the file, letter by letter: a run that was there, moved or not, says which letter of the opened
document it looks like, and one that doesn't say is compared with what was there. Bold, italic,
underline and strikethrough are written only where they differ from the paragraph's style; the
size, font and colour as they've been set. What stands between the letters (bookmarks, comments,
what floats) stays with those it was beside."""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from itertools import groupby
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import R
from .ooxml import fit
from .word_dress import PPR_ORDER, properties, put
from .word_looks import HEX, HIGHLIGHT, Said, Styles, Under, letters, q, val
from .word_things import loose
from .word_usual import made
from .words import Dressed, origins

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAX_RUNS = 2000
Trace = tuple[str, int]  # A letter of the opened document: its paragraph, and its place in there.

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


# What marks a stretch of a paragraph (bookmarks, comments, permissions) keeps marking it.
OPENING = {q("bookmarkStart"), q("commentRangeStart"), q("permStart")}
CLOSING = {q("bookmarkEnd"), q("commentRangeEnd"), q("permEnd")}
MARKS = {*OPENING, *CLOSING, q("proofErr")}
SPECIAL = {
    q("tab"): "\t", q("br"): "\n", q("cr"): "\n", q("noBreakHyphen"): "\u2011",
    q("softHyphen"): "\u00ad",
}  # fmt: skip
BREAKS = {"page": "\f", "column": "\v"}  # Where a new page or column begins.
CHANGES = {q(tag) for tag in ("ins", "del", "moveFrom", "moveTo")}
HIDDEN = {q(tag) for tag in ("vanish", "specVanish", "webHidden")}
SIGNS = {
    "\t": ("tab", ""), "\n": ("br", ""), "\f": ("br", "page"), "\v": ("br", "column"),
    "\u2011": ("noBreakHyphen", ""), "\u00ad": ("softHyphen", ""),
}  # fmt: skip


class Source:
    """A paragraph as it was opened."""

    def __init__(self, node: ET.Element) -> None:
        self.letters = looks(node)
        self.text = "".join(letter[0] for letter in self.letters)
        self.marks = standing(node)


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
                 around: Callable[[ET.Element], Under]) -> None:  # fmt: skip
        self.body, self.styles, self.rels, self.around = body, styles, rels, around
        self.sources: dict[str, Source] = {}
        self.gone: set[str] = set()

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
        return found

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
        link_props: dict[str, ET.Element | None] = {}
        for link in node.findall(q("hyperlink")):
            first = link.find(q("r"))
            link_props[link_key(link)] = first.find(q("rPr")) if first is not None else None
        for child in list(node):
            if child.tag != q("pPr"):
                node.remove(child)
        if one.runs and not any(said_in(run) for run in one.runs):
            self.finish(one, style_look)
        elif (end := node.find(f"{q('pPr')}/{q('rPr')}")) is not None:
            show(end)  # Word has words go on in the next paragraph where one ends hidden.
        group: ET.Element | None = None
        group_key = ""
        at = 0
        for text, item in parted([(said_in(run), run) for run in one.runs], marks):
            for mark in marks.pop(at, []):
                (node if group is None else group).append(mark)
            key = str(item.get("rid") or item.get("anchor") or "")
            plain = link_props.get(key, one.base) if key else one.base
            if is_plain(item):
                plain = self.bare(one)
            for piece, props in self.dressed(text, trace[at : at + len(text)], item, key, plain):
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

    def finish(self, one: Writing, style: Said) -> None:
        """Has a paragraph without any words end as those looked that it had: it's as high as that,
        and what's written in it later looks so."""
        item = one.runs[0]
        letter = self.letter(named) if (named := name_of(item)) else None
        if letter and not letter[2]:
            base = letter[1]
        elif is_plain(item) and item.get("set"):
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

    def dressed(self, text: str, trace: list[Trace | None], item: dict[str, Any], key: str,
                plain: ET.Element | None) -> list[tuple[str, ET.Element | None]]:  # fmt: skip
        """A run's words in pieces with the same properties: those each letter had. Where that's
        not how the page showed the run, it's as the letter that the run was drawn like. Letters
        from another link, or from nowhere, are `plain`."""
        shown = plain
        if is_plain(item):
            return [(text, shown)] if text else []
        named = name_of(item)
        if named and (letter := self.letter(named)) and letter[2] == key:
            shown = letter[1]
        else:
            named = None
        out: list[tuple[str, ET.Element | None]] = []
        fits: dict[int, bool] = {}
        for at, char in enumerate(text):
            props, was = shown, trace[at] if at < len(trace) else None
            letter = self.letter(was) if was else None
            if letter and letter[2] == key:
                own = letter[1]
                if named and id(own) not in fits:
                    fits[id(own)] = self.alike(own, shown)
                if not named or fits[id(own)]:
                    props = own
            if out and out[-1][1] is props:
                out[-1] = (out[-1][0] + char, props)
            else:
                out.append((char, props))
        return out

    def bare(self, one: Writing) -> ET.Element | None:
        """What letters say that look as their paragraph: nothing, but in one that was empty, which
        is drawn as its end looks."""
        was = self.sources.get(one.own or one.like)
        return first_run_props(one.node) if was and not was.letters else None

    def letter(self, at: Trace) -> Dressed | None:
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
        dye(rpr, item.get("set") or {})
        return rpr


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


def standing(paragraph: ET.Element) -> list[tuple[str, int, ET.Element]]:
    """What isn't text in a paragraph: where a bookmark or a comment opens and closes, and what
    hangs from it. Each with how many letters are before it."""
    found: list[tuple[str, int, ET.Element]] = []
    old = 0
    for child in paragraph:
        sign = child.tag == q("r") and loose(child)
        if child.tag in OPENING:
            found.append(("opens", old, child))
        elif child.tag in CLOSING or (sign and child.find(q("commentReference")) is not None):
            found.append(("closes", old, child))
        elif sign:
            found.append(("hangs", 0, child))
        else:
            old += len(said(child))
    return found


def said_in(run: dict[str, Any]) -> str:
    return str(run.get("text") or "")[:20_000]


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

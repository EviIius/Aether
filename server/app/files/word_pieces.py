"""What a Word paragraph is made of: its letters, and what's kept as it is among them because it can
be shown but not typed in, such as a picture, the sign of a note, a field, an equation or a tracked
change. What's kept counts as one letter, here as on the page, and goes where that goes."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from xml.etree import ElementTree as ET

from .drawing import R, local
from .symbols import symbols
from .word_looks import on, q, val
from .word_math import m
from .word_things import floats, loose

KEPT = "\ufffc"  # What stands for it in a paragraph's text.

# What marks a stretch of a paragraph (bookmarks, comments, permissions) keeps marking it.
OPENING = {
    q(tag)
    for tag in ("bookmarkStart", "commentRangeStart", "permStart", "moveFromRangeStart",
                "moveToRangeStart")
}  # fmt: skip
CLOSING = {
    q(tag)
    for tag in ("bookmarkEnd", "commentRangeEnd", "permEnd", "moveFromRangeEnd", "moveToRangeEnd")
}
MARKS = {*OPENING, *CLOSING, q("proofErr")}
SPECIAL = {
    q("tab"): "\t", q("br"): "\n", q("cr"): "\n", q("noBreakHyphen"): "\u2011",
    q("softHyphen"): "\u00ad",
}  # fmt: skip
BREAKS = {"page": "\f", "column": "\v"}  # Where a new page or column begins.
SAYS_NOTHING = {q("rPr"), q("lastRenderedPageBreak")}
WORDS = {q("t"), *SPECIAL, *SAYS_NOTHING}
DRAWN = {"drawing", "pict", "object", "AlternateContent"}
SIGNS = ("sym", "footnoteReference", "endnoteReference", "ptab", "pgNum")
SAID = {m("oMath"), q("t"), q("delText"), *map(q, SIGNS)}
# Around words without being any, and what these say of themselves.
AROUND = {q(tag) for tag in ("smartTag", "customXml", "dir", "bdo")}
SELVES = {q(tag) for tag in ("sdtPr", "sdtEndPr", "smartTagPr", "customXmlPr")}
# Controls that words can't be typed into: those are chosen, ticked, or made by Word.
CHOSEN = {
    "picture", "dropDownList", "docPartObj", "docPartList", "equation", "group", "citation",
    "bibliography", "checkbox", "repeatingSection", "repeatingSectionItem", "entityPicker",
}  # fmt: skip


@dataclass
class Kept:
    """Something that's kept: which nodes of the paragraph it is, or which part of a run."""

    nodes: list[ET.Element]
    props: ET.Element | None = None
    part: bool = False

    @property
    def said(self) -> bool:
        """Whether there are words in it that are seen: not in a picture, or something hidden."""
        return any(map(worded, self.nodes))

    def out(self) -> list[ET.Element]:
        if not self.part:
            return self.nodes
        run = ET.Element(q("r"))
        if self.props is not None:
            run.append(copy.deepcopy(self.props))
        run.extend(self.nodes)
        return [run]


@dataclass(slots=True)
class Letter:
    """A character with the properties of the run it's in, the link it belongs to, and all that's
    around it, that link too."""

    char: str
    props: ET.Element | None
    link: str
    around: tuple[ET.Element, ...]
    kept: Kept | None = None


class Pieces:
    """A paragraph, piece by piece. `whole` says whether it can be put together again from them:
    not when a field in it begins or ends in another paragraph."""

    def __init__(self, paragraph: ET.Element) -> None:
        self.letters: list[Letter] = []
        # Where a bookmark or a comment opens and closes, and what hangs from the paragraph, each
        # with how many letters are before it.
        self.marks: list[tuple[str, int, ET.Element]] = []
        self.kept: list[Kept] = []
        self.whole = True
        self.walk(paragraph, "", ())

    @property
    def text(self) -> str:
        return "".join(letter.char for letter in self.letters)

    def walk(self, inside: ET.Element, link: str, around: tuple[ET.Element, ...]) -> None:
        field: list[ET.Element] = []
        depth = 0
        for child in inside:
            if child.tag == q("pPr") or child.tag in SELVES:
                continue
            turned = turns(child)
            if depth or turned or (child.tag == q("r") and child.find(q("fldChar")) is not None):
                # A field is one thing, from where it begins to where it ends.
                self.whole &= apart(child, depth)
                field.append(child)
                depth += turned
                if depth <= 0:
                    self.whole &= depth == 0
                    self.keep(Kept(field), link, around)
                    field, depth = [], 0
            elif child.tag in OPENING:
                self.marks.append(("opens", len(self.letters), child))
            elif child.tag in CLOSING:
                self.marks.append(("closes", len(self.letters), child))
            elif child.tag == q("proofErr"):
                continue
            elif child.tag == q("r"):
                self.run(child, link, around)
            elif child.tag == q("hyperlink"):
                self.walk(child, link_key(child), (*around, child))
            elif child.tag in AROUND:
                self.walk(child, link, (*around, child))
            elif (content := typed_in(child)) is not None:
                self.walk(content, link, (*around, child))
            else:
                self.keep(Kept([child]), link, around)
        self.whole &= not depth

    def run(self, run: ET.Element, link: str, around: tuple[ET.Element, ...]) -> None:
        props = run.find(q("rPr"))
        if loose(run):
            about = run.find(q("commentReference")) is not None
            self.marks.append(("closes", len(self.letters), run) if about else ("hangs", 0, run))
            return
        parts = [part for part in run if part.tag not in SAYS_NOTHING]
        if parts and (unseen(props) or (parts[1:] == [] and parts[0].tag not in WORDS)):
            self.keep(Kept([run]), link, around)
            return
        for part in parts:
            if part.tag not in WORDS:
                kept = Kept([part], props, part=True)
                if floats(part):
                    self.marks.append(("hangs", 0, kept.out()[0]))
                else:
                    self.keep(kept, link, around)
                continue
            text = part.text or "" if part.tag == q("t") else SPECIAL[part.tag]
            if part.tag == q("br"):
                text = BREAKS.get(val(part, "type") or "", text)
            self.letters += [Letter(char, props, link, around) for char in text]

    def keep(self, kept: Kept, link: str, around: tuple[ET.Element, ...]) -> None:
        self.kept.append(kept)
        self.letters.append(Letter(KEPT, None, link, around, kept))


def worded(node: ET.Element) -> bool:
    if node.tag in SAID:
        return True
    props = node.find(q("rPr")) if node.tag == q("r") else None
    if local(node) in DRAWN or (props is not None and on(props.find(q("vanish")))):
        return False
    return any(map(worded, node))


def turns(node: ET.Element) -> int:
    """How many more fields begin in something than end in it, its text boxes aside."""
    if node.tag == q("fldChar"):
        return {"begin": 1, "end": -1}.get(val(node, "fldCharType") or "", 0)
    return 0 if local(node) in DRAWN else sum(turns(child) for child in node)


def apart(node: ET.Element, depth: int) -> bool:
    """Whether all in a run belongs to the fields that begin or end there."""
    for part in node if node.tag == q("r") else ():
        if part.tag == q("fldChar"):
            depth += turns(part)
        elif depth <= 0 and part.tag not in SAYS_NOTHING:
            return False
    return True


def unseen(props: ET.Element | None) -> bool:
    """Whether what's written with these isn't shown as it's written: it's hidden, or in a font of
    signs."""
    if props is None:
        return False
    fonts = props.find(q("rFonts"))
    return bool(on(props.find(q("vanish"))) or symbols(val(fonts, "ascii") or ""))


def typed_in(node: ET.Element) -> ET.Element | None:
    """What's in a control that words can be typed into."""
    if node.tag != q("sdt"):
        return None
    said = node.find(q("sdtPr"))
    lock = val(said.find(q("lock"))) if said is not None else ""
    if lock in ("contentLocked", "sdtContentLocked") or any(
        local(one) in CHOSEN for one in (said if said is not None else ())
    ):
        return None
    return node.find(q("sdtContent"))


def across(paragraphs: Iterable[ET.Element]) -> set[ET.Element]:
    """The paragraphs of fields that go on from one to another, as a table of contents does. One
    that never ends counts for the paragraph it begins in."""
    all_ = list(paragraphs)
    found: set[ET.Element] = set()
    begun: list[int] = []
    for at, node in enumerate(all_):
        for turn in ends(node):
            if turn > 0:
                begun.append(at)
            elif begun and (start := begun.pop()) != at:
                found |= set(all_[start : at + 1])
    return found


def ends(node: ET.Element) -> Iterator[int]:
    """Where fields begin in something, as 1, and where they end, as -1."""
    if node.tag == q("fldChar") and (turn := turns(node)):
        yield turn
    elif local(node) not in DRAWN:
        for child in node:
            yield from ends(child)


def link_key(link: ET.Element) -> str:
    return link.get(q("id", R)) or link.get(q("anchor")) or ""


def shell(node: ET.Element, again: bool) -> tuple[ET.Element, ET.Element]:
    """A link, a control or a tag without what was in it, and where that goes. One that's there
    `again`, because its words were parted, has no name of its own."""
    out = ET.Element(node.tag, dict(node.attrib))
    out.extend(copy.deepcopy(child) for child in node if child.tag in SELVES)
    if node.tag != q("sdt"):
        return out, out
    said = out.find(q("sdtPr"))
    if again and said is not None:
        for name in said.findall(q("id")):
            said.remove(name)
    return out, ET.SubElement(out, q("sdtContent"))

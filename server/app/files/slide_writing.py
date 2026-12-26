"""Writing what's been typed on a slide, and how it was made to look: letters with the look of
those they were like, their size, font and colour as they've been set, links, and paragraphs at
another level, in a list, or with their lines further apart.

A run of an edit says which letter of the opened deck it looks like (`as`: "s0p3:17"), or "-" for
one that only looks as its paragraph does, and what's been `set` of it since. One that says
neither, as those a model drafts, goes by its words: each keeps the look it had. What isn't
asked for stays as the file has it."""

from __future__ import annotations

import copy
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import EMU, R, a, local
from .ooxml import ADDRESS, Package, fit, related, relationships
from .slide_model import KINDS, Reader, Text, level_of, link_name
from .word_dress import put
from .word_looks import HEX
from .words import Dressed, dressed, origins

# The order PowerPoint requires inside a:pPr and a:rPr.
PARAGRAPH = [
    "lnSpc", "spcBef", "spcAft", "buClrTx", "buClr", "buSzTx", "buSzPct", "buSzPts", "buFontTx",
    "buFont", "buNone", "buAutoNum", "buChar", "buBlip", "tabLst", "defRPr", "extLst",
]  # fmt: skip
LETTERS = [
    "ln", "noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill", "effectLst",
    "effectDag", "highlight", "uLnTx", "uLn", "uFillTx", "uFill", "latin", "ea", "cs", "sym",
    "hlinkClick", "hlinkMouseOver", "rtl", "extLst",
]  # fmt: skip
FILLS = ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")
FONTS = ("latin", "ea", "cs", "sym")
SIGN = tuple(tag for tag in PARAGRAPH if tag.startswith("bu"))
SIDES = {"left": "l", "center": "ctr", "right": "r", "justify": "just"}
HYPERLINK = KINDS + "hyperlink"
# A link in a colour of its own, not in that of the theme's links.
OWN_COLOUR = "{A12FA001-AC4F-418D-AE19-62706E023703}"
AHYP = "http://schemas.microsoft.com/office/drawing/2018/hyperlinkcolor"
PLAIN = "-"


def changed() -> AppError:
    return AppError("file_changed", "The deck changed since it was opened.", 409)


def drop(props: ET.Element, *tags: str) -> None:
    for found in [one for one in props if local(one) in tags]:
        props.remove(found)


class Pen:
    """Writes a deck's paragraphs. What some look like is asked of the deck as it was opened: `ops`
    say of which ones, and that's kept before the first is changed."""

    def __init__(self, package: Package, reader: Reader, ops: list[dict[str, Any]]) -> None:
        self.package, self.reader = package, reader
        self.letters: dict[str, list[Dressed]] = {}
        self.props: dict[str, ET.Element | None] = {}
        self.ends: dict[str, ET.Element | None] = {}
        self.fresh: dict[tuple[str, str], str] = {}  # The links made here, by part and address.
        for ident in named_in(ops):
            if ident in reader.places:
                _, _, para = reader.places[ident]
                self.letters[ident] = looks(para)
                self.props[ident] = copy.deepcopy(para.find(a("pPr")))
                self.ends[ident] = copy.deepcopy(para.find(a("endParaRPr")))
        # How every link there is stands in the file, for words that come to one.
        self.links = {
            (part, link_name(click)): copy.deepcopy(click)
            for part, layer in reader.own.items()
            for click in layer.root.iter(a("hlinkClick"))
        }

    # Paragraphs

    def dress(self, para: ET.Element, ident: str, said: dict[str, Any]) -> None:
        """Gives a paragraph the look one had when the deck was opened, with what's been said of
        it since."""
        text, was = self.reader.texts.get(ident), self.props.get(ident)
        props = copy.deepcopy(was) if was is not None else ET.Element(a("pPr"))
        for found in para.findall(a("pPr")):
            para.remove(found)
        if "level" in said:
            level = said["level"]
            if not isinstance(level, int) or not 0 <= level < len(text.levels if text else ()):
                raise AppError("bad_input", "There's no such level.", 422)
            props.attrib.pop("lvl", None)
            if level:
                props.set("lvl", str(level))
        if "sign" in said:
            drop(props, *SIGN)
            for element in sign_of(said["sign"]):
                put(props, element, PARAGRAPH)
        for key, name in (("left", "marL"), ("first", "indent")):
            if key not in said:
                continue
            if said[key] is None:
                props.attrib.pop(name, None)
            else:
                props.set(name, str(round(within(said[key], 0 if key == "left" else -4000) * EMU)))
        if "align" in said:
            if said["align"] not in SIDES:
                raise AppError("bad_input", "Paragraphs can't stand there.", 422)
            props.set("algn", SIDES[said["align"]])
        if "line" in said:
            space = ET.Element(a("lnSpc"))
            share = round(within(said["line"], 0.1, 20) * 100_000)
            ET.SubElement(space, a("spcPct"), {"val": str(share)})
            put(props, space, PARAGRAPH)
        if props.attrib or len(props):
            para.insert(0, props)

    # Words

    def write(
        self,
        part: str,
        para: ET.Element,
        runs: list[dict[str, Any]],
        text: Text | None = None,
        base: ET.Element | None = None,
    ) -> None:
        """Replaces a paragraph's words. `text` says how they look when they say nothing, and
        `base` what those are like that don't say it, where there were none."""
        there = looks(para)
        if base is None:
            base = first_props(para)
        lang = (base.get("lang") if base is not None else None) or "en-US"
        shared = text.letters(level_of(para.find(a("pPr")))) if text else {}
        end = para.find(a("endParaRPr"))
        for child in list(para):
            if child.tag != a("pPr"):
                para.remove(child)
        wanted = [(str(item.get("text") or "")[:20_000], item) for item in runs[:2000]]
        was: list[int] | None = None
        at = 0
        for words, item in wanted:
            pieces: list[tuple[str, ET.Element | None]]
            if item.get("as"):
                props = self.like(str(item["as"]), lang)
                self.link(part, props, str(item.get("rid") or ""))
                dye(props, item.get("set") or {}, self.reader.tones.get(part, {}))
                strike(props, bool(item.get("s")))
                pieces = [(words, props)]
                if not words:  # What will be typed there looks like this.
                    end = self.marked(props, item, shared)
                    drop(end, "hlinkClick", "hlinkMouseOver")
                    end.tag = a("endParaRPr")
            else:
                if was is None:
                    old = "".join(char for char, _, _ in there)
                    was = origins(old, "".join(text for text, _ in wanted))
                pieces = dressed(words, was[at : at + len(words)], there, "", base)
            for piece, props_ in pieces:
                for number, line in enumerate(piece.split("\n")):
                    if number:
                        para.append(self.broken(props_))
                    if line:
                        para.append(self.run(line, props_, item, shared))
            at += len(words)
        if end is not None:
            para.append(end)

    def known(self, run: dict[str, Any], like: str) -> dict[str, Any]:
        """Some words as they are, or as those of the paragraph they're in, where they were like
        those of something new that has gone since."""
        own = str(run.get("as") or "").rpartition(":")[0]
        if not own.startswith("+") or own in self.letters:
            return run
        return {**run, "as": f"{like}:0" if like in self.letters else PLAIN}

    def like(self, name: str, lang: str) -> ET.Element:
        """What a letter of the opened deck says of its look."""
        own, _, at = name.rpartition(":")
        if name == PLAIN:
            found = None
        elif own not in self.letters or not at.isdigit():
            raise changed()
        elif letters := self.letters[own]:
            found = letters[min(int(at), len(letters) - 1)][1]
        else:
            found = self.ends.get(own)
        if found is None:
            return ET.Element(a("rPr"), {"lang": lang})
        props = copy.deepcopy(found)
        props.tag = a("rPr")
        return props

    def link(self, part: str, props: ET.Element, name: str) -> None:
        """Has letters lead where they should: a new address has a plus before it."""
        here = props.find(a("hlinkClick"))
        if not name:
            drop(props, "hlinkClick")
        elif name.startswith("+"):
            click = ET.Element(a("hlinkClick"), {f"{{{R}}}id": self.outside(part, name[1:])})
            if here is not None:  # In a colour of its own, that stays.
                click.extend(one for one in here if local(one) == "extLst")
            put(props, click, LETTERS)
        elif here is None or link_name(here) != name:
            if (part, name) not in self.links:
                raise changed()
            put(props, copy.deepcopy(self.links[part, name]), LETTERS)

    def outside(self, part: str, address: str) -> str:
        """What a slide calls an address that a link of it goes to."""
        if len(address) > 2000 or not ADDRESS.fullmatch(address):
            raise AppError("bad_input", "A link can't go there.", 422)
        if (part, address) not in self.fresh:
            known = relationships(self.package, part)
            self.fresh[part, address] = next(
                (ident for ident, (_, to, out) in known.items() if out and to == address), ""
            ) or related(self.package, part, address, HYPERLINK, outside=True)
        return self.fresh[part, address]

    def marked(self, base: ET.Element | None, item: dict[str, Any], shared: Any) -> ET.Element:
        """The properties of letters that are bold, italic and underlined as asked: what they are
        by themselves they don't say."""
        props = copy.deepcopy(base) if base is not None else ET.Element(a("rPr"), {"lang": "en-US"})
        for key in ("b", "i"):
            already = bool(shared.get(key))
            if bool(item.get(key)) == already:
                if props.get(key) not in (None, "1" if already else "0"):
                    props.set(key, "1" if already else "0")
            else:
                props.set(key, "1" if item.get(key) else "0")
        if item.get("u"):
            if not item.get("as") or props.get("u") in (None, "none"):
                props.set("u", "sng")
        elif props.get("u") not in (None, "none") or (item.get("as") and shared.get("u")):
            props.set("u", "none")
        return props

    def run(
        self, words: str, base: ET.Element | None, item: dict[str, Any], shared: Any
    ) -> ET.Element:
        run = ET.Element(a("r"))
        run.append(self.marked(base, item, shared))
        ET.SubElement(run, a("t")).text = fit(words)
        return run

    def broken(self, base: ET.Element | None) -> ET.Element:
        """The end of a line. One without words is as high as this says."""
        end = ET.Element(a("br"))
        if base is not None:
            props = copy.deepcopy(base)
            drop(props, "hlinkClick", "hlinkMouseOver")
            end.append(props)
        return end


def named_in(ops: list[dict[str, Any]]) -> set[str]:
    """The paragraphs that some edits are about, or that something in them looks like."""
    names = {str(op[key]) for op in ops for key in ("id", "like", "after", "before") if op.get(key)}
    said = (str(run.get("as") or "") for op in ops for run in op.get("runs") or [])
    return names | {name.rpartition(":")[0] for name in said}


def within(value: object, least: float, most: float = 4000) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not least <= value <= most:
        raise AppError("bad_input", "That can't be so large.", 422)
    return value


def sign_of(sign: object) -> list[ET.Element]:
    """What a paragraph says of the sign in front of it: none, a dot, or numbers that count on.
    Nothing where it's as its level has it."""
    if sign is None:
        return []
    if sign == "":
        return [ET.Element(a("buNone"))]
    if sign == "bullet":
        font = {"typeface": "Arial", "panose": "020B0604020202020204", "pitchFamily": "34"}
        return [
            ET.Element(a("buFont"), {**font, "charset": "0"}),
            ET.Element(a("buChar"), {"char": "•"}),
        ]
    if sign == "number":
        return [
            ET.Element(a("buFont"), {"typeface": "+mj-lt"}),
            ET.Element(a("buAutoNum"), {"type": "arabicPeriod"}),
        ]
    raise AppError("bad_input", "There's no such list.", 422)


def dye(props: ET.Element, asked: dict[str, Any], tones: dict[str, str]) -> None:
    """Has letters say what's been set of them. Where that's nothing (any more), they're as their
    paragraph has them. A colour of the theme is called what that calls it, and goes with it when
    the deck is given another."""
    if "size" in asked:
        props.attrib.pop("sz", None)
        if asked["size"] is not None:
            props.set("sz", str(round(within(asked["size"], 1) * 100)))
    if "font" in asked:
        drop(props, *FONTS)
        if name := asked["font"]:
            if not isinstance(name, str) or len(name) > 80 or not name.isprintable():
                raise AppError("bad_input", "Letters can't look like that.", 422)
            for tag in ("latin", "cs"):
                put(props, ET.Element(a(tag), {"typeface": name}), LETTERS)
    for key, tags in (("color", FILLS), ("hl", ("highlight",))):
        if key not in asked:
            continue
        drop(props, *tags)
        click = props.find(a("hlinkClick"))
        if key == "color" and click is not None:
            drop(click, "extLst")
        if not asked[key]:
            continue
        element = solid(asked[key], tones if key == "color" else {})
        if key == "hl":
            element.tag = a("highlight")
        put(props, element, LETTERS)
        if key == "color" and click is not None:
            click.append(own_colour())


def solid(colour: object, tones: dict[str, str]) -> ET.Element:
    """One colour all over ("#4472C4"), or nothing (""). One of the theme's is called what that
    calls it, "accent1 40 60" with how much of its light it has and how much more."""
    if colour == "":
        return ET.Element(a("noFill"))
    found = HEX.match(colour) if isinstance(colour, str) else None
    if found is None:
        raise AppError("bad_input", "Nothing can look like that.", 422)
    element, value = ET.Element(a("solidFill")), found[1].upper()
    if known := tones.get(f"#{value}"):
        name, *more = known.split()
        tone = ET.SubElement(element, a("schemeClr"), {"val": name})
        for change, share in zip(("lumMod", "lumOff"), more, strict=False):
            if int(share):
                ET.SubElement(tone, a(change), {"val": f"{share}000"})
    else:
        ET.SubElement(element, a("srgbClr"), {"val": value})
    return element


def own_colour() -> ET.Element:
    """Says of a link that it's in the colour of its letters."""
    more = ET.Element(a("extLst"))
    own = ET.SubElement(more, a("ext"), {"uri": OWN_COLOUR})
    ET.SubElement(own, f"{{{AHYP}}}hlinkClr", {"val": "tx"})
    return more


def strike(props: ET.Element, on: bool) -> None:
    if on != (props.get("strike") not in (None, "noStrike")):
        props.attrib.pop("strike", None)
        if on:
            props.set("strike", "sngStrike")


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

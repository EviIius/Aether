"""What a file has in it that an editor might not keep (SPEC §F28).

Aether's own editors change what is changed in a file and leave the rest as it was. The full
editors write a file anew, from what they have understood of it: what they don't know is gone
afterwards. So when one opens a file it's asked to save it once, before anything is changed, and
what is missing in that is counted here. Then Aether can say so and keep the file as it is."""

from __future__ import annotations

import re
from collections import Counter
from typing import NamedTuple

from ..files.ooxml import Package, reached


class Thing(NamedTuple):
    """Something that's counted: what one is called, and more of them, how one is found in a
    part, and in which parts if not in all that are looked through."""

    one: str
    more: str
    how: str
    where: str = ""


CHART = Thing("chart", "charts", r"<(?:c|cx):chart\s")
SMART = Thing("SmartArt drawing", "SmartArt drawings", r"<dgm:relIds\b")
PICTURE = Thing("picture", "pictures", r"<a:blip\s|<v:imagedata\s")
DRAWN = (CHART, SMART, PICTURE)
# What the words are in, and the things among them.
TEXT = {
    "word": r"word/(?:document\d*|header\d*|footer\d*|footnotes|endnotes|comments)\.xml",
    "slides": r"ppt/(?:slides|notesSlides)/[^/]+\.xml",
    "sheet": r"xl/(?:(?:work|chart)sheets/[^/]+|drawings/[^/]+)\.xml",
}
SLIDE = r"ppt/slides/[^/]+\.xml"
SHEET = r"xl/(?:work|chart)sheets/[^/]+\.xml"
THINGS: dict[str, tuple[Thing, ...]] = {
    "word": (
        *DRAWN,
        Thing("embedded object", "embedded objects", r"<o:OLEObject\b"),
        Thing("equation", "equations", r"<m:oMath[\s>]"),
        Thing("footnote", "footnotes", r"<w:(?:foot|end)noteReference\s"),
        Thing("table", "tables", r"<w:tbl>"),
        Thing("form field", "form fields", r"<w:sdt>|<w:ffData>"),
        Thing("comment", "comments", r"<w:comment\s", r"word/comments\.xml"),
    ),
    "slides": (
        *(thing._replace(where=SLIDE) for thing in DRAWN),
        Thing("slide", "slides", r"\A", SLIDE),
        Thing("slide's animations", "slides' animations", r"\A(?=.*presetID=)", SLIDE),
        Thing("slide's transition", "slides' transitions", r"\A(?=.*<p:transition\b)", SLIDE),
        Thing("embedded object", "embedded objects", r"<p:oleObj\b", SLIDE),
        Thing("table", "tables", r"<a:tbl>", SLIDE),
        Thing("video or sound", "videos and sounds", r"<a:(?:video|audio)File\b", SLIDE),
        Thing("comment", "comments", r"<p(?:188)?:cm\s", r"ppt/comments/.*\.xml"),
    ),
    "sheet": (
        *DRAWN,
        Thing("shape", "shapes", r"<xdr:(?:sp|cxnSp)[\s>]"),
        Thing("sheet", "sheets", r"\A", SHEET),
        Thing("formula", "formulas", r"<f[\s/>]", SHEET),
        Thing("rule for colors", "rules for colors", r"<cfRule\b", SHEET),
        Thing("rule for what's typed", "rules for what's typed", r"<dataValidation\s", SHEET),
        Thing("small chart in a cell", "small charts in cells", r"<x14:sparkline>", SHEET),
        Thing("pivot table", "pivot tables", r"\A", r"xl/pivotTables/[^/]+\.xml"),
        Thing("table", "tables", r"\A", r"xl/tables/table\d*\.xml"),
        Thing("slicer", "slicers", r"\A", r"xl/slicers/[^/]+\.xml"),
        Thing("comment", "comments", r"<comment\s", r"xl/comments\d*\.xml"),
        Thing(
            "link to other data", "links to other data", r"<connection\s", r"xl/connections\.xml"
        ),
    ),
}
MACROS = Thing("its macros", "its macros", r"\A", r".*/vbaProject\.bin")
# What's there twice: once for programs that don't know the newer way to say it.
FALLBACK = re.compile(r"<mc:Fallback\b.*?</mc:Fallback>", re.S)
# What a file works out itself: the page it's on, today's date. And what stands at the edge of
# the pages notes are printed on.
FIELD = re.compile(
    r"<a:fld\b.*?</a:fld>|<w:instrText\b.*?</w:instrText>|<w:fldSimple\b.*?</w:fldSimple>", re.S
)
EDGE = re.compile(
    r"<p:sp>(?:(?!</p:sp>).)*?<p:ph\b[^>]*type=\"(?:hdr|ftr|dt|sldNum)\".*?</p:sp>", re.S
)
# A workbook keeps its texts in one place, also those no cell has any more.
TEXTS = "xl/sharedStrings.xml"
ITEM = re.compile(r"<si>(.*?)</si>|<si/>", re.S)
USES = re.compile(r"<c\b[^>]*\bt=\"s\"[^>]*>\s*<v>(\d+)</v>")
APART = re.compile(r"</(?:w:p|a:p|si|is)>|<(?:w:tab|w:br|a:br|w:cr)\b[^>]*/>")
SAID = re.compile(r"<(?:w:t|a:t|t|m:t)(?:\s[^>]*)?>([^<]*)<|\n")
SIGNS = (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&"))
WORD = re.compile(r"\w{2,}")
# So few letters are a date that was worked out again.
FEW = 24


def words(text: str) -> Counter[str]:
    """The words of a part, whatever pieces they're in."""
    said = "".join(found[1] or " " for found in SAID.finditer(APART.sub("\n", FIELD.sub("", text))))
    for sign, name in SIGNS:
        said = said.replace(sign, name)
    return Counter(WORD.findall(said.casefold()))


def held(kind: str, data: bytes) -> tuple[Counter[Thing], Counter[str]]:
    """What's in a Word, Excel or PowerPoint file, counted, and its words."""
    package = Package(data)
    things: Counter[Thing] = Counter()
    said: Counter[str] = Counter()
    used: Counter[int] = Counter()
    for name in reached(package):
        read = re.fullmatch(TEXT[kind], name) is not None
        here = [
            thing
            for thing in (*THINGS[kind], MACROS)
            if (re.fullmatch(thing.where, name) if thing.where else read)
        ]
        if not here and not read:
            continue
        text = FALLBACK.sub("", package.read(name).decode("utf-8", "replace"))
        if read:
            said += words(EDGE.sub("", text) if "notesSlides" in name else text)
        if kind == "sheet":
            used.update(int(place) for place in USES.findall(text))
        for thing in here:
            things[thing] += len(re.findall(thing.how, text, re.S))
    if used and package.has(TEXTS):
        texts = ITEM.findall(package.read(TEXTS).decode("utf-8", "replace"))
        for place, times in used.items():
            if place < len(texts) and texts[place]:
                for word, count in words(texts[place]).items():
                    said[word] += count * times
    return +things, said


def lost(kind: str, before: bytes, after: bytes) -> list[str]:
    """What the file had and hasn't any more, in words: "2 charts", "1 SmartArt drawing"."""
    if kind not in THINGS:
        return []
    had, said = held(kind, before)
    has, says = held(kind, after)
    out = [
        thing.one if thing == MACROS else f"{count} {thing.one if count == 1 else thing.more}"
        for thing, count in (had - has).items()
    ]
    gone, new = said - says, says - said
    # A word that's cut in another place isn't gone: its letters are there.
    if letters(gone) - letters(new) > FEW:
        out.append(f"{gone.total() - new.total() or gone.total()} words")
    return out


def letters(some: Counter[str]) -> int:
    return sum(len(word) * count for word, count in some.items())

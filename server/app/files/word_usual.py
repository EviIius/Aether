"""What Word has without a document saying so: styles for a title, headings, a quote, links and
what's in a list, and how its bullets and numbers look. A page offers them all; a document is only
given what has been used of them, written as Word itself would."""

from __future__ import annotations

import copy
import re
from collections.abc import Iterator
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from ..errors import AppError
from .ooxml import CONTENT_TYPES, Package, resolve, serialize
from .word_looks import KINDS, LEVELS, Lists, Style, Styles, W, q, val

RELATED = "http://schemas.openxmlformats.org/package/2006/relationships"
TYPED = "http://schemas.openxmlformats.org/package/2006/content-types"
PART = "application/vnd.openxmlformats-officedocument.wordprocessingml.{}+xml"
QUOTE = {'"': "&quot;"}
# What a document that says nothing of styles looks like, said once it has some.
BARE = (
    f'<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="{0}" w:hAnsi="{0}"/><w:sz w:val="22"/><w:szCs w:val="22"/>'
    "</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>"
    '<w:spacing w:after="160" w:line="259" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
    '</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
    '<w:name w:val="Normal"/><w:qFormat/></w:style></w:styles>'
)
EMPTY = f'<w:{{}} xmlns:w="{W}">'
# A list that's asked for by a name of the page's own: the second new one with numbers ("number.2"),
# or one like list 5 that begins anew ("5.1").
NEW = re.compile(r"\+(\w+)\.\d{1,4}")
MOST = 200  # So many new lists at once.

MAJOR = (
    '<w:rFonts w:asciiTheme="majorHAnsi" w:eastAsiaTheme="majorEastAsia"'
    ' w:hAnsiTheme="majorHAnsi" w:cstheme="majorBidi"/>'
)
HEADINGS = {  # The size of its letters, the room over it, its colour, and which shade that is.
    1: (32, 240, "2F5496", "BF"),
    2: (26, 40, "2F5496", "BF"),
    3: (24, 40, "1F3763", "7F"),
}
SMALLER = 0.86  # A heading for the size of the one it's under.


def sized(size: int) -> str:
    return f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'


# By Word's own name: how it's called in a file, its place in Word's list, paragraph and letters.
OTHERS = {
    "title": (
        "Title", 10,
        '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/><w:contextualSpacing/>',
        MAJOR + '<w:spacing w:val="-10"/><w:kern w:val="28"/>' + sized(56),
    ),
    "subtitle": (
        "Subtitle", 11, "",
        '<w:color w:val="5A5A5A" w:themeColor="text1" w:themeTint="A5"/><w:spacing w:val="15"/>',
    ),
    "quote": (
        "Quote", 29,
        '<w:spacing w:before="200"/><w:ind w:left="864" w:right="864"/><w:jc w:val="center"/>',
        '<w:i/><w:iCs/><w:color w:val="404040" w:themeColor="text1" w:themeTint="BF"/>',
    ),
    "list paragraph": (
        "ListParagraph", 34, '<w:ind w:left="720"/><w:contextualSpacing/>', "",
    ),
}  # fmt: skip


# The letters of a link.
LINKED = (
    '<w:style w:type="character" w:styleId="{0}"><w:name w:val="Hyperlink"/>'
    '<w:uiPriority w:val="99"/><w:unhideWhenUsed/><w:rPr>'
    '<w:color w:val="{1}" w:themeColor="hyperlink"/><w:u w:val="single"/></w:rPr></w:style>'
)
LINE = 'w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"'
ALL_ROUND = ("top", "left", "bottom", "right", "insideH", "insideV")
ROOMS = (("top", 58), ("left", 108), ("bottom", 58), ("right", 108))
RULED = (
    '<w:style w:type="table" w:styleId="{0}"><w:name w:val="Grid Table Light"/>'
    '<w:uiPriority w:val="40"/>'
    '<w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
    f"<w:tblPr><w:tblBorders>{''.join(f'<w:{side} {LINE}/>' for side in ALL_ROUND)}</w:tblBorders>"
    "<w:tblCellMar>"
    + "".join(f'<w:{side} w:w="{room}" w:type="dxa"/>' for side, room in ROOMS)
    + "</w:tblCellMar></w:tblPr></w:style>"
)


def bullets() -> Iterator[str]:
    signs = (("\uf0b7", "Symbol"), ("o", "Courier New"), ("\uf0a7", "Wingdings"))
    for at in range(LEVELS):
        sign, font = signs[at % 3]
        fonts = f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:hint="default"/>'
        yield level(at, "bullet", sign, f"<w:rPr>{fonts}</w:rPr>")


def numbers() -> Iterator[str]:
    for at in range(LEVELS):
        kind = ("decimal", "lowerLetter", "lowerRoman")[at % 3]
        yield level(at, kind, f"%{at + 1}.", side="right" if kind == "lowerRoman" else "left")


def level(at: int, kind: str, sign: str, letters: str = "", side: str = "left") -> str:
    left, hanging = 720 * (at + 1), 180 if side == "right" else 360
    return (
        f'<w:lvl w:ilvl="{at}"><w:start w:val="1"/><w:numFmt w:val="{kind}"/>'
        f'<w:lvlText w:val="{sign}"/><w:lvlJc w:val="{side}"/>'
        f'<w:pPr><w:ind w:left="{left}" w:hanging="{hanging}"/></w:pPr>{letters}</w:lvl>'
    )


PATTERNS = {"bullet": bullets, "number": numbers}


def pattern(kind: str) -> ET.Element:
    """One of Word's own lists, without a number yet that it's called by."""
    inside = '<w:multiLevelType w:val="hybridMultilevel"/>' + "".join(PATTERNS[kind]())
    return element(f"<w:abstractNum>{inside}</w:abstractNum>")


def element(xml: str) -> ET.Element:
    return ET.fromstring(f'<x xmlns:w="{W}">{xml}</x>')[0]


def made(tag: str, **said: str) -> ET.Element:
    """A property of Word's, with what it says."""
    found = ET.Element(q(tag))
    for key, value in said.items():
        found.set(q(key), value)
    return found


class Usual:
    """What a document may have of that. `offer` has its styles be there to choose from, `style`
    and `listed` are for one that's used, and `keep` writes those into the file."""

    def __init__(self, styles: Styles) -> None:
        self.styles = styles
        self.lent: dict[str, Style] = {}
        self.taken: list[ET.Element] = []
        self.lists: dict[str, str] = {}
        self.numbering: ET.Element | None = None

    # Styles

    def offer(self) -> None:
        for ident, style in self.made().items():
            self.styles.by_id[ident] = style

    def made(self) -> dict[str, Style]:
        """Those the document doesn't have, by what they're called in it."""
        if not self.lent:
            known = {one.name: ident for ident, one in self.styles.by_id.items()}
            for number in HEADINGS:
                if (name := f"heading {number}") not in known:
                    self.lend(f"Heading{number}", name, self.heading(number, known))
            for name, (ident, rank, paragraph, letters) in OTHERS.items():
                if name not in known:
                    self.lend(ident, name, self.written(rank, paragraph, letters))
        return self.lent

    def lend(self, ident: str, name: str, inside: str) -> None:
        while ident in self.styles.by_id:  # Another one is called that.
            ident += "0"
        proper = name if name.startswith("heading") else name.title()
        node = element(
            f'<w:style w:type="paragraph" w:styleId="{ident}">'
            f'<w:name w:val="{proper}"/>{inside}</w:style>'
        )
        self.lent[ident] = Style(name, val(node.find(q("basedOn"))) or "", "paragraph", node)

    def written(self, rank: int, paragraph: str, letters: str, based: str = "") -> str:
        usual = self.styles.usual
        under = f'<w:basedOn w:val="{based or usual}"/>' if based or usual else ""
        after = f'<w:next w:val="{usual}"/>' if usual and rank != 34 else ""
        if not self.styles.theme.major:
            letters = letters.replace(MAJOR, "")
        return (
            f'{under}{after}<w:uiPriority w:val="{rank}"/><w:qFormat/>'
            + (f"<w:pPr>{paragraph}</w:pPr>" if paragraph else "")
            + (f"<w:rPr>{letters}</w:rPr>" if letters else "")
        )

    def heading(self, number: int, known: dict[str, str]) -> str:
        """A heading like the document's own of the level above it, a little smaller. Where it has
        none, it's as Word's is."""
        outline = f'<w:outlineLvl w:val="{number - 1}"/>'
        for above in range(number - 1, 0, -1):
            if (ident := known.get(f"heading {above}")) is None:
                continue
            look = self.styles.look(ident)
            text = float(self.styles.look("").letters.get("size", 11))
            size = float(look.letters.get("size", text)) * SMALLER ** (number - above)
            plain = '<w:pageBreakBefore w:val="0"/>' if look.paragraph.get("fresh") else ""
            if look.paragraph.get("list"):
                plain += '<w:numPr><w:numId w:val="0"/></w:numPr>'
            return self.written(9, plain + outline, sized(round(max(size, text) * 2)), ident)
        size_, before, colour, shade = HEADINGS[number]
        room = f'<w:spacing w:before="{before}" w:after="0"/>'
        tone = f'<w:color w:val="{colour}" w:themeColor="accent1" w:themeShade="{shade}"/>'
        return self.written(
            9, "<w:keepNext/><w:keepLines/>" + room + outline, MAJOR + tone + sized(size_)
        )

    def ruled(self) -> str:
        """The style of a new table: Word's own with light lines."""
        for ident, style in self.styles.by_id.items():
            if style.kind == "table" and style.name in ("grid table light", "table grid light"):
                return ident
        ident = "TableGridLight"
        while ident in self.styles.by_id:
            ident += "0"
        node = element(RULED.format(ident))
        self.styles.by_id[ident] = Style("grid table light", "", "table", node)
        self.taken.append(node)
        return ident

    def linked(self) -> str:
        """The style of a link's letters: the document's own, or Word's."""
        for ident, style in self.styles.by_id.items():
            if style.kind == "character" and style.name == "hyperlink":
                return ident
        ident = "Hyperlink"
        while ident in self.styles.by_id:
            ident += "0"
        node = element(LINKED.format(ident, self.styles.theme.named("hlink")))
        self.styles.by_id[ident] = Style("hyperlink", "", "character", node)
        self.taken.append(node)
        return ident

    def style(self, ident: str) -> bool:
        """Has a style be one of the document's, if it's one it can have."""
        if ident in self.styles.by_id:
            return True
        lent = self.made().get(ident)
        if lent is None:
            return False
        self.styles.by_id[ident] = lent
        self.taken.append(lent.node)
        return True

    # Lists

    def listed(self, asked: str) -> str:
        """What a list is called in the file: the page has names of its own for new ones. Each of
        those has a pattern to itself, as lists made of the same one count on in each other."""
        if asked in self.lists or not (found := NEW.fullmatch(asked)):
            return self.lists.get(asked, asked)
        if len(self.lists) >= MOST:
            raise AppError("file_too_large", "That's more new lists than fit at once.", 413)
        root, kind = self.numbers(), found[1]
        if kind in PATTERNS:
            held, node = pattern(kind), ET.Element(q("num"))
        else:
            held, node = self.copied(kind)
        name, ident = free(root, "abstractNum", "abstractNumId", 0), free(root, "num", "numId")
        # Word wants some of what else a copy would say to be unlike any other.
        held.attrib, node.attrib = {q("abstractNumId"): name}, {q("numId"): ident}
        for one in node.findall(q("abstractNumId")):
            node.remove(one)
        node.insert(0, made("abstractNumId", val=name))
        root.insert(after_patterns(root), held)
        nums = [at for at, one in enumerate(root) if one.tag == q("num")]
        root.insert(nums[-1] + 1 if nums else after_patterns(root), node)
        self.lists[asked] = ident
        self.styles.lists = Lists(self.styles, root)
        return ident

    def copied(self, ident: str) -> tuple[ET.Element, ET.Element]:
        """A list of the document's and its pattern once more, to begin with one."""
        root, name = self.numbers(), self.styles.lists.pattern.get(ident)
        node = next((one for one in root.findall(q("num")) if one.get(q("numId")) == ident), None)
        held = next(
            (one for one in root.findall(q("abstractNum")) if one.get(q("abstractNumId")) == name),
            None,
        )
        if node is None or held is None:
            raise AppError("bad_input", "That list isn't in this document.", 422)
        held, node = copy.deepcopy(held), copy.deepcopy(node)
        # What it's known by elsewhere stays with the one that was there.
        for tag in ("nsid", "tmpl", "name", "styleLink", "numStyleLink"):
            for one in held.findall(q(tag)):
                held.remove(one)
        for said in node.findall(q("lvlOverride")):
            for one in said.findall(q("startOverride")):
                said.remove(one)
            if not len(said):
                node.remove(said)
        for level in (*held.iter(q("lvl")), *node.iter(q("lvl"))):
            for one in level.findall(q("pStyle")):
                level.remove(one)
            begins = level.find(q("start"))
            if level.get(q("ilvl")) == "0" and begins is not None:
                begins.set(q("val"), "1")
        return held, node

    def numbers(self) -> ET.Element:
        if self.numbering is None:
            found = self.styles.part("numbering")
            self.numbering = found if found is not None else ET.Element(q("numbering"))
        return self.numbering

    # The file

    def keep(self) -> None:
        """Writes what has been used into the document's styles and lists."""
        if self.taken:
            root = self.styles.part("styles")
            if root is None:
                root = ET.fromstring(BARE.format(escape(self.styles.letters["font"], QUOTE)))
            root.extend(self.taken)
            self.write("styles", root)
        if self.lists and self.numbering is not None:
            self.write("numbering", self.numbering)

    def write(self, kind: str, root: ET.Element) -> None:
        package, main = self.styles.package, self.styles.main
        name = self.styles.where(kind)
        if name:
            package.put(name, serialize(package.read(name), root))
            return
        folder = main.rpartition("/")[0]
        name = f"{folder}/{kind}.xml".lstrip("/")
        package.put(name, serialize(EMPTY.format(kind).encode(), root))
        related(package, main, f"{kind}.xml", KINDS + kind)
        typed(package, name, PART.format(kind))


def free(root: ET.Element, tag: str, name: str, least: int = 1) -> str:
    """The next number nothing of the kind is called by."""
    taken = [int(at) for one in root.findall(q(tag)) if (at := one.get(q(name)) or "").isdigit()]
    return str(max([least - 1, *taken]) + 1)


def after_patterns(root: ET.Element) -> int:
    """Where one more pattern goes: Word wants them before the lists made of them."""
    before = {q("numPicBullet"), q("abstractNum")}
    return sum(1 for one in root if one.tag in before)


def related(package: Package, part: str, target: str, kind: str, outside: bool = False) -> str:
    """Says in one part of a package that there's another, or an address outside, and by which name
    it knows that."""
    folder, _, leaf = part.rpartition("/")
    name = f"{folder}/_rels/{leaf}.rels".lstrip("/")
    raw = package.read(name) if package.has(name) else b""
    root = ET.fromstring(raw) if raw else ET.Element(f"{{{RELATED}}}Relationships")
    taken = [
        int(one.get("Id", "")[3:]) for one in root if re.fullmatch(r"rId\d+", one.get("Id", ""))
    ]
    ident = f"rId{max([0, *taken]) + 1}"
    said = {"Id": ident, "Type": kind, "Target": target}
    if outside:
        said["TargetMode"] = "External"
    ET.SubElement(root, f"{{{RELATED}}}Relationship", said)
    package.put(name, serialize(raw, root, default=RELATED))
    return ident


def ended(package: Package, ending: str, kind: str) -> None:
    """Says what the parts with an ending are."""
    raw = package.read(CONTENT_TYPES)
    root = ET.fromstring(raw)
    if ending in {(one.get("Extension") or "").lower() for one in root}:
        return
    said = {"Extension": ending, "ContentType": kind}
    root.insert(0, ET.Element(f"{{{TYPED}}}Default", said))
    package.put(CONTENT_TYPES, serialize(raw, root, default=TYPED))


def typed(package: Package, name: str, kind: str) -> None:
    """Says what a new part is."""
    raw = package.read(CONTENT_TYPES)
    root = ET.fromstring(raw)
    for one in list(root):  # What's said of a part that isn't there any more.
        if resolve("", one.get("PartName") or "") == name:
            root.remove(one)
    ET.SubElement(root, f"{{{TYPED}}}Override", {"PartName": f"/{name}", "ContentType": kind})
    package.put(CONTENT_TYPES, serialize(raw, root, default=TYPED))

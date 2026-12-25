"""How a Word document looks where it doesn't say so itself: its styles, its lists, its theme.

What a paragraph, its letters or a table's cell look like is put together from the document's
defaults, the style of the table they stand in, their list, their paragraph's style, their own
style and what they say themselves, each lying over the ones before (ECMA-376, 17.7.2). A look
here is a dict of what's said and nothing else, so that one lies over another by joining them.
Lengths are in points.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from .drawing import Theme, local, number, theme_of
from .ooxml import Package, relationships
from .sheet_looks import tinted
from .symbols import signed, symbols

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
KINDS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
HEX = re.compile(r"#?([0-9A-Fa-f]{6})$")
LEVELS = 9
OFFERED = 40  # So many styles to choose from.
LISTED = "list paragraph"  # Word's own style for what's in a list.
Said = dict[str, Any]


def q(tag: str, ns: str = W) -> str:
    return f"{{{ns}}}{tag}"


def val(node: ET.Element | None, name: str = "val") -> str | None:
    return None if node is None else node.get(q(name))


def on(node: ET.Element | None) -> bool | None:
    """A Word on/off property: present means on, unless its value says off."""
    if node is None:
        return None
    return node.get(q("val")) not in ("0", "false", "off", "none")


def twips(value: str | None, default: float = 0) -> float:
    """A length of Word's own, in twentieths of a point, or with its unit ("0.5in")."""
    if value is None:
        return default
    found = re.fullmatch(r"(-?[\d.]+)(in|cm|mm|pt|pc|pi)", value)
    if found:
        each = {"in": 72, "cm": 28.3465, "mm": 2.83465, "pt": 1, "pc": 12, "pi": 12}
        return round(number(found[1]) * each[found[2]], 2)
    return number(value, default * 20) / 20


# Colours

THEMED = {
    "dark1": "dk1", "light1": "lt1", "dark2": "dk2", "light2": "lt2", "text1": "tx1",
    "background1": "bg1", "text2": "tx2", "background2": "bg2", "hyperlink": "hlink",
    "followedHyperlink": "folHlink",
}  # fmt: skip
HIGHLIGHT = {
    "yellow": "#FFFF00", "green": "#00FF00", "cyan": "#00FFFF", "magenta": "#FF00FF",
    "blue": "#0000FF", "red": "#FF0000", "darkBlue": "#000080", "darkCyan": "#008080",
    "darkGreen": "#008000", "darkMagenta": "#800080", "darkRed": "#800000",
    "darkYellow": "#808000", "darkGray": "#808080", "lightGray": "#C0C0C0",
    "black": "#000000", "white": "#FFFFFF",
}  # fmt: skip


def tone(node: ET.Element | None, theme: Theme, key: str = "val") -> str | None:
    """The colour an element says, as a page writes it: "" for automatic, None for none said."""
    if node is None:
        return None
    said, kind = node.get(q(key)), "themeFill" if key == "fill" else "theme"
    found = HEX.match(said or "")
    if found:
        return f"#{found[1]}"
    name = node.get(q("themeFill" if key == "fill" else "themeColor"))
    rgb = theme.named(THEMED.get(name, name)) if name else ""
    if rgb:
        tint, shade = (node.get(q(kind + way)) for way in ("Tint", "Shade"))
        if shade:
            return tinted(rgb, int(shade, 16) / 255 - 1)
        return tinted(rgb, 1 - int(tint, 16) / 255 if tint else 0)
    return "" if said == "auto" else None


def mixed(front: str, back: str, share: float) -> str:
    """So much of one colour on another, as fine dots of it look."""
    one, two = ([int(colour[at : at + 2], 16) for at in (1, 3, 5)] for colour in (front, back))
    parts = (round(a * share + b * (1 - share)) for a, b in zip(one, two, strict=True))
    return "#" + "".join(f"{part:02X}" for part in parts)


def ground(node: ET.Element | None, theme: Theme) -> str | None:
    """What an element is shaded with: "" for nothing, None when it doesn't say."""
    if node is None:
        return None
    kind, back = val(node) or "clear", tone(node, theme, "fill") or ""
    if kind in ("clear", "nil"):
        return back if kind == "clear" else ""
    share = 1.0 if kind == "solid" else number(kind.removeprefix("pct"), 35) / 100
    return mixed(tone(node, theme, "color") or "#000000", back or "#FFFFFF", share)


def dark(colour: str) -> bool:
    """So dark that Word writes in white on it, where no colour is said."""
    found = HEX.match(colour)
    if not found:
        return False
    red, green, blue = (int(found[1][at : at + 2], 16) for at in (0, 2, 4))
    return (red * 76 + green * 151 + blue * 29) / 256 <= 156


# Lines

STROKES = {
    "dotted": "dotted", "dashed": "dashed", "dashSmallGap": "dashed", "dotDash": "dashed",
    "dotDotDash": "dashed", "dashDotStroked": "dashed", "double": "double", "triple": "double",
    "doubleWave": "double",
}  # fmt: skip


def edge(node: ET.Element | None, theme: Theme) -> Said | None:
    """A border: its width in points, colour and kind. `{}` for none, None when it isn't said."""
    kind = val(node)
    if node is None or kind is None:
        return None
    if kind in ("none", "nil"):
        return {}
    width = min(max(number(val(node, "sz"), 4) / 8, 0.25), 31.0)
    stroke = STROKES.get(kind, "")
    if stroke == "double":  # The width is that of one of its lines.
        width *= 5 if kind == "triple" else 3
    found: Said = {"w": round(width, 2), "color": tone(node, theme, "color") or "#000000"}
    if stroke:
        found["style"] = stroke
    space = number(val(node, "space"))
    if space:
        found["space"] = space
    return found


def edges(node: ET.Element | None, theme: Theme) -> dict[str, Said]:
    """The borders an element says something of, by their side."""
    found: dict[str, Said] = {}
    for one in node if node is not None else ():
        side = {"start": "left", "end": "right"}.get(local(one), local(one))
        line = edge(one, theme)
        if line is not None:
            found[side] = line
    return found


# Letters

TOGGLES = {"b": "b", "i": "i", "strike": "s", "dstrike": "s", "vanish": "vanish"}
UNDER = {
    "double": "double", "wavyDouble": "wavy", "wave": "wavy", "wavyHeavy": "wavy",
    "dotted": "dotted", "dottedHeavy": "dotted", "thick": "thick",
    **dict.fromkeys(("dash", "dashedHeavy", "dashLong", "dashLongHeavy", "dotDash",
                     "dashDotHeavy", "dotDotDash", "dashDotDotHeavy"), "dashed"),
}  # fmt: skip


def letters(rpr: ET.Element | None, theme: Theme) -> Said:
    """What a run's properties say, and only that."""
    found: Said = {}
    for one in rpr if rpr is not None else ():
        name = local(one)
        if name in TOGGLES:
            if name != "dstrike" or on(one) or "s" not in found:
                found[TOGGLES[name]] = bool(on(one))
        elif name in ("caps", "smallCaps"):
            if on(one):
                found["caps"] = "all" if name == "caps" else found.get("caps") or "small"
            else:
                found.setdefault("caps", "")
        elif name == "color":
            found["color"] = tone(one, theme) or ""
        elif name == "sz" and val(one):
            found["size"] = number(val(one)) / 2
        elif name == "rFonts":
            if font := typeface(one, theme):
                found["font"] = font
        elif name == "highlight":
            found["hl"] = HIGHLIGHT.get(val(one) or "", "")
        elif name == "shd":
            shade = ground(one, theme)
            found["shade"] = "" if shade == "#FFFFFF" else shade or ""
        elif name == "u":
            found["u"] = val(one) != "none"
            found["under"] = UNDER.get(val(one) or "", "")
            found["under_color"] = tone(one, theme, "color") or ""
        elif name == "vertAlign":
            found["va"] = {"superscript": "sup", "subscript": "sub"}.get(val(one) or "", "")
        elif name == "spacing":
            found["spacing"] = round(twips(val(one)), 2)
        elif name == "position":
            found["raised"] = number(val(one)) / 2
        elif name == "w":  # Letters made wider or narrower, in hundredths.
            wide = number((val(one) or "100").rstrip("%")) / 100
            found["wide"] = wide if 0.1 <= wide <= 6 and wide != 1 else 0
        elif name == "bdr":
            found["framed"] = edge(one, theme) or {}
    return found


def typeface(node: ET.Element, theme: Theme) -> str:
    themed = val(node, "asciiTheme") or val(node, "hAnsiTheme")
    if themed and (font := theme.major if themed.startswith("major") else theme.minor):
        return font
    return val(node, "ascii") or val(node, "hAnsi") or ""


def styled(under: Said, said: Said) -> Said:
    """Letters with a style of their own. What's bold by both the paragraph's style and theirs
    isn't: it stands out from the rest."""
    out = {**under, **said}
    for key in ("b", "i", "s"):
        if said.get(key) and under.get(key):
            out[key] = False
    return out


KEPT = (
    "color", "size", "font", "va", "caps", "spacing", "raised", "wide", "under", "under_color",
)  # fmt: skip


def look_json(look: Said) -> Said:
    """Letters as the page gets them."""
    out = {key: True for key in ("b", "i", "u", "s") if look.get(key)}
    out |= {key: look[key] for key in KEPT if look.get(key)}
    if not look.get("u"):
        out.pop("under", None)
        out.pop("under_color", None)
    if ground := look.get("hl") or look.get("shade"):
        out["hl"] = ground
    if look.get("framed"):
        out["framed"] = look["framed"]
    return out


# Paragraphs

ALIGN = {
    "both": "justify", "start": "left", "end": "right", "distribute": "justify",
    "lowKashida": "justify", "mediumKashida": "justify", "highKashida": "justify",
    "thaiDistribute": "justify", "numTab": "left",
}  # fmt: skip
# On or off, and the name it has here.
RULES = {
    "keepNext": "keep", "keepLines": "whole", "pageBreakBefore": "fresh", "widowControl": "widow",
    "contextualSpacing": "contextual", "bidi": "rtl", "snapToGrid": "grid",
}  # fmt: skip


def paragraph_look(ppr: ET.Element | None, theme: Theme) -> Said:
    """What a paragraph's properties say, and only that."""
    found: Said = {}
    for one in ppr if ppr is not None else ():
        name = local(one)
        if name in RULES:
            found[RULES[name]] = bool(on(one))
        elif name == "jc" and val(one):
            found["align"] = ALIGN.get(val(one) or "", val(one))
        elif name == "spacing":
            for side in ("before", "after"):
                if val(one, side) is not None:
                    found[side] = twips(val(one, side))
                auto = val(one, side + "Autospacing")
                if auto is not None:
                    found[side + "_auto"] = auto in ("1", "true", "on")
            if val(one, "line") is not None:
                rule, high = val(one, "lineRule") or "auto", twips(val(one, "line")) * 20
                found["line"] = max(0.5, min(5.0, high / 240)) if rule == "auto" else 1
                found["leading"] = 0 if rule == "auto" else abs(high) / 20
                found["exact"] = rule == "exact"
        elif name == "ind":
            for side, other in (("left", "start"), ("right", "end")):
                said = val(one, side) if val(one, side) is not None else val(one, other)
                if said is not None:
                    found[side] = twips(said)
            if val(one, "firstLine") is not None:
                found["first"] = twips(val(one, "firstLine"))
            if val(one, "hanging") is not None:
                found["first"] = -twips(val(one, "hanging"))
        elif name == "outlineLvl":
            found["outline"] = int(number(val(one), 9))
        elif name == "numPr":
            ident, level = val(one.find(q("numId"))), val(one.find(q("ilvl")))
            if ident is not None:
                found["list"] = "" if ident == "0" else ident
            if level is not None:
                found["level"] = min(LEVELS - 1, max(0, int(number(level))))
        elif name == "pBdr":
            found["lines"] = edges(one, theme)
        elif name == "shd":
            found["fill"] = ground(one, theme) or ""
        elif name == "tabs":
            found["tabs"] = {
                round(twips(val(tab, "pos")), 1): (val(tab) or "left", val(tab, "leader") or "")
                for tab in one
            }
        elif name == "framePr":
            found["frame"] = one
    return found


def over(under: Said, said: Said) -> Said:
    """A paragraph's look over the one below it. Tabs and borders are said one by one."""
    if not said:
        return under
    out = {**under, **said}
    for key in ("tabs", "lines"):
        if key in under and key in said:
            out[key] = {**under[key], **said[key]}
    return out


@dataclass
class Style:
    name: str
    based: str
    kind: str
    node: ET.Element


@dataclass
class Look:
    """How a paragraph style looks, with all it's based on."""

    paragraph: Said
    letters: Said
    heading: int = 0


@dataclass(frozen=True)
class Under:
    """What a table's style says of the words in one of its cells."""

    key: tuple[Any, ...]
    paragraph: Said
    letters: Said


NOTHING = Under((), {}, {})


class Styles:
    def __init__(self, package: Package, main: str) -> None:
        self.package, self.main = package, main
        self.settings = self.part("settings")
        # Which of the theme's colours text and grounds take, where that's not the usual one.
        swap = self.setting("clrSchemeMapping")
        names = {**THEMED, "t1": "tx1", "t2": "tx2"}
        mapping = {}
        for key, value in swap.attrib.items() if swap is not None else ():
            name = key.rpartition("}")[2]
            mapping[names.get(name, name)] = THEMED.get(value, value)
        self.theme = theme_of(self.part("theme"), mapping)
        self.by_id: dict[str, Style] = {}
        self.defaults: dict[str, str] = {}  # The style of each kind for all that name none.
        self.letters: Said = {"size": 11.0, "font": self.theme.minor or "Calibri"}
        self.paragraph: Said = {"after": 8.0, "line": 259 / 240}
        self.looks: dict[tuple[Any, ...], Look] = {}
        self.said: dict[str, tuple[Said, Said]] = {}
        self.chains: dict[str, list[tuple[str, Style]]] = {}
        self.inked: dict[str, Said] = {}
        root = self.part("styles")
        if root is not None:
            defaults = root.find(q("docDefaults"))
            self.letters = {"size": 10.0, "font": "Times New Roman"}
            self.paragraph = {}
            if defaults is not None:
                self.letters |= letters(defaults.find(f"{q('rPrDefault')}/{q('rPr')}"), self.theme)
                self.paragraph = paragraph_look(
                    defaults.find(f"{q('pPrDefault')}/{q('pPr')}"), self.theme
                )
            for node in root.findall(q("style")):
                ident, kind = node.get(q("styleId")) or "", node.get(q("type")) or "paragraph"
                if not ident:
                    continue  # Nothing can say that it has it.
                name = (val(node.find(q("name"))) or "").lower()
                self.by_id[ident] = Style(name, val(node.find(q("basedOn"))) or "", kind, node)
                if node.get(q("default")) in ("1", "true", "on"):
                    self.defaults[kind] = ident
        self.lists = Lists(self)

    def where(self, kind: str) -> str:
        """The name of a part of the document by what it's for: its styles, its settings, its
        theme. Nothing if there's none."""
        for said, target, external in relationships(self.package, self.main).values():
            if said == KINDS + kind and not external and self.package.has(target):
                return target
        usual = f"word/{'theme/theme1' if kind == 'theme' else kind}.xml"
        return usual if self.package.has(usual) else ""

    def part(self, kind: str) -> ET.Element | None:
        name = self.where(kind)
        return self.package.xml(name) if name else None

    def chain(self, ident: str) -> list[tuple[str, Style]]:
        """A style and those it's based on, the furthest first."""
        if ident not in self.chains:
            found: list[tuple[str, Style]] = []
            at, seen = ident, set[str]()
            while at in self.by_id and at not in seen:
                seen.add(at)
                found.append((at, self.by_id[at]))
                at = self.by_id[at].based
            self.chains[ident] = found[::-1]
        return self.chains[ident]

    @property
    def usual(self) -> str:
        """The style of a paragraph that names none."""
        return self.defaults.get("paragraph", "")

    def known(self, ident: str | None) -> str:
        """The style a paragraph has when it names this one."""
        return ident if ident and ident in self.by_id else self.usual

    def own(self, ident: str) -> tuple[Said, Said]:
        """What one style says itself, of paragraphs and of letters."""
        if ident not in self.said:
            node = self.by_id[ident].node
            self.said[ident] = (
                paragraph_look(node.find(q("pPr")), self.theme),
                letters(node.find(q("rPr")), self.theme),
            )
        return self.said[ident]

    def look(self, ident: str, under: Under = NOTHING) -> Look:
        """A paragraph style's look, on what the table around it says."""
        ident = self.known(ident)
        key = ident, *under.key
        if key in self.looks:
            return self.looks[key]
        paragraph = over(self.paragraph, under.paragraph)
        written = {**self.letters, **under.letters}
        for name, _ in self.chain(ident):
            said, of_letters = self.own(name)
            paragraph = self.lists.under(paragraph, said, name)
            written = {**written, **of_letters}
        found = Look(paragraph, written)
        outline = paragraph.get("outline", 9)
        found.heading = outline + 1 if outline < 6 else 0
        if ident in self.by_id:
            name = self.by_id[ident].name
            if match := re.fullmatch(r"heading (\d)", name):
                found.heading = int(match[1])
            elif name == "title":
                found.heading = 1
        self.looks[key] = found
        return found

    def letters_in(self, ident: str, under: Said) -> Said:
        """Letters with a style of their own, in a paragraph that looks like `under`."""
        if ident not in self.inked:
            said: Said = {}
            for name, _ in self.chain(ident):
                said |= self.own(name)[1]
            self.inked[ident] = said
        return styled(under, self.inked[ident])

    def named(self, ident: str) -> str:
        return self.by_id[ident].name if ident in self.by_id else ""

    def says(self, ident: str) -> list[str]:
        """What a style and those it's based on say something of: of letters with a dot before it.
        What they don't say is as the table a paragraph stands in has it."""
        found: dict[str, None] = {}
        for name, _ in self.chain(ident):
            said, of_letters = self.own(name)
            found |= dict.fromkeys([*said, *(f".{key}" for key in of_letters)])
        return list(found)

    def follows(self, ident: str) -> str:
        """The style of what's written after a paragraph of this one. After a heading comes text,
        if it doesn't say."""
        style = self.by_id.get(ident)
        said = val(style.node.find(q("next"))) if style else None
        if said in self.by_id and self.by_id[said].kind == "paragraph":
            return said
        return self.usual if self.look(ident).heading and not said else ident

    def offered(self, used: set[str]) -> list[str]:
        """The styles for paragraphs that a page shows to choose from, as Word orders them: text,
        titles, headings, and what else the document has or uses, or what follows one of those."""
        firsts = ["title", "subtitle", *(f"heading {n}" for n in range(1, 10)), "quote", LISTED]
        ranks: dict[str, int] = {self.usual: 0}  # Without any, it's how text looks that has none.
        for ident, style in self.by_id.items():
            if style.kind != "paragraph" or ident == self.usual:
                continue
            hidden = on(style.node.find(q("semiHidden"))) and not on(
                style.node.find(q("unhideWhenUsed"))
            )
            if style.name in firsts:
                ranks[ident] = 1 + firsts.index(style.name)
            elif ident in used:
                ranks[ident] = 20
            elif style.node.find(q("qFormat")) is not None and not hidden:
                ranks[ident] = 21
        for ident in list(ranks):
            ranks.setdefault(self.follows(ident), 22)
        return sorted(ranks, key=lambda ident: ranks[ident])[:OFFERED]

    def setting(self, name: str) -> ET.Element | None:
        return self.settings.find(q(name)) if self.settings is not None else None

    def wants(self, name: str) -> bool:
        """An option for documents laid out as an older Word did."""
        held = self.setting("compat")
        return bool(on(held.find(q(name)))) if held is not None else False

    def version(self) -> int:
        """Which Word a document is laid out as: 12 for 2007, 15 for 2013 and those since."""
        held = self.setting("compat")
        for one in held if held is not None else ():
            if val(one, "name") == "compatibilityMode":
                return int(number(val(one), 12))
        return 12 if self.settings is not None else 15


# Lists


@dataclass
class Level:
    kind: str = "decimal"
    text: str = ""
    start: int = 1
    then: str = "tab"  # What stands between the sign and the words: a tab, a space or nothing.
    side: str = "left"
    legal: bool = False  # Every number in it as 1, 2, 3.
    restart: int | None = None
    style: str = ""
    paragraph: Said = field(default_factory=dict)
    letters: Said = field(default_factory=dict)

    def told(self, at: int) -> dict[str, Any]:
        """What a page needs to know of it, to count on by itself."""
        found: dict[str, Any] = {"kind": self.kind, "text": self.text, "start": self.start}
        if self.kind == "bullet":
            found = {"kind": self.kind, "text": bullet(self.text, self.letters.get("font", ""), at)}
        if self.legal:
            found["legal"] = True
        if self.restart is not None:
            found["restart"] = self.restart
        if self.then != "tab":
            found["then"] = self.then
        if self.side in ("right", "end", "center"):
            found["side"] = "center" if self.side == "center" else "right"
        for key in ("left", "first"):
            if key in self.paragraph:
                found[key] = round(self.paragraph[key], 1)
        if tabs := list(listed(self.paragraph)):
            found["tabs"] = tabs
        own = {**self.letters}
        if self.kind == "bullet" and symbols(own.get("font", "")):
            own["font"] = ""
        look = look_json(own) | {key: False for key in ("b", "i") if own.get(key) is False}
        if own.get("font") == "":
            look["font"] = ""
        look.pop("u", None)
        if look:
            found["look"] = look
        return found


class Lists:
    """The signs of a document's lists, counted as Word counts them. Lists made from the same
    pattern go on counting, unless one says where it starts."""

    def __init__(self, styles: Styles, root: ET.Element | None = None) -> None:
        self.styles = styles
        self.levels: dict[str, dict[int, Level]] = {}  # By the list.
        self.pattern: dict[str, str] = {}
        self.starts: dict[str, dict[int, int]] = {}
        self.counts: dict[str, list[int | None]] = {}  # By the pattern.
        self.begun: set[str] = set()
        root = root if root is not None else styles.part("numbering")
        if root is None:
            return
        patterns = {
            node.get(q("abstractNumId")) or "": node for node in root.findall(q("abstractNum"))
        }
        named = {
            val(node.find(q("styleLink"))): ident
            for ident, node in patterns.items()
            if node.find(q("styleLink")) is not None
        }
        for node in root.findall(q("num")):
            ident = node.get(q("numId")) or ""
            pattern = val(node.find(q("abstractNumId"))) or ""
            if pattern in patterns:  # Some only name the style that has the pattern.
                pattern = named.get(val(patterns[pattern].find(q("numStyleLink"))), pattern)
            held = patterns.get(pattern)
            levels = self.read(held) if held is not None else {}
            starts: dict[int, int] = {}
            for one in node.findall(q("lvlOverride")):
                at = int(number(one.get(q("ilvl"))))
                levels |= self.read(one)
                start = val(one.find(q("startOverride")))
                if start is not None and at in levels:
                    starts[at] = levels[at].start = int(number(start, 1))
            self.levels[ident], self.starts[ident] = levels, starts
            self.pattern[ident] = pattern

    def told(self, idents: Iterable[str], fresh: dict[str, ET.Element]) -> dict[str, Any]:
        """Some of the lists, for a page that counts on in them while it's typed into: which
        pattern each counts with, where it starts, and what its levels are. Most of those are the
        same for many lists: they're said once. `fresh` are patterns to begin a new list with."""
        lists: dict[str, Any] = {}
        levels: list[list[dict[str, Any] | None]] = []

        def place(held: dict[int, Level]) -> int:
            own = [held[at].told(at) if at in held else None for at in range(LEVELS)]
            if own not in levels:
                levels.append(own)
            return levels.index(own)

        for ident in idents:
            held = self.levels.get(ident)
            if not held:
                continue
            lists[ident] = {"of": self.pattern[ident], "is": place(held)}
            if self.starts[ident]:
                lists[ident]["from"] = {
                    str(at): start for at, start in self.starts[ident].items() if at < LEVELS
                }
        begun = {kind: place(self.read(node)) for kind, node in fresh.items()}
        return {"lists": lists, "levels": levels, "fresh": begun}

    def read(self, node: ET.Element) -> dict[int, Level]:
        theme, found = self.styles.theme, {}
        for one in node.findall(q("lvl")):
            kind = one.find(q("numFmt"))
            if kind is None:  # Newer kinds come with what older programs show instead.
                kind = next(iter(one.iter(q("numFmt"))), None)
            found[int(number(one.get(q("ilvl"))))] = Level(
                kind=val(kind) or "decimal",
                text=val(one.find(q("lvlText"))) or "",
                start=int(number(val(one.find(q("start"))), 0)),
                then=val(one.find(q("suff"))) or "tab",
                side=val(one.find(q("lvlJc"))) or "left",
                legal=bool(on(one.find(q("isLgl")))),
                restart=int(number(val(one.find(q("lvlRestart"))), 0))
                if one.find(q("lvlRestart")) is not None
                else None,
                style=val(one.find(q("pStyle"))) or "",
                paragraph=paragraph_look(one.find(q("pPr")), theme),
                letters=letters(one.find(q("rPr")), theme),
            )
        return found

    def level(self, said: Said, style: str = "") -> int:
        """Which level of its list a paragraph is on. A style may leave it to the list, which
        says for which style each of its levels is."""
        if "level" in said:
            return int(said["level"])
        levels = self.levels.get(said.get("list") or "", {})
        return next((at for at, one in levels.items() if style and one.style == style), 0)

    def under(self, look: Said, said: Said, style: str = "") -> Said:
        """What a style or a paragraph says, over the look it has so far. Where it names a list,
        that one's indents come in between."""
        if said.get("list") or ("level" in said and look.get("list")):
            joined = {**look, **said}
            at = self.level(joined if "level" in said else said, style)
            held = self.levels.get(joined["list"], {}).get(at)
            if held is not None:
                look = over(look, held.paragraph)
            said = {**said, "level": at}
        return over(look, said)

    def sign(self, look: Said) -> tuple[str, Level] | None:
        """The next sign of a paragraph's list."""
        ident = look.get("list") or ""
        levels, at = self.levels.get(ident), int(look.get("level", 0))
        held = levels.get(at) if levels else None
        if levels is None or held is None:
            return ("•", Level(kind="bullet")) if ident else None
        counts = self.counts.setdefault(self.pattern[ident], [None] * LEVELS)
        if ident not in self.begun:
            self.begun.add(ident)
            for level in self.starts[ident]:
                counts[level] = None
        now = counts[at]
        counts[at] = held.start if now is None else now + 1
        for higher in range(at):
            if counts[higher] is None and higher in levels:
                counts[higher] = levels[higher].start  # Left out, but it counts as if it was there.
        for deeper in range(at + 1, LEVELS):
            restart = levels[deeper].restart if deeper in levels else None
            if restart is None or (restart and at < restart):
                counts[deeper] = None
        if held.kind == "bullet":
            return bullet(held.text, held.letters.get("font", ""), at), held
        if held.kind == "none" and "%" not in held.text:
            return held.text, held

        def shown(match: re.Match[str]) -> str:
            index = int(match[1]) - 1
            other = levels.get(index, Level())
            value = counts[index] if index < LEVELS else None
            kind = "decimal" if held.legal and other.kind != "none" else other.kind
            return counted(other.start if value is None else value, kind)

        return re.sub(r"%([1-9])", shown, held.text), held


def bullet(text: str, font: str, level: int) -> str:
    """A bullet as a sign that any font has."""
    if text and (symbols(font) or "\uf000" <= text[0] <= "\uf0ff"):
        found = signed(text[0], font or "Symbol", "")
        if found and not "\ue000" <= found[0] <= "\uf8ff":
            return found
    elif text and text.isprintable():
        return text
    return ("•", "◦", "▪")[level % 3]


SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDER = {
    "one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth",
    "nine": "ninth", "twelve": "twelfth",
}  # fmt: skip


def spelled(value: int) -> str:
    if value < 20:
        return SMALL[max(0, value)]
    if value < 100:
        tens, one = divmod(value, 10)
        return TENS[tens] + (f"-{SMALL[one]}" if one else "")
    if value < 1000:
        hundreds, rest = divmod(value, 100)
        return f"{SMALL[hundreds]} hundred" + (f" {spelled(rest)}" if rest else "")
    return str(value)


def counted(value: int, kind: str) -> str:
    """A number as a list or a page writes it."""
    if kind in ("lowerLetter", "upperLetter"):  # After z come aa, bb, cc.
        each, more = (max(value, 1) - 1) % 26, (max(value, 1) - 1) // 26
        written = chr(97 + each) * (more + 1)
        return written.upper() if kind == "upperLetter" else written
    if kind in ("lowerRoman", "upperRoman"):
        numerals = roman(max(value, 1))
        return numerals if kind == "upperRoman" else numerals.lower()
    if kind == "none":
        return ""
    if kind == "decimalZero":
        return f"{value:02d}"
    if kind == "numberInDash":
        return f"- {value} -"
    if kind == "ordinal":
        late = 10 < value % 100 < 20
        return f"{value}{'th' if late else {1: 'st', 2: 'nd', 3: 'rd'}.get(value % 10, 'th')}"
    if kind == "cardinalText":
        return spelled(value).capitalize()
    if kind == "ordinalText":
        head, dash, last = spelled(value).rpartition("-")
        tail = last.removesuffix("y") + "ieth" if last.endswith("y") else last + "th"
        return (head + dash + ORDER.get(last, tail)).capitalize()
    if kind in ("decimalEnclosedCircle", "decimalEnclosedCircleChinese") and 0 < value <= 20:
        return chr(0x2460 + value - 1)
    return str(value)


def roman(value: int) -> str:
    out = ""
    for amount, numeral in (
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
        (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    ):  # fmt: skip
        while value >= amount:
            out += numeral
            value -= amount
    return out


def listed(look: Said) -> Iterator[tuple[float, str, str]]:
    """A paragraph's own tab stops, from the left."""
    for at, (kind, leader) in sorted(look.get("tabs", {}).items()):
        if kind != "clear":
            yield at, kind, leader

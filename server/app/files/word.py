"""Word documents (.docx) in Aether's file reader: read into blocks the app draws as a page,
and edited by paragraph, keeping the rest of the document exactly as it was.

The model the app gets is paragraphs and tables, each paragraph with its look worked out
from Word's styles (headings, lists, alignment, spacing) and its runs of text with their
own (bold, italic, underline, colour, size, font, links, pictures). A paragraph holding
anything Aether can't write back faithfully (fields like page numbers, tracked changes,
text boxes, equations, footnote marks) is shown but locked.

Edits are operations on paragraphs by id: set its text and runs, insert one after another (that
looks like it, or like any other), or delete one; and on the table row a paragraph stands in:
add one after it, or delete it. A set keeps the paragraph's properties and bookmarks, and every
word that was there keeps its font, size and colour (a new one takes its neighbour's); bold,
italic, underline and strikethrough are written only where they differ from the paragraph's
style.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .ooxml import Package, damaged, relationships, serialize
from .pictures import PICTURES, ending, written
from .words import Dressed, dressed, origins

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
VML = "urn:schemas-microsoft-com:vml"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
OFFICE_DOCUMENT = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
)
IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
MAX_PARAGRAPHS = 20_000
MAX_DEPTH = 50  # Tables in tables.
EMU_PER_POINT = 12_700


def q(tag: str, ns: str = W) -> str:
    return f"{{{ns}}}{tag}"


def val(node: ET.Element | None, name: str = "val") -> str | None:
    return None if node is None else node.get(q(name))


def on(node: ET.Element | None) -> bool | None:
    """A Word on/off property: present means on, unless its value says off."""
    if node is None:
        return None
    value = node.get(q("val"))
    return value not in ("0", "false", "off", "none")


def number(value: str | None, default: float = 0) -> float:
    try:
        return float(value) if value is not None else default
    except ValueError:
        return default


HIGHLIGHT = {
    "yellow": "#fff59d",
    "green": "#b9f6ca",
    "cyan": "#b2ebf2",
    "magenta": "#f8bbd0",
    "blue": "#90caf9",
    "red": "#ef9a9a",
    "darkBlue": "#7986cb",
    "darkCyan": "#4db6ac",
    "darkGreen": "#81c784",
    "darkMagenta": "#ba68c8",
    "darkRed": "#e57373",
    "darkYellow": "#dce775",
    "darkGray": "#9e9e9e",
    "lightGray": "#e0e0e0",
    "black": "#000000",
}

# The order Word requires inside w:rPr (CT_RPr); new elements go in their place.
RPR_ORDER = [
    "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike",
    "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid", "vanish", "webHidden",
    "color", "spacing", "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
    "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout",
    "specVanish", "oMath",
]  # fmt: skip
FLAGS = {"b": ("b", "bCs"), "i": ("i", "iCs"), "s": ("strike",), "u": ("u",)}


@dataclass
class Look:
    """Run properties as far as the reader draws them."""

    b: bool = False
    i: bool = False
    u: bool = False
    s: bool = False
    color: str = ""
    size: float = 0
    font: str = ""
    hl: str = ""
    va: str = ""

    def merge(self, rpr: ET.Element | None, fonts: dict[str, str]) -> Look:
        if rpr is None:
            return self
        out = copy.copy(self)
        for key, (tag, *_) in FLAGS.items():
            if key == "u":
                node = rpr.find(q("u"))
                if node is not None:
                    out.u = val(node) not in ("none", None) or node.get(q("val")) is None
                continue
            flag = on(rpr.find(q(tag)))
            if flag is not None:
                setattr(out, key, flag)
        color = val(rpr.find(q("color")))
        if color:
            out.color = "" if color == "auto" else f"#{color}"
        size = val(rpr.find(q("sz")))
        if size:
            out.size = number(size) / 2
        fonts_node = rpr.find(q("rFonts"))
        if fonts_node is not None:
            theme = val(fonts_node, "asciiTheme") or val(fonts_node, "hAnsiTheme")
            name = val(fonts_node, "ascii") or val(fonts_node, "hAnsi")
            if name:
                out.font = name
            elif theme:
                out.font = fonts.get("major" if theme.startswith("major") else "minor", out.font)
        highlight = val(rpr.find(q("highlight")))
        if highlight:
            out.hl = HIGHLIGHT.get(highlight, "")
        shading = rpr.find(q("shd"))
        if shading is not None and val(shading, "fill") not in (None, "auto", "FFFFFF"):
            out.hl = f"#{val(shading, 'fill')}"
        vert = val(rpr.find(q("vertAlign")))
        if vert:
            out.va = {"superscript": "sup", "subscript": "sub"}.get(vert, "")
        return out


@dataclass
class Style:
    name: str = ""
    based: str = ""
    kind: str = "paragraph"
    ppr: ET.Element | None = None
    rpr: ET.Element | None = None


@dataclass
class Paragraph:
    """How a paragraph style looks, resolved down its chain."""

    look: Look = field(default_factory=Look)
    heading: int = 0
    align: str = ""
    before: float = 0
    after: float = 8
    line: float = 1.08
    left: float = 0
    first: float = 0
    num: tuple[str, int] | None = None


class Styles:
    def __init__(self, package: Package) -> None:
        self.fonts = theme_fonts(package)
        self.by_id: dict[str, Style] = {}
        self.default_paragraph = ""
        self.base_look = Look(size=11, font=self.fonts.get("minor", "Calibri"))
        self.base = Paragraph(look=self.base_look)
        self.cache: dict[str, Paragraph] = {}
        self.run_cache: dict[str, Look] = {}
        if not package.has("word/styles.xml"):
            return
        root = package.xml("word/styles.xml")
        defaults = root.find(q("docDefaults"))
        if defaults is not None:
            self.base_look = Look(size=10, font=self.fonts.get("minor", "Calibri")).merge(
                defaults.find(f"{q('rPrDefault')}/{q('rPr')}"), self.fonts
            )
            self.base = paragraph_from(
                Paragraph(look=self.base_look, after=0, line=1),
                defaults.find(f"{q('pPrDefault')}/{q('pPr')}"),
            )
        for node in root.findall(q("style")):
            ident = node.get(q("styleId")) or ""
            style = Style(
                name=(val(node.find(q("name"))) or "").lower(),
                based=val(node.find(q("basedOn"))) or "",
                kind=node.get(q("type")) or "paragraph",
                ppr=node.find(q("pPr")),
                rpr=node.find(q("rPr")),
            )
            self.by_id[ident] = style
            if style.kind == "paragraph" and node.get(q("default")) in ("1", "true", "on"):
                self.default_paragraph = ident

    def paragraph(self, ident: str) -> Paragraph:
        ident = ident or self.default_paragraph
        if ident in self.cache:
            return self.cache[ident]
        chain: list[Style] = []
        seen: set[str] = set()
        current = ident
        while current and current in self.by_id and current not in seen:
            seen.add(current)
            chain.append(self.by_id[current])
            current = self.by_id[current].based
        resolved = copy.deepcopy(self.base)
        for style in reversed(chain):
            resolved = paragraph_from(resolved, style.ppr)
            resolved.look = resolved.look.merge(style.rpr, self.fonts)
        top = chain[0] if chain else None
        if top is not None:
            match = re.fullmatch(r"heading (\d)", top.name)
            if match:
                resolved.heading = int(match.group(1))
            elif top.name == "title":
                resolved.heading = 1
            elif top.name == "subtitle" and not resolved.heading:
                resolved.heading = 0
        self.cache[ident] = resolved
        return resolved

    def run_style(self, ident: str, base: Look) -> Look:
        style = self.by_id.get(ident)
        if style is None:
            return base
        chain: list[Style] = []
        seen: set[str] = set()
        current: str = ident
        while current and current in self.by_id and current not in seen:
            seen.add(current)
            chain.append(self.by_id[current])
            current = self.by_id[current].based
        look = base
        for item in reversed(chain):
            look = look.merge(item.rpr, self.fonts)
        return look


def paragraph_from(base: Paragraph, ppr: ET.Element | None) -> Paragraph:
    if ppr is None:
        return base
    out = copy.deepcopy(base)
    align = val(ppr.find(q("jc")))
    if align:
        out.align = {
            "both": "justify",
            "start": "left",
            "end": "right",
            "distribute": "justify",
        }.get(align, align)
    spacing = ppr.find(q("spacing"))
    if spacing is not None:
        if val(spacing, "before") is not None:
            out.before = number(val(spacing, "before")) / 20
        if val(spacing, "after") is not None:
            out.after = number(val(spacing, "after")) / 20
        line = val(spacing, "line")
        if line is not None and val(spacing, "lineRule") in (None, "auto"):
            out.line = max(0.8, min(3.0, number(line) / 240))
    indent = ppr.find(q("ind"))
    if indent is not None:
        left = val(indent, "left") or val(indent, "start")
        if left is not None:
            out.left = number(left) / 20
        if val(indent, "firstLine") is not None:
            out.first = number(val(indent, "firstLine")) / 20
        if val(indent, "hanging") is not None:
            out.first = -number(val(indent, "hanging")) / 20
    outline = val(ppr.find(q("outlineLvl")))
    if outline is not None and number(outline, 9) < 6:
        out.heading = int(number(outline)) + 1
    numbering = ppr.find(q("numPr"))
    if numbering is not None:
        num_id = val(numbering.find(q("numId")))
        level = int(number(val(numbering.find(q("ilvl"))), 0))
        out.num = None if num_id in (None, "0") else (num_id or "", level)
    return out


def theme_fonts(package: Package) -> dict[str, str]:
    fonts: dict[str, str] = {}
    for name in ("word/theme/theme1.xml",):
        if not package.has(name):
            continue
        root = package.xml(name)
        for kind in ("major", "minor"):
            latin = root.find(f".//{q(kind + 'Font', A)}/{q('latin', A)}")
            if latin is not None and latin.get("typeface"):
                fonts[kind] = str(latin.get("typeface"))
    return fonts


class Numbering:
    """List markers, counted as Word counts them."""

    def __init__(self, package: Package) -> None:
        self.levels: dict[str, dict[int, tuple[str, str, int]]] = {}
        self.counts: dict[str, list[int]] = {}
        if not package.has("word/numbering.xml"):
            return
        root = package.xml("word/numbering.xml")
        abstract: dict[str, dict[int, tuple[str, str, int]]] = {}
        for node in root.findall(q("abstractNum")):
            levels: dict[int, tuple[str, str, int]] = {}
            for lvl in node.findall(q("lvl")):
                levels[int(number(lvl.get(q("ilvl"))))] = (
                    val(lvl.find(q("numFmt"))) or "decimal",
                    val(lvl.find(q("lvlText"))) or "",
                    int(number(val(lvl.find(q("start"))), 1)),
                )
            abstract[node.get(q("abstractNumId")) or ""] = levels
        for node in root.findall(q("num")):
            levels = dict(abstract.get(val(node.find(q("abstractNumId"))) or "", {}))
            for override in node.findall(q("lvlOverride")):
                level = int(number(override.get(q("ilvl"))))
                start = val(override.find(q("startOverride")))
                if start is not None and level in levels:
                    kind, text, _ = levels[level]
                    levels[level] = (kind, text, int(number(start, 1)))
            self.levels[node.get(q("numId")) or ""] = levels

    def marker(self, num: tuple[str, int]) -> str:
        num_id, level = num
        levels = self.levels.get(num_id)
        if not levels or level not in levels:
            return "•"
        counts = self.counts.setdefault(num_id, [0] * 9)
        counts[level] += 1
        for deeper in range(level + 1, 9):
            counts[deeper] = 0
        kind, text, _start = levels[level]
        if kind == "bullet":
            return bullet(text, level)
        if kind == "none":
            return ""

        def shown(match: re.Match[str]) -> str:
            index = int(match.group(1)) - 1
            fmt, _, start = levels.get(index, ("decimal", "", 1))
            return counted(max(0, counts[index] - 1) + start if index <= level else start, fmt)

        return re.sub(r"%(\d)", shown, text) or counted(counts[level], kind)


def bullet(text: str, level: int) -> str:
    if text and text.isprintable() and not ("" <= text[0] <= ""):
        return text
    return ("•", "◦", "▪")[level % 3]


def counted(value: int, fmt: str) -> str:
    if fmt in ("lowerLetter", "upperLetter"):
        letters = ""
        n = max(value, 1)
        while n:
            n, rest = divmod(n - 1, 26)
            letters = chr(97 + rest) + letters
        return letters.upper() if fmt == "upperLetter" else letters
    if fmt in ("lowerRoman", "upperRoman"):
        numerals = roman(max(value, 1))
        return numerals if fmt == "upperRoman" else numerals.lower()
    return str(value)


def roman(value: int) -> str:
    out = ""
    for amount, letters in (
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
        (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    ):  # fmt: skip
        while value >= amount:
            out += letters
            value -= amount
    return out


LOCKING = {
    q("fldChar"), q("instrText"), q("fldSimple"), q("footnoteReference"),
    q("endnoteReference"), q("commentReference"), q("object"), q("pict"), q("sym"),
    q("ruby"), q("ptab"), q("del"), q("ins"), q("moveFrom"), q("moveTo"), q("smartTag"),
    q("customXml"), q("sdt"), q("drawing"), q("oMath", M), q("oMathPara", M),
    q("separator"), q("continuationSeparator"), q("dayShort"), q("monthShort"),
    q("yearShort"), q("dayLong"), q("monthLong"), q("yearLong"), q("pgNum"),
    q("contentPart"), q("subDoc"),
}  # fmt: skip
SKIPPED = {
    q("pPr"), q("proofErr"), q("bookmarkStart"), q("bookmarkEnd"), q("permStart"),
    q("permEnd"), q("commentRangeStart"), q("commentRangeEnd"), q("lastRenderedPageBreak"),
}  # fmt: skip


# What marks a stretch of a paragraph (bookmarks, comments, permissions) keeps marking it.
OPENING = {q("bookmarkStart"), q("commentRangeStart"), q("permStart")}
CLOSING = {q("bookmarkEnd"), q("commentRangeEnd"), q("permEnd")}
SPECIAL = {q("tab"): "\t", q("br"): "\n", q("cr"): "\n", q("noBreakHyphen"): "\u2011"}


class Word:
    """One Word document, read for the reader and edited by paragraph."""

    def __init__(self, data: bytes) -> None:
        self.package = Package(data, "Word document")
        self.part = main_part(self.package)
        self.raw = self.package.read(self.part)
        try:
            self.root = ET.fromstring(self.raw)
        except ET.ParseError:
            raise damaged("Word document") from None
        body = self.root.find(q("body"))
        if body is None:
            raise damaged("Word document")
        self.body = body
        self.rels = relationships(self.package, self.part)
        self.styles = Styles(self.package)
        self.numbering = Numbering(self.package)
        self.paragraphs: dict[str, ET.Element] = {}
        self.names: dict[ET.Element, str] = {}  # The same, the other way round.
        self.parents: dict[ET.Element, ET.Element] = {}

    # Reading

    def model(self) -> dict[str, Any]:
        self.index()
        blocks = self.blocks(self.body)
        return {
            "kind": "word",
            "page": self.page(),
            "base": {"font": self.styles.base_look.font, "size": self.styles.base_look.size},
            "blocks": blocks,
        }

    def index(self) -> None:
        self.paragraphs.clear()
        self.parents = {child: parent for parent in self.root.iter() for child in parent}
        count = 0
        for node in self.walk(self.body):
            self.paragraphs[f"p{count}"] = node
            count += 1
            if count > MAX_PARAGRAPHS:
                raise AppError("file_too_large", "This document is too long to open here.", 413)
        self.names = {node: ident for ident, node in self.paragraphs.items()}

    def walk(self, container: ET.Element, depth: int = 0) -> list[ET.Element]:
        """The paragraphs the reader shows, in order: the body's, and those in tables and
        content controls."""
        found: list[ET.Element] = []
        if depth > MAX_DEPTH:
            raise AppError("file_too_large", "The tables in this document go too deep.", 413)
        for child in container:
            if child.tag == q("p"):
                found.append(child)
            elif child.tag == q("tbl"):
                for row in child.findall(q("tr")):
                    for cell in row.findall(q("tc")):
                        found.extend(self.walk(cell, depth + 1))
            elif child.tag == q("sdt"):
                content = child.find(q("sdtContent"))
                if content is not None:
                    found.extend(self.walk(content, depth + 1))
        return found

    def blocks(self, container: ET.Element) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for child in container:
            if child.tag == q("p"):
                out.append(self.paragraph(child, self.names[child]))
            elif child.tag == q("tbl"):
                out.append(self.table(child))
            elif child.tag == q("sdt"):
                content = child.find(q("sdtContent"))
                if content is not None:
                    out.extend(self.blocks(content))
        return out

    def table(self, node: ET.Element) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        grid = [
            number(val(col, "w")) / 20 for col in node.findall(f"{q('tblGrid')}/{q('gridCol')}")
        ]
        for row in node.findall(q("tr")):
            cells: list[dict[str, Any]] = []
            for cell in row.findall(q("tc")):
                props = cell.find(q("tcPr"))
                span = int(number(val(props.find(q("gridSpan")) if props is not None else None), 1))
                merge = props.find(q("vMerge")) if props is not None else None
                fill = val(props.find(q("shd")) if props is not None else None, "fill")
                cells.append(
                    {
                        "span": max(1, span),
                        "merged": merge is not None and val(merge) != "restart",
                        "fill": f"#{fill}" if fill and fill not in ("auto",) else "",
                        "blocks": self.blocks(cell),
                    }
                )
            header = row.find(f"{q('trPr')}/{q('tblHeader')}")
            rows.append({"cells": cells, "header": on(header) is True})
        return {"type": "table", "widths": grid, "rows": rows}

    def paragraph(self, node: ET.Element, ident: str) -> dict[str, Any]:
        ppr = node.find(q("pPr"))
        style_id = val(ppr.find(q("pStyle")) if ppr is not None else None) or ""
        style = paragraph_from(self.styles.paragraph(style_id), ppr)
        look = style.look.merge(ppr.find(q("rPr")) if ppr is not None else None, self.styles.fonts)
        runs: list[dict[str, Any]] = []
        locked = self.collect(node, style.look, runs, None)
        marker = ""
        if style.num is not None:
            marker = self.numbering.marker(style.num)
        return {
            "type": "p",
            "id": ident,
            "heading": style.heading,
            "align": style.align,
            "before": round(style.before, 1),
            "after": round(style.after, 1),
            "line": round(style.line, 2),
            "left": round(style.left, 1),
            "first": round(style.first, 1),
            "marker": marker,
            "level": style.num[1] if style.num else 0,
            "look": look_json(look),
            "runs": merged(runs),
            "locked": locked,
        }

    def collect(
        self,
        container: ET.Element,
        base: Look,
        runs: list[dict[str, Any]],
        link: dict[str, str] | None,
    ) -> bool:
        """Runs of text in a paragraph (or a hyperlink in one), and whether anything there
        can't be written back as it was."""
        locked = False
        for child in container:
            tag = child.tag
            if tag in SKIPPED:
                continue
            if tag == q("r"):
                locked |= self.run(child, base, runs, link)
            elif tag == q("hyperlink"):
                rid = child.get(q("id", R)) or ""
                anchor = child.get(q("anchor")) or ""
                target = self.rels.get(rid, ("", "", False))
                href = target[1] if target[2] else ""
                found = {
                    "href": href or (f"#{anchor}" if anchor else ""),
                    "rid": rid,
                    "anchor": anchor,
                }
                locked |= self.collect(child, base, runs, found)
            elif tag in (q("ins"), q("smartTag"), q("customXml"), q("fldSimple")):
                locked = True
                self.collect(child, base, runs, link)
            elif tag == q("sdt"):
                locked = True
                content = child.find(q("sdtContent"))
                if content is not None:
                    self.collect(content, base, runs, link)
            elif tag in (q("oMath", M), q("oMathPara", M)):
                locked = True
                runs.append({"text": "[equation]", "i": True})
            elif tag == q("del") or tag == q("moveFrom"):
                locked = True
            else:
                locked = True
        return locked

    def run(
        self,
        node: ET.Element,
        base: Look,
        runs: list[dict[str, Any]],
        link: dict[str, str] | None,
    ) -> bool:
        rpr = node.find(q("rPr"))
        look = base
        rstyle = val(rpr.find(q("rStyle")) if rpr is not None else None)
        if rstyle:
            look = self.styles.run_style(rstyle, look)
        look = look.merge(rpr, self.styles.fonts)
        if rpr is not None and on(rpr.find(q("vanish"))):
            return True  # Hidden text: kept, not shown, not editable around.
        locked = False
        text = ""

        def flush() -> None:
            nonlocal text
            if text:
                item: dict[str, Any] = {"text": text, **look_json(look)}
                if link:
                    item["link"] = link["href"]
                    if link["rid"]:
                        item["rid"] = link["rid"]
                    if link["anchor"]:
                        item["anchor"] = link["anchor"]
                runs.append(item)
                text = ""

        for child in node:
            tag = child.tag
            if tag == q("rPr") or tag == q("lastRenderedPageBreak"):
                continue
            if tag == q("t"):
                text += child.text or ""
            elif tag == q("tab"):
                text += "\t"
            elif tag in (q("br"), q("cr")):
                text += "\n"
            elif tag == q("noBreakHyphen"):
                text += "‑"
            elif tag == q("softHyphen"):
                continue
            elif tag in (q("drawing"), q("object"), q("pict")):
                flush()
                picture = self.picture(child) if tag == q("drawing") else self.legacy(child)
                if picture or tag != q("pict"):
                    runs.append(picture if picture else {"text": "[picture]", "i": True})
                locked = True
            elif tag in LOCKING:
                locked = True
            else:
                locked = True
        flush()
        return locked

    def picture(self, drawing: ET.Element) -> dict[str, Any] | None:
        blip = drawing.find(f".//{q('blip', A)}")
        extent = drawing.find(f".//{q('extent', WP)}")
        if blip is None:
            return None
        width = number(extent.get("cx") if extent is not None else None) / EMU_PER_POINT
        height = number(extent.get("cy") if extent is not None else None) / EMU_PER_POINT
        return self.placed(blip.get(q("embed", R)) or "", width, height)

    def legacy(self, node: ET.Element) -> dict[str, Any] | None:
        """An object from another program by the picture it left, or an old kind of picture."""
        for shape in node.iter(f"{{{VML}}}shape"):
            held = shape.find(f"{{{VML}}}imagedata")
            if held is not None:
                sizes = [
                    float(found[1]) * {"in": 72, "px": 0.75}.get(found[2], 1)
                    if (
                        found := re.search(
                            rf"\b{side}:([\d.]+)(pt|in|px)", shape.get("style") or ""
                        )
                    )
                    else 0.0
                    for side in ("width", "height")
                ]
                return self.placed(held.get(q("id", R)) or "", *sizes)
        return None

    def placed(self, rid: str, width: float, height: float) -> dict[str, Any] | None:
        kind, target, external = self.rels.get(rid, ("", "", True))
        if external or kind != IMAGE:
            return None
        return {
            "image": "" if written(self.package, target) is None else target,
            "width": round(width, 1),
            "height": round(height, 1),
        }

    def page(self) -> dict[str, float]:
        section = self.body.find(q("sectPr"))
        size = section.find(q("pgSz")) if section is not None else None
        margins = section.find(q("pgMar")) if section is not None else None
        return {
            "width": round(number(val(size, "w"), 12240) / 20, 1),
            "height": round(number(val(size, "h"), 15840) / 20, 1),
            "top": round(number(val(margins, "top"), 1440) / 20, 1),
            "right": round(number(val(margins, "right"), 1440) / 20, 1),
            "bottom": round(number(val(margins, "bottom"), 1440) / 20, 1),
            "left": round(number(val(margins, "left"), 1440) / 20, 1),
        }

    def image(self, name: str) -> bytes:
        """A picture of the document, by its part name, if the document shows it."""
        if not name.startswith("word/media/") or ending(name) not in PICTURES:
            raise AppError("not_found", "That picture isn't in this document.", 404)
        try:
            return self.package.read(name)
        except KeyError:
            raise AppError("not_found", "That picture isn't in this document.", 404) from None

    # Editing

    def apply(self, ops: list[dict[str, Any]]) -> bytes:
        self.index()
        made: dict[str, ET.Element] = {}

        def find(ident: str) -> ET.Element:
            node = made.get(ident)
            if node is None:
                node = self.paragraphs.get(ident)
            if node is None:
                raise AppError("file_changed", "The document changed since it was opened.", 409)
            return node

        for op in ops:
            kind = op.get("op")
            if kind == "set":
                node = find(str(op.get("id")))
                if not self.editable(node):
                    raise AppError("paragraph_locked", "That paragraph can't be edited here.", 422)
                self.write(node, op.get("runs") or [])
            elif kind == "insert":
                before = op.get("before")
                anchor = find(str(before if before else op.get("after")))
                parent = self.parents.get(anchor)
                if parent is None:
                    raise damaged("Word document")
                model = find(str(op["like"])) if op.get("like") else anchor
                fresh = self.another(model, whole=bool(op.get("like")))
                self.write(fresh, op.get("runs") or [], main_run_props(model))
                parent.insert(list(parent).index(anchor) + (0 if before else 1), fresh)
                self.parents[fresh] = parent
                made[str(op.get("id"))] = fresh
            elif kind == "add_row":
                made[str(op.get("id"))] = self.add_row(
                    find(str(op.get("after"))), op.get("cells") or []
                )
            elif kind == "delete_row":
                self.delete_row(find(str(op.get("id"))))
            elif kind == "delete":
                node = find(str(op.get("id")))
                parent = self.parents.get(node)
                if parent is None:
                    continue
                if node.find(f"{q('pPr')}/{q('sectPr')}") is not None:
                    raise AppError("paragraph_locked", "That paragraph can't be removed.", 422)
                siblings = [c for c in parent if c.tag == q("p")]
                if parent.tag == q("tc") and len(siblings) <= 1:
                    self.write(node, [])
                else:
                    parent.remove(node)
            else:
                raise AppError("bad_input", "That edit isn't one Aether knows.", 422)
        self.package.put(self.part, serialize(self.raw, self.root))
        return self.package.save()

    def another(self, model: ET.Element, whole: bool) -> ET.Element:
        """A new, empty paragraph with a paragraph's properties. After a heading comes text,
        unless it's to look like the heading (`whole`)."""
        fresh = ET.Element(q("p"))
        ppr = model.find(q("pPr"))
        if ppr is not None:
            kept = copy.deepcopy(ppr)
            style = kept.find(q("pStyle"))
            gone = kept.findall(q("sectPr"))
            if not whole:
                gone += kept.findall(q("outlineLvl"))
                if style is not None and self.styles.paragraph(val(style) or "").heading:
                    gone.append(style)
            for child in gone:
                kept.remove(child)
            fresh.append(kept)
        return fresh

    def row_of(self, node: ET.Element) -> tuple[ET.Element, ET.Element]:
        """The table a paragraph stands in, and its row there."""
        at: ET.Element | None = node
        while at is not None and at.tag != q("tr"):
            at = self.parents.get(at)
        table = self.parents.get(at) if at is not None else None
        if at is None or table is None or table.tag != q("tbl"):
            raise AppError("bad_input", "That isn't in a table.", 422)
        if at.find(f"{q('tc')}/{q('tcPr')}/{q('vMerge')}") is not None:
            raise AppError(
                "paragraph_locked", "Rows with merged cells can only be changed in Word.", 422
            )
        return table, at

    def add_row(self, node: ET.Element, cells: list[list[dict[str, Any]]]) -> ET.Element:
        """A row after the one a paragraph stands in, which it looks like; after the header it
        looks like the row below."""
        table, row = self.row_of(node)
        rows = table.findall(q("tr"))
        at = rows.index(row)
        header = on(row.find(f"{q('trPr')}/{q('tblHeader')}")) or at == 0
        model = rows[at + 1] if header and len(rows) > at + 1 else row
        self.row_of(next(model.iter(q("p"))))
        fresh = copy.deepcopy(model)
        for gone in fresh.findall(q("trPr")):
            for mark in gone.findall(q("tblHeader")):
                gone.remove(mark)
        places = fresh.findall(q("tc"))
        if len(cells) > len(places):
            raise AppError("bad_input", f"That table has {len(places)} columns.", 422)
        for index, cell in enumerate(places):
            first = next(iter(cell.findall(q("p"))), None)
            if first is None:
                first = ET.SubElement(cell, q("p"))
            base = main_run_props(first)
            for child in list(cell):
                if child is not first and child.tag != q("tcPr"):
                    cell.remove(child)
            for child in list(first):
                if child.tag != q("pPr"):
                    first.remove(child)
            self.write(first, cells[index] if index < len(cells) else [], base)
        for part in fresh.iter():
            for name in [n for n in part.attrib if n.endswith(("}paraId", "}textId"))]:
                del part.attrib[name]  # Word wants these to be unlike any other.
        table.insert(list(table).index(row) + 1, fresh)
        self.parents[fresh] = table
        self.parents.update({child: parent for parent in fresh.iter() for child in parent})
        return next(fresh.iter(q("p")))

    def delete_row(self, node: ET.Element) -> None:
        table, row = self.row_of(node)
        if len(table.findall(q("tr"))) > 1:
            table.remove(row)
            return
        holder = self.parents.get(table)
        if holder is not None:
            holder.remove(table)

    def editable(self, node: ET.Element) -> bool:
        runs: list[dict[str, Any]] = []
        return not self.collect(node, Look(), runs, None)

    def write(
        self, node: ET.Element, runs: list[dict[str, Any]], base: ET.Element | None = None
    ) -> None:
        """Replace a paragraph's runs, keeping its properties and bookmarks, and the look of
        every word that was there."""
        ppr = node.find(q("pPr"))
        style_id = val(ppr.find(q("pStyle")) if ppr is not None else None) or ""
        style_look = self.styles.paragraph(style_id).look
        there = looks(node)
        if base is None:
            base = first_run_props(node)
        link_props: dict[str, ET.Element | None] = {}
        for link in node.findall(q("hyperlink")):
            first = link.find(q("r"))
            link_props[link_key(link)] = first.find(q("rPr")) if first is not None else None
        starts = [c for c in node if c.tag in OPENING]
        ends = [c for c in node if c.tag in CLOSING]
        for child in list(node):
            if child.tag != q("pPr"):
                node.remove(child)
        for mark in starts:
            node.append(mark)
        group: ET.Element | None = None
        group_key = ""
        wanted = [(str(item.get("text") or "")[:20_000], item) for item in runs[:2000]]
        was = origins("".join(char for char, _, _ in there), "".join(text for text, _ in wanted))
        at = 0
        for text, item in wanted:
            key = str(item.get("rid") or item.get("anchor") or "")
            plain = link_props.get(key, base) if key else base
            for piece, props in dressed(text, was[at : at + len(text)], there, key, plain):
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
        for mark in ends:
            node.append(mark)

    def run_props(self, base: ET.Element | None, style: Look, item: dict[str, Any]) -> ET.Element:
        rpr = copy.deepcopy(base) if base is not None else ET.Element(q("rPr"))
        rstyle = val(rpr.find(q("rStyle")))
        effective = self.styles.run_style(rstyle, style) if rstyle else style
        for key, tags in FLAGS.items():
            for tag in tags:
                for found in rpr.findall(q(tag)):
                    rpr.remove(found)
            want = bool(item.get(key))
            if want == bool(getattr(effective, key)):
                continue
            for tag in tags[:1]:
                element = ET.Element(q(tag))
                if key == "u":
                    element.set(q("val"), "single" if want else "none")
                elif not want:
                    element.set(q("val"), "0")
                place(rpr, element)
        return rpr


def link_key(link: ET.Element) -> str:
    return link.get(q("id", R)) or link.get(q("anchor")) or ""


def looks(paragraph: ET.Element) -> list[Dressed]:
    """Every character of a paragraph's text with the properties of the run it's in."""
    found: list[Dressed] = []
    for child in paragraph:
        link = child.tag == q("hyperlink")
        for run in child if link else [child]:
            if run.tag != q("r"):
                continue
            props = run.find(q("rPr"))
            for part in run:
                text = part.text or "" if part.tag == q("t") else SPECIAL.get(part.tag, "")
                found.extend((char, props, link_key(child) if link else "") for char in text)
    return found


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
        for tag in ("ins", "del", "moveFrom", "moveTo", "rPrChange"):
            for found in kept.findall(q(tag)):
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


def place(rpr: ET.Element, element: ET.Element) -> None:
    """Insert a property where Word's schema wants it."""
    name = element.tag.split("}")[-1]
    rank = RPR_ORDER.index(name) if name in RPR_ORDER else len(RPR_ORDER)
    for index, child in enumerate(list(rpr)):
        other = child.tag.split("}")[-1]
        if (RPR_ORDER.index(other) if other in RPR_ORDER else len(RPR_ORDER)) > rank:
            rpr.insert(index, element)
            return
    rpr.append(element)


def add_text(run: ET.Element, text: str) -> None:
    """Text into a run: tabs and line breaks as Word's own elements."""
    piece = ""

    def flush() -> None:
        nonlocal piece
        if piece:
            node = ET.SubElement(run, q("t"))
            node.text = piece
            if piece != piece.strip():
                node.set(XML_SPACE, "preserve")
            piece = ""

    for char in text:
        if char == "\t":
            flush()
            ET.SubElement(run, q("tab"))
        elif char == "\n":
            flush()
            ET.SubElement(run, q("br"))
        elif char.isprintable() or char == "‑":
            piece += char
    flush()


def look_json(look: Look) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in ("b", "i", "u", "s"):
        if getattr(look, key):
            out[key] = True
    if look.color:
        out["color"] = look.color
    if look.size:
        out["size"] = look.size
    if look.font:
        out["font"] = look.font
    if look.hl:
        out["hl"] = look.hl
    if look.va:
        out["va"] = look.va
    return out


def merged(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Neighbouring runs that look the same, as one (Word splits text for spelling marks)."""
    out: list[dict[str, Any]] = []
    for run in runs:
        if (
            out
            and "text" in run
            and "text" in out[-1]
            and "image" not in run
            and "image" not in out[-1]
            and {k: v for k, v in run.items() if k != "text"}
            == {k: v for k, v in out[-1].items() if k != "text"}
        ):
            out[-1] = {**out[-1], "text": out[-1]["text"] + run["text"]}
        else:
            out.append(run)
    return out


def main_part(package: Package) -> str:
    for kind, target, _ in relationships(package, "").values():
        if kind == OFFICE_DOCUMENT:
            return target
    if package.has("word/document.xml"):
        return "word/document.xml"
    raise damaged("Word document")

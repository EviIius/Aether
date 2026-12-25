"""Write a Word document (.docx) from Markdown, with no dependencies.

The package is what Word, Pages, LibreOffice and Google Docs all open: the document, its
styles, list numbering, settings, footer, link relationships and document properties.

The look is that of Jake's meeting notes (December 2026), for every Word file Aether makes:
Calibri 11 pt; a navy title over a blue subtitle with a blue rule; navy and blue headings;
tables with a navy header row and every other row tinted; boxed callouts (`> [!NOTE] Title`) in
amber, red, blue or green; drafted flows (```flow blocks) drawn as native Word shapes with
"Figure N." captions; and a footer with the title and the page number. Notes open with
"Meeting Notes" over their own title, their tables have a bold first column, and their footer
gives the meeting and its day.

Styles are real Word styles, so headings show in Word's navigation pane.
"""

from __future__ import annotations

import re
import threading
from datetime import UTC, datetime

from . import flows
from .days import dated
from .markdown import (
    Block,
    Callout,
    Code,
    Heading,
    ListBlock,
    Paragraph,
    Rule,
    Run,
    Table,
    first_heading,
    parse,
    plain,
)
from .package import (
    APP,
    DECLARATION,
    OFFICE,
    OPEN_XML,
    content_types,
    core,
    package,
    relationship,
    relationships,
    root_relationships,
    text,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
WPG = "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
WORD = f"{OPEN_XML}.wordprocessingml"
MIME = f"{WORD}.document"

FONT = "Calibri"
MONO = "Consolas"
TEXT_WIDTH = 9360  # Twips: 6.5 inches between 1-inch margins on US Letter.
BULLETS = ["•", "◦", "▪"]
ORDERED = ["decimal", "lowerLetter", "lowerRoman"]
NAVY, BLUE, GREY_TEXT = "1F3864", "2E75B6", "595959"
LINE = "BFBFBF"  # Table lines.
TINT = "F2F6FB"  # Every other row.
TEXT_STYLE = chr(0xFE0E)
EMU = 12700  # Per point.

# Fill, border, solid (headers), dark words: the template's figure palette.
TONES = {
    "blue": ("DEEAF6", "2E75B6", "2E75B6", NAVY),
    "green": ("E2EFDA", "548235", "548235", "375623"),
    "purple": ("E4DFEC", "7030A0", "7030A0", "4B1F6F"),
    "amber": ("FFF2CC", "BF9000", "7F6000", "7F6000"),
    "red": ("FBE4E4", "C00000", "C00000", "C00000"),
    "grey": ("F2F2F2", "7F7F7F", "595959", "404040"),
    "navy": ("DEEAF6", NAVY, NAVY, NAVY),
}
# Callouts: fill, border, title.
CALLOUTS = {
    "note": ("FFF2CC", "BF8F00", "7F6000"),
    "warning": ("FBE4E4", "C00000", "C00000"),
    "caution": ("FBE4E4", "C00000", "C00000"),
    "important": ("DEEAF6", BLUE, NAVY),
    "tip": ("E2EFDA", "548235", "375623"),
}


KEEP_ROWS = 15  # Tables up to this many rows, header included, never break across pages.
CHAR, PADDING = 110, 280  # Twips: a wide Calibri 10 pt character; a cell's side margins.


def column_widths(columns: list[list[str]], total: int = TEXT_WIDTH) -> list[int]:
    """Column widths in twips: each wide enough for its longest word, so no word breaks
    mid-way ("Committe-e"), and none under 12% of the page; the rest of the width goes to
    the columns with the most words."""
    need = [max([len(text) for text in column] + [3]) for column in columns]
    floor = [
        max(int(total * 0.12), max([len(w) for t in column for w in t.split()] + [1]) * CHAR)
        + PADDING
        for column in columns
    ]
    if sum(floor) >= total:  # Too many long words: share the page by need, words or not.
        floor = [int(total * n / sum(need)) for n in need]
    widths = [0] * len(columns)
    free, room = list(range(len(columns))), total
    while free:
        weight = sum(need[c] for c in free)
        short = [c for c in free if room * need[c] / weight < floor[c]]
        if not short:
            for c in free:
                widths[c] = int(room * need[c] / weight)
            break
        for c in short:
            widths[c] = floor[c]
            room -= floor[c]
            free.remove(c)
    widths[-1] += total - sum(widths)
    return widths


class Writer:
    def __init__(self, notes: bool = False) -> None:
        self.notes = notes
        self.links: dict[str, str] = {}
        # Each run of numbered items gets its own list (numId 2, 3, …) so numbering restarts
        # where Markdown's would: numId -> (level, first number). numId 1 is every bullet.
        self.starts: dict[int, tuple[int, int]] = {}
        self.figures = 0
        self.media: list[tuple[str, str, bytes]] = []  # Figure pictures: (name, rId, PNG).
        self.ids = 0  # Drawing ids, unique in the document.
        self.shift = 0  # How far section headings move up: "##" sections become Heading 1.

    def next_id(self) -> int:
        self.ids += 1
        return self.ids

    def link_id(self, url: str) -> str:
        if url not in self.links:
            self.links[url] = f"rIdL{len(self.links) + 1}"
        return self.links[url]

    def runs(self, runs: list[Run], extra: str = "") -> str:
        out = []
        for run in runs:
            props = ""
            if run.code:
                props += '<w:rStyle w:val="CodeChar"/>'
            elif run.link:
                props += '<w:rStyle w:val="Hyperlink"/>'
            if run.bold:
                props += "<w:b/><w:bCs/>"
            if run.italic:
                props += "<w:i/><w:iCs/>"
            if run.strike:
                props += "<w:strike/>"
            props += extra
            pieces = []
            for i, line in enumerate(run.text.split("\n")):
                if i:
                    pieces.append("<w:br/>")
                for j, chunk in enumerate(line.split("\t")):
                    if j:
                        pieces.append("<w:tab/>")
                    if chunk:
                        pieces.append(f'<w:t xml:space="preserve">{text(chunk)}</w:t>')
            styled = f"<w:rPr>{props}</w:rPr>" if props else ""
            body = f"<w:r>{styled}{''.join(pieces)}</w:r>"
            if run.link:
                body = f'<w:hyperlink r:id="{self.link_id(run.link)}">{body}</w:hyperlink>'
            out.append(body)
        return "".join(out)

    def paragraph(self, runs: list[Run], style: str = "", props: str = "", extra: str = "") -> str:
        named = f'<w:pStyle w:val="{style}"/>' if style else ""
        settings = f"<w:pPr>{named}{props}</w:pPr>" if named or props else ""
        return f"<w:p>{settings}{self.runs(runs, extra)}</w:p>"

    def heading_style(self, level: int) -> str:
        return f"Heading{max(1, min(level - self.shift, 4))}"

    def block(self, block: Block, small: bool = False) -> str:
        if isinstance(block, Heading):
            return self.paragraph(block.runs, self.heading_style(block.level))
        if isinstance(block, Paragraph):
            if block.quote:
                return self.paragraph(block.runs, "Quote")
            return self.paragraph(block.runs, "CalloutText" if small else "")
        if isinstance(block, ListBlock):
            return self.bullets(block)
        if isinstance(block, Table):
            return self.table(block)
        if isinstance(block, Callout):
            return self.callout(block)
        if isinstance(block, Code):
            if block.language.lower() == "flow":
                flow = flows.parse(block.text)
                if flow is not None:
                    return self.figure(flow)
            lines = "".join(
                self.paragraph([Run(line)] if line else [], "Code")
                for line in block.text.split("\n")
            )
            return lines + self.paragraph([], "CodeEnd")
        assert isinstance(block, Rule)
        return self.paragraph([], "Rule")

    def bullets(self, block: ListBlock) -> str:
        running: dict[int, int] = {}  # Level -> the numbered list open at that level.
        out = []
        for item in block.items:
            level = min(item.level, 8)
            for deeper in [k for k in running if k > level]:
                del running[deeper]  # A shallower item ends the lists nested under it.
            runs = item.runs
            if item.checked is not None:
                # Text presentation, so no renderer swaps in a colour emoji.
                runs = [Run(("☑" if item.checked else "☐") + TEXT_STYLE + " "), *runs]
            if item.ordered:
                if level not in running:
                    running[level] = len(self.starts) + 2
                    self.starts[running[level]] = (level, item.number)
                number = running[level]
            else:
                running.pop(level, None)
                number = 1
            numbered = f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{number}"/></w:numPr>'
            out.append(self.paragraph(runs, "ListParagraph", numbered))
        return "".join(out)

    def table(self, block: Table) -> str:
        count = max(1, len(block.header))
        rows = [block.header, *block.rows]
        widths = column_widths(
            [[plain(row[c]) for row in rows if c < len(row)] for c in range(count)]
        )
        # A short table stays on one page with the heading above it (headings keep with the
        # next paragraph); a long one may break between rows, repeating its header row.
        together = len(rows) <= KEEP_ROWS
        # What the rows are about stands out; an action is a sentence, so it doesn't.
        first = plain(block.header[0]).strip().casefold()
        key_column = (count == 2 and first == "item") or (
            self.notes and count > 1 and not first.startswith("action")
        )
        edge = "".join(
            f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="{LINE}"/>'
            for side in ("top", "left", "bottom", "right")
        )
        out = []
        for index, row in enumerate(rows):
            header = index == 0
            cells = []
            for column, value in enumerate(row):
                align = block.align[column] if column < len(block.align) else None
                justify = f'<w:jc w:val="{align}"/>' if align else ""
                if together and index < len(rows) - 1:
                    justify = "<w:keepNext/>" + justify
                fill = NAVY if header else "" if index % 2 else TINT
                shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
                bold = header or (key_column and column == 0)
                runs = [
                    Run(r.text, bold or r.bold, r.italic, r.strike, r.code, r.link) for r in value
                ]
                color = '<w:color w:val="FFFFFF"/>' if header else ""
                cells.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{widths[column]}" w:type="dxa"/>'
                    f"<w:tcBorders>{edge}</w:tcBorders>{shade}</w:tcPr>"
                    f"{self.paragraph(runs, 'TableText', justify, color)}</w:tc>"
                )
            head = "<w:cantSplit/><w:tblHeader/>" if header else "<w:cantSplit/>"
            out.append(f"<w:tr><w:trPr>{head}</w:trPr>{''.join(cells)}</w:tr>")
        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
        margins = "".join(
            f'<w:{side} w:w="{size}" w:type="dxa"/>'
            for side, size in (("top", 80), ("left", 110), ("bottom", 80), ("right", 110))
        )
        return (
            f'<w:tbl><w:tblPr><w:tblW w:w="{TEXT_WIDTH}" w:type="dxa"/>'
            '<w:tblLayout w:type="fixed"/>'
            f"<w:tblCellMar>{margins}</w:tblCellMar>"
            '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="0" '
            'w:lastColumn="0" w:noHBand="1" w:noVBand="1"/></w:tblPr>'
            f"<w:tblGrid>{grid}</w:tblGrid>{''.join(out)}</w:tbl>"
            + self.paragraph([], "AfterTable")
        )

    def callout(self, block: Callout) -> str:
        fill, border, title = CALLOUTS.get(block.kind, CALLOUTS["note"])
        edge = "".join(
            f'<w:{side} w:val="single" w:sz="12" w:space="0" w:color="{border}"/>'
            for side in ("top", "left", "bottom", "right")
        )
        margins = "".join(
            f'<w:{side} w:w="{size}" w:type="dxa"/>'
            for side, size in (("top", 140), ("left", 180), ("bottom", 140), ("right", 180))
        )
        heading = self.paragraph(
            [Run(block.title, bold=True)],
            "CalloutTitle",
            extra=f'<w:color w:val="{title}"/>',
        )
        inside = "".join(self.block(b, small=True) for b in block.blocks) or self.paragraph([])
        return (
            f'<w:tbl><w:tblPr><w:tblW w:w="{TEXT_WIDTH}" w:type="dxa"/>'
            '<w:tblLayout w:type="fixed"/></w:tblPr>'
            f'<w:tblGrid><w:gridCol w:w="{TEXT_WIDTH}"/></w:tblGrid>'
            f'<w:tr><w:trPr><w:cantSplit/></w:trPr><w:tc><w:tcPr><w:tcW w:w="{TEXT_WIDTH}" '
            f'w:type="dxa"/><w:tcBorders>{edge}</w:tcBorders>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/><w:tcMar>{margins}</w:tcMar>'
            f"</w:tcPr>{heading}{inside}</w:tc></w:tr></w:tbl>" + self.paragraph([], "AfterTable")
        )

    def figure(self, flow: flows.Flow) -> str:
        """A drafted flow as a picture in the template's style (its title drawn inside it),
        with a caption; as native Word shapes when the picture can't be drawn."""
        self.figures += 1
        caption = flows.default_caption(flow)
        summary = "; ".join(
            filter(None, [flow.center, flow.top, *(i.text for i in flow.items), flow.bottom])
        )
        alt = text(f"Figure {self.figures}. {flow.title or caption}. {summary}"[:600])
        from . import figures  # Matplotlib loads only when a document has a figure.

        drawn = figures.png(flow)
        if drawn is not None:
            data, height = drawn
            name, rid = f"figure{self.figures}.png", f"rIdFig{self.figures}"
            self.media.append((name, rid, data))
            return self.picture(name, rid, height, alt) + self.paragraph(
                [Run(f"Figure {self.figures}. {caption}")], "Caption"
            )
        parts, height = flows.layout(flow)
        out = ""
        if flow.title and flow.title.strip() != caption.strip():
            out += self.paragraph([Run(flow.title)], "FigureTitle")
        margin = 3.0  # Room for borders at the edges.
        total_w, total_h = emu(flows.WIDTH + 2 * margin), emu(height + 2 * margin)
        shapes = "".join(self.shape(part, margin) for part in parts)
        number = self.next_id()
        out += (
            '<w:p><w:pPr><w:pStyle w:val="Figure"/></w:pPr><w:r><w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{total_w}" cy="{total_h}"/>'
            '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:docPr id="{number}" name="Figure {self.figures}" descr="{alt}"/>'
            "<wp:cNvGraphicFramePr/>"
            f'<a:graphic><a:graphicData uri="{WPG}"><wpg:wgp><wpg:cNvGrpSpPr/>'
            f'<wpg:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{total_w}" cy="{total_h}"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="{total_w}" cy="{total_h}"/></a:xfrm>'
            f"</wpg:grpSpPr>{shapes}</wpg:wgp></a:graphicData></a:graphic>"
            "</wp:inline></w:drawing></w:r></w:p>"
        )
        out += self.paragraph([Run(f"Figure {self.figures}. {caption}")], "Caption")
        return out

    def picture(self, name: str, rid: str, height: float, alt: str) -> str:
        """An inline picture 6.5 inches wide (a figure drawn by `figures.py`)."""
        number = self.next_id()
        cx, cy = 5943600, round(height * 914400)
        return (
            '<w:p><w:pPr><w:pStyle w:val="Figure"/></w:pPr><w:r><w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:docPr id="{number}" name="Figure {self.figures}" descr="{alt}"/>'
            '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/>'
            f'</wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="{PIC}">'
            f'<pic:pic xmlns:pic="{PIC}"><pic:nvPicPr><pic:cNvPr id="{number}" name="{name}"/>'
            "<pic:cNvPicPr/></pic:nvPicPr>"
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch>'
            '</pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
            "</a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>"
            "</wp:inline></w:drawing></w:r></w:p>"
        )

    def shape(self, part: flows.Part, margin: float) -> str:
        fill, border, solid, dark = TONES.get(part.tone, TONES["grey"])
        identifier = self.next_id()
        x, y = part.x + margin, part.y + margin
        if part.shape in ("arrow", "line"):
            flips = (' flipH="1"' if part.w < 0 else "") + (' flipV="1"' if part.h < 0 else "")
            left, top = min(x, x + part.w), min(y, y + part.h)
            head = '<a:tailEnd type="triangle" w="med" len="med"/>' if part.shape == "arrow" else ""
            return (
                f'<wps:wsp><wps:cNvPr id="{identifier}" name="Line {identifier}"/>'
                "<wps:cNvCnPr/><wps:spPr>"
                f'<a:xfrm{flips}><a:off x="{emu(left)}" y="{emu(top)}"/>'
                f'<a:ext cx="{emu(abs(part.w))}" cy="{emu(abs(part.h))}"/></a:xfrm>'
                '<a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom>'
                f'<a:ln w="{28575 if part.shape == "arrow" else 38100}">'
                f'<a:solidFill><a:srgbClr val="{border}"/></a:solidFill>{head}</a:ln>'
                "</wps:spPr><wps:bodyPr/></wps:wsp>"
            )
        geometry = {"dot": "ellipse", "label": "rect"}.get(part.shape, "roundRect")
        adjust = (
            '<a:avLst><a:gd name="adj" fmla="val 7000"/></a:avLst>'
            if geometry == "roundRect"
            else "<a:avLst/>"
        )
        if part.shape == "label":
            paint = "<a:noFill/><a:ln><a:noFill/></a:ln>"
        elif part.solid:
            paint = (
                f'<a:solidFill><a:srgbClr val="{solid}"/></a:solidFill>'
                f'<a:ln w="12700"><a:solidFill><a:srgbClr val="{solid}"/></a:solidFill></a:ln>'
            )
        else:
            weight = 38100 if part.strong else 22225
            paint = (
                f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>'
                f'<a:ln w="{weight}"><a:solidFill><a:srgbClr val="{border}"/></a:solidFill></a:ln>'
            )
        words = ""
        if part.paragraphs and part.shape != "dot":
            color = "FFFFFF" if part.solid else (dark if part.color else "1A1A1A")
            align = "center" if part.align == "ctr" else "left"
            size = round(part.size * 2)
            paragraphs = "".join(
                f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" '
                f'w:lineRule="auto"/><w:jc w:val="{align}"/></w:pPr>'
                + self.runs(
                    [Run(line, bold=bold)],
                    f'<w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>',
                )
                + "</w:p>"
                for line, bold in part.paragraphs
            )
            words = f"<wps:txbx><w:txbxContent>{paragraphs}</w:txbxContent></wps:txbx>"
        inset = 19050 if part.shape == "label" else 50800
        return (
            f'<wps:wsp><wps:cNvPr id="{identifier}" name="Shape {identifier}"/><wps:cNvSpPr/>'
            f'<wps:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/>'
            f'<a:ext cx="{emu(part.w)}" cy="{emu(part.h)}"/></a:xfrm>'
            f'<a:prstGeom prst="{geometry}">{adjust}</a:prstGeom>{paint}</wps:spPr>{words}'
            f'<wps:bodyPr rot="0" vert="horz" wrap="square" lIns="{inset}" tIns="38100" '
            f'rIns="{inset}" bIns="38100" anchor="ctr" anchorCtr="0" upright="1">'
            "<a:noAutofit/></wps:bodyPr></wps:wsp>"
        )

    def document(self, blocks: list[Block], footer: bool = True) -> tuple[str, str]:
        """The document's XML and the words for its footer."""
        body: list[str] = []
        rest = blocks
        footing = ""
        if blocks and isinstance(blocks[0], Heading) and blocks[0].level == 1:
            footing = " ".join(plain(blocks[0].runs).split())
            rest = blocks[1:]
            if self.notes:
                day = dated(blocks)
                body.append(self.paragraph([Run("Meeting Notes" if day else "Notes")], "Title"))
                body.append(self.paragraph(blocks[0].runs, "Subtitle"))
                name = re.sub(r"(?<=\w):\s.*", "", footing)
                footing = shortened(name, 70) + (
                    f" ({day:%B} {day.day}, {day.year})" if day else ""
                )
            else:
                body.append(self.paragraph(blocks[0].runs, "Title"))
        levels = [b.level for b in rest if isinstance(b, Heading)]
        self.shift = min(levels) - 1 if levels else 0
        body += [self.block(block) for block in rest]
        content = "".join(body) or "<w:p/>"
        reference = '<w:footerReference w:type="default" r:id="rIdF1"/>' if footer else ""
        namespaces = (
            f'xmlns:w="{W}" xmlns:r="{R}" xmlns:wp="{WP}" xmlns:a="{A}" '
            f'xmlns:wps="{WPS}" xmlns:wpg="{WPG}"'
        )
        return (
            f"{DECLARATION}<w:document {namespaces}><w:body>{content}"
            f'<w:sectPr>{reference}<w:pgSz w:w="12240" w:h="15840"/>'
            '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
            'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>',
            footing,
        )


def emu(points: float) -> int:
    return max(0, round(points * EMU))


def run_props(
    font: str = "", size: int = 0, color: str = "", bold: bool = False, italic: bool = False
) -> str:
    props = ""
    if font:
        props += f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>'
    if bold:
        props += "<w:b/><w:bCs/>"
    if italic:
        props += "<w:i/><w:iCs/>"
    if color:
        props += f'<w:color w:val="{color}"/>'
    if size:
        props += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f"<w:rPr>{props}</w:rPr>"


# For what Aether itself puts together of several parts: not among the styles to choose from.
OWN = {
    "CodeEnd", "Rule", "TableText", "AfterTable", "CalloutTitle", "CalloutText", "Contents",
    "FigureTitle", "Figure", "Footer",
}  # fmt: skip


def style(
    kind: str,
    identifier: str,
    name: str,
    paragraph: str = "",
    run: str = "",
    based: str = "Normal",
    following: str = "",
) -> str:
    base = f'<w:basedOn w:val="{based}"/>' if based else ""
    nxt = f'<w:next w:val="{following}"/>' if following else ""
    settings = f"<w:pPr>{paragraph}</w:pPr>" if paragraph else ""
    offered = "" if identifier in OWN else "<w:qFormat/>"
    return (
        f'<w:style w:type="{kind}" w:styleId="{identifier}"><w:name w:val="{name}"/>'
        f"{base}{nxt}{offered}{settings}{run}</w:style>"
    )


def spacing(before: int, after: int, line: int = 259, rule: str = "auto") -> str:
    return f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="{rule}"/>'


def heading(level: int, size: int, color: str, before: int, after: int) -> str:
    return style(
        "paragraph",
        f"Heading{level}",
        f"heading {level}",
        f'<w:keepNext/><w:keepLines/>{spacing(before, after)}<w:outlineLvl w:val="{level - 1}"/>',
        run_props(size=size, color=color, bold=level < 4, italic=level == 4),
        following="Normal",
    )


DEFAULTS = (
    "<w:docDefaults><w:rPrDefault><w:rPr>"
    f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>'
    '<w:sz w:val="22"/><w:szCs w:val="22"/>'
    '<w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/>'
    "</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>"
    '<w:spacing w:after="120" w:line="264" w:lineRule="auto"/>'
    "</w:pPr></w:pPrDefault></w:docDefaults>"
)
BUILT_IN = (
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
    "<w:qFormat/></w:style>"
    '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont">'
    '<w:name w:val="Default Paragraph Font"/><w:uiPriority w:val="1"/><w:semiHidden/>'
    "<w:unhideWhenUsed/></w:style>"
    '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/>'
    '<w:uiPriority w:val="99"/><w:semiHidden/><w:unhideWhenUsed/><w:tblPr>'
    '<w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/>'
    '<w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/>'
    '<w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
    '<w:style w:type="numbering" w:default="1" w:styleId="NoList"><w:name w:val="No List"/>'
    '<w:uiPriority w:val="99"/><w:semiHidden/><w:unhideWhenUsed/></w:style>'
)
CODE_CHAR = run_props(font=MONO, size=20, color="24292F").replace(
    "</w:rPr>", '<w:shd w:val="clear" w:color="auto" w:fill="F1F3F5"/></w:rPr>'
)
STYLES = (
    f'{DECLARATION}<w:styles xmlns:w="{W}">{DEFAULTS}{BUILT_IN}'
    + style(
        "paragraph",
        "Title",
        "Title",
        f'{spacing(0, 60, 240)}<w:outlineLvl w:val="0"/>',
        run_props(size=44, color=NAVY, bold=True),
        following="Normal",
    )
    + style(
        "paragraph",
        "Subtitle",
        "Subtitle",
        f'<w:pBdr><w:bottom w:val="single" w:sz="12" w:space="4" w:color="{BLUE}"/></w:pBdr>'
        + spacing(0, 200, 240),
        run_props(size=28, color=BLUE),
        following="Normal",
    )
    + heading(1, 30, NAVY, 320, 140)
    + heading(2, 25, BLUE, 220, 100)
    + heading(3, 21, "404040", 140, 60)
    + heading(4, 21, "2E74B5", 120, 40)
    + style(
        "paragraph",
        "ListParagraph",
        "List Paragraph",
        '<w:spacing w:after="60"/><w:ind w:left="720"/>',
    )
    + style(
        "paragraph",
        "Quote",
        "Quote",
        f'<w:pBdr><w:left w:val="single" w:sz="18" w:space="10" w:color="{LINE}"/></w:pBdr>'
        '<w:spacing w:before="120" w:after="120"/><w:ind w:left="360" w:right="360"/>',
        run_props(color="404040", italic=True),
    )
    + style(
        "paragraph",
        "Code",
        "Code",
        f'<w:shd w:val="clear" w:color="auto" w:fill="F4F6F8"/>{spacing(0, 0, 252)}'
        '<w:ind w:left="144" w:right="144"/>',
        run_props(font=MONO, size=19, color="24292F"),
    )
    + style("paragraph", "CodeEnd", "Code End", spacing(0, 160, 120, "exact"))
    + style(
        "paragraph",
        "Rule",
        "Rule",
        f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="{LINE}"/></w:pBdr>'
        + spacing(120, 240, 120, "exact"),
    )
    + style("paragraph", "TableText", "Table Text", spacing(0, 0, 252), run_props(size=20))
    + style("paragraph", "AfterTable", "After Table", spacing(0, 160, 120, "exact"))
    + style(
        "paragraph",
        "CalloutTitle",
        "Callout Title",
        "<w:keepNext/>" + spacing(0, 80, 252),
        run_props(bold=True),
    )
    + style("paragraph", "CalloutText", "Callout Text", spacing(0, 70, 252), run_props(size=20))
    + style("paragraph", "Contents", "Contents", spacing(0, 120, 264))
    + style(
        "paragraph",
        "FigureTitle",
        "Figure Title",
        f'<w:keepNext/>{spacing(200, 60, 252)}<w:jc w:val="center"/>',
        run_props(size=21, color=NAVY, bold=True),
    )
    + style(
        "paragraph",
        "Figure",
        "Figure",
        f'<w:keepNext/>{spacing(120, 60, 240)}<w:jc w:val="center"/>',
    )
    + style(
        "paragraph",
        "Caption",
        "caption",
        f'{spacing(0, 200, 252)}<w:jc w:val="center"/>',
        run_props(size=18, color=GREY_TEXT, italic=True),
    )
    + style(
        "paragraph",
        "Footer",
        "footer",
        f'{spacing(0, 0, 240)}<w:jc w:val="center"/>',
        run_props(size=16, color="7F7F7F"),
    )
    + style("character", "CodeChar", "Code Char", run=CODE_CHAR, based="DefaultParagraphFont")
    + style(
        "character",
        "Hyperlink",
        "Hyperlink",
        run='<w:rPr><w:color w:val="0563C1"/><w:u w:val="single"/></w:rPr>',
        based="DefaultParagraphFont",
    )
    + "</w:styles>"
)


def level(number: int, kind: str, shown: str, font: str = "") -> str:
    indent = 720 + 360 * number
    props = run_props(font=font) if font else ""
    return (
        f'<w:lvl w:ilvl="{number}"><w:start w:val="1"/><w:numFmt w:val="{kind}"/>'
        f'<w:lvlText w:val="{text(shown)}"/><w:lvlJc w:val="left"/>'
        f'<w:pPr><w:ind w:left="{indent}" w:hanging="360"/></w:pPr>{props}</w:lvl>'
    )


def numbering(starts: dict[int, tuple[int, int]]) -> str:
    bullets = "".join(level(n, "bullet", BULLETS[n % 3], FONT) for n in range(9))
    ordered = "".join(level(n, ORDERED[n % 3], f"%{n + 1}.") for n in range(9))
    multi = '<w:multiLevelType w:val="hybridMultilevel"/>'
    nums = '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>' + "".join(
        f'<w:num w:numId="{n}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="{lvl}">'
        f'<w:startOverride w:val="{start}"/></w:lvlOverride></w:num>'
        for n, (lvl, start) in sorted(starts.items())
    )
    return (
        f'{DECLARATION}<w:numbering xmlns:w="{W}">'
        f'<w:abstractNum w:abstractNumId="0">{multi}{bullets}</w:abstractNum>'
        f'<w:abstractNum w:abstractNumId="1">{multi}{ordered}</w:abstractNum>{nums}</w:numbering>'
    )


def shortened(title: str, limit: int = 90) -> str:
    """A long title cut at a word, with an ellipsis: never "aged intake tickets (December"."""
    if len(title) <= limit:
        return title
    head = title[: limit + 1]
    cut = head.rsplit(" ", 1)[0].rstrip(" ,;:(—–-") if " " in head else ""
    return (cut or title[:limit].rstrip()) + "…"


def footer(words: str) -> str:
    """In the middle, small and grey: "<title> • Page N"."""
    prefix = f"{shortened(words)} • Page " if words else "Page "
    run = '<w:r><w:rPr><w:color w:val="7F7F7F"/><w:sz w:val="16"/><w:szCs w:val="16"/></w:rPr>'
    return (
        f'{DECLARATION}<w:ftr xmlns:w="{W}" xmlns:r="{R}"><w:p><w:pPr>'
        '<w:pStyle w:val="Footer"/></w:pPr>'
        f'{run}<w:t xml:space="preserve">{text(prefix)}</w:t></w:r>'
        f'{run}<w:fldChar w:fldCharType="begin"/></w:r>'
        f'{run}<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
        f'{run}<w:fldChar w:fldCharType="separate"/></w:r>'
        f"{run}<w:t>1</w:t></w:r>"
        f'{run}<w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>'
    )


SETTINGS = (
    f'{DECLARATION}<w:settings xmlns:w="{W}"><w:zoom w:percent="100"/>'
    '<w:defaultTabStop w:val="720"/><w:characterSpacingControl w:val="doNotCompress"/>'
    '<w:compat><w:compatSetting w:name="compatibilityMode" '
    'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>'
)


FLOWS = re.compile(r"^```flow[ \t]*\n(.*?)^```", re.M | re.S)


def prepare(text: str) -> None:
    """Draw the figures of notes ahead, out of the way: their Word file then opens at once."""
    found = [flows.parse(one) for one in FLOWS.findall(text)]
    if not (ready := [flow for flow in found if flow]):
        return

    def draw() -> None:
        from . import figures

        for flow in ready:
            figures.png(flow)

    threading.Thread(target=draw, name="figures", daemon=True).start()


def build(
    markdown: str, title: str = "", moment: datetime | None = None, notes: bool = False
) -> bytes:
    """A .docx of the Markdown; a leading # heading becomes the document's title."""
    return build_blocks(parse(markdown), title, moment, notes)


def build_blocks(
    blocks: list[Block], title: str = "", moment: datetime | None = None, notes: bool = False
) -> bytes:
    moment = moment or datetime.now(UTC)
    writer = Writer(notes)
    document, footing = writer.document(blocks)
    footing = footing or title
    rels = relationships(
        relationship("rId1", f"{OFFICE}/styles", "styles.xml"),
        relationship("rId2", f"{OFFICE}/numbering", "numbering.xml"),
        relationship("rId3", f"{OFFICE}/settings", "settings.xml"),
        relationship("rIdF1", f"{OFFICE}/footer", "footer1.xml"),
        *(relationship(rid, f"{OFFICE}/hyperlink", url, True) for url, rid in writer.links.items()),
        *(relationship(rid, f"{OFFICE}/image", f"media/{name}") for name, rid, _ in writer.media),
    )
    parts: dict[str, str | bytes] = {
        "[Content_Types].xml": content_types(
            {
                "word/document.xml": f"{WORD}.document.main+xml",
                "word/styles.xml": f"{WORD}.styles+xml",
                "word/numbering.xml": f"{WORD}.numbering+xml",
                "word/settings.xml": f"{WORD}.settings+xml",
                "word/footer1.xml": f"{WORD}.footer+xml",
            },
            {"png": "image/png"} if writer.media else {},
        ),
        "_rels/.rels": root_relationships("word/document.xml"),
        "word/document.xml": document,
        "word/styles.xml": STYLES,
        "word/numbering.xml": numbering(writer.starts),
        "word/settings.xml": SETTINGS,
        "word/footer1.xml": footer(footing),
        "word/_rels/document.xml.rels": rels,
        "docProps/core.xml": core(title or first_heading(blocks) or "Aether", moment),
        "docProps/app.xml": APP,
        **{f"word/media/{name}": data for name, _, data in writer.media},
    }
    return package(parts, moment)

"""Write a Word document (.docx) from Markdown, with no dependencies.

The package is what Word, Pages, LibreOffice and Google Docs all open: the document, its
styles, list numbering, settings, link relationships and document properties. Styles are
real Word styles, so headings show in Word's navigation pane and the document keeps one calm
look: Aptos 11 pt, generous spacing, near-black headings, light rules and table lines.
"""

from __future__ import annotations

from datetime import UTC, datetime

from .markdown import (
    Block,
    Code,
    Heading,
    ListBlock,
    Paragraph,
    Rule,
    Run,
    Table,
    first_heading,
    parse,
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
WORD = f"{OPEN_XML}.wordprocessingml"
MIME = f"{WORD}.document"

FONT = "Aptos"
MONO = "Consolas"
TEXT_WIDTH = 9360  # Twips: 6.5 inches between 1-inch margins on US Letter.
BULLETS = ["•", "◦", "▪"]
ORDERED = ["decimal", "lowerLetter", "lowerRoman"]
LINE = "D5DAE1"  # Table lines and rules.
TEXT_STYLE = chr(0xFE0E)


class Writer:
    def __init__(self) -> None:
        self.links: dict[str, str] = {}
        # Each run of numbered items gets its own list (numId 2, 3, …) so numbering restarts
        # where Markdown's would: numId -> (level, first number). numId 1 is every bullet.
        self.starts: dict[int, tuple[int, int]] = {}

    def link_id(self, url: str) -> str:
        if url not in self.links:
            self.links[url] = f"rIdL{len(self.links) + 1}"
        return self.links[url]

    def runs(self, runs: list[Run]) -> str:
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

    def paragraph(self, runs: list[Run], style: str = "", props: str = "") -> str:
        named = f'<w:pStyle w:val="{style}"/>' if style else ""
        settings = f"<w:pPr>{named}{props}</w:pPr>" if named or props else ""
        return f"<w:p>{settings}{self.runs(runs)}</w:p>"

    def block(self, block: Block, title: bool = False) -> str:
        if isinstance(block, Heading):
            if title:
                return self.paragraph(block.runs, "Title")
            return self.paragraph(block.runs, f"Heading{min(block.level, 4)}")
        if isinstance(block, Paragraph):
            return self.paragraph(block.runs, "Quote" if block.quote else "")
        if isinstance(block, ListBlock):
            return self.bullets(block)
        if isinstance(block, Table):
            return self.table(block)
        if isinstance(block, Code):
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
        width = TEXT_WIDTH // count
        sides = ("top", "left", "bottom", "right", "insideH", "insideV")
        border = "".join(
            f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="{LINE}"/>' for side in sides
        )
        rows = []
        for index, row in enumerate([block.header, *block.rows]):
            header = index == 0
            cells = []
            for column, value in enumerate(row):
                align = block.align[column] if column < len(block.align) else None
                justify = f'<w:jc w:val="{align}"/>' if align else ""
                shade = '<w:shd w:val="clear" w:color="auto" w:fill="F1F4F8"/>' if header else ""
                runs = [
                    Run(r.text, True, r.italic, r.strike, r.code, r.link) if header else r
                    for r in value
                ]
                cells.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}</w:tcPr>'
                    f"{self.paragraph(runs, 'TableText', justify)}</w:tc>"
                )
            head = "<w:tblHeader/>" if header else "<w:cantSplit/>"
            rows.append(f"<w:tr><w:trPr>{head}</w:trPr>{''.join(cells)}</w:tr>")
        grid = "".join(f'<w:gridCol w:w="{width}"/>' for _ in range(count))
        margins = "".join(
            f'<w:{side} w:w="{size}" w:type="dxa"/>'
            for side, size in (("top", 72), ("left", 115), ("bottom", 72), ("right", 115))
        )
        return (
            '<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/>'
            f'<w:tblBorders>{border}</w:tblBorders><w:tblLayout w:type="autofit"/>'
            f"<w:tblCellMar>{margins}</w:tblCellMar>"
            '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="0" '
            'w:lastColumn="0" w:noHBand="1" w:noVBand="1"/></w:tblPr>'
            f"<w:tblGrid>{grid}</w:tblGrid>{''.join(rows)}</w:tbl>"
            + self.paragraph([], "AfterTable")
        )

    def document(self, blocks: list[Block]) -> str:
        titled = bool(blocks) and isinstance(blocks[0], Heading) and blocks[0].level == 1
        body = "".join(self.block(b, title=titled and i == 0) for i, b in enumerate(blocks))
        return (
            f'{DECLARATION}<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{body or "<w:p/>"}'
            '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
            '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
            'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>'
        )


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
    return (
        f'<w:style w:type="{kind}" w:styleId="{identifier}"><w:name w:val="{name}"/>'
        f"{base}{nxt}<w:qFormat/>{settings}{run}</w:style>"
    )


def spacing(before: int, after: int, line: int = 259, rule: str = "auto") -> str:
    return f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="{rule}"/>'


def heading(level: int, size: int, color: str, before: int, after: int) -> str:
    return style(
        "paragraph",
        f"Heading{level}",
        f"heading {level}",
        f'<w:keepNext/><w:keepLines/>{spacing(before, after)}<w:outlineLvl w:val="{level - 1}"/>',
        run_props(size=size, color=color, bold=True, italic=level == 4),
        following="Normal",
    )


DEFAULTS = (
    "<w:docDefaults><w:rPrDefault><w:rPr>"
    f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>'
    '<w:color w:val="1F2328"/><w:sz w:val="22"/><w:szCs w:val="22"/>'
    '<w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/>'
    "</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>"
    '<w:spacing w:after="160" w:line="276" w:lineRule="auto"/>'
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
        '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="8" w:color="C9D1DC"/></w:pBdr>'
        f'{spacing(0, 320, 240)}<w:contextualSpacing/><w:outlineLvl w:val="0"/>',
        run_props(size=52, color="0F172A", bold=True),
        following="Normal",
    )
    + heading(1, 32, "0F172A", 400, 120)
    + heading(2, 26, "1E293B", 320, 100)
    + heading(3, 23, "334155", 260, 80)
    + heading(4, 22, "475569", 220, 60)
    + style(
        "paragraph",
        "ListParagraph",
        "List Paragraph",
        '<w:spacing w:after="80"/><w:ind w:left="720"/><w:contextualSpacing/>',
    )
    + style(
        "paragraph",
        "Quote",
        "Quote",
        '<w:pBdr><w:left w:val="single" w:sz="18" w:space="10" w:color="C9D1DC"/></w:pBdr>'
        '<w:spacing w:before="120" w:after="120"/><w:ind w:left="360" w:right="360"/>',
        run_props(color="475569", italic=True),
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
    + style("character", "CodeChar", "Code Char", run=CODE_CHAR, based="DefaultParagraphFont")
    + style(
        "character",
        "Hyperlink",
        "Hyperlink",
        run='<w:rPr><w:color w:val="1D4ED8"/><w:u w:val="single"/></w:rPr>',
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


SETTINGS = (
    f'{DECLARATION}<w:settings xmlns:w="{W}"><w:zoom w:percent="100"/>'
    '<w:defaultTabStop w:val="720"/><w:characterSpacingControl w:val="doNotCompress"/>'
    '<w:compat><w:compatSetting w:name="compatibilityMode" '
    'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>'
)


def build(markdown: str, title: str = "", moment: datetime | None = None) -> bytes:
    """A .docx of the Markdown; a leading # heading becomes the document's title."""
    return build_blocks(parse(markdown), title, moment)


def build_blocks(blocks: list[Block], title: str = "", moment: datetime | None = None) -> bytes:
    moment = moment or datetime.now(UTC)
    writer = Writer()
    document = writer.document(blocks)
    rels = relationships(
        relationship("rId1", f"{OFFICE}/styles", "styles.xml"),
        relationship("rId2", f"{OFFICE}/numbering", "numbering.xml"),
        relationship("rId3", f"{OFFICE}/settings", "settings.xml"),
        *(relationship(rid, f"{OFFICE}/hyperlink", url, True) for url, rid in writer.links.items()),
    )
    parts = {
        "[Content_Types].xml": content_types(
            {
                "word/document.xml": f"{WORD}.document.main+xml",
                "word/styles.xml": f"{WORD}.styles+xml",
                "word/numbering.xml": f"{WORD}.numbering+xml",
                "word/settings.xml": f"{WORD}.settings+xml",
            }
        ),
        "_rels/.rels": root_relationships("word/document.xml"),
        "word/document.xml": document,
        "word/styles.xml": STYLES,
        "word/numbering.xml": numbering(writer.starts),
        "word/settings.xml": SETTINGS,
        "word/_rels/document.xml.rels": rels,
        "docProps/core.xml": core(title or first_heading(blocks) or "Aether", moment),
        "docProps/app.xml": APP,
    }
    return package(parts, moment)

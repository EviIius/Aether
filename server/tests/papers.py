"""Word documents for the tests, made by hand of only the parts they're about; an invented handbook
that has a little of everything a page can have; a planting plan with lists and a letter, to be typed
in; a rota, whose cells go over several rows and columns; and a guide for visits, with a link to what
it says further on."""

# ruff: noqa: E501 - a document's XML reads best a paragraph to a line.
from __future__ import annotations

import io
import re
import zipfile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NAMES = (
    f'xmlns:w="{W}" xmlns:r="{R}" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
    ' xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"'
    ' xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml"'
    ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
    ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    ' xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
)
ROOTS = {
    "header": "w:hdr", "footer": "w:ftr", "commentsExtended": "w15:commentsEx",
}  # fmt: skip
KINDS = {
    "commentsExtended": "http://schemas.microsoft.com/office/2011/relationships/commentsExtended"
}


def paper(body: str, **parts: str) -> bytes:
    """A document with this body, and other parts by their names: styles, footnotes, header1."""
    kinds = {name: re.sub("[0-9]+$", "", name) for name in parts}
    links = "".join(
        f'<Relationship Id="{name}" Type="{KINDS.get(kind, f"{R}/{kind}")}" Target="{name}.xml"/>'
        for name, kind in kinds.items()
    )
    head = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    files = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": f'{head}<Relationship Id="rId1" Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f"{head}{links}</Relationships>",
        "word/document.xml": f"<w:document {NAMES}><w:body>{body}</w:body></w:document>",
    }
    for name, held in parts.items():
        root = ROOTS.get(kinds[name], f"w:{name}")
        files[f"word/{name}.xml"] = f"<{root} {NAMES}>{held}</{root}>"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, held in files.items():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, held)
    return out.getvalue()


def p(text: str = "", props: str = "", runs: str = "") -> str:
    """A paragraph: plain words, then runs of their own."""
    words = f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>' if text else ""
    return f"<w:p>{f'<w:pPr>{props}</w:pPr>' if props else ''}{words}{runs}</w:p>"


def r(text: str, props: str = "") -> str:
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def cell(text: str, props: str = "") -> str:
    return f"<w:tc><w:tcPr>{props}</w:tcPr>{p(text)}</w:tc>"


def table(rows: list[str], props: str = "", widths: tuple[int, ...] = (2000, 3000)) -> str:
    grid = "".join(f'<w:gridCol w:w="{one}"/>' for one in widths)
    lines = "".join(f"<w:tr>{row}</w:tr>" for row in rows)
    return f"<w:tbl><w:tblPr>{props}</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{lines}</w:tbl>"


# Comments


START = '<w:commentRangeStart w:id="{0}"/>'
END = '<w:commentRangeEnd w:id="{0}"/><w:r><w:commentReference w:id="{0}"/></w:r>'


def comment(ident: int, author: str, text: str) -> str:
    """One whose paragraph is called by its number, for its answers to name it by."""
    return (
        f'<w:comment w:id="{ident}" w:author="{author}" w:date="2026-11-03T09:00:00Z" w:initials="{author[0]}">'
        f'<w:p w14:paraId="0{ident}"><w:r><w:t>{text}</w:t></w:r></w:p></w:comment>'
    )


def thread(ident: int, parent: int | None = None, done: bool = False) -> str:
    on = f' w15:paraIdParent="0{parent}"' if parent is not None else ""
    return f'<w15:commentEx w15:paraId="0{ident}"{on} w15:done="{int(done)}"/>'


def about(ident: int, words: str) -> str:
    return START.format(ident) + r(words) + END.format(ident)


# The handbook


STYLES = (
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="259" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:spacing w:before="1200" w:after="240"/></w:pPr><w:rPr><w:b/><w:color w:val="1F4E3D"/><w:sz w:val="56"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:pageBreakBefore/><w:spacing w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="1F4E3D"/><w:sz w:val="32"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="26"/></w:rPr></w:style>'
    '<w:style w:type="table" w:styleId="Rota"><w:name w:val="Rota"/>'
    '<w:tblPr><w:tblStyleRowBandSize w:val="1"/><w:tblBorders><w:bottom w:val="single" w:sz="4" w:color="9DB8AB"/><w:insideH w:val="single" w:sz="4" w:color="9DB8AB"/></w:tblBorders></w:tblPr>'
    '<w:tblStylePr w:type="firstRow"><w:rPr><w:b/><w:color w:val="FFFFFF"/></w:rPr><w:tcPr><w:shd w:val="clear" w:fill="1F4E3D"/></w:tcPr></w:tblStylePr>'
    '<w:tblStylePr w:type="band2Horz"><w:tcPr><w:shd w:val="clear" w:fill="EAF1ED"/></w:tcPr></w:tblStylePr></w:style>'
)
MARGINS = '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>'
PAGE = f'<w:pgSz w:w="12240" w:h="15840"/>{MARGINS}'
ABOUT = (
    "The co-op began with four beds behind the Alder Street Tool Library and a borrowed hose. "
    "Everyone who has a plot looks after a share of the paths, the compost and the shed."
)


def field(kind: str) -> str:
    return f'<w:fldSimple w:instr=" {kind} "><w:r><w:t>1</w:t></w:r></w:fldSimple>'


def head(text: str, level: int = 1) -> str:
    return p(text, f'<w:pStyle w:val="Heading{level}"/>')


def box(words: str) -> str:
    """A text box at the right of its paragraph, which goes around it."""
    return (
        '<w:r><w:drawing><wp:anchor distT="0" distB="0" distL="114300" distR="0" relativeHeight="7" behindDoc="0">'
        '<wp:positionH relativeFrom="margin"><wp:align>right</wp:align></wp:positionH>'
        '<wp:positionV relativeFrom="paragraph"><wp:posOffset>25400</wp:posOffset></wp:positionV>'
        '<wp:extent cx="1828800" cy="685800"/><wp:wrapSquare wrapText="left"/><wp:docPr id="1" name="Box"/>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:spPr>'
        '<a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="FFF2CC"/></a:solidFill></wps:spPr>'
        f"<wps:txbx><w:txbxContent>{p(words)}</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic>"
        "</wp:anchor></w:drawing></w:r>"
    )


def handbook() -> bytes:
    """Six pages: a title, chapters that each begin a page, a rota, notes, comments, changes, and
    a list of seeds in two columns."""
    by = 'w:id="9" w:author="Drew" w:date="2026-11-04T10:00:00Z"'
    note = '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteReference w:id="2"/></w:r>'
    rota = [("Week", "Water", "Compost"), ("May 3", "Avery", "Blake"), ("May 10", "Casey", "Drew"),
            ("May 17", "Blake", "Avery"), ("May 24", "Drew", "Casey")]  # fmt: skip
    look = '<w:tblStyle w:val="Rota"/><w:tblLook w:firstRow="1" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/>'
    # An answer is about the same words as what it answers.
    deep = START.format(0) + START.format(1) + r("two feet deep") + END.format(0) + END.format(1)
    changed = (
        r("Hang up spades ")
        + f"<w:ins {by}>{r('and hoses ')}</w:ins>"
        + f"<w:del {by}><w:r><w:delText xml:space='preserve'>and boots </w:delText></w:r></w:del>"
        + r("after use.")
    )
    seeds = "Beans, Beets, Carrots, Chard, Corn, Kale, Leeks, Onions, Peas, Peppers, Radishes, Squash, Tomatoes, Turnips"
    section = f'<w:sectPr><w:headerReference w:type="default" r:id="header1"/><w:footerReference w:type="default" r:id="footer1"/><w:footerReference w:type="first" r:id="footer1"/>{PAGE}<w:titlePg/></w:sectPr>'
    body = "".join(
        [
            p("Garden co-op handbook", '<w:pStyle w:val="Title"/>'),
            p("For everyone with a plot, in its second year."),
            head("Welcome"),
            p(ABOUT),
            p(ABOUT.replace("four beds", "a dozen beds")),
            head("Beds and plots"),
            p(runs=box("Bring gloves") + r("Each bed is ") + deep + r(" and filled in April, after the last frost.") + note),
            head("Paths", 2),
            p(runs=r("Keep them ") + about(2, "clear of hoses") + r(" at all times.")),
            head("Water rota"),
            p("Water early, before the sun is on the beds."),
            table(["".join(cell(one) for one in row) for row in rota], look, (3000, 3000, 3000)),
            p("Swap a week by asking somebody else on the list."),
            head("Tools"),
            p(runs=changed),
            p("The shed is locked at dusk.", section),
            *(p(one) for one in seeds.split(", ")),
            f'<w:sectPr>{PAGE}<w:cols w:num="2" w:space="720"/></w:sectPr>',
        ]
    )  # fmt: skip
    return paper(
        body,
        styles=STYLES,
        header1=p("Garden co-op handbook", '<w:jc w:val="right"/>'),
        footer1=p(runs=r("Page ") + field("PAGE") + r(" of ") + field("NUMPAGES")),
        footnotes='<w:footnote w:type="separator" w:id="-1"><w:p/></w:footnote><w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r>'
        '<w:r><w:t xml:space="preserve"> Usually around April 20.</w:t></w:r></w:p></w:footnote>',
        comments=comment(0, "Avery", "Is that deep enough for carrots?")
        + comment(1, "Blake", "Yes, if we loosen the ground.")
        + comment(2, "Casey", "Hoses hang on the wall now."),
        commentsExtended=thread(0) + thread(1, 0) + thread(2, done=True),
    )


# The planting plan


def level(at: int, kind: str, sign: str) -> str:
    """One level of a list, half an inch further in than the one before."""
    return (
        f'<w:lvl w:ilvl="{at}"><w:start w:val="1"/><w:numFmt w:val="{kind}"/><w:lvlText w:val="{sign}"/>'
        f'<w:pPr><w:ind w:left="{720 * (at + 1)}" w:hanging="360"/></w:pPr></w:lvl>'
    )


LISTS = (
    f'<w:abstractNum w:abstractNumId="0">{level(0, "decimal", "%1.")}{level(1, "lowerLetter", "%2.")}{level(2, "lowerRoman", "%3.")}</w:abstractNum>'
    f'<w:abstractNum w:abstractNumId="1">{level(0, "bullet", "•")}{level(1, "bullet", "◦")}</w:abstractNum>'
    f'<w:abstractNum w:abstractNumId="2">{level(0, "decimal", "%1)")}</w:abstractNum>'
    + "".join(
        f'<w:num w:numId="{at + 1}"><w:abstractNumId w:val="{at}"/></w:num>' for at in range(3)
    )
)


def plan() -> bytes:
    """One page: headings that ordinary text follows, a list in a list, one in a table, words
    that begin further in, and a text box."""
    styles = STYLES.replace("<w:pageBreakBefore/>", "")
    for name in ("heading 1", "heading 2"):
        based = f'<w:name w:val="{name}"/><w:basedOn w:val="Normal"/>'
        styles = styles.replace(based, f'{based}<w:next w:val="Normal"/>')
    styles += (
        '<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:ind w:left="720"/><w:contextualSpacing/></w:pPr></w:style>'
    )

    def item(words: str, num: int = 1, level: int = 0) -> str:
        numbered = f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num}"/></w:numPr>'
        return p(words, f'<w:pStyle w:val="ListParagraph"/>{numbered}')

    beds = "".join(item(words, 3) for words in ("Beans", "Peas"))
    rows = [cell("Bed") + cell("What"), cell("North") + f"<w:tc><w:tcPr/>{beds}</w:tc>"]
    body = [
        p("Planting plan", '<w:pStyle w:val="Title"/><w:spacing w:before="0"/>'),
        head("Before the last frost"),
        p("Sow indoors, by a window that has sun."),
        item("Fill the trays"),
        item("Sow the tomatoes"),
        item("Two seeds to a cell", level=1),
        item("Water from below", level=1),
        item("Turn the trays daily"),
        p("Then wait two weeks."),
        head("After it"),
        item("Harden off for ten days", 2),
        item("Plant out in the evening", 2),
        p("An old sheet keeps off a late frost.", '<w:ind w:left="720"/>'),
        p(runs=box("Bring gloves") + r("It's quicker with two.")),
        table(rows, '<w:tblStyle w:val="Rota"/>', (3000, 3000)),
        p("Ask Priya for the key to the shed."),
        f"<w:sectPr>{PAGE}</w:sectPr>",
    ]
    return paper("".join(body), styles=styles, numbering=LISTS)


def letter() -> bytes:
    """A page with something in each paragraph that isn't typed: the sign of a note, a field, a
    drawing, an equation, tracked changes, a list to choose from, and an equation on a line of its
    own."""
    who = 'w:id="1" w:author="Casey" w:date="2026-11-04T10:00:00Z"'
    note = '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteReference w:id="{0}"/></w:r>'
    turn = '<w:r><w:fldChar w:fldCharType="{0}"/></w:r>'
    field = (
        turn.format("begin") + "<w:r><w:instrText> REF bed </w:instrText></w:r>"
        + turn.format("separate") + r("Bed 4", "<w:b/>") + turn.format("end")
    )  # fmt: skip
    drawing = (
        '<w:r><w:drawing><wp:inline><wp:extent cx="1828800" cy="457200"/><wp:docPr id="4" name="Bed"/>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:spPr>'
        '<a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="CFE3D6"/></a:solidFill></wps:spPr><wps:bodyPr/></wps:wsp>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )
    equation = "<m:oMath><m:r><m:t>x=4</m:t></m:r></m:oMath>"
    changed = f"<w:del {who}><w:r><w:delText>all</w:delText></w:r></w:del><w:ins {who}>{r('the sharp')}</w:ins>"
    choice = (
        '<w:sdt><w:sdtPr><w:dropDownList><w:listItem w:value="North"/></w:dropDownList></w:sdtPr>'
        "<w:sdtContent><w:r><w:t>North</w:t></w:r></w:sdtContent></w:sdt>"
    )
    body = [
        p("Dear Avery", '<w:pStyle w:val="Title"/><w:spacing w:before="0"/>'),
        p("Frost ends late", runs=note.format(2) + r(" here.") + note.format(3)),
        p("See ", runs=field + r(" for the beans.")),
        p(runs=drawing),
        p("It takes ", runs=equation + r(" cans a day.")),
        p("Keep ", runs=changed + r(" tools dry.")),
        p("Yours is the ", runs=choice + r(" bed.")),
        p(runs=f"<m:oMathPara>{equation.replace('x=4', 'y=8')}</m:oMathPara>"),
    ]
    return paper(
        "".join(body) + f"<w:sectPr>{PAGE}</w:sectPr>",
        styles=STYLES,
        footnotes="".join(
            f'<w:footnote w:id="{n}"><w:p><w:r><w:footnoteRef/></w:r>{r(f" {text}")}</w:p></w:footnote>'
            for n, text in ((2, "Around April 20."), (3, "On the hill, later."))
        ),
    )


def rota() -> bytes:
    """A table with a cell over all of its columns, and one over two of its rows."""
    lines = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:color="9DB8AB"/>'
        for side in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    rows = [
        cell("Who waters in May", '<w:gridSpan w:val="3"/>'),
        cell("North", '<w:vMerge w:val="restart"/>') + cell("Avery") + cell("May 3"),
        cell("", "<w:vMerge/>") + cell("Blake") + cell("May 10"),
        cell("South") + cell("Casey") + cell("May 17"),
    ]
    beds = table(rows, f"<w:tblBorders>{lines}</w:tblBorders>", (3000, 3000, 3000))
    body = p("The hose is behind the shed.") + beds + p("Ask Drew when it rains.")
    return paper(f"{body}<w:sectPr>{PAGE}</w:sectPr>", styles=STYLES)


def visits() -> bytes:
    """Two pages, and a link on the first to a heading on the second."""
    green = '<w:color w:val="1F6F54"/><w:u w:val="single"/>'
    notes = f'<w:hyperlink w:anchor="water">{r("the notes on water", green)}</w:hyperlink>'
    mark = '<w:bookmarkStart w:id="1" w:name="water"/>'
    body = [
        p("Visiting the beds", '<w:pStyle w:val="Title"/><w:spacing w:before="0"/>'),
        p("Come before nine, and read ", runs=notes + r(" first.")),
        p("Ring at the gate."),
        p(
            runs=mark + r("Water") + '<w:bookmarkEnd w:id="1"/>',
            props='<w:pStyle w:val="Heading1"/>',
        ),
        p("The cans hang by the tap."),
    ]
    return paper(f"{''.join(body)}<w:sectPr>{PAGE}</w:sectPr>", styles=STYLES)

"""New blank files for Aether's Files: a Word document, an Excel workbook and a PowerPoint
deck, written by hand (zip and XML, no packages) so they open in Word, Excel, PowerPoint,
Pages, Numbers, Keynote, Google Docs, Sheets and Slides, and LibreOffice.

The Word document is Aether's own (the notes template's look, one empty paragraph). The
workbook has one empty sheet. The deck is 16:9 with a theme, a master, two layouts (Title
Slide, and Title and Content, which new slides use) and one title slide with empty title
and subtitle placeholders.
"""

# ruff: noqa: E501 - XML parts read better whole.
from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from xml.sax.saxutils import escape

from ..office import docx

STAMP = (2026, 1, 1, 0, 0, 0)
PKG = "http://schemas.openxmlformats.org/package/2006"
DOC = "http://schemas.openxmlformats.org/officeDocument/2006"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = f"{DOC}/relationships"
NS = f'xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def word(title: str = "") -> bytes:
    return docx.build("", "")


def zipped(parts: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, HEAD + text)
    return out.getvalue()


def rels(*items: tuple[str, str, str]) -> str:
    body = "".join(
        f'<Relationship Id="{ident}" Type="{kind}" Target="{target}"/>'
        for ident, kind, target in items
    )
    return f'<Relationships xmlns="{PKG}/relationships">{body}</Relationships>'


def types(defaults: dict[str, str], overrides: dict[str, str]) -> str:
    body = "".join(
        f'<Default Extension="{ext}" ContentType="{kind}"/>' for ext, kind in defaults.items()
    ) + "".join(
        f'<Override PartName="{part}" ContentType="{kind}"/>' for part, kind in overrides.items()
    )
    return f'<Types xmlns="{PKG}/content-types">{body}</Types>'


def properties(title: str, application: str) -> dict[str, str]:
    moment = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = (
        f'<cp:coreProperties xmlns:cp="{PKG}/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{escape(title)}</dc:title><dc:creator>Aether</dc:creator>"
        "<cp:lastModifiedBy>Aether</cp:lastModifiedBy>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{moment}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{moment}</dcterms:modified>'
        "</cp:coreProperties>"
    )
    app = (
        f'<Properties xmlns="{DOC}/extended-properties" '
        f'xmlns:vt="{DOC}/docPropsVTypes"><Application>{application}</Application></Properties>'
    )
    return {"docProps/core.xml": core, "docProps/app.xml": app}


PACKAGE_RELS = (
    ("rId2", f"{PKG}/relationships/metadata/core-properties", "docProps/core.xml"),
    ("rId3", f"{DOC}/relationships/extended-properties", "docProps/app.xml"),
)
PROPERTY_TYPES = {
    "/docProps/core.xml": "application/vnd.openxmlformats-package.core-properties+xml",
    "/docProps/app.xml": "application/vnd.openxmlformats-officedocument.extended-properties+xml",
}
XML_TYPES = {
    "rels": "application/vnd.openxmlformats-package.relationships+xml",
    "xml": "application/xml",
}


def sheet(title: str = "") -> bytes:
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ml = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    workbook = (
        f'<workbook xmlns="{main}" xmlns:r="{R}"><bookViews><workbookView/></bookViews>'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
        '<calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>'
    )
    worksheet = (
        f'<worksheet xmlns="{main}" xmlns:r="{R}"><dimension ref="A1"/>'
        '<sheetViews><sheetView tabSelected="1" workbookViewId="0"/></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15"/><sheetData/>'
        '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
        "</worksheet>"
    )
    styles = (
        f'<styleSheet xmlns="{main}">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/><family val="2"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )
    return zipped(
        {
            "[Content_Types].xml": types(
                XML_TYPES,
                {
                    "/xl/workbook.xml": f"{ml}.sheet.main+xml",
                    "/xl/worksheets/sheet1.xml": f"{ml}.worksheet+xml",
                    "/xl/styles.xml": f"{ml}.styles+xml",
                    **PROPERTY_TYPES,
                },
            ),
            "_rels/.rels": rels(
                ("rId1", f"{DOC}/relationships/officeDocument", "xl/workbook.xml"),
                *PACKAGE_RELS,
            ),
            "xl/workbook.xml": workbook,
            "xl/_rels/workbook.xml.rels": rels(
                ("rId1", f"{R}/worksheet", "worksheets/sheet1.xml"),
                ("rId2", f"{R}/styles", "styles.xml"),
            ),
            "xl/worksheets/sheet1.xml": worksheet,
            "xl/styles.xml": styles,
            **properties(title, "Microsoft Excel"),
        }
    )


# PowerPoint


def group() -> str:
    return (
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
    )


def placeholder(
    ident: int,
    name: str,
    ph: str,
    box: tuple[int, int, int, int] | None = None,
    body: str = "",
    style: str = "<a:lstStyle/>",
    paragraphs: str = '<a:p><a:endParaRPr lang="en-US" dirty="0"/></a:p>',
) -> str:
    frame = (
        f'<a:xfrm><a:off x="{box[0]}" y="{box[1]}"/><a:ext cx="{box[2]}" cy="{box[3]}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        if box
        else ""
    )
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{ident}" name="{name}"/>'
        '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        f"<p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr>{frame}</p:spPr>"
        f"<p:txBody>{body or '<a:bodyPr/>'}{style}{paragraphs}</p:txBody></p:sp>"
    )


def prompt(text: str, level: int = 0) -> str:
    props = f'<a:pPr lvl="{level}"/>' if level else ""
    return f'<a:p>{props}<a:r><a:rPr lang="en-US"/><a:t>{text}</a:t></a:r></a:p>'


def level(n: int, margin: int, size: int, bullet: bool) -> str:
    bullets = (
        '<a:buFont typeface="Arial" panose="020B0604020202020204"/><a:buChar char="&#8226;"/>'
        if bullet
        else "<a:buNone/>"
    )
    space = (
        '<a:spcBef><a:spcPts val="1000"/></a:spcBef>'
        if bullet
        else '<a:spcBef><a:spcPct val="0"/></a:spcBef>'
    )
    indent = f' marL="{margin}" indent="-228600"' if bullet else ""
    return (
        f'<a:lvl{n}pPr{indent} algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" '
        'latinLnBrk="0" hangingPunct="1"><a:lnSpc><a:spcPct val="90000"/></a:lnSpc>'
        f"{space}{bullets}"
        f'<a:defRPr sz="{size}" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
        f'<a:latin typeface="+{"mn" if bullet else "mj"}-lt"/>'
        f'<a:ea typeface="+{"mn" if bullet else "mj"}-ea"/>'
        f'<a:cs typeface="+{"mn" if bullet else "mj"}-cs"/></a:defRPr></a:lvl{n}pPr>'
    )


def theme() -> str:
    colours = {
        "dk1": '<a:sysClr val="windowText" lastClr="000000"/>',
        "lt1": '<a:sysClr val="window" lastClr="FFFFFF"/>',
        "dk2": '<a:srgbClr val="1F2937"/>',
        "lt2": '<a:srgbClr val="F3F4F6"/>',
        "accent1": '<a:srgbClr val="2F5BEA"/>',
        "accent2": '<a:srgbClr val="E8773A"/>',
        "accent3": '<a:srgbClr val="2E9E6B"/>',
        "accent4": '<a:srgbClr val="C9A227"/>',
        "accent5": '<a:srgbClr val="7A5AE0"/>',
        "accent6": '<a:srgbClr val="D2465B"/>',
        "hlink": '<a:srgbClr val="2F5BEA"/>',
        "folHlink": '<a:srgbClr val="7A5AE0"/>',
    }
    scheme = "".join(f"<a:{name}>{value}</a:{name}>" for name, value in colours.items())
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = (
        f'<a:ln w="{{w}}" cap="flat" cmpd="sng" algn="ctr">{fill}'
        '<a:prstDash val="solid"/><a:miter lim="800000"/></a:ln>'
    )
    return (
        f'<a:theme xmlns:a="{A}" name="Aether">'
        f'<a:themeElements><a:clrScheme name="Aether">{scheme}</a:clrScheme>'
        '<a:fontScheme name="Aether">'
        '<a:majorFont><a:latin typeface="Calibri Light"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>'
        "</a:fontScheme>"
        '<a:fmtScheme name="Aether">'
        f"<a:fillStyleLst>{fill * 3}</a:fillStyleLst>"
        f"<a:lnStyleLst>{''.join(line.format(w=w) for w in (6350, 12700, 19050))}</a:lnStyleLst>"
        f"<a:effectStyleLst>{'<a:effectStyle><a:effectLst/></a:effectStyle>' * 3}</a:effectStyleLst>"
        f"<a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst>"
        "</a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>"
    )


TITLE_BOX = (838200, 365125, 10515600, 1325563)
BODY_BOX = (838200, 1825625, 10515600, 4351338)
CENTER_TITLE = (1524000, 1122363, 9144000, 2387600)
SUBTITLE = (1524000, 3602038, 9144000, 1655762)
LAYOUT_CONTENT = "../slideLayouts/slideLayout2.xml"


def title_slide() -> str:
    return (
        f"<p:sld {NS}><p:cSld><p:spTree>{group()}"
        + placeholder(2, "Title 1", '<p:ph type="ctrTitle"/>')
        + placeholder(3, "Subtitle 2", '<p:ph type="subTitle" idx="1"/>')
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


def content_slide() -> str:
    """A new slide: a title and a body, from the Title and Content layout."""
    return (
        f"<p:sld {NS}><p:cSld><p:spTree>{group()}"
        + placeholder(2, "Title 1", '<p:ph type="title"/>')
        + placeholder(3, "Content Placeholder 2", '<p:ph idx="1"/>')
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


def deck(title: str = "") -> bytes:
    pml = "application/vnd.openxmlformats-officedocument.presentationml"
    master = (
        f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/>'
        f"</p:bgRef></p:bg><p:spTree>{group()}"
        + placeholder(
            2,
            "Title Placeholder 1",
            '<p:ph type="title"/>',
            TITLE_BOX,
            '<a:bodyPr vert="horz" lIns="91440" tIns="45720" rIns="91440" bIns="45720" '
            'rtlCol="0" anchor="ctr"><a:normAutofit/></a:bodyPr>',
            paragraphs=prompt("Click to edit Master title style"),
        )
        + placeholder(
            3,
            "Text Placeholder 2",
            '<p:ph type="body" idx="1"/>',
            BODY_BOX,
            '<a:bodyPr vert="horz" lIns="91440" tIns="45720" rIns="91440" bIns="45720" '
            'rtlCol="0"><a:normAutofit/></a:bodyPr>',
            paragraphs=prompt("Click to edit Master text styles") + prompt("Second level", 1),
        )
        + "</p:spTree></p:cSld>"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
        'folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
        '<p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst>'
        "<p:txStyles>"
        f"<p:titleStyle>{level(1, 0, 4400, False)}</p:titleStyle>"
        f"<p:bodyStyle>{level(1, 228600, 2800, True)}{level(2, 685800, 2400, True)}"
        f"{level(3, 1143000, 2000, True)}</p:bodyStyle>"
        '<p:otherStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:otherStyle>'
        "</p:txStyles></p:sldMaster>"
    )
    centered_title = (
        '<a:lstStyle><a:lvl1pPr algn="ctr"><a:defRPr sz="6000"/></a:lvl1pPr></a:lstStyle>'
    )
    centered_sub = (
        '<a:lstStyle><a:lvl1pPr marL="0" indent="0" algn="ctr"><a:buNone/>'
        '<a:defRPr sz="2400"/></a:lvl1pPr></a:lstStyle>'
    )
    layout_title = (
        f'<p:sldLayout {NS} type="title" preserve="1"><p:cSld name="Title Slide"><p:spTree>'
        + group()
        + placeholder(
            2,
            "Title 1",
            '<p:ph type="ctrTitle"/>',
            CENTER_TITLE,
            '<a:bodyPr anchor="b"/>',
            centered_title,
            prompt("Click to add title"),
        )
        + placeholder(
            3,
            "Subtitle 2",
            '<p:ph type="subTitle" idx="1"/>',
            SUBTITLE,
            "<a:bodyPr/>",
            centered_sub,
            prompt("Click to add subtitle"),
        )
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
    )
    layout_content = (
        f'<p:sldLayout {NS} type="obj" preserve="1"><p:cSld name="Title and Content">'
        f"<p:spTree>{group()}"
        + placeholder(2, "Title 1", '<p:ph type="title"/>', paragraphs=prompt("Click to add title"))
        + placeholder(
            3, "Content Placeholder 2", '<p:ph idx="1"/>', paragraphs=prompt("Click to add text")
        )
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
    )
    presentation = (
        f'<p:presentation {NS} saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    )
    layout_rel = (("rId1", f"{R}/slideMaster", "../slideMasters/slideMaster1.xml"),)
    return zipped(
        {
            "[Content_Types].xml": types(
                XML_TYPES,
                {
                    "/ppt/presentation.xml": f"{pml}.presentation.main+xml",
                    "/ppt/slideMasters/slideMaster1.xml": f"{pml}.slideMaster+xml",
                    "/ppt/slideLayouts/slideLayout1.xml": f"{pml}.slideLayout+xml",
                    "/ppt/slideLayouts/slideLayout2.xml": f"{pml}.slideLayout+xml",
                    "/ppt/slides/slide1.xml": f"{pml}.slide+xml",
                    "/ppt/theme/theme1.xml": "application/vnd.openxmlformats-officedocument.theme+xml",
                    "/ppt/presProps.xml": f"{pml}.presProps+xml",
                    "/ppt/viewProps.xml": f"{pml}.viewProps+xml",
                    "/ppt/tableStyles.xml": f"{pml}.tableStyles+xml",
                    **PROPERTY_TYPES,
                },
            ),
            "_rels/.rels": rels(
                ("rId1", f"{DOC}/relationships/officeDocument", "ppt/presentation.xml"),
                *PACKAGE_RELS,
            ),
            "ppt/presentation.xml": presentation,
            "ppt/_rels/presentation.xml.rels": rels(
                ("rId1", f"{R}/slideMaster", "slideMasters/slideMaster1.xml"),
                ("rId2", f"{R}/slide", "slides/slide1.xml"),
                ("rId3", f"{R}/presProps", "presProps.xml"),
                ("rId4", f"{R}/viewProps", "viewProps.xml"),
                ("rId5", f"{R}/theme", "theme/theme1.xml"),
                ("rId6", f"{R}/tableStyles", "tableStyles.xml"),
            ),
            "ppt/presProps.xml": f"<p:presentationPr {NS}/>",
            "ppt/viewProps.xml": (
                f'<p:viewPr {NS}><p:normalViewPr><p:restoredLeft sz="15620"/>'
                '<p:restoredTop sz="94660"/></p:normalViewPr>'
                '<p:gridSpacing cx="76200" cy="76200"/></p:viewPr>'
            ),
            "ppt/tableStyles.xml": (
                f'<a:tblStyleLst xmlns:a="{A}" def="{{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}}"/>'
            ),
            "ppt/slideMasters/slideMaster1.xml": master,
            "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(
                ("rId1", f"{R}/slideLayout", "../slideLayouts/slideLayout1.xml"),
                ("rId2", f"{R}/slideLayout", "../slideLayouts/slideLayout2.xml"),
                ("rId3", f"{R}/theme", "../theme/theme1.xml"),
            ),
            "ppt/slideLayouts/slideLayout1.xml": layout_title,
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(*layout_rel),
            "ppt/slideLayouts/slideLayout2.xml": layout_content,
            "ppt/slideLayouts/_rels/slideLayout2.xml.rels": rels(*layout_rel),
            "ppt/slides/slide1.xml": title_slide(),
            "ppt/slides/_rels/slide1.xml.rels": rels(
                ("rId1", f"{R}/slideLayout", "../slideLayouts/slideLayout1.xml")
            ),
            "ppt/theme/theme1.xml": theme(),
            **properties(title, "Microsoft Office PowerPoint"),
        }
    )


BUILDERS = {"word": (word, ".docx"), "sheet": (sheet, ".xlsx"), "slides": (deck, ".pptx")}

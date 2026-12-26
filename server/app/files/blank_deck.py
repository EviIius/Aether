"""A new deck, as PowerPoint starts one: 16:9, with a theme, a master, one empty title slide, and
the nine layouts that people know by name. Places and sizes are those of PowerPoint's own blank
deck; the colours are Aether's."""

# ruff: noqa: E501 - XML parts read better whole.
from __future__ import annotations

from .blank_parts import (
    DOC,
    PACKAGE_RELS,
    PROPERTY_TYPES,
    XML_TYPES,
    R,
    properties,
    rels,
    types,
    zipped,
)

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
PML = "application/vnd.openxmlformats-officedocument.presentationml"
NS = f'xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}"'

Box = tuple[int, int, int, int]
TITLE: Box = (838200, 365125, 10515600, 1325563)
BODY: Box = (838200, 1825625, 10515600, 4351338)
LEFT: Box = (838200, 1825625, 5181600, 4351338)
RIGHT: Box = (6172200, 1825625, 5181600, 4351338)
CAPTION: Box = (839788, 457200, 3932237, 1600200)
UNDER_CAPTION: Box = (839788, 2057400, 3932237, 3811588)
BESIDE_CAPTION: Box = (5183188, 987425, 6172200, 4873625)
EMPTY = '<a:p><a:endParaRPr lang="en-US" dirty="0"/></a:p>'
INSETS = 'vert="horz" lIns="91440" tIns="45720" rIns="91440" bIns="45720" rtlCol="0"'
GREY = '<a:solidFill><a:schemeClr val="tx1"><a:tint val="75000"/></a:schemeClr></a:solidFill>'
PLAIN = '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'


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
    box: Box | None = None,
    body: str = "<a:bodyPr/>",
    style: str = "<a:lstStyle/>",
    paragraphs: str = EMPTY,
) -> str:
    x, y, w, h = box or (0, 0, 0, 0)
    frame = (
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    )
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{ident}" name="{name} {ident - 1}"/>'
        '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        f"<p:nvPr><p:ph {ph}/></p:nvPr></p:nvSpPr><p:spPr>{frame if box else ''}</p:spPr>"
        f"<p:txBody>{body}{style}{paragraphs}</p:txBody></p:sp>"
    )


def prompt(*lines: str) -> str:
    """What stands in a place of a layout, each line a level lower."""
    return "".join(
        f'<a:p><a:pPr lvl="{n}"/><a:r><a:rPr lang="en-US"/><a:t>{line}</a:t></a:r></a:p>'
        for n, line in enumerate(lines)
    )


def level(n: int, size: int, face: str = "mn", bullet: bool = False) -> str:
    """How the master writes a level: a title, a point, or the text of a box."""
    left = f' marL="{457200 * (n - 1) + (228600 if bullet else 0)}"'
    indent = ' indent="-228600"' if bullet else ""
    before = f'<a:spcPts val="{1000 if n == 1 else 500}"/>' if bullet else '<a:spcPct val="0"/>'
    spacing = (
        f'<a:lnSpc><a:spcPct val="90000"/></a:lnSpc><a:spcBef>{before}</a:spcBef>'
        if bullet or face == "mj"
        else ""
    )
    mark = (
        '<a:buFont typeface="Arial" panose="020B0604020202020204"/><a:buChar char="&#8226;"/>'
        if bullet
        else "<a:buNone/>"
        if face == "mj"
        else ""
    )
    return (
        f'<a:lvl{n}pPr{left if face == "mn" else ""}{indent} algn="l" defTabSz="914400" rtl="0" '
        f'eaLnBrk="1" latinLnBrk="0" hangingPunct="1">{spacing}{mark}'
        f'<a:defRPr sz="{size}" kern="1200">{PLAIN}<a:latin typeface="+{face}-lt"/>'
        f'<a:ea typeface="+{face}-ea"/><a:cs typeface="+{face}-cs"/></a:defRPr></a:lvl{n}pPr>'
    )


def own(sizes: str, align: str = "", colour: str = "", bold: bool = False) -> str:
    """A list style without marks, for the text under titles and beside pictures."""
    look = f' algn="{align}"' if align else ""
    weight = ' b="1"' if bold else ""
    levels = "".join(
        f'<a:lvl{n}pPr marL="{457200 * (n - 1)}" indent="0"{look}><a:buNone/>'
        f'<a:defRPr sz="{size}00"{weight}>{colour}</a:defRPr></a:lvl{n}pPr>'
        for n, size in enumerate(nine(sizes), 1)
    )
    return f"<a:lstStyle>{levels}</a:lstStyle>"


def sized(sizes: str) -> str:
    """The marks stay, in other sizes."""
    levels = "".join(
        f'<a:lvl{n}pPr><a:defRPr sz="{size}00"/></a:lvl{n}pPr>'
        for n, size in enumerate(nine(sizes), 1)
    )
    return f"<a:lstStyle>{levels}</a:lstStyle>"


def nine(sizes: str) -> list[str]:
    """For each of the nine levels its size; the last one said goes on."""
    said = sizes.split()
    return [*said, *[said[-1]] * (9 - len(said))]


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


def footers(first: int, numbers: tuple[int, int, int], boxes: bool = False) -> str:
    """The date, the footer and the slide number: on a slide once it has them."""
    small = f'<a:defRPr sz="1200">{GREY}</a:defRPr></a:lvl1pPr></a:lstStyle>'
    middle = f'<a:bodyPr {INSETS} anchor="ctr"/>' if boxes else "<a:bodyPr/>"
    day = (
        '<a:p><a:fld id="{6E2B4C0A-3D51-4F7E-9A66-1C0B7D5E2F01}" type="datetimeFigureOut">'
        '<a:rPr lang="en-US"/><a:t>1/1/2026</a:t></a:fld><a:endParaRPr lang="en-US"/></a:p>'
    )
    count = (
        '<a:p><a:fld id="{8D1F0B72-5C3E-4A19-8E47-92A6C4D3B502}" type="slidenum">'
        '<a:rPr lang="en-US"/><a:t>&#8249;#&#8250;</a:t></a:fld><a:endParaRPr lang="en-US"/></a:p>'
    )
    some = (
        ("Date Placeholder", 'type="dt" sz="half"', 838200, 2743200, "l", day),
        ("Footer Placeholder", 'type="ftr" sz="quarter"', 4038600, 4114800, "ctr", EMPTY),
        ("Slide Number Placeholder", 'type="sldNum" sz="quarter"', 8610600, 2743200, "r", count),
    )
    return "".join(
        placeholder(
            first + at,
            name,
            f'{seat} idx="{number}"',
            (x, 6356350, w, 365125) if boxes else None,
            middle,
            f'<a:lstStyle><a:lvl1pPr algn="{align}">{small}' if boxes else "<a:lstStyle/>",
            text,
        )
        for at, (number, (name, seat, x, w, align, text)) in enumerate(
            zip(numbers, some, strict=True)
        )
    )


def layout(kind: str, name: str, *shapes: str) -> str:
    return (
        f'<p:sldLayout {NS} type="{kind}" preserve="1"><p:cSld name="{name}"><p:spTree>{group()}'
        + "".join(shapes)
        + footers(len(shapes) + 2, (10, 11, 12))
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
    )


def layouts() -> list[str]:
    words = prompt(
        "Click to add text", "Second level", "Third level", "Fourth level", "Fifth level"
    )
    asked = prompt("Click to add title")
    title = placeholder(2, "Title", 'type="title"', paragraphs=asked)

    def text(n: int, seat: str, box: Box, style: str, body: str = "<a:bodyPr/>") -> str:
        return placeholder(
            n, "Text Placeholder", seat, box, body, style, prompt("Click to add text")
        )

    def content(n: int, seat: str, box: Box | None, style: str = "<a:lstStyle/>") -> str:
        return placeholder(n, "Content Placeholder", seat, box, style=style, paragraphs=words)

    def heading(box: Box, size: str, seat: str = "title", align: str = "") -> str:
        side = f' algn="{align}"' if align else ""
        look = f'<a:lstStyle><a:lvl1pPr{side}><a:defRPr sz="{size}00"/></a:lvl1pPr></a:lstStyle>'
        return placeholder(2, "Title", f'type="{seat}"', box, '<a:bodyPr anchor="b"/>', look, asked)

    low, small = '<a:bodyPr anchor="b"/>', own("16 14 12 10")
    return [
        layout(
            *("title", "Title Slide"),
            heading((1524000, 1122363, 9144000, 2387600), "60", "ctrTitle", "ctr"),
            placeholder(
                *(3, "Subtitle", 'type="subTitle" idx="1"', (1524000, 3602038, 9144000, 1655762)),
                *("<a:bodyPr/>", own("24 20 18 16", "ctr"), prompt("Click to add subtitle")),
            ),
        ),
        layout("obj", "Title and Content", title, content(3, 'idx="1"', None)),
        layout(
            *("secHead", "Section Header"),
            heading((831850, 1709738, 10515600, 2852737), "60"),
            text(
                *(3, 'type="body" idx="1"', (831850, 4589463, 10515600, 1500187)),
                own("24 20 18 16", colour=GREY),
            ),
        ),
        layout(
            *("twoObj", "Two Content"),
            title,
            content(3, 'sz="half" idx="1"', LEFT),
            content(4, 'sz="half" idx="2"', RIGHT),
        ),
        layout(
            *("twoTxTwoObj", "Comparison"),
            placeholder(2, "Title", 'type="title"', (839788, *TITLE[1:]), paragraphs=asked),
            text(
                *(3, 'type="body" idx="1"', (839788, 1681163, 5157787, 823912)),
                *(own("24 20 18 16", bold=True), low),
            ),
            content(4, 'sz="half" idx="2"', (839788, 2505075, 5157787, 3684588)),
            text(
                *(5, 'type="body" sz="quarter" idx="3"', (6172200, 1681163, 5183188, 823912)),
                *(own("24 20 18 16", bold=True), low),
            ),
            content(6, 'sz="quarter" idx="4"', (6172200, 2505075, 5183188, 3684588)),
        ),
        layout("titleOnly", "Title Only", title),
        layout("blank", "Blank"),
        layout(
            *("objTx", "Content with Caption"),
            heading(CAPTION, "32"),
            content(3, 'idx="1"', BESIDE_CAPTION, sized("32 28 24 20")),
            text(4, 'type="body" sz="half" idx="2"', UNDER_CAPTION, small),
        ),
        layout(
            *("picTx", "Picture with Caption"),
            heading(CAPTION, "32"),
            placeholder(
                *(3, "Picture Placeholder", 'type="pic" idx="1"', BESIDE_CAPTION),
                *("<a:bodyPr/>", own("32 28 24 20"), prompt("Click to add picture")),
            ),
            text(4, 'type="body" sz="half" idx="2"', UNDER_CAPTION, small),
        ),
    ]


def master(count: int) -> str:
    listed = "".join(
        f'<p:sldLayoutId id="{2147483649 + n}" r:id="rId{n + 1}"/>' for n in range(count)
    )
    names = "".join(
        f' {key}="{value}"'
        for key, value in {
            **{"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"},
            **{f"accent{n}": f"accent{n}" for n in range(1, 7)},
            **{"hlink": "hlink", "folHlink": "folHlink"},
        }.items()
    )
    fits = "<a:normAutofit/></a:bodyPr>"
    points = "".join(
        level(n, int(size) * 100, bullet=True) for n, size in enumerate(nine("28 24 20 18"), 1)
    )
    return (
        f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/>'
        f"</p:bgRef></p:bg><p:spTree>{group()}"
        + placeholder(
            *(
                2,
                "Title Placeholder",
                'type="title"',
                TITLE,
                f'<a:bodyPr {INSETS} anchor="ctr">{fits}',
            ),
            paragraphs=prompt("Click to edit Master title style"),
        )
        + placeholder(
            *(3, "Text Placeholder", 'type="body" idx="1"', BODY, f"<a:bodyPr {INSETS}>{fits}"),
            paragraphs=prompt(
                "Click to edit Master text styles",
                *(f"{one} level" for one in ("Second", "Third", "Fourth", "Fifth")),
            ),
        )
        + footers(4, (2, 3, 4), boxes=True)
        + f"</p:spTree></p:cSld><p:clrMap{names}/><p:sldLayoutIdLst>{listed}</p:sldLayoutIdLst>"
        f"<p:txStyles><p:titleStyle>{level(1, 4400, 'mj')}</p:titleStyle>"
        f"<p:bodyStyle>{points}</p:bodyStyle><p:otherStyle>{boxes()}</p:otherStyle>"
        "</p:txStyles></p:sldMaster>"
    )


def boxes() -> str:
    """How the text of a box looks, and of all that says nothing itself."""
    first = '<a:defPPr><a:defRPr lang="en-US"/></a:defPPr>'
    return first + "".join(level(n, 1800) for n in range(1, 10))


def deck(title: str = "") -> bytes:
    made = layouts()
    slide = (
        f"<p:sld {NS}><p:cSld><p:spTree>{group()}"
        + placeholder(2, "Title", 'type="ctrTitle"')
        + placeholder(3, "Subtitle", 'type="subTitle" idx="1"')
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )
    presentation = (
        f'<p:presentation {NS} saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/>'
        f"<p:defaultTextStyle>{boxes()}</p:defaultTextStyle></p:presentation>"
    )
    names = [f"slideLayouts/slideLayout{n}.xml" for n in range(1, len(made) + 1)]
    above = rels(("rId1", f"{R}/slideMaster", "../slideMasters/slideMaster1.xml"))
    parts: dict[str, str] = {}
    for name, one in zip(names, made, strict=True):
        parts[f"ppt/{name}"] = one
        parts[f"ppt/{name.replace('/', '/_rels/')}.rels"] = above
    kinds = {
        "/ppt/presentation.xml": f"{PML}.presentation.main+xml",
        "/ppt/slideMasters/slideMaster1.xml": f"{PML}.slideMaster+xml",
        **{f"/ppt/{name}": f"{PML}.slideLayout+xml" for name in names},
        "/ppt/slides/slide1.xml": f"{PML}.slide+xml",
        "/ppt/theme/theme1.xml": "application/vnd.openxmlformats-officedocument.theme+xml",
        "/ppt/presProps.xml": f"{PML}.presProps+xml",
        "/ppt/viewProps.xml": f"{PML}.viewProps+xml",
        "/ppt/tableStyles.xml": f"{PML}.tableStyles+xml",
        **PROPERTY_TYPES,
    }
    return zipped(
        {
            "[Content_Types].xml": types(XML_TYPES, kinds),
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
            "ppt/slideMasters/slideMaster1.xml": master(len(made)),
            "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(
                *((f"rId{n}", f"{R}/slideLayout", f"../{name}") for n, name in enumerate(names, 1)),
                (f"rId{len(names) + 1}", f"{R}/theme", "../theme/theme1.xml"),
            ),
            **parts,
            "ppt/slides/slide1.xml": slide,
            "ppt/slides/_rels/slide1.xml.rels": rels(
                ("rId1", f"{R}/slideLayout", "../slideLayouts/slideLayout1.xml")
            ),
            "ppt/theme/theme1.xml": theme(),
            **properties(title, "Microsoft Office PowerPoint"),
        }
    )

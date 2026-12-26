"""A new deck, as PowerPoint starts one: 16:9, with a theme, a master, one empty title slide, and
the nine layouts that people know by name. Places and sizes are those of PowerPoint's own blank
deck; the colours are Aether's."""

# ruff: noqa: E501 - XML parts read better whole.
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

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


@dataclass(frozen=True)
class Design:
    """How the slides of a deck look: its theme, its layouts with the title slide's first, and its
    master, which is told how many layouts there are."""

    theme: str
    layouts: list[str]
    master: Callable[[int], str]
    table: str = ""  # A table style of its own.
    style: str = "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"  # What new tables have.
    size: tuple[int, int] = (12192000, 6858000)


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


# The theme's own colours; black and white are the system's.
COLOURS = {
    **{"dk2": "1F2937", "lt2": "F3F4F6", "accent1": "2F5BEA", "accent2": "E8773A"},
    **{"accent3": "2E9E6B", "accent4": "C9A227", "accent5": "7A5AE0", "accent6": "D2465B"},
    **{"hlink": "2F5BEA", "folHlink": "7A5AE0"},
}


def theme(
    name: str = "Aether",
    own: dict[str, str] | None = None,
    title: str = "Calibri Light",
    words: str = "Calibri",
) -> str:
    """`own`: its colours. `title` and `words`: the fonts of its titles and of all else."""
    colours = {
        "dk1": '<a:sysClr val="windowText" lastClr="000000"/>',
        "lt1": '<a:sysClr val="window" lastClr="FFFFFF"/>',
        **{key: f'<a:srgbClr val="{value}"/>' for key, value in (own or COLOURS).items()},
    }
    scheme = "".join(f"<a:{name}>{value}</a:{name}>" for name, value in colours.items())
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = (
        f'<a:ln w="{{w}}" cap="flat" cmpd="sng" algn="ctr">{fill}'
        '<a:prstDash val="solid"/><a:miter lim="800000"/></a:ln>'
    )
    return (
        f'<a:theme xmlns:a="{A}" name="{name}">'
        f'<a:themeElements><a:clrScheme name="{name}">{scheme}</a:clrScheme>'
        f'<a:fontScheme name="{name}">'
        f'<a:majorFont><a:latin typeface="{title}"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        f'<a:minorFont><a:latin typeface="{words}"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>'
        "</a:fontScheme>"
        f'<a:fmtScheme name="{name}">'
        f"<a:fillStyleLst>{fill * 3}</a:fillStyleLst>"
        f"<a:lnStyleLst>{''.join(line.format(w=w) for w in (6350, 12700, 19050))}</a:lnStyleLst>"
        f"<a:effectStyleLst>{'<a:effectStyle><a:effectLst/></a:effectStyle>' * 3}</a:effectStyleLst>"
        f"<a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst>"
        "</a:fmtScheme></a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>"
    )


# Where from, how wide, and to which side.
Places = tuple[tuple[int, int, str], tuple[int, int, str], tuple[int, int, str]]
PLACES: Places = ((838200, 2743200, "l"), (4038600, 4114800, "ctr"), (8610600, 2743200, "r"))


# The date, the footer and the number of a slide: a name, which place it is, and its words.
FOOT = (
    (
        "Date Placeholder",
        'type="dt" sz="half"',
        '<a:p><a:fld id="{6E2B4C0A-3D51-4F7E-9A66-1C0B7D5E2F01}" type="datetimeFigureOut">'
        '<a:rPr lang="en-US"/><a:t>1/1/2026</a:t></a:fld><a:endParaRPr lang="en-US"/></a:p>',
    ),
    ("Footer Placeholder", 'type="ftr" sz="quarter"', EMPTY),
    (
        "Slide Number Placeholder",
        'type="sldNum" sz="quarter"',
        '<a:p><a:fld id="{8D1F0B72-5C3E-4A19-8E47-92A6C4D3B502}" type="slidenum">'
        '<a:rPr lang="en-US"/><a:t>&#8249;#&#8250;</a:t></a:fld><a:endParaRPr lang="en-US"/></a:p>',
    ),
)


def footers(
    first: int, numbers: tuple[int, int, int], places: Places | None = None, size: int = 12
) -> str:
    """What stands at the foot of a slide, once it has that. `places` is where a master has it."""
    middle = f'<a:bodyPr {INSETS} anchor="ctr"/>' if places else "<a:bodyPr/>"

    def style(align: str) -> str:
        return (
            f'<a:lstStyle><a:lvl1pPr algn="{align}"><a:defRPr sz="{size}00">{GREY}</a:defRPr>'
            "</a:lvl1pPr></a:lstStyle>"
        )

    return "".join(
        placeholder(
            first + at,
            name,
            f'{seat} idx="{number}"',
            (place[0], 6356350, place[1], 365125) if place else None,
            middle,
            style(place[2]) if place else "<a:lstStyle/>",
            text,
        )
        for at, (number, (name, seat, text), place) in enumerate(
            zip(numbers, FOOT, places or (None,) * 3, strict=True)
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


def mapping() -> str:
    """Which of the theme's colours a slide means by its names for them."""
    names = {
        **{"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"},
        **{f"accent{n}": f"accent{n}" for n in range(1, 7)},
        **{"hlink": "hlink", "folHlink": "folHlink"},
    }
    return f"<p:clrMap{''.join(f' {key}="{value}"' for key, value in names.items())}/>"


def master(count: int) -> str:
    listed = "".join(
        f'<p:sldLayoutId id="{2147483649 + n}" r:id="rId{n + 1}"/>' for n in range(count)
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
        + footers(4, (2, 3, 4), PLACES)
        + f"</p:spTree></p:cSld>{mapping()}<p:sldLayoutIdLst>{listed}</p:sldLayoutIdLst>"
        f"<p:txStyles><p:titleStyle>{level(1, 4400, 'mj')}</p:titleStyle>"
        f"<p:bodyStyle>{points}</p:bodyStyle><p:otherStyle>{boxes()}</p:otherStyle>"
        "</p:txStyles></p:sldMaster>"
    )


def boxes() -> str:
    """How the text of a box looks, and of all that says nothing itself."""
    first = '<a:defPPr><a:defRPr lang="en-US"/></a:defPPr>'
    return first + "".join(level(n, 1800) for n in range(1, 10))


def deck(title: str = "", design: Design | None = None, made_at: datetime | None = None) -> bytes:
    """A deck with one empty title slide, in PowerPoint's plain design or another one."""
    look = design or Design(theme(), layouts(), master)
    made = look.layouts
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
        f'<p:sldSz cx="{look.size[0]}" cy="{look.size[1]}"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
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
                f'<a:tblStyleLst xmlns:a="{A}" def="{look.style}">{look.table}</a:tblStyleLst>'
            ),
            "ppt/slideMasters/slideMaster1.xml": look.master(len(made)),
            "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(
                *((f"rId{n}", f"{R}/slideLayout", f"../{name}") for n, name in enumerate(names, 1)),
                (f"rId{len(names) + 1}", f"{R}/theme", "../theme/theme1.xml"),
            ),
            **parts,
            "ppt/slides/slide1.xml": slide,
            "ppt/slides/_rels/slide1.xml.rels": rels(
                ("rId1", f"{R}/slideLayout", "../slideLayouts/slideLayout1.xml")
            ),
            "ppt/theme/theme1.xml": look.theme,
            **properties(title, "Microsoft Office PowerPoint", made_at),
        }
    )

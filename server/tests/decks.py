"""Small invented decks for the tests, written as PowerPoint writes them: one master, one
layout, and shapes, tables and charts on slides."""

import io
import zipfile
from binascii import crc32
from collections.abc import Sequence
from xml.sax.saxutils import escape

from PIL import Image

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = f'xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"'
STRIPES = "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"  # Medium Style 2 - Accent 1.
OFFICE = {
    "dk1": "000000", "lt1": "FFFFFF", "dk2": "44546A", "lt2": "E7E6E6", "accent1": "4472C4",
    "accent2": "ED7D31", "accent3": "A5A5A5", "accent4": "FFC000", "accent5": "5B9BD5",
    "accent6": "70AD47", "hlink": "0563C1", "folHlink": "954F72",
}  # fmt: skip
Runs = str | list[str]


def emu(inches: float) -> int:
    return round(inches * 914400)


def paragraphs(words: Runs, look: str = "", props: str = "") -> str:
    lines = [words] if isinstance(words, str) else words
    return "".join(
        f"<a:p>{props}"
        + (f'<a:r><a:rPr lang="en-US"{look}/><a:t>{escape(line)}</a:t></a:r>' if line else "")
        + '<a:endParaRPr lang="en-US"/></a:p>'
        for line in lines
    )


def shape(
    at: tuple[float, float, float, float],
    words: Runs = "",
    *,
    kind: str = "rect",
    guides: str = "",
    look: str = "",
    text: str = "",
    body: str = "",
    seat: str = "",
    style: str = "",
    name: str = "Shape",
) -> str:
    """A shape at x, y, w, h in inches. `look`: its fill and line; `text`: ready paragraphs;
    `seat`: the placeholder it is; `style`: the theme's looks it names."""
    x, y, w, h = (emu(one) for one in at)
    ident = crc32(repr((at, name)).encode()) % 9999 + 2
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{ident}" name="{name}"/><p:cNvSpPr/>'
        f"<p:nvPr>{seat}</p:nvPr></p:nvSpPr><p:spPr>"
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/>'
        f'</a:xfrm><a:prstGeom prst="{kind}"><a:avLst>{guides}</a:avLst></a:prstGeom>{look}'
        f"</p:spPr>{style}"
        f"<p:txBody><a:bodyPr{body}/><a:lstStyle/>{text or paragraphs(words)}</p:txBody></p:sp>"
    )


def solid(colour: str, change: str = "") -> str:
    """A fill: an RGB value or one of the theme's, with what is done to it."""
    known = colour in OFFICE or colour in ("bg1", "tx1", "bg2", "tx2")
    tag = "schemeClr" if known else "srgbClr"
    return f'<a:solidFill><a:{tag} val="{colour}">{change}</a:{tag}></a:solidFill>'


def table(
    rows: list[list[str]],
    *,
    at: tuple[float, float] = (1, 1),
    wide: float = 2,
    high: float = 0.5,
    style: str = STRIPES,
    flags: str = ' firstRow="1" bandRow="1"',
    cells: dict[tuple[int, int], str] | None = None,
    looks: dict[tuple[int, int], str] | None = None,
) -> str:
    """A table on a slide. `cells`: attributes of single cells (row, column); `looks`: their
    fills and lines."""
    body = ""
    for r, row in enumerate(rows):
        body += f'<a:tr h="{emu(high)}">'
        for column, words in enumerate(row):
            more = (cells or {}).get((r, column), "")
            look = (looks or {}).get((r, column), "")
            body += (
                f"<a:tc{more}><a:txBody><a:bodyPr/><a:lstStyle/>{paragraphs(words)}</a:txBody>"
                f"<a:tcPr>{look}</a:tcPr></a:tc>"
            )
        body += (
            '<a:extLst><a:ext uri="{0D108BD9-81ED-4DB2-BD59-A6C34878D82A}">'
            '<a16:rowId xmlns:a16="http://schemas.microsoft.com/office/drawing/2014/main" '
            f'val="{1000 + r}"/></a:ext></a:extLst></a:tr>'
        )
    columns = f'<a:gridCol w="{emu(wide)}"/>' * len(rows[0])
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="40" name="Table"/><p:cNvGraphicFramePr/>'
        f'<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="{emu(at[0])}" y="{emu(at[1])}"/>'
        f'<a:ext cx="{emu(wide * len(rows[0]))}" cy="{emu(high * len(rows))}"/></p:xfrm><a:graphic>'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f"<a:tbl><a:tblPr{flags}><a:tableStyleId>{style}</a:tableStyleId></a:tblPr>"
        f"<a:tblGrid>{columns}</a:tblGrid>{body}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )


def chart_frame(rid: str, at: tuple[float, float, float, float]) -> str:
    x, y, w, h = (emu(one) for one in at)
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="50" name="Chart"/><p:cNvGraphicFramePr/>'
        f'<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/>'
        f'</p:xfrm><a:graphic><a:graphicData uri="{C}"><c:chart xmlns:c="{C}" r:id="{rid}"/>'
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )


def cache(tag: str, points: list[str | float | None], code: str = "") -> str:
    kind = "num" if code else "str"
    dots = "".join(
        f'<c:pt idx="{n}"><c:v>{escape(str(one))}</c:v></c:pt>'
        for n, one in enumerate(points)
        if one is not None
    )
    return (
        f"<c:{tag}><c:{kind}Ref><c:f>Sheet1!$A$1</c:f><c:{kind}Cache>"
        + (f"<c:formatCode>{code}</c:formatCode>" if code else "")
        + f'<c:ptCount val="{len(points)}"/>{dots}</c:{kind}Cache></c:{kind}Ref></c:{tag}>'
    )


def series(
    name: str,
    values: list[float | None],
    names: list[str] | None = None,
    *,
    at: int = 0,
    code: str = "General",
    more: str = "",
) -> str:
    return (
        f'<c:ser><c:idx val="{at}"/><c:order val="{at}"/>{cache("tx", [name])}{more}'
        + (cache("cat", list(names)) if names else "")
        + cache("val", list(values), code)
        + "</c:ser>"
    )


def chart(
    plot: str,
    *,
    title: str = "",
    axes: bool = True,
    legend: str = "",
    value_axis: str = "",
    category_axis: str = "",
) -> str:
    """A chart part: `plot` is its barChart (or another kind) with `series` in it."""
    lines = (
        f'<c:catAx><c:axId val="1"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        f'<c:delete val="0"/><c:axPos val="b"/>{category_axis}<c:crossAx val="2"/></c:catAx>'
        f'<c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        f'<c:delete val="0"/><c:axPos val="l"/><c:majorGridlines/>{value_axis}<c:crossAx val="1"/>'
        "</c:valAx>"
        if axes
        else ""
    )
    head = (
        f"<c:title><c:tx><c:rich><a:bodyPr/><a:p><a:r><a:t>{escape(title)}</a:t></a:r></a:p>"
        '</c:rich></c:tx></c:title><c:autoTitleDeleted val="0"/>'
        if title
        else '<c:autoTitleDeleted val="1"/>'
    )
    key = f'<c:legend><c:legendPos val="{legend}"/></c:legend>' if legend else ""
    return (
        f'<c:chartSpace xmlns:c="{C}" xmlns:a="{A}" xmlns:r="{R}"><c:chart>{head}'
        f"<c:plotArea><c:layout/>{plot}{lines}</c:plotArea>{key}</c:chart></c:chartSpace>"
    )


def bars(*rows: str, across: bool = False, grouping: str = "clustered", more: str = "") -> str:
    return (
        f'<c:barChart><c:barDir val="{"bar" if across else "col"}"/>'
        f'<c:grouping val="{grouping}"/><c:varyColors val="0"/>{"".join(rows)}{more}'
        '<c:gapWidth val="100"/><c:axId val="1"/><c:axId val="2"/></c:barChart>'
    )


def rels(*items: tuple[str, str, str]) -> str:
    body = "".join(
        f'<Relationship Id="{i}" Type="{t if "://" in t else f"{R}/{t}"}" Target="{target}"/>'
        for i, t, target in items
    )
    head = '<?xml version="1.0" encoding="UTF-8"?>'
    return f'{head}<Relationships xmlns="{RELS}">{body}</Relationships>'


def made(
    *slides: str,
    design: str = "",
    ground: str = "",
    mapping: str = "",
    charts: list[str] | None = None,
    links: dict[str, str] | None = None,
    layout: str = "",
    more: Sequence[tuple[str, str, str | bytes]] = (),
    beside: dict[str, str] | None = None,
    slide_flags: str = "",
    usual: bool = False,
) -> bytes:
    """A deck of these slides. `design`: shapes of the master, seen on each slide, and `layout`
    those of the layout; `ground`: the master's background; `charts` are the parts rId11, rId12, …
    of every slide; `links` the addresses its slides may go to; `more` other parts they have, each
    with its kind and name (rId31, rId32, …); `beside` parts of the parts; `usual`: it says how
    text boxes look, as PowerPoint's own do."""
    tree = (
        '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        "<p:grpSpPr/>{}</p:spTree>"
    )
    colours = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in OFFICE.items())
    names = {
        "bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2",
        **{f"accent{n}": f"accent{n}" for n in range(1, 7)}, "hlink": "hlink",
        "folHlink": "folHlink",
    }  # fmt: skip
    names |= dict(pair.split("=") for pair in mapping.split())
    seen = "".join(f' {key}="{value}"' for key, value in names.items())
    sizes = "".join(
        f'<a:lvl{n}pPr marL="{342900 * n}" indent="-342900"><a:buFont typeface="Arial"/>'
        f'<a:buChar char="•"/><a:defRPr sz="{size}"/></a:lvl{n}pPr>'
        for n, size in ((1, 2800), (2, 2400))
    )
    ids = [f'<p:sldId id="{256 + n}" r:id="rId{10 + n}"/>' for n in range(len(slides))]
    boxes = "".join(
        f'<a:lvl{n}pPr marL="{457200 * (n - 1)}" algn="l"><a:defRPr sz="1800"><a:solidFill>'
        '<a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/></a:defRPr>'
        f"</a:lvl{n}pPr>"
        for n in range(1, 10)
    )
    boxes = f"<p:defaultTextStyle>{boxes}</p:defaultTextStyle>" if usual else ""
    parts: dict[str, str | bytes] = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?><Types '
            'xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.'
            'openxmlformats-officedocument.presentationml.presentation.main+xml"/></Types>'
        ),
        "_rels/.rels": rels(("rId1", "officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": (
            f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
            f"</p:sldMasterIdLst><p:sldIdLst>{''.join(ids)}</p:sldIdLst>"
            f'<p:sldSz cx="12192000" cy="6858000"/>{boxes}</p:presentation>'
        ),
        "ppt/_rels/presentation.xml.rels": rels(
            ("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
            *((f"rId{10 + n}", "slide", f"slides/slide{n + 1}.xml") for n in range(len(slides))),
        ),
        "ppt/slideLayouts/slideLayout1.xml": (
            f'<p:sldLayout {NS} type="blank"><p:cSld name="Blank">{tree.format(layout)}</p:cSld>'
            "</p:sldLayout>"
        ),
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(
            ("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")
        ),
        "ppt/slideMasters/slideMaster1.xml": (
            f"<p:sldMaster {NS}><p:cSld><p:bg><p:bgPr>{ground or solid('bg1')}<a:effectLst/>"
            f"</p:bgPr></p:bg>{tree.format(design)}</p:cSld><p:clrMap{seen}/><p:sldLayoutIdLst>"
            '<p:sldLayoutId id="2147483649" r:id="rId2"/></p:sldLayoutIdLst><p:txStyles>'
            f"<p:bodyStyle>{sizes}</p:bodyStyle></p:txStyles></p:sldMaster>"
        ),
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(
            ("rId1", "theme", "../theme/theme1.xml"),
            ("rId2", "slideLayout", "../slideLayouts/slideLayout1.xml"),
        ),
        "ppt/theme/theme1.xml": (
            f'<a:theme xmlns:a="{A}" name="T"><a:themeElements><a:clrScheme name="Office">{colours}'
            '</a:clrScheme><a:fontScheme name="Office"><a:majorFont><a:latin '
            'typeface="Calibri Light"/></a:majorFont><a:minorFont><a:latin typeface="Calibri"/>'
            "</a:minorFont></a:fontScheme></a:themeElements></a:theme>"
        ),
    }
    drawn = [
        (f"rId{11 + n}", "chart", f"../charts/chart{n + 1}.xml") for n in range(len(charts or []))
    ]
    for n, one in enumerate(charts or [], 1):
        parts[f"ppt/charts/chart{n}.xml"] = one
    for n, (kind, name, data) in enumerate(more, 31):
        drawn.append((f"rId{n}", kind, f"../{name}"))
        parts[f"ppt/{name}"] = data
    parts |= {f"ppt/{name}": text for name, text in (beside or {}).items()}
    for n, one in enumerate(slides, 1):
        parts[f"ppt/slides/slide{n}.xml"] = (
            f"<p:sld {NS}{slide_flags}><p:cSld>{tree.format(one)}</p:cSld></p:sld>"
        )
        gone = "".join(
            f'<Relationship Id="{i}" Type="{R}/hyperlink" Target="{to}" TargetMode="External"/>'
            for i, to in (links or {}).items()
        )
        parts[f"ppt/slides/_rels/slide{n}.xml.rels"] = rels(
            ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), *drawn
        ).replace("</Relationships>", gone + "</Relationships>")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, text)
    return out.getvalue()


ROTA = [["Week", "Waters", "Turns the compost"], ["1", "Avery", "Blake"], ["2", "Casey", ""]]


def season() -> bytes:
    """What the browser tests open: a rota to type into, a flow, and a harvest."""
    months = ["June", "July", "August"]
    flow = [
        shape((1 + 3.9 * n, 1, 3, 1.2), words, kind="roundRect", look=solid(colour), name=words)
        for n, (words, colour) in enumerate(
            (("Sort the seeds", "accent1"), ("Sow in trays", "accent6"), ("Plant out", "accent2"))
        )
    ]
    # A line break at the end of a paragraph leaves an empty line under it.
    opening = '<a:p><a:r><a:rPr lang="en-US"/><a:t>Open day</a:t></a:r><a:br/></a:p>'
    harvest = chart(
        bars(
            series("Tomatoes", [4, 18, 31], months),
            series("Peppers", [2, 9, 14], months, at=1),
        ),
        title="Harvest in kilos",
        legend="b",
    )
    return made(
        shape((1, 0.4, 8, 0.7), "Who waters when", text="", name="Heading")
        + table(ROTA, at=(1, 1.5), wide=3, high=0.6),
        "".join(flow) + chart_frame("rId11", (1, 2.8, 8, 4)),
        shape((1, 1, 8, 2), text=opening, name="Opening") + shape((1, 4, 8, 1), "On Saturday"),
        design=shape((0, 0, 13.333, 0.25), look=solid("accent2"), name="Band"),
        charts=[harvest],
    )


def steps() -> bytes:
    """A slide with a list that counts, and one in it; and a slide whose words lead back to it."""

    def point(words: str, kind: str = "arabicPeriod", level: int = 0) -> str:
        indent = f'lvl="{level}" marL="{457200 * (level + 1)}" indent="-457200"'
        return (
            f'<a:p><a:pPr {indent}><a:buAutoNum type="{kind}"/></a:pPr>'
            f'<a:r><a:rPr lang="en-US" sz="2400"/><a:t>{words}</a:t></a:r></a:p>'
        )

    listed = [
        point("Sort the seeds"),
        point("By month", "alphaLcPeriod", 1),
        point("Sow in trays"),
        point("Plant out"),
    ]
    back = said(
        "See the steps", "", '<a:hlinkClick r:id="rId31" action="ppaction://hlinksldjump"/>'
    )
    return made(
        shape((1, 0.4, 8, 0.7), "What to do", text="", name="Heading")
        + shape((1, 1.5, 9, 4), text="".join(listed), name="Steps"),
        shape((1, 0.4, 8, 0.7), "Before you go", name="Heading")
        + shape((1, 1.5, 9, 1), text=para(back), name="Back"),
        more=[("slide", "slides/slide1.xml", "")],
    )


BODY = '<p:ph idx="1"/>'
SHED = "https://larch.example/shed"


def said(words: str, look: str = "", inside: str = "") -> str:
    """A run of a paragraph."""
    return f'<a:r><a:rPr lang="en-US"{look}>{inside}</a:rPr><a:t>{escape(words)}</a:t></a:r>'


def para(*runs: str, props: str = "", end: str = "") -> str:
    return f"<a:p>{props}{''.join(runs)}{end}</a:p>"


def talk() -> bytes:
    """A slide with points in two levels as its master has them, a text box, and a rota: what the
    tools over a deck are tried on."""
    font = '<a:latin typeface="Georgia"/><a:cs typeface="Georgia"/>'
    points = [
        para(said("Sow the beans in May")),
        para(said("Two seeds to a pot"), props='<a:pPr lvl="1"/>'),
        para(said("Water them "), said("early", ' b="1"'), said(" in the day")),
    ]
    notes = [
        para(said("Bring gloves", ' sz="2400"', solid("accent2") + font)),
        para(
            said("Ask at the "),
            said("shed", "", '<a:hlinkClick r:id="rId20"/>'),
            said("."),
        ),
        para(end='<a:endParaRPr lang="en-US" sz="1400" i="1"/>'),
    ]
    return made(
        shape((1, 0.4, 11, 0.9), "Spring at the co-op", seat='<p:ph type="title"/>', name="Title")
        + shape((1, 1.6, 6, 3), text="".join(points), seat=BODY, name="Points")
        + shape((7.6, 1.6, 5, 2), text="".join(notes), name="Notes")
        + table(ROTA, at=(1, 5.2), wide=3, high=0.5),
        shape((1, 0.4, 11, 0.9), "What we need", seat='<p:ph type="title"/>', name="Title"),
        links={"rId20": SHED},
        usual=True,
    )


def line(at: tuple[float, float, float, float], *held: int) -> str:
    """A line with an arrow at its end, and what it holds on to, by the numbers of that."""
    x, y, w, h = (emu(one) for one in at)
    ends = "".join(
        f'<a:{tag} id="{ident}" idx="{side}"/>'
        for tag, side, ident in zip(("stCxn", "endCxn"), (3, 1), held, strict=False)
    )
    return (
        '<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="70" name="Line"/>'
        f"<p:cNvCxnSpPr>{ends}</p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr><p:spPr>"
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
        '<a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom>'
        f'<a:ln w="25400">{solid("tx1")}<a:tailEnd type="triangle"/></a:ln></p:spPr></p:cxnSp>'
    )


def group(
    at: tuple[float, float, float, float],
    *inner: str,
    turn: int = 0,
    flip: str = "",
    space: tuple[float, float, float, float] | None = None,
    look: str = "",
    ident: int = 60,
) -> str:
    """Some shapes that stand on a slide as one, half as large as they say themselves, or as large
    as the `space` that they say it in has them be."""
    x, y, w, h = (emu(one) for one in at)
    cx, cy, cw, ch = (emu(one) for one in space or (0, 0, 2 * at[2], 2 * at[3]))
    return (
        f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{ident}" name="Group"/><p:cNvGrpSpPr/><p:nvPr/>'
        f'</p:nvGrpSpPr><p:grpSpPr>{ways(turn, flip)}<a:off x="{x}" y="{y}"/>'
        f'<a:ext cx="{w}" cy="{h}"/><a:chOff x="{cx}" y="{cy}"/><a:chExt cx="{cw}" cy="{ch}"/>'
        f"</a:xfrm>{look}</p:grpSpPr>{''.join(inner)}</p:grpSp>"
    )


def ways(turn: int = 0, flip: str = "") -> str:
    """How far something is turned, and which way it's mirrored."""
    turned = f' rot="{turn * 60_000}"' if turn else ""
    return f"<a:xfrm{turned}{''.join(f' flip{side.upper()}="1"' for side in flip)}>"


def photo(at: tuple[float, float, float, float], rid: str, words: str) -> str:
    x, y, w, h = (emu(one) for one in at)
    return (
        f'<p:pic><p:nvPicPr><p:cNvPr id="80" name="Picture" descr="{words}"/><p:cNvPicPr/><p:nvPr/>'
        f'</p:nvPicPr><p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch>'
        f'</p:blipFill><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
    )


def drawn(size: tuple[int, int] = (240, 120), colour: str = "#70AD47") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


def beds() -> bytes:
    """What stands on a slide: two boxes with a line from one to the other, an arrow, a group, a
    picture, and a text box that's as high as its words; and a slide with a place that nothing is
    in yet. The browser tests move them about."""
    sort = shape(
        *((1, 1.5, 2.5, 1), "Sort the seeds"), kind="roundRect", look=solid("accent1"), name="Sort"
    )
    sow = shape((6, 1.5, 2.5, 1), "Sow in trays", look=solid("accent6"), name="Sow")
    held = [int(one.partition('cNvPr id="')[2].partition('"')[0]) for one in (sort, sow)]
    pots = [
        shape((4 * n, 0, 2, 2), kind="ellipse", look=solid("accent4"), name=f"Pot {n}")
        for n in range(2)
    ]
    grows = shape((9.5, 4, 3, 0.4), "Ask Avery", body=' wrap="square"', name="Note").replace(
        '<a:bodyPr wrap="square"/>', '<a:bodyPr wrap="square"><a:spAutoFit/></a:bodyPr>'
    )
    return made(
        shape((0.6, 0.3, 8, 0.7), "Where the beds go", name="Heading")
        + sort
        + sow
        + line((3.5, 2, 2.5, 0), *held)
        + shape((1, 3.5, 2, 1), kind="rightArrow", look=solid("accent2"), name="Arrow")
        + group((5, 3.5, 3, 1), *pots)
        + photo((9.5, 1.5, 2.4, 1.2), "rId31", "The gate")
        + grows,
        shape((0.6, 0.3, 8, 0.7), "What it looks like", name="Heading")
        + shape((1, 1.5, 6, 4), seat='<p:ph type="body" idx="1"/>', name="Place"),
        more=[("image", "media/image1.png", drawn())],
        usual=True,
    )

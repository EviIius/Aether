"""Charts put on a sheet: the XML of one, and the place it hangs at. They take the workbook's own
colors, and the numbers stay in the cells: a chart follows them.

They look calm by themselves: a light grid, no lines around things, letters in gray, an axis that
counts in round steps without needless decimals. How charts are read is slide_charts.py's
business."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

from .number_format import is_date_format, is_percent

C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
KIND = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
KINDS = ("column", "bar", "line", "area", "pie", "doughnut", "scatter")
ROUND = ("pie", "doughnut")
GRAY = '<a:schemeClr val="tx1"><a:lumMod val="65000"/><a:lumOff val="35000"/></a:schemeClr>'
GRID = '<a:schemeClr val="tx1"><a:lumMod val="15000"/><a:lumOff val="85000"/></a:schemeClr>'
MONEY = re.compile(r'"?([$€£¥])"?|\[\$([$€£¥])')
# A series after the sixth has the colors again, darker and then lighter.
SHADES = (
    "", '<a:lumMod val="60000"/>', '<a:lumMod val="60000"/><a:lumOff val="40000"/>',
    '<a:lumMod val="80000"/>',
)  # fmt: skip


@dataclass
class Series:
    """A row of numbers, where it stands and what it is now."""

    name: str
    at: str  # "Budget!$B$2:$B$13"
    values: list[float | None]
    code: str = "General"  # Their number format.
    named_at: str = ""  # Where its name stands.
    line: bool = False  # A line over columns, with an axis of its own.


@dataclass
class Chart:
    kind: str
    series: list[Series]
    title: str = ""
    labels: list[str | float | None] = field(default_factory=list)  # Under the columns,
    labels_at: str = ""  # and where they stand.
    labels_code: str = "General"
    stacked: str = ""  # Or "stacked", or "percent" for shares of a hundred.
    numbers: bool = False  # Each column says its number.
    across: str = ""  # What the axes say they are.
    up: str = ""


def tone(n: int) -> str:
    inner = SHADES[n // 6 % len(SHADES)]
    accent = f'<a:schemeClr val="accent{n % 6 + 1}"'
    return f"{accent}>{inner}</a:schemeClr>" if inner else f"{accent}/>"


def fill(color: str) -> str:
    return f"<a:solidFill>{color}</a:solidFill>"


def letters(size: int, color: str = GRAY, bold: bool = False, turn: str = "") -> str:
    """How words on a chart look."""
    body = f'<a:bodyPr{turn} vert="horz"/>' if turn else "<a:bodyPr/>"
    look = f'<a:defRPr sz="{size * 100}" b="{int(bold)}">{fill(color)}</a:defRPr>'
    return (
        f"<c:txPr>{body}<a:lstStyle/><a:p><a:pPr>{look}</a:pPr>"
        '<a:endParaRPr lang="en-US"/></a:p></c:txPr>'
    )


def titled(text: str, size: int, turn: str = "") -> str:
    body = f'<a:bodyPr{turn} vert="horz"/>' if turn else "<a:bodyPr/>"
    look = f'sz="{size * 100}" b="0"'
    return (
        f"<c:title><c:tx><c:rich>{body}<a:lstStyle/><a:p><a:pPr><a:defRPr {look}>{fill(GRAY)}"
        f'</a:defRPr></a:pPr><a:r><a:rPr lang="en-US" {look}>{fill(GRAY)}</a:rPr>'
        f'<a:t>{escape(text)}</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
    )


def words(items: Sequence[object]) -> str:
    dots = "".join(
        f'<c:pt idx="{n}"><c:v>{escape(str(one))}</c:v></c:pt>'
        for n, one in enumerate(items)
        if one not in (None, "")
    )
    return f'<c:ptCount val="{len(items)}"/>{dots}'


def plain(value: float) -> str:
    return repr(int(value)) if float(value).is_integer() and abs(value) < 1e15 else repr(value)


def counted(tag: str, at: str, values: Sequence[float | None], code: str) -> str:
    """Numbers, by where they stand, with what they are now beside it."""
    told = words([None if one is None else plain(one) for one in values])
    cache = f"<c:numCache><c:formatCode>{escape(code)}</c:formatCode>{told}</c:numCache>"
    return f"<c:{tag}><c:numRef><c:f>{escape(at)}</c:f>{cache}</c:numRef></c:{tag}>"


def labeled(chart: Chart, tag: str = "cat") -> str:
    """What stands under the columns, or a scatter's places across."""
    if not chart.labels_at:
        return ""
    there = [one for one in chart.labels if one not in (None, "")]
    if there and all(isinstance(one, float) for one in there):
        numbers = [one if isinstance(one, float) else None for one in chart.labels]
        return counted(tag, chart.labels_at, numbers, chart.labels_code)
    told = words([plain(one) if isinstance(one, float) else one for one in chart.labels])
    return (
        f"<c:{tag}><c:strRef><c:f>{escape(chart.labels_at)}</c:f>"
        f"<c:strCache>{told}</c:strCache></c:strRef></c:{tag}>"
    )


def called(one: Series) -> str:
    if one.named_at:
        cache = f"<c:strCache>{words([one.name])}</c:strCache>"
        return f"<c:tx><c:strRef><c:f>{escape(one.named_at)}</c:f>{cache}</c:strRef></c:tx>"
    return f"<c:tx><c:v>{escape(one.name)}</c:v></c:tx>" if one.name else ""


SAID = ("LegendKey", "Val", "CatName", "SerName", "Percent", "BubbleSize")


def saying(what: str, where: str = "", color: str = GRAY, code: str = "") -> str:
    """Numbers beside the points, or none."""
    shape = f'<c:numFmt formatCode={quoteattr(code)} sourceLinked="0"/>' if code else ""
    look = f"{shape}<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>{letters(9, color)}"
    place = f'<c:dLblPos val="{where}"/>' if where else ""
    flags = "".join(f'<c:show{one} val="{int(one == what)}"/>' for one in SAID)
    return f"<c:dLbls>{look if what else ''}{place if what else ''}{flags}</c:dLbls>"


def step_code(series: Sequence[Series]) -> str:
    """A number format for an axis: the one of its numbers, without decimals it doesn't need, and
    in thousands or millions where they're that large."""
    code = next((one.code for one in series if one.code != "General"), "General")
    values = [abs(v) for one in series for v in one.values if v is not None]
    most = max(values, default=0)
    if is_date_format(code):
        return code
    if is_percent(code):
        return "0%" if most >= 0.05 else "0.0%"
    found = MONEY.search(code)
    sign = f'"{found[1] or found[2]}"' if found else ""
    below = any(v < 0 for one in series for v in one.values if v is not None)
    nought = "" if below else f"[=0]{sign}0;"  # Not "0K".
    if most >= 2_000_000:
        return f'{nought}{sign}#,##0{".0" * (most < 20_000_000)},,"M"'
    if most >= 20_000:
        return f'{nought}{sign}#,##0,"K"'
    return f"{sign}#,##0" if most >= 5 else f"{sign}#,##0.0##" if not sign else f"{sign}0.00"


def body(chart: Chart) -> str:
    """Its plots, with their axes."""
    if chart.kind in ROUND:
        return sliced(chart)
    main = [one for one in chart.series if not one.line]
    over = [one for one in chart.series if one.line]
    numbers = {id(one): n for n, one in enumerate(chart.series)}
    if not main:
        main, over = over, []
    out = plot(chart, chart.kind, main, numbers, "111", "112")
    if over:
        out += plot(chart, "line", over, numbers, "113", "114")
    out += axes(chart, main, "111", "112", False)
    return out + (axes(chart, over, "113", "114", True) if over else "")


def plot(
    chart: Chart, kind: str, series: list[Series], numbers: dict[int, int], x: str, y: str
) -> str:
    """Columns, bars, lines, an area or points, for these series."""
    grouping = {"stacked": "stacked", "percent": "percentStacked"}.get(chart.stacked, "")
    flat = kind in ("line", "area")
    inner = "".join(drawn(chart, kind, one, numbers[id(one)]) for one in series)
    ends = f'<c:axId val="{x}"/><c:axId val="{y}"/>'
    if kind == "scatter":
        return (
            '<c:scatterChart><c:scatterStyle val="lineMarker"/><c:varyColors val="0"/>'
            f"{inner}{ends}</c:scatterChart>"
        )
    if kind == "line":
        style = grouping if grouping and not any(one.line for one in series) else "standard"
        return (
            f'<c:lineChart><c:grouping val="{style}"/><c:varyColors val="0"/>{inner}'
            f'<c:marker val="1"/>{ends}</c:lineChart>'
        )
    style = grouping or ("standard" if flat else "clustered")
    if kind == "area":
        return (
            f'<c:areaChart><c:grouping val="{style}"/><c:varyColors val="0"/>{inner}'
            f"{ends}</c:areaChart>"
        )
    side = "bar" if kind == "bar" else "col"
    gap, overlap = (55, 100) if grouping else (60 if len(series) == 1 else 70, -8)
    return (
        f'<c:barChart><c:barDir val="{side}"/><c:grouping val="{style}"/><c:varyColors val="0"/>'
        f'{inner}<c:gapWidth val="{gap}"/><c:overlap val="{overlap}"/>{ends}</c:barChart>'
    )


def drawn(chart: Chart, kind: str, one: Series, n: int) -> str:
    """One series."""
    head = f'<c:idx val="{n}"/><c:order val="{n}"/>{called(one)}'
    color, dots = tone(n), sum(v is not None for v in one.values)
    values = counted("val", one.at, one.values, one.code)
    if kind == "scatter":
        mark = (
            '<c:marker><c:symbol val="circle"/><c:size val="6"/>'
            f"<c:spPr>{fill(color)}<a:ln><a:noFill/></a:ln></c:spPr></c:marker>"
        )
        places = counted("yVal", one.at, one.values, one.code)
        return (
            f'<c:ser>{head}<c:spPr><a:ln w="19050"><a:noFill/></a:ln></c:spPr>{mark}'
            f'{labeled(chart, "xVal")}{places}<c:smooth val="0"/></c:ser>'
        )
    told = ""
    if kind == "line":
        line = f'<a:ln w="28575" cap="rnd">{fill(color)}<a:round/></a:ln>'
        mark = '<c:marker><c:symbol val="none"/></c:marker>'
        if dots <= 16:
            mark = (
                '<c:marker><c:symbol val="circle"/><c:size val="5"/>'
                f"<c:spPr>{fill(color)}<a:ln><a:noFill/></a:ln></c:spPr></c:marker>"
            )
        told = saying("Val", "t") if chart.numbers else ""
        return (
            f"<c:ser>{head}<c:spPr>{line}</c:spPr>{mark}{told}{labeled(chart)}{values}"
            '<c:smooth val="0"/></c:ser>'
        )
    if kind == "area":
        light = color
        if not chart.stacked and len(chart.series) > 1:  # What's behind is seen through it.
            light = re.sub(r"/>$", '><a:alpha val="65000"/></a:schemeClr>', color, count=1)
        return f"<c:ser>{head}<c:spPr>{fill(light)}</c:spPr>{labeled(chart)}{values}</c:ser>"
    if chart.numbers:
        white = '<a:schemeClr val="bg1"/>'
        told = saying("Val", "ctr", white) if chart.stacked else saying("Val", "outEnd")
    shape = f"<c:spPr>{fill(color)}</c:spPr>"
    return (
        f'<c:ser>{head}{shape}<c:invertIfNegative val="0"/>{told}{labeled(chart)}{values}</c:ser>'
    )


def sliced(chart: Chart) -> str:
    """A pie, or a ring: its slices in the workbook's colors, each with its share."""
    (one, *_) = chart.series
    line = '<a:ln w="19050"><a:solidFill><a:schemeClr val="bg1"/></a:solidFill></a:ln>'
    slices = "".join(
        f'<c:dPt><c:idx val="{n}"/><c:bubble3D val="0"/><c:spPr>{fill(tone(n))}{line}</c:spPr>'
        "</c:dPt>"
        for n in range(len(one.values))
    )
    ring = chart.kind == "doughnut"
    told = saying("Percent", "" if ring else "outEnd", '<a:schemeClr val="bg1"/>' if ring else GRAY,
                  "0%")  # fmt: skip
    values = counted("val", one.at, one.values, one.code)
    inner = f'<c:idx val="0"/><c:order val="0"/>{called(one)}{slices}{told}{labeled(chart)}{values}'
    series = f'<c:varyColors val="1"/><c:ser>{inner}</c:ser><c:firstSliceAng val="0"/>'
    if ring:
        return f'<c:doughnutChart>{series}<c:holeSize val="58"/></c:doughnutChart>'
    return f"<c:pieChart>{series}</c:pieChart>"


TURNED = ' rot="-5400000"'


def axes(chart: Chart, series: list[Series], x: str, y: str, second: bool) -> str:
    """The axis along the columns, and the one that counts."""
    bar, points = chart.kind == "bar", chart.kind == "scatter"
    # Columns that say their numbers need no scale beside them.
    bare_ = chart.numbers and not chart.stacked and len(chart.series) == 1 and not points
    grid = (
        f'<c:majorGridlines><c:spPr><a:ln w="9525">{fill(GRID)}</a:ln></c:spPr></c:majorGridlines>'
    )
    none = "<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>"
    base = f'<c:spPr><a:noFill/><a:ln w="9525">{fill(GRID)}</a:ln></c:spPr>'
    code = quoteattr("0%" if chart.stacked == "percent" and not second else step_code(series))
    name = titled(chart.across, 10, TURNED if bar else "") if chart.across and not second else ""
    # Bars are read from the top down, as the cells are.
    way = "maxMin" if bar else "minMax"
    hidden = int(second)
    first = (
        f'<c:axId val="{x}"/><c:scaling><c:orientation val="{way}"/></c:scaling>'
        f'<c:delete val="{hidden}"/><c:axPos val="{"l" if bar else "b"}"/>'
        f"{grid if points else ''}{name}"
    )
    if points:
        there = [one for one in chart.labels if isinstance(one, float)]
        under = quoteattr(step_code([Series("", "", list(there), chart.labels_code)]))
        first += (
            f'<c:numFmt formatCode={under} sourceLinked="0"/><c:majorTickMark val="none"/>'
            f'<c:minorTickMark val="none"/><c:tickLblPos val="low"/>{base}{letters(9)}'
            f'<c:crossAx val="{y}"/><c:crosses val="autoZero"/><c:crossBetween val="midCat"/>'
        )
        first = f"<c:valAx>{first}</c:valAx>"
    else:
        linked = quoteattr(chart.labels_code)
        first += (
            f'<c:numFmt formatCode={linked} sourceLinked="1"/><c:majorTickMark val="none"/>'
            f'<c:minorTickMark val="none"/><c:tickLblPos val="low"/>{base}{letters(9)}'
            f'<c:crossAx val="{y}"/><c:crosses val="autoZero"/><c:auto val="1"/>'
            '<c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/>'
        )
        first = f"<c:catAx>{first}</c:catAx>"
    said = titled(chart.up, 10, "" if bar else TURNED) if chart.up and not second else ""
    place = "b" if bar else "r" if second else "l"
    crosses = "max" if bar or second else "autoZero"
    between = "midCat" if chart.kind in ("area", "scatter") else "between"
    least = '<c:min val="0"/>' if not second and grounded(chart, series, bare_) else ""
    return first + (
        f'<c:valAx><c:axId val="{y}"/><c:scaling><c:orientation val="minMax"/>{least}</c:scaling>'
        f'<c:delete val="{int(bare_)}"/><c:axPos val="{place}"/>'
        f"{'' if second or bare_ else grid}{said}"
        f'<c:numFmt formatCode={code} sourceLinked="0"/><c:majorTickMark val="none"/>'
        f'<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>{none}{letters(9)}'
        f'<c:crossAx val="{x}"/><c:crosses val="{crosses}"/><c:crossBetween val="{between}"/>'
        "</c:valAx>"
    )


def grounded(chart: Chart, series: list[Series], hidden: bool) -> bool:
    """Whether the scale has to be told to begin at nothing. Left alone, Excel cuts it off where the
    numbers are close to each other: fine for a line with the scale beside it, but it makes little
    look like much where the height counts, or where no scale is seen."""
    if chart.stacked or chart.kind == "scatter" or (chart.kind == "line" and not hidden):
        return False
    there = [value for one in series for value in one.values if value is not None]
    return bool(there) and min(there) >= 0 and max(there) - min(there) <= max(there) / 6


# For a workbook that has no colors of its own.
BARE = {
    "accent1": "2F5496", "accent2": "E07A3F", "accent3": "3A9C8C", "accent4": "E0B23C",
    "accent5": "8A68BE", "accent6": "7FA650", "tx1": "000000", "bg1": "FFFFFF",
}  # fmt: skip


def bare(text: str, font: str) -> str:
    """The same with colors and letters that are said outright: some programs know none when the
    workbook doesn't say."""

    def said(found: re.Match[str]) -> str:
        color = f'<a:srgbClr val="{BARE[found[1]]}"'
        return f"{color}/>" if found[3] is None else f"{color}>{found[3]}</a:srgbClr>"

    text = re.sub(r'<a:schemeClr val="(\w+)"(/>|>(.*?)</a:schemeClr>)', said, text)
    letters_ = f"<a:defRPr><a:latin typeface={quoteattr(font)}/></a:defRPr>"
    return text.replace("<a:defRPr/>", letters_)


def xml(chart: Chart, font: str = "") -> bytes:
    """A chart as a file has it. With a font, it's for a workbook without a theme, which would
    say what its colors and letters are."""
    several = len(chart.series) > 1
    legend = ""
    if several or chart.kind in ROUND:
        side = "r" if chart.kind in ROUND else "b"
        legend = f'<c:legend><c:legendPos val="{side}"/><c:overlay val="0"/>{letters(9)}</c:legend>'
    title = titled(chart.title, 14) if chart.title else ""
    frame = f'<a:ln w="9525">{fill(GRID)}<a:round/></a:ln>'
    text = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<c:chartSpace xmlns:c="{C}" xmlns:a="{A}" xmlns:r="{R}"><c:date1904 val="0"/>'
        f'<c:roundedCorners val="0"/><c:chart>{title}'
        f'<c:autoTitleDeleted val="{int(not chart.title)}"/><c:plotArea><c:layout/>{body(chart)}'
        "<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr></c:plotArea>"
        f'{legend}<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
        f'<c:spPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill>{frame}</c:spPr>'
        "<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr/></a:pPr>"
        '<a:endParaRPr lang="en-US"/></a:p></c:txPr></c:chartSpace>'
    )
    return (bare(text, font) if font else text).encode()


def size_for(chart: Chart) -> tuple[int, int]:
    """How large it is at first, in pixels: wider with more to show, higher with many bars."""
    many = max(len(chart.labels), *(len(one.values) for one in chart.series), 1)
    if chart.kind in ROUND:
        return 520, 320
    if chart.kind == "bar":
        per = 24 if len(chart.series) == 1 or chart.stacked else 14 * len(chart.series) + 8
        return 520, min(760, max(320, 110 + per * many))
    return min(880, max(520, 220 + 26 * many)), 320

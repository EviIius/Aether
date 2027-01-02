"""Charts on slides, from the numbers PowerPoint keeps beside each one: it draws from them, too.

The page gets a chart worked out: its series with their colours and labels, and its axes with
the marks along them already in words. A model gets the same numbers as rows (`rows`).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree as ET

from .drawing import A, Theme, a, changed, css, fill, hexed, line, number
from .number_format import formatted

C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
KINDS = {
    "barChart": "bar",
    "bar3DChart": "bar",
    "lineChart": "line",
    "line3DChart": "line",
    "stockChart": "line",
    "areaChart": "area",
    "area3DChart": "area",
    "pieChart": "pie",
    "pie3DChart": "pie",
    "ofPieChart": "pie",
    "doughnutChart": "pie",
    "scatterChart": "scatter",
    "bubbleChart": "scatter",
    "radarChart": "radar",
}
MOST = 2000  # Points of one series.


def c(tag: str) -> str:
    return f"{{{C}}}{tag}"


def value(node: ET.Element | None, name: str, default: str = "") -> str:
    found = node.find(c(name)) if node is not None else None
    return (found.get("val") if found is not None else None) or default


def on(node: ET.Element | None, name: str, default: bool = False) -> bool:
    found = node.find(c(name)) if node is not None else None
    return default if found is None else found.get("val", "1") in ("1", "true")


def listed(node: ET.Element | None) -> tuple[list[str | None], str]:
    """The points kept for a reference to the sheet, and the format of its numbers."""
    if node is None:
        return [], ""
    held = next(
        (
            one
            for one in node.iter()
            if one.tag in (c("numCache"), c("strCache"), c("numLit"), c("strLit"), c("lvl"))
        ),
        None,
    )
    if held is None:
        plain = node.find(c("v"))
        return ([plain.text or ""], "") if plain is not None else ([], "")
    dots = held.findall(c("pt"))
    size = int(number(value(held, "ptCount"), 0))
    size = min(MOST, max([size, *(int(number(dot.get("idx"))) + 1 for dot in dots)]))
    found: list[str | None] = [None] * size
    for dot in dots:
        at = int(number(dot.get("idx")))
        if at < size:
            found[at] = dot.findtext(c("v")) or ""
    return found, held.findtext(c("formatCode")) or ""


def numbers(node: ET.Element | None) -> tuple[list[float | None], str]:
    texts, code = listed(node)
    found: list[float | None] = []
    for text in texts:
        try:
            one = float(text) if text not in (None, "") else None
        except ValueError:
            one = None
        found.append(one if one is None or math.isfinite(one) else None)
    return found, code


def said(node: ET.Element | None) -> str:
    """The words of a title, or of the cell it names."""
    if node is None:
        return ""
    rich = [t.text or "" for t in node.iter(a("t"))]
    if rich:
        return "".join(rich).strip()
    return " ".join(text or "" for text in listed(node)[0]).strip()


def lettered(node: ET.Element | None, theme: Theme) -> dict[str, Any]:
    """The size, the colour and the weight of a chart's letters in one place, where they're said
    there: for a title in its first words, too."""
    found: dict[str, Any] = {}
    rich = f"{c('tx')}/{c('rich')}/{a('p')}"
    for path in (
        f"{c('txPr')}/{a('p')}/{a('pPr')}/{a('defRPr')}",
        f"{rich}/{a('pPr')}/{a('defRPr')}",
        f"{rich}/{a('r')}/{a('rPr')}",
    ):
        props = node.find(path) if node is not None else None
        if props is None:
            continue
        if number(props.get("sz")):
            found["size"] = number(props.get("sz")) / 100
        if props.get("b") is not None:
            found["bold"] = props.get("b") in ("1", "true")
        if tone := (fill(props, theme) or {}).get("css"):
            found["color"] = tone
    return found


# The first of the chart styles is in greys; these are shares of the theme's dark colour.
GREYS = (88_500, 55_000, 78_000, 92_500, 70_000, 30_000)


def tones(theme: Theme, style: int, most: int) -> Callable[[int], str]:
    """The colours of what has none of its own, by the chart's style: the theme's six in turn, or
    one of them, or greys. More things than colours go from darker to lighter ones."""
    kind = (style - 1) % 8
    if kind == 0:
        names = [("dk1", f'<a:tint val="{share}"/>') for share in GREYS]
    else:
        names = [(f"accent{n}", "") for n in (range(1, 7) if kind == 1 else [kind - 1])]
    rounds = max(most - 1, 0) // len(names)

    def tone(at: int) -> str:
        name, change = names[at % len(names)]
        share = (at // len(names) + 1) / (rounds + 2) * 1.4 - 0.7
        if abs(share) > 0.001:
            how = "shade" if share < 0 else "tint"
            change += f'<a:{how} val="{round((1 - abs(share)) * 100_000)}"/>'
        rgb = hexed(theme.named(name))
        return css(*changed(rgb, ET.fromstring(f'<x xmlns:a="{A}">{change}</x>'))) if rgb else ""

    return tone


def read(root: ET.Element, theme: Theme, w: float, h: float) -> dict[str, Any] | None:
    """A chart part, drawn w points wide and h high."""
    chart = root.find(c("chart"))
    area = chart.find(c("plotArea")) if chart is not None else None
    if chart is None or area is None:
        return None
    plots: list[dict[str, Any]] = []
    names: list[str] = []
    axes = {
        value(one, "axId"): one
        for one in area
        if one.tag in (c("catAx"), c("valAx"), c("dateAx"), c("serAx"))
    }
    epoch = on(root, "date1904")
    style = next((one.get("val") for one in root.iter(c("style"))), None)
    listed = [one for one in area.iter(c("ser"))]
    order = [int(number(value(one, "idx"), at)) for at, one in enumerate(listed)]
    tone = tones(theme, int(number(style, 2)), max(order, default=0) + 1)
    count = 0
    for node in area:
        kind = KINDS.get(node.tag.rsplit("}", 1)[-1])
        if not kind:
            continue
        plot, found = plotted(node, kind, theme, epoch, count, tone)
        count += len(plot["series"])
        plot["axes"] = [one.get("val") or "" for one in node.findall(c("axId"))]
        names = names or found
        if plot["series"]:
            plots.append(plot)
    if not plots:
        return None
    usual: dict[str, Any] = {
        "size": 10.0,
        "color": css(hexed(theme.named("tx1")) or (0, 0, 0), 0.78),
    }
    usual |= lettered(root, theme)
    size = float(usual["size"])
    result: dict[str, Any] = {
        "size": size,
        "color": usual["color"],
        "font": theme.minor,
        "title": titled(chart, plots),
        "categories": names,
        "plots": plots,
    }
    if result["title"]:
        look = {"size": usual["size"] * 1.2, "bold": True, "color": usual["color"]}
        title = chart.find(c("title"))
        result["title_look"] = look | lettered(title, theme)
        if on(title, "overlay"):
            result["title_over"] = True
    if whereabouts := put(area, w, h):
        result["inner" if value(area.find(f"{c('layout')}/{c('manualLayout')}"), "layoutTarget")
               == "inner" else "outer"] = whereabouts  # fmt: skip
    legend = chart.find(c("legend"))
    if legend is not None:
        result["legend"] = {"tr": "r"}.get(at := value(legend, "legendPos", "r"), at)
        result["legend_size"] = lettered(legend, theme).get("size", usual["size"])
        if whereabouts := put(legend, w, h):
            result["legend_at"] = whereabouts
        if on(legend, "overlay"):
            result["legend_over"] = True
    if plots[0]["kind"] not in ("pie", "radar"):
        result |= scales(plots, axes, size, w, h, theme, epoch)
    elif plots[0]["kind"] == "radar":
        highest = max(
            (v for s in plots[0]["series"] for v in s["values"] if v is not None), default=1
        )
        result["value"] = {"ticks": ticks(0, highest, 4, "", epoch)}
    for plot in plots:
        plot.pop("axes")
        for one in plot["series"]:
            one.pop("named", None)
    return result


def put(node: ET.Element, w: float, h: float) -> list[float] | None:
    """Where somebody put a part of a chart: x, y, width and height."""
    layout = node.find(f"{c('layout')}/{c('manualLayout')}")
    if layout is None or value(layout, "xMode") != "edge" or value(layout, "yMode") != "edge":
        return None
    shares = [number(value(layout, key), -1) for key in "xywh"]
    if min(shares) < 0 or not shares[2] or not shares[3]:
        return None
    return [round(share * side, 2) for share, side in zip(shares, (w, h, w, h), strict=True)]


def titled(chart: ET.Element, plots: list[dict[str, Any]]) -> str:
    title = chart.find(c("title"))
    words = said(title)
    if words or (title is not None and title.find(c("tx")) is not None):
        return words
    # PowerPoint calls a chart of one series by its name, unless its title was taken away.
    names = [str(one["name"]) for plot in plots for one in plot["series"] if one.get("named")]
    alone = sum(len(plot["series"]) for plot in plots) == 1
    if alone and names and (title is not None or not on(chart, "autoTitleDeleted")):
        return names[0]
    return "Chart Title" if title is not None else ""


def plotted(
    node: ET.Element, kind: str, theme: Theme, epoch: bool, before: int, tone: Callable[[int], str]
) -> tuple[dict[str, Any], list[str]]:
    """One group of series that are drawn the same way, and what they stand over."""
    grouping = value(node, "grouping")
    plot: dict[str, Any] = {"kind": kind, "series": []}
    if kind == "bar":
        plot["across"] = value(node, "barDir") == "bar"
        plot["gap"] = number(value(node, "gapWidth"), 150) / 100
        plot["overlap"] = number(value(node, "overlap"), 0) / 100
    if grouping in ("stacked", "percentStacked"):
        plot["stack"] = "share" if grouping == "percentStacked" else "sum"
    if node.tag == c("doughnutChart"):
        plot["hole"] = number(value(node, "holeSize"), 50) / 100
    if turn := number(value(node, "firstSliceAng")):
        plot["turn"] = turn
    if value(node, "radarStyle") == "filled":
        plot["filled"] = True
    shared = node.find(c("dLbls"))
    names: list[str] = []
    varied = on(node, "varyColors") and len(node.findall(c("ser"))) == 1
    for at, one in enumerate(node.findall(c("ser"))):
        if kind == "scatter":
            values, code = numbers(one.find(c("yVal")))
            across, _ = numbers(one.find(c("xVal")))
            if not any(x is not None for x in across):
                across = [float(n + 1) for n in range(len(values))]
        else:
            values, code = numbers(one.find(c("val")))
            across = []
        texts, dated = listed(one.find(c("cat")))
        if not names and texts:
            names = [named(text, dated, epoch) for text in texts]
        order = int(number(value(one, "idx"), before + at))
        own = said(one.find(c("tx")))
        series: dict[str, Any] = {
            "name": own or f"Series{before + at + 1}",
            "color": painted(one, kind, theme) or tone(order),
            "values": values,
        }
        if own:
            series["named"] = True
        if across:
            series["x"] = across
        dots = {
            int(number(value(dot, "idx"))): painted(dot, "bar", theme)
            for dot in one.findall(c("dPt"))
        }
        if kind == "pie" or varied:
            turns = tones(theme, 2, len(values)) if kind == "bar" else tone
            dots = {n: dots.get(n) or turns(n) for n in range(len(values))}
        edge = line(one.find(f"{c('spPr')}/{a('ln')}"), theme)
        if kind in ("bar", "pie") and edge and edge.get("color"):
            series["edge"] = {"color": edge["color"], "width": edge.get("width", 0.75)}
        if any(dots.values()):
            series["colors"] = {str(n): tone for n, tone in dots.items() if tone}
        if kind in ("line", "scatter"):
            ruling = line(one.find(f"{c('spPr')}/{a('ln')}"), theme)
            series["width"] = 0 if ruling == {} else (ruling or {}).get("width", 2.25)
            if kind == "scatter" and value(node, "scatterStyle") == "lineMarker" and not ruling:
                series["width"] = 0 if ruling == {} else 1.5
            mark = one.find(c("marker"))
            symbol = value(mark, "symbol")
            if symbol != "none" and (kind == "scatter" or mark is not None or on(node, "marker")):
                series["dot"] = number(value(mark, "size"), 6) / 2
            series["smooth"] = on(one, "smooth")
        labels = labelled(one.find(c("dLbls")), shared, values, names, code, epoch)
        if labels:
            series["labels"] = labels
            beside = one.find(c("dLbls"))
            if value(beside if beside is not None else shared, "dLblPos") == "outEnd":
                series["label_at"] = "out"
            look = {**lettered(shared, theme), **lettered(one.find(c("dLbls")), theme)}
            if look:
                series["label_look"] = look
        plot["series"].append(series)
    return plot, names


def named(text: str | None, code: str, epoch: bool) -> str:
    """A category: a word, a number, or a day that's kept as one."""
    if text is None:
        return ""
    if code and code != "General":
        try:
            return formatted(float(text), code, epoch)
        except ValueError:
            return text
    return text


def painted(node: ET.Element, kind: str, theme: Theme) -> str:
    """The colour a series or a point gives itself; that of a line is the line's."""
    props = node.find(c("spPr"))
    if props is None:
        return ""
    ruled = line(props.find(a("ln")), theme) or {}
    filled = fill(props, theme) or {}
    if kind in ("line", "scatter"):
        mark = node.find(f"{c('marker')}/{c('spPr')}")
        dot = fill(mark, theme) if mark is not None else None
        return str(ruled.get("color") or (dot or {}).get("css") or "")
    if filled.get("stops"):
        return str(filled["stops"][0][1])
    return str(filled.get("css") or "")


def labelled(
    own: ET.Element | None,
    shared: ET.Element | None,
    values: list[float | None],
    names: list[str],
    code: str,
    epoch: bool,
) -> list[str]:
    """What stands beside each point: its value, its share, its name."""
    node = own if own is not None else shared
    if node is None or on(node, "delete"):
        return []
    shows = {key for key in ("showVal", "showPercent", "showCatName") if on(node, key)}
    if not shows:
        return []
    written = node.find(c("numFmt"))
    code = (written.get("formatCode") if written is not None else "") or code
    total = sum(abs(one) for one in values if one is not None) or 1
    found = []
    for at, one in enumerate(values):
        parts = []
        if one is not None:
            if "showCatName" in shows and at < len(names):
                parts.append(names[at])
            if "showVal" in shows:
                parts.append(formatted(one, code, epoch))
            if "showPercent" in shows:
                share = code if "%" in code else "0%"
                parts.append(formatted(abs(one) / total, share, epoch))
        found.append(" ".join(parts))
    return found


# Axes


def scales(
    plots: list[dict[str, Any]],
    axes: dict[str, ET.Element],
    usual: float,
    w: float,
    h: float,
    theme: Theme,
    epoch: bool,
) -> dict[str, dict[str, Any]]:
    """The axis along which the categories stand, and the one or two the values are read on."""
    found: dict[str, dict[str, Any]] = {}
    for plot in plots:
        mine = [axes[one] for one in plot["axes"] if one in axes]
        measured = [one for one in mine if one.tag == c("valAx")]
        others = [one for one in mine if one.tag != c("valAx")]
        if plot["kind"] == "scatter" and len(measured) > 1:
            flat = next((x for x in measured if value(x, "axPos") in "bt"), measured[0])
            others, measured = [flat], [one for one in measured if one is not flat]
        axis = measured[0] if measured else None
        name = "value"
        if "value" in found and value(axis, "axId") != found["value"]["id"]:
            name = "second"
            plot["second"] = True
        lying = plot["kind"] == "bar" and plot["across"]
        if name not in found:
            sharing = [one for one in plots if set(one["axes"]) & set(plot["axes"])] or [plot]
            low, high = span(sharing)
            look = lettered(axis, theme)
            size = look.get("size", usual)
            room = (w - 40) / size if lying else (h - 50) / size
            found[name] = {
                "id": value(axis, "axId"),
                "look": look,
                **axis_of(axis, low, high, room, lying, sharing[0], epoch, theme),
            }
            # Areas and some lines reach from edge to edge: their names stand under the points.
            if value(axis, "crossBetween") == "midCat" and plot["kind"] in ("line", "area"):
                plot["edges"] = True
        if "across" not in found:
            along = others[0] if others else None
            look = lettered(along, theme)
            level = (w - 40) / look.get("size", usual)
            if plot["kind"] == "scatter":
                xs = [x for s in plot["series"] for x in s.get("x", []) if x is not None]
                least, most = min(xs, default=0), max(xs, default=1)
                found["across"] = axis_of(
                    along, min(least, 0), most, level, True, plot, epoch, theme
                )
            else:
                found["across"] = {
                    "hidden": bare(along),
                    "turn": turned(along),
                    "title": said(along.find(c("title")) if along is not None else None),
                    "back": value(along.find(c("scaling")), "orientation") == "maxMin"
                    if along is not None
                    else False,
                    **ruled(along, theme),
                }
        if "look" not in found["across"]:
            found["across"]["look"] = look
    for made in found.values():
        made.pop("id", None)
        if not made["look"]:
            del made["look"]
    return found


def bare(axis: ET.Element | None) -> bool:
    """An axis nothing is written along."""
    return axis is None or on(axis, "delete") or value(axis, "tickLblPos") == "none"


def turned(axis: ET.Element | None) -> float:
    """By how many degrees somebody turned the words along an axis."""
    body = axis.find(f"{c('txPr')}/{a('bodyPr')}") if axis is not None else None
    turn = number(body.get("rot") if body is not None else None) / 60_000
    return turn if abs(turn) <= 90 else 0  # -1000 stands for "as it fits".


def span(plots: list[dict[str, Any]]) -> tuple[float, float]:
    """The lowest and the highest place anything is drawn at."""
    low, high = 0.0, 0.0
    seen: list[float] = []
    for plot in plots:
        rows = [[v or 0 for v in series["values"]] for series in plot["series"]]
        if plot.get("stack") == "share":
            seen += [0.0, 1.0]
        elif plot.get("stack"):
            for at in range(max((len(row) for row in rows), default=0)):
                column = [row[at] for row in rows if at < len(row)]
                seen.append(sum(v for v in column if v > 0))
                seen.append(sum(v for v in column if v < 0))
        else:
            seen += [v for series in plot["series"] for v in series["values"] if v is not None]
    if seen:
        low, high = min(seen), max(seen)
    solid = any(plot["kind"] in ("bar", "area") or plot.get("stack") for plot in plots)
    # Lines may begin higher when they'd all run along the top.
    if solid or low < 0 or high - low > high / 6:
        low = min(low, 0)
    return low, max(high, 0) if high < 0 else high


def axis_of(
    node: ET.Element | None,
    low: float,
    high: float,
    room: float,
    level: bool,
    plot: dict[str, Any],
    epoch: bool,
    theme: Theme,
) -> dict[str, Any]:
    """An axis with values on it, `room` letters long: its marks must not run into each other."""
    scaling = node.find(c("scaling")) if node is not None else None
    least, most = value(scaling, "min"), value(scaling, "max")
    share = plot.get("stack") == "share"
    written = node.find(c("numFmt")) if node is not None else None
    code = (written.get("formatCode") if written is not None else "") or ""
    if share and "%" not in code:
        code = "0%"
    marks: list[tuple[float, str]] = []
    for want in range(10, 1, -1):
        marks = ticks(
            number(least) if least else low,
            number(most) if most else (1.0 if share else high),
            want,
            code,
            epoch,
            step=number(value(node, "majorUnit")),
            fixed=(bool(least), bool(most) or share),
        )
        wide = max(len(text) for _, text in marks) * 0.55 + 1 if level else 1.5
        if (len(marks) - 1) * wide <= room:
            break
    return {
        "hidden": bare(node),
        "title": said(node.find(c("title")) if node is not None else None),
        "back": value(scaling, "orientation") == "maxMin",
        "ticks": marks,
        **ruled(node, theme),
    }


def ruled(axis: ET.Element | None, theme: Theme) -> dict[str, Any]:
    """The grid that stands on an axis, and the line of the axis itself: what the file says of
    their colour, width and place; `false` for none."""
    if axis is None:
        return {"grid": False}
    grid, title = axis.find(c("majorGridlines")), axis.find(c("title"))
    found: dict[str, Any] = {"grid": grid is not None}
    if title is not None:  # Bold, unless it says otherwise.
        found["title_look"] = {"bold": True, **lettered(title, theme)}
    if grid is not None:
        look = line(grid.find(f"{c('spPr')}/{a('ln')}"), theme)
        if look == {}:
            found["grid"] = False
        elif look and look.get("color"):
            found["grid_line"] = {"color": look["color"], "width": look.get("width", 0.75)}
    own = line(axis.find(f"{c('spPr')}/{a('ln')}"), theme)
    if own == {} or on(axis, "delete"):
        found["line"] = False
    elif own and own.get("color"):
        found["line"] = {"color": own["color"], "width": own.get("width", 0.75)}
    # Where it stands on the other axis, when that's not at zero.
    spot, side = value(axis, "crossesAt"), value(axis, "crosses")
    if spot:
        found["at"] = number(spot)
    elif side in ("min", "max"):
        found["at"] = side
    return found


def ticks(
    low: float,
    high: float,
    want: int,
    code: str,
    epoch: bool,
    step: float = 0,
    fixed: tuple[bool, bool] = (False, False),
) -> list[tuple[float, str]]:
    """The marks along an axis at round numbers, with a little room over the highest value."""
    if high <= low:
        high = low + (abs(low) or 1)
    room = (high - low) / 20
    top = high if fixed[1] else high + room
    bottom = low if fixed[0] or low == 0 else low - room
    if step <= 0:
        raw = (top - bottom) / max(want, 1)
        base = 10 ** math.floor(math.log10(raw))
        step = next(m * base for m in (1, 2, 5, 10) if raw <= m * base * 1.0001)
    if (top - bottom) / step > 60:
        step = (top - bottom) / 10
    first = bottom if fixed[0] else math.floor(bottom / step + 1e-9) * step
    last = top if fixed[1] else math.ceil(top / step - 1e-9) * step
    marks, at = [], first
    while at <= last + step * 1e-6:
        near = 0.0 if abs(at) < step * 1e-6 else round(at, 12)
        marks.append((near, formatted(near, code, epoch)))
        at += step
    if marks and fixed[1] and marks[-1][0] < last - step * 1e-6:
        marks.append((round(last, 12), ""))
    return marks


def rows(chart: dict[str, Any]) -> list[str]:
    """A chart's numbers as a model reads them: a row for each category, or for each point."""
    kinds = {"bar": "Bar chart", "pie": "Pie chart", "line": "Line chart", "area": "Area chart",
             "scatter": "Scatter chart", "radar": "Radar chart"}  # fmt: skip
    head = " and ".join(dict.fromkeys(kinds[plot["kind"]] for plot in chart["plots"]))
    out = [head + (f": {chart['title']}" if chart["title"] else "")]
    series = [one for plot in chart["plots"] for one in plot["series"]]

    def plain(one: float | None) -> str:
        return "" if one is None else f"{one:.10g}"

    if any("x" in one for one in series):
        for one in series:
            dots = zip(one.get("x", []), one["values"], strict=False)
            out.append(f"{one['name']}: " + "; ".join(f"{plain(x)}, {plain(y)}" for x, y in dots))
        return out
    out.append("\t".join(["", *(str(one["name"]) for one in series)]))
    names = chart["categories"]
    for at in range(max([len(names), *(len(one["values"]) for one in series)])):
        cells = [one["values"][at] if at < len(one["values"]) else None for one in series]
        out.append("\t".join([names[at] if at < len(names) else str(at + 1), *map(plain, cells)]))
    return out

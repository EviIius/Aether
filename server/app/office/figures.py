"""Drafted flows drawn as pictures for Word files, in the notes template's style.

The figures in the notes template Jake chose are Matplotlib images, so Word files draw each
flow the same way: a title inside the figure, colored header bars, tinted boxes with wrapped
text and bullets, arrows, and bars across the columns. A picture looks the same in Word,
Pages, Google Docs, Quick Look and on a phone, where Word shapes don't. Text is Carlito
(bundled, SIL Open Font License), which is sized like the documents' Calibri.

`png()` returns None when Matplotlib can't load or a flow can't be drawn; the Word file then
draws native shapes instead (`docx.py`).
"""

from __future__ import annotations

import io
import logging
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from . import flows
from .docx import NAVY as WORD_NAVY
from .docx import TONES

log = logging.getLogger(__name__)

FONTS = Path(__file__).parent / "fonts"
DPI = 200
WIDTH = 10.0  # Inches; a Word page shows it 6.5 inches wide.
MARGIN, GAP, PAD = 0.2, 0.32, 0.12
TITLE, HEAD, BODY, SMALL = 15.0, 11.0, 11.0, 10.0  # Points at full size.
LEADING = 1.28
INK = "#262626"
NAVY = "#" + WORD_NAVY
LANE = "#F5F7FA"  # Every other timeline lane.
NOTE_TONES = ("amber", "blue", "green", "purple")
LOCK = threading.Lock()  # One figure at a time: Matplotlib's font caches are shared.


def hex_of(color: str) -> str:
    return "#" + color


# ---------- What to draw, in inches from the top-left ----------


@dataclass
class Words:
    x: float
    y: float  # The first line's top.
    lines: list[str]
    size: float = BODY
    bold: bool = False
    color: str = INK
    align: Literal["left", "center"] = "left"


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float
    fill: str
    edge: str
    width: float = 1.5
    radius: float = 0.07


@dataclass
class Line:
    points: list[tuple[float, float]]
    color: str = NAVY
    width: float = 1.6
    head: bool = True


@dataclass
class Dot:
    x: float
    y: float
    color: str = NAVY
    size: float = 9.0


@dataclass
class Sheet:
    things: list[Words | Box | Line | Dot] = field(default_factory=list)
    height: float = 0.0


class Pen:
    """Measures words in the bundled font, so every box fits what it holds."""

    def __init__(self) -> None:
        from matplotlib.backends.backend_agg import RendererAgg
        from matplotlib.font_manager import FontProperties

        self.renderer = RendererAgg(10, 10, DPI)  # type: ignore[no-untyped-call]
        self.fonts = {
            False: FontProperties(fname=str(FONTS / "Carlito-Regular.ttf")),
            True: FontProperties(fname=str(FONTS / "Carlito-Bold.ttf")),
        }
        self.widths: dict[tuple[str, float, bool], float] = {}

    def font(self, size: float, bold: bool) -> Any:
        prop = self.fonts[bold].copy()
        prop.set_size(size)
        return prop

    def width(self, text: str, size: float, bold: bool = False) -> float:
        key = (text, size, bold)
        if key not in self.widths:
            w, _, _ = self.renderer.get_text_width_height_descent(  # type: ignore[no-untyped-call]
                text, self.font(size, bold), ismath=False
            )
            self.widths[key] = w / DPI
        return self.widths[key]

    def wrap(self, text: str, width: float, size: float, bold: bool = False) -> list[str]:
        lines: list[str] = []
        for paragraph in text.split("\n"):
            line = ""
            for word in paragraph.split():
                trial = f"{line} {word}" if line else word
                if line and self.width(trial, size, bold) > width:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            if line:
                lines.append(line)
        return lines or [""]


def lines_height(count: int, size: float) -> float:
    return count * size * LEADING / 72


@dataclass
class Block:
    """Words for one box: an optional bold label, the text, and bullet points."""

    label: list[str]
    text: list[str]
    points: list[list[str]]
    size: float = BODY

    @property
    def height(self) -> float:
        lines = len(self.label) + len(self.text) + sum(len(p) for p in self.points)
        gaps = 0.05 * (bool(self.label) + bool(self.points))
        return lines_height(lines, self.size) + gaps


BULLET_W = 0.17


def block(
    pen: Pen, item: flows.Item, width: float, label: bool = True, size: float = BODY
) -> Block:
    inner = width - 2 * PAD
    heading = pen.wrap(item.label, inner, size, True) if label and item.label else []
    return Block(
        heading,
        pen.wrap(flows.sentence(item.text), inner, size) if item.text else [],
        [pen.wrap(flows.sentence(point), inner - BULLET_W, size) for point in item.points],
        size,
    )


def put(sheet: Sheet, words: Block, x: float, y: float, w: float, h: float, center: bool) -> None:
    """A block's words inside a box at (x, y, w, h), centered both ways or from the top-left."""
    top = y + (h - words.height) / 2 if center else y + PAD
    align: Literal["left", "center"] = "center" if center and not words.points else "left"
    left = x + w / 2 if align == "center" else x + PAD
    if words.label:
        sheet.things.append(Words(left, top, words.label, words.size, True, NAVY, align))
        top += lines_height(len(words.label), words.size) + 0.05
    if words.text:
        sheet.things.append(Words(left, top, words.text, words.size, align=align))
        top += lines_height(len(words.text), words.size)
    if words.points:
        top += 0.05
        for point in words.points:
            sheet.things.append(Words(x + PAD, top, ["•"], words.size))
            sheet.things.append(Words(x + PAD + BULLET_W, top, point, words.size))
            top += lines_height(len(point), words.size)


def colors(tone: str) -> tuple[str, str, str, str]:
    fill, border, solid, dark = TONES.get(tone, TONES["grey"])
    return hex_of(fill), hex_of(border), hex_of(solid), hex_of(dark)


def bar(sheet: Sheet, pen: Pen, text: str, x: float, y: float, w: float, tone: str) -> float:
    """A solid header bar with white bold words; returns its height."""
    lines = pen.wrap(text.upper(), w - 2 * PAD, HEAD, True)
    h = lines_height(len(lines), HEAD) + 2 * 0.09
    _, _, solid, _ = colors(tone)
    sheet.things.append(Box(x, y, w, h, solid, solid, 1.0, 0.05))
    sheet.things.append(Words(x + w / 2, y + 0.09, lines, HEAD, True, "#FFFFFF", "center"))
    return h


def head(
    sheet: Sheet, lines: list[str], x: float, y: float, w: float, h: float, solid: str
) -> None:
    """A box's header, as high as the highest one beside it, with its words in the middle."""
    sheet.things.append(Box(x, y, w, h, solid, solid, 1.0, 0.05))
    top = y + (h - lines_height(len(lines), HEAD)) / 2
    sheet.things.append(Words(x + w / 2, top, lines, HEAD, True, "#FFFFFF", "center"))


def title(sheet: Sheet, pen: Pen, flow: flows.Flow) -> float:
    if not flow.title:
        return MARGIN
    lines = pen.wrap(flow.title, WIDTH - 2 * MARGIN, TITLE, True)
    sheet.things.append(Words(WIDTH / 2, 0.16, lines, TITLE, True, NAVY, "center"))
    return 0.16 + lines_height(len(lines), TITLE) + 0.2


def notes(sheet: Sheet, pen: Pen, flow: flows.Flow, y: float) -> float:
    if not flow.notes:
        return y
    count = len(flow.notes)
    w = (WIDTH - 2 * MARGIN - 0.2 * (count - 1)) / count
    blocks = [Block([], pen.wrap(note, w - 2 * PAD, SMALL), [], SMALL) for note in flow.notes]
    h = max(b.height for b in blocks) + 2 * PAD
    y += 0.22
    for index, words in enumerate(blocks):
        fill, border, _, _ = colors(NOTE_TONES[index % len(NOTE_TONES)])
        x = MARGIN + index * (w + 0.2)
        sheet.things.append(Box(x, y, w, h, fill, border, 1.3))
        put(sheet, words, x, y, w, h, True)
    return y + h


# ---------- The five kinds ----------


def steps(sheet: Sheet, pen: Pen, flow: flows.Flow, y: float) -> float:
    items = flow.items
    rows = math.ceil(len(items) / 5)
    across = math.ceil(len(items) / rows)
    w = (WIDTH - 2 * MARGIN - GAP * (across - 1)) / across
    labelled = any(item.label for item in items)
    previous: tuple[float, float] | None = None  # Bottom center of the last box of a row.
    for row in range(rows):
        chunk = items[row * across : (row + 1) * across]
        heads = [pen.wrap(i.label.upper(), w - 2 * PAD, HEAD, True) for i in chunk]
        head_h = lines_height(max(len(h) for h in heads), HEAD) + 0.18 if labelled else 0.0
        bodies = [block(pen, item, w, label=False) for item in chunk]
        body_h = max(b.height for b in bodies) + 2 * PAD
        if previous:
            # Back to the start of the next row, like a line of text.
            first = MARGIN + w / 2
            mid = y - GAP / 2
            sheet.things.append(
                Line([previous, (previous[0], mid), (first, mid), (first, y)], NAVY, 1.4)
            )
        for index, (item, words) in enumerate(zip(chunk, bodies, strict=True)):
            tone = item.color or flows.COLORS[(row * across + index) % len(flows.COLORS)]
            fill, border, solid, _ = colors(tone)
            x = MARGIN + index * (w + GAP)
            top = y
            if labelled:
                head(sheet, heads[index], x, top, w, head_h, solid)
                top += head_h + 0.07
            sheet.things.append(Box(x, top, w, body_h, fill, border))
            put(sheet, words, x, top, w, body_h, not item.points)
            if index:
                mid = top + body_h / 2
                sheet.things.append(Line([(x - GAP + 0.04, mid), (x - 0.04, mid)]))
        bottom = y + (head_h + 0.07 if labelled else 0) + body_h
        previous = (MARGIN + (len(chunk) - 1) * (w + GAP) + w / 2, bottom)
        y = bottom + GAP
    return y - GAP


def compare(sheet: Sheet, pen: Pen, flow: flows.Flow, y: float) -> float:
    rows = flow.sections
    names = [s.name.upper() for s in rows if s.name]
    label_w = 0.0
    if names:
        label_w = min(2.2, max(1.0, max(pen.width(n, HEAD, True) for n in names) + 0.3))
    longest = max(len(s.items) for s in rows)
    left = MARGIN + label_w
    w = (WIDTH - left - MARGIN - GAP * (longest - 1)) / longest
    for index, section in enumerate(rows):
        tone = flows.section_tone(section, index)
        fill, border, solid, _ = colors(tone)
        bodies = [block(pen, item, w) for item in section.items]
        h = max(b.height for b in bodies) + 2 * PAD
        if section.name:
            lines = pen.wrap(section.name.upper(), label_w - 0.2, HEAD, True)
            top = y + (h - lines_height(len(lines), HEAD)) / 2
            sheet.things.append(Words(MARGIN + 0.02, top, lines, HEAD, True, solid))
        for column, (item, words) in enumerate(zip(section.items, bodies, strict=True)):
            x = left + column * (w + GAP)
            item_fill, item_border = (colors(item.color)[:2]) if item.color else (fill, border)
            sheet.things.append(Box(x, y, w, h, item_fill, item_border))
            put(sheet, words, x, y, w, h, not item.points and not item.label)
            if column:
                mid = y + h / 2
                sheet.things.append(Line([(x - GAP + 0.04, mid), (x - 0.04, mid)]))
        y += h + 0.2
    return y - 0.2


def timeline(sheet: Sheet, pen: Pen, flow: flows.Flow, y: float) -> float:
    spans = flows.periods(flow)
    named = any(lane.name for lane in flow.lanes)
    label_w = 0.0
    if named:
        widest = max(pen.width(lane.name.upper(), HEAD, True) for lane in flow.lanes if lane.name)
        label_w = min(1.8, max(0.9, widest + 0.3))
    left = MARGIN + label_w
    column = (WIDTH - left - MARGIN) / len(spans)
    # The axis: a line with a dot and a label for each period.
    heads = [pen.wrap(span, column - 0.1, HEAD, True) for span in spans]
    head_h = lines_height(max(len(h) for h in heads), HEAD)
    for index, lines in enumerate(heads):
        sheet.things.append(
            Words(left + column * (index + 0.5), y, lines, HEAD, True, NAVY, "center")
        )
    axis = y + head_h + 0.16
    sheet.things.append(
        Line([(left + 0.05, axis), (WIDTH - MARGIN - 0.05, axis)], NAVY, 2.4, False)
    )
    for index in range(len(spans)):
        sheet.things.append(Dot(left + column * (index + 0.5), axis))
    y = axis + 0.22
    box_w = column - 0.18
    for lane_index, lane in enumerate(flow.lanes):
        tone = flows.lane_tone(flow, lane_index)
        fill, border, solid, _ = colors(tone)
        cells: dict[int, list[tuple[flows.Item, Block]]] = {}
        for item in flow.items:
            if flows.lane_of(flow, item) != lane_index:
                continue
            spot = spans.index(item.period or "—")
            cells.setdefault(spot, []).append((item, block(pen, item, box_w)))
        heights = [
            sum(b.height + 2 * PAD for _, b in cell) + 0.1 * (len(cell) - 1)
            for cell in cells.values()
        ]
        h = max([*heights, lines_height(1, BODY) + 2 * PAD]) + 0.2
        if lane_index % 2 == 0 and len(flow.lanes) > 1:
            sheet.things.append(Box(0.06, y, WIDTH - 0.12, h, LANE, LANE, 0.0, 0.05))
        if lane.name:
            lines = pen.wrap(lane.name.upper(), label_w - 0.2, HEAD, True)
            top = y + (h - lines_height(len(lines), HEAD)) / 2
            sheet.things.append(Words(MARGIN + 0.02, top, lines, HEAD, True, solid))
        for spot, cell in cells.items():
            x = left + column * spot + 0.09
            top = y + 0.1
            for item, words in cell:
                # One event in its period fills the lane's height, so a lane reads as a row.
                box_h = h - 0.2 if len(cell) == 1 else words.height + 2 * PAD
                item_fill, item_border = (colors(item.color)[:2]) if item.color else (fill, border)
                sheet.things.append(Box(x, top, box_w, box_h, item_fill, item_border))
                put(sheet, words, x, top, box_w, box_h, not item.points)
                top += box_h + 0.1
        y += h + 0.06
    return y - 0.06


def groups(sheet: Sheet, pen: Pen, flow: flows.Flow, y: float) -> float:
    sections = flow.sections or [flows.Section()]
    if flow.top:
        h = bar(sheet, pen, flow.top, MARGIN, y, WIDTH - 2 * MARGIN, "navy")
        y += h + 0.16
    per_row = min(4, len(sections))
    w = (WIDTH - 2 * MARGIN - 0.25 * (per_row - 1)) / per_row
    for start in range(0, len(sections), per_row):
        row = sections[start : start + per_row]
        if flow.top and start == 0:
            for index in range(len(row)):
                cx = MARGIN + index * (w + 0.25) + w / 2
                sheet.things.append(Line([(cx, y - 0.16), (cx, y)], NAVY, 1.6, False))
        heads = [pen.wrap(s.name.upper(), w - 2 * PAD, HEAD, True) for s in row]
        head_h = (
            lines_height(max(len(h) for h in heads), HEAD) + 0.18 if any(s.name for s in row) else 0
        )
        lists: list[list[tuple[Block, bool]]] = []
        for section in row:
            entries = []
            for item in section.items:
                text = f"{item.label}: {item.text}" if item.label else flows.sentence(item.text)
                lines = pen.wrap(text, w - 2 * PAD - BULLET_W, BODY)
                under = w - 2 * PAD - 2 * BULLET_W
                points = [pen.wrap(flows.sentence(p), under, BODY) for p in item.points]
                entries.append((Block([], lines, points), bool(item.label)))
            lists.append(entries)
        body_h = (
            max(
                sum(b.height for b, _ in entries) + 0.08 * max(0, len(entries) - 1)
                for entries in lists
            )
            + 2 * PAD
        )
        for index, (section, entries) in enumerate(zip(row, lists, strict=True)):
            tone = flows.section_tone(section, start + index, flows.COLORS[(start + index) % 6])
            fill, border, solid, _ = colors(tone)
            x = MARGIN + index * (w + 0.25)
            top = y
            if head_h:
                head(sheet, heads[index], x, top, w, head_h, solid)
                top += head_h + 0.07
            sheet.things.append(Box(x, top, w, body_h, fill, border))
            line_top = top + PAD
            for words, _ in entries:
                sheet.things.append(Words(x + PAD, line_top, ["•"], BODY))
                sheet.things.append(Words(x + PAD + BULLET_W, line_top, words.text, BODY))
                line_top += lines_height(len(words.text), BODY)
                for point in words.points:
                    sheet.things.append(Words(x + PAD + BULLET_W, line_top, ["–"], BODY))
                    sheet.things.append(Words(x + PAD + 2 * BULLET_W, line_top, point, BODY))
                    line_top += lines_height(len(point), BODY)
                line_top += 0.08
        y += (head_h + 0.07 if head_h else 0) + body_h + 0.22
    y -= 0.22
    if flow.bottom:
        lines = pen.wrap(flow.bottom, WIDTH - 2 * MARGIN - 2 * PAD, BODY)
        h = lines_height(len(lines), BODY) + 2 * PAD
        y += 0.2
        fill, border, _, _ = colors("amber")
        sheet.things.append(Box(MARGIN, y, WIDTH - 2 * MARGIN, h, fill, border))
        sheet.things.append(Words(WIDTH / 2, y + PAD, lines, BODY, align="center"))
        y += h
    return y


def hub(sheet: Sheet, pen: Pen, flow: flows.Flow, y: float) -> float:
    items = flow.items
    center_w = 2.5 if items else WIDTH - 2 * MARGIN
    side_w = (WIDTH - 2 * MARGIN - center_w - 2 * 0.7) / 2
    half = math.ceil(len(items) / 2)
    columns = [items[:half], items[half:]]
    stacks: list[list[tuple[flows.Item, Block]]] = [
        [(item, block(pen, item, side_w)) for item in column] for column in columns
    ]
    heights = [
        sum(b.height + 2 * PAD for _, b in stack) + 0.16 * max(0, len(stack) - 1)
        for stack in stacks
    ]
    center_lines = pen.wrap(flow.center or flow.title or "", center_w - 2 * PAD, HEAD + 1, True)
    center_h = lines_height(len(center_lines), HEAD + 1) + 2 * 0.2
    total = max([*heights, center_h])
    cx = WIDTH / 2 - center_w / 2
    cy = y + (total - center_h) / 2
    for side, stack in enumerate(stacks):
        x = MARGIN if side == 0 else WIDTH - MARGIN - side_w
        top = y + (total - heights[side]) / 2
        for index, (item, words) in enumerate(stack):
            number = index + (0 if side == 0 else half)
            tone = item.color or flows.COLORS[number % len(flows.COLORS)]
            fill, border, solid, _ = colors(tone)
            h = words.height + 2 * PAD
            # A spoke from the center's side to the box.
            start = (cx if side == 0 else cx + center_w, cy + center_h / 2)
            end = (x + side_w if side == 0 else x, top + h / 2)
            sheet.things.append(Line([start, end], solid, 1.6, False))
            sheet.things.append(Dot(end[0], end[1], solid, 7.0))
            sheet.things.append(Box(x, top, side_w, h, fill, border))
            put(sheet, words, x, top, side_w, h, False)
            top += h + 0.16
    sheet.things.append(Box(cx, cy, center_w, center_h, NAVY, NAVY, 2.0, 0.1))
    sheet.things.append(
        Words(WIDTH / 2, cy + 0.2, center_lines, HEAD + 1, True, "#FFFFFF", "center")
    )
    return y + total


KINDS = {"steps": steps, "compare": compare, "timeline": timeline, "groups": groups, "hub": hub}


def layout(flow: flows.Flow, pen: Pen) -> Sheet:
    sheet = Sheet()
    y = title(sheet, pen, flow)
    y = KINDS[flow.kind](sheet, pen, flow, y)
    y = notes(sheet, pen, flow, y)
    sheet.height = y + MARGIN
    return sheet


def draw(sheet: Sheet, pen: Pen) -> bytes:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
    from matplotlib.path import Path as Curve

    figure = Figure(figsize=(WIDTH, sheet.height), dpi=DPI)
    FigureCanvasAgg(figure)
    axes = figure.add_axes((0, 0, 1, 1))
    axes.set_xlim(0, WIDTH)
    axes.set_ylim(sheet.height, 0)  # Inches from the top, as laid out.
    axes.axis("off")
    for thing in sheet.things:
        if isinstance(thing, Box):
            axes.add_patch(
                FancyBboxPatch(
                    (thing.x, thing.y),
                    thing.w,
                    thing.h,
                    boxstyle=f"round,pad=0,rounding_size={thing.radius}",
                    facecolor=thing.fill,
                    edgecolor=thing.edge,
                    linewidth=thing.width,
                )
            )
        elif isinstance(thing, Words):
            axes.text(
                thing.x,
                thing.y,
                "\n".join(thing.lines),
                fontproperties=pen.font(thing.size, thing.bold),
                color=thing.color,
                ha=thing.align,
                va="top",
                multialignment=thing.align,
                linespacing=LEADING,
                parse_math=False,  # "$40 to $55" is money, not math.
            )
        elif isinstance(thing, Line):
            codes = [Curve.MOVETO] + [Curve.LINETO] * (len(thing.points) - 1)
            axes.add_patch(
                FancyArrowPatch(
                    path=Curve(thing.points, codes),
                    arrowstyle="-|>" if thing.head else "-",
                    mutation_scale=13,
                    color=thing.color,
                    linewidth=thing.width,
                    shrinkA=0,
                    shrinkB=0,
                )
            )
        else:
            axes.plot([thing.x], [thing.y], "o", markersize=thing.size, color=thing.color)
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=DPI, facecolor="white", metadata={"Software": None})
    return buffer.getvalue()


def png(flow: flows.Flow) -> tuple[bytes, float] | None:
    """The flow as a PNG and its height in inches at 6.5 inches wide; None when it can't be
    drawn (Matplotlib missing, or a flow it can't lay out), so shapes are drawn instead."""
    try:
        return drawn(repr(flow), flow)
    except Exception:  # A figure must never stop the document.
        log.warning("figure fell back to Word shapes", exc_info=True)
        return None


DRAWN: OrderedDict[str, tuple[bytes, float]] = OrderedDict()  # The newest figures, ready.
KEPT = 40


def drawn(key: str, flow: flows.Flow) -> tuple[bytes, float]:
    """A figure takes a tenth of a second to draw, and a document made from an answer is made
    again each time it's opened, looked at with changes, or asked for one of its pictures."""
    with LOCK:
        if key in DRAWN:
            DRAWN.move_to_end(key)
            return DRAWN[key]
        pen = Pen()
        sheet = layout(flow, pen)
        DRAWN[key] = draw(sheet, pen), sheet.height * 6.5 / WIDTH
        while len(DRAWN) > KEPT:
            DRAWN.popitem(last=False)
        return DRAWN[key]

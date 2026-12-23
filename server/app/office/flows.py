"""Drafted flows: small diagrams the model writes as ```flow blocks, drawn by the host.

The model writes a few plain lines and never places a box. The chat draws them as figures
that fit a phone; a Word file draws them as native shapes (see `docx.py`). The kinds follow
the figures in the notes template:

- steps: a process, left to right with arrows (`- Label: what happens`).
- compare: rows of steps, such as Before and After, each row named (`Before:`).
- timeline: periods across and lanes down (`- 2027 | Deliver | what happens`).
- groups: a top box, columns of items under it, and a bottom box.
- hub: a center box with spokes around it.

Any kind can end with `note:` boxes. A line `Name (color):` starts a section; `(color)` after
a label or an item picks its color: blue, green, purple, amber, red or grey. Bullets indented
under an item (`  - point`) are its points, listed inside its box. Anything that can't be
read as a flow is shown as plain text instead.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Literal

Kind = Literal["steps", "compare", "timeline", "groups", "hub"]
KINDS: tuple[Kind, ...] = ("steps", "compare", "timeline", "groups", "hub")
COLORS = ("blue", "green", "purple", "amber", "red", "grey")
ALIASES = {
    "yellow": "amber",
    "gold": "amber",
    "orange": "amber",
    "gray": "grey",
    "violet": "purple",
    "navy": "blue",
    "teal": "green",
}
ROW_TONES = ("red", "green", "blue", "purple", "amber", "grey")  # Before is red, after green.
SECTION_LIMIT, ITEM_LIMIT, TOTAL_LIMIT, TEXT_LIMIT, LABEL_LIMIT = 8, 12, 48, 240, 48
POINT_LIMIT, POINT_TEXT_LIMIT = 6, 160  # Indented bullets under one item.
KEYS = ("type", "kind", "title", "caption", "note", "top", "bottom", "center", "hub", "lanes")
COLOR_TAG = re.compile(r"\s*\((" + "|".join([*COLORS, *ALIASES]) + r")\)\s*$", re.I)
BULLET = re.compile(r"^(?:[-*•]|\d{1,2}[.)])\s+")


@dataclass
class Item:
    text: str
    label: str = ""
    color: str = ""
    period: str = ""  # Timeline only.
    lane: str = ""  # Timeline only.
    points: list[str] = field(default_factory=list)  # Indented bullets under the item.


@dataclass
class Section:
    name: str = ""
    color: str = ""
    items: list[Item] = field(default_factory=list)


@dataclass
class Flow:
    kind: Kind
    title: str = ""
    caption: str = ""
    sections: list[Section] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    top: str = ""
    bottom: str = ""
    center: str = ""
    lanes: list[Section] = field(default_factory=list)  # Timeline: name and color per lane.

    @property
    def items(self) -> list[Item]:
        return [item for section in self.sections for item in section.items]


def tone(name: str) -> str:
    name = name.strip().lower()
    return name if name in COLORS else ALIASES.get(name, "")


def colored(text: str) -> tuple[str, str]:
    """Text without a trailing "(color)", and that color."""
    match = COLOR_TAG.search(text)
    if not match:
        return text.strip(), ""
    return text[: match.start()].strip(), tone(match.group(1))


def clip(text: str, limit: int = TEXT_LIMIT) -> str:
    text = " ".join(text.replace("\\n", "\n").split(" ")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def sentence(text: str) -> str:
    """A box's words start with a capital, however the model wrote them; "iPhone" stays."""
    first = text.split(maxsplit=1)[:1]
    return text[:1].upper() + text[1:] if first and first[0] == first[0].lower() else text


def item_of(text: str, kind: str) -> Item:
    text, color = colored(text)
    if kind == "timeline" and "|" in text:
        parts = [p.strip() for p in text.split("|")]
        period = parts[0]
        lane = parts[1] if len(parts) > 2 else ""
        body = " | ".join(parts[2:] if len(parts) > 2 else parts[1:])
        body, inner = colored(body)
        return Item(clip(body), "", color or inner, clip(period, 32), clip(lane, LABEL_LIMIT))
    label, sep, rest = text.partition(":")
    if sep and rest.strip() and 0 < len(label) <= LABEL_LIMIT and "|" not in label:
        label, inner = colored(label)
        return Item(clip(rest.strip()), clip(label, LABEL_LIMIT), color or inner)
    return Item(clip(text), "", color)


def opener(text: str) -> tuple[str, str, str] | None:
    """A bullet that names a row or column with a color ("Before (red):", "After (green):
    online form"): its name, color and any text after the colon."""
    text = text.strip()
    label, sep, rest = text.partition(":")
    if not sep or "|" in label:
        return None
    name, color = colored(label)
    if not color or not 0 < len(name) <= LABEL_LIMIT:
        return None
    return name, color, rest.strip()


def parse(source: str) -> Flow | None:
    """A flow from its lines, or None when there's nothing to draw."""
    settings: dict[str, str] = {}
    notes: list[str] = []
    sections: list[Section] = []
    raw = source.replace("\r", "").replace("\t", "    ").split("\n")
    lines = [line.strip() for line in raw]
    declared = next(
        (
            line.split(":", 1)[1].strip().lower()
            for line in lines
            if line.lower().startswith(("type:", "kind:"))
        ),
        "",
    )
    kind = declared if declared in KINDS else ""
    current: Item | None = None  # The item an indented bullet belongs to.
    # A compare's rows (a groups' columns) are opened by "Before (red):" lines. Models often
    # write them as bullets ("- Before (red): paper forms"); until a real opener line is
    # seen, a colored bullet like that opens the row instead of being one of its steps.
    openers = kind in ("compare", "groups")
    bare = False  # Under a bulleted opener with no text, indented bullets are its items.

    def add(item: Item) -> Item | None:
        if not sections:
            sections.append(Section())
        if len(sections[-1].items) >= ITEM_LIMIT:
            return None
        sections[-1].items.append(item)
        return item

    for original, line in zip(raw, lines, strict=True):
        if not line:
            continue
        bullet = BULLET.match(line)
        indented = len(original) - len(original.lstrip()) >= 2
        if bullet and indented and bare:
            add(item_of(line[bullet.end() :], kind))
            continue
        bare = False
        if bullet and indented and current is not None:
            if len(current.points) < POINT_LIMIT:
                current.points.append(clip(line[bullet.end() :], POINT_TEXT_LIMIT))
            continue
        if bullet:
            opened = opener(line[bullet.end() :]) if openers else None
            if opened is None:
                current = add(item_of(line[bullet.end() :], kind))
                continue
            name, color, rest = opened
            current = None
            if len(sections) < SECTION_LIMIT:
                sections.append(Section(clip(name, LABEL_LIMIT), color))
                if rest:
                    current = add(Item(clip(rest)))
                else:
                    bare = True
            continue
        current = None
        key, sep, value = line.partition(":")
        key = key.strip().lower()
        if sep and key in KEYS and value.strip():
            if key == "note":
                notes.append(clip(value.strip()))
            else:
                settings.setdefault(key, value.strip())
            continue
        if line.endswith(":") and len(line) <= LABEL_LIMIT + 12:
            openers = False  # Real opener lines: bullets are steps again.
            if len(sections) < SECTION_LIMIT:
                name, color = colored(line[:-1])
                sections.append(Section(clip(name, LABEL_LIMIT), color))
            continue
        # A loose line of text: an item of the current section, so nothing is lost.
        current = add(item_of(line, kind))
    sections = [s for s in sections if s.items]
    total = 0
    for section in sections:
        section.items = section.items[: max(0, TOTAL_LIMIT - total)]
        total += len(section.items)
    sections = [s for s in sections if s.items]
    center = settings.get("center") or settings.get("hub", "")
    if not kind:
        if any(i.period for s in sections for i in s.items) or any(
            "|" in i.text for s in sections for i in s.items
        ):
            kind = "timeline"
        elif center:
            kind = "hub"
        elif settings.get("top") or settings.get("bottom"):
            kind = "groups"
        elif len(sections) > 1:
            kind = "compare"
        else:
            kind = "steps"
    if kind == "timeline":
        # Items read before the type line was seen still split into period and lane.
        for section in sections:
            for index, item in enumerate(section.items):
                if not item.period:
                    split = item_of(
                        f"{item.label}: {item.text}" if item.label else item.text, "timeline"
                    )
                    split.points = item.points
                    section.items[index] = split
    flow = Flow(
        kind=kind,
        title=clip(settings.get("title", ""), 160),
        caption=clip(settings.get("caption", ""), 200),
        sections=sections,
        notes=notes[:4],
        top=clip(settings.get("top", "")),
        bottom=clip(settings.get("bottom", "")),
        center=clip(center),
    )
    if kind == "timeline":
        named = [colored(part) for part in settings.get("lanes", "").split(",") if part.strip()]
        flow.lanes = [Section(clip(name, LABEL_LIMIT), color) for name, color in named][:4]
        for item in flow.items:
            if item.lane and not any(lane.name.lower() == item.lane.lower() for lane in flow.lanes):
                if len(flow.lanes) < 4:
                    flow.lanes.append(Section(item.lane))
        if not flow.lanes:
            flow.lanes = [Section("")]
    if kind == "steps" and len(sections) > 1:
        # Steps are one row: sections become the steps' labels.
        merged = Section()
        for section in sections:
            for item in section.items:
                merged.items.append(
                    Item(
                        item.text,
                        item.label or section.name,
                        item.color or section.color,
                        points=item.points,
                    )
                )
        flow.sections = [merged]
    if not flow.items and not flow.center and not flow.top:
        return None
    return flow


def default_caption(flow: Flow) -> str:
    """A figure's caption when the model gave none: what the flow is about, briefly."""
    caption = flow.caption or flow.title
    if not caption:
        items = flow.items
        if flow.kind == "steps" and items and all(i.label for i in items):
            caption = " → ".join(i.label for i in items)
        elif flow.kind == "compare":
            caption = " and ".join(s.name for s in flow.sections if s.name)
        elif flow.kind == "timeline" and items:
            spans = periods(flow)
            caption = spans[0] if len(spans) == 1 else f"{spans[0]} to {spans[-1]}"
        elif flow.kind == "groups":
            caption = flow.top or " / ".join(s.name for s in flow.sections if s.name)
        elif flow.kind == "hub":
            caption = flow.center
        caption = caption or (items[0].label or items[0].text if items else "")
    caption = re.sub(r"^\s*figure\s+\d+[.:]\s*", "", caption, flags=re.I)
    return clip(caption or "Flow", 120)


def periods(flow: Flow) -> list[str]:
    seen: list[str] = []
    for item in flow.items:
        period = item.period or "—"
        if period not in seen and len(seen) < 8:
            seen.append(period)
    return seen


def lane_of(flow: Flow, item: Item) -> int:
    for index, lane in enumerate(flow.lanes):
        if lane.name.lower() == item.lane.lower():
            return index
    return 0


def lane_tone(flow: Flow, index: int) -> str:
    return flow.lanes[index].color or ROW_TONES[index % len(ROW_TONES)]


def section_tone(section: Section, index: int, default: str = "") -> str:
    return section.color or default or ROW_TONES[index % len(ROW_TONES)]


# ---------- Layout, in points, for drawing at a fixed width (a Word page) ----------

Shape = Literal["box", "chip", "label", "arrow", "line", "dot"]


@dataclass
class Part:
    """One drawn thing. Boxes and labels hold paragraphs; arrows and lines run from (x, y)
    to (x + w, y + h)."""

    shape: Shape
    x: float
    y: float
    w: float
    h: float
    tone: str = "grey"
    paragraphs: list[tuple[str, bool]] = field(default_factory=list)  # (text, bold)
    size: float = 8.0
    align: Literal["ctr", "l"] = "ctr"
    solid: bool = False  # Filled with the tone itself, white words: headers.
    strong: bool = False  # A heavier border: the hub's center.
    color: str = ""  # Words in the tone's dark shade instead of black.


WIDTH = 468.0  # Points: 6.5 inches.
LEADING = 1.22
PAD = 6.0
GAP = 16.0


def text_lines(paragraphs: list[tuple[str, bool]], width: float, size: float) -> int:
    """Lines the words need at this width (an estimate a little on the safe side)."""
    per_line = max(4, int((width - 2 * PAD) / (size * 0.53)))
    return sum(max(1, math.ceil(len(text) / per_line)) for text, _ in paragraphs) or 1


def height_for(paragraphs: list[tuple[str, bool]], width: float, size: float = 8.0) -> float:
    return text_lines(paragraphs, width, size) * size * LEADING + 2 * PAD + 2


def item_paragraphs(item: Item, with_label: bool = True) -> list[tuple[str, bool]]:
    paragraphs = []
    if with_label and item.label:
        paragraphs.append((item.label.upper(), True))
    text = sentence(item.text)
    paragraphs.extend((line, False) for line in text.split("\n") if line.strip())
    paragraphs.extend((f"• {sentence(point)}", False) for point in item.points)
    return paragraphs or [("", False)]


def listed(items: list[Item]) -> list[tuple[str, bool]]:
    """A group's items as bullets, each item's points under it."""
    lines: list[tuple[str, bool]] = []
    for item in items:
        text = f"{item.label}: {item.text}" if item.label else sentence(item.text)
        lines.append((f"• {text}", False))
        lines.extend((f"   – {sentence(point)}", False) for point in item.points)
    return lines


def chain(
    items: list[Item],
    x: float,
    y: float,
    width: float,
    tones: list[str],
    chips: bool,
    parts: list[Part],
    per_row: int = 5,
) -> float:
    """A process: rows of boxes with arrows, snaking back on the next row. Returns the
    height used."""
    count = len(items)
    rows = math.ceil(count / per_row)
    across = math.ceil(count / rows)
    box_w = (width - (across - 1) * GAP) / across
    top = y
    for row in range(rows):
        chunk = list(range(row * across, min(count, (row + 1) * across)))
        chip_h = 0.0
        if chips:
            chip_h = max(height_for([(items[i].label.upper(), True)], box_w) for i in chunk)
        body_h = max(
            max(40.0, height_for(item_paragraphs(items[i], not chips), box_w)) for i in chunk
        )
        lead = chip_h + (4 if chips else 0)
        for position, index in enumerate(chunk):
            column = position if row % 2 == 0 else across - 1 - position
            bx = x + column * (box_w + GAP)
            if chips:
                parts.append(
                    Part(
                        "chip",
                        bx,
                        top,
                        box_w,
                        chip_h,
                        tones[index],
                        [(items[index].label.upper(), True)],
                        solid=True,
                    )
                )
            parts.append(
                Part(
                    "box",
                    bx,
                    top + lead,
                    box_w,
                    body_h,
                    tones[index],
                    item_paragraphs(items[index], not chips),
                )
            )
            if position:
                mid = top + lead + body_h / 2
                if row % 2 == 0:
                    parts.append(Part("arrow", bx - GAP + 3, mid, GAP - 6, 0, "navy"))
                else:
                    parts.append(Part("arrow", bx + box_w + GAP - 3, mid, -(GAP - 6), 0, "navy"))
        height = lead + body_h
        if row < rows - 1:
            # Down to the next row, which starts under this row's last box.
            last = across - 1 if row % 2 == 0 else 0
            cx = x + last * (box_w + GAP) + box_w / 2
            parts.append(Part("arrow", cx, top + height + 2, 0, 18, "navy"))
            top += height + 22
        else:
            top += height
    return top - y


def notes_row(notes: list[str], y: float, parts: list[Part]) -> float:
    if not notes:
        return 0.0
    top = y + 12
    for row in range(0, len(notes), 2):
        pair = notes[row : row + 2]
        width = (WIDTH - 12 * (len(pair) - 1)) / len(pair)
        height = max(height_for([(n, False)], width, 8.5) for n in pair)
        for index, note in enumerate(pair):
            parts.append(
                Part(
                    "box",
                    index * (width + 12),
                    top,
                    width,
                    height,
                    ("amber", "blue")[(row + index) % 2],
                    [(note, False)],
                    size=8.5,
                )
            )
        top += height + 10
    return top - 10 - y


def layout(flow: Flow) -> tuple[list[Part], float]:
    """Every part of the flow at the page's width, and the height it takes."""
    parts: list[Part] = []
    if flow.kind == "steps":
        items = flow.items
        tones = [i.color or flow.sections[0].color or "blue" for i in items]
        chips = all(i.label and len(i.label) <= 28 for i in items)
        height = chain(items, 0, 0, WIDTH, tones, chips, parts)
    elif flow.kind == "compare":
        label_w = 70.0
        height = 0.0
        for index, section in enumerate(flow.sections):
            hue = section_tone(section, index)
            used = chain(
                section.items,
                label_w,
                height,
                WIDTH - label_w,
                [i.color or hue for i in section.items],
                False,
                parts,
                per_row=4,
            )
            parts.append(
                Part(
                    "label",
                    0,
                    height,
                    label_w - 6,
                    used,
                    hue,
                    [(section.name.upper() or f"ROW {index + 1}", True)],
                    size=9,
                    align="l",
                    color=hue,
                )
            )
            height += used + 18
        height -= 18
    elif flow.kind == "timeline":
        height = timeline(flow, parts)
    elif flow.kind == "groups":
        height = groups(flow, parts)
    else:
        height = hub(flow, parts)
    height += notes_row(flow.notes, height, parts)
    return parts, height


def timeline(flow: Flow, parts: list[Part]) -> float:
    columns = periods(flow)
    named = any(lane.name for lane in flow.lanes)
    label_w = 70.0 if named else 0.0  # Lane names read across: rotated words don't travel.
    col_w = (WIDTH - label_w) / len(columns)
    for index, period in enumerate(columns):
        parts.append(
            Part(
                "label",
                label_w + index * col_w,
                0,
                col_w,
                16,
                "navy",
                [(period, True)],
                size=9,
                color="navy",
            )
        )
    axis = 26.0
    parts.append(Part("line", label_w, axis, WIDTH - label_w, 0, "navy"))
    for index in range(len(columns)):
        cx = label_w + index * col_w + col_w / 2
        parts.append(Part("dot", cx - 4, axis - 4, 8, 8, "navy", solid=True))
    top = axis + 10
    for lane_index, lane in enumerate(flow.lanes):
        cells: dict[int, list[str]] = {}
        for item in flow.items:
            if lane_of(flow, item) == lane_index:
                column = columns.index(item.period or "—") if (item.period or "—") in columns else 0
                cells.setdefault(column, []).append(sentence(item.text))
        if not cells:
            continue
        inner = col_w - 6
        height = max(
            max(40.0, height_for([(t, False) for t in texts], inner)) for texts in cells.values()
        )
        hue = lane_tone(flow, lane_index)
        for column, texts in cells.items():
            parts.append(
                Part(
                    "box",
                    label_w + column * col_w + 3,
                    top,
                    inner,
                    height,
                    hue,
                    [(t, False) for t in texts],
                )
            )
        if named:
            parts.append(
                Part(
                    "label",
                    0,
                    top,
                    label_w - 6,
                    height,
                    hue,
                    [(lane.name.upper(), True)],
                    size=8,
                    align="l",
                    color=hue,
                )
            )
        top += height + 8
    return top - 8


def groups(flow: Flow, parts: list[Part]) -> float:
    top = 0.0
    if flow.top:
        height = height_for([(flow.top, True)], WIDTH, 9)
        parts.append(
            Part("chip", 0, 0, WIDTH, height, "navy", [(flow.top, True)], size=9, solid=True)
        )
        top = height + 14
    count = max(1, len(flow.sections))
    gap = 10.0
    width = (WIDTH - (count - 1) * gap) / count
    head = max(height_for([(s.name, True)], width) for s in flow.sections) if flow.sections else 0
    body = max(
        (max(48.0, height_for(listed(s.items), width)) for s in flow.sections),
        default=0.0,
    )
    for index, section in enumerate(flow.sections):
        x = index * (width + gap)
        hue = section_tone(section, index, "blue")
        if flow.top:
            parts.append(Part("line", x + width / 2, top - 14, 0, 14, "navy"))
        parts.append(Part("chip", x, top, width, head, hue, [(section.name, True)], solid=True))
        parts.append(
            Part(
                "box",
                x,
                top + head + 3,
                width,
                body,
                hue,
                listed(section.items),
                align="l",
            )
        )
    top += head + 3 + body
    if flow.bottom:
        height = height_for([(flow.bottom, False)], WIDTH)
        parts.append(Part("box", 0, top + 12, WIDTH, height, "amber", [(flow.bottom, False)]))
        top += 12 + height
    return top


def hub(flow: Flow, parts: list[Part]) -> float:
    spokes = flow.items[:6]
    upper = spokes[: math.ceil(len(spokes) / 2)]
    lower = spokes[len(upper) :]
    gap = 12.0
    width = (WIDTH - 2 * gap) / 3

    def row(items: list[Item], y: float) -> tuple[float, list[float]]:
        if not items:
            return 0.0, []
        height = max(max(36.0, height_for(item_paragraphs(i), width)) for i in items)
        offset = (WIDTH - (len(items) * width + (len(items) - 1) * gap)) / 2
        centers = []
        for index, item in enumerate(items):
            x = offset + index * (width + gap)
            parts.append(
                Part("box", x, y, width, height, item.color or "grey", item_paragraphs(item))
            )
            centers.append(x + width / 2)
        return height, centers

    top_h, top_centers = row(upper, 0)
    center_y = top_h + (30 if upper else 0)
    center_w = WIDTH * 0.56
    center_h = max(54.0, height_for([(flow.center, False)], center_w, 9))
    center_x = (WIDTH - center_w) / 2
    parts.append(
        Part(
            "box",
            center_x,
            center_y,
            center_w,
            center_h,
            "blue",
            [(flow.center or "Center", False)],
            size=9,
            strong=True,
        )
    )
    for cx in top_centers:
        target = min(max(cx, center_x + 12), center_x + center_w - 12)
        parts.append(Part("arrow", cx, top_h + 2, target - cx, center_y - top_h - 4, "navy"))
    bottom_y = center_y + center_h + 30
    bottom_h, bottom_centers = row(lower, bottom_y)
    for cx in bottom_centers:
        target = min(max(cx, center_x + 12), center_x + center_w - 12)
        parts.append(
            Part(
                "arrow",
                cx,
                bottom_y - 2,
                target - cx,
                -(bottom_y - center_y - center_h - 4),
                "navy",
            )
        )
    return bottom_y + bottom_h if lower else center_y + center_h

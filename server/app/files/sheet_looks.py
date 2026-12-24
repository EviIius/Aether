"""How a workbook's cells look: fonts, fills, borders and alignment from its styles, colours from
its theme, and what tables and rules put over them.

A look is a dict with only what differs from a plain cell, as the page draws it. Tables and rules
bring partial looks (`dxf` in the file), whose colours stay names ("theme:4:0.6") until they're
used, so Excel's own table styles can be kept in a file (table_styles.json)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .drawing import Theme
from .number_format import BUILTIN, is_date_format, is_percent

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
Look = dict[str, Any]
# The theme's colours as cells count them: the ground and the letters come first.
THEME = ("lt1", "dk1", "lt2", "dk2", *(f"accent{n}" for n in range(1, 7)), "hlink", "folHlink")
FIRST = "000000 FFFFFF FF0000 00FF00 0000FF FFFF00 FF00FF 00FFFF"
INDEXED = (
    f"{FIRST} {FIRST} "
    "800000 008000 000080 808000 800080 008080 C0C0C0 808080 9999FF 993366 FFFFCC CCFFFF "
    "660066 FF8080 0066CC CCCCFF 000080 FF00FF FFFF00 00FFFF 800080 800000 008080 0000FF "
    "00CCFF CCFFFF CCFFCC FFFF99 99CCFF FF99CC CC99FF FFCC99 3366FF 33CCCC 99CC00 FFCC00 "
    "FF9900 FF6600 666699 969696 003366 339966 003300 333300 993300 993366 333399 333333"
).split()
# How much of a pattern is its colour; the rest is the ground.
SHARES = {
    "darkGray": 0.75, "mediumGray": 0.5, "lightGray": 0.25, "gray125": 0.125, "gray0625": 0.0625,
    "darkHorizontal": 0.5, "darkVertical": 0.5, "darkDown": 0.5, "darkUp": 0.5, "darkGrid": 0.5,
    "darkTrellis": 0.75, "lightHorizontal": 0.25, "lightVertical": 0.25, "lightDown": 0.25,
    "lightUp": 0.25, "lightGrid": 0.44, "lightTrellis": 0.38,
}  # fmt: skip
SIDES = {
    "left": "l", "start": "l", "right": "r", "end": "r", "top": "t", "bottom": "b",
    "vertical": "v", "horizontal": "h", "diagonal": "d",
}  # fmt: skip


def q(tag: str) -> str:
    return f"{{{S}}}{tag}"


def on(node: ET.Element | None) -> bool | None:
    """A switch: bold, italic. None when it isn't there."""
    return None if node is None else node.get("val") not in ("0", "false", "none")


def number(value: str | None, default: float = 0) -> float:
    try:
        return float(value) if value else default
    except ValueError:
        return default


def named(node: ET.Element | None) -> str:
    """A colour by its name: "theme:4:0.6", "rgb:1F4E79", "index:22". Nothing for an automatic
    one."""
    if node is None or node.get("auto") in ("1", "true"):
        return ""
    tint = number(node.get("tint"))
    shade = f":{tint:.4g}" if tint else ""
    if node.get("rgb"):
        return f"rgb:{(node.get('rgb') or '')[-6:].upper()}{shade}"
    if node.get("theme"):
        return f"theme:{node.get('theme')}{shade}"
    if node.get("indexed"):
        return f"index:{node.get('indexed')}{shade}"
    return ""


class Palette:
    """A workbook's colours: its theme's, the old list of 64, and shades of them."""

    def __init__(self, theme: Theme, indexed: list[str] | None = None) -> None:
        self.theme = theme
        self.indexed = indexed or INDEXED
        self.known: dict[str, str] = {}

    def colour(self, name: str) -> str:
        if not name:
            return ""
        if name not in self.known:
            kind, value, *shade = name.split(":")
            rgb = value
            if kind == "theme":
                spot = int(value) if value.isdigit() else 99
                rgb = self.theme.named(THEME[spot]) if spot < len(THEME) else ""
            elif kind == "index":
                spot = int(value) if value.isdigit() else 99
                rgb = self.indexed[spot] if spot < len(self.indexed) else ""
            self.known[name] = tinted(rgb, float(shade[0]) if shade else 0) if rgb else ""
        return self.known[name]

    def shade(self, said: str) -> str:
        """What a number format says of a colour: "#FF0000", or one of the list."""
        return self.colour(said) if said.startswith("index:") else said


def tinted(rgb: str, tint: float) -> str:
    """Lighter or darker, as Excel works it out: by the lightness alone, and in the whole numbers
    from 0 to 240 that Windows has for hue, lightness and fullness, so that the shades come out
    as the ones in Excel's menu."""
    try:
        red, green, blue = (int(rgb[n : n + 2], 16) for n in (0, 2, 4))
    except ValueError:
        return ""
    if not tint:
        return f"#{red:02X}{green:02X}{blue:02X}"
    high, low = max(red, green, blue), min(red, green, blue)
    light, apart = ((high + low) * 240 + 255) // 510, high - low
    hue = full = 0
    if apart:
        whole = high + low if light <= 120 else 510 - high - low
        full = (apart * 240 + whole // 2) // whole
        r, g, b = (((high - one) * 40 + apart // 2) // apart for one in (red, green, blue))
        hue = b - g if red == high else 80 + r - b if green == high else 160 + g - r
    light = int(light * (1 + tint) if tint < 0 else light * (1 - tint) + 240 * tint + 1e-6)
    light = min(240, max(0, light))
    if light <= 120:
        top = (light * (240 + full) + 120) // 240
    else:
        top = light + full - (light * full + 120) // 240
    base = 2 * light - top

    def part(at: int) -> int:
        at %= 240
        if at < 40:
            level = base + ((top - base) * at + 20) // 40
        elif at < 120:
            level = top
        elif at < 160:
            level = base + ((top - base) * (160 - at) + 20) // 40
        else:
            level = base
        return min(255, max(0, (level * 255 + 120) // 240))

    return f"#{part(hue + 80):02X}{part(hue):02X}{part(hue - 80):02X}"


def mixed(over: str, under: str, share: float) -> str:
    pairs = ((int(over[n : n + 2], 16), int(under[n : n + 2], 16)) for n in (1, 3, 5))
    return "#" + "".join(f"{round(a * share + b * (1 - share)):02X}" for a, b in pairs)


# How wide the digits of a font are, for its size.
DIGITS = {
    "calibri": 0.507, "arial": 0.556, "aptos narrow": 0.5, "aptos": 0.561, "cambria": 0.554,
    "times new roman": 0.5, "verdana": 0.636, "tahoma": 0.546, "segoe ui": 0.539,
    "trebuchet ms": 0.524, "georgia": 0.614, "courier new": 0.6, "consolas": 0.55,
    "century gothic": 0.554, "garamond": 0.469, "helvetica": 0.556, "book antiqua": 0.5,
}  # fmt: skip


def digit_width(plain: Look) -> int:
    """How many pixels a digit of the workbook's plain font takes: columns are counted in them."""
    share = DIGITS.get(str(plain.get("font", "")).lower(), 0.53)
    return max(1, int(plain.get("size", 11) * 4 / 3 * share + 0.2))


# What styles.xml says, piece by piece. Colours stay names here.


def font_of(node: ET.Element) -> Look:
    found: Look = {}
    for tag, key in (("b", "b"), ("i", "i"), ("strike", "s")):
        switch = on(node.find(q(tag)))
        if switch is not None:
            found[key] = switch
    line = node.find(q("u"))
    if line is not None:
        kind = line.get("val") or "single"
        found["u"] = kind != "none"
        if kind.startswith("double"):
            found["double"] = True
    name, size = node.find(q("name")), node.find(q("sz"))
    if name is None:
        name = node.find(q("rFont"))
    if name is not None and name.get("val"):
        found["font"] = name.get("val")
    if size is not None:
        found["size"] = number(size.get("val"), 11)
    colour = node.find(q("color"))
    if colour is not None:
        found["color"] = named(colour)
    script = node.find(q("vertAlign"))
    if script is not None and script.get("val") in ("superscript", "subscript"):
        found["script"] = (script.get("val") or "")[:3]
    return found


def fill_of(node: ET.Element | None, partial: bool = False) -> Look:
    """A fill: a colour, a pattern of two, or a gradient. In a partial look a plain fill's colour
    is its pattern's ground, and it needs no pattern's name."""
    pattern = node.find(q("patternFill")) if node is not None else None
    if pattern is not None:
        kind = pattern.get("patternType") or ("solid" if partial else "none")
        front, ground = (named(pattern.find(q(one))) for one in ("fgColor", "bgColor"))
        if kind == "none":
            return {"fill": ""} if partial else {}
        if kind == "solid":
            colour = (ground or front) if partial else front
            return {"fill": colour} if colour else {}
        return {"pattern": [kind, front, ground]}
    gradient = node.find(q("gradientFill")) if node is not None else None
    if gradient is None:
        return {}
    stops = [
        (number(stop.get("position")), named(stop.find(q("color"))))
        for stop in gradient.findall(q("stop"))
    ]
    angle = None if gradient.get("type") == "path" else number(gradient.get("degree"))
    return {"gradient": [angle, stops]} if stops else {}


def borders_of(node: ET.Element | None) -> Look:
    """The lines around a cell: side -> kind and colour."""
    found: Look = {}
    for side in node if node is not None else ():
        key = SIDES.get(side.tag.rsplit("}")[-1])
        kind = side.get("style") or "none"
        if key and kind != "none":
            found[key] = [kind, named(side.find(q("color")))]
    if "d" in found and node is not None:
        line = found.pop("d")
        for flag, key in (("diagonalDown", "dd"), ("diagonalUp", "du")):
            if node.get(flag) in ("1", "true"):
                found[key] = line
    return {"border": found} if found else {}


def alignment_of(node: ET.Element | None) -> Look:
    if node is None:
        return {}
    found: Look = {}
    across, down = node.get("horizontal"), node.get("vertical")
    if across and across != "general":
        plain = {"centerContinuous": "across", "distributed": "center", "fill": "left"}
        found["align"] = plain.get(across, across)
    if down in ("top", "center", "justify", "distributed"):
        found["valign"] = "center" if down in ("center", "distributed") else "top"
    if node.get("wrapText") in ("1", "true") or across == "justify":
        found["wrap"] = True
    if node.get("shrinkToFit") in ("1", "true"):
        found["shrink"] = True
    if number(node.get("indent")):
        found["indent"] = int(number(node.get("indent")))
    turn = int(number(node.get("textRotation")))
    if turn:  # Degrees upwards; over 90 they go down, and 255 is one letter under another.
        found["turn"] = turn if turn <= 90 or turn == 255 else 90 - turn
    return found


def partial(node: ET.Element) -> Look:
    """A `dxf`: what a table's style or a rule changes."""
    font, code = node.find(q("font")), node.find(q("numFmt"))
    look = {
        **(font_of(font) if font is not None else {}),
        **fill_of(node.find(q("fill")), True),
        **borders_of(node.find(q("border"))),
    }
    if code is not None and code.get("formatCode"):
        look["code"] = code.get("formatCode")
    return look


@cache
def built_in() -> dict[str, dict[str, Look]]:
    """Excel's own table styles: name -> part of the table -> partial look."""
    path = Path(__file__).with_name("table_styles.json")
    found: dict[str, dict[str, Look]] = json.loads(path.read_text(encoding="utf-8"))
    return found


class Looks:
    """styles.xml, read for showing: each cell style's look and number format, the partial looks
    of tables and rules, and new looks made by laying one over another."""

    def __init__(self, root: ET.Element | None, theme: Theme) -> None:
        self.custom: dict[int, str] = {}  # The workbook's own number formats.
        self.formats: list[str] = []
        self.styles: list[Look] = []
        self.plain: Look = {"font": "Calibri", "size": 11}
        self.ink = "#000000"  # The colour of its letters.
        self.partials: list[Look] = []
        self.tables: dict[str, dict[str, Look]] = {}
        self.palette = Palette(theme)
        self.own: list[Look] = []  # What each style says itself, colours by name.
        self.layers: dict[tuple[int, ...], int] = {(): 0}  # Partial looks laid over cells, and
        self.laid: list[tuple[Look, ...]] = [()]  # their numbers: 0 is none.
        self.made: dict[tuple[int, int, int], int] = {}
        if root is not None:
            self.read(root)
        if not self.styles:  # Every cell has one, also where the file has none.
            self.styles, self.formats, self.own = [{}], ["General"], [{}]

    def read(self, root: ET.Element) -> None:
        listed = [c.get("rgb") or "" for c in root.iterfind(f"{q('colors')}/*/{q('rgbColor')}")]
        self.palette.indexed = [one[-6:] for one in listed] + INDEXED[len(listed) :]
        self.custom = {
            int(node.get("numFmtId") or 0): node.get("formatCode") or "General"
            for node in root.findall(f"{q('numFmts')}/{q('numFmt')}")
        }
        fonts = [font_of(node) for node in root.findall(f"{q('fonts')}/{q('font')}")]
        fills = [fill_of(node) for node in root.findall(f"{q('fills')}/{q('fill')}")]
        lines = [borders_of(node) for node in root.findall(f"{q('borders')}/{q('border')}")]
        if fonts:
            self.plain = {"font": "Calibri", "size": 11, **fonts[0]}
            self.ink = self.palette.colour(self.plain.get("color", "")) or "#000000"

        def at(listed: list[Look], spot: str | None) -> Look:
            index = int(number(spot))
            return listed[index] if 0 <= index < len(listed) else {}

        for xf in root.findall(f"{q('cellXfs')}/{q('xf')}"):
            code = self.code(int(number(xf.get("numFmtId"))))
            font = at(fonts, xf.get("fontId"))
            own = {
                **{k: v for k, v in font.items() if self.plain.get(k) != v},
                # What the plain font has and this one doesn't.
                **{k: False for k in ("b", "i", "u", "s") if self.plain.get(k) and not font.get(k)},
                **at(fills, xf.get("fillId")),
                **at(lines, xf.get("borderId")),
                **alignment_of(xf.find(q("alignment"))),
            }
            if code != "General":
                own["fixed"] = True
            if is_date_format(code):
                own["date"] = True
            elif is_percent(code):
                own["percent"] = True
            self.formats.append(code)
            self.own.append(own)
            self.styles.append(self.drawn(own))
        self.partials = [partial(node) for node in root.findall(f"{q('dxfs')}/{q('dxf')}")]
        for style in root.findall(f"{q('tableStyles')}/{q('tableStyle')}"):
            parts: dict[str, Look] = {}
            for node in style:
                index = int(number(node.get("dxfId"), -1))
                if 0 <= index < len(self.partials):
                    size = int(number(node.get("size"), 1))
                    parts[node.get("type") or ""] = {**self.partials[index], "band": size}
            self.tables[style.get("name") or ""] = parts

    def code(self, number: int) -> str:
        return self.custom.get(number) or BUILTIN.get(number, "General")

    def drawn(self, look: Look) -> Look:
        """A look as the page draws it: colours worked out, and nothing it does without."""
        colour = self.palette.colour
        out = {k: v for k, v in look.items() if k not in HELD and v not in (None, "", False)}
        for key in ("b", "i", "u", "s"):
            if look.get(key) is False and self.plain.get(key):
                out[key] = False
        letters = colour(look["color"]) or "#000000" if "color" in look else ""
        if letters and letters != self.ink:
            out["color"] = letters
        if look.get("fill"):
            out["fill"] = colour(look["fill"])
        elif "pattern" in look:
            kind, front, ground = look["pattern"]
            over, under = colour(front) or "#000000", colour(ground) or "#FFFFFF"
            out["fill"] = mixed(over, under, SHARES.get(kind, 0.5))
        elif "gradient" in look:
            angle, stops = look["gradient"]
            listed = ", ".join(f"{colour(c) or '#FFFFFF'} {p * 100:g}%" for p, c in stops)
            turned = "circle" if angle is None else f"{angle + 90:g}deg"
            out["fill"] = f"{'radial' if angle is None else 'linear'}-gradient({turned}, {listed})"
        if look.get("border"):
            out["border"] = {
                side: [kind, colour(name) or "#000000"]
                for side, (kind, name) in look["border"].items()
                if side not in "vh"
            }
        return out

    def table(self, name: str) -> dict[str, Look]:
        """The parts of a table's style: the workbook's own, or one of Excel's."""
        return self.tables.get(name) or built_in().get(name, {})

    def layer(self, looks: tuple[Look, ...]) -> int:
        """A number for some partial looks, the strongest last."""
        key = tuple(map(id, looks))  # They're kept, so their ids stay theirs.
        if key not in self.layers:
            self.layers[key] = len(self.laid)
            self.laid.append(looks)
        return self.layers[key]

    def over(self, base: int, under: int, over: int) -> int:
        """The style of a cell in a table or under a rule: `under` is what lies beneath its own
        look, `over` what lies on top, both by their layers' numbers. Its number among the
        styles."""
        if not under and not over:
            return base
        key = base, under, over
        if key not in self.made:
            own = self.own[base] if base < len(self.own) else {}
            look: Look = {}
            for layer in (*self.laid[under], own, *self.laid[over]):
                lines = {**look.get("border", {}), **layer.get("border", {})}
                if "fill" in layer or "pattern" in layer or "gradient" in layer:
                    look = {k: v for k, v in look.items() if k not in PAINT}
                look = {**look, **{k: v for k, v in layer.items() if k not in ("band", "code")}}
                if lines:
                    look["border"] = lines
            self.made[key] = len(self.styles)
            self.styles.append(self.drawn(look))
        return self.made[key]


PAINT = ("fill", "pattern", "gradient")
HELD = {*PAINT, "color", "border", "band", "code"}

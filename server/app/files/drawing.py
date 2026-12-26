"""How a slide says something looks, as a page says it: a theme's colours with their tints,
fills and gradients as CSS, and the outlines of PowerPoint's shapes as SVG paths.

DrawingML is what PowerPoint writes (`a:`). Colours are given by name ("accent 1, 40 % lighter"),
the slide's master says which of the theme's colours a name means, and a shape may take its fill,
line and text colour from the theme's ready-made styles.
"""

from __future__ import annotations

import colorsys
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
EMU = 12_700  # per point
# What a master calls its colours when it doesn't say.
MAPPING = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
OFFICE = {
    "dk1": "000000",
    "lt1": "FFFFFF",
    "dk2": "44546A",
    "lt2": "E7E6E6",
    "accent1": "4472C4",
    "accent2": "ED7D31",
    "accent3": "A5A5A5",
    "accent4": "FFC000",
    "accent5": "5B9BD5",
    "accent6": "70AD47",
    "hlink": "0563C1",
    "folHlink": "954F72",
}

RGB = tuple[float, float, float]


def a(tag: str) -> str:
    return f"{{{A}}}{tag}"


def local(node: ET.Element) -> str:
    return node.tag.rsplit("}", 1)[-1]


def number(value: str | None, default: float = 0) -> float:
    """A number as drawings have it. A share is in thousandths of a percent, or, in files of the
    strict kind, says so: "15%"."""
    try:
        if value and value[-1] == "%":
            return float(value[:-1]) * 1000
        return float(value) if value not in (None, "") else default
    except ValueError:
        return default


def points(value: str | None, default: float = 0) -> float:
    return round(number(value, default * EMU) / EMU, 2)


@dataclass
class Theme:
    """A theme as the slides of one master see it."""

    colours: dict[str, str] = field(default_factory=dict)
    mapping: dict[str, str] = field(default_factory=lambda: dict(MAPPING))
    major: str = ""  # The font of titles, and that of everything else.
    minor: str = ""
    fills: list[ET.Element] = field(default_factory=list)
    lines: list[ET.Element] = field(default_factory=list)
    effects: list[ET.Element] = field(default_factory=list)
    backgrounds: list[ET.Element] = field(default_factory=list)
    defaults: ET.Element | None = None  # How the deck has its new shapes and lines.

    def named(self, name: str) -> str:
        key = self.mapping.get(name, name)
        return self.colours.get(key) or OFFICE.get(key, "")

    def tone(self, name: str) -> str:
        """One of its colours as a page writes it."""
        rgb = hexed(self.named(name))
        return css(rgb) if rgb else ""

    def mapped(self, mapping: dict[str, str]) -> Theme:
        """The same theme where a slide or its layout swaps the colours."""
        return Theme(
            self.colours,
            {**self.mapping, **mapping},
            self.major,
            self.minor,
            self.fills,
            self.lines,
            self.effects,
            self.backgrounds,
            self.defaults,
        )

    def font(self, name: str | None) -> str:
        if not name:
            return ""
        if name.startswith("+"):
            return self.major if name.startswith("+mj") else self.minor
        return name


def theme_of(root: ET.Element | None, mapping: dict[str, str]) -> Theme:
    theme = Theme(mapping={**MAPPING, **mapping})
    if root is None:
        return theme
    scheme = root.find(f".//{a('clrScheme')}")
    for child in scheme if scheme is not None else ():
        rgb, system = child.find(a("srgbClr")), child.find(a("sysClr"))
        value = rgb.get("val") if rgb is not None else None
        if value is None and system is not None:
            value = system.get("lastClr")
        if value:
            theme.colours[local(child)] = value.upper()
    for kind in ("major", "minor"):
        latin = root.find(f".//{a('fontScheme')}/{a(kind + 'Font')}/{a('latin')}")
        setattr(theme, kind, (latin.get("typeface") if latin is not None else "") or "")
    for kind, name in (
        ("fills", "fill"),
        ("lines", "ln"),
        ("effects", "effect"),
        ("backgrounds", "bgFill"),
    ):
        found = root.find(f".//{a('fmtScheme')}/{a(name + 'StyleLst')}")
        setattr(theme, kind, list(found) if found is not None else [])
    theme.defaults = root.find(a("objectDefaults"))
    return theme


# Colours


def linear(value: float) -> float:
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def shown(value: float) -> float:
    return value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def changed(rgb: RGB, node: ET.Element) -> tuple[RGB, float]:
    """A colour with what's said about it: lighter, darker, see-through. In that order."""
    alpha = 1.0
    for change in node:
        name, by = local(change), number(change.get("val")) / 100_000
        if name == "alpha":
            alpha = by
        elif name in ("tint", "shade"):  # Mixed with white or black, as light mixes.
            mixed = [linear(c) for c in rgb]
            mixed = [1 - (1 - c) * by if name == "tint" else c * by for c in mixed]
            rgb = (shown(mixed[0]), shown(mixed[1]), shown(mixed[2]))
        elif name[:3] in ("lum", "sat", "hue") and name[3:] in ("Mod", "Off", ""):
            hue, light, full = colorsys.rgb_to_hls(*rgb)
            parts = {"lum": light, "sat": full, "hue": hue}
            was = parts[name[:3]]
            if name[:3] == "hue" and name[3:] != "Mod":
                by = number(change.get("val")) / 21_600_000
            to = was * by if name.endswith("Mod") else was + by if name.endswith("Off") else by
            parts[name[:3]] = to % 1 if name[:3] == "hue" else min(1.0, max(0.0, to))
            rgb = colorsys.hls_to_rgb(parts["hue"], parts["lum"], parts["sat"])
        elif name == "gray":
            level = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
            rgb = (level, level, level)
        elif name == "inv":
            rgb = (1 - rgb[0], 1 - rgb[1], 1 - rgb[2])
    return rgb, alpha


def varied(tone: str) -> list[tuple[int, int]]:
    """The five variants PowerPoint offers of a colour, by how light that is: how much of its light
    each has, and how much more, in percent."""
    rgb = hexed(tone[1:])
    light = colorsys.rgb_to_hls(*rgb)[1] if rgb else 0.5
    if light > 0.995:
        return [(95, 0), (85, 0), (75, 0), (65, 0), (50, 0)]
    if light > 0.8:
        return [(90, 0), (75, 0), (50, 0), (25, 0), (10, 0)]
    if light < 0.005:
        return [(50, 50), (65, 35), (75, 25), (85, 15), (95, 5)]
    if light < 0.2:
        return [(10, 90), (25, 75), (50, 50), (75, 25), (90, 10)]
    return [(20, 80), (40, 60), (60, 40), (75, 0), (50, 0)]


def variant(tone: str, share: int, more: int) -> str:
    """One of them, worked out as it is once a file says so."""
    if (rgb := hexed(tone[1:])) is None:
        return ""
    said = ET.Element(a("schemeClr"))
    for name, value in (("lumMod", share), ("lumOff", more)):
        if value:
            ET.SubElement(said, a(name), {"val": f"{value}000"})
    return css(*changed(rgb, said))


def css(rgb: RGB, alpha: float = 1) -> str:
    red, green, blue = (round(255 * min(1.0, max(0.0, c))) for c in rgb)
    if alpha >= 0.995:
        return f"#{red:02X}{green:02X}{blue:02X}"
    return f"rgba({red}, {green}, {blue}, {round(max(0.0, alpha), 3)})"


def hexed(value: str) -> RGB | None:
    try:
        return tuple(int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return None


def preset(name: str) -> RGB | None:
    """ "ltBlue" is a page's "lightblue"."""
    from PIL import ImageColor

    for short, long in (("dk", "dark"), ("lt", "light"), ("med", "medium")):
        if name.startswith(short) and name[len(short) : len(short) + 1].isupper():
            name = long + name[len(short) :]
    try:
        red, green, blue = ImageColor.getrgb(name.lower())[:3]
    except ValueError:
        return None
    return red / 255, green / 255, blue / 255


def colour(node: ET.Element | None, theme: Theme, own: str = "") -> str:
    """The colour said inside an element. `own` stands for the one a style leaves open."""
    for child in node if node is not None else ():
        name, value = local(child), child.get("val") or ""
        rgb: RGB | None = None
        if name == "srgbClr":
            rgb = hexed(value)
        elif name == "schemeClr":
            if value == "phClr":
                if own.startswith("rgba"):
                    return own
                rgb = hexed(own[1:]) if own else None
            else:
                rgb = hexed(theme.named(value))
        elif name == "sysClr":
            rgb = hexed(child.get("lastClr") or ("FFFFFF" if value == "window" else "000000"))
        elif name == "prstClr":
            rgb = preset(value)
        elif name == "scrgbClr":
            red, green, blue = (shown(number(child.get(c)) / 100_000) for c in "rgb")
            rgb = red, green, blue
        elif name == "hslClr":
            rgb = colorsys.hls_to_rgb(
                number(child.get("hue")) / 21_600_000,
                number(child.get("lum")) / 100_000,
                number(child.get("sat")) / 100_000,
            )
        else:
            continue
        return css(*changed(rgb, child)) if rgb else ""
    return ""


# Fills and lines

FILLS = {"noFill", "solidFill", "gradFill", "pattFill", "blipFill", "grpFill"}


def fill(
    node: ET.Element | None,
    theme: Theme,
    own: str = "",
    picture: Callable[[str], str] | None = None,
) -> dict[str, Any] | None:
    """What an element is filled with: `{"css": …}` for a colour or a gradient (with its `stops`
    and `angle`), `{"image": …}`, `{}` for nothing, and None when it doesn't say."""
    for child in node if node is not None else ():
        name = local(child)
        if name not in FILLS or name == "grpFill":
            continue
        return filled(child, theme, own, picture)
    return None


def filled(
    node: ET.Element, theme: Theme, own: str = "", picture: Callable[[str], str] | None = None
) -> dict[str, Any]:
    name = local(node)
    if name == "solidFill":
        value = colour(node, theme, own)
        return {"css": value} if value else {}
    if name == "gradFill":
        return gradient(node, theme, own)
    if name == "pattFill":
        # Fine lines or dots of two colours: from here, what they mix to.
        front, back = (colour(node.find(a(side)), theme, own) for side in ("fgClr", "bgClr"))
        return {"css": f"color-mix(in srgb, {front} 40%, {back})"} if front and back else {}
    if name == "blipFill" and picture:
        blip = node.find(a("blip"))
        image = picture((blip.get(f"{{{R}}}embed") if blip is not None else "") or "")
        if not image:
            return {}
        faint = blip.find(a("alphaModFix")) if blip is not None else None
        seen = number(faint.get("amt"), 100_000) / 100_000 if faint is not None else 1
        return {"image": image, "node": node, **({"opacity": round(seen, 3)} if seen < 1 else {})}
    return {}


def placed(
    node: ET.Element, w: float, h: float, size: Callable[[], tuple[float, float]]
) -> dict[str, Any]:
    """Where a picture that fills something lies, unless it's just stretched over it: x, y, width
    and height in points, and whether it's laid out like tiles. `size` is the picture's own."""
    tile = node.find(a("tile"))
    if tile is not None:
        wide, tall = size()
        if not wide or not tall:
            return {}
        sx, sy = (number(tile.get(key), 100_000) / 100_000 for key in ("sx", "sy"))
        at = [points(tile.get("tx")), points(tile.get("ty")), wide * sx, tall * sy]
        return {"put": [round(one, 2) for one in at], "tiles": True}

    def sides(one: ET.Element | None) -> list[float]:
        return [number(one.get(side)) / 100_000 if one is not None else 0.0 for side in "ltrb"]

    cut, far = sides(node.find(a("srcRect"))), sides(node.find(f"{a('stretch')}/{a('fillRect')}"))
    if not any(cut) and not any(far):
        return {}
    wide = w * (1 - far[0] - far[2]) / max(1 - cut[0] - cut[2], 0.01)
    tall = h * (1 - far[1] - far[3]) / max(1 - cut[1] - cut[3], 0.01)
    at = [w * far[0] - cut[0] * wide, h * far[1] - cut[1] * tall, wide, tall]
    return {"put": [round(one, 2) for one in at]}


def gradient(node: ET.Element, theme: Theme, own: str = "") -> dict[str, Any]:
    stops = sorted(
        (
            (number(stop.get("pos")) / 1000, colour(stop, theme, own))
            for stop in node.findall(f"{a('gsLst')}/{a('gs')}")
        ),
        key=lambda one: one[0],
    )
    stops = [one for one in stops if one[1]]
    if len(stops) < 2:
        return {"css": stops[0][1]} if stops else {}
    listed = ", ".join(f"{tone} {at:g}%" for at, tone in stops)
    path, straight = node.find(a("path")), node.find(a("lin"))
    if path is not None:  # From the middle, or from a corner.
        centre = path.find(a("fillToRect"))
        left, top = (
            number(centre.get(side) if centre is not None else None, 50_000) / 1000
            for side in ("l", "t")
        )
        said = f"radial-gradient(farthest-corner at {left:g}% {top:g}%, {listed})"
        return {"css": said, "stops": stops, "round": [left, top]}
    turn = number(straight.get("ang") if straight is not None else None) / 60_000
    said = f"linear-gradient({(turn + 90) % 360:g}deg, {listed})"
    return {"css": said, "stops": stops, "angle": turn}


# In widths of the line: how long it's drawn, how long it isn't.
DASHES = {
    "dot": (1, 3),
    "sysDot": (1, 1),
    "dash": (4, 3),
    "sysDash": (3, 1),
    "lgDash": (8, 3),
    "dashDot": (4, 3, 1, 3),
    "sysDashDot": (3, 1, 1, 1),
    "sysDashDotDot": (3, 1, 1, 1, 1, 1),
    "lgDashDot": (8, 3, 1, 3),
    "lgDashDotDot": (8, 3, 1, 3, 1, 3),
}


def line(node: ET.Element | None, theme: Theme, own: str = "") -> dict[str, Any] | None:
    """A line's colour and width in points, its dashes and its ends. `{}`: there's none."""
    if node is None:
        return None
    look = fill(node, theme, own)
    if look == {}:
        return {}
    found: dict[str, Any] = {}
    if look and look.get("css"):
        # A gradient along a line: its first colour.
        found["color"] = look["stops"][0][1] if "stops" in look else look["css"]
    if node.get("w"):
        found["width"] = max(points(node.get("w")), 0.25)
    dash = node.find(a("prstDash"))
    if dash is not None and dash.get("val") in DASHES:
        found["dash"] = DASHES[dash.get("val") or ""]
    for end in ("headEnd", "tailEnd"):
        mark = node.find(a(end))
        if mark is not None and mark.get("type") not in (None, "none"):
            size = {"sm": 2, "med": 3, "lg": 5}
            found[end[:4]] = {
                "type": mark.get("type"),
                "w": size.get(mark.get("w") or "med", 3),
                "l": size.get(mark.get("len") or "med", 3),
            }
    return found


# Outlines. A shape's outline is written as steps, "M l t L r vc A wd2 hd2 cd4 cd2 Z", in names
# and numbers that are worked out for its size.


def written(node: ET.Element) -> dict[str, Any]:
    """A path as PowerPoint writes it, in short: its steps, and what it says of itself."""
    parts: list[str] = []
    for step in node:
        name = local(step)
        if name in STEPS:
            dots = [f"{dot.get('x') or 0} {dot.get('y') or 0}" for dot in step.iter(a("pt"))]
            parts.append(" ".join([STEPS[name], *dots]))
        elif name == "arcTo":
            parts.append(
                "A " + " ".join(step.get(k) or "0" for k in ("wR", "hR", "stAng", "swAng"))
            )
    found: dict[str, Any] = {"steps": " ".join(parts)}
    for key in ("w", "h"):
        if number(node.get(key)):
            found[key] = number(node.get(key))
    if node.get("fill") not in (None, "norm"):
        found["fill"] = node.get("fill")
    if node.get("stroke") in ("0", "false"):
        found["stroke"] = False
    return found


STEPS = {"moveTo": "M", "lnTo": "L", "cubicBezTo": "C", "quadBezTo": "Q", "close": "Z"}
TAKES = {"M": 2, "L": 2, "C": 6, "Q": 4, "A": 4, "Z": 0}


class Guides:
    """A shape's sizes and what's worked out from them: "+- r 0 x1", "*/ ss a 100000"."""

    def __init__(self, w: float, h: float) -> None:
        self.names: dict[str, float] = {
            "w": w,
            "h": h,
            "l": 0,
            "t": 0,
            "r": w,
            "b": h,
            "hc": w / 2,
            "vc": h / 2,
            "ss": min(w, h),
            "ls": max(w, h),
            "cd2": 10_800_000,
            "cd4": 5_400_000,
            "cd8": 2_700_000,
            "3cd4": 16_200_000,
            "3cd8": 8_100_000,
            "5cd8": 13_500_000,
            "7cd8": 18_900_000,
        }
        for part in (2, 3, 4, 5, 6, 8, 10, 12, 16, 32):
            self.names |= {f"wd{part}": w / part, f"hd{part}": h / part}
            self.names[f"ssd{part}"] = min(w, h) / part

    def value(self, text: str | None) -> float:
        if text in self.names:
            return self.names[text or ""]
        return number(text)

    def add(self, name: str, formula: str) -> None:
        kind, *rest = formula.split()
        x, y, z = ([self.value(one) for one in rest] + [0.0, 0.0, 0.0])[:3]
        turn = math.pi / 10_800_000
        made: dict[str, Callable[[], float]] = {
            "val": lambda: x,
            "*/": lambda: x * y / z if z else 0,
            "+-": lambda: x + y - z,
            "+/": lambda: (x + y) / z if z else 0,
            "?:": lambda: y if x > 0 else z,
            "abs": lambda: abs(x),
            "sqrt": lambda: math.sqrt(max(x, 0)),
            "min": lambda: min(x, y),
            "max": lambda: max(x, y),
            "pin": lambda: min(max(y, x), z),
            "mod": lambda: math.sqrt(x * x + y * y + z * z),
            "sin": lambda: x * math.sin(y * turn),
            "cos": lambda: x * math.cos(y * turn),
            "tan": lambda: x * math.tan(y * turn),
            "at2": lambda: math.atan2(y, x) / turn,
            "cat2": lambda: x * math.cos(math.atan2(z, y)),
            "sat2": lambda: x * math.sin(math.atan2(z, y)),
        }
        self.names[name] = made[kind]() if kind in made else 0

    def all(self, listed: str, given: dict[str, float] | None = None) -> None:
        """ "adj val 50000;y1 */ h adj 200000", with other values where a shape gives them."""
        for one in listed.split(";") if listed else ():
            name, _, formula = one.partition(" ")
            if given and name in given:
                self.names[name] = given[name]
            else:
                self.add(name, formula)

    def trace(self, steps: str, sx: float = 1, sy: float = 1) -> str:
        """Steps as an SVG path."""
        parts: list[str] = []
        now = start = (0.0, 0.0)
        listed = steps.split()
        at = 0
        while at < len(listed):
            step = listed[at]
            size = TAKES.get(step, 0)
            sizes = [self.value(one) for one in listed[at + 1 : at + 1 + size]]
            at += 1 + size
            if step == "Z":
                parts.append("Z")
                now = start
            elif step == "A":
                begin, sweep = sizes[2] / 60_000, sizes[3] / 60_000
                more, now = arc(now, sizes[0] * sx, sizes[1] * sy, begin, sweep)
                parts += more
            elif sizes:
                dots = [v * (sy if n % 2 else sx) for n, v in enumerate(sizes)]
                parts.append(step + " ".join(map(short, dots)))
                now = (dots[-2], dots[-1])
                start = now if step == "M" else start
        return " ".join(parts)


def short(value: float) -> str:
    return f"{round(value, 2):g}"


def arc(
    now: tuple[float, float], rx: float, ry: float, begin: float, sweep: float
) -> tuple[list[str], tuple[float, float]]:
    """On from a point that's on an oval, at `begin` degrees, by so many degrees. Angles are the
    ones an eye sees: on a flat oval 45 degrees isn't where a circle has it."""

    def seen(angle: float) -> float:
        turns = math.floor((angle + 180) / 360) * 360
        far = math.radians(angle - turns)
        return math.degrees(math.atan2(rx * math.sin(far), ry * math.cos(far))) + turns

    first, last = seen(begin), seen(begin + sweep)
    if abs(sweep) >= 360:
        last = first + math.copysign(360, sweep)
    cx = now[0] - rx * math.cos(math.radians(first))
    cy = now[1] - ry * math.sin(math.radians(first))
    pieces = max(1, math.ceil(abs(last - first) / 179.5))
    parts = []
    for piece in range(1, pieces + 1):
        angle = math.radians(first + (last - first) * piece / pieces)
        now = cx + rx * math.cos(angle), cy + ry * math.sin(angle)
        sizes = " ".join(map(short, (rx, ry, 0, 0, 1 if sweep > 0 else 0, *now)))
        parts.append(f"A{sizes}")
    return parts, now


@lru_cache(maxsize=1)
def shapes() -> dict[str, Any]:
    """PowerPoint's own shapes (scripts/make_outlines.py)."""
    listed = json.loads((Path(__file__).parent / "outlines.json").read_text("utf-8"))
    return dict(listed["shapes"])


def shaped(
    props: ET.Element | None, w: float, h: float, drawn: bool = True
) -> tuple[str, list[dict[str, Any]], str, Guides]:
    """The shape somebody chose or drew: its name ("" for a drawn one), its paths, where its words
    stand, and its sizes worked out."""
    custom = props.find(a("custGeom")) if props is not None else None
    if custom is not None:
        guides = Guides(w, h)
        for listing in ("avLst", "gdLst"):
            for one in custom.iterfind(f"{a(listing)}/{a('gd')}"):
                guides.add(one.get("name") or "", one.get("fmla") or "val 0")
        words = custom.find(a("rect"))
        sides = " ".join(words.get(side) or side for side in "ltrb") if words is not None else ""
        paths = custom.iterfind(f"{a('pathLst')}/{a('path')}") if drawn else ()
        return "", [written(one) for one in paths], sides, guides
    known = props.find(a("prstGeom")) if props is not None else None
    name = (known.get("prst") if known is not None else "") or "rect"
    shape = shapes().get(name) or shapes()["rect"]
    guides = Guides(w, h)
    given = {
        one.get("name") or "": number((one.get("fmla") or "val 0").split()[-1])
        for one in (known.iterfind(f"{a('avLst')}/{a('gd')}") if known is not None else ())
    }
    guides.all(shape["handles"], given)
    guides.all(shape["sums"])
    return name if name in shapes() else "rect", shape["paths"], shape.get("words", ""), guides


# How much lighter or darker a side of a shape is, a can's lid or a cube's.
SHADES = {"lighten": 0.4, "lightenLess": 0.2, "darken": -0.4, "darkenLess": -0.2}


WHOLE = "l t r b"


def outline(props: ET.Element | None, w: float, h: float) -> dict[str, Any]:
    """The outline of a shape of so many points. `{}` is a rectangle, `radius` one with round
    corners, `paths` anything else."""
    if props is None:
        return {}
    name, paths, _, guides = shaped(props, w, h)
    if name == "rect":
        return {}
    if name == "roundRect":
        return {"radius": round(guides.names["x1"], 2)}
    found = []
    for one in paths:
        sx, sy = (w / one["w"] if "w" in one else 1), (h / one["h"] if "h" in one else 1)
        drawn = guides.trace(one["steps"], sx, sy)
        if not drawn:
            continue
        path = {"d": drawn, "fill": one.get("fill") != "none", "stroke": one.get("stroke", True)}
        if one.get("fill") in SHADES:
            path["shade"] = SHADES[one["fill"]]
        found.append(path)
    return {"paths": found} if found else {}


def inside(props: ET.Element | None, w: float, h: float) -> tuple[float, float, float, float]:
    """How much further in than its box a shape has its words: an oval's corners are cut off."""
    custom = props.find(a("custGeom")) if props is not None else None
    if props is None or (custom is not None and custom.find(a("rect")) is None):
        return 0, 0, 0, 0
    _, _, words, guides = shaped(props, w, h, drawn=False)
    if words in ("", WHOLE):
        return 0, 0, 0, 0
    left, top, right, bottom = (guides.value(side) for side in words.split())
    if not (0 <= left < right <= w * 1.01 and 0 <= top < bottom <= h * 1.01):
        return 0, 0, 0, 0  # Nobody drew this one's words a place that makes sense.
    return left, top, w - right, h - bottom

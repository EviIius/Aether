"""Steps that change how cells look (SPEC §F23): styles, colors and number formats, what's
highlighted by what it says, and lists to choose from."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from ..files import sheet_tidy
from ..files.formula import letters
from ..files.sheet_dress import PRESETS, RULE
from ..files.sheet_grid import Box, named
from ..files.sheet_ruling import SCALES
from ..files.sheet_steps import COLUMNS, ROWS
from ..files.sheet_tables import corners
from .desk import WORDS, Asked, Spot, at
from .sheet_tests import condition, rows_like, rows_told, verb
from .text import Refused

# Looks ------------------------------------------------------------------------------------------

INKS = {
    "red": "C00000", "green": "2E7D32", "blue": "1F4E9E", "orange": "C55A11", "yellow": "BF9000",
    "purple": "7030A0", "pink": "C2185B", "teal": "00796B", "brown": "7B4B24", "gray": "7F7F7F",
    "black": "000000", "white": "FFFFFF", "navy": "1F3864",
}  # fmt: skip
GROUNDS = {
    "red": "F8CBCB", "green": "D5EBD1", "blue": "D6E4F7", "orange": "FBE0CC", "yellow": "FFF2B3",
    "purple": "E6DAF2", "pink": "F9D5E3", "teal": "CDE9E5", "brown": "E9DCD0", "gray": "EDEDED",
    "black": "000000", "white": "FFFFFF", "navy": "1F3864",
}  # fmt: skip


def shade(said: str, ground: bool) -> str:
    """A color by its name or its number, as the engine has it."""
    word = said.strip().casefold().replace("grey", "gray")
    if word in ("none", "no fill", "transparent", "automatic", "default"):
        return ""
    bare = word.lstrip("#")
    if re.fullmatch(r"[0-9a-f]{6}", bare):
        return f"rgb:{bare.upper()}"
    if re.fullmatch(r"[0-9a-f]{3}", bare):
        return "rgb:" + "".join(one * 2 for one in bare).upper()
    dark, light = "dark" in word, "light" in word or "pale" in word
    name = next((one for one in INKS if one in word), "")
    if not name:
        known = ", ".join(INKS)
        raise Refused(f'the color "{said}" isn\'t known: use #RRGGBB or one of {known}')
    if name == "blue" and dark:
        return "rgb:1F3864"
    strong = dark or (not ground and not light)
    return f"rgb:{(INKS if strong else GROUNDS)[name]}"


def deep(color: str) -> bool:
    """Whether letters have to be white on it."""
    if not color.startswith("rgb:"):
        return False
    red, green, blue = (int(color[n : n + 2], 16) for n in (4, 6, 8))
    return 0.299 * red + 0.587 * green + 0.114 * blue < 120


CODE = re.compile(r"[0#?@]|general|[ymdhs]{1,4}", re.I)


def code_for(spot: Spot, said: str, areas: list[Box]) -> str:
    """A number format by its name, or a code as it is."""
    word = said.strip().casefold()
    numbers = [v for v in spot.values(areas) if isinstance(v, float) and not isinstance(v, bool)]
    whole = all(v.is_integer() for v in numbers)
    decimals = re.search(r"(\d)\s*decimal", word)
    tail = "." + "0" * int(decimals[1]) if decimals and decimals[1] != "0" else ""
    if re.search(r"currency|money|dollar|accounting|usd|euro|eur\b|pound", word):
        sign = "€" if "eur" in word else "£" if "pound" in word else "$"
        own = spot.desk.reading(spot.index).currency()
        if own and sign == "$" and not decimals:
            return own
        return f'"{sign}"#,##0{tail or ("" if whole or decimals else ".00")}'
    if word.startswith("percent") or word == "%":
        if numbers and sum(abs(v) > 1.5 for v in numbers) * 2 > len(numbers):
            return f'0{tail or ("" if whole else ".0")}"%"'  # 25 stands for 25% there.
        return f"0{tail or '.0'}%"
    if word in ("number", "integer", "whole", "whole number", "thousands", "comma", "decimal") or (
        decimals
    ):
        plain = whole or word in ("integer", "whole", "whole number")
        return f"#,##0{tail or ('' if plain else '.00')}"
    dates = {"date": "m/d/yyyy", "short date": "m/d/yyyy", "long date": "mmmm d, yyyy",
             "month": "mmm yyyy", "time": "h:mm AM/PM", "year": "yyyy"}  # fmt: skip
    if word in dates:
        return dates[word]
    if word in ("text", "general", "plain", "none"):
        return "@" if word == "text" else "General"
    if not CODE.search(said):
        raise Refused(f'"{said}" isn\'t a number format: say currency, percent, number or date')
    # "$" by itself is the country's own in some programs.
    return re.sub(r'(?<!["\[\\])\$(?!["\]-])', '"$"', said.strip())


def look_of(spot: Spot, areas: list[Box]) -> tuple[dict[str, Any], str]:
    """The look that's asked for, and the same in words."""
    step, look, words = spot.step, dict[str, Any](), list[str]()
    if step.style:
        look |= PRESETS[step.style]
        words.append({"good": "green", "bad": "red", "neutral": "yellow"}.get(step.style)
                     or f"{step.style} style")  # fmt: skip
    if step.bold is not None:
        look["b"] = step.bold
        words.append("bold" if step.bold else "not bold")
    if step.italic is not None:
        look["i"] = step.italic
        words.append("italic" if step.italic else "not italic")
    if step.size:
        look["size"] = step.size
        words.append(f"{step.size:g} points")
    if step.fill:
        look["fill"] = shade(step.fill, True)
        if look["fill"] and deep(look["fill"]) and not step.color:
            look["color"] = "rgb:FFFFFF"
        words.append(f"{step.fill} fill" if look["fill"] else "no fill")
    if step.color:
        look["color"] = shade(step.color, False)
        words.insert(0, f"{step.color} letters")
    if step.align:
        look["align"] = step.align
        words.append({"center": "centered"}.get(step.align, step.align))
    if step.wrap is not None:
        look["wrap"] = step.wrap
        words.append("lines that break" if step.wrap else "on one line")
    if step.number:
        look["code"] = code_for(spot, step.number, areas)
        plain = step.number.strip().casefold()
        words.append({"percent": "percent", "number": "numbers", "date": "dates"}.get(plain, plain)
                     if plain.isalpha() else look["code"].replace('"', ""))  # fmt: skip
    return look, ", ".join(words)


EDGES = {"all": "all its lines", "outline": "a line around", "top": "a line above",
         "bottom": "a line below", "none": "no lines"}  # fmt: skip


def formatted(spot: Spot) -> Asked:
    areas, name = spot.chosen()
    step, more = spot.step, list[dict[str, Any]]()
    if step.style == "total" and step.number and any(box[2] - box[0] > 2 for box in areas):
        # All of a column isn't a total: the style is for the row that is.
        totals = [r for table in spot.desk.tables(spot.index) for r in table.totals]
        ends = [(r, box[1], r, box[3]) for box in areas for r in totals if box[0] <= r <= box[2]]
        more = [{"op": "look", "at": at(ends), "look": dict(PRESETS["total"])}] if ends else []
        spot = replace(spot, step=step.model_copy(update={"style": ""}))
    look, words = look_of(spot, areas)
    edit: dict[str, Any] = {"op": "look", "at": at(areas), "look": look}
    if spot.step.border:
        kind = spot.step.border
        edit["edges"] = [kind, [] if kind == "none" else RULE]
        words = ", ".join(one for one in (words, EDGES[kind]) if one)
    if not look and not spot.step.border:
        raise Refused("say how the cells should look: a style, a color, a number format")
    return Asked([edit, *more], f"Format {name}: {words}")


def tidy(spot: Spot) -> Asked:
    areas = spot.refs()
    if not areas and spot.area():
        areas, _ = spot.chosen()
    if not spot.desk.tables(spot.index):
        raise Refused(f'there is no table with a heading on "{spot.sheet}"')
    what = f"{at(areas)}" if areas else "the sheet"
    return Asked(
        [{"op": "tidy", "at": at(areas)}],
        f"Tidy {what}: headings, number formats, lines and column widths",
    )


def widths(spot: Spot) -> Asked:
    areas = spot.refs()
    name = spot.called(areas) if areas else ""
    if not areas and spot.area() and spot.area().casefold() not in WORDS:
        areas, name = spot.chosen()
    how = f"{spot.step.width:g} letters wide" if spot.step.width else "as wide as what's in them"
    edit = {"op": "widths", "at": at(areas), "width": spot.step.width}
    return Asked([edit], f"Make {name or 'the columns'} {how}")


def frozen(spot: Spot) -> Asked:
    said, rows, cols = spot.area(), 0, 0
    if not said or said.casefold() in WORDS:
        rows = spot.table().head + 1
    elif match := ROWS.match(said):
        rows = max(int(match[1]), int(match[2]))
    elif COLUMNS.match(said):
        cols = spot.refs()[0][3] + 1
    elif box := corners(said.replace("$", "").upper()):
        rows, cols = box[2] + 1, box[3] + 1
    else:
        raise Refused('say what stays in view: "1:1" for the first row, "A:A" for the first column')
    down = "the first row" if rows == 1 else f"the first {rows} rows" if rows else ""
    over = "the first column" if cols == 1 else f"the first {cols} columns" if cols else ""
    what = " and ".join(one for one in (down, over) if one)
    return Asked([{"op": "freeze", "rows": rows, "cols": cols}], f"Keep {what} in view")


def merged(spot: Spot) -> Asked:
    areas = spot.refs()
    if not areas:
        raise Refused("say which cells, such as A1:D1")
    act = spot.step.action
    words = f"Merge {at(areas)}" if act == "merge" else f"Take {at(areas)} apart again"
    return Asked([{"op": act, "at": at(areas)}], words)


# What colors itself ---------------------------------------------------------------------------

LOOKS = {"good": "green", "bad": "red", "neutral": "yellow"}


def highlighted(spot: Spot) -> Asked:
    step = spot.step
    areas, name = spot.chosen(rows=True)
    if step.show:
        numbers = [v for v in spot.values(areas) if isinstance(v, float)]
        if not numbers:
            raise Refused(f"there are no numbers in {name}")
        rule: dict[str, Any] = {
            "kind": {"colors": "colorScale", "bars": "dataBar"}.get(step.show, "iconSet")
        }
        if step.show == "colors":
            word = step.color.casefold()
            pair = next((SCALES[one] for one in ("blue", "green", "red") if word == one), None)
            turned = step.style == "bad" or "red_green" in word.replace(" ", "_")
            rule["colors"] = pair or SCALES["red_green" if turned else "green_red"]
        how = {"colors": "by color", "bars": "with bars", "icons": "with arrows"}[step.show]
        edits = [{"op": "rule", "at": named(one), "rule": rule} for one in areas]
        return Asked(edits, f"Show how large {name} is {how}")
    if not step.when.strip():
        raise Refused('say when to highlight, such as "> 500" or "duplicates", or what to show')
    if step.color.strip() and not step.fill and not step.style:
        # "Highlight it in red" is about the ground, whatever else the letters are.
        if step.color.strip().casefold() not in ("black", "white", "gray", "grey"):
            step = step.model_copy(update={"fill": step.color, "color": ""})
            spot = replace(spot, step=step)
    look, _ = look_of(spot, areas)
    look = {key: value for key, value in look.items() if key in ("b", "i", "color", "fill")}
    if not look:
        look = dict(PRESETS["neutral"])
    color = LOOKS.get(step.style) or step.fill or step.color or ("bold" if step.bold else "yellow")
    told = rows_told(spot)
    if told or step.whole_row:
        told = told or rows_like(spot)
        box = told.table.body if step.whole_row or not step.cells.strip() else areas[0]
        rule = {"kind": "expression", "formulas": [told.formula(box[0])], "look": look}
        rows = "rows" if box == told.table.body else name
        edit = {"op": "rule", "at": named(box), "rule": rule}
        return Asked([edit], f"Highlight {rows} in {color} where {told.words}")
    if name == "the table":
        if step.when.strip().casefold().startswith("duplicate"):
            return again(spot, look, color)
        made, _, _ = condition(step.when, areas[0])
        if (made.get("formulas") or [""])[0][:1] != '"' and "text" not in made:
            table, reading = spot.table(), spot.desk.reading(spot.index)
            body = sheet_tidy.Found(table.left, table.right, first=table.head + 1, last=table.last)
            spots = [c for c in table.heads if reading.kind(body, c) == "number"]
            if spots and "Blanks" not in made["kind"]:  # Days aren't meant by "> 100".
                areas, name = (
                    [table.down(c) for c in spots],
                    ", ".join(table.heads[c] for c in spots),
                )
    made, words, _ = condition(step.when, areas[0])
    edits = [{"op": "rule", "at": named(one), "rule": {**made, "look": look}} for one in areas]
    if name == "the table":
        return Asked(edits, f"Highlight in {color} where a cell {verb(words)}")
    return Asked(edits, f"Highlight {name} {words} in {color}")


def again(spot: Spot, look: dict[str, Any], color: str) -> Asked:
    """Rows that say the same as another in every column."""
    table, pairs = spot.table(), []
    for c in range(table.left, table.right + 1):
        name, (top, _, bottom, _) = f"${letters(c)}", table.down(c)
        pairs.append(f"{name}${top + 1}:{name}${bottom + 1},{name}{top + 1}")
    rule = {"kind": "expression", "formulas": [f"COUNTIFS({','.join(pairs)})>1"], "look": look}
    edit = {"op": "rule", "at": named(table.body), "rule": rule}
    return Asked([edit], f"Highlight rows that come up again in {color}")


def dropped(spot: Spot) -> Asked:
    areas, name = spot.chosen(rows=True)
    words = [one.strip() for one in spot.step.values if one.strip()]
    if len(words) == 1 and "," in words[0]:
        words = [one.strip() for one in words[0].split(",")]
    edit: dict[str, Any] = {"op": "choices", "at": at(areas)}
    if len(words) == 1 and corners(words[0].rpartition("!")[2].replace("$", "")):
        edit["source"] = words[0].lstrip("=")
        return Asked([edit], f"A list to choose from in {name}: {words[0]}")
    if not words:
        raise Refused("say in values what there is to choose")
    edit["words"] = words
    shown = ", ".join(words[:6]) + (f" and {len(words) - 6} more" if len(words) > 6 else "")
    return Asked([edit], f"A list to choose from in {name}: {shown}")

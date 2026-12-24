"""Conditional formatting: which cells a sheet's rules colour, and how. Rules compare values, count
them, rank them, or ask a formula (worked out by calc.py); colour scales, data bars and icons are
worked out from the numbers in their range."""

from __future__ import annotations

import math
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from time import monotonic
from typing import Any
from xml.etree import ElementTree as ET

from .calc import Calculator, Fault, Unknown, Value, Wrong, compared, text_of, truth
from .number_format import serial_date
from .sheet_looks import Look, Looks, borders_of, fill_of, font_of, named, number, q
from .sheet_tables import corners

X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
XM = "http://schemas.microsoft.com/office/excel/2006/main"
MOST = 200_000  # Cells looked at, all rules together.
SECONDS = 2.0  # Formulas have so long; rules that aren't reached leave their cells plain.
OPERATORS = {
    "lessThan": "<", "lessThanOrEqual": "<=", "equal": "=", "notEqual": "<>",
    "greaterThanOrEqual": ">=", "greaterThan": ">",
}  # fmt: skip
Box = tuple[int, int, int, int]  # Top, left, bottom, right.
Ask = Callable[[int, int, Value], bool]


@dataclass
class Rule:
    kind: str
    priority: float
    boxes: list[Box]
    node: ET.Element
    formulas: list[str]
    look: Look | None = None
    stop: bool = False
    ident: str = ""  # What a newer description of it, elsewhere in the file, calls it.
    newer: ET.Element | None = None

    @property
    def base(self) -> tuple[int, int]:
        """The cell its formulas are written for."""
        return min(b[0] for b in self.boxes), min(b[1] for b in self.boxes)

    def cells(self) -> Iterator[tuple[int, int]]:
        seen: set[tuple[int, int]] = set()
        for top, left, bottom, right in self.boxes:
            for r in range(top, bottom + 1):
                for c in range(left, right + 1):
                    if len(self.boxes) == 1 or (r, c) not in seen:
                        if len(self.boxes) > 1:
                            seen.add((r, c))
                        yield r, c


@dataclass
class Found:
    """What the rules put on one cell."""

    looks: list[Look] = field(default_factory=list)  # The strongest first.
    fill: str = ""
    bar: dict[str, Any] | None = None
    icon: str = ""
    bare: bool = False  # Its value isn't shown, only the bar or the icon.
    code: str = ""  # A number format.


def x(tag: str) -> str:
    return f"{{{X14}}}{tag}"


def boxes_of(text: str | None, low: int, far: int) -> list[Box]:
    """ "A1:A10 C3" within what's shown of the sheet."""
    out = []
    for ref in (text or "").split():
        first, _, last = ref.replace("$", "").partition(":")
        if first.isalpha():
            ref = f"{first}1:{last or first}{low + 1}"
        elif first.isdigit():
            ref = f"A{first}:XFD{last or first}"
        box = corners(ref.replace("$", ""))
        if box and box[0] <= low and box[1] <= far:
            out.append((box[0], box[1], min(box[2], low), min(box[3], far)))
    return out


def rules_of(root: ET.Element, looks: Looks, low: int, far: int) -> list[Rule]:
    """A sheet's rules, the first to count first."""
    found: list[Rule] = []
    for group in root.findall(q("conditionalFormatting")):
        boxes = boxes_of(group.get("sqref"), low, far)
        for node in group.findall(q("cfRule")) if boxes else ():
            index = int(number(node.get("dxfId"), -1))
            ident = node.find(f".//{x('id')}")
            found.append(
                Rule(
                    node.get("type") or "",
                    number(node.get("priority")),
                    boxes,
                    node,
                    [f.text or "" for f in node.findall(q("formula"))],
                    looks.partials[index] if 0 <= index < len(looks.partials) else None,
                    node.get("stopIfTrue") in ("1", "true"),
                    (ident.text or "") if ident is not None else "",
                )
            )
    known = {rule.ident: rule for rule in found if rule.ident}
    for group in root.iter(x("conditionalFormatting")):
        where = group.find(f"{{{XM}}}sqref")
        boxes = boxes_of(where.text if where is not None else "", low, far)
        for node in group.findall(x("cfRule")):
            if node.get("id") in known:  # More about a rule that older programs know too.
                known[node.get("id") or ""].newer = node
            elif boxes:
                found.append(
                    Rule(
                        node.get("type") or "",
                        number(node.get("priority")),
                        boxes,
                        node,
                        [f.text or "" for f in node.findall(f"{{{XM}}}f")],
                        inline(node.find(x("dxf"))),
                        node.get("stopIfTrue") in ("1", "true"),
                        newer=node,
                    )
                )
    return sorted(found, key=lambda rule: rule.priority)


def inline(node: ET.Element | None) -> Look | None:
    if node is None:
        return None
    font = node.find(q("font"))
    return {
        **(font_of(font) if font is not None else {}),
        **fill_of(node.find(q("fill")), True),
        **borders_of(node.find(q("border"))),
    }


class Rules:
    """A sheet's rules, tried on its cells."""

    def __init__(
        self,
        index: int,
        values: dict[tuple[int, int], Value],
        looks: Looks,
        calculator: Callable[[], Calculator | None],
        epoch1904: bool,
        until: float,
    ) -> None:
        self.index, self.values, self.looks = index, values, looks
        self.calculator, self.epoch1904, self.until = calculator, epoch1904, until
        self.calc: Calculator | None = None
        self.found: dict[tuple[int, int], Found] = {}
        self.stopped: set[tuple[int, int]] = set()

    def apply(self, rules: list[Rule], left: int) -> int:
        """Every rule in its turn; how many cells may still be looked at after them."""
        for rule in rules:
            left -= sum((b[2] - b[0] + 1) * (b[3] - b[1] + 1) for b in rule.boxes)
            if left < 0:
                break
            try:
                if rule.kind == "colorScale":
                    self.scale(rule)
                elif rule.kind == "dataBar":
                    self.bars(rule)
                elif rule.kind == "iconSet":
                    self.icons(rule)
                else:
                    self.mark(rule)
            except (Unknown, Wrong, ValueError, IndexError, OverflowError):
                continue  # One rule Aether can't work out leaves the others.
        return left

    def at(self, r: int, c: int) -> Found:
        if (r, c) not in self.found:
            self.found[r, c] = Found()
        return self.found[r, c]

    def mark(self, rule: Rule) -> None:
        """A rule that a cell fits or not."""
        ask = self.question(rule)
        if ask is None:
            return
        for r, c in rule.cells():
            if (r, c) in self.stopped or not ask(r, c, self.values.get((r, c))):
                continue
            if rule.look:
                found = self.at(r, c)
                found.looks.append(rule.look)
                found.code = found.code or rule.look.get("code", "")
            if rule.stop:
                self.stopped.add((r, c))

    # Formulas

    def result(self, rule: Rule, formula: str, r: int, c: int) -> Value:
        """What one of a rule's formulas says for a cell."""
        if self.calc is None:
            self.calc = self.calculator()
        if self.calc is None or monotonic() > self.until:
            raise Unknown("no time for it")
        top, left = rule.base
        self.calc.shift = r - top, c - left
        try:
            return self.calc.work_out((self.index, r, c), formula)
        finally:
            self.calc.shift = 0, 0

    def fixed(self, rule: Rule, formula: str) -> Callable[[int, int], Value]:
        """A formula's result for each cell; only once where it's the same for all of them."""
        text = formula.strip()
        try:
            same: Value = float(text)
        except ValueError:
            plain = len(text) > 1 and text[0] == text[-1] == '"' and '"' not in text[1:-1]
            if not plain:
                return lambda r, c: self.result(rule, formula, r, c)
            same = text[1:-1]
        return lambda r, c: same

    def question(self, rule: Rule) -> Ask | None:
        kind, node = rule.kind, rule.node
        words = node.get("text") or ""
        if kind == "expression" and rule.formulas:
            return lambda r, c, v: self.truly(rule, r, c)
        if kind == "cellIs" and rule.formulas:
            return self.compares(rule, node.get("operator") or "equal")
        if kind in ("containsText", "notContainsText", "beginsWith", "endsWith"):
            if not words and rule.formulas:
                return lambda r, c, v: self.truly(rule, r, c)
            low = words.casefold()

            def says(r: int, c: int, value: Value) -> bool:
                text = "" if isinstance(value, Fault) else text_of(value).casefold()
                if kind == "beginsWith":
                    return text.startswith(low)
                if kind == "endsWith":
                    return text.endswith(low)
                return (low in text) == (kind == "containsText")

            return says
        if kind in ("containsBlanks", "notContainsBlanks"):
            return lambda r, c, v: (
                (v is None or (isinstance(v, str) and not v.strip())) == (kind == "containsBlanks")
            )
        if kind in ("containsErrors", "notContainsErrors"):
            return lambda r, c, v: isinstance(v, Fault) == (kind == "containsErrors")
        if kind in ("duplicateValues", "uniqueValues"):
            counted = Counter(alike(self.values.get(place)) for place in rule.cells())
            return lambda r, c, v: (
                v not in (None, "") and (counted[alike(v)] > 1) == (kind == "duplicateValues")
            )
        if kind == "top10":
            return self.top(rule)
        if kind == "aboveAverage":
            return self.average(rule)
        if kind == "timePeriod":
            return self.period(node.get("timePeriod") or "")
        return None

    def truly(self, rule: Rule, r: int, c: int) -> bool:
        try:
            found = self.result(rule, rule.formulas[0], r, c)
            return not isinstance(found, Fault | str) and truth(found)
        except Wrong:
            return False

    def compares(self, rule: Rule, operator: str) -> Ask:
        limits = [self.fixed(rule, formula) for formula in rule.formulas]

        def fits(r: int, c: int, value: Value) -> bool:
            if isinstance(value, Fault):
                return False
            first = limits[0](r, c)
            if operator in ("between", "notBetween"):
                second = limits[1](r, c) if len(limits) > 1 else first
                if isinstance(first, Fault) or isinstance(second, Fault):
                    return False
                if compared(">", first, second):
                    first, second = second, first
                inside = compared(">=", value, first) and compared("<=", value, second)
                return inside == (operator == "between")
            if isinstance(first, Fault):
                return False
            return compared(OPERATORS.get(operator, "="), value, first)

        return fits

    # Numbers of a range

    def numbers(self, rule: Rule) -> list[float]:
        found = (self.values.get(place) for place in rule.cells())
        return sorted(v for v in found if isinstance(v, float) and not isinstance(v, bool))

    def top(self, rule: Rule) -> Ask | None:
        listed, node = self.numbers(rule), rule.node
        rank = number(node.get("rank"), 10)
        if node.get("percent") in ("1", "true"):
            rank = max(1, math.floor(len(listed) * rank / 100))
        many = min(len(listed), int(rank))
        if not many:
            return None
        if node.get("bottom") in ("1", "true"):
            most = listed[many - 1]
            return lambda r, c, v: isinstance(v, float) and v <= most
        least = listed[-many]
        return lambda r, c, v: isinstance(v, float) and v >= least

    def average(self, rule: Rule) -> Ask | None:
        listed, node = self.numbers(rule), rule.node
        if not listed:
            return None
        mean = math.fsum(listed) / len(listed)
        above = node.get("aboveAverage") not in ("0", "false")
        spread = number(node.get("stdDev"))
        if spread and len(listed) > 1:
            deviation = math.sqrt(math.fsum((v - mean) ** 2 for v in listed) / (len(listed) - 1))
            mean += deviation * spread * (1 if above else -1)
        equal = node.get("equalAverage") in ("1", "true")
        return lambda r, c, v: (
            isinstance(v, float)
            and ((v > mean if above else v < mean) or (equal and math.isclose(v, mean)))
        )

    def period(self, name: str) -> Ask | None:
        today = date.today()
        monday = today - timedelta(days=(today.weekday() + 1) % 7)  # Weeks begin on Sundays.
        first = today.replace(day=1)
        after = (first + timedelta(days=32)).replace(day=1)
        spans = {
            "today": (today, today),
            "yesterday": (today - timedelta(1), today - timedelta(1)),
            "tomorrow": (today + timedelta(1), today + timedelta(1)),
            "last7Days": (today - timedelta(6), today),
            "thisWeek": (monday, monday + timedelta(6)),
            "lastWeek": (monday - timedelta(7), monday - timedelta(1)),
            "nextWeek": (monday + timedelta(7), monday + timedelta(13)),
            "thisMonth": (first, after - timedelta(1)),
            "lastMonth": ((first - timedelta(1)).replace(day=1), first - timedelta(1)),
            "nextMonth": (after, (after + timedelta(32)).replace(day=1) - timedelta(1)),
        }
        if name not in spans:
            return None
        start, end = spans[name]

        def fits(r: int, c: int, value: Value) -> bool:
            if not isinstance(value, float) or not 1 <= value < 2_958_466:
                return False
            day: datetime = serial_date(math.floor(value), self.epoch1904)
            return start <= day.date() <= end

        return fits

    def limit(self, rule: Rule, node: ET.Element, listed: list[float], high: bool) -> float:
        """Where a scale, a bar or an icon begins: the least, a number, a share, a formula."""
        kind = node.get("type") or "num"
        inner = node.find(f"{{{XM}}}f")
        said = node.get("val") or (inner.text if inner is not None else "") or ""
        least, most = listed[0], listed[-1]
        if kind == "min":
            return least
        if kind == "max":
            return most
        if kind == "autoMin":
            return min(0.0, least)
        if kind == "autoMax":
            return max(0.0, most)
        try:
            value = float(said)
        except ValueError:
            top, left = rule.base
            found = self.result(rule, said, top, left)
            value = found if isinstance(found, float) else (most if high else least)
        if kind == "percent":
            return least + (most - least) * value / 100
        if kind == "percentile":
            spot = (len(listed) - 1) * min(100, max(0, value)) / 100
            low = math.floor(spot)
            above = listed[min(low + 1, len(listed) - 1)]
            return listed[low] + (above - listed[low]) * (spot - low)
        return value

    def scale(self, rule: Rule) -> None:
        node = rule.node.find(q("colorScale"))
        if node is None:
            node = rule.node.find(x("colorScale"))
        listed = self.numbers(rule)
        if node is None or not listed:
            return
        tag = q if node.tag.startswith(q("")[:-1]) else x
        stops = node.findall(tag("cfvo"))
        tones = [self.looks.palette.colour(named(one)) for one in node.findall(tag("color"))]
        edges = [self.limit(rule, one, listed, n == len(stops) - 1) for n, one in enumerate(stops)]
        if len(edges) < 2 or len(tones) != len(edges) or not all(tones):
            return
        for r, c in rule.cells():
            value = self.values.get((r, c))
            if not isinstance(value, float) or (r, c) in self.stopped:
                continue
            spot = max(1, min(len(edges) - 1, bisect_left(edges, value)))
            low, high = edges[spot - 1], edges[spot]
            share = min(1.0, max(0.0, (value - low) / (high - low))) if high > low else 1.0
            found = self.at(r, c)
            if not found.fill and not any("fill" in look for look in found.looks):
                found.fill = blended(tones[spot - 1], tones[spot], share)

    def bars(self, rule: Rule) -> None:
        listed = self.numbers(rule)
        newer = rule.newer.find(x("dataBar")) if rule.newer is not None else None
        older = rule.node.find(q("dataBar"))
        node = newer if newer is not None else older
        if node is None or not listed:
            return
        stops = node.findall((x if newer is not None else q)("cfvo"))
        colour = self.looks.palette.colour
        tone = colour(named(older.find(q("color")))) if older is not None else ""
        if newer is not None and newer.find(x("fillColor")) is not None:
            tone = colour(named(newer.find(x("fillColor"))))
        low, high = (self.limit(rule, one, listed, n == 1) for n, one in enumerate(stops[:2]))
        short, long = (0.0, 100.0) if newer is not None else (10.0, 90.0)
        shortest = number(node.get("minLength"), short)
        longest = number(node.get("maxLength"), long)
        flat = newer is not None and newer.get("gradient") in ("0", "false")
        bare = any(one is not None and one.get("showValue") == "0" for one in (older, newer))
        below = low < 0 < high and newer is not None and newer.get("axisPosition") != "none"
        minus = colour(named(newer.find(x("negativeFillColor")))) if newer is not None else ""
        if newer is not None and newer.get("negativeBarColorSameAsPositive") == "1":
            minus = tone
        axis = -low / (high - low) * 100 if below else 0.0
        framed = newer is not None and newer.get("border") in ("1", "true")
        edge = (colour(named(newer.find(x("borderColor")))) or tone) if framed and newer else ""
        for r, c in rule.cells():
            value = self.values.get((r, c))
            if not isinstance(value, float) or (r, c) in self.stopped:
                continue
            share = min(1.0, max(0.0, (value - low) / (high - low))) if high > low else 1.0
            if below:
                start, end = sorted((axis, share * 100))
            else:
                start, end = 0.0, shortest + (longest - shortest) * share
            found = self.at(r, c)
            if found.bar is None:
                under = value < 0 and newer is not None
                found.bar = {
                    "from": round(start, 1),
                    "to": round(end, 1),
                    "color": (minus or "#FF0000") if under else tone or "#638EC6",
                    **({"flat": True} if flat else {}),
                    **({"edge": edge} if edge else {}),
                    **({"axis": round(axis, 1)} if below else {}),
                    **({"back": True} if under else {}),
                }
                found.bare = found.bare or bare

    def icons(self, rule: Rule) -> None:
        node, tag = rule.node.find(q("iconSet")), q
        if node is None:
            node, tag = rule.node.find(x("iconSet")), x
        listed = self.numbers(rule)
        if node is None or not listed:
            return
        name = node.get("iconSet") or "3TrafficLights1"
        stops = node.findall(tag("cfvo"))
        own = [
            f"{one.get('iconSet')}:{one.get('iconId')}" if one.get("iconSet") != "NoIcons" else ""
            for one in node.findall(tag("cfIcon"))
        ]
        edges = [self.limit(rule, one, listed, False) for one in stops]
        over = [one.get("gte") not in ("0", "false") for one in stops]
        backwards = node.get("reverse") in ("1", "true")
        bare = node.get("showValue") in ("0", "false")
        for r, c in rule.cells():
            value = self.values.get((r, c))
            if not isinstance(value, float) or (r, c) in self.stopped:
                continue
            which = 0
            for n in range(1, len(edges)):
                if value > edges[n] or (over[n] and math.isclose(value, edges[n], rel_tol=1e-12)):
                    which = n
            found = self.at(r, c)
            if not found.icon:
                spot = len(edges) - 1 - which if backwards else which
                found.icon = own[which] if which < len(own) else f"{name}:{spot}"
                found.bare = found.bare or bare


def alike(value: Value) -> Any:
    return value.casefold() if isinstance(value, str) else value


def blended(low: str, high: str, share: float) -> str:
    pairs = ((int(low[n : n + 2], 16), int(high[n : n + 2], 16)) for n in (1, 3, 5))
    return "#" + "".join(f"{round(a + (b - a) * share):02X}" for a, b in pairs)

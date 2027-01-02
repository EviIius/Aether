"""What a row or a cell has to be like (SPEC §F23): "> 500", "contains late", "Category is Fun and
Amount > 100", as a rule of Excel's, as a formula for each row, and in words. And formulas that
name the columns of a table by their headings."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

from ..files.formula import REF_LOST, Corner, filled, letters, rewritten
from ..files.sheet import parse_input
from ..files.sheet_grid import Box
from ..files.sheet_ways import overlap
from .desk import WORDS, Spot, Table, column
from .text import Refused

SIGNS = {
    ">=": "greaterThanOrEqual", "<=": "lessThanOrEqual", "<>": "notEqual", "!=": "notEqual",
    ">": "greaterThan", "<": "lessThan", "=": "equal", "==": "equal",
}  # fmt: skip
SPOKEN = [
    (r"(?:is\s+)?(?:at least|or more|no less than)", ">="),
    (r"(?:is\s+)?(?:at most|or less|up to|no more than)", "<="),
    (r"(?:is\s+)?(?:greater than or equal to)", ">="),
    (r"(?:is\s+)?(?:less than or equal to)", "<="),
    (r"(?:is\s+)?(?:greater than|more than|larger than|higher than|over|above|after)", ">"),
    (r"(?:is\s+)?(?:less than|smaller than|lower than|fewer than|under|below|before)", "<"),
    (r"(?:is\s+)?(?:not equal to|isn't|is not|not)", "<>"),
    (r"(?:is\s+)?(?:equals?(?: to)?)|is", "="),
]
LINKS = {">": "over", "<": "under", ">=": "of at least", "<=": "of at most", "=": "that is",
         "<>": "that isn't"}  # fmt: skip


def literal(said: str) -> str:
    """A number, a date or a word as a formula has it."""
    text = said.strip().strip('"').strip("'")
    if text.casefold() == "today":
        return "TODAY()"
    if re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d{1,7}", text):
        return text.upper()
    kind, value = parse_input(text)
    if kind == "number":
        return value
    if kind == "bool":
        return "TRUE" if value == "1" else "FALSE"
    return '"' + text.replace('"', '""') + '"'


def filled_in(formula: str, cell: str) -> str:
    return formula.replace("{c}", cell)


BEING = re.compile(  # "is above average" is "above average".
    r"^(?:is|are|was|were)\s+(?=(?:not\s+)?(?:above|below|over|under|between|one of|any of|in|top|"
    r"bottom|the|unique|duplicated?|repeated|overdue)\b)(?:in the\s+|the\s+)?",
    re.I,
)


def condition(when: str, area: Box) -> tuple[dict[str, Any], str, Callable[[str], str]]:
    """What cells have to be to be highlighted: as a rule, in words, and as a formula for a row, of
    which the cell that counts is given."""
    said = BEING.sub("", " ".join(when.split()))
    low = said.casefold().rstrip(".")
    top, left, bottom, _ = area
    all_ = f"${letters(left)}${top + 1}:${letters(left)}${bottom + 1}"
    if low.startswith(("duplicate", "repeated")):
        return {"kind": "duplicateValues"}, "that come up again", (
            lambda c: f"COUNTIF({all_},{c})>1"
        )  # fmt: skip
    if low in ("unique", "unique values"):
        return {"kind": "uniqueValues"}, "that come up once", lambda c: f"COUNTIF({all_},{c})=1"
    if low in ("empty", "blank", "blanks", "is empty", "is blank", "missing"):
        return {"kind": "containsBlanks"}, "that are empty", lambda c: f"LEN(TRIM({c}))=0"
    if low in ("not empty", "not blank", "filled", "is not empty", "is not blank"):
        return {"kind": "notContainsBlanks"}, "that are filled", lambda c: f"LEN(TRIM({c}))>0"
    if match := re.fullmatch(
        r"(top|bottom|highest|lowest|largest|smallest)\s*(\d+)\s*(%|percent)?", low
    ):
        below, many = match[1] in ("bottom", "lowest", "smallest"), int(match[2])
        rule: dict[str, Any] = {"kind": "top10", "rank": many}
        rule |= {"bottom": 1} if below else {}
        rule |= {"percent": 1} if match[3] else {}
        share = f"ROUNDUP(COUNT({all_})*{many}/100,0)" if match[3] else str(many)
        words = f"in the {'bottom' if below else 'top'} {many}{'%' if match[3] else ''}"
        return rule, words, lambda c: f"RANK({c},{all_},{int(below)})<={share}"
    if match := re.fullmatch(r"(above|below|over|under) (?:the )?average", low):
        below = match[1] in ("below", "under")
        rule = {"kind": "aboveAverage"} | ({"aboveAverage": 0} if below else {})
        sign = "<" if below else ">"
        words = f"{'below' if below else 'above'} average"
        return rule, words, lambda c: f"{c}{sign}AVERAGE({all_})"
    if match := re.fullmatch(r"(not )?between (.+?) and (.+)", said, re.I):
        low_, high = literal(match[2]), literal(match[3])
        rule = {"kind": "cellIs", "operator": "notBetween" if match[1] else "between"}
        rule["formulas"] = [low_, high]
        words = f"{'not ' if match[1] else ''}between {match[2]} and {match[3]}"
        if match[1]:
            return rule, words, lambda c: f"OR({c}<{low_},{c}>{high})"
        return rule, words, lambda c: f"AND({c}>={low_},{c}<={high})"
    for verb, kind, build in (
        (r"(?:does not|doesn't|not) contains?", "notContainsText", 'ISERROR(SEARCH("{}",{c}))'),
        (r"contains?|includes?|has", "containsText", 'ISNUMBER(SEARCH("{}",{c}))'),
        (r"(?:begins?|starts?) with", "beginsWith", 'LEFT({c},LEN("{}"))="{}"'),
        (r"ends? with", "endsWith", 'RIGHT({c},LEN("{}"))="{}"'),
    ):
        if match := re.fullmatch(rf"(?:{verb})\s+(.+)", said, re.I):
            text = match[1].strip().strip('"').strip("'")
            safe = text.replace('"', '""')
            rule = {"kind": kind, "text": text}
            if kind in ("containsText", "notContainsText", "beginsWith", "endsWith"):
                rule["operator"] = {"notContainsText": "notContains"}.get(kind, kind)
            verbs = {"notContainsText": "without", "containsText": "with", "beginsWith": "that "
                     "begin with", "endsWith": "that end with"}  # fmt: skip
            words = f'{verbs[kind]} "{text}"'
            whole = build.replace("{}", safe)
            return rule, words, partial(filled_in, whole)
    if match := re.fullmatch(r"(?:is )?(not )?(?:one of|any of|in)\s*:?\s+(.+)", said, re.I):
        parts = [one.strip().strip("()[]\"'") for one in re.split(r",|\bor\b|;", match[2])]
        parts = [one for one in parts if one]
        among = "NOT(OR({}))" if match[1] else "OR({})"

        def any_of(cell: str) -> str:
            return among.replace("{}", ",".join(f"{cell}={literal(one)}" for one in parts))

        rule = {"kind": "expression", "formulas": [any_of(f"{letters(left)}{top + 1}")]}
        words = f"{"that isn't" if match[1] else 'that is'} {' or '.join(parts)}"
        return rule, words, any_of
    if low in ("overdue", "past", "in the past"):
        said = "< today"
    sign, rest = "", said
    if match := re.match(r"(>=|<=|<>|!=|==|>|<|=)\s*", said):
        sign, rest = match[1], said[match.end() :]
    else:
        for pattern, one in SPOKEN:
            if match := re.match(rf"(?:{pattern})\s+", said, re.I):
                sign, rest = one, said[match.end() :]
                break
    sign = {"==": "=", "!=": "<>"}.get(sign, sign)
    if not sign:
        sign = "="  # "Paid" by itself.
    if not rest.strip():
        raise Refused(f'"{when}" isn\'t a condition: say "> 500", "contains late" or "duplicates"')
    value = literal(rest)
    rule = {"kind": "cellIs", "operator": SIGNS[sign], "formulas": [value]}
    words = f"{LINKS[sign]} {rest.strip()}"
    if value == "TODAY()" or re.search(r"[/-]\d", rest):
        words = {"<": "before", ">": "after"}.get(sign, LINKS[sign]) + f" {rest.strip()}"
    both = f'{{c}}<>"",{{c}}{sign}{value}' if sign in ("<", "<=") else ""
    return rule, words, lambda c: (
        f"AND({both.replace('{c}', c)})" if both else f"{c}{sign}{value}"
    )  # fmt: skip


FORMULA = re.compile(r"^=.*(?:\$?[A-Z]{1,3}\$?\d+|\w+\().*[<>=(]", re.I)


VERBS = {
    "that is ": "is ", "that isn't ": "isn't ", "that are ": "is ", "that come up again": "comes "
    "up again", "that come up once": "comes up once", "with ": "contains ", "without ":
    "doesn't contain ", "that begin with ": "begins with ", "that end with ": "ends with ",
}  # fmt: skip


def verb(said: str) -> str:
    """What cells are like, said of one: "over 5" is "is over 5"."""
    for start, by in VERBS.items():
        if said.startswith(start):
            return by + said[len(start) :]
    return f"is {said}"


# Rows ---------------------------------------------------------------------------------------------


@dataclass
class Told:
    """Which rows of a table a step is about."""

    table: Table
    formula: Callable[[int], str]  # That's true for them: for a row, by its number.
    words: str


def rows_told(spot: Spot) -> Told | None:
    """The rows that are meant when a condition names its columns itself, "Category is Fun and
    Amount > 100", or is a formula. Nothing when it's about the cells the step names."""
    when, table = spot.step.when.strip(), spot.table()
    if parts := headed(when, table):
        return parts
    if not when.startswith("="):
        return None
    text, shown = in_row(when, table)
    if not FORMULA.match(text):
        return None
    first, whole = table.head + 1, pinned(text[1:])
    return Told(table, lambda r: filled(whole, r - first, 0), shown[1:])


def headed(when: str, table: Table) -> Told | None:
    """Conditions that each begin with a heading."""
    heads = sorted(((c, head) for c, head in table.heads.items() if head), key=lambda x: -len(x[1]))

    def one(text: str) -> tuple[int, str, str, Callable[[str], str]] | None:
        for c, head in heads:
            start = rf"\s*=?\s*\[?@?{re.escape(head)}\]?(?!\w)\s*(?=\S)(.+)$"
            if match := re.match(start, text, re.I | re.S):
                _, said, row = condition(match[1].strip(), table.down(c))
                return c, head, said, row
        return None

    found, left = [], list[str]()
    for either in re.split(r"\s+or\s+", when, flags=re.I):
        texts = re.split(r"\s+and\s+", either, flags=re.I)
        for n in range(len(texts) - 2, -1, -1):
            if re.search(r"\bbetween\s+\S+$", texts[n], re.I):  # That and is its own.
                texts[n : n + 2] = [f"{texts[n]} and {texts[n + 1]}"]
        both = [(text, one(text)) for text in texts]
        left += [text for text, part in both if part is None]
        found.append([part for _, part in both if part])
    if left and any(found):
        names = ", ".join(f'"{head}"' for head in table.heads.values() if head)
        raise Refused(f'"{left[0]}" says no column. The headings are {names}')
    if left:
        return None

    def formula(r: int) -> str:
        sides = []
        for both in found:
            parts = [row(f"${letters(c)}{r + 1}") for c, _, _, row in both]
            sides.append(parts[0] if len(parts) == 1 else f"AND({','.join(parts)})")
        return sides[0] if len(sides) == 1 else f"OR({','.join(sides)})"

    told = [" and ".join(f"{head} {verb(said)}" for _, head, said, _ in both) for both in found]
    return Told(table, formula, " or ".join(told))


def rows_like(spot: Spot) -> Told:
    """The same where the column can also stand in the step's cells."""
    if told := rows_told(spot):
        return told
    if not spot.area() or spot.area().casefold() in WORDS:
        table = spot.table()
        rule, said, row = condition(spot.step.when, table.down(table.left))
        text = rule["kind"] in ("containsText", "beginsWith", "endsWith")
        if not text and not (rule.get("operator") == "equal" and rule["formulas"][0][:1] == '"'):
            raise Refused("say in cells which column that's about")
        cells = [f"${letters(c)}" for c in range(table.left, table.right + 1)]
        any_ = lambda r: f"OR({','.join(row(f'{one}{r + 1}') for one in cells)})"  # noqa: E731
        return Told(table, any_, f"a cell {verb(said)}")
    areas, name = spot.chosen(rows=True)
    there = spot.desk.tables(spot.index)
    found = next((one for one in there if overlap(one.body, areas[0])), None)
    if found is None:
        raise Refused(f'there is no table with a heading on "{spot.sheet}"')
    _, said, row = condition(spot.step.when, areas[0])
    at_ = f"${letters(areas[0][1])}"
    return Told(found, lambda r: row(f"{at_}{r + 1}"), f"{name} {verb(said)}")


def pinned(formula: str) -> str:
    """A formula whose columns stay the same also for the cells to the right."""

    def change(_: str | None, text: str) -> str:
        corners = [replace(Corner.read(part), col_fixed=True) for part in text.split(":")]
        return ":".join(map(str, corners)) if all(c.exists for c in corners) else REF_LOST

    return rewritten(formula, change)


# Formulas with headings ---------------------------------------------------------------------------

# Of these the heading in brackets is the whole column when nothing else is in them, and of those
# by which place it stands at.
WHOLE = {"SUM", "AVERAGE", "MEDIAN", "MAX", "MIN", "COUNT", "COUNTA", "STDEV", "STDEV.S", "VAR"}
SIDES: dict[str, Callable[[int], bool]] = {
    "SUMIF": lambda n: n != 1, "AVERAGEIF": lambda n: n != 1, "COUNTIF": lambda n: n == 0,
    "SUMIFS": lambda n: n == 0 or n % 2 == 1, "AVERAGEIFS": lambda n: n == 0 or n % 2 == 1,
    "COUNTIFS": lambda n: n % 2 == 0, "RANK": lambda n: n == 1, "RANK.EQ": lambda n: n == 1,
    "LARGE": lambda n: n == 0, "SMALL": lambda n: n == 0, "MATCH": lambda n: n == 1,
    "INDEX": lambda n: n == 0, "XLOOKUP": lambda n: n > 0, "PERCENTRANK": lambda n: n == 0,
}  # fmt: skip
PIECE = re.compile(
    r"""(?P<words>"(?:[^"]|"")*")|(?P<call>[A-Za-z][\w.]*)\s*\(|(?P<open>\()|(?P<close>\))|(?P<comma>,)|
    (?:\w*\[\[?(?P<row>@)?\[?(?P<head>[^\[\]@]+)\]?\]?\])|(?P<bare>[A-Za-z_]\w*)""",
    re.X,
)


def in_row(said: str, table: Table) -> tuple[str, str]:
    """A formula with headings in brackets as it reads in the first row of a table, and as it's
    told."""
    text = said.strip()
    text = text if text.startswith("=") else f"={text}"
    names = {head.casefold() for head in table.heads.values()}
    text = PIECE.sub(  # Amount by itself, without its brackets.
        lambda m: f"[{m[0]}]" if m["bare"] and m["bare"].casefold() in names else m[0], text
    )
    alone = {
        match.start() for match in PIECE.finditer(text)
        if match["head"] and re.search(r"\(\s*$", text[: match.start()])
        and re.match(r"\s*\)", text[match.end() :])
    }  # fmt: skip
    out, shown, last, calls = [], [], 0, list[list[Any]]()
    for match in PIECE.finditer(text):
        if match["call"]:
            calls.append([match["call"].upper(), 0])
        elif match["open"]:
            calls.append(["", 0])
        elif match["close"] and calls:
            calls.pop()
        elif match["comma"] and calls:
            calls[-1][1] += 1
        elif match["head"]:
            c, (name, place) = column(match["head"], table), calls[-1] if calls else ("", 0)
            whole = name in WHOLE and match.start() in alone
            whole = not match["row"] and (whole or name in SIDES and SIDES[name](place))
            at_ = letters(c)
            out.append(text[last : match.start()])
            shown += [out[-1], table.heads[c]]
            out.append(
                f"${at_}${table.head + 2}:${at_}${table.last + 1}"
                if whole
                else f"{at_}{table.head + 2}"
            )
            last = match.end()
    return "".join([*out, text[last:]]), "".join([*shown, text[last:]])

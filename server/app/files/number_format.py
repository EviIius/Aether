"""Numbers, dates and words as Excel's format codes show them: `#,##0.00`, `mmm d, yyyy`,
`_($* #,##0_);_($* (#,##0);_($* "-"_);_(@_)`, `[<=9999999]###-####;(###) ###-####`.

A code has up to four sections (positive, negative, zero, words), or sections with conditions of
their own. Each is read once into its pieces; a value is then laid out by them."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from functools import lru_cache

GAP = "\t"  # Where a cell's spare width goes: between the $ and the amount in accounts.
BUILTIN = {
    0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00",
    5: '"$"#,##0_);\\("$"#,##0\\)', 6: '"$"#,##0_);[Red]\\("$"#,##0\\)',
    7: '"$"#,##0.00_);\\("$"#,##0.00\\)', 8: '"$"#,##0.00_);[Red]\\("$"#,##0.00\\)',
    9: "0%", 10: "0.00%", 11: "0.00E+00", 12: "# ?/?", 13: "# ??/??",
    14: "m/d/yyyy", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy", 18: "h:mm AM/PM",
    19: "h:mm:ss AM/PM", 20: "h:mm", 21: "h:mm:ss", 22: "m/d/yyyy h:mm",
    37: "#,##0_);\\(#,##0\\)", 38: "#,##0_);[Red]\\(#,##0\\)", 39: "#,##0.00_);\\(#,##0.00\\)",
    40: "#,##0.00_);[Red]\\(#,##0.00\\)",
    41: '_(* #,##0_);_(* \\(#,##0\\);_(* "-"_);_(@_)',
    42: '_("$"* #,##0_);_("$"* \\(#,##0\\);_("$"* "-"_);_(@_)',
    43: '_(* #,##0.00_);_(* \\(#,##0.00\\);_(* "-"??_);_(@_)',
    44: '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)',
    45: "mm:ss", 46: "[h]:mm:ss", 47: "mm:ss.0", 48: "##0.0E+0", 49: "@",
}  # fmt: skip
COLOURS = {
    "black": "#000000", "blue": "#0000FF", "cyan": "#00FFFF", "green": "#00FF00",
    "magenta": "#FF00FF", "red": "#FF0000", "white": "#FFFFFF", "yellow": "#FFFF00",
}  # fmt: skip
MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)  # fmt: skip
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
TOKEN = re.compile(
    r'"(?P<quoted>[^"]*)"?|\\(?P<escaped>.)|_(?P<pad>.)|\*(?P<fill>.)|\[(?P<bracket>[^\]]*)\]'
    r"|(?P<general>General)|(?P<noon>AM/PM|A/P)|(?P<exp>E[+-])|(?P<date>y+|m+|d+|h+|s+|e+|g+)"
    r"|(?P<digit>[0#?])|(?P<sign>[.,%/@])|(?P<other>.)",
    re.I | re.S,
)
CONDITION = re.compile(r"(<=|>=|<>|<|>|=)\s*(-?[\d.]+(?:E[+-]?\d+)?)$", re.I)
CHECKS: dict[str, Callable[[float, float], bool]] = {
    "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b, "<>": lambda a, b: a != b,
    "<": lambda a, b: a < b, ">": lambda a, b: a > b, "=": lambda a, b: a == b,
}  # fmt: skip
TOO_WIDE = "########"  # What Excel shows for a date before its calendar begins.
Piece = tuple[str, str]  # What it is, and its letters.


@dataclass(frozen=True)
class Shown:
    """A value in its cell. `laid` is the same with the room the code leaves, when it does: a
    space where a bracket would stand, GAP where the cell's spare width goes."""

    text: str
    laid: str = ""
    colour: str = ""


@dataclass
class Section:
    pieces: list[Piece] = field(default_factory=list)
    kind: str = "literal"  # Or general, number, fraction, date, text.
    colour: str = ""
    condition: tuple[str, float] | None = None
    whole: int = 0  # Digit places before the point.
    places: int = 0  # And after it.
    grouped: bool = False
    scale: Decimal = Decimal(1)  # % and the commas that count in thousands.
    exponent: bool = False
    noon: bool = False  # The clock goes to twelve.
    percent: bool = False

    def fits(self, value: float) -> bool:
        return self.condition is None or CHECKS[self.condition[0]](value, self.condition[1])


def sections(code: str) -> list[str]:
    out, start, at = [], 0, 0
    while at < len(code):
        if code[at] == '"':
            end = code.find('"', at + 1)
            at = len(code) if end < 0 else end
        elif code[at] in "\\_*":
            at += 1
        elif code[at] == "[":
            end = code.find("]", at)
            at = end if end > 0 else at
        elif code[at] == ";":
            out.append(code[start:at])
            start = at + 1
        at += 1
    return [*out, code[start:]][:4]


@lru_cache(maxsize=2048)
def read(code: str) -> tuple[Section, ...]:
    return tuple(section(part) for part in sections(code or "General"))


def section(code: str) -> Section:
    found = Section()
    pieces = found.pieces
    for match in TOKEN.finditer(code):
        kind, text = match.lastgroup or "other", match[match.lastgroup or "other"] or ""
        if kind == "bracket":
            low = text.lower()
            limit = CONDITION.match(text)
            if low in COLOURS:
                found.colour = COLOURS[low]
            elif low.startswith("color") and low[5:].strip().isdigit():
                found.colour = f"index:{int(low[5:]) + 7}"
            elif limit:
                found.condition = limit[1], float(limit[2])
            elif text.startswith("$"):
                sign = text[1:].split("-")[0]
                if sign:
                    pieces.append(("literal", sign))
            elif low and set(low) <= set(low[0]) and low[0] in "hms":
                pieces.append(("elapsed", low))
        elif kind in ("quoted", "escaped", "other"):
            pieces.append(("literal", text))
        elif kind == "exp":
            pieces.append(("exp", text[1]))
        elif kind == "sign":
            pieces.append((text, text))
        else:
            pieces.append((kind, text.lower() if kind == "date" else text))
    settle(found)
    return found


def settle(found: Section) -> None:
    """What kind of section it is, and how its digits are counted."""
    kinds = {kind for kind, _ in found.pieces}
    if "general" in kinds:
        found.kind = "general"
    elif "digit" in kinds and not kinds & {"date", "elapsed"}:
        found.kind = "fraction" if "/" in kinds else "number"
    elif kinds & {"date", "elapsed"}:
        found.kind = "date"
        minutes(found)
    elif "@" in kinds:
        found.kind = "text"
    if found.kind not in ("number", "fraction"):
        plain = ("digit", "exp", ".", ",", "%", "/")
        if found.kind != "date":
            found.pieces = [("literal", t) if k in plain else (k, t) for k, t in found.pieces]
        return
    point = next((n for n, (kind, _) in enumerate(found.pieces) if kind == "."), None)
    exp = next((n for n, (kind, _) in enumerate(found.pieces) if kind == "exp"), None)
    found.exponent = exp is not None
    end = exp if exp is not None else len(found.pieces)
    digits = [n for n, (kind, _) in enumerate(found.pieces[:end]) if kind == "digit"]
    before = [n for n in digits if point is None or n < point]
    found.whole, found.places = len(before), len(digits) - len(before)
    pieces: list[Piece] = []
    for n, (kind, text) in enumerate(found.pieces):
        if kind == ",":
            if before and before[0] < n < before[-1]:
                found.grouped = True
            elif before and n > before[-1] and (point is None or n < point or n > digits[-1]):
                found.scale /= 1000
            elif not before:
                pieces.append(("literal", text))
            continue
        if kind == "%":
            found.scale *= 100
            found.percent = True
            kind = "literal"
        elif kind in ("@", "date") or (kind == "." and n != point):
            kind = "literal"
        elif kind == "/" and found.kind != "fraction":
            kind = "literal"
        pieces.append((kind, text))
    found.pieces = pieces


def minutes(found: Section) -> None:
    """`m` is a month, but minutes after an hour and before seconds."""
    pieces = found.pieces
    times = [n for n, (kind, _) in enumerate(pieces) if kind in ("date", "elapsed")]
    for spot, n in enumerate(times):
        kind, text = pieces[n]
        if kind == "date" and text[0] == "m" and len(text) < 3:
            last = pieces[times[spot - 1]][1][0] if spot else ""
            following = pieces[times[spot + 1]][1][0] if spot + 1 < len(times) else ""
            if last == "h" or following == "s":
                pieces[n] = ("date", "M" * len(text))
    found.noon = any(kind == "noon" for kind, _ in pieces)
    # ".00" after the seconds are parts of one.
    joined: list[Piece] = []
    for kind, text in pieces:
        if kind == "digit" and joined and joined[-1][0] in (".", "part"):
            joined[-1] = ("part", joined[-1][1] + text)
        elif kind in ("digit", ",", "%", "/", "@", "exp"):
            joined.append(("literal", text))
        else:
            joined.append((kind, text))
    found.pieces = [("literal", text) if kind == "." else (kind, text) for kind, text in joined]


def rounded(value: Decimal, places: int) -> str:
    """With so many places, halves away from zero, as Excel does it."""
    return f"{value.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):f}"


def decimal(value: float) -> Decimal:
    """What Excel takes a number for: its first fifteen digits."""
    return Decimal(f"{value:.15g}")


def trimmed(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


def general(value: float) -> str:
    """Up to eleven characters, the point among them; then with a power of ten."""
    if value.is_integer() and abs(value) < 1e11:
        return str(int(value))
    if not math.isfinite(value):
        return TOO_WIDE
    text = repr(value)
    if "e" not in text and len(text.lstrip("-")) <= 11:  # Most numbers: nothing to round.
        return text
    size = math.floor(math.log10(abs(value)))
    amount = decimal(value)
    if -4 <= size <= -1:
        return trimmed(rounded(amount, 9))
    if -9 <= size <= 9:
        text = trimmed(rounded(amount, 12))
        if len(text.lstrip("-")) <= 11:
            return text
        text = trimmed(rounded(amount, 9 - size))
        if len(text.lstrip("-")) <= 11:
            return text
    elif size == 10:
        return trimmed(rounded(amount, 0))
    digits, _, power = f"{value:.5E}".partition("E")
    return f"{trimmed(digits)}E{power}"


def exact(value: float) -> str:
    """A number as it would be typed: with all the digits Excel keeps."""
    return str(int(value)) if value.is_integer() and abs(value) < 1e15 else f"{value:.15G}"


def formatted(value: float, code: str, epoch1904: bool = False) -> str:
    return shown(value, code, epoch1904).text


@lru_cache(maxsize=65_536)
def shown(value: float | str, code: str, epoch1904: bool = False) -> Shown:
    """A number, or words, as a format code shows them."""
    parts = read(code)
    if isinstance(value, str):
        chosen = parts[3] if len(parts) == 4 else None
        if chosen is None and any(kind == "@" for kind, _ in parts[-1].pieces):
            chosen = parts[-1]
        if chosen is None:
            return Shown(value)
        return laid([(k, value if k == "@" else t) for k, t in chosen.pieces], chosen.colour)
    if not math.isfinite(value):
        return Shown(TOO_WIDE)
    numeric = [part for part in parts[:3] if part.kind != "text"] or [Section(kind="general")]
    if parts[0].kind == "text" and len(parts) == 1:
        return Shown(general(value))
    chosen, plain = pick(numeric, value)
    if chosen is None:
        return Shown(TOO_WIDE)
    if chosen.kind == "general":
        number = general(value if plain else abs(value))
        pieces = [("literal", number) if k == "general" else (k, t) for k, t in chosen.pieces]
        return laid(pieces or [("literal", number)], chosen.colour)
    if chosen.kind == "date":
        return laid(moment(value, chosen, epoch1904), chosen.colour)
    if chosen.kind == "fraction":
        return laid(fraction(value, chosen, plain), chosen.colour)
    if chosen.kind == "number":
        return laid(digits(value, chosen, plain), chosen.colour)
    sign: list[Piece] = [("literal", "-")] if plain and value < 0 and chosen.pieces else []
    return laid([*sign, *chosen.pieces], chosen.colour)


def pick(parts: list[Section], value: float) -> tuple[Section | None, bool]:
    """The section for a number, and whether a minus is still to be written."""
    limits = [part for part in parts if part.condition]
    if limits:
        for part in limits:
            if part.fits(value):
                sign, limit = part.condition or ("", 0)
                return part, not (sign in ("<", "<=") and limit <= 0)
        rest = next((part for part in parts if part.condition is None), None)
        above = all(part.condition and part.condition[0] in (">", ">=") for part in limits)
        return rest, not (above and all((part.condition or ("", 0))[1] <= 0 for part in limits))
    if len(parts) == 1:
        return parts[0], True
    if value < 0:
        return parts[1], False
    return (parts[2] if value == 0 and len(parts) > 2 else parts[0]), True


def laid(pieces: list[Piece], colour: str) -> Shown:
    text, room, special = "", "", False
    for kind, piece in pieces:
        if kind == "pad":
            room += " "
            special = True
        elif kind == "fill":
            if GAP not in room:
                room += GAP
            special = True
        else:
            text += piece
            room += piece
    clean = text.replace("\u2007", " ").strip()
    if clean == text and not special:
        return Shown(clean, "", colour)
    return Shown(clean, room if room.strip(" ") and room != clean else "", colour)


def digits(value: float, form: Section, plain: bool) -> list[Piece]:
    """A number by its digit places, right to left, with what's written between them."""
    amount = decimal(abs(value)) * form.scale
    power = 0
    if form.exponent:
        if amount:
            power, step = amount.adjusted(), max(1, form.whole)
            power = power // step * step
            amount = amount.scaleb(-power)
            if Decimal(rounded(amount, form.places)) >= 10**step:
                amount, power = amount.scaleb(-step), power + step
    text = rounded(amount, form.places)
    whole, _, rest = text.partition(".")
    negative = plain and value < 0 and any(char in "123456789" for char in text)
    whole = whole.lstrip("0")
    out: list[Piece] = []
    places = [n for n, (kind, _) in enumerate(form.pieces) if kind == "digit"]
    split = form.whole
    filled: dict[int, str] = {}
    count = 0
    for spot in range(split - 1, -1, -1):  # The digits before the point, from the right.
        taken = whole[-1:] if spot else whole
        whole = whole[:-1] if spot else ""
        if not taken:
            mark = form.pieces[places[spot]][1]
            taken = {"0": "0", "?": "\u2007"}.get(mark, "")
        written = ""
        for char in reversed(taken):
            if form.grouped and count and count % 3 == 0 and char != "\u2007":
                written = "," + written
            written = char + written
            count += char != "\u2007"
        filled[places[spot]] = written
    after = places[split : split + form.places]
    trimmed = len(rest)
    while trimmed and rest[trimmed - 1] == "0" and form.pieces[after[trimmed - 1]][1] != "0":
        trimmed -= 1
    for spot, n in enumerate(after):
        blank = "\u2007" if form.pieces[n][1] == "?" else ""
        filled[n] = rest[spot] if spot < trimmed else blank
    exponent = [n for n in places if n not in filled]
    started = False
    for n, (kind, piece) in enumerate(form.pieces):
        if kind == "digit":
            if n in filled:
                started = True
                out.append(("literal", filled[n]))
            elif exponent and n == exponent[0]:
                out.append(("literal", str(abs(power)).zfill(len(exponent))))
        elif kind == ".":
            if not started and not form.whole and whole:
                out.append(("literal", whole))
            out.append(("literal", "."))
            started = True
        elif kind == "exp":
            sign = "-" if power < 0 else "+" if piece == "+" else ""
            out.append(("literal", "E" + sign))
        else:
            out.append((kind, piece))
    if negative:  # In front of the first thing that's written, after the room that's left.
        at = next((n for n, (kind, _) in enumerate(out) if kind == "literal"), 0)
        out.insert(at, ("literal", "-"))
    return out


def fraction(value: float, form: Section, plain: bool) -> list[Piece]:
    """`# ?/?`, `# ??/??`, `# ?/8`."""
    slash = next(n for n, (kind, _) in enumerate(form.pieces) if kind == "/")
    over = [n for n, (kind, _) in enumerate(form.pieces) if kind == "digit" and n < slash]
    tops = [n for n in over if all(k == "digit" for k, _ in form.pieces[n:slash])]
    wholes = [n for n in over if n not in tops]
    after, end = "", slash + 1
    while end < len(form.pieces) and (
        form.pieces[end][0] == "digit" or form.pieces[end][1].isdigit()
    ):
        after += form.pieces[end][1]
        end += 1
    amount = abs(value) * float(form.scale)
    whole = int(amount) if wholes else 0
    left = Fraction(amount - whole)
    if after.strip("0#?"):  # A fixed one: eighths.
        bottom = int(re.sub(r"\D", "0", after) or 1) or 1
        top = round(left * bottom)
    else:
        near = left.limit_denominator(10 ** max(1, len(after)) - 1)
        top, bottom = near.numerator, near.denominator
    if wholes and top == bottom:
        whole, top = whole + 1, 0
    wide = len(tops)
    out: list[Piece] = []
    if plain and value < 0:
        out.append(("literal", "-"))
    first = slash - len(tops)
    for n, (kind, piece) in enumerate(form.pieces[:first]):
        if kind == "digit":
            if n == wholes[0]:
                out.append(("literal", str(whole) if whole or not top else ""))
        else:
            out.append((kind, piece))
    if top or not wholes:
        out.append(("literal", str(top).rjust(wide, "\u2007")))
        out.append(("literal", "/" + str(bottom).ljust(len(after), "\u2007")))
    else:
        out.append(("literal", "\u2007" * (wide + 1 + len(after))))
    return out + form.pieces[end:]


def moment(value: float, form: Section, epoch1904: bool) -> list[Piece]:
    """A day count as a date and a time."""
    if value < 0 or value >= 2_958_466:
        return [("literal", TOO_WIDE)]
    finest = max((len(text) - 1 for kind, text in form.pieces if kind == "part"), default=0)
    unit = 86_400 * 10 ** min(finest, 3)
    counted = any(kind in ("date", "elapsed") and text[0] == "s" for kind, text in form.pieces)
    # Seconds that are shown are rounded; minutes and hours are the ones that have begun.
    ticks = math.floor(value * unit + (0.5 if counted else 0.001))
    whole, left = divmod(ticks, unit)
    seconds, part = divmod(left, unit // 86_400)
    day = serial_date(whole, epoch1904)
    # Excel's calendar has a day 0, and the leap day 1900 never had.
    odd = None if epoch1904 or whole not in (0, 60) else ((1, 0) if whole == 0 else (2, 29))
    month, number = odd or (day.month, day.day)
    year = 1900 if odd else day.year
    hour, minute, second = seconds // 3600, seconds // 60 % 60, seconds % 60
    twelve = hour % 12 or 12
    weekday = DAYS[(whole + (4 if epoch1904 else 5)) % 7]
    out: list[Piece] = []
    for kind, text in form.pieces:
        written = text
        wide = len(text)
        if kind == "date":
            letter = text[0]
            if letter in "ye":
                written = f"{year % 100:02d}" if letter == "y" and wide < 3 else str(year)
            elif letter == "m":
                name = MONTHS[month - 1]
                written = str(month).zfill(wide) if wide < 3 else name
                written = name[:3] if wide == 3 else name[0] if wide == 5 else written
            elif letter == "d":
                written = str(number).zfill(wide) if wide < 3 else weekday
                written = weekday[:3] if wide == 3 else written
            elif letter == "h":
                written = str(twelve if form.noon else hour).zfill(min(wide, 2))
            elif letter == "M":
                written = str(minute).zfill(wide)
            elif letter == "s":
                written = str(second).zfill(min(wide, 2))
            else:  # The name of an era: other calendars have them.
                written = ""
        elif kind == "elapsed":
            total = whole * 86_400 + seconds
            each = {"h": 3600, "m": 60, "s": 1}[text[0]]
            written = str(total // each).zfill(wide)
        elif kind == "noon":
            late = hour >= 12
            written = ("PM" if late else "AM") if wide > 3 else ("P" if late else "A")
        elif kind == "part":
            written = "." + str(part).zfill(min(finest, 3)).ljust(wide - 1, "0")[: wide - 1]
        out.append((kind if kind in ("pad", "fill") else "literal", written))
    return out


def serial_date(value: float, epoch1904: bool) -> datetime:
    base = datetime(1904, 1, 1) if epoch1904 else datetime(1899, 12, 30)
    if not epoch1904 and 0 < value < 60:
        base = datetime(1899, 12, 31)
    return base + timedelta(days=value)


def is_date_format(code: str) -> bool:
    return read(code)[0].kind == "date"


def is_percent(code: str) -> bool:
    return read(code)[0].percent

"""What a voice should say for a line of an answer.

Ollama's voice model spells out prices, numbers, symbols, addresses and most abbreviations
itself. What it can't know, or reads badly, is put into words here: dates in digits, units,
dashes and arrows, file names, long web addresses, and how the user's own acronyms sound.
"""

from __future__ import annotations

import re
from calendar import month_name
from urllib.parse import urlsplit

from ..office import terms

UNITS = {
    "KB": "kilobyte",
    "MB": "megabyte",
    "GB": "gigabyte",
    "TB": "terabyte",
    "PB": "petabyte",
    "ms": "millisecond",
    "sec": "second",
    "secs": "second",
    "min": "minute",
    "mins": "minute",
    "hr": "hour",
    "hrs": "hour",
    "km": "kilometer",
    "cm": "centimeter",
    "mm": "millimeter",
    "kg": "kilogram",
    "lb": "pound",
    "lbs": "pound",
    "oz": "ounce",
    "mi": "mile",
    "kWh": "kilowatt hour",
}
SHORT = {
    "e.g.": "for example",
    "i.e.": "that is",
    "etc.": "et cetera",
    "vs": "versus",
    "incl.": "including",
    "a.m.": "AM",
    "p.m.": "PM",
}
UNIT = re.compile(r"(?<![\w.])(\d[\d,.]*)[ \u00a0]?(" + "|".join(map(re.escape, UNITS)) + r")\b")
ABBREVIATION = re.compile(r"(?<![\w.])(" + "|".join(map(re.escape, SHORT)) + r")(?!\w)")
ISO = re.compile(r"\b((?:19|20)\d\d)-(\d\d)-(\d\d)(?:T[\d:.]+Z?)?\b")
# Month first, as in the US. Without a year only a day that can't be a month is a date: 3/4
# is more often a fraction.
NUMERIC = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d\d))?(?![\d/])")
ADDRESS = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"“”]+")
MARK = re.compile(r"\s*\[\d{1,3}(?:\s*[,–-]\s*\d{1,3})*\]")  # A source's number.
ASIDE = re.compile(r"\s*\(([^()]*)\)\s*")
ON_THE_HOUR = re.compile(r"\b(\d{1,2}):00(?=\s?[AP]\.?M)", re.I)
FILE = re.compile(r"\b[\w-]+\.(docx|xlsx|pptx|pdf|csv|md|txt|json|png|jpg|m4a|mp3)\b", re.I)


def _date(year: str | None, month: int, day: int) -> str | None:
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{month_name[month]} {day}" + (f", {year}" if year else "")


def _iso(found: re.Match[str]) -> str:
    return _date(found[1], int(found[2]), int(found[3])) or found[0]


def _numeric(found: re.Match[str]) -> str:
    month, day, year = int(found[1]), int(found[2]), found[3]
    if year is None and day < 13:
        return found[0]
    return _date(f"20{year}" if year and len(year) == 2 else year, month, day) or found[0]


def _site(found: re.Match[str]) -> str:
    """A long address is only its site; the page is on the screen."""
    address = found[0].rstrip(".,;:!?'")
    end = found[0][len(address) :]
    host = urlsplit(address if "//" in address else "//" + address).hostname or ""
    return (host.removeprefix("www.") or address) + end


def _aside(found: re.Match[str]) -> str:
    """(In brackets) is said between two small pauses."""
    after = found.string[found.end() : found.end() + 1]
    before = found.string[: found.start()].rstrip()[-1:]
    start = "" if not before or before in ",;:.!?" else ","
    end = "" if not after or after in ",;:.!?" else ","
    return f"{start} {found[1].strip(' ,')}{end} " if found[1].strip() else " "


def _unit(found: re.Match[str]) -> str:
    word = UNITS[found[2]]
    return f"{found[1]} {word}" + ("" if found[1] == "1" else "s")


def sounds(raw: str) -> dict[str, str]:
    """How the acronyms on the user's own list sound. The list says how a transcript hears a
    name (heard as "seed bank"): for a word of capitals that is how it's said."""
    found = {}
    for entry in terms.parse(raw):
        name = entry.name.split(" = ")[0].strip()
        letters = re.sub(r"[^A-Za-z]", "", name)
        if len(letters) < 3 or not letters.isupper() or not re.fullmatch(r"[\w-]+", name):
            continue
        for heard in terms.QUOTED.findall(entry.line):
            if heard.strip().casefold() != name.casefold():
                found[name] = heard.strip()
                break
    return found


def spoken(text: str, said: dict[str, str] | None = None) -> str:
    """The line in words a voice reads well."""
    text = MARK.sub("", ADDRESS.sub(_site, text))
    for name, sound in (said or {}).items():
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", lambda _, to=sound: to, text)  # type: ignore[misc]
    text = ISO.sub(_iso, text.replace("_", " ") if "_" in text else text)
    text = NUMERIC.sub(_numeric, text)
    text = FILE.sub(lambda found: found[0].rsplit(".", 1)[0], text)
    text = ON_THE_HOUR.sub(r"\1", text)
    text = UNIT.sub(_unit, text)
    text = ABBREVIATION.sub(lambda found: SHORT[found[1]], text)
    # From one amount to another, or one thing after another.
    text = re.sub(r"(?<=[\d%)])\s*(?:→|➜|➡|->)\s*(?=[$€£]?\d)", " to ", text)
    text = re.sub(r"(?<=\d)\s*–\s*(?=[$€£]?\d)", " to ", text)
    text = re.sub(r"\s*(?:→|➜|➡|=>|->)\s*", ", then ", text)
    text = re.sub(r"\s*—\s*|\s+(?:–|--?)\s+", ", ", text)
    text = re.sub(r"(?:\babout\s*)?~(?=[$€£\d])", "about ", text)
    text = re.sub(r"\s*·\s*|\s*\|\s*", ", ", text)
    text = ASIDE.sub(_aside, text)
    text = re.sub(r"\s+", " ", re.sub(r"(?:,\s*){2,}", ", ", text))
    return re.sub(r"\s+(?=[,;:.!?](?:\s|$))", "", text).strip(" ,")

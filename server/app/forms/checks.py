"""Checks on drafted form values that don't trust the model (SPEC §F10).

Each drafted value gets at most one short reason to look again, shown on the review card:
its shape is wrong for the field (an amount that doesn't parse; an SSN, EIN or ZIP code
with the wrong digits; an email address without an @), it has no source, or its digits
aren't in the file it cites, or anywhere the model was given. A reason never changes or
blocks a value: the user decides on the card.
"""

import re
from decimal import Decimal, InvalidOperation
from html import unescape
from pathlib import PurePath
from typing import Any

SOURCE_LIMIT = 2_000_000  # Characters of each file searched.
BLOCK = re.compile(r'<(file|image_text|transcript) name="([^"]*)"[^>]*>(.*?)</\1>', re.S)
SSN = re.compile(r"\b(?:ssn|social security (?:number|no\b|#))", re.I)
EIN = re.compile(r"\b(?:ein|employer identification)\b", re.I)
TIN = re.compile(r"\b(?:tin|taxpayer identification|identifying number)\b", re.I)
ZIP = re.compile(r"\bzip\b", re.I)
PLACE = re.compile(r"\b(?:city|town|state|province|country|address)\b", re.I)  # "City, state, ZIP"
EMAIL = re.compile(r"\be-?mail\b", re.I)
AMOUNT = re.compile(
    r"\b(?:amounts?|wages?|salary|salaries|compensation|withheld|tips|dividends?|proceeds|"
    r"refund|dollars?|totals?|balance|payments?|paid|owed?|costs?)\b|\$",
    re.I,
)
NOT_AMOUNT = re.compile(
    r"\b(?:name|method|type|date|number of|preparer|address|description|code|year|period|"
    r"percent(?:age)?|rate)\b|%",
    re.I,
)
SHAPES = {
    "ssn": (re.compile(r"\d{3}-?\d{2}-?\d{4}"), "an SSN has 9 digits"),
    "ein": (re.compile(r"\d{2}-?\d{7}"), "an EIN has 9 digits"),
    "tin": (re.compile(r"\d{3}-?\d{2}-?\d{4}|\d{2}-?\d{7}"), "a TIN has 9 digits"),
    "zip": (re.compile(r"\d{5}(?:-\d{4})?"), "a ZIP code has 5 digits, or 5 and 4"),
    "email": (re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+"), "not an email address"),
}
# $1,234.56, -40, (1,234.50), 12%, 1200.00: what a person writes for an amount.
MONEY = re.compile(r"\(?[-−]?\s*\$?\s*[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*%?\)?")
DATE = re.compile(
    r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b|"
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{4}\b",
    re.I,
)
WORKED_OUT = re.compile(
    r"\b(?:calculat\w*|sum|added|adding|total of|minus|subtract\w*|worked out|computed)\b", re.I
)


def kind_of(words: str) -> str:
    """What a field holds, from its label, printed words and name: "" when it could be
    anything. Cautious on purpose: "Social security wages" is an amount, not an SSN, and
    "City, state and ZIP code" is not a ZIP code."""
    if SSN.search(words):
        return "ssn"
    if EIN.search(words):
        return "ein"
    if TIN.search(words):
        return "tin"
    if ZIP.search(words) and not PLACE.search(words):
        return "zip"
    if EMAIL.search(words) and "phone" not in words.lower():
        return "email"
    if AMOUNT.search(words) and not NOT_AMOUNT.search(words):
        return "amount"
    return ""


def amount(text: str) -> Decimal | None:
    """The number an amount means, sign included; None when it isn't a plain amount."""
    text = text.strip()
    if not text or not MONEY.fullmatch(text):
        return None
    try:
        value = Decimal(re.sub(r"[^\d.]", "", text))
    except InvalidOperation:
        return None
    return -value if text.startswith("(") or "-" in text or "−" in text else value


def shape(kind: str, value: str) -> str:
    if kind == "amount":
        return "" if amount(value) is not None else "not a plain amount"
    if kind in SHAPES:
        pattern, reason = SHAPES[kind]
        return "" if pattern.fullmatch(value.strip()) else reason
    return ""


class Given:
    """What the model was given to draft from, searchable for a value's digits."""

    def __init__(self, texts: dict[str, str]) -> None:
        self.names = [name for name in texts if name]
        self.amounts: dict[str, set[Decimal]] = {}
        self.digits: dict[str, str] = {}
        for name, text in texts.items():
            text = text[:SOURCE_LIMIT]
            found = {amount(token) for token in MONEY.findall(text)}
            self.amounts[name] = {abs(a) for a in found if a is not None}
            # Each line's digits on their own line, so a match never runs across lines.
            self.digits[name] = "\n".join(re.sub(r"\D", "", line) for line in text.splitlines())

    def has(self, name: str, value: str, kind: str) -> bool:
        wanted = amount(value)
        if wanted is not None and (kind == "amount" or re.search(r"[$,.%]", value)):
            return abs(wanted) in self.amounts.get(name, set())
        return re.sub(r"\D", "", value) in self.digits.get(name, "")

    def cited(self, source: str) -> list[str]:
        """The files a source names, by file name or by name without its extension."""
        lowered = source.lower()
        return [
            name
            for name in self.names
            if name.lower() in lowered or PurePath(name).stem.lower() in lowered
        ]


def given(messages: list[Any], memory: list[str]) -> Given:
    """The text of each file the model was given, by name; "" holds the user's own words
    (their messages, outside any file) and remembered facts."""
    texts: dict[str, str] = {}
    words: list[str] = []
    for message in messages:
        if message.role != "user" or not isinstance(message.content, str):
            continue
        for match in BLOCK.finditer(message.content):
            name = unescape(match.group(2))
            texts[name] = texts.get(name, "") + "\n" + match.group(3)
        words.append(BLOCK.sub("\n", message.content))
    texts[""] = "\n".join([*words, *memory])
    return Given(texts)


def check(item: Any, value: str, source: str, known: Given) -> str:
    """At most one short reason to look at a drafted value again; "" when there's none."""
    if item.kind != "text":
        return "" if source.strip() else "no source given"
    kind = kind_of(" ".join([item.label, getattr(item, "caption", ""), item.name]))
    problem = shape(kind, value)
    if problem:
        return problem
    if not source.strip():
        return "no source given"
    # Short numbers ("2" dependents) and dates (written many ways) aren't looked for.
    if len(re.sub(r"\D", "", value)) < 3 or DATE.search(value):
        return ""
    cited = known.cited(source)
    if any(known.has(name, value, kind) for name in cited):
        return ""
    elsewhere = [name for name in ("", *known.names) if known.has(name, value, kind)]
    if cited:
        if not elsewhere:
            return f"not found in {cited[0]}"
        return f"found in {elsewhere[0] or 'your messages'}, not in {cited[0]}"
    if elsewhere:
        return ""
    if WORKED_OUT.search(source):
        return "worked out, not copied: check the arithmetic"
    return "not found in the files or messages it was drafted from"

"""Two versions of a line of text, word by word: what stayed, what went, what came. The editors
use it so a word keeps the look it had, and drafted changes so only what's new is marked."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from xml.etree import ElementTree as ET

# A price or a date is one word: "$1,250.00" changes as a whole.
TOKEN = re.compile(r"[$€£]?\d+(?:[.,:/-]\d+)*%?|\w+(?:['’]\w+)*|\s+|[^\w\s]", re.U)
Step = tuple[str, int, int, int, int]
Dressed = tuple[str, ET.Element | None, str]  # A character, its run's properties, its link.


def steps(old: str, new: str) -> list[Step]:
    """difflib's opcodes for the words of two texts, as places in their characters."""
    before, after = TOKEN.findall(old), TOKEN.findall(new)
    found = SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    left, right = [0], [0]
    for token in before:
        left.append(left[-1] + len(token))
    for token in after:
        right.append(right[-1] + len(token))
    return [(tag, left[a], left[b], right[c], right[d]) for tag, a, b, c, d in found]


def origins(old: str, new: str) -> list[int]:
    """For each character of `new`, the character of `old` whose look it takes: its own where
    it was there before, else that of the word it replaces or the one before it. Empty when
    there was nothing."""
    if not old:
        return []
    found: list[int] = []
    for tag, start, end, low, high in steps(old, new):
        if tag == "equal":
            found += range(start, end)
        elif tag == "replace":
            found += exchanged(old, start, end, new[low:high])
        else:
            found += [max(0, start - 1)] * (high - low)
    return found


def sort_of(token: str) -> str:
    return "" if not token.strip() else "number" if re.match(r"[$€£]?\d", token) else "word"


def exchanged(old: str, start: int, end: int, new: str) -> list[int]:
    """Where the words that take the place of others have their look from: a number from the
    number that was there, a word from the word. In "Casey $450" for "$400" the name has no word
    to follow, and looks like what's before it."""
    there: dict[str, list[tuple[int, int]]] = {"number": [], "word": []}
    for match in TOKEN.finditer(old[start:end]):
        if kind := sort_of(match[0]):
            there[kind].append((start + match.start(), start + match.end()))
    fresh = [(match[0], sort_of(match[0])) for match in TOKEN.finditer(new)]
    paired = any(kind and there[kind] for _, kind in fresh)
    found: list[int] = []
    count = {"number": 0, "word": 0}
    for token, kind in fresh:
        if kind and there[kind]:
            low, high = there[kind][min(count[kind], len(there[kind]) - 1)]
            count[kind] += 1
        elif kind and paired:
            low, high = (max(0, start - 1),) * 2
        else:  # Spaces go with the word before them.
            low, high = (found[-1],) * 2 if found else (start, end)
        found += [min(low + n, max(low, high - 1)) for n in range(len(token))]
    return found


def dressed(
    text: str, was: list[int], there: list[Dressed], key: str, plain: ET.Element | None
) -> list[tuple[str, ET.Element | None]]:
    """A run's text in pieces that look alike: each takes the properties its words had, or the
    `plain` ones when they come from another link or from nowhere."""
    out: list[tuple[str, ET.Element | None]] = []
    for index, char in enumerate(text):
        props = plain
        if index < len(was) and there[was[index]][2] == key:
            props = there[was[index]][1]
        if out and out[-1][1] is props:
            out[-1] = (out[-1][0] + char, props)
        else:
            out.append((char, props))
    return out

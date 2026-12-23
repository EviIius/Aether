"""Where the words of a PDF page stand, to the letter (SPEC §F10).

A form without fields is named by the words around its blanks, so their places have to be
right: this follows the page's own text operators, letter by letter, with the widths its fonts
declare. Words come back whole, however the file cut them up. Turned text is left out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

from pypdf import PageObject
from pypdf.generic import ContentStream, DictionaryObject

from .fields import Run

Matrix = tuple[float, float, float, float, float, float]
LETTERS = 60_000  # On one page.
DEEP = 6  # Drawings within drawings.
SAME: Matrix = (1, 0, 0, 1, 0, 0)
# Fonts whose letters are pictures, and those of them that are an empty square or circle.
SIGNS = re.compile(r"wingding|dingbat|webding", re.IGNORECASE)
BOLD = re.compile(r"bold|black|heavy|demi", re.IGNORECASE)
BOXES = {0x6D, 0x6F, 0x70, 0x71, 0x72, 0xA1, 0xA8}


def times(m: Matrix, n: Matrix) -> Matrix:
    return (
        m[0] * n[0] + m[1] * n[2],
        m[0] * n[1] + m[1] * n[3],
        m[2] * n[0] + m[3] * n[2],
        m[2] * n[1] + m[3] * n[3],
        m[4] * n[0] + m[5] * n[2] + n[4],
        m[4] * n[1] + m[5] * n[3] + n[5],
    )


@dataclass
class Pen:
    """The graphics and text state the text operators work on."""

    page: Matrix = SAME
    font: Any = None
    size: float = 0
    letter: float = 0  # Tc: added after each letter.
    space: float = 0  # Tw: added after each space.
    wide: float = 1  # Tz.
    leading: float = 0
    rise: float = 0
    hidden: bool = False  # Tr 3: a scanner's words, laid invisibly over its picture.


@dataclass
class Hand:
    fonts: dict[str, Any]
    line: Matrix = SAME
    text: Matrix = SAME
    letters: int = 0
    hidden: int = 0
    found: list[tuple[Run, bool]] = field(default_factory=list)  # And: a space came before.
    word: str = ""
    start: float = 0
    spaced: bool = True

    def move(self, x: float, y: float) -> None:
        self.line = times((1, 0, 0, 1, x, y), self.line)
        self.text = self.line

    def place(self, pen: Pen) -> tuple[float, float, float, bool]:
        """Where the next letter goes: x, y, its height, and whether it stands upright."""
        m = times(self.text, pen.page)
        tall = abs(pen.size) * (m[2] ** 2 + m[3] ** 2) ** 0.5
        level = abs(m[1]) <= 0.1 * abs(m[0]) and m[0] * pen.size > 0
        return m[4] + pen.rise * m[2], m[5] + pen.rise * m[3], tall, level

    def close(self, pen: Pen) -> None:
        if self.word:
            x, y, tall, _ = self.place(pen)
            bold = BOLD.search(pen.font.name) is not None
            self.found.append((Run(self.start, x, y, tall, self.word, bold), self.spaced))
            self.word, self.spaced = "", False

    def show(self, value: Any, pen: Pen) -> None:
        font = pen.font
        if font is None:
            return
        coded = isinstance(font.encoding, dict)
        signs = SIGNS.search(font.name) is not None
        if isinstance(value, bytes):
            raw = (
                [chr(byte) for byte in value]
                if coded
                else list(value.decode(font.encoding, "replace"))
            )
        else:
            raw = list(str(value))
        x, _, _, level = self.place(pen)
        self.start = x
        for code in raw:
            self.letters += 1
            self.hidden += pen.hidden
            known = font.encoding.get(ord(code), code) if coded else code
            letter = str(font.character_map.get(known, known))
            if signs and not code.isspace():
                letter = "\u25a1" if ord(code) & 0xFF in BOXES else "\u2022"
            space = code == font.space_char or letter.isspace()
            width = font.space_width if code == font.space_char else font.get_text_width(code)
            if space or not level:
                self.close(pen)
                self.spaced = True
            else:
                self.word += letter
            step = (width / 1000 * pen.size + pen.letter + (pen.space if code == " " else 0)) * (
                pen.wide
            )
            self.text = times((1, 0, 0, 1, step, 0), self.text)
            if not self.word:
                self.start = self.place(pen)[0]
        self.close(pen)


def fonts_of(resources: Any) -> dict[str, Any]:
    from pypdf.generic._font import Font  # noqa: PLC0415 - pinned in uv.lock

    found = {}
    fonts = resources.get("/Font") if isinstance(resources, DictionaryObject) else None
    fonts = fonts.get_object() if fonts is not None else None
    for name, font in (fonts or {}).items():
        font = font.get_object()
        if isinstance(font, DictionaryObject):
            try:
                found[str(name)] = Font.from_font_resource(font)
            except Exception:
                continue
    return found


def number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def draw(content: Any, resources: Any, pen: Pen, hand: Hand, pdf: Any, depth: int = 0) -> None:
    stack: list[Pen] = []
    for operands, operator in ContentStream(content, pdf, "bytes").operations:
        if hand.letters > LETTERS:
            return
        op = operator.decode("latin-1") if isinstance(operator, bytes) else str(operator)
        n = [number(v) for v in operands] if op in NUMBERS else []
        if op in NUMBERS and len(n) < NUMBERS[op]:
            continue
        match op:
            case "q":
                stack.append(replace(pen))
            case "Q":
                if stack:
                    pen = stack.pop()
            case "cm":
                pen.page = times((n[0], n[1], n[2], n[3], n[4], n[5]), pen.page)
            case "BT":
                hand.line = hand.text = SAME
            case "Tf":
                if len(operands) >= 2:
                    pen.font, pen.size = hand.fonts.get(str(operands[0])), number(operands[1])
            case "Td":
                hand.move(n[0], n[1])
            case "TD":
                pen.leading = -n[1]
                hand.move(n[0], n[1])
            case "Tm":
                hand.line = hand.text = (n[0], n[1], n[2], n[3], n[4], n[5])
            case "T*":
                hand.move(0, -pen.leading)
            case "Tc":
                pen.letter = n[0]
            case "Tw":
                pen.space = n[0]
            case "Tz":
                pen.wide = n[0] / 100
            case "TL":
                pen.leading = n[0]
            case "Ts":
                pen.rise = n[0]
            case "Tr":
                pen.hidden = n[0] == 3
            case "Tj" if operands:
                hand.show(operands[0], pen)
            case "'" if operands:
                hand.move(0, -pen.leading)
                hand.show(operands[0], pen)
            case '"' if len(operands) >= 3:
                pen.space, pen.letter = number(operands[0]), number(operands[1])
                hand.move(0, -pen.leading)
                hand.show(operands[2], pen)
            case "TJ" if operands and isinstance(operands[0], list):
                for part in operands[0]:
                    if isinstance(part, (int, float)):
                        step = -float(part) / 1000 * pen.size * pen.wide
                        hand.text = times((1, 0, 0, 1, step, 0), hand.text)
                    else:
                        hand.show(part, pen)
            case "Do" if operands and depth < DEEP:
                drawing = resources.get("/XObject") if resources else None
                drawing = drawing.get_object().get(str(operands[0])) if drawing else None
                drawing = drawing.get_object() if drawing is not None else None
                if drawing is None or drawing.get("/Subtype") != "/Form":
                    continue
                own = drawing.get("/Resources")
                own = own.get_object() if own is not None else resources
                at = [number(v) for v in drawing.get("/Matrix", SAME)]
                inner = replace(pen, page=times((*at[:6],), pen.page))  # type: ignore[arg-type]
                before = hand.fonts
                hand.fonts = {**before, **fonts_of(own)}
                draw(drawing, own, inner, hand, pdf, depth + 1)
                hand.fonts = before


NUMBERS = {"cm": 6, "Td": 2, "TD": 2, "Tm": 6}
NUMBERS |= dict.fromkeys(("Tc", "Tw", "Tz", "TL", "Ts", "Tr"), 1)


def words(page: PageObject) -> tuple[list[Run], bool]:
    """The page's words, lowest first (none when its text can't be followed), and whether
    they're what one sees rather than a hidden layer over a scan."""
    try:
        contents = page.get("/Contents")
        if contents is None:
            return [], True
        node: Any = page
        resources = None
        while resources is None and isinstance(node, DictionaryObject):  # Often inherited.
            resources = node.get("/Resources")
            node = node.get("/Parent")
            node = node.get_object() if node is not None else None
        resources = resources.get_object() if resources is not None else None
        hand = Hand(fonts_of(resources))
        draw(contents.get_object(), resources, Pen(), hand, page.pdf)
    except Exception:
        return [], True
    # Letters placed one by one, or moved closer together, are still one word.
    joined: list[Run] = []
    for run, apart in sorted(hand.found, key=lambda r: (round(r[0].y), r[0].x)):
        last = joined[-1] if joined else None
        if (
            last
            and not apart
            and abs(last.y - run.y) < 1
            and -0.25 * run.height < run.x - last.end < 0.13 * run.height
            and abs(last.height - run.height) < 0.3 * run.height
        ):
            end = max(last.end, run.end)
            joined[-1] = Run(last.x, end, last.y, last.height, last.text + run.text, last.bold)
        else:
            joined.append(run)
    return joined, hand.hidden * 2 <= hand.letters

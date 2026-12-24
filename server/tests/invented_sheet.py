"""Invented printed pages for the form tests: one description gives the PDF with its text and
lines, and the picture of it that macOS would draw. Nothing here is a real form.

Places are in points from the top left; a text's `y` is the line it stands on."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

Box = tuple[str, float, float, float, float]  # As Vision gives words: shares, from the top.
S = 2  # Pixels to a point.


@cache
def helvetica(bold: bool = False) -> Any:
    from pypdf.generic._font import Font

    return Font.from_font_resource(font(bold))


def font(bold: bool = False) -> DictionaryObject:
    names = {
        "/Type": "/Font",
        "/Subtype": "/Type1",
        "/BaseFont": "/Helvetica-Bold" if bold else "/Helvetica",
        "/Encoding": "/WinAnsiEncoding",
    }
    return DictionaryObject({NameObject(k): NameObject(v) for k, v in names.items()})


def width(text: str, size: float, bold: bool = False) -> float:
    return float(sum(helvetica(bold).get_text_width(c) for c in text)) * size / 1000


class Sheet:
    def __init__(self, wide: float = 612, tall: float = 792) -> None:
        self.wide, self.tall = wide, tall
        self.image = Image.new("L", (round(wide * S), round(tall * S)), 255)
        self.pen = ImageDraw.Draw(self.image)
        self.ops: list[str] = []
        self.words: list[tuple[str, float, float, float, float]] = []

    # What's printed ---------------------------------------------------------------------

    def text(self, x: float, y: float, words: str, size: float = 10, bold: bool = False) -> float:
        """Print a line of words, and say where it ends."""
        quoted = words.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        name = "/F2" if bold else "/F1"
        self.ops.append(f"BT {name} {size} Tf {x:.2f} {self.tall - y:.2f} Td ({quoted}) Tj ET")
        at = x
        for word in words.split(" "):
            wide = width(word, size, bold)
            if word:
                self.letters(word, at, y, wide, size)
                self.words.append((word, at, y - 0.78 * size, at + wide, y + 0.22 * size))
            at += wide + width(" ", size, bold)
        return x + width(words, size, bold)

    def letters(self, word: str, x: float, y: float, wide: float, size: float) -> None:
        path = Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf"
        letters = ImageFont.truetype(str(path), round(size * S))
        left, top, right, bottom = letters.getbbox(word, anchor="ls")
        drawn = Image.new("L", (max(1, round(right - left)), round(bottom - top) + 1), 255)
        ImageDraw.Draw(drawn).text((-left, -top), word, fill=0, font=letters, anchor="ls")
        drawn = drawn.resize((max(1, round(wide * S)), max(1, round(drawn.height * 0.95))))
        place = round(x * S), round(y * S + top * 0.95)
        shape = (*place, place[0] + drawn.width, place[1] + drawn.height)
        behind = self.image.crop(shape)
        self.image.paste(Image.fromarray(np.minimum(np.asarray(behind), np.asarray(drawn))), place)

    def line(self, x0: float, y: float, x1: float) -> None:
        self.ops.append(f"1 w {x0:.2f} {self.tall - y:.2f} m {x1:.2f} {self.tall - y:.2f} l S")
        self.pen.rectangle((x0 * S, y * S - 1, x1 * S, y * S), fill=0)

    def dots(self, x0: float, y: float, x1: float) -> None:
        self.ops.append(f"[1 2] 0 d 1 w {x0} {self.tall - y} m {x1} {self.tall - y} l S [] 0 d")
        for x in range(round(x0 * S), round(x1 * S), 6):
            self.pen.rectangle((x, y * S - 1, x + 1, y * S), fill=0)

    def box(self, x0: float, y0: float, x1: float, y1: float, shade: int = 255) -> None:
        up = self.tall - y1
        self.ops.append(f"{shade / 255:.3f} g {x0} {up} {x1 - x0} {y1 - y0} re B 0 g")
        self.pen.rectangle(
            (x0 * S, y0 * S, x1 * S, y1 * S),
            fill=shade if shade < 255 else None,
            outline=0,
            width=2,
        )

    def tint(self, x0: float, y0: float, x1: float, y1: float, shade: int = 238) -> None:
        """A light field without a border."""
        up = self.tall - y1
        self.ops.append(f"{shade / 255:.3f} g {x0} {up} {x1 - x0} {y1 - y0} re f 0 g")
        self.pen.rectangle((x0 * S, y0 * S, x1 * S, y1 * S), fill=shade)

    def square(self, x: float, y: float, size: float = 9) -> float:
        """A square to tick that stands on the line, and where the words after it start."""
        self.box(x, y - size + 1, x + size, y + 1)
        return x + size + 4

    def ring(self, x: float, y: float, size: float = 10) -> float:
        self.pen.ellipse(
            (x * S, (y - size + 1) * S, (x + size) * S, (y + 1) * S), outline=0, width=2
        )
        return x + size + 4

    def table(self, x: list[float], y: list[float], cells: list[list[str]]) -> None:
        for a, b, row in zip(y, y[1:], cells, strict=False):
            for left, right, words in zip(x, x[1:], row, strict=False):
                self.box(left, a, right, b)
                if words:
                    self.text(left + 4, a + 11, words, 9)

    # What's made of it ------------------------------------------------------------------

    def picture(self, tilt: float = 0, noise: float = 0) -> NDArray[np.uint8]:
        """The page as drawn, or as a scanner sees it: a little turned, and grainy."""
        image = self.image
        if tilt:
            image = image.rotate(tilt, Image.Resampling.BICUBIC, fillcolor=255)
        pixels = np.asarray(image)
        if noise:
            grain = np.random.default_rng(7).normal(0, noise, pixels.shape)
            pixels = np.clip(pixels * 0.86 + 25 + grain, 0, 255).astype(np.uint8)
        return pixels

    def seen(self, tilt: float = 0) -> list[Box]:
        """Its words as text recognition gives them."""
        turn = np.radians(tilt)
        found = []
        for word, x0, y0, x1, y1 in self.words:
            x, y = (x0 + x1) / 2 - self.wide / 2, (y0 + y1) / 2 - self.tall / 2
            dx = x * np.cos(turn) + y * np.sin(turn) - x
            dy = -x * np.sin(turn) + y * np.cos(turn) - y
            found.append(
                (
                    word,
                    (x0 + dx) / self.wide,
                    (y0 + dy) / self.tall,
                    (x1 - x0) / self.wide,
                    (y1 - y0) / self.tall,
                )
            )
        return found

    def add(self, writer: PdfWriter, scan: bool = False, rotate: int = 0) -> None:
        page = writer.add_blank_page(self.wide, self.tall)
        fonts = DictionaryObject({NameObject("/F1"): font(), NameObject("/F2"): font(True)})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        content = DecodedStreamObject()
        content.set_data(b"" if scan else "\n".join(self.ops).encode("cp1252"))
        page[NameObject("/Contents")] = writer._add_object(content)
        if rotate:
            page[NameObject("/Rotate")] = NumberObject(rotate)

    def pdf(self, path: Path, scan: bool = False) -> Path:
        """The page as a PDF: with its text and lines, or with nothing but a picture's place."""
        writer = PdfWriter()
        self.add(writer, scan)
        with path.open("wb") as output:
            writer.write(output)
        return path


def drawing(
    *sheets: Sheet, tilt: float = 0, noise: float = 0
) -> Callable[[Path, list[int]], Iterator[tuple[int, NDArray[np.uint8], Any]]]:
    """In place of macOS drawing a PDF's pages (forms/flat.py `drawn`)."""

    def drawn(path: Path, numbers: list[int]) -> Iterator[tuple[int, NDArray[np.uint8], Any]]:
        for number in numbers:
            sheet = sheets[number - 1]
            yield number, sheet.picture(tilt, noise), lambda sheet=sheet: sheet.seen(tilt)

    return drawn


def intake() -> Sheet:
    """A clinic's form with most things a printed form has."""
    s = Sheet()
    s.text(54, 60, "New Patient Form", 16, True)
    s.text(54, 80, "Welcome to Alder Street Clinic. Please print clearly.")
    s.text(54, 104, "PATIENT INFORMATION", 10, True)
    x = s.text(54, 126, "Last name:")
    s.line(x + 3, 128, 280)
    x = s.text(290, 126, "First name:")
    s.line(x + 3, 128, 540)
    x = s.text(54, 150, "Date of birth:")
    s.line(x + 3, 152, 190)
    x = s.text(200, 150, "Sex:")
    for word in ("Female", "Male"):
        x = s.text(s.square(x + 6, 150), 150, word)
    x = s.text(360, 150, "Phone:")
    s.line(x + 3, 152, 540)
    s.text(54, 190, "EMERGENCY CONTACT", 10, True)
    x = s.text(54, 212, "Name:")
    s.line(x + 3, 214, 280)
    x = s.text(290, 212, "Phone:")
    s.line(x + 3, 214, 540)
    x = s.text(54, 250, "Do you smoke? Yes")
    x = s.square(x + 4, 250)
    s.square(s.text(x, 250, "No") + 4, 250)
    s.text(54, 280, "Please describe any allergies:")
    for y in (302, 322, 342):
        s.line(54, y, 540)
    s.table(
        [54, 220, 360, 540],
        [360, 376, 394, 412],
        [["Medicine", "Dose", "How often"], ["", "", ""], ["", "", ""]],
    )
    s.line(54, 470, 300)
    s.text(54, 482, "Signature of patient", 8)
    s.line(330, 470, 460)
    s.text(330, 482, "Date", 8)
    return s


def membership() -> Sheet:
    """A tool library's form: squares before their words, and a small table."""
    s = Sheet()
    s.text(54, 60, "New Member Form", 16, True)
    s.text(54, 80, "Alder Street Tool Library. Please print clearly.")
    x = s.text(54, 110, "Last name:")
    s.line(x + 3, 112, 300)
    x = s.text(312, 110, "First name:")
    s.line(x + 3, 112, 558)
    x = s.text(54, 140, "Kind:") + 8
    for word in ("Single", "Family", "Student"):
        x = s.text(s.square(x, 140), 140, word) + 14
    x = s.text(54, 168, "Have you borrowed tools here before?") + 8
    for word in ("Yes", "No"):
        x = s.text(s.square(x, 168), 168, word) + 14
    s.table(
        [54, 300, 426, 558],
        [200, 216, 236, 256],
        [["Tool you need", "From", "Until"], ["", "", ""], ["", "", ""]],
    )
    s.line(54, 320, 320)
    s.text(54, 332, "Signature", 8)
    s.line(380, 320, 558)
    s.text(380, 332, "Date", 8)
    return s


def letter() -> Sheet:
    s = Sheet()
    s.text(54, 60, "Larch and Sons", 14, True)
    s.line(54, 70, 558)
    s.text(54, 100, "Dear Avery,")
    for n in range(8):
        s.text(54, 120 + 14 * n, "Your panels come on Tuesday; someone should be there to sign.")
    s.text(54, 260, "Date: December 3, 2026")
    s.text(54, 280, "Phone: 555 0142")
    s.text(54, 300, "Amount: $90.00")
    s.line(54, 730, 558)
    s.text(54, 742, "Larch and Sons, Page 1 of 1", 8)
    return s

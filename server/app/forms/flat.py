"""A printed or scanned form becomes one with fields (SPEC §F10).

Many forms are only drawn: a scan, a page printed from Word, a PDF without fields. `prepare`
looks at such a page as a picture (blanks.py finds where something is to be written,
captions.py what), and writes a copy of the PDF with a real, invisible field at every place.
From there it's a form like any other: its fields can be listed, drafted, reviewed, filled
and typed into. The original stays as it is. Places to sign get no field: he signs himself.

Pages are drawn by macOS (documents/ocr.py), which also reads the words of a scan; elsewhere
nothing is found, and a flat form stays a document. Runs only in a worker process.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from ..documents import ocr
from .blanks import PER_POINT, Blank, Word, look, turned
from .captions import Named, name
from .fields import MARK
from .picture import Gray, Rect
from .text import words

PAGES = 40  # The first of a document's pages that are considered.
LOOKED = 14  # Pages looked at, of those that read like a form.
IN_VAIN = 4  # After this many without a blank, the rest isn't looked at.
SECONDS = 25.0
FIELDS = 1500
USUAL = 792.0  # Points: the longer side of a page. A scan may call its pixels points.
RULED = "/AetherLines"  # On a field: how many printed lines it writes on.

# What a page to be filled in says. Any three of these, or places left open.
ASKS = re.compile(
    r"\b(name|date|address|phone|telephone|tel|fax|e-?mail|city|state|zip|postal|signature|sign|"
    r"signed|print|birth|age|sex|gender|number|no|amount|total|employer|company|title|position|"
    r"relationship|contact|yes|check|circle|initials?|comments?|describe|explain|reason|please|"
    r"applicant|account|department|other|naam|adresse|datum|unterschrift|telefon|nom|"
    r"pr[eé]nom|fecha|nombre|firma)\b",
    re.IGNORECASE,
)
OPEN = re.compile(r"_{4,}|(?:\. ?){8,}(?!\s*\d)|\u2026{3,}|\[[ _]{0,3}\]|[\u25a1\u2610\u25cb]")


def reads_like_a_form(text: str) -> bool:
    """Whether a page's words are worth a look at the page itself."""
    if len(OPEN.findall(text)) >= 2:
        return True
    found = {match.lower() for match in ASKS.findall(text)}
    asking = sum(line.rstrip().endswith((":", "?")) for line in text.splitlines())
    return len(found) + min(asking, 3) >= 3


def is_a_form(found: list[Named]) -> bool:
    """Whether what was found makes a form, not a report with an empty cell."""
    if len(found) < 3:
        return False
    asked = sum(
        n.blank.kind == "checkbox" or bool(n.blank.letters) or ASKS.search(n.label) is not None
        for n in found
    )
    return asked >= 3 or asked * 2 >= len(found)


def drawn(path: Path, numbers: list[int]) -> Iterator[tuple[int, Gray, Any]]:
    """Pages as pictures in shades of gray, with what reads their words again if need be."""
    for number, image in ocr.pdf_pages(path, numbers):  # pragma: no cover - needs macOS
        yield number, ocr.gray(image), lambda image=image: ocr.words(image)


def sized(gray: Gray, width: float) -> tuple[Gray, float]:
    """A page's picture at PER_POINT, and how many of its own points one of ours is: a scan
    may be 2,550 points wide, and its letters 40 tall."""
    height = gray.shape[0] * width / gray.shape[1]
    scale = max(width, height) / USUAL if max(width, height) > 1.6 * USUAL else 1.0
    target = round(width / scale * PER_POINT), round(height / scale * PER_POINT)
    if abs(target[0] - gray.shape[1]) > 2:
        from PIL import Image  # noqa: PLC0415 - rarely needed

        gray = np.asarray(Image.fromarray(gray).resize(target, Image.Resampling.LANCZOS))
    return gray, scale


def frame(page: PageObject) -> tuple[float, float, float, float]:
    box = page.cropbox
    return float(box.left), float(box.bottom), float(box.right), float(box.top)


def printed(page: PageObject, scale: float) -> tuple[list[Word], bool]:
    """The page's own words where the picture shows them, and whether they're what is drawn:
    a scanner's hidden words are only read from the picture."""
    left, _, _, top = frame(page)
    runs, visible = words(page)
    found = [
        Word(
            r.text,
            (r.x - left) / scale,
            (top - r.y - 0.78 * r.height) / scale,
            (r.end - left) / scale,
            (top - r.y + 0.22 * r.height) / scale,
            r.bold,
        )
        for r in runs
    ]
    return found, visible


def recognized(boxes: list[ocr.Box], width: float, height: float) -> list[Word]:
    """Words recognized in a picture, from shares of the page to points."""
    return [
        Word(text, x * width, y * height, (x + w) * width, (y + h) * height)
        for text, x, y, w, h in boxes
    ]


def prepare(
    source: Path, target: Path, texts: dict[int, str] | None = None, asked: bool = False
) -> int:
    """Write `target`, the PDF with a field at every blank, and say how many there are; 0 when
    it isn't a form (then nothing is written). `texts` are its pages' words if they're known
    already. When he `asked` for it, pages are looked at whatever their words, and a few
    blanks are enough."""
    reader = PdfReader(source)
    if reader.is_encrypted:
        return 0
    writer = PdfWriter(clone_from=reader)
    numbers = []
    for number, page in enumerate(writer.pages[:PAGES], 1):
        text = texts.get(number, "") if texts is not None else (page.extract_text() or "")
        if asked or reads_like_a_form(text):
            numbers.append(number)
    numbers = numbers[:LOOKED]
    if not numbers:
        return 0
    upright = source
    turned = [n for n in numbers if writer.pages[n - 1].rotation % 360]
    try:
        if turned:
            # A page that's turned when shown: turn what's on it instead, so a field's own
            # text stands upright too.
            for number in turned:
                writer.pages[number - 1].transfer_rotation_to_content()
            upright = target.with_name(target.name + ".upright")
            writer.write(upright)
        found = blanks_of(writer, upright, numbers, asked)
    finally:
        if upright != source:
            upright.unlink(missing_ok=True)
    if not found:
        return 0
    write(writer, found)
    with target.open("xb") as output:
        target.chmod(0o600)
        writer.write(output)
    return len(found)


def blanks_of(
    writer: PdfWriter, path: Path, numbers: list[int], asked: bool
) -> list[tuple[Named, Rect, float]]:
    """Every page's blanks, each with its place in the page's own points."""
    until = time.monotonic() + SECONDS
    found: list[tuple[Named, Rect, float]] = []
    in_vain = 0
    for number, gray, again in drawn(path, numbers):
        page = writer.pages[number - 1]
        left, bottom, right, top = frame(page)
        gray, scale = sized(gray, right - left)
        wide, tall = (right - left) / scale, (top - bottom) / scale
        text, exact = printed(page, scale)
        if not exact or not text:  # A scan: its words are read from the picture.
            text, exact = recognized(again(), wide, tall) or text, False
        layout = look(gray, text, exact)
        named = name(layout, number)
        if not is_a_form(named) and not (asked and named) and not (found and len(named) > 1):
            in_vain += 1
            if in_vain >= IN_VAIN and not found:
                break
            continue
        for one in named:
            # Found on the page made level; it goes where the page as it is has it.
            place = turned(placed(one.blank), -layout.tilt, (wide / 2, tall / 2))
            x0, y0, x1, y1 = (v * scale for v in place)
            found.append((one, (left + x0, top - y1, left + x1, top - y0), scale))
        if len(found) >= FIELDS or time.monotonic() > until:
            break
    return found[:FIELDS]


def placed(blank: Blank) -> Rect:
    """Where the field goes: within its blank, and in a tall box as one line of writing."""
    x0, y0, x1, y1 = blank.box
    if blank.kind == "checkbox":
        size = min(x1 - x0, y1 - y0)
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        return x - size / 2, y - size / 2, x + size / 2, y + size / 2
    if blank.lines == 1 and not blank.letters and y1 - y0 > 17:
        middle = (y0 + y1) / 2
        return x0, middle - 8, x1, middle + 8
    return x0, y0, x1, y1


# ------------------------------------------------------------------ the fields themselves


def plain(**keys: Any) -> DictionaryObject:
    return DictionaryObject({NameObject("/" + key): value for key, value in keys.items()})


def numbers_of(box: Rect) -> ArrayObject:
    return ArrayObject(FloatObject(round(v, 2)) for v in box)


def state(writer: PdfWriter, size: float, on: bool) -> Any:
    """A square to tick, empty or with a check mark."""
    stream = DecodedStreamObject()
    if on:
        points = [(0.18, 0.5), (0.4, 0.24), (0.84, 0.82)]
        path = " ".join(
            f"{x * size:.2f} {y * size:.2f} {'l' if n else 'm'}" for n, (x, y) in enumerate(points)
        )
        stream.set_data(f"q 0 G {max(0.8, size * 0.13):.2f} w 1 J 1 j {path} S Q".encode())
    stream.update(
        plain(
            Type=NameObject("/XObject"),
            Subtype=NameObject("/Form"),
            BBox=numbers_of((0, 0, size, size)),
            Resources=DictionaryObject(),
        )
    )
    return writer._add_object(stream)


def write(writer: PdfWriter, found: list[tuple[Named, Rect, float]]) -> None:
    """Add the fields to the pages and the document."""
    root = writer.root_object
    form = root.get("/AcroForm")
    form = form.get_object() if form is not None else None
    if not isinstance(form, DictionaryObject):
        form = DictionaryObject()
        root[NameObject("/AcroForm")] = writer._add_object(form)
    fields = form.get("/Fields")
    fields = fields.get_object() if fields is not None else None
    if not isinstance(fields, ArrayObject):
        fields = ArrayObject()
        form[NameObject("/Fields")] = fields
    helvetica = plain(
        Type=NameObject("/Font"),
        Subtype=NameObject("/Type1"),
        BaseFont=NameObject("/Helvetica"),
        Encoding=NameObject("/WinAnsiEncoding"),
    )
    signs = plain(
        Type=NameObject("/Font"),
        Subtype=NameObject("/Type1"),
        BaseFont=NameObject("/ZapfDingbats"),
    )
    form[NameObject("/DR")] = plain(
        Font=plain(Helv=writer._add_object(helvetica), ZaDb=writer._add_object(signs))
    )
    form[NameObject("/DA")] = TextStringObject("/Helv 0 Tf 0 g")
    form[NameObject("/NeedAppearances")] = BooleanObject(True)
    form[NameObject(MARK)] = BooleanObject(True)
    form.pop("/XFA", None)
    states: dict[tuple[float, bool], Any] = {}
    for n, (one, box, scale) in enumerate(found, 1):
        page, blank = writer.pages[one.page - 1], one.blank
        # The reader spaces what's typed by the number of lines (web/src/lib/pdfForm.ts).
        ruled = f"_l{blank.lines}" if blank.lines > 1 and not blank.cell else ""
        field = plain(
            Type=NameObject("/Annot"),
            Subtype=NameObject("/Widget"),
            T=TextStringObject(f"p{one.page}_{n}{ruled}"),
            TU=TextStringObject(one.label),
            Rect=numbers_of(box),
            F=NumberObject(4),
            P=page.indirect_reference,
        )
        if blank.kind == "checkbox":
            size = round(box[2] - box[0], 1)
            for on in (True, False):
                if (size, on) not in states:
                    states[size, on] = state(writer, size, on)
            field.update(
                plain(
                    FT=NameObject("/Btn"),
                    V=NameObject("/Off"),
                    AS=NameObject("/Off"),
                    DA=TextStringObject("/ZaDb 0 Tf 0 g"),
                    MK=plain(CA=TextStringObject("4")),
                    AP=plain(N=plain(Yes=states[size, True], Off=states[size, False])),
                )
            )
        else:
            flags, tall = 0, box[3] - box[1]
            size = 0.0  # As large as fits.
            if blank.letters:
                flags |= 1 << 24
                field[NameObject("/MaxLen")] = NumberObject(blank.letters)
            elif blank.lines > 1:
                flags |= 1 << 12
                size = 10.5 * scale if blank.cell else min(11 * scale, tall / blank.lines / 1.35)
                if not blank.cell:
                    field[NameObject(RULED)] = NumberObject(blank.lines)
            field.update(
                plain(
                    FT=NameObject("/Tx"),
                    Ff=NumberObject(flags),
                    DA=TextStringObject(f"/Helv {size:.4g} Tf 0 g"),
                )
            )
        reference = writer._add_object(field)
        fields.append(reference)
        notes = page.get("/Annots")
        notes = notes.get_object() if notes is not None else None
        if not isinstance(notes, ArrayObject):
            notes = ArrayObject()
            page[NameObject("/Annots")] = notes
        notes.append(reference)

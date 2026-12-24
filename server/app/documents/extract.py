"""Text only: PDFs with page markers, Word paragraphs/tables in document order, workbooks
sheet by sheet and decks slide by slide."""

import time
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from pypdf import PdfReader

from ..errors import AppError
from ..files.ooxml import WHY, closed
from ..forms import fields as forms
from . import ocr
from .kinds import MACROS

UPLOAD_LIMIT = 50 * 1024**2
PAGE_LIMIT = 1500
TEXT_LIMIT = 2_000_000
XML_LIMIT = 16 * 1024**2
EXPANDED_LIMIT = 64 * 1024**2
ENTRY_LIMIT = 2048
ERRORS = {
    "document_no_text": "This PDF has no selectable text, and no text could be recognized in it.",
    "document_unseen": "This PDF is a scan, and the Mac's text recognition didn't work just now. "
    "Try again in a minute.",
    **WHY,
    "document_unreadable": "Couldn't read this file. It may be damaged.",
    "document_too_large": "Documents can be up to 50 MB and 1,500 pages.",
    "document_timeout": "This document took too long to read.",
}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


OCR_PAGES = 50  # Scanned pages read with text recognition, per document.
OCR_SECONDS = 60  # Recognition stops after this long; later scanned pages keep no text.
PHOTOS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif"}


@dataclass
class Extracted:
    text: str
    pages: int | None
    chars: int
    form_fields: int = 0  # Fillable fields; a PDF with any keeps its original for filling.
    recognized_pages: int = 0  # Pages read with text recognition (scans, not text layers).
    found_fields: bool = False  # Its fields were found by looking at its pages (forms/flat).


def error(code: str) -> AppError:
    return AppError(code, ERRORS[code], 413 if code == "document_too_large" else 422)


def bounded(parts: list[str], value: str, count: int) -> int:
    count += len(value)
    if count > TEXT_LIMIT:
        raise error("document_too_large")
    parts.append(value)
    return count


def paragraph(node: ET.Element) -> str:
    parts: list[str] = []

    def visit(element: ET.Element) -> None:
        if element.tag in (W + "del", W + "moveFrom"):
            return
        if element.tag == W + "t":
            parts.append(element.text or "")
        elif element.tag == W + "tab":
            parts.append("\t")
        elif element.tag in (W + "br", W + "cr"):
            parts.append("\n")
        else:
            for child in element:
                visit(child)

    visit(node)
    return "".join(parts)


def cell_paragraphs(node: ET.Element) -> list[str]:
    if node.tag in (W + "del", W + "moveFrom"):
        return []
    if node.tag == W + "p":
        return [paragraph(node)]
    return [text for child in node for text in cell_paragraphs(child)]


def word(path: Path) -> Extracted:
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > ENTRY_LIMIT or sum(e.file_size for e in entries) > EXPANDED_LIMIT:
            raise error("document_too_large")
        info = archive.getinfo("word/document.xml")
        if info.file_size > XML_LIMIT:
            raise error("document_too_large")
        with archive.open(info) as source:
            xml = source.read(XML_LIMIT + 1)
        if len(xml) > XML_LIMIT:
            raise error("document_too_large")
        # Word document XML never needs a DTD or custom entities.
        if b"<!DOCTYPE" in xml.replace(b"\x00", b"") or b"<!ENTITY" in xml.replace(b"\x00", b""):
            raise error("document_unreadable")
        root = ET.fromstring(xml)
    body = root.find(W + "body")
    if body is None:
        raise error("document_unreadable")
    parts: list[str] = []
    count = 0

    def blocks(node: ET.Element) -> None:
        nonlocal count
        for child in node:
            if child.tag == W + "p":
                count = bounded(parts, paragraph(child) + "\n", count)
            elif child.tag == W + "tbl":
                for row in child.findall(W + "tr"):
                    cells = ["\n".join(cell_paragraphs(cell)) for cell in row.findall(W + "tc")]
                    count = bounded(parts, "\t".join(cells) + "\n", count)
            elif child.tag not in (W + "del", W + "moveFrom", W + "sectPr"):
                blocks(child)

    blocks(body)
    text = "".join(parts).rstrip("\n")
    if not text.strip():
        raise error("document_unreadable")
    return Extracted(text, None, len(text))


def seen_text(path: Path, pages: list[int]) -> dict[int, str] | None:
    """What text recognition reads on these pages; None when it doesn't work at all. The
    document's other pages still count then."""
    try:
        found = ocr.pdf_text(path, pages, time.monotonic() + OCR_SECONDS)
    except Exception:
        return None
    return {n: t for n, t in found.items() if t.strip()}


def with_fields(path: Path) -> Path:
    """Where a printed form's copy with fields is written, beside the file itself."""
    return path.with_name(path.name + ".form")


def fields_found(path: Path, texts: dict[int, str]) -> int:
    """Look for the blanks of a PDF without fields; its copy with fields stands beside it."""
    from ..forms import flat  # noqa: PLC0415 - loads numpy, for a printed form only

    try:
        return flat.prepare(path, with_fields(path), texts)
    except Exception:
        with_fields(path).unlink(missing_ok=True)
        return 0  # It stays a document.


def pdf(path: Path, fillable: bool = False) -> Extracted:
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise error("document_encrypted")
    pages = len(reader.pages)
    if pages > PAGE_LIMIT:
        raise error("document_too_large")
    texts: dict[int, str] = {}
    for number, page in enumerate(reader.pages, 1):
        stream = page.get_contents()
        if stream is not None and len(stream.get_data()) > XML_LIMIT:
            raise error("document_too_large")
        texts[number] = page.extract_text() or ""
    # Pages with no text layer are scans: read them with text recognition where it exists.
    thin = [n for n, t in texts.items() if sum(not c.isspace() for c in t) < 20]
    seen = seen_text(path, thin[:OCR_PAGES]) if thin and ocr.available() else {}
    found = seen or {}
    texts.update(found)
    parts: list[str] = []
    count = 0
    for number, text in texts.items():
        marker = f"[Page {number} · recognized text]" if number in found else f"[Page {number}]"
        count = bounded(parts, f"\n\n{marker}\n" + text, count)
    try:
        form_fields = len(forms.read(reader))
    except Exception:
        form_fields = 0  # A damaged form layer still leaves the text readable.
    printed = 0 if form_fields or not fillable or not ocr.available() else fields_found(path, texts)
    form_fields = form_fields or printed
    selectable = sum(sum(not c.isspace() for c in t) for t in texts.values())
    if not pages or selectable / pages < 20:
        if not form_fields:
            raise error("document_no_text" if seen is not None else "document_unseen")
        # A fillable form drawn as an image: its fields still carry the questions.
        parts.append(
            f"\n\n[A fillable form with {form_fields} fields; its printed text isn't selectable.]"
        )
    text = "".join(parts)
    return Extracted(text, pages, len(text), form_fields, len(found), printed > 0)


def photo(path: Path) -> Extracted:
    """The text in a photo or screenshot, for the model to read beside the image."""
    if not ocr.available():
        raise error("document_unreadable")
    text = ocr.photo_text(path)[:TEXT_LIMIT]
    if not text.strip():
        raise error("document_no_text")
    return Extracted(text, None, len(text))


def workbook(path: Path) -> Extracted:
    """A workbook's cells as the model reads them: each sheet, then its rows, the cells as
    Excel shows them, separated by tabs (formulas as they were last worked out), and the notes
    on its cells."""
    from ..files.formula import letters
    from ..files.sheet import Workbook

    model = Workbook(path.read_bytes()).model(bare=True)
    parts: list[str] = []
    count = 0
    for sheet in model["sheets"]:
        if sheet["hidden"]:
            continue
        count = bounded(parts, f"## Sheet: {sheet['name']}\n", count)
        rows: dict[int, dict[int, str]] = {}
        for r, c, shown, *_ in sheet["cells"]:
            if shown != "":
                rows.setdefault(r, {})[c] = str(shown)
        for r in sorted(rows):
            width = max(rows[r]) + 1
            line = "\t".join(rows[r].get(c, "") for c in range(width))
            count = bounded(parts, line + "\n", count)
        if sheet["truncated"]:
            count = bounded(parts, "(More rows or columns than shown here.)\n", count)
        for r, c, said in sheet.get("notes", ()):
            words = " / ".join(f"{who}: {text}" if who else text for text, who in said)
            note = f"(Note on {letters(c)}{r + 1}: {' '.join(words.split())})\n"
            count = bounded(parts, note, count)
        count = bounded(parts, "\n", count)
    text = "".join(parts).strip()
    if not text:
        raise error("document_no_text")
    return Extracted(text, len(model["sheets"]), len(text))


def deck(path: Path) -> Extracted:
    """A deck's text: what each slide says, tables included, then its speaker notes."""
    from ..files.slide_model import told
    from ..files.slides import Deck

    model = Deck(path.read_bytes()).model()
    parts: list[str] = []
    count = 0
    for slide in model["slides"]:
        count = bounded(parts, f"--- Slide {slide['index'] + 1} ---\n", count)
        for line in told(slide):
            count = bounded(parts, line + "\n", count)
        if slide.get("notes"):
            count = bounded(parts, f"Notes: {slide['notes']}\n", count)
        count = bounded(parts, "\n", count)
    text = "".join(parts).strip()
    if not text:
        raise error("document_no_text")
    return Extracted(text, len(model["slides"]), len(text))


def extract(path: Path, suffix: str, fillable: bool = False) -> Extracted:
    """The words of a document. A PDF that may be filled in is also looked at for blanks."""
    suffix = MACROS.get(suffix, suffix)
    try:
        if path.stat().st_size > UPLOAD_LIMIT:
            raise error("document_too_large")
        if suffix == ".pdf":
            return pdf(path, fillable)
        if suffix == ".docx":
            return word(path)
        if suffix == ".xlsx":
            return workbook(path)
        if suffix == ".pptx":
            return deck(path)
        if suffix in PHOTOS:
            return photo(path)
        raise error("document_unreadable")
    except AppError:
        raise
    except BadZipFile:
        raise closed(path.read_bytes()) or error("document_unreadable") from None
    except Exception:
        # Parser exceptions can contain private filenames or document contents.
        raise error("document_unreadable") from None

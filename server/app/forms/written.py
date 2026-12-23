"""How values look in the fields Aether put on a printed form (SPEC §F10).

A form made to be filled on paper has lines at its own distance and boxes for single letters.
Values are written as one would: standing on the line, one letter in each box, a long text
going on in the next line, smaller when it wouldn't fit.
"""

from __future__ import annotations

from typing import Any

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
)

FOOT = 0.22  # What hangs below the line, as a share of the letters' size.
LARGE, SMALL = 12.0, 4.0


def fonts(form: DictionaryObject) -> Any:
    resources: Any = form["/DR"]
    return resources.get_object()["/Font"].get_object()


def widths(form: DictionaryObject) -> Any:
    """The width of a text in the form's own font, at size 1."""
    from pypdf.generic._font import Font  # noqa: PLC0415 - pinned in uv.lock

    font = Font.from_font_resource(fonts(form)["/Helv"].get_object())
    return lambda text: sum(font.get_text_width(c) for c in text) / 1000


def wrapped(text: str, wide: float, size: float, width: Any) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            longer = f"{line} {word}".strip()
            if line and width(longer) * size > wide:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
    return lines


def quoted(text: str) -> bytes:
    raw = text.encode("cp1252", "replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def content(
    text: str, wide: float, tall: float, width: Any, letters: int, lines: int, ruled: bool
) -> bytes:
    """The drawing of a value in a field of that size."""
    placed: list[tuple[float, float, str]]
    if letters:
        cell = wide / letters
        size = min(LARGE * 1.1, tall / 1.35, cell / 0.75)
        base = (tall - 0.72 * size) / 2
        placed = [
            ((n + 0.5) * cell - width(c) * size / 2, base, c) for n, c in enumerate(text[:letters])
        ]
    elif lines > 1:
        step = tall / lines
        size = min(LARGE, step / 1.35) if ruled else LARGE - 1.5
        while True:
            told = wrapped(text, wide - 4, size, width)
            space = step if ruled else 1.25 * size
            if len(told) * space <= tall + 0.1 or size <= SMALL:
                break
            size -= 0.5
        first = tall - step + 0.3 * size if ruled else tall - 1.05 * size
        placed = [(2, first - n * space, line) for n, line in enumerate(told)]
    else:
        text = " ".join(text.split())
        size = min(LARGE, tall / 1.3, (wide - 3) / max(0.1, width(text)))
        size = max(SMALL, size)
        placed = [(2, max(FOOT * size + 0.4, (tall - 0.72 * size) / 2), text)]
    shown = b"".join(
        f"1 0 0 1 {x:.2f} {y:.2f} Tm (".encode() + quoted(line) + b") Tj "
        for x, y, line in placed
        if line
    )
    return (
        f"/Tx BMC q 0 0 {wide:.2f} {tall:.2f} re W n BT 0 g /Helv {size:.2f} Tf ".encode()
        + shown
        + b"ET Q EMC"
    )


def draw(writer: PdfWriter, form: DictionaryObject, widget: DictionaryObject, value: str) -> None:
    """Give a field the drawing of its value."""
    box: Any = widget["/Rect"]
    x0, y0, x1, y1 = (float(v) for v in box.get_object())
    lines = int(widget.get("/AetherLines", 0) or 0)
    many = bool(int(widget.get("/Ff", 0) or 0) & 1 << 12)
    stream = DecodedStreamObject()
    stream.set_data(
        content(
            value,
            x1 - x0,
            y1 - y0,
            widths(form),
            int(widget.get("/MaxLen", 0) or 0),
            lines or (2 if many else 1),
            bool(lines),
        )
    )
    stream.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject(FloatObject(v) for v in (0, 0, x1 - x0, y1 - y0)),
            NameObject("/Resources"): DictionaryObject({NameObject("/Font"): fonts(form)}),
        }
    )
    widget[NameObject("/AP")] = DictionaryObject({NameObject("/N"): writer._add_object(stream)})

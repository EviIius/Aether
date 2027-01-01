"""Invented fonts, with a square for every letter."""

from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

LETTERS = [*range(0x20, 0x7F)]


def font(family: str, style: str = "Regular", wide: int = 500, of: str = "") -> bytes:
    """One as Word knows it, by its family and one of the four styles."""
    from io import BytesIO

    names = [".notdef", *(f"u{letter:04X}" for letter in LETTERS)]
    pen = TTGlyphPen(None)
    for step, at in enumerate(((50, 0), (50, 700), (450, 700), (450, 0))):
        (pen.lineTo if step else pen.moveTo)(at)
    pen.closePath()
    square = pen.glyph()
    made = FontBuilder(1000, isTTF=True)
    made.setupGlyphOrder(names)
    made.setupCharacterMap(dict(zip(LETTERS, names[1:], strict=True)))
    made.setupGlyf(dict.fromkeys(names, square))
    made.setupHorizontalMetrics(dict.fromkeys(names, (wide, 50)))
    made.setupHorizontalHeader(ascent=800, descent=-200)
    about = {"familyName": family, "styleName": style, "psName": f"{family}-{style}"}
    if of:
        about["typographicFamily"] = of
    made.setupNameTable(
        {key: value.replace(" ", "") if key == "psName" else value for key, value in about.items()}
    )
    made.setupOS2()
    made.setupPost()
    out = BytesIO()
    made.save(out)
    return out.getvalue()


def put_fonts(folder: Path) -> None:
    """A family with its bold, and a kind of it that Word has under a name of its own."""
    (folder / "More").mkdir(parents=True)
    (folder / "Larch Sans.ttf").write_bytes(font("Larch Sans"))
    (folder / "Larch Sans Bold.ttf").write_bytes(font("Larch Sans", "Bold"))
    light = font("Larch Sans Light", of="Larch Sans")
    (folder / "More" / "Larch Sans Light.ttf").write_bytes(light)
    (folder / "More" / ".Hidden.ttf").write_bytes(font(".Larch System"))
    (folder / "broken.ttf").write_bytes(b"not a font")

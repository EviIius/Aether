"""The fonts the full editors are given (SPEC §F28).

An editor in a page has only the fonts it brought along, and Word, Excel and PowerPoint files are
set in others. So the free twins of Office's are handed to it, whose letters are exactly as wide:
Carlito for Calibri, Caladea for Cambria, and Liberation for Arial, Times New Roman and Courier
New. Lines and pages end where they do in Office. Each editor takes them another way:

- `files`: WordCraft takes fonts as files that are opened in it. It knows the twins, and says so.
- `add`: DeckCraft has a command for it. It doesn't know them, and would say of every presentation
  that its font is missing: so they're given under the names of those they stand for.
- `own`: GridCraft draws every cell in the one font it has in it, which is a good deal wider than
  Calibri, and numbers don't fit their columns. Carlito, cut to the same letters, takes its place
  (frame.js puts it there)."""

from __future__ import annotations

import io
import json
import logging
import shutil
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

from .apps import PINNED, Craft, Large

log = logging.getLogger(__name__)
# Latin, Greek and Cyrillic, and the signs that are used with them.
LETTERS = [*range(0x20, 0x530), *range(0x1E00, 0x2000), *range(0x2010, 0x2070), 0x20AC]
SIGNS = [*range(0x2070, 0x2300), 0x25A0, 0x25CA, 0x25CF, 0xFB01, 0xFB02]
# Excel makes its columns to fit digits of 7 pixels, where Calibri's are 7.4 wide. Cells are drawn
# as narrow as that, or what just fits in Excel would be "####" here.
NARROW = 0.935
TWINS = {
    "Carlito": "Calibri",
    "Caladea": "Cambria",
    "Liberation Sans": "Arial",
    "Liberation Serif": "Times New Roman",
    "Liberation Mono": "Courier New",
}


@cache
def pinned() -> dict[str, Any]:
    fonts: dict[str, Any] = json.loads(PINNED.read_text())["fonts"]
    return fonts


class Fonts:
    def __init__(self, craft: Craft) -> None:
        self.folder = craft.home / "fonts" / str(pinned()["version"])
        self.made = self.folder / "made"

    @property
    def here(self) -> bool:
        return (self.folder / ".whole").is_file()

    def make(self, name: str, how: Callable[[Path], bytes], of: Path) -> str:
        target = self.made / name
        if not target.is_file():
            self.made.mkdir(exist_ok=True)
            beside = target.with_suffix(".new")
            beside.write_bytes(how(of))
            shutil.move(beside, target)
        return f"made/{name}"

    def address(self, path: str) -> str:
        return f"/craft/fonts/{pinned()['version']}/{path}"

    def given(self, how: str) -> list[Large]:
        """What an editor is given, which is made the first time it's asked for."""
        if not how or not self.here:
            return []
        names = sorted(str(one["file"]) for one in pinned()["files"])
        found = [name for name in names if name.endswith(".ttf")]
        if how == "own":
            found = [self.make("cells.ttf", own, self.folder)]
        if how == "add":
            found = [self.make(Path(name).name, twin, self.folder / name) for name in found]
        return [
            Large(
                path=Path(name).name,
                address=self.address(name),
                bytes=(self.folder / name).stat().st_size,
                packed=False,
            )
            for name in found
        ]


def twin(file: Path) -> bytes:
    """A font under the name of the one it's the twin of."""
    from fontTools.ttLib import TTFont

    font = TTFont(file)
    for record in font["name"].names:
        said = record.toUnicode()
        for name, other in TWINS.items():
            said = said.replace(name, other).replace(name.replace(" ", ""), other.replace(" ", ""))
        record.string = said
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def own(folder: Path) -> bytes:
    """Carlito with the letters that GridCraft's own font has, small enough to take its place."""
    from fontTools import subset
    from fontTools.ttLib import TTFont

    options = subset.Options()
    options.hinting = False
    options.notdef_outline = True
    options.layout_features = []
    font = TTFont(folder / "carlito" / "Carlito-Regular.ttf")
    known = set(font.getBestCmap())
    cut = subset.Subsetter(options)
    cut.populate(unicodes=[letter for letter in (*LETTERS, *SIGNS) if letter in known])
    cut.subset(font)
    narrow(font)
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def narrow(font: Any) -> None:
    """Its letters, a little closer together and as high as they were."""
    shapes, widths = font["glyf"], font["hmtx"]
    for name in font.getGlyphOrder():
        shape = shapes[name]
        if shape.isComposite():
            for piece in shape.components:
                piece.x = round(piece.x * NARROW)
        elif shape.numberOfContours > 0:
            shape.coordinates.scale((NARROW, 1))
            shape.coordinates.toInt()
    for name in font.getGlyphOrder():
        shape = shapes[name]
        if shape.numberOfContours:
            shape.recalcBounds(shapes)
        wide, _ = widths[name]
        widths[name] = (round(wide * NARROW), getattr(shape, "xMin", 0))
    font["hhea"].recalc(font)

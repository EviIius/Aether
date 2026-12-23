"""A photo of a paper form becomes a page (SPEC §F10).

Taken by hand, a sheet lies at an angle and its far edge looks shorter. With the four corners
macOS finds (documents/ocr.py) it's drawn as if from straight above, and becomes a one-page
PDF of its usual size, which flat.py can then look at like any scan.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

Point = tuple[float, float]  # Shares of the picture's width and height, from the top left.

LONGER = 2200  # Pixels of the page's longer side: about 200 to the inch.
PAPER = (11 / 8.5, 297 / 210, 14 / 8.5)  # Letter, A4, legal: the longer side by the shorter.


def coefficients(corners: list[Point], size: tuple[int, int]) -> list[float]:
    """The projection that takes a straight page back to where it lies in the photo."""
    wide, tall = size
    rows, values = [], []
    for (x, y), (u, v) in zip(((0, 0), (wide, 0), (wide, tall), (0, tall)), corners, strict=True):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        values += [u, v]
    return [float(c) for c in np.linalg.solve(np.array(rows, float), np.array(values, float))]


def usable(corners: list[Point] | None) -> bool:
    """Whether four corners (from the top left, clockwise) are a sheet that fills much of the
    photo, and not just the photo's own edges."""
    if corners is None or len(corners) != 4:
        return False
    x, y = [c[0] for c in corners], [c[1] for c in corners]
    area = abs(sum(x[n] * y[(n + 1) % 4] - x[(n + 1) % 4] * y[n] for n in range(4))) / 2
    if not 0.2 <= area <= 0.985:
        return False
    # Clockwise and convex: every turn goes the same way.
    turns = [
        (x[(n + 1) % 4] - x[n]) * (y[(n + 2) % 4] - y[(n + 1) % 4])
        - (y[(n + 1) % 4] - y[n]) * (x[(n + 2) % 4] - x[(n + 1) % 4])
        for n in range(4)
    ]
    return min(turns) > 0


def page(source: Path, target: Path, corners: list[Point] | None = None) -> None:
    """Write `target`, a PDF with the photographed sheet as its page."""
    with Image.open(source) as opened:
        photo = ImageOps.exif_transpose(opened).convert("RGB")
    if corners is not None and usable(corners):
        at = [(x * photo.width, y * photo.height) for x, y in corners]
        top, right, bottom, left = (
            float(np.hypot(at[b][0] - at[a][0], at[b][1] - at[a][1]))
            for a, b in ((0, 1), (1, 2), (2, 3), (3, 0))
        )
        wide, tall = max(top, bottom), max(left, right)
        # A sheet that's nearly of a usual shape is of that shape.
        ratio = max(wide, tall) / min(wide, tall)
        paper = min(PAPER, key=lambda p: abs(p - ratio))
        if abs(paper - ratio) < 0.08 * ratio:
            if tall >= wide:
                tall = wide * paper
            else:
                wide = tall * paper
        scale = min(1.0, LONGER / max(wide, tall))
        size = max(1, round(wide * scale)), max(1, round(tall * scale))
        photo = photo.transform(
            size,
            Image.Transform.PERSPECTIVE,
            coefficients(at, size),
            Image.Resampling.BICUBIC,
            fillcolor=(255, 255, 255),
        )
    else:
        photo.thumbnail((LONGER, LONGER), Image.Resampling.LANCZOS)
    longer = 842 if abs(max(photo.size) / min(photo.size) - PAPER[1]) < 0.03 else 792
    with target.open("xb") as output:
        target.chmod(0o600)
        photo.save(output, "PDF", resolution=72 * max(photo.size) / longer, quality=82)

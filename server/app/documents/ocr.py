"""Text recognition for scanned pages and photos, with Apple's Vision framework on the Mac.

Runs only in the document worker process. A PDF page without selectable text is drawn with
Quartz at twice its size and read with Vision's accurate recogniser; a photo is read as is.
Words come back as boxes, so they're put back into lines in reading order (top to bottom,
then left to right, with a wide gap kept as a tab) so a form's boxes stay apart. Anywhere
but macOS, or without the PyObjC frameworks, recognition is simply unavailable and the
caller says so.
"""

from __future__ import annotations

import importlib.util
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

SCALE = 2.0  # Page points to pixels: about 144 dpi, plenty for printed text.
MAX_SIDE = 4096  # Pixels on a page's longer side, so a poster-sized page stays bounded.
GAP = 0.04  # A horizontal gap wider than this share of the page separates columns.

Box = tuple[str, float, float, float, float]  # text, x, y (from the top), width, height


def available() -> bool:
    """Whether Vision text recognition can run here, without importing it."""
    if sys.platform != "darwin":
        return False
    return all(importlib.util.find_spec(name) is not None for name in ("Vision", "Quartz"))


def lines(boxes: list[Box]) -> list[str]:
    """Recognized boxes back into lines of text, in reading order."""
    rows: list[list[Box]] = []
    for box in sorted(boxes, key=lambda b: (b[2], b[1])):
        middle = box[2] + box[4] / 2
        row = next(
            (
                r
                for r in rows
                if abs((r[0][2] + r[0][4] / 2) - middle) <= max(r[0][4], box[4]) * 0.5
            ),
            None,
        )
        if row is None:
            rows.append([box])
        else:
            row.append(box)
    out = []
    for row in sorted(rows, key=lambda r: min(b[2] for b in r)):
        row.sort(key=lambda b: b[1])
        text, end = "", None
        for word, x, _, width, _ in row:
            if end is not None:
                text += "\t" if x - end > GAP else " "
            text += word.strip()
            end = x + width
        if text.strip():
            out.append(text)
    return out


def recognize(image: Any) -> list[Box]:  # pragma: no cover - needs macOS
    import Vision

    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setUsesLanguageCorrection_(True)
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(image, {})
    ok, _ = handler.performRequests_error_([request], None)
    if not ok:
        return []
    boxes: list[Box] = []
    for observation in request.results() or []:
        candidates = observation.topCandidates_(1)
        if not candidates:
            continue
        frame = observation.boundingBox()  # Normalized, with the origin at the bottom left.
        x, y = float(frame.origin.x), float(frame.origin.y)
        width, height = float(frame.size.width), float(frame.size.height)
        boxes.append((str(candidates[0].string()), x, 1 - y - height, width, height))
    return boxes


def url(path: Path) -> Any:  # pragma: no cover - needs macOS
    import Quartz

    return Quartz.CFURLCreateFromFileSystemRepresentation(
        None, str(path).encode(), len(str(path).encode()), False
    )


def pdf_pages(path: Path, numbers: list[int]) -> Iterator[tuple[int, Any]]:  # pragma: no cover
    """Draw the given 1-based pages on white, rotated as the PDF says."""
    import Quartz

    document = Quartz.CGPDFDocumentCreateWithURL(url(path))
    if document is None:
        return
    total = Quartz.CGPDFDocumentGetNumberOfPages(document)
    for number in numbers:
        if not 1 <= number <= total:
            continue
        page = Quartz.CGPDFDocumentGetPage(document, number)
        box = Quartz.CGPDFPageGetBoxRect(page, Quartz.kCGPDFCropBox)
        width, height = float(box.size.width), float(box.size.height)
        if Quartz.CGPDFPageGetRotationAngle(page) % 180:
            width, height = height, width
        scale = min(SCALE, MAX_SIDE / max(width, height, 1))
        pixels = (max(1, int(width * scale)), max(1, int(height * scale)))
        context = Quartz.CGBitmapContextCreate(
            None,
            pixels[0],
            pixels[1],
            8,
            0,
            Quartz.CGColorSpaceCreateDeviceRGB(),
            Quartz.kCGImageAlphaPremultipliedLast,
        )
        if context is None:
            continue
        Quartz.CGContextSetRGBFillColor(context, 1, 1, 1, 1)
        Quartz.CGContextFillRect(context, Quartz.CGRectMake(0, 0, pixels[0], pixels[1]))
        Quartz.CGContextScaleCTM(context, scale, scale)
        # The drawing transform maps the crop box, rotation included, onto the page's size.
        transform = Quartz.CGPDFPageGetDrawingTransform(
            page, Quartz.kCGPDFCropBox, Quartz.CGRectMake(0, 0, width, height), 0, True
        )
        Quartz.CGContextConcatCTM(context, transform)
        Quartz.CGContextDrawPDFPage(context, page)
        yield number, Quartz.CGBitmapContextCreateImage(context)


def photo(path: Path) -> Any:  # pragma: no cover - needs macOS
    import Quartz

    source = Quartz.CGImageSourceCreateWithURL(url(path), None)
    if source is None:
        return None
    options = {
        Quartz.kCGImageSourceCreateThumbnailFromImageAlways: True,
        Quartz.kCGImageSourceCreateThumbnailWithTransform: True,  # Honour the photo's rotation.
        Quartz.kCGImageSourceThumbnailMaxPixelSize: MAX_SIDE,
    }
    return Quartz.CGImageSourceCreateThumbnailAtIndex(source, 0, options)


def pdf_text(
    path: Path, numbers: list[int], deadline: float | None = None
) -> dict[int, str]:  # pragma: no cover - needs macOS
    """Recognized text for each of the given pages of a PDF, until the deadline passes
    (a `time.monotonic()` value); pages after it are left out."""
    found: dict[int, str] = {}
    for number, image in pdf_pages(path, numbers):
        if deadline is not None and time.monotonic() > deadline:
            break
        found[number] = "\n".join(lines(recognize(image)))
    return found


def photo_text(path: Path) -> str:  # pragma: no cover - needs macOS
    image = photo(path)
    return "\n".join(lines(recognize(image))) if image is not None else ""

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
import re
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

SCALE = 2.0  # Page points to pixels: about 144 dpi, plenty for printed text.
MAX_SIDE = 4096  # Pixels on a page's longer side, so a poster-sized page stays bounded.
GAP = 0.04  # A horizontal gap wider than this share of the page separates columns.

Box = tuple[str, float, float, float, float]  # text, x, y (from the top), width, height


asleep = False  # It brought the worker down once: this time it's left out.


def available() -> bool:
    """Whether Vision text recognition can run here, without importing it."""
    if sys.platform != "darwin" or asleep:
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


class CantLook(Exception):
    """Vision didn't look at a picture, for a reason of its own. That's not an empty page."""


def results(image: Any, request: Any) -> list[Any]:  # pragma: no cover - needs macOS
    """What Vision finds in a picture for one request.

    Vision takes the options apart that it's given. On macOS 27 a dictionary of Python's own
    won't have that ("key does not exist": it's asked to drop an option it never had), and
    every scan and photo failed on it, so Vision gets an empty one of the Mac's, and its list.
    """
    import Foundation
    import Vision

    options = Foundation.NSDictionary.dictionary()
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(image, options)
    wanted = Foundation.NSArray.arrayWithObject_(request)
    ok, problem = handler.performRequests_error_(wanted, None)
    if not ok:
        raise CantLook(str(problem))
    return list(request.results() or [])


def observed(image: Any) -> list[Any]:  # pragma: no cover - needs macOS
    """What Vision reads in a picture: its best guess for every line, with the line's frame.
    When its good model can't be loaded, the small one reads: it knows print as well."""
    import Vision

    problem: CantLook | None = None
    for level in (
        Vision.VNRequestTextRecognitionLevelAccurate,
        Vision.VNRequestTextRecognitionLevelFast,
    ):
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(level)
        request.setUsesLanguageCorrection_(True)
        try:
            read = results(image, request)
        except CantLook as exc:
            problem = problem or exc
            continue
        guesses = ((one.topCandidates_(1), one.boundingBox()) for one in read)
        return [(best[0], frame) for best, frame in guesses if best]
    raise problem or CantLook()


def framed(text: str, frame: Any) -> Box:  # pragma: no cover - needs macOS
    """Text with its frame, normalized, from the top: Vision counts from the bottom left."""
    width, height = float(frame.size.width), float(frame.size.height)
    return text, float(frame.origin.x), 1 - float(frame.origin.y) - height, width, height


def recognize(image: Any) -> list[Box]:  # pragma: no cover - needs macOS
    return [framed(str(text.string()), frame) for text, frame in observed(image)]


def words(image: Any) -> list[Box]:  # pragma: no cover - needs macOS
    """Every word on its own, for finding what stands beside a form's blanks."""
    found: list[Box] = []
    for candidate, frame in observed(image):
        text = str(candidate.string())
        line = framed(text, frame)
        for match in re.finditer(r"\S+", text):
            start, end = match.span()
            try:
                box, _ = candidate.boundingBoxForRange_error_((start, end - start), None)
                found.append(framed(match.group(), box.boundingBox()))
            except Exception:
                found.append(share(line, start, end))
    return found


def share(line: Box, start: int, end: int) -> Box:
    """About where some letters of a line stand, by their share of it."""
    text, x, y, width, height = line
    each = width / max(1, len(text))
    return text[start:end], x + start * each, y, (end - start) * each, height


def gray(image: Any) -> Any:  # pragma: no cover - needs macOS
    """A picture's pixels in shades of gray, as rows of an array."""
    import numpy as np
    import Quartz

    width, height = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)
    context = Quartz.CGBitmapContextCreate(
        None,
        width,
        height,
        8,
        0,
        Quartz.CGColorSpaceCreateDeviceGray(),
        Quartz.kCGImageAlphaNone,
    )
    Quartz.CGContextDrawImage(context, Quartz.CGRectMake(0, 0, width, height), image)
    copy = Quartz.CGBitmapContextCreateImage(context)
    data = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(copy)))
    row = Quartz.CGImageGetBytesPerRow(copy)
    return np.frombuffer(data, np.uint8)[: row * height].reshape(height, row)[:, :width]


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


def corners(path: Path) -> list[tuple[float, float]] | None:  # pragma: no cover - macOS
    """The corners of the sheet of paper in a photo, from the top left, clockwise, as shares
    of its width and height from the top; None when there's no telling."""
    import Vision

    image = photo(path)
    if image is None:
        return None
    try:
        found = results(image, Vision.VNDetectDocumentSegmentationRequest.alloc().init())
    except CantLook:
        return None
    if not found or float(found[0].confidence()) < 0.5:
        return None
    sheet = found[0]
    return [
        (float(point.x), 1 - float(point.y))
        for point in (sheet.topLeft(), sheet.topRight(), sheet.bottomRight(), sheet.bottomLeft())
    ]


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

"""What's in front in a picture, found with Apple's Vision framework (SPEC §F28): a person, an
animal, a cup on a table. It's what Photos on a Mac lifts out of a picture.

Only on a Mac. It runs in a program of its own (`python -m app.craft.subject <picture> <mask>`),
like everything of Apple's that reads files here: when it comes down, Aether doesn't. Where it
can't look, or sees nothing that stands out, PhotoCraft looks instead (edits/photo.py)."""

from __future__ import annotations

import importlib.util
import logging
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image

log = logging.getLogger(__name__)
ROOT = Path(__file__).parents[2]
SLOW = 60  # Seconds. The first time the Mac gets its model ready.


def available() -> bool:
    if sys.platform != "darwin":
        return False
    return all(importlib.util.find_spec(name) is not None for name in ("Vision", "Quartz"))


def found(image: Image.Image) -> Image.Image | None:
    """A mask as large as the picture, white where something is in front."""
    if not available():
        return None
    with TemporaryDirectory(prefix="aether-subject-") as folder:
        source, target = Path(folder) / "picture.png", Path(folder) / "mask.png"
        image.convert("RGB").save(source, compress_level=1)
        command = [sys.executable, "-m", "app.craft.subject", str(source), str(target)]
        try:
            done = subprocess.run(
                command, cwd=ROOT, capture_output=True, text=True, timeout=SLOW, check=False
            )
        except subprocess.TimeoutExpired:
            log.warning("Vision took too long to find what's in front")
            return None
        if done.returncode or not target.is_file():
            log.warning("Vision found nothing in front: %s", done.stderr.strip()[-600:])
            return None
        with Image.open(target) as mask:
            out = mask.convert("L")
        return out if out.size == image.size else out.resize(image.size)


def look(source: Path, target: Path) -> str:  # pragma: no cover - needs macOS
    """Finds it, and keeps the mask. Gives back what went wrong, or nothing."""
    import Foundation
    import Quartz
    import Vision

    url = Foundation.NSURL.fileURLWithPath_(str(source))
    opened = Quartz.CGImageSourceCreateWithURL(url, None)
    picture = Quartz.CGImageSourceCreateImageAtIndex(opened, 0, None)
    # Objects of the Mac's own, and none of Python's: it takes things out of them.
    options = Foundation.NSDictionary.dictionary()
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(picture, options)
    request = Vision.VNGenerateForegroundInstanceMaskRequest.alloc().init()
    wanted = Foundation.NSArray.arrayWithObject_(request)
    ok, problem = handler.performRequests_error_(wanted, None)
    if not ok:
        return str(problem)
    seen = request.results() or []
    if not seen:
        return "nothing stands out"
    one = seen[0]
    made, problem = one.generateScaledMaskForImageForInstances_fromRequestHandler_error_(
        one.allInstances(), handler, None
    )
    if made is None:
        return str(problem)
    drawn(made).save(target)
    return ""


def drawn(buffer: Any) -> Image.Image:  # pragma: no cover - needs macOS
    """Vision's mask as a picture: a number from 0 to 1 for every pixel."""
    import numpy as np
    import Quartz

    Quartz.CVPixelBufferLockBaseAddress(buffer, 1)  # Only to read.
    try:
        wide, high = Quartz.CVPixelBufferGetWidth(buffer), Quartz.CVPixelBufferGetHeight(buffer)
        row = Quartz.CVPixelBufferGetBytesPerRow(buffer)
        held = Quartz.CVPixelBufferGetBaseAddress(buffer).as_buffer(row * high)
        numbers = np.frombuffer(held, dtype=np.float32).reshape(high, row // 4)[:, :wide]
        return Image.fromarray((np.clip(numbers, 0, 1) * 255).round().astype(np.uint8), "L")
    finally:
        Quartz.CVPixelBufferUnlockBaseAddress(buffer, 1)


if __name__ == "__main__":  # pragma: no cover - needs macOS
    sys.exit(look(Path(sys.argv[1]), Path(sys.argv[2])) or 0)

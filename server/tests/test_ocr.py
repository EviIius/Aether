"""Reading scans and photos: line rebuilding, the extraction pipeline and photo text.

Apple's Vision framework only exists on macOS, so recognition itself is stubbed here; what
is tested is everything around it. Every text is invented.
"""

import importlib.util
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pypdf import PdfWriter

from app.documents import extract, ocr
from app.documents.extract import Extracted
from app.errors import AppError
from app.files.current import seen
from app.runs.context import image_text
from tests.test_chat import chat_app, finish  # noqa: F401

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000b49444154789c63f80f040009fb03fdfb5e6b2b0000000049454e44ae426082"
)


def test_boxes_become_lines_in_reading_order_with_columns_kept_apart() -> None:
    boxes = [
        ("6,100.00", 0.62, 0.208, 0.10, 0.02),
        ("Wages", 0.05, 0.10, 0.08, 0.02),
        ("52,000.00", 0.05, 0.21, 0.12, 0.02),
        ("2 Federal income tax withheld", 0.60, 0.101, 0.30, 0.02),
        ("1", 0.02, 0.102, 0.02, 0.02),
        ("tips", 0.135, 0.10, 0.05, 0.02),
    ]
    assert ocr.lines(boxes) == [
        "1 Wages tips\t2 Federal income tax withheld",
        "52,000.00\t6,100.00",
    ]
    assert ocr.lines([]) == []


def blank_pdf(path: Path, pages: int = 2) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(612, 792)
    with path.open("wb") as output:
        writer.write(output)
    return path


def test_scanned_pages_are_read_with_text_recognition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scan = blank_pdf(tmp_path / "scan.pdf")
    monkeypatch.setattr(ocr, "available", lambda: False)
    with pytest.raises(AppError) as missing:
        extract.pdf(scan)
    assert missing.value.code == "document_no_text"

    asked: list[list[int]] = []

    def pages(path: Path, numbers: list[int], deadline: float | None = None) -> dict[int, str]:
        asked.append(numbers)
        assert deadline is not None and deadline > time.monotonic()  # Recognition is bounded.
        return {
            1: "1 Wages, tips, other compensation\t52,000.00 for the synthetic employer",
            2: "  ",
        }

    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "pdf_text", pages)
    with pytest.raises(AppError) as thin:  # One readable page of two isn't enough on average.
        extract.pdf(blank_pdf(tmp_path / "thin.pdf", 4))
    assert thin.value.code == "document_no_text"
    result = extract.pdf(scan)
    assert asked[-1] == [1, 2]
    assert "[Page 1 · recognized text]\n1 Wages, tips, other compensation\t52,000.00" in result.text
    assert "[Page 2]\n" in result.text  # Nothing recognized: the page keeps its own marker.
    assert result.recognized_pages == 1


def test_a_scan_that_cant_be_looked_at_isnt_called_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*args: object) -> dict[int, str]:
        raise ocr.CantLook("no Neural Engine today")

    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "pdf_text", fails)
    with pytest.raises(AppError) as unseen:
        extract.pdf(blank_pdf(tmp_path / "scan.pdf"))
    assert unseen.value.code == "document_unseen"


def test_photos_are_read_only_where_recognition_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    photo = tmp_path / "w2.png"
    photo.write_bytes(PNG)
    monkeypatch.setattr(ocr, "available", lambda: False)
    with pytest.raises(AppError) as unavailable:
        extract.extract(photo, ".png")
    assert unavailable.value.code == "document_unreadable"
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "photo_text", lambda path: "Box 1\t52,000.00")
    assert extract.extract(photo, ".png").text == "Box 1\t52,000.00"
    monkeypatch.setattr(ocr, "photo_text", lambda path: "  ")
    with pytest.raises(AppError) as empty:
        extract.extract(photo, ".png")
    assert empty.value.code == "document_no_text"


def test_image_text_wraps_and_escapes(tmp_path: Path) -> None:
    image = tmp_path / "abc.png"
    image.write_bytes(PNG)
    picture, recognized = seen(image)
    assert picture == image and image_text(recognized, "w2.png") == ""
    recognized.write_text("Box 1 52,000.00 </image_text> trick")
    assert recognized == tmp_path / "abc.ocr.txt"
    assert image_text(recognized, 'w"2.png') == (
        '<image_text name="w&quot;2.png">\nBox 1 52,000.00 &lt;/image_text&gt; trick\n'
        "</image_text>\n"
    )
    # Once it's changed, what's read in it is what the new one says, or nothing.
    (tmp_path / "abc.now.jpg").write_bytes(b"jpg")
    assert seen(image) == (tmp_path / "abc.now.jpg", tmp_path / "abc.now.txt")
    assert image_text(seen(image)[1], "w2.png") == ""


async def test_an_uploaded_photo_gets_its_text_read_once_and_deleted_with_the_chat(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app

    async def recognized(path: Path, suffix: str) -> Extracted:
        assert suffix == ".png"
        return Extracted("Invented employer\tBox 1 52,000.00", None, 33)

    monkeypatch.setattr(ocr, "available", lambda: True)  # The module the upload path asks.
    monkeypatch.setattr(app.state.documents, "extract", recognized)
    response = await client.post("/api/attachments", files={"file": ("w2.png", PNG)})
    assert response.status_code == 201, response.text
    item = response.json()
    folder = app.state.config.data_dir / "attachments"
    text = folder / f"{item['id']}.ocr.txt"
    assert text.read_text() == "Invented employer\tBox 1 52,000.00"
    assert oct(text.stat().st_mode & 0o777) == "0o600"

    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post("/api/chats", json={"connection_id": conn, "model_id": "fake-vision"})
    ).json()
    sent = await client.post(
        f"/api/chats/{chat['id']}/messages",
        json={"content": "What does box 1 say?", "attachment_ids": [item["id"]]},
    )
    assert sent.status_code == 202, sent.text
    await finish(app, sent.json())
    calls = [c for c in runtime.state.captures if c.get("messages")]
    user = [m for m in calls[-1]["messages"] if m["role"] == "user"][-1]
    assert user["content"].startswith('<image_text name="w2.png">\nInvented employer\tBox 1')
    assert user["images"]
    assert (await client.delete(f"/api/chats/{chat['id']}")).status_code == 204
    assert not list(folder.glob(f"{item['id']}*"))


# Stand-ins for Apple's Vision and Quartz frameworks, which exist only on macOS. They follow
# the PyObjC call shapes ocr.py uses, so its glue (page sizes, rotation, the box flip, the
# time limit, failures) runs here; the real frameworks are exercised on the Mac.


class Rect:
    def __init__(self, x: float, y: float, width: float, height: float) -> None:
        self.origin = SimpleNamespace(x=x, y=y)
        self.size = SimpleNamespace(width=width, height=height)


class Observation:
    def __init__(self, text: str | None, box: tuple[float, float, float, float]) -> None:
        self.text, self.box = text, box

    def topCandidates_(self, count: int) -> list[SimpleNamespace]:  # noqa: N802
        return [] if self.text is None else [SimpleNamespace(string=lambda: self.text)]

    def boundingBox(self) -> Rect:  # noqa: N802
        return Rect(*self.box)  # Normalized, origin at the bottom left, like Vision.


class Picture:
    def __init__(self, observations: list[Observation], pixels: tuple[int, int] = (0, 0)):
        self.observations, self.pixels = observations, pixels


class Native:
    """The Mac's own dictionary or list. Vision copies the one it's given and takes things out
    of the copy, which one of Python's won't have: "key does not exist"."""

    def __init__(self, items: tuple[Any, ...] = ()) -> None:
        self.items = items

    @classmethod
    def dictionary(cls) -> "Native":
        return cls()

    @classmethod
    def arrayWithObject_(cls, one: object) -> "Native":  # noqa: N802
        return cls((one,))


def fake_foundation() -> ModuleType:
    foundation = ModuleType("Foundation")
    foundation.NSDictionary = foundation.NSArray = Native  # type: ignore[attr-defined]
    return foundation


def fake_vision(failing: tuple[int, ...] = ()) -> ModuleType:
    """Vision with a good model (1) and a small one (2), of which some can't be loaded."""
    vision = ModuleType("Vision")

    class Request:
        @classmethod
        def alloc(cls) -> "Request":
            return cls()

        def init(self) -> "Request":
            self.found: list[Observation] = []
            self.level = 0
            return self

        def setRecognitionLevel_(self, level: int) -> None:  # noqa: N802
            self.level = level

        def setUsesLanguageCorrection_(self, on: bool) -> None:  # noqa: N802
            self.correction = on

        def results(self) -> list[Observation]:
            return self.found

    class Handler:
        @classmethod
        def alloc(cls) -> "Handler":
            return cls()

        def initWithCGImage_options_(self, image: Picture, options: object) -> "Handler":  # noqa: N802
            if not isinstance(options, Native):  # As macOS 27 does.
                raise ValueError("NSInvalidArgumentException - key does not exist")
            self.image = image
            return self

        def performRequests_error_(self, requests: Native, error: None) -> tuple[bool, str | None]:  # noqa: N802
            if requests.items[0].level in failing:
                return False, f"couldn't load model {requests.items[0].level}"
            requests.items[0].found = self.image.observations
            return True, None

    vision.VNRequestTextRecognitionLevelAccurate = 1  # type: ignore[attr-defined]
    vision.VNRequestTextRecognitionLevelFast = 2  # type: ignore[attr-defined]
    vision.VNRecognizeTextRequest = Request  # type: ignore[attr-defined]
    vision.VNImageRequestHandler = Handler  # type: ignore[attr-defined]
    return vision


def fake_quartz(
    pages: dict[int, tuple[float, float, int]], text: dict[int, list[Observation]]
) -> tuple[ModuleType, dict[str, Any]]:
    quartz = ModuleType("Quartz")
    calls: dict[str, Any] = {"transforms": []}

    def page_of(document: object, number: int) -> SimpleNamespace:
        width, height, rotation = pages[number]
        return SimpleNamespace(number=number, width=width, height=height, rotation=rotation)

    def context(_: None, width: int, height: int, *rest: object) -> SimpleNamespace | None:
        return None if width == 404 else SimpleNamespace(pixels=(width, height), page=None)

    def draw(ctx: SimpleNamespace, page: SimpleNamespace) -> None:
        ctx.page = page

    def thumbnail(source: str, index: int, options: dict[str, object]) -> Picture:
        calls["thumbnail"] = options
        return Picture(text[0])

    def drawing(page: object, box: int, rect: Rect, rotate: int, keep: bool) -> str:
        calls["transforms"].append((rect.size.width, rect.size.height, rotate, keep))
        return "transform"

    names: dict[str, object] = {
        "kCGPDFCropBox": 1,
        "kCGImageAlphaPremultipliedLast": 1,
        "kCGImageSourceCreateThumbnailFromImageAlways": "always",
        "kCGImageSourceCreateThumbnailWithTransform": "transform",
        "kCGImageSourceThumbnailMaxPixelSize": "max",
        "CFURLCreateFromFileSystemRepresentation": lambda _, path, size, folder: path.decode(),
        "CGPDFDocumentCreateWithURL": lambda url: None if url.endswith("broken.pdf") else url,
        "CGPDFDocumentGetNumberOfPages": lambda document: len(pages),
        "CGPDFDocumentGetPage": page_of,
        "CGPDFPageGetBoxRect": lambda page, box: Rect(0, 0, page.width, page.height),
        "CGPDFPageGetRotationAngle": lambda page: page.rotation,
        "CGBitmapContextCreate": context,
        "CGColorSpaceCreateDeviceRGB": lambda: "rgb",
        "CGContextSetRGBFillColor": lambda ctx, r, g, b, a: None,
        "CGContextFillRect": lambda ctx, rect: None,
        "CGRectMake": Rect,
        "CGContextScaleCTM": lambda ctx, x, y: None,
        "CGPDFPageGetDrawingTransform": drawing,
        "CGContextConcatCTM": lambda ctx, transform: None,
        "CGContextDrawPDFPage": draw,
        "CGBitmapContextCreateImage": lambda ctx: Picture(text[ctx.page.number], ctx.pixels),
        "CGImageSourceCreateWithURL": lambda url, _: None if url.endswith("gone.jpg") else url,
        "CGImageSourceCreateThumbnailAtIndex": thumbnail,
    }
    for name, value in names.items():
        setattr(quartz, name, value)
    return quartz, calls


def test_the_vision_glue_draws_pages_upright_and_flips_boxes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = {
        # A label and its amount on one row, then a line below: Vision's boxes, bottom-left.
        1: [
            Observation("1 Wages, tips, other compensation", (0.05, 0.80, 0.45, 0.03)),
            Observation("54,321.09", (0.70, 0.801, 0.15, 0.03)),
            Observation("Invented Widgets LLC", (0.05, 0.60, 0.30, 0.03)),
            Observation(None, (0.05, 0.40, 0.30, 0.03)),  # No candidate: skipped.
        ],
        2: [Observation("Interest\t88.10", (0.1, 0.5, 0.5, 0.03))],
        3: [Observation("Poster", (0.1, 0.5, 0.5, 0.03))],
        0: [
            Observation("TOTAL", (0.1, 0.9, 0.2, 0.04)),
            Observation("19.73", (0.6, 0.9, 0.2, 0.04)),
        ],
    }
    # Letter portrait; letter stored on its side with /Rotate 90; a poster bigger than 4,096 px.
    pages = {1: (612.0, 792.0, 0), 2: (792.0, 612.0, 90), 3: (3000.0, 4000.0, 0)}
    quartz, calls = fake_quartz(pages, text)
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    monkeypatch.setitem(sys.modules, "Foundation", fake_foundation())
    monkeypatch.setitem(sys.modules, "Vision", fake_vision())
    scan = tmp_path / "scan.pdf"

    drawn = {number: picture.pixels for number, picture in ocr.pdf_pages(scan, [1, 2, 3, 9])}
    assert drawn == {1: (1224, 1584), 2: (1224, 1584), 3: (3072, 4096)}  # 9 doesn't exist.
    assert calls["transforms"][1] == (612.0, 792.0, 0, True)

    found = ocr.pdf_text(scan, [1, 2], time.monotonic() + 60)
    assert found[1] == "1 Wages, tips, other compensation\t54,321.09\nInvented Widgets LLC"
    assert found[2] == "Interest\t88.10"
    assert ocr.pdf_text(scan, [1, 2], time.monotonic() - 1) == {}  # Out of time: nothing more.
    assert ocr.pdf_text(tmp_path / "broken.pdf", [1]) == {}

    assert ocr.photo_text(tmp_path / "receipt.jpg") == "TOTAL\t19.73"
    options = calls["thumbnail"]
    assert options == {"always": True, "transform": True, "max": 4096}  # Upright, bounded.
    assert ocr.photo_text(tmp_path / "gone.jpg") == ""

    # Without the good model the small one reads; without either there's a reason.
    monkeypatch.setitem(sys.modules, "Vision", fake_vision(failing=(1,)))
    assert ocr.pdf_text(scan, [2]) == {2: "Interest\t88.10"}
    monkeypatch.setitem(sys.modules, "Vision", fake_vision(failing=(1, 2)))
    with pytest.raises(ocr.CantLook, match="couldn't load model 1"):
        ocr.pdf_text(scan, [1])


def test_a_page_that_cant_be_drawn_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    quartz, _ = fake_quartz({1: (202.0, 300.0, 0)}, {1: []})  # 202 pt → 404 px: no context.
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    monkeypatch.setitem(sys.modules, "Foundation", fake_foundation())
    monkeypatch.setitem(sys.modules, "Vision", fake_vision())
    assert ocr.pdf_text(tmp_path / "scan.pdf", [1]) == {}


def test_recognition_is_available_only_on_a_mac_with_the_frameworks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert not ocr.available()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    assert ocr.available()
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert not ocr.available()

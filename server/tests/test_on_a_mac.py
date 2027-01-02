"""What Apple's own frameworks see in invented pages and pictures. It only runs on a Mac:
GitHub's (the `mac` job, on macOS 27 like his), and his own when the tests run there. Until 23
December 2026 none of it was ever tried, and no scan or photo could be read."""

import platform
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from PIL import Image, ImageDraw, ImageFont

from app.craft import subject
from app.documents import ocr
from app.forms import photo
from tests.invented_sheet import Sheet, intake, membership
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_printed_forms import INTAKE, MEMBERSHIP, new_chat, told

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Apple's Vision and Quartz")
App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
CORNERS = [(0.14, 0.10), (0.83, 0.07), (0.95, 0.93), (0.05, 0.90)]


def receipt(path: Path) -> Path:
    image = Image.new("RGB", (1200, 420), "white")
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(44)
    pen.text((60, 80), "Receipt 4417 from Larch and Sons", "black", font=font)
    pen.text((60, 180), "Total", "black", font=font)
    pen.text((900, 180), "$52.75", "black", font=font)
    image.save(path)
    return path


def lying(path: Path, form: Sheet) -> Path:
    """A form on a dark table, seen at an angle."""
    sheet, size = form.image.convert("RGB"), (1500, 1900)
    at = [(x * size[0], y * size[1]) for x, y in CORNERS]
    back = np.linalg.inv(np.array([*photo.coefficients(at, sheet.size), 1]).reshape(3, 3))
    sheet.transform(
        size,
        Image.Transform.PERSPECTIVE,
        [float(v) for v in (back / back[2, 2]).flatten()[:8]],
        Image.Resampling.BICUBIC,
        fillcolor=(74, 52, 40),
    ).save(path, quality=92)
    return path


def tried(path: Path) -> str:
    """What each way of reading comes to, for a Mac on which none works: a virtual one has no
    Neural Engine."""
    import Foundation
    import Vision

    said = [f"macOS {platform.mac_ver()[0]}"]
    for level, name in ((0, "the good model"), (1, "the small one")):
        for alone in (False, True):
            request = Vision.VNRecognizeTextRequest.alloc().init()
            request.setRecognitionLevel_(level)
            request.setUsesCPUOnly_(alone)
            handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(
                ocr.photo(path), Foundation.NSDictionary.dictionary()
            )
            wanted = Foundation.NSArray.arrayWithObject_(request)
            ok, problem = handler.performRequests_error_(wanted, None)
            lines = [one.topCandidates_(1)[0].string() for one in request.results() or []]
            where = " on the processor" if alone else ""
            said.append(f"{name}{where}: {lines if ok else problem}")
    return "; ".join(said)


def only_where_the_good_model_reads(tmp_path: Path) -> None:
    """GitHub's Macs are virtual ones, without the Neural Engine that Apple's good model needs.
    The small one reads there: enough to try the whole way, but it takes a box for "El"."""
    import Vision

    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    try:
        ocr.results(ocr.photo(receipt(tmp_path / "tried.png")), request)
    except ocr.CantLook as exc:
        pytest.skip(f"Only the small model reads on this Mac: {exc}")


def test_a_photo_is_read_line_by_line(tmp_path: Path) -> None:
    path = receipt(tmp_path / "receipt.png")
    try:
        found = ocr.photo_text(path)
    except ocr.CantLook as exc:
        found = f"Can't look: {exc}"
    lines = ["Receipt 4417 from Larch and Sons", "Total\t$52.75"]
    assert found.splitlines() == lines, tried(path)


def test_what_stands_in_front_is_lifted_out(tmp_path: Path) -> None:
    picture = Image.new("RGB", (900, 700), (226, 222, 214))
    pen = ImageDraw.Draw(picture)
    pen.rectangle((0, 470, 900, 700), fill=(150, 110, 76))
    pen.ellipse((290, 210, 610, 530), fill=(196, 44, 36))  # A ball on a table.
    pen.ellipse((370, 260, 440, 320), fill=(240, 150, 140))
    picture.save(tmp_path / "ball.png")
    if problem := subject.look(tmp_path / "ball.png", tmp_path / "mask.png"):
        pytest.skip(f"Vision doesn't look for that on this Mac: {problem}")
    found = subject.found(picture)
    assert found is not None and found.size == picture.size
    mask = np.asarray(found)
    assert mask[360, 450] > 200 and mask[40, 40] < 50 and mask[650, 850] < 50


def test_words_are_found_where_they_stand(tmp_path: Path) -> None:
    sheet = intake()
    sheet.image.save(tmp_path / "form.png")
    found = ocr.words(ocr.photo(tmp_path / "form.png"))
    missing = []
    for word, x, y, wide, tall in sheet.seen():
        if len(word) < 4:
            continue
        near = [
            one
            for one in found
            if one[0].strip(".,:?") == word.strip(".,:?")
            and abs(one[1] + one[3] / 2 - x - wide / 2) < 0.02
            and abs(one[2] + one[4] / 2 - y - tall / 2) < 0.01
        ]
        if not near:
            missing.append(word)
    assert len(missing) <= 2, (missing, found)


def test_a_sheet_is_found_on_a_table(tmp_path: Path) -> None:
    found = ocr.corners(lying(tmp_path / "photo.jpg", intake()))
    assert found and np.abs(np.array(found) - np.array(CORNERS)).max() < 0.03, found


async def ask(client: httpx.AsyncClient, app: FastAPI, item: dict[str, Any]) -> Any:
    chat = await new_chat(client)
    body = {
        "content": "Fill in this form.\n#do form_fields {}\n#say Done.",
        "attachment_ids": [item["id"]],
    }
    sent = await client.post(f"/api/chats/{chat}/messages", json=body)
    assert sent.status_code == 202, sent.text
    return await finish(app, sent.json())


def unnamed(listed: str, places: list[str]) -> list[str]:
    """The places that weren't found, or are called something else, in what the model is told."""
    return [name for name in places if f"] {name} (page 1)" not in listed]


FORMS = [(intake, INTAKE), (membership, MEMBERSHIP)]


@pytest.mark.parametrize(("form", "places"), FORMS)
async def test_a_scan_goes_all_the_way(
    chat_app: App,  # noqa: F811
    tmp_path: Path,
    form: Callable[[], Sheet],
    places: list[str],
) -> None:
    app, client, runtime = chat_app
    page = Image.fromarray(form().picture(tilt=0.7, noise=5))
    page.save(tmp_path / "scan.pdf", resolution=144)
    file = {"file": ("Clinic form.pdf", (tmp_path / "scan.pdf").read_bytes())}
    sent = await client.post("/api/attachments", files=file)
    assert sent.status_code == 201, sent.text
    await ask(client, app, sent.json())
    listed = told(runtime, 0)
    assert "places to fill in" in listed
    only_where_the_good_model_reads(tmp_path)
    assert len(unnamed(listed, places)) <= 1, listed


@pytest.mark.parametrize(("form", "places"), FORMS)
async def test_a_photo_goes_all_the_way(
    chat_app: App,  # noqa: F811
    tmp_path: Path,
    form: Callable[[], Sheet],
    places: list[str],
) -> None:
    app, client, runtime = chat_app
    runtime.state.seeing.add("fake-tools")
    file = {"file": ("IMG_0142.jpg", lying(tmp_path / "photo.jpg", form()).read_bytes())}
    sent = await client.post("/api/attachments", files=file)
    assert sent.status_code == 201, sent.text
    folder = app.state.config.data_dir / "attachments"
    read = (folder / f"{sent.json()['id']}.ocr.txt").read_text()
    assert ("New Patient Form" in read) or ("New Member Form" in read), read
    await ask(client, app, sent.json())
    listed = told(runtime, 0)
    assert "places to fill in" in listed
    only_where_the_good_model_reads(tmp_path)
    assert len(unnamed(listed, places)) <= 2, listed
    assert not [name for name in unnamed(listed, places) if "before?" in name], listed

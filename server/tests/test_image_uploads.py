import asyncio
import io
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from PIL import Image, ImageOps

from app.errors import AppError
from app.images.uploads import ImageUploads, is_heif
from tests.test_chat import chat_app as chat_app

FIXTURES = Path(__file__).parent / "fixtures/images"


@pytest.mark.skipif(
    not Path("/usr/bin/sips").exists(), reason="macOS itself converts HEIC pictures"
)
@pytest.mark.parametrize(
    ("filename", "mime"),
    [
        ("fake-renamed.png", "image/png"),
        ("fake-photo.heic", "image/heic"),
        ("fake-photo.HEIF", "application/octet-stream"),
    ],
)
async def test_heic_upload_is_actually_converted_and_temporary_source_removed(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], filename: str, mime: str
) -> None:
    app, client, _ = chat_app
    response = await client.post(
        "/api/attachments",
        files={"file": (filename, (FIXTURES / "fake-synthetic.heic").read_bytes(), mime)},
    )
    assert response.status_code == 201
    item = response.json()
    assert item["kind"] == "image" and item["mime_type"] == "image/jpeg"
    assert item["filename"] == Path(filename).with_suffix(".jpg").name
    content = (await client.get("/api/attachments/" + item["id"])).content
    assert content.startswith(b"\xff\xd8\xff") and not is_heif(content)
    with Image.open(io.BytesIO(content)) as shown:
        assert shown.size == (32, 16)
    assert not list((app.state.config.data_dir / "attachments").glob(".image-convert-*"))


@pytest.mark.skipif(
    not Path("/usr/bin/sips").exists(), reason="macOS itself converts HEIC pictures"
)
@pytest.mark.parametrize("turned", [1, 3, 6, 8])
async def test_a_photo_from_an_iphone_is_kept_whole_and_stands_upright(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI], tmp_path: Path, turned: int
) -> None:
    """Held sideways or upside down, a phone writes down how the picture is to be turned."""
    app, client, _ = chat_app
    upright = Image.new("RGB", (3000, 2400), (40, 90, 160))
    upright.paste((200, 60, 40), (0, 0, 1500, 1200))  # Red is at the top left.
    back = {3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_90}
    back[8] = Image.Transpose.ROTATE_270
    about = Image.Exif()
    about[0x0112] = turned
    held = upright.transpose(back[turned]) if turned in back else upright
    held.save(tmp_path / "held.jpg", quality=92, exif=about)
    subprocess.run(  # noqa: ASYNC221 - a moment, in a test
        ["/usr/bin/sips", "-s", "format", "heic", "held.jpg", "--out", "IMG_0142.HEIC"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    photo = (tmp_path / "IMG_0142.HEIC").read_bytes()
    assert is_heif(photo)
    sent = await client.post("/api/attachments", files={"file": ("IMG_0142.HEIC", photo)})
    assert sent.status_code == 201, sent.text
    item = sent.json()
    assert (item["filename"], item["mime_type"]) == ("IMG_0142.jpg", "image/jpeg")
    folder = app.state.config.data_dir / "attachments"
    for name, size in (("original.jpg", (3000, 2400)), ("jpg", (2048, 1638))):
        with Image.open(folder / f"{item['id']}.{name}") as kept:
            seen = np.asarray(ImageOps.exif_transpose(kept).convert("RGB"))
        assert seen.shape[1::-1] == size, name
        corners = [seen[50, 50], seen[50, -50], seen[-50, 50]]
        assert [int(corner.argmax()) for corner in corners] == [0, 2, 2], name


async def test_regular_image_and_text_uploads_keep_original_bytes(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    _, client, _ = chat_app
    for filename, raw, mime in [
        ("fake.png", (FIXTURES / "fake-synthetic.png").read_bytes(), "image/png"),
        ("fake.txt", b"Synthetic plain text", "text/plain"),
    ]:
        response = await client.post("/api/attachments", files={"file": (filename, raw, mime)})
        assert response.status_code == 201
        assert (await client.get("/api/attachments/" + response.json()["id"])).content == raw


async def test_unreadable_heic_is_actionable_and_leaves_no_file(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],
) -> None:
    app, client, _ = chat_app
    for raw in [b"not an image", b"\0\0\0\x18ftypheic\0\0\0\0heicmif1broken"]:
        response = await client.post(
            "/api/attachments", files={"file": ("fake.heic", raw, "image/heic")}
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "image_unreadable"
        assert "JPEG or PNG" in response.json()["error"]["message"]
    assert not await app.state.store.rows("SELECT id FROM attachments")
    assert not list((app.state.config.data_dir / "attachments").glob(".image-convert-*"))


def test_heif_brand_detection_uses_file_bytes_not_filename() -> None:
    assert is_heif((FIXTURES / "fake-synthetic.heic").read_bytes())
    assert not is_heif((FIXTURES / "fake-synthetic.png").read_bytes())
    assert not is_heif(b"ftypheic")
    assert not is_heif(b"\0\0\0\x18ftypavif\0\0\0\0mif1avif")


@pytest.mark.parametrize("cancel", [False, True])
async def test_codec_timeout_and_cancellation_reap_owned_process(
    monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    original = asyncio.create_subprocess_exec
    children: list[asyncio.subprocess.Process] = []

    async def spawn(*args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        child = await original(sys.executable, "-c", "import time; time.sleep(30)", **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    converter = ImageUploads(timeout=0.05 if not cancel else 30)
    task = asyncio.create_task(converter.command("unused"))
    if cancel:
        while not children:
            await asyncio.sleep(0.001)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        with pytest.raises(AppError, match="Couldn't open"):
            await task
    assert len(children) == 1 and children[0].returncode is not None
    assert not converter.processes


async def test_conversion_limits_and_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    converter = ImageUploads()
    with pytest.raises(AppError, match="20 MB"):
        await converter.convert(b"x" * (20 * 1024**2 + 1), tmp_path)

    async def properties(*args: str) -> bytes:
        return b"pixelWidth: 200000\npixelHeight: 200000\n"

    monkeypatch.setattr(converter, "command", properties)
    with pytest.raises(AppError, match="too large"):
        await converter.convert(b"fake", tmp_path)
    assert not list(tmp_path.glob(".image-convert-*"))
    stale = tmp_path / ".image-convert-fake"
    stale.mkdir()
    (stale / "source.heic").write_bytes(b"fake")
    complete = tmp_path / "fake-completed.png"
    complete.write_bytes(b"keep")
    converter.recover(tmp_path)
    assert not stale.exists() and complete.read_bytes() == b"keep"

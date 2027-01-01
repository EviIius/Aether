"""The full editors (SPEC §F28): which there are, their sealed pages, and what they save.

An editor is a page of its own in a frame that can't reach Aether (craft/page.py). The page
around it is Aether's: it hands the editor a file and brings what it saves here."""

from __future__ import annotations

import asyncio
import logging
import mimetypes
import re
from pathlib import Path

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse

from ..craft.apps import App, Craft, Large
from ..craft.fonts import Fonts, pinned
from ..craft.installed import Installed, asked
from ..craft.kept import lost
from ..craft.page import ASSET, FRAME, sealed
from ..errors import AppError
from ..files.earlier import version
from ..files.service import SAVE_LIMIT, Files, Opened, check, suffix
from ..schemas import (
    CraftApp,
    CraftFont,
    CraftFontFile,
    CraftLarge,
    CraftLost,
    CraftSlot,
    FileInfo,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/craft")
pages = APIRouter(prefix="/craft")
HASHED = re.compile(r"-[0-9a-f]{12,}[._]")
ALWAYS = "public, max-age=31536000, immutable"
mimetypes.add_type("application/wasm", ".wasm")


def editors(request: Request) -> Craft:
    found: Craft = request.app.state.craft
    return found


@router.get("")
async def apps(request: Request) -> list[CraftApp]:
    """The editors that are on this Mac."""
    craft = editors(request)
    fonts = Fonts(craft)
    return [
        CraftApp(
            id=app.id,
            name=app.name,
            version=app.version,
            opens=list(app.opens),
            page=app.path + (f"?{app.query}" if app.query else ""),
            hosted=app.hosted,
            ask=app.ask,
            itself=app.itself,
            dark=app.dark,
            settings=app.settings,
            large=[CraftLarge(**vars(one)) for one in craft.large(app)],
            fonts=[CraftLarge(**vars(one)) for one in await given(fonts, app)],
            fonts_as=app.fonts,
            slot=CraftSlot(**pinned()["own"]) if app.fonts == "own" else None,
        )
        for app in craft.editors()
    ]


async def given(fonts: Fonts, app: App) -> list[Large]:
    try:
        return await asyncio.to_thread(fonts.given, app.fonts)
    except Exception:  # It does without, and looks a little different.
        log.exception("%s's fonts couldn't be made", app.name)
        return []


@router.get("/installed")
async def installed(request: Request) -> list[CraftFont]:
    """The fonts on this Mac. An editor in a page can't see them: Aether hands them over."""
    store: Installed = request.app.state.installed
    return [
        CraftFont(
            name=font.name,
            family=font.family,
            files=[CraftFontFile(id=file.id, bytes=file.bytes) for file in font.files],
        )
        for font in await asyncio.to_thread(store.all)
    ]


@router.get("/asked")
async def wanted(request: Request, ref: str = Query(max_length=120)) -> list[str]:
    """The fonts a file is set in, so that an editor has them before it opens it."""
    store: Files = request.app.state.files
    found = await store.open(ref)
    return await asyncio.to_thread(asked, found.kind, found.data)


@router.get("/installed/{ident}")
async def letters(ident: str, request: Request) -> FileResponse:
    """One of them. They belong to the Mac, and no other page may have them."""
    store: Installed = request.app.state.installed
    file = await asyncio.to_thread(store.file, ident)
    if file is None or not file.path.is_file():
        raise AppError("not_found", "That font isn't there any more.", 404)
    return FileResponse(
        file.path,
        media_type="application/octet-stream",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


async def sent(request: Request) -> bytes:
    """The whole file, as an editor saved it."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > SAVE_LIMIT:
            raise AppError("file_too_large", "The edited file is too large to keep.", 413)
        chunks.append(chunk)
    return b"".join(chunks)


async def opened(request: Request, ref: str, wanted: str) -> Opened:
    store: Files = request.app.state.files
    found = await store.open(ref)
    if version(found.data) != wanted:
        raise AppError(
            "file_changed",
            "This file changed since you opened it. Open it again to see the latest.",
            409,
        )
    return found


@router.post("/trial")
async def trial(
    request: Request,
    ref: str = Query(max_length=120),
    base: str = Query(max_length=64, alias="version"),
) -> CraftLost:
    """What an editor leaves out of a file: this is the file as it saved it right after opening
    it. Nothing is kept of it."""
    data = await sent(request)
    before = await opened(request, ref, base)
    if suffix(before.name) in (".csv", ".tsv"):
        return CraftLost(lost=[])
    return CraftLost(lost=await asyncio.to_thread(lost, before.kind, before.data, data))


@router.put("/file")
async def save(
    request: Request,
    ref: str = Query(max_length=120),
    base: str = Query(max_length=64, alias="version"),
    first: bool = False,
) -> FileInfo:
    """The file as an editor saved it. What it was stays under Earlier versions: always when this
    is the first time since it was opened there."""
    data = await sent(request)
    store: Files = request.app.state.files
    async with store.alone(ref):
        before = await opened(request, ref, base)
        await asyncio.to_thread(check, before.kind, before.name, data)
        saved = await store.save(before, data, over=first)
    return FileInfo.model_validate(saved.info())


@pages.get("/frame.js", include_in_schema=False)
async def frame() -> FileResponse:
    return FileResponse(
        FRAME, media_type="text/javascript", headers={**ASSET, "Cache-Control": "no-cache"}
    )


@pages.get("/fonts/{number}/{path:path}", include_in_schema=False)
async def font(number: str, path: str, request: Request) -> FileResponse:
    fonts = Fonts(editors(request))
    file = (fonts.folder / path).resolve()
    if (
        number != pinned()["version"]
        or not file.is_relative_to(fonts.folder.resolve())
        or not file.is_file()
    ):
        raise AppError("not_found", "Not found.", 404)
    return FileResponse(
        file,
        media_type="application/octet-stream",
        headers={**ASSET, "Cache-Control": ALWAYS},
    )


@pages.get("/{ident}/{number}/{path:path}", include_in_schema=False)
async def page(
    ident: str, number: str, path: str, request: Request, packed: bool = False
) -> Response:
    """An editor's page, and its files. The large ones are kept packed: whoever asks for them
    packed gets them so, and for anybody else the browser unpacks them."""
    found = editors(request).find(ident, number)
    if not found:
        raise AppError("not_found", "Not found.", 404)
    app, folder = found
    if path in ("", "index.html"):
        html = await asyncio.to_thread((folder / "index.html").read_text, "utf-8")
        text, headers = sealed(app, html, request.headers.get("host", ""))
        return HTMLResponse(text, headers=headers)
    file = (folder / path).resolve()
    if not file.is_relative_to(folder.resolve()):
        raise AppError("not_found", "Not found.", 404)
    smaller = Path(f"{file}.gz")
    headers = {**ASSET, "Cache-Control": ALWAYS if HASHED.search(file.name) else "no-cache"}
    if smaller.is_file():
        if packed:
            return FileResponse(smaller, media_type="application/octet-stream", headers=headers)
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        return FileResponse(
            smaller, media_type=kind, headers={**headers, "Content-Encoding": "gzip"}
        )
    if not file.is_file():
        raise AppError("not_found", "Not found.", 404)
    return FileResponse(file, headers=headers)

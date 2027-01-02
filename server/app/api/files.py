"""Aether's file reader: open a file, see it as it looks, change it, keep an edited copy.

Every route names the file by a reader reference (see files/service.py). Reading the model
of a Word, Excel, PowerPoint or text file and saving edits run off the event loop. Edits
carry the version they were made against, so a save never lands on a file that changed
underneath (409). The original is never changed; Back to original drops the edited copy.
None of this is open to a model: these are the app's own routes.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Query, Request, Response, UploadFile
from pydantic_core import to_json

from ..edits import looks, pages
from ..errors import AppError
from ..files import photos, sheet, slides, word
from ..files.earlier import version
from ..files.pictures import TYPES, shown
from ..files.service import (
    SAVE_LIMIT,
    Files,
    Opened,
    check_image,
    check_pdf,
    model_of,
    suffix,
)
from ..images.seen import small
from ..images.uploads import is_heif
from ..office.export import disposition
from ..schemas import (
    DeckDesign,
    DeckDesigned,
    DeckDesignFrom,
    Doc,
    DocCopy,
    DocCreate,
    DocRename,
    DocVersion,
    FileEdit,
    FileInfo,
    FilePicture,
    TableAsked,
    ThingsAsked,
)

router = APIRouter(prefix="/api/files")
docs_router = APIRouter(prefix="/api/docs")
SAFE = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "sandbox; default-src 'none'",
}


def files(request: Request) -> Files:
    found: Files = request.app.state.files
    return found


def checked(opened: Opened, wanted: str) -> None:
    if version(opened.data) != wanted:
        raise AppError(
            "file_changed",
            "This file changed since you opened it. Open it again to see the latest.",
            409,
        )


def edited(opened: Opened, body: FileEdit, find: Callable[[str], bytes]) -> bytes:
    """`find` gives the file of a picture that's put into a document or on a slide."""
    kind = opened.kind
    if kind == "word":
        return word.Word(opened.data, find).apply(body.ops)
    if kind == "slides":
        return slides.Deck(opened.data, find).apply(body.ops)
    if kind == "sheet":
        ext = suffix(opened.name)
        if ext in (".csv", ".tsv"):
            return sheet.Delimited(opened.data, ext).apply(body.edits)
        return sheet.Workbook(opened.data).apply(body.edits)
    if kind == "text":
        if body.text is None:
            raise AppError("bad_input", "Send the file's text.", 422)
        return body.text.encode("utf-8")
    raise AppError("not_editable", "Save this kind of file with its own editor.", 422)


@router.get("/info")
async def info(request: Request, ref: str = Query(max_length=120)) -> FileInfo:
    return FileInfo.model_validate((await files(request).open(ref)).info())


@router.get("/content")
async def content(request: Request, ref: str = Query(max_length=120)) -> Response:
    """The file's bytes as the reader draws them (a PDF, a picture)."""
    opened = await files(request).open(ref)
    kind = TYPES.get(suffix(opened.name)) if opened.kind == "image" else None
    media = kind or ("application/pdf" if opened.kind == "pdf" else "application/octet-stream")
    return Response(
        opened.data,
        media_type=media,
        headers={**SAFE, "Content-Disposition": "attachment", "ETag": version(opened.data)},
    )


@router.get("/model", response_model=dict[str, Any])
async def model(request: Request, ref: str = Query(max_length=120)) -> Response:
    """What the reader draws for a Word document, a workbook, a deck or a text file."""
    opened = await files(request).open(ref)

    def drawn() -> bytes:  # A large sheet is many megabytes: written off the event loop too.
        about = {"version": version(opened.data), "file": opened.info()}
        return to_json({**model_of(opened), **about})

    return Response(await asyncio.to_thread(drawn), media_type="application/json")


@router.post("/edit")
async def edit(body: FileEdit, request: Request) -> FileInfo:
    store = files(request)
    async with store.alone(body.ref):
        opened = await store.open(body.ref)
        checked(opened, body.version)
        source = opened
        if body.base and body.text is None:
            source = await store.built_on(opened, body.base)
        if source is not opened and not body.ops and not body.edits:
            data = source.data  # Everything was taken back.
        else:
            data = await asyncio.to_thread(edited, source, body, store.photos.read)
        saved = await store.save(opened, data, body.base, body.over)
    return FileInfo.model_validate(saved.info())


@router.post("/table", response_model=dict[str, Any])
async def table(body: TableAsked, request: Request) -> dict[str, Any]:
    """How the cells of a table look by its style once rows or columns have come or gone. Nothing
    is saved."""
    store = files(request)
    opened = await store.open(body.ref)
    if opened.kind != "word":
        raise AppError("not_editable", "Only a Word document has tables like that.", 422)
    source = await store.built_on(opened, body.base)
    return await asyncio.to_thread(
        word.framed, source.data, body.ops, body.table, store.photos.read
    )


@router.post("/things", response_model=dict[str, list[Any]])
async def things(body: ThingsAsked, request: Request) -> dict[str, list[Any]]:
    """How what stands on slides looks once it's been made larger, by its name. Nothing is
    saved."""
    return await asyncio.to_thread((await deck(body, request)).looks, body.ops)


@router.post("/slides", response_model=dict[str, Any])
async def drafts(body: ThingsAsked, request: Request) -> dict[str, Any]:
    """How new slides look, from the layouts that are asked for, by what the page calls them.
    Nothing is saved."""
    return await asyncio.to_thread((await deck(body, request)).drafts, body.ops)


async def deck(body: ThingsAsked, request: Request) -> slides.Deck:
    store = files(request)
    opened = await store.open(body.ref)
    if opened.kind != "slides":
        raise AppError("not_editable", "Only a deck has things like that.", 422)
    source = await store.built_on(opened, body.base)
    return slides.Deck(source.data, store.photos.read)


@router.post("/pictures", status_code=201)
async def put_picture(file: UploadFile, request: Request) -> FilePicture:
    """Takes in a picture that's put into a document. It's called by its name from then on: the
    changes that put it there name it, and nothing is saved by this."""
    try:
        data = await file.read(photos.LIMIT + 1)
    finally:
        await file.close()
    if is_heif(data):
        folder = files(request).folder
        data = await request.app.state.image_uploads.convert(data, folder)
    taken = await asyncio.to_thread(files(request).photos.keep, data)
    return FilePicture(name=taken.name, width=taken.width, height=taken.height)


@router.get("/pictures/{name}")
async def put_picture_file(name: str, request: Request) -> Response:
    """One of those, as it was taken in."""
    data = await asyncio.to_thread(files(request).photos.read, name)
    return Response(
        data,
        media_type=TYPES[suffix(name)],
        headers={**SAFE, "Cache-Control": "private, max-age=86400, immutable"},
    )


@router.get("/design")
async def design(request: Request) -> DeckDesigned:
    """Whose design new presentations have: one of his decks', or Aether's own."""
    return DeckDesigned.model_validate({"design": files(request).designs.told()})


@router.put("/design")
async def take_design(body: DeckDesignFrom, request: Request) -> DeckDesign:
    """New presentations get the design of this one: its layouts, fonts, colours and foot."""
    return DeckDesign.model_validate(await files(request).take_design(body.ref))


@router.delete("/design", status_code=204)
async def drop_design(request: Request) -> Response:
    files(request).designs.drop()
    return Response(status_code=204)


@router.put("/content")
async def replace(
    request: Request,
    ref: str = Query(max_length=120),
    base: str = Query(max_length=64, alias="version"),
) -> FileInfo:
    """A PDF or picture as the reader saved it (pdf.js writes the whole PDF)."""
    store = files(request)
    opened = await store.open(ref)
    checked(opened, base)
    if opened.kind not in ("pdf", "image"):
        raise AppError("not_editable", "Save this kind of file with its edits instead.", 422)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > SAVE_LIMIT:
            raise AppError("file_too_large", "The edited file is too large to keep.", 413)
        chunks.append(chunk)
    data = b"".join(chunks)
    if opened.kind == "pdf":
        await asyncio.to_thread(check_pdf, data)
        data = await request.app.state.forms.redrawn(data)
    else:
        await asyncio.to_thread(check_image, data, opened.name)
    async with store.alone(ref):
        opened = await store.open(ref)
        checked(opened, base)
        saved = await store.save(opened, data)
    return FileInfo.model_validate(saved.info())


@router.delete("/edits")
async def revert(request: Request, ref: str = Query(max_length=120)) -> FileInfo:
    """Back to the original: Jake's edited copy goes."""
    store = files(request)
    await store.revert(ref)
    return FileInfo.model_validate((await store.open(ref)).info())


@router.get("/picture")
async def picture(
    request: Request,
    ref: str = Query(max_length=120),
    name: str = Query(max_length=300),
) -> Response:
    """A picture inside a Word document or a deck, by its part name."""
    opened = await files(request).open(ref)
    if opened.kind == "word":
        data = await asyncio.to_thread(lambda: word.Word(opened.data).image(name))
    elif opened.kind == "slides":
        data = await asyncio.to_thread(lambda: slides.Deck(opened.data).image(name))
    elif opened.kind == "sheet" and suffix(opened.name) not in (".csv", ".tsv"):
        data = await asyncio.to_thread(sheet.image, opened.data, name)
    else:
        raise AppError("not_found", "That picture isn't in this file.", 404)
    data, kind = await asyncio.to_thread(shown, name, data)
    return Response(
        data,
        media_type=kind,
        headers={
            **SAFE,
            "Cache-Control": "private, max-age=600",
            # A drawing turned into SVG holds its pictures itself.
            "Content-Security-Policy": SAFE["Content-Security-Policy"] + "; img-src data:",
        },
    )


@router.get("/look")
async def look(
    request: Request,
    ref: str = Query(max_length=120),
    page: int = Query(default=1, ge=1, le=2000),
    wide: int = Query(default=800, ge=40, le=2400),
    v: str = Query(default="", max_length=64),
) -> Response:
    """A picture, or a page of a PDF, made small. With its version in `v` it's kept by the app: a
    file that changes is asked for anew."""
    opened = await files(request).open(ref)
    if opened.kind == "image":
        image = await asyncio.to_thread(small, opened.data, wide)
    elif opened.kind == "pdf":
        tools = request.app.state.edits.tools
        (image,) = await asyncio.to_thread(pages.drawn, opened.data, [page], wide, tools)
    else:
        raise AppError("unsupported_type", "That's for pictures and PDFs.", 422)
    data, kind = await asyncio.to_thread(looks.sent, image)
    kept = "private, max-age=604800, immutable" if v or ref.startswith("made:") else "no-store"
    return Response(data, media_type=kind, headers={**SAFE, "Cache-Control": kept})


@router.get("/download")
async def download(request: Request, ref: str = Query(max_length=120)) -> Response:
    """The file to keep: the edited copy, named "(edited)", or the original."""
    opened = await files(request).open(ref)
    info_now = opened.info()
    return Response(
        opened.data,
        media_type=opened.mime or "application/octet-stream",
        headers={
            "Content-Disposition": disposition(info_now["download"]),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# Files: Aether's own files, made here or kept here, edited in place.


@docs_router.get("")
async def list_docs(request: Request) -> list[Doc]:
    return [Doc.model_validate(item) for item in await files(request).docs()]


@docs_router.post("", status_code=201)
async def create_doc(body: DocCreate, request: Request) -> Doc:
    """A new blank Word document, Excel workbook or PowerPoint deck."""
    return Doc.model_validate(await files(request).create(body.kind, body.name))


@docs_router.post("/upload", status_code=201)
async def upload_doc(file: UploadFile, request: Request) -> Doc:
    chunks: list[bytes] = []
    size = 0
    try:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > SAVE_LIMIT:
                raise AppError("file_too_large", "Files can be up to 100 MB.", 413)
            chunks.append(chunk)
    finally:
        await file.close()
    return Doc.model_validate(await files(request).keep(file.filename or "file", b"".join(chunks)))


@docs_router.post("/copy", status_code=201)
async def copy_doc(body: DocCopy, request: Request) -> Doc:
    """Keep a file the reader opened in Files, as it is now, or a file there as it was."""
    return Doc.model_validate(await files(request).copy(body.ref, body.version))


@docs_router.get("/{ident}/versions")
async def versions(ident: str, request: Request) -> list[DocVersion]:
    """What a file was before, from the newest."""
    store = files(request)
    found = await store.earlier.of(await store.open(f"doc:{ident}"))
    return [DocVersion.model_validate(item) for item in found]


@docs_router.post("/{ident}/versions/{wanted}/restore")
async def restore(ident: str, wanted: str, request: Request) -> FileInfo:
    """Back to what a file was. What it is now is kept as well."""
    return FileInfo.model_validate((await files(request).restore(ident, wanted)).info())


@docs_router.patch("/{ident}")
async def rename_doc(ident: str, body: DocRename, request: Request) -> Doc:
    return Doc.model_validate(await files(request).rename(ident, body.name))


@docs_router.delete("/{ident}", status_code=204)
async def delete_doc(ident: str, request: Request) -> Response:
    await files(request).delete(ident)
    return Response(status_code=204)

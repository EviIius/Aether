"""Aether's file reader: open a file, see it as it looks, change it, keep an edited copy.

Every route names the file by a reader reference (see files/service.py). Reading the model
of a Word, Excel, PowerPoint or text file and saving edits run off the event loop. Edits
carry the version they were made against, so a save never lands on a file that changed
underneath (409). The original is never changed; Back to original drops the edited copy.
None of this is open to a model: these are the app's own routes.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query, Request, Response, UploadFile

from ..errors import AppError
from ..files import sheet, slides, word
from ..files.service import (
    SAVE_LIMIT,
    TEXT_LIMIT,
    Files,
    Opened,
    check_image,
    check_pdf,
    suffix,
    version,
)
from ..office.export import disposition
from ..schemas import Doc, DocCopy, DocCreate, DocRename, FileEdit, FileInfo

router = APIRouter(prefix="/api/files")
docs_router = APIRouter(prefix="/api/docs")
SAFE = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "sandbox; default-src 'none'",
}
PICTURE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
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


def model_of(opened: Opened) -> dict[str, Any]:
    kind = opened.kind
    if kind == "word":
        return word.Word(opened.data).model()
    if kind == "slides":
        return slides.Deck(opened.data).model()
    if kind == "sheet":
        ext = suffix(opened.name)
        if ext in (".csv", ".tsv"):
            return sheet.Delimited(opened.data, ext).model()
        return sheet.Workbook(opened.data).model()
    if kind == "text":
        if len(opened.data) > TEXT_LIMIT:
            raise AppError("file_too_large", "This text file is too large to edit here.", 413)
        try:
            text = opened.data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = opened.data.decode("latin-1")
        return {"kind": "text", "text": text}
    raise AppError("not_editable", "Aether shows this kind of file as it is.", 422)


def edited(opened: Opened, body: FileEdit) -> bytes:
    kind = opened.kind
    if kind == "word":
        return word.Word(opened.data).apply(body.ops)
    if kind == "slides":
        return slides.Deck(opened.data).apply(body.ops)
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
    kind = PICTURE_TYPES.get(suffix(opened.name)) if opened.kind == "image" else None
    media = kind or ("application/pdf" if opened.kind == "pdf" else "application/octet-stream")
    return Response(
        opened.data,
        media_type=media,
        headers={**SAFE, "Content-Disposition": "attachment", "ETag": version(opened.data)},
    )


@router.get("/model")
async def model(request: Request, ref: str = Query(max_length=120)) -> dict[str, Any]:
    """What the reader draws for a Word document, a workbook, a deck or a text file."""
    opened = await files(request).open(ref)
    drawn = await asyncio.to_thread(model_of, opened)
    return {**drawn, "version": version(opened.data), "file": opened.info()}


@router.post("/edit")
async def edit(body: FileEdit, request: Request) -> FileInfo:
    store = files(request)
    opened = await store.open(body.ref)
    checked(opened, body.version)
    data = await asyncio.to_thread(edited, opened, body)
    saved = await store.save(opened, data)
    return FileInfo.model_validate(saved.info())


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
    else:
        await asyncio.to_thread(check_image, data, opened.name)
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
    else:
        raise AppError("not_found", "That picture isn't in this file.", 404)
    return Response(
        data,
        media_type=PICTURE_TYPES.get(suffix(name), "application/octet-stream"),
        headers={**SAFE, "Cache-Control": "private, max-age=600"},
    )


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
    """Keep a file the reader opened in Files, as it is now."""
    return Doc.model_validate(await files(request).copy(body.ref))


@docs_router.patch("/{ident}")
async def rename_doc(ident: str, body: DocRename, request: Request) -> Doc:
    return Doc.model_validate(await files(request).rename(ident, body.name))


@docs_router.delete("/{ident}", status_code=204)
async def delete_doc(ident: str, request: Request) -> Response:
    await files(request).delete(ident)
    return Response(status_code=204)

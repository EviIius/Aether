import asyncio
import hashlib
import os
import sqlite3
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, FastAPI, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sse_starlette.sse import EventSourceResponse

from ..db import chats, messages
from ..db.connections import now, uid
from ..errors import AppError
from ..library import files
from ..library.files import TYPES
from ..library.ingest import Library
from ..library.sites import Sites, canonical
from ..office import export
from ..schemas import (
    LibraryCollection,
    LibraryCollectionInfo,
    LibraryDelete,
    LibraryDocument,
    LibraryIndex,
    LibraryMove,
    LibrarySave,
    LibrarySelection,
    LibrarySite,
    LibrarySiteInput,
    LibraryText,
)
from ..search import cache

router = APIRouter(prefix="/api/library")
LIMIT = 100 * 1024**2


def manager(request: Request) -> Library:
    return request.app.state.library  # type: ignore[no-any-return]


@router.get("")
async def index(request: Request) -> LibraryIndex:
    return LibraryIndex.model_validate(await manager(request).snapshot())


@router.post("/embedding")
async def embedding(body: LibrarySelection, request: Request) -> LibraryIndex:
    choice = body.embedding.model_dump() if body.embedding else None
    return LibraryIndex.model_validate(await manager(request).configure(choice))


@router.get("/events")
async def events(request: Request, after: int = 0) -> EventSourceResponse:
    try:
        cursor = max(0, int(request.headers.get("Last-Event-ID", str(after))))
    except ValueError:
        raise AppError("validation_error", "Invalid event cursor.", 422) from None
    return EventSourceResponse(
        manager(request).events(cursor), ping=15, headers={"Cache-Control": "no-store"}
    )


@router.post("/documents", status_code=201, response_model=LibraryDocument)
async def upload(
    file: UploadFile, request: Request, collection_id: str | None = Form(None)
) -> LibraryDocument | JSONResponse:
    library = manager(request)
    identifier = uid()
    filename = Path(file.filename or "File").name
    suffix = Path(filename).suffix.lower()
    target = library.folder / (identifier + suffix)
    partial = target.with_suffix(suffix + ".part")
    inserted = False
    try:
        if not library.available:
            raise AppError("library_unavailable", "Library needs SQLite extension support.", 503)
        if suffix not in TYPES or len(filename) > 512 or any(ord(c) < 32 for c in filename):
            raise AppError(
                "unsupported_type", "Choose PDF, Word, Markdown, UTF-8 text or HTML.", 422
            )
        # Share the mutation lock, not the background job's embedding capacity.
        async with library.control:
            if collection_id and not await library.store.one(
                "SELECT id FROM library_collections WHERE id=?", (collection_id,)
            ):
                raise AppError("not_found", "Collection not found.", 404)
            total = 0
            digest = hashlib.sha256()
            with partial.open("xb") as destination:
                partial.chmod(0o600)
                while data := await file.read(1024 * 1024):
                    total += len(data)
                    if total > LIMIT:
                        raise AppError(
                            "library_too_large", "Library files can be up to 100 MB.", 413
                        )
                    digest.update(data)
                    await asyncio.to_thread(destination.write, data)
                destination.flush()
                syncing = asyncio.create_task(asyncio.to_thread(os.fsync, destination.fileno()))
                try:
                    await asyncio.shield(syncing)
                except asyncio.CancelledError:
                    await syncing
                    raise
            answer = await files.record(
                library,
                identifier,
                filename,
                partial,
                target,
                total,
                digest.hexdigest(),
                collection_id,
            )
            if isinstance(answer, files.Duplicate):
                return duplicate(answer)
            inserted = True
            library.resume()
        return answer
    finally:
        partial.unlink(missing_ok=True)
        if not inserted:
            target.unlink(missing_ok=True)
        await file.close()


async def saved_text(body: LibrarySave, app: FastAPI) -> tuple[str, str]:
    """The Markdown to save and its file name: the answer with its sources listed, or the
    text of one of its web sources, read the way the agent reads pages."""
    store = app.state.store
    message = await messages.message(store, body.message_id)
    if (
        message.role != "assistant"
        or message.kind != "text"
        or message.status == "streaming"
        or not message.content.strip()
    ):
        raise AppError("validation_error", "Only a finished answer can be saved.", 422)
    sources = (await messages.sources(store, message.chat_id)).get(message.id, [])
    if body.source is None:
        chat = await chats.chat(store, message.chat_id)
        title = export.title_of(message.content, chat)
        markdown = export.with_sources(message.content, sources, "docx")
        if not message.content.lstrip().startswith("# "):
            markdown = f"# {title}\n\n{markdown}"
        return markdown, export.filename(title, "md")
    source = next((s for s in sources if s.n == body.source), None)
    if source is None:
        raise AppError("not_found", "That source isn't in this answer.", 404)
    if source.kind == "document":
        raise AppError("validation_error", "That source is already in your Library.", 422)
    try:
        page = await cache.read(store, source.url, 7, app.state.search.fixtures)
    except Exception as exc:  # noqa: BLE001 - any reader failure is the same to the user
        raise AppError("page_unreadable", "That page couldn't be read just now.", 502) from exc
    if not page.text.strip():
        raise AppError("page_unreadable", "That page has no text to save.", 422)
    title = page.title or source.title or source.domain
    where = page.url or source.url
    return f"# {title}\n\n<{where}>\n\n{page.text.strip()}\n", export.filename(title, "md")


@router.post("/save", status_code=201, response_model=LibraryDocument)
async def save(body: LibrarySave, request: Request) -> LibraryDocument | JSONResponse:
    """An answer (meeting notes are answers too), or one of its web sources, saved into the
    Library as Markdown, so the agent can search it later. Saving the same text twice
    answers 409 with the document that has it."""
    return await keep(request.app, body)


async def keep(app: FastAPI, body: LibrarySave) -> LibraryDocument | JSONResponse:
    """What `save` does, for routines filing their results too."""
    library: Library = app.state.library
    if not library.available:
        raise AppError("library_unavailable", "Library needs SQLite extension support.", 503)
    markdown, filename = await saved_text(body, app)
    answer = await files.add_markdown(library, filename, markdown, body.collection_id)
    return duplicate(answer) if isinstance(answer, files.Duplicate) else answer


def duplicate(found: files.Duplicate) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "error": {
                "code": "document_duplicate",
                "message": "This file is already in the Library.",
                "document_id": found.document_id,
            }
        },
    )


@router.get("/sites")
async def site_list(request: Request) -> list[LibrarySite]:
    sites: Sites = request.app.state.sites
    return await sites.all()


@router.post("/sites", status_code=201)
async def add_site(body: LibrarySiteInput, request: Request) -> LibrarySite:
    """A site to read into the Library (its pages on the same host, as robots.txt allows),
    or an RSS or Atom feed whose items land there. Reading starts in the background."""
    library = manager(request)
    sites: Sites = request.app.state.sites
    if not library.available:
        raise AppError("library_unavailable", "Library needs SQLite extension support.", 503)
    url = canonical(body.url)
    if not url:
        raise AppError("validation_error", "Use the page's full https:// address.", 422)
    if body.collection_id and not await library.store.one(
        "SELECT id FROM library_collections WHERE id=?", (body.collection_id,)
    ):
        raise AppError("not_found", "Collection not found.", 404)
    if await library.store.one(
        "SELECT id FROM library_sites WHERE kind=? AND url=?", (body.kind, url)
    ):
        raise AppError("site_exists", "That's already in your Library.", 409)
    identifier, stamp = uid(), now()
    await library.store.execute(
        "INSERT INTO library_sites(id,kind,url,title,collection_id,max_pages,refresh_days,"
        "status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,'queued',?,?)",
        (
            identifier,
            body.kind,
            url,
            urlsplit(url).hostname or url,
            body.collection_id,
            body.max_pages,
            body.refresh_days,
            stamp,
            stamp,
        ),
    )
    sites.wake.set()
    await sites.changed()
    return await sites.site(identifier)


@router.post("/sites/{identifier}/read", status_code=202)
async def read_site(identifier: str, request: Request) -> LibrarySite:
    """Read a site or feed again now (pages that changed replace their copies)."""
    sites: Sites = request.app.state.sites
    await sites.site(identifier)
    await sites.store.execute(
        "UPDATE library_sites SET status='queued',detail=NULL,updated_at=? "
        "WHERE id=? AND status!='reading'",
        (now(), identifier),
    )
    sites.wake.set()
    await sites.changed()
    return await sites.site(identifier)


@router.delete("/sites/{identifier}", status_code=204)
async def remove_site(identifier: str, request: Request, documents: bool = True) -> None:
    """Stop reading a site or feed; its pages leave the Library too unless `documents` is
    false."""
    library = manager(request)
    sites: Sites = request.app.state.sites
    await sites.site(identifier)
    kept = await library.store.rows(
        "SELECT document_id FROM library_site_pages WHERE site_id=? AND document_id IS NOT NULL",
        (identifier,),
    )
    await library.store.execute("DELETE FROM library_sites WHERE id=?", (identifier,))
    if documents:
        for row in kept:
            try:
                await library.delete(str(row["document_id"]))
            except AppError:
                pass  # Removed by hand already.
    await sites.changed()


@router.patch("/documents/{identifier}", status_code=204)
async def move(identifier: str, body: LibraryMove, request: Request) -> None:
    library = manager(request)
    async with library.control:
        if not await library.store.one(
            "SELECT id FROM library_documents WHERE id=?", (identifier,)
        ):
            raise AppError("not_found", "File not found.", 404)
        if body.collection_id and not await library.store.one(
            "SELECT id FROM library_collections WHERE id=?", (body.collection_id,)
        ):
            raise AppError("not_found", "Collection not found.", 404)
        await library.store.execute(
            "UPDATE library_documents SET collection_id=?,updated_at=? WHERE id=?",
            (body.collection_id, now(), identifier),
        )
        await library.emit("library.changed", {})


@router.delete("/documents/{identifier}", status_code=204)
async def delete(identifier: str, request: Request) -> None:
    await manager(request).delete(identifier)


@router.post("/documents/{identifier}/reindex", status_code=204)
async def retry(identifier: str, request: Request) -> None:
    await manager(request).reindex(identifier)


@router.post("/reindex", status_code=204)
async def reindex(request: Request) -> None:
    await manager(request).reindex()


@router.get("/documents/{identifier}/file")
async def original(identifier: str, request: Request) -> FileResponse:
    library = manager(request)
    row = await library.store.one("SELECT * FROM library_documents WHERE id=?", (identifier,))
    if not row:
        raise AppError("not_found", "File not found.", 404)
    path = library.folder / Path(row["path"]).name
    if not path.is_file():
        raise AppError("not_found", "Original file unavailable.", 404)
    encoded_name = quote(row["filename"], safe="")
    disposition = "inline" if row["mime_type"] == "application/pdf" else "attachment"
    return FileResponse(
        path,
        media_type=row["mime_type"],
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{encoded_name}",
        },
    )


@router.get("/documents/{identifier}/text")
async def text(identifier: str, request: Request, response: Response) -> LibraryText:
    library = manager(request)
    row = await library.store.one(
        "SELECT extracted_text FROM library_documents WHERE id=?", (identifier,)
    )
    if not row:
        raise AppError("not_found", "File not found.", 404)
    response.headers["Cache-Control"] = "private, no-store"
    return LibraryText(text=row["extracted_text"] or "")


async def save_collection(
    body: LibraryCollection, library: Library, identifier: str | None
) -> LibraryCollectionInfo:
    name = body.name.strip()
    if not name:
        raise AppError("validation_error", "Enter a collection name.", 422)
    async with library.control:
        stamp = now()
        if identifier and not await library.store.one(
            "SELECT id FROM library_collections WHERE id=?", (identifier,)
        ):
            raise AppError("not_found", "Collection not found.", 404)
        try:
            if identifier:
                await library.store.execute(
                    "UPDATE library_collections SET name=?,updated_at=? WHERE id=?",
                    (name, stamp, identifier),
                )
            else:
                identifier = uid()
                await library.store.execute(
                    "INSERT INTO library_collections VALUES (?,?,?,?)",
                    (identifier, name, stamp, stamp),
                )
        except sqlite3.IntegrityError:
            raise AppError(
                "collection_duplicate", "A collection already uses this name.", 409
            ) from None
        await library.emit("library.changed", {})
        row = await library.store.one("SELECT * FROM library_collections WHERE id=?", (identifier,))
        return LibraryCollectionInfo.model_validate(row)


@router.post("/collections", status_code=201)
async def create_collection(body: LibraryCollection, request: Request) -> LibraryCollectionInfo:
    return await save_collection(body, manager(request), None)


@router.patch("/collections/{identifier}")
async def rename_collection(
    identifier: str, body: LibraryCollection, request: Request
) -> LibraryCollectionInfo:
    return await save_collection(body, manager(request), identifier)


@router.delete("/collections/{identifier}", status_code=204)
async def delete_collection(identifier: str, request: Request) -> None:
    library = manager(request)
    async with library.control:
        if not await library.store.one(
            "SELECT id FROM library_collections WHERE id=?", (identifier,)
        ):
            raise AppError("not_found", "Collection not found.", 404)
        await library.store.execute("DELETE FROM library_collections WHERE id=?", (identifier,))
        await library.emit("library.changed", {})


@router.delete("", status_code=204)
async def clear(body: LibraryDelete, request: Request) -> None:
    if body.confirmation != "DELETE":
        raise AppError("validation_error", "Type DELETE to remove all Library files.", 422)
    await manager(request).delete()

import asyncio
import io
import json
import mimetypes
import shutil
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Form, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.types import Message as ASGIMessage

from ..db import attachments as records
from ..db.connections import now, uid
from ..documents import ocr
from ..documents.extract import UPLOAD_LIMIT, error, with_fields
from ..documents.kinds import DOCUMENT, DOCUMENT_TYPES, MACROS, TEXT
from ..errors import AppError, error_response
from ..files.current import current
from ..forms.service import companions
from ..images.seen import for_models
from ..images.uploads import HEIF_EXTENSIONS, is_heif, unreadable
from ..schemas import Attachment, AttachmentFrom, DocumentText
from ..transcribe.engine import AUDIO
from ..transcribe.jobs import TranscriptionManager

router = APIRouter(prefix="/api/attachments")
AUDIO_LIMIT = 4 * 1024**3
EDIT_BODY_LIMIT = 40 * 1024**2 + 65536  # Original + optional bounded browser PNG.


class UploadSpaceGuard:
    """Check disk headroom before Starlette's multipart parser consumes the body."""

    def __init__(self, app: ASGIApp, data_dir: Path) -> None:
        self.app, self.data_dir = app, data_dir.expanduser()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        edit_upload = (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"].startswith("/api/chats/")
            and scope["path"].endswith("/image-references")
        )
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and (
                scope["path"]
                in ("/api/attachments", "/api/library/documents", "/api/docs/upload", "/api/share")
                or (scope["path"].startswith("/api/folders/") and scope["path"].endswith("/files"))
                or (
                    scope["path"].startswith("/api/chats/")
                    and scope["path"].endswith("/image-references")
                )
            )
        ):
            headers = dict(scope["headers"])
            try:
                length = int(headers.get(b"content-length", b"0"))
            except ValueError:
                length = 0
            if edit_upload and length > EDIT_BODY_LIMIT:
                await error_response("file_too_large", "Choose a photo up to 20 MB.", 413)(
                    scope, receive, send
                )
                return
            self.data_dir.mkdir(parents=True, exist_ok=True)
            if length and shutil.disk_usage(self.data_dir).free < length + 5 * 1024**3:
                await error_response(
                    "disk_full",
                    "There isn't enough free space on the Mac for this file."
                    if scope["path"] != "/api/attachments"
                    else "There isn't enough free space on the Mac for this recording.",
                    507,
                )(scope, receive, send)
                return
        consumed = 0

        async def bounded_receive() -> ASGIMessage:
            nonlocal consumed
            message = await receive()
            consumed += len(message.get("body", b""))
            if consumed > EDIT_BODY_LIMIT:
                raise HTTPException(413, "Choose a photo up to 20 MB.")
            return message

        await self.app(scope, bounded_receive if edit_upload else receive, send)


@router.post("", status_code=201)
async def upload(
    file: UploadFile, request: Request, channels: Literal["mix", "split"] = Form("mix")
) -> Attachment:
    filename = Path(file.filename or "attachment").name
    suffix = Path(filename).suffix.lower()
    image = suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif"} | HEIF_EXTENSIONS
    if suffix in AUDIO:
        manager: TranscriptionManager = request.app.state.transcription
        status = await manager.engine.status()
        if not status.ready or suffix not in status.audio_extensions:
            raise AppError(
                "transcription_unavailable", "Recordings need the transcription engine", 422
            )
        identifier = uid()
        relative = f"attachments/{identifier}{suffix}"
        target = request.app.state.config.data_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(target.suffix + ".part")
        total = 0
        try:
            with partial.open("xb") as destination:
                partial.chmod(0o600)
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > AUDIO_LIMIT:
                        raise AppError("audio_too_large", "Recordings can be up to 4 GB.", 413)
                    await asyncio.to_thread(destination.write, chunk)
            partial.replace(target)
            mime = mimetypes.guess_type("recording" + suffix)[0] or "application/octet-stream"
            await request.app.state.store.execute(
                "INSERT INTO attachments(id,kind,filename,mime_type,bytes,path,"
                "created_at) VALUES (?,'audio',?,?,?,?,?)",
                (identifier, filename, mime, total, relative, now()),
            )
            return await manager.start(identifier, channels)
        except BaseException:
            partial.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            await request.app.state.store.execute(
                "DELETE FROM attachments WHERE id=?", (identifier,)
            )
            raise
        finally:
            await file.close()
    if suffix in DOCUMENT:
        return await upload_document(file, request, filename, suffix)
    if not image and suffix not in TEXT:
        raise AppError(
            "unsupported_type",
            "Choose an image, a text file, a PDF, a Word, Excel or PowerPoint file, or a "
            "recording.",
            422,
        )
    limit = 20 * 1024 * 1024 if image else 512 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError("file_too_large", "Image limit is 20 MB; text file limit is 512 KB.", 413)
    mime, whole, ending = "text/plain", b"", suffix
    if image:
        if is_heif(data):
            data = await request.app.state.image_uploads.whole(
                data, request.app.state.config.data_dir / "attachments"
            )
            filename = str(Path(filename).with_suffix(".jpg"))
            suffix = ending = ".jpg"
        elif suffix in HEIF_EXTENSIONS:
            raise unreadable()
        signatures = [
            (b"\x89PNG\r\n\x1a\n", "image/png"),
            (b"\xff\xd8\xff", "image/jpeg"),
            (b"GIF8", "image/gif"),
        ]
        mime = next((m for signature, m in signatures if data.startswith(signature)), "")
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            mime = "image/webp"
        if not mime:
            raise AppError("unsupported_type", "The file is not a supported image.", 422)
        if seen := await asyncio.to_thread(for_models, data):
            whole, (data, ending) = data, seen
            mime = "image/png" if ending == ".png" else "image/jpeg"
    else:
        try:
            data.decode("utf-8")
        except UnicodeError:
            raise AppError("unsupported_type", "Text files must be UTF-8.", 422) from None
    identifier = uid()
    relative = f"attachments/{identifier}{ending}"
    path = request.app.state.config.data_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)
    if whole:  # The photo itself, beside what a model sees of it.
        beside = path.with_name(f"{identifier}.original{suffix}")
        await asyncio.to_thread(beside.write_bytes, whole)
        beside.chmod(0o600)
    attachment = Attachment(
        id=identifier,
        kind="image" if image else "text",
        filename=filename,
        mime_type=mime,
        bytes=len(whole or data),
    )
    await request.app.state.store.execute(
        "INSERT INTO attachments(id,kind,filename,mime_type,bytes,path,created_at"
        ") VALUES (?,?,?,?,?,?,?)",
        (identifier, attachment.kind, filename, mime, attachment.bytes, relative, now()),
    )
    if image and ocr.available():
        await recognize_photo(request, path)
    return attachment


@router.post("/from", status_code=201)
async def pick(body: AttachmentFrom, request: Request) -> Attachment:
    """A file Aether has, attached by its name. It is that file, not a copy of it: changes
    drafted in the chat go there, and what the chat reads follows it (files/current.py)."""
    opened = await request.app.state.files.open(body.ref)
    file = UploadFile(io.BytesIO(opened.data), filename=opened.name)
    item = await upload(file, request, "mix")
    await request.app.state.store.execute(
        "UPDATE attachments SET origin=? WHERE id=?", (body.ref, item.id)
    )
    return item.model_copy(update={"origin": body.ref})


async def recognize_photo(request: Request, path: Path) -> None:
    """Best effort: the text in a photo, kept beside it for the model to read exactly.

    A receipt or a W-2 photographed with the phone: the model still sees the image, and the
    recognized text gives it every digit as printed. Nothing is lost if this fails.
    """
    try:
        result = await request.app.state.documents.extract(path, path.suffix.lower())
    except AppError:
        return
    text = path.with_name(path.name.split(".", 1)[0] + ".ocr.txt")
    with text.open("x", encoding="utf-8") as destination:
        text.chmod(0o600)
        destination.write(result.text)


async def upload_document(
    file: UploadFile, request: Request, filename: str, suffix: str
) -> Attachment:
    identifier = uid()
    folder = request.app.state.config.data_dir / "attachments"
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / f"{identifier}{suffix}.part"
    target = folder / f"{identifier}.txt"
    partial = target.with_suffix(".txt.part")
    try:
        size = 0
        with source.open("xb") as destination:
            source.chmod(0o600)
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > UPLOAD_LIMIT:
                    raise error("document_too_large")
                destination.write(chunk)
        result = await request.app.state.documents.extract(source, suffix, True)
        text = result.text.encode("utf-8")
        with partial.open("xb") as destination:
            partial.chmod(0o600)
            destination.write(text)
        partial.replace(target)
        mime = DOCUMENT_TYPES[suffix]
        meta: dict[str, object] = {
            "source": MACROS.get(suffix, suffix)[1:],
            "pages": result.pages,
            "chars": result.chars,
        }
        if result.recognized_pages:
            meta["recognized_pages"] = result.recognized_pages
        if suffix == ".pdf" and result.form_fields:
            # Keep a fillable form's original so the form filler can fill a copy of it. Of a
            # printed one, that's the copy with a field at every blank; it stays beside.
            if result.found_fields:
                with_fields(source).replace(folder / f"{identifier}.pdf")
                source.replace(folder / f"{identifier}.original.pdf")
                meta["found_fields"] = True
            else:
                source.replace(folder / f"{identifier}.pdf")
            meta["form_fields"] = result.form_fields
            meta["original"] = f"attachments/{identifier}.pdf"
        else:
            # The file itself, for the reader to open, change and download.
            source.replace(folder / f"{identifier}.original{suffix}")
            meta["original"] = f"attachments/{identifier}.original{suffix}"
        await request.app.state.store.execute(
            "INSERT INTO attachments(id,kind,filename,mime_type,bytes,path,created_at,meta_json) "
            "VALUES (?,'text',?,?,?,?,?,?)",
            (
                identifier,
                filename,
                mime,
                len(text),
                f"attachments/{identifier}.txt",
                now(),
                json.dumps(meta),
            ),
        )
        return await records.attachment(request.app.state.store, identifier)
    except BaseException:
        target.unlink(missing_ok=True)
        (folder / f"{identifier}.pdf").unlink(missing_ok=True)
        (folder / f"{identifier}.original{suffix}").unlink(missing_ok=True)
        await request.app.state.store.execute("DELETE FROM attachments WHERE id=?", (identifier,))
        raise
    finally:
        source.unlink(missing_ok=True)
        with_fields(source).unlink(missing_ok=True)
        partial.unlink(missing_ok=True)
        await file.close()


@router.get("/{identifier}/text")
async def document_text(identifier: str, request: Request) -> DocumentText:
    item = await records.attachment(request.app.state.store, identifier)
    if not item.document:
        raise AppError("unsupported_type", "This attachment is not a document.", 422)
    row = await request.app.state.store.one(
        "SELECT path FROM attachments WHERE id=?", (identifier,)
    )
    assert row is not None
    root = request.app.state.config.data_dir.resolve()
    path = (root / str(row["path"])).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise AppError("not_found", "Document text not found.", 404)
    return DocumentText(text=current(path).read_text())


@router.get("/pending")
async def pending(request: Request) -> list[Attachment]:
    store = request.app.state.store
    return [
        await records.attachment(store, str(row["id"]))
        for row in await store.rows(
            "SELECT id FROM attachments WHERE kind='audio' AND message_id IS NU"
            "LL ORDER BY created_at DESC,id DESC"
        )
    ]


@router.delete("/{identifier}", status_code=204)
async def remove(identifier: str, request: Request) -> None:
    await request.app.state.transcription.remove(identifier)
    # Only reached for a real, unsent attachment: its kept form and photo text go with it.
    for path in companions(request.app.state.config.data_dir, identifier):
        path.unlink(missing_ok=True)


@router.get("/{identifier}/info")
async def info(identifier: str, request: Request) -> Attachment:
    return await records.attachment(request.app.state.store, identifier)


@router.get("/{identifier}")
async def get(identifier: str, request: Request) -> FileResponse:
    row = await request.app.state.store.one("SELECT * FROM attachments WHERE id=?", (identifier,))
    if not row:
        raise AppError("not_found", "Attachment not found.", 404)
    path = request.app.state.config.data_dir / str(row["path"])
    if not row["audio_available"] or not path.is_file():
        raise AppError(
            "audio_removed", "The audio was removed; the transcript is still available.", 404
        )
    return FileResponse(
        path,
        media_type="text/plain" if row["meta_json"] else str(row["mime_type"]),
        filename=Path(str(row["filename"])).stem + ".txt"
        if row["meta_json"]
        else str(row["filename"]),
    )

"""Which file a reader reference names, and Jake's edited copy of it.

A reference is `attachment:<id>` (a file sent in a chat), `library:<id>` (a Library
document), `answer:<message id>:docx|xlsx` (a file made from an answer) or `form:<draft id>`
(a filled copy of a PDF form). The original is never changed: saving writes an edited copy
under `<data>/files/`, which the reader opens and Download gives until Jake goes back to the
original.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import mimetypes
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..db import chats, messages
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..forms import service as forms
from ..office import export

REF = re.compile(
    r"^(attachment|library|form):([A-Za-z0-9_-]{1,64})$|^answer:([A-Za-z0-9_-]{1,64}):(docx|xlsx)$"
)
WORD = {".docx"}
SHEET = {".xlsx", ".csv", ".tsv"}
SLIDES = {".pptx"}
PDF = {".pdf"}
IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
TEXT = {
    ".txt", ".md", ".json", ".yaml", ".yml", ".html", ".css", ".js", ".ts", ".tsx", ".py",
    ".sql", ".sh", ".log", ".jsx", ".xml", ".toml", ".ini", ".go", ".rs", ".java", ".c",
    ".cpp", ".h", ".rb", ".swift", ".kt", ".tex", ".srt", ".vtt",
}  # fmt: skip
TEXT_LIMIT = 2 * 1024**2  # Text files the reader opens for editing.
SAVE_LIMIT = 100 * 1024**2


def not_found() -> AppError:
    return AppError("not_found", "That file isn't available.", 404)


def suffix(name: str) -> str:
    dot = name.rfind(".")
    return name[dot:].lower() if dot > 0 else ""


def kind_of(name: str) -> str:
    ext = suffix(name)
    if ext in WORD:
        return "word"
    if ext in SHEET:
        return "sheet"
    if ext in SLIDES:
        return "slides"
    if ext in PDF:
        return "pdf"
    if ext in IMAGE:
        return "image"
    if ext in TEXT:
        return "text"
    return "other"


def mime_of(name: str) -> str:
    ext = suffix(name)
    return (
        {
            ".docx": export.MIME["docx"],
            ".xlsx": export.MIME["xlsx"],
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            ".csv": "text/csv",
            ".tsv": "text/tab-separated-values",
            ".md": "text/markdown",
        }.get(ext)
        or mimetypes.types_map.get(ext)
        or "application/octet-stream"
    )


def version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def edited_name(name: str) -> str:
    ext = suffix(name)
    stem = name[: -len(ext)] if ext else name
    stem = re.sub(r" \(edited\)$", "", stem)
    return f"{stem} (edited){ext}"


@dataclass
class Opened:
    ref: str
    name: str
    mime: str
    data: bytes
    edited: bool
    updated_at: str | None

    @property
    def kind(self) -> str:
        return kind_of(self.name)

    def info(self) -> dict[str, Any]:
        kind = self.kind
        return {
            "ref": self.ref,
            "name": self.name,
            "kind": kind,
            "mime": self.mime,
            "bytes": len(self.data),
            "version": version(self.data),
            "edited": self.edited,
            "updated_at": self.updated_at,
            "editable": kind in ("word", "sheet", "slides", "pdf", "image")
            or (kind == "text" and len(self.data) <= TEXT_LIMIT),
            "download": edited_name(self.name) if self.edited else self.name,
        }


class Files:
    def __init__(self, store: Store, data_dir: Path, library_folder: Path | None = None) -> None:
        self.store = store
        self.data_dir = data_dir.expanduser()
        self.folder = self.data_dir / "files"
        self.library_folder = library_folder

    async def original(self, ref: str) -> tuple[str, str, bytes]:
        """The file as it was: (name, mime type, bytes)."""
        match = REF.match(ref)
        if not match:
            raise AppError("bad_input", "That isn't a file Aether knows.", 422)
        if match.group(3):
            return await self.answer(match.group(3), match.group(4))
        source, ident = match.group(1), match.group(2)
        if source == "attachment":
            row = await self.store.one("SELECT * FROM attachments WHERE id=?", (ident,))
            if not row or row["kind"] == "audio":
                raise not_found()
            meta = json.loads(row["meta_json"]) if row.get("meta_json") else {}
            if meta:
                # A document: its text is what the model reads; the file itself is kept
                # beside it (since the reader; older documents kept only their text).
                original = str(meta.get("original") or "")
                if not original.startswith("attachments/"):
                    raise AppError(
                        "file_not_kept",
                        "Aether kept only this document's text. Attach it again to open it.",
                        404,
                    )
                path = self.data_dir / original
                return str(row["filename"]), str(row["mime_type"]), await read(path)
            path = self.data_dir / str(row["path"])
            return str(row["filename"]), str(row["mime_type"]), await read(path)
        if source == "library":
            row = await self.store.one("SELECT * FROM library_documents WHERE id=?", (ident,))
            if not row or self.library_folder is None:
                raise not_found()
            path = self.library_folder / Path(str(row["path"])).name
            return str(row["filename"]), str(row["mime_type"]), await read(path)
        row = await self.store.one("SELECT * FROM form_drafts WHERE id=?", (ident,))
        if not row or row["status"] != "saved":
            raise not_found()
        path = forms.filled(self.data_dir, str(row["attachment_id"]), ident)
        name = str(row["filename"])
        stem = name[:-4] if name.lower().endswith(".pdf") else name
        return f"{stem} (filled).pdf", "application/pdf", await read(path)

    async def answer(self, ident: str, kind: str) -> tuple[str, str, bytes]:
        message = await messages.message(self.store, ident)
        if message.role != "assistant" or message.kind != "text" or not message.content.strip():
            raise not_found()
        if message.status == "streaming":
            raise AppError("file_not_ready", "This answer is still being written.", 409)
        chat = await chats.chat(self.store, message.chat_id)
        sources = (await messages.sources(self.store, message.chat_id)).get(message.id, [])
        body, name = await asyncio.to_thread(export.answer, message, chat, sources, kind)
        return name, export.MIME[kind], body

    async def open(self, ref: str) -> Opened:
        """The file as Jake last saved it, else the original."""
        name, mime, data = await self.original(ref)
        row = await self.store.one("SELECT * FROM file_edits WHERE ref=?", (ref,))
        if row:
            path = self.data_dir / str(row["path"])
            if path.is_file():
                return Opened(ref, name, mime, await read(path), True, str(row["updated_at"]))
        return Opened(ref, name, mime, data, False, None)

    async def save(self, opened: Opened, data: bytes) -> Opened:
        if len(data) > SAVE_LIMIT:
            raise AppError("file_too_large", "The edited file is too large to keep.", 413)
        row = await self.store.one("SELECT * FROM file_edits WHERE ref=?", (opened.ref,))
        folder = self.folder / (row["path"].split("/")[1] if row else uid())
        relative = f"files/{folder.name}/{safe_name(opened.name)}"
        target = self.data_dir / relative
        await asyncio.to_thread(write, target, data)
        moment = now()
        if row:
            await self.store.execute(
                "UPDATE file_edits SET path=?, bytes=?, updated_at=? WHERE ref=?",
                (relative, len(data), moment, opened.ref),
            )
            old = self.data_dir / str(row["path"])
            if old != target:
                old.unlink(missing_ok=True)
        else:
            await self.store.execute(
                "INSERT INTO file_edits(ref, filename, mime_type, path, bytes, created_at,"
                " updated_at) VALUES (?,?,?,?,?,?,?)",
                (opened.ref, opened.name, opened.mime, relative, len(data), moment, moment),
            )
        return Opened(opened.ref, opened.name, opened.mime, data, True, moment)

    async def revert(self, ref: str) -> None:
        row = await self.store.one("SELECT * FROM file_edits WHERE ref=?", (ref,))
        if not row:
            return
        await self.store.execute("DELETE FROM file_edits WHERE ref=?", (ref,))
        path = self.data_dir / str(row["path"])
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass


def safe_name(name: str) -> str:
    cleaned = re.sub(r"[^\w .()\-]", "_", Path(name).name).strip(" .") or "file"
    return cleaned[:120]


async def read(path: Path) -> bytes:
    if not path.is_file():
        raise not_found()
    return await asyncio.to_thread(path.read_bytes)


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.part")
    with open(temporary, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def check_pdf(data: bytes) -> None:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if not data.startswith(b"%PDF-"):
        raise AppError("bad_input", "That isn't a PDF.", 422)
    try:
        if len(PdfReader(io.BytesIO(data)).pages) < 1:
            raise AppError("bad_input", "That PDF has no pages.", 422)
    except (PdfReadError, ValueError, OSError, KeyError):
        raise AppError("bad_input", "That PDF couldn't be read.", 422) from None


def check_image(data: bytes, name: str) -> None:
    from PIL import Image, UnidentifiedImageError

    expected = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".gif": "GIF", ".webp": "WEBP"}
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            found = image.format
    except (UnidentifiedImageError, OSError, ValueError):
        raise AppError("bad_input", "That picture couldn't be read.", 422) from None
    if found != expected.get(suffix(name)):
        raise AppError("bad_input", f"Save it as {suffix(name)[1:].upper()}.", 422)

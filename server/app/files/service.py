"""Which file a reader reference names, and Jake's edited copy of it.

A reference is `attachment:<id>` (a file sent in a chat), `library:<id>` (a Library
document), `answer:<message id>:docx|xlsx|pptx` (a file made from an answer), `form:<draft id>`
(a filled copy of a PDF form) or `doc:<id>` (a file in Aether's own Files). The originals of
the first four are never changed: saving writes an edited copy under `<data>/files/`, which
the reader opens and Download gives until Jake goes back to the original. A file in Files is
his own and is saved in place (`<data>/files/docs/`). `answer:<message id>:md` is the answer
itself, its text in the chat: saving it changes that, and the files made from it follow.
`design` shows the one that new presentations have (designs.py), only to look at.
"""

from __future__ import annotations

import asyncio
import io
import json
import mimetypes
import os
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from ..db import chats, messages
from ..db.connections import now, uid
from ..db.core import Store
from ..documents.kinds import DOCUMENT_TYPES
from ..errors import AppError
from ..forms import service as forms
from ..office import export, naming
from .designs import Designs
from .earlier import Earlier, version
from .photos import Photos

REF = re.compile(
    r"^(attachment|library|form|doc):([A-Za-z0-9_-]{1,64})$"
    r"|^answer:([A-Za-z0-9_-]{1,64}):(docx|xlsx|pptx|md)$"
)
DESIGN = "design"
TEXT_OF_ANSWER = re.compile(r"^answer:([A-Za-z0-9_-]{1,64}):md$")
# What came of a draft's steps on a picture or a PDF (edits/service.py): to look at, and only that.
RESULT = re.compile(r"^made:([A-Za-z0-9_-]{1,64}):([0-9a-f]{16})$")
READABLE = {"word", "sheet", "slides", "pdf", "image", "text"}
WORD = {".docx", ".docm"}
SHEET = {".xlsx", ".xlsm", ".csv", ".tsv"}
SLIDES = {".pptx", ".pptm"}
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
            **DOCUMENT_TYPES,
            ".csv": "text/csv",
            ".tsv": "text/tab-separated-values",
            ".md": "text/markdown",
        }.get(ext)
        or mimetypes.types_map.get(ext)
        or "application/octet-stream"
    )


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
    owned: bool = False
    made: str = "docx"  # Of an answer's own text: the kind of file that's made from it.

    @property
    def kind(self) -> str:
        return kind_of(self.name)

    @property
    def called(self) -> str:
        """The name it's known by: an answer's own text is the file made from it."""
        if TEXT_OF_ANSWER.match(self.ref):
            return f"{self.name.removesuffix('.md')}.{self.made}"
        return self.name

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
            "editable": self.ref != DESIGN
            and not RESULT.match(self.ref)
            and (
                kind in ("word", "sheet", "slides", "pdf", "image")
                or (kind == "text" and len(self.data) <= TEXT_LIMIT)
            ),
            "download": edited_name(self.name) if self.edited else self.name,
            "owned": self.owned,
        }


class Files:
    def __init__(self, store: Store, data_dir: Path, library_folder: Path | None = None) -> None:
        self.store = store
        self.data_dir = data_dir.expanduser()
        self.folder = self.data_dir / "files"
        self.results = self.folder / "results"
        self.library_folder = library_folder
        self.earlier = Earlier(store, self.data_dir)
        self.photos = Photos(self.folder / "pictures")
        self.designs = Designs(self.folder / "design")
        self.locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        # What reads a file's text again once it's changed (files/current.py).
        self.changed: Callable[[Opened], Awaitable[None]] | None = None

    async def original(self, ref: str) -> tuple[str, str, bytes]:
        """The file as it was: (name, mime type, bytes)."""
        if ref == DESIGN:
            name = f"{(self.designs.told() or {}).get('name') or 'Design'}.pptx"
            return name, mime_of(name), await asyncio.to_thread(self.designs.sample)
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
            path, name = self.data_dir / str(row["path"]), str(row["filename"])
            if whole := next(path.parent.glob(f"{ident}.original.*"), None):
                # A photo: a model is given a small one of it (images/seen.py).
                return name, mime_of(name), await read(whole)
            return name, str(row["mime_type"]), await read(path)
        if source == "doc":
            row = await self.doc_row(ident)
            path = self.data_dir / str(row["path"])
            return str(row["name"]), mime_of(str(row["name"])), await read(path)
        if source == "library":
            row = await self.store.one("SELECT * FROM library_documents WHERE id=?", (ident,))
            if not row or self.library_folder is None:
                raise not_found()
            path = self.library_folder / Path(str(row["path"])).name
            return str(row["filename"]), str(row["mime_type"]), await read(path)
        row = await self.store.one(
            "SELECT d.attachment_id,d.status,a.filename FROM form_drafts d "
            "JOIN attachments a ON a.id=d.attachment_id WHERE d.id=?",
            (ident,),
        )
        if not row or row["status"] != "saved":
            raise not_found()
        path = forms.filled(self.data_dir, str(row["attachment_id"]), ident)
        return forms.filled_name(str(row["filename"])), "application/pdf", await read(path)

    async def answer(
        self, ident: str, kind: str, text: str | None = None
    ) -> tuple[str, str, bytes]:
        """A file made from an answer, or from what its `text` would be after changes."""
        message = await messages.message(self.store, ident)
        if message.role != "assistant" or message.kind != "text" or not message.content.strip():
            raise not_found()
        if message.status == "streaming":
            raise AppError("file_not_ready", "This answer is still being written.", 409)
        chat = await chats.chat(self.store, message.chat_id)
        if kind == "md":
            name = f"{naming.of(message, chat)}.md"
            return name, mime_of(name), message.content.encode("utf-8")
        sources = (await messages.sources(self.store, message.chat_id)).get(message.id, [])
        if text is not None:
            message.content = text
        design = await asyncio.to_thread(self.designs.data) if kind == "pptx" else None
        body, name = await asyncio.to_thread(export.answer, message, chat, sources, kind, design)
        return name, export.MIME[kind], body

    async def open(self, ref: str) -> Opened:
        """The file as Jake last saved it, else the original."""
        if result := RESULT.match(ref):
            folder = self.results / result.group(1) / result.group(2)
            found = await asyncio.to_thread(lambda: next(folder.glob("*.*"), None))
            if found is None:
                raise not_found()
            return Opened(ref, found.name, mime_of(found.name), await read(found), False, None)
        if ref.startswith("doc:"):
            doc = await self.doc_row(ref[4:])
            name = str(doc["name"])
            data = await read(self.data_dir / str(doc["path"]))
            return Opened(ref, name, mime_of(name), data, False, str(doc["updated_at"]), True)
        name, mime, data = await self.original(ref)
        if answer := TEXT_OF_ANSWER.match(ref):
            message = await messages.message(self.store, answer.group(1))
            made = "pptx" if "pptx" in message.files else "docx"
            return Opened(ref, name, mime, data, False, None, True, made)
        row = await self.store.one("SELECT * FROM file_edits WHERE ref=?", (ref,))
        if row:
            path = self.data_dir / str(row["path"])
            if path.is_file():
                return Opened(ref, name, mime, await read(path), True, str(row["updated_at"]))
        return Opened(ref, name, mime, data, False, None)

    def alone(self, ref: str) -> asyncio.Lock:
        """Held from opening a file until it's written again: when two devices save it at once, the
        second is to find what the first has written."""
        lock = self.locks.get(ref)
        if lock is None:
            lock = self.locks[ref] = asyncio.Lock()
        return lock

    async def save(
        self, opened: Opened, data: bytes, base: str | None = None, over: bool = False
    ) -> Opened:
        """Writes a file. What it was is kept (files/earlier.py): always where it's `base`, which
        the reader goes on building on, or something else than typing writes `over` it."""
        if opened.ref == DESIGN:
            raise AppError("not_editable", "This only shows a design.", 422)
        if opened.ref.startswith("doc:"):
            if data == opened.data:
                return opened
            await self.earlier.keep(opened, always=over or base == version(opened.data))
        saved = await self.store_edit(opened, data)
        if self.changed:
            await self.changed(saved)
        return saved

    async def built_on(self, opened: Opened, base: str) -> Opened:
        """A file in Files as the reader opened it, to make all its changes to."""
        if base == version(opened.data):
            return opened
        data = await self.earlier.find(opened.ref[4:], base) if opened.owned else None
        if data is None:
            raise AppError(
                "file_changed",
                "This file changed since you opened it. Open it again to see the latest.",
                409,
            )
        return replace(opened, data=data)

    async def store_edit(self, opened: Opened, data: bytes) -> Opened:
        if len(data) > SAVE_LIMIT:
            raise AppError("file_too_large", "The edited file is too large to keep.", 413)
        if answer := TEXT_OF_ANSWER.match(opened.ref):
            text = data.decode("utf-8")
            if not text.strip():
                raise AppError("bad_input", "That would leave nothing of it.", 422)
            await messages.rewrite(self.store, answer.group(1), text)
            return replace(opened, data=data, updated_at=now())
        if opened.owned:
            doc = await self.doc_row(opened.ref[4:])
            await asyncio.to_thread(write, self.data_dir / str(doc["path"]), data)
            moment = now()
            await self.store.execute(
                "UPDATE docs SET bytes=?, updated_at=? WHERE id=?", (len(data), moment, doc["id"])
            )
            return Opened(opened.ref, opened.name, opened.mime, data, False, moment, True)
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
        if ref.startswith("doc:") or TEXT_OF_ANSWER.match(ref):
            return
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
        if self.changed:
            await self.changed(await self.open(ref))

    # Files: Aether's own files

    async def doc_row(self, ident: str) -> dict[str, Any]:
        row = await self.store.one("SELECT * FROM docs WHERE id=?", (ident,))
        if not row:
            raise not_found()
        return dict(row)

    async def docs(self) -> list[dict[str, Any]]:
        rows = await self.store.rows("SELECT * FROM docs ORDER BY updated_at DESC, id LIMIT 2000")
        return [doc_json(dict(row)) for row in rows]

    async def keep(self, name: str, data: bytes) -> dict[str, Any]:
        """A new file in Files."""
        name = safe_name(name)
        kind = kind_of(name)
        if kind not in READABLE:
            raise AppError(
                "unsupported_type",
                "Files keeps Word, Excel, PowerPoint, PDF, picture and text files.",
                422,
            )
        if len(data) > SAVE_LIMIT:
            raise AppError("file_too_large", "Files can be up to 100 MB.", 413)
        await asyncio.to_thread(check, kind, name, data)
        ident = uid()
        relative = f"files/docs/{ident}{suffix(name)}"
        await asyncio.to_thread(write, self.data_dir / relative, data)
        moment = now()
        await self.store.execute(
            "INSERT INTO docs(id, name, kind, path, bytes, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (ident, name, kind, relative, len(data), moment, moment),
        )
        return doc_json(await self.doc_row(ident))

    async def create(self, kind: str, name: str) -> dict[str, Any]:
        from .blank import BUILDERS

        build, ext = BUILDERS[kind]
        title = (
            name.strip()
            or {
                "word": "Untitled document",
                "sheet": "Untitled spreadsheet",
                "slides": "Untitled presentation",
            }[kind]
        )
        if suffix(title) != ext:
            title += ext
        stem = title[: -len(ext)]
        data = await asyncio.to_thread(self.designs.blank, stem) if kind == "slides" else None
        if data is None:
            data = await asyncio.to_thread(build, stem)
        return await self.keep(title, data)

    async def take_design(self, ref: str) -> dict[str, Any]:
        """Has new presentations look like this one."""
        opened = await self.open(ref)
        if opened.kind != "slides" or ref == DESIGN:
            raise AppError("bad_input", "Only a presentation has a design to use.", 422)
        name = opened.name[: -len(suffix(opened.name))]
        return await asyncio.to_thread(self.designs.take, name, opened.data)

    async def copy(self, ref: str, wanted: str | None = None) -> dict[str, Any]:
        """A copy in Files: of the file as it is, or as it was."""
        opened = await self.open(ref)
        if wanted:
            opened, moment = await self.was(opened, wanted)
            ext = suffix(opened.name)
            stem = opened.name.removesuffix(ext)
            return await self.keep(f"{stem} ({moment:%b %-d %-I.%M %p}){ext}", opened.data)
        return await self.keep(
            edited_name(opened.name) if opened.edited else opened.name, opened.data
        )

    async def was(self, opened: Opened, wanted: str) -> tuple[Opened, datetime]:
        """A file in Files as it was, and when."""
        for row in await self.earlier.rows(opened.ref.removeprefix("doc:")):
            if row["version"] != wanted:
                continue
            data = await self.earlier.find(row["doc_id"], wanted)
            if data is not None:
                moment = datetime.fromisoformat(row["saved_at"]).astimezone()
                return replace(opened, data=data), moment
        raise AppError("not_found", "That version isn't kept any more.", 404)

    async def restore(self, ident: str, wanted: str) -> Opened:
        """A file goes back to what it was. What it is now is kept too."""
        async with self.alone(f"doc:{ident}"):
            opened = await self.open(f"doc:{ident}")
            old, _ = await self.was(opened, wanted)
            return await self.save(opened, old.data, over=True)

    async def rename(self, ident: str, name: str) -> dict[str, Any]:
        row = await self.doc_row(ident)
        ext = suffix(str(row["name"]))
        name = safe_name(name.strip())
        if suffix(name) != ext:
            name += ext
        await self.store.execute(
            "UPDATE docs SET name=?, updated_at=? WHERE id=?", (name, now(), ident)
        )
        return doc_json(await self.doc_row(ident))

    async def delete(self, ident: str) -> None:
        row = await self.doc_row(ident)
        await self.earlier.forget(ident)
        await self.store.execute("DELETE FROM docs WHERE id=?", (ident,))
        await self.store.execute("DELETE FROM file_edits WHERE ref=?", (f"doc:{ident}",))
        (self.data_dir / str(row["path"])).unlink(missing_ok=True)


def model_of(opened: Opened) -> dict[str, Any]:
    """What the reader draws for a Word document, a workbook, a deck or a text file."""
    from . import sheet, slides, word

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
        return {"kind": "text", "text": decoded(opened.data)}
    raise AppError("not_editable", "Aether shows this kind of file as it is.", 422)


def decoded(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def doc_json(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "ref": f"doc:{row['id']}",
        "name": row["name"],
        "kind": row["kind"],
        "bytes": row["bytes"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def check(kind: str, name: str, data: bytes) -> None:
    """A file going into Files must open as what its name says."""
    if kind == "word":
        from .word import Word

        Word(data)
    elif kind == "sheet" and suffix(name) not in (".csv", ".tsv"):
        from .sheet import Workbook

        Workbook(data)
    elif kind == "slides":
        from .slides import Deck

        Deck(data)
    elif kind == "pdf":
        check_pdf(data)
    elif kind == "image":
        check_image(data, name)
    elif kind in ("text", "sheet"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise AppError("bad_input", "That text file isn't UTF-8.", 422) from None


def free(name: str, taken: list[str]) -> str:
    """ "Plan.pdf", or "Plan 2.pdf" where there's one already."""
    there = {one.casefold() for one in taken}
    ext = suffix(name)
    stem, n, out = name.removesuffix(ext), 1, name
    while out.casefold() in there:
        n += 1
        out = f"{stem} {n}{ext}"
    return out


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

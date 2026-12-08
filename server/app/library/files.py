"""Files the Library keeps: uploads, saved answers and pages, site and feed pages.

Every file is written privately (0600), fsynced, then renamed into place, and becomes a
queued document; the same bytes twice are one document.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..db.connections import now, uid
from ..errors import AppError
from ..schemas import LibraryDocument

if TYPE_CHECKING:
    from .ingest import Library

TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
}


@dataclass(frozen=True)
class Duplicate:
    """The Library already has these bytes, as this document."""

    document_id: str


def write_private(path: Path, data: bytes) -> None:
    with path.open("xb") as destination:
        path.chmod(0o600)
        destination.write(data)
        destination.flush()
        os.fsync(destination.fileno())


async def record(
    library: Library,
    identifier: str,
    filename: str,
    partial: Path,
    target: Path,
    total: int,
    sha256: str,
    collection_id: str | None,
) -> LibraryDocument | Duplicate:
    """A file already written to `partial` becomes a queued Library document, unless the
    same bytes are already there. Hold `library.control`."""
    duplicate = await library.store.one(
        "SELECT id FROM library_documents WHERE sha256=?", (sha256,)
    )
    if duplicate:
        return Duplicate(str(duplicate["id"]))
    partial.replace(target)
    stamp = now()
    await library.store.execute(
        (
            "INSERT INTO "
            "library_documents(id,collection_id,filename,mime_type,bytes,"
            "sha256,path,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,'queued',?,?)"
        ),
        (
            identifier,
            collection_id,
            filename,
            TYPES[target.suffix],
            total,
            sha256,
            "library/" + target.name,
            stamp,
            stamp,
        ),
    )
    await library.emit("document.queued", {"id": identifier, "status": "queued"})
    value = await library.snapshot()
    return LibraryDocument.model_validate(
        next(d for d in value["documents"] if d["id"] == identifier)
    )


async def add_markdown(
    library: Library, filename: str, markdown: str, collection_id: str | None
) -> LibraryDocument | Duplicate:
    """Markdown Aether wrote or read (a saved answer, a page) as a queued document."""
    data = markdown.encode()
    identifier = uid()
    target = library.folder / (identifier + ".md")
    partial = target.with_suffix(".md.part")
    inserted = False
    try:
        async with library.control:
            if collection_id and not await library.store.one(
                "SELECT id FROM library_collections WHERE id=?", (collection_id,)
            ):
                raise AppError("not_found", "Collection not found.", 404)
            await asyncio.to_thread(write_private, partial, data)
            answer = await record(
                library,
                identifier,
                filename,
                partial,
                target,
                len(data),
                hashlib.sha256(data).hexdigest(),
                collection_id,
            )
            inserted = isinstance(answer, LibraryDocument)
            if inserted:
                library.resume()
        return answer
    finally:
        partial.unlink(missing_ok=True)
        if not inserted:
            target.unlink(missing_ok=True)

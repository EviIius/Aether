"""Files the Library keeps: uploads, saved answers and pages, site and feed pages.

Every file is written privately (0600), fsynced, then renamed into place, and becomes a
queued document; the same bytes twice are one document. A project's files are kept here too
(SPEC §F22): one that was only added to projects (`shared=0`) is for their chats alone.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..db.connections import now, uid
from ..documents.kinds import KEPT
from ..errors import AppError
from ..schemas import LibraryDocument

if TYPE_CHECKING:
    from fastapi import UploadFile

    from .ingest import Library

LIMIT = 100 * 1024**2


@dataclass(frozen=True)
class Duplicate:
    """The Library already has these bytes, as this document."""

    document_id: str


@dataclass(frozen=True)
class Place:
    """Where a file goes: into the Library, in a collection or none, or into a project."""

    collection_id: str | None = None
    folder_id: str | None = None

    async def check(self, library: Library) -> None:
        if self.collection_id and not await library.store.one(
            "SELECT id FROM library_collections WHERE id=?", (self.collection_id,)
        ):
            raise AppError("not_found", "Collection not found.", 404)
        if self.folder_id and not await library.store.one(
            "SELECT id FROM folders WHERE id=?", (self.folder_id,)
        ):
            raise AppError("not_found", "Project not found.", 404)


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
    place: Place,
) -> LibraryDocument | Duplicate:
    """A file already written to `partial` becomes a queued Library document, unless the
    same bytes are already there. Hold `library.control`."""
    stamp = now()
    there = await library.store.one(
        "SELECT id,shared FROM library_documents WHERE sha256=?", (sha256,)
    )
    if there:
        known = str(there["id"])
        if place.folder_id:
            await join(library, place.folder_id, [known])
        elif there["shared"]:
            return Duplicate(known)
        else:  # So far only some project had it.
            await library.store.execute(
                "UPDATE library_documents SET shared=1,collection_id=?,updated_at=? WHERE id=?",
                (place.collection_id, stamp, known),
            )
        await library.emit("library.changed", {})
        return await library.document(known)
    partial.replace(target)
    await library.store.execute(
        (
            "INSERT INTO "
            "library_documents(id,collection_id,filename,mime_type,bytes,"
            "sha256,path,status,created_at,updated_at,shared) "
            "VALUES (?,?,?,?,?,?,?,'queued',?,?,?)"
        ),
        (
            identifier,
            place.collection_id,
            filename,
            KEPT[target.suffix],
            total,
            sha256,
            "library/" + target.name,
            stamp,
            stamp,
            int(not place.folder_id),
        ),
    )
    if place.folder_id:
        await join(library, place.folder_id, [identifier])
    await library.emit("document.queued", {"id": identifier, "status": "queued"})
    return await library.document(identifier)


async def join(library: Library, folder_id: str, documents: list[str]) -> None:
    """Make Library documents a project's files too."""
    stamp = now()
    await library.store.batch(
        [
            (
                "INSERT OR IGNORE INTO project_files(folder_id,document_id,created_at) "
                "SELECT ?,id,? FROM library_documents WHERE id=?",
                (folder_id, stamp, document),
            )
            for document in documents
        ]
        + [("UPDATE folders SET updated_at=? WHERE id=?", (stamp, folder_id))]
    )


async def upload(library: Library, file: UploadFile, place: Place) -> LibraryDocument | Duplicate:
    """An uploaded file, written as it comes in."""
    identifier = uid()
    filename = Path(file.filename or "File").name
    suffix = Path(filename).suffix.lower()
    target = library.folder / (identifier + suffix)
    partial = target.with_suffix(suffix + ".part")
    try:
        if not library.available:
            raise AppError("library_unavailable", "Library needs SQLite extension support.", 503)
        if suffix not in KEPT or len(filename) > 512 or any(ord(c) < 32 for c in filename):
            raise AppError(
                "unsupported_type",
                "Choose a PDF, Word, Excel or PowerPoint file, or a text file.",
                422,
            )
        # Share the mutation lock, not the background job's embedding capacity.
        async with library.control:
            await place.check(library)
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
            answer = await record(
                library, identifier, filename, partial, target, total, digest.hexdigest(), place
            )
            library.resume()
        return answer
    finally:
        partial.unlink(missing_ok=True)
        await settled(library, identifier, target)
        await file.close()


async def add_text(
    library: Library, filename: str, text: str, place: Place
) -> LibraryDocument | Duplicate:
    """Markdown Aether wrote or read (a saved answer, a page), or words the user pasted, as a
    queued document."""
    data = text.encode()
    identifier = uid()
    target = library.folder / (identifier + ".md")
    partial = target.with_suffix(".md.part")
    try:
        async with library.control:
            await place.check(library)
            await asyncio.to_thread(write_private, partial, data)
            digest = hashlib.sha256(data).hexdigest()
            answer = await record(
                library, identifier, filename, partial, target, len(data), digest, place
            )
            library.resume()
        return answer
    finally:
        partial.unlink(missing_ok=True)
        await settled(library, identifier, target)


async def settled(library: Library, identifier: str, target: Path) -> None:
    """A file that became no document isn't kept."""
    if target.exists() and not await library.store.one(
        "SELECT id FROM library_documents WHERE id=?", (identifier,)
    ):
        target.unlink(missing_ok=True)

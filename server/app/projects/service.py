"""A project's page: its files, and what of them goes along with every message (SPEC §F22)."""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import FastAPI

from ..db import folders
from ..db.connections import now
from ..errors import AppError
from ..library import files
from ..library.ingest import Library
from ..office.export import filename
from ..schemas import LibraryDocument, Project, ProjectFile, ProjectText
from .along import fitting

RATIO = 0.25  # Tokens a character, near enough for the page.


def library_of(app: FastAPI) -> Library:
    library: Library = app.state.library
    return library


async def documents(app: FastAPI, identifier: str) -> list[ProjectFile]:
    rows = await library_of(app).store.rows(
        "SELECT d.id,d.filename,d.mime_type,d.bytes,d.pages,d.status,d.error_json,d.shared,"
        "length(d.extracted_text) AS size,p.created_at FROM project_files p "
        "JOIN library_documents d ON d.id=p.document_id WHERE p.folder_id=? "
        "ORDER BY p.created_at,d.id",
        (identifier,),
    )
    along = fitting((str(r["id"]), int(r["size"])) for r in rows if r["size"])
    return [shown(row, str(row["id"]) in along) for row in rows]


def shown(row: dict[str, Any], along: bool) -> ProjectFile:
    """A file as its chats have it: once its words are read it's ready, whatever the index
    still does with it."""
    failed = row["status"] == "failed" and not row["size"]
    problem = json.loads(row["error_json"])["message"] if failed and row["error_json"] else None
    return ProjectFile(
        id=str(row["id"]),
        filename=str(row["filename"]),
        mime_type=str(row["mime_type"]),
        bytes=int(row["bytes"]),
        pages=row["pages"],
        tokens=round((row["size"] or 0) * RATIO),
        status="ready" if row["size"] else "failed" if failed else "reading",
        problem=problem,
        along=along,
        shared=bool(row["shared"]),
        created_at=str(row["created_at"]),
    )


async def project(app: FastAPI, identifier: str) -> Project:
    library = library_of(app)
    folder = await folders.get(library.store, identifier)
    found = await documents(app, identifier)
    along = sum(file.tokens for file in found if file.along)
    values = await library.store.one(
        "SELECT value_json FROM settings WHERE key='library.embedding'"
    )
    return Project(
        **folder.model_dump(),
        documents=found,
        tokens=along + round(len(folder.instructions) * RATIO),
        looked_up=library.available and bool(values and json.loads(values["value_json"])),
    )


async def add(app: FastAPI, identifier: str, wanted: list[str]) -> Project:
    """Files that are in the Library already, or in another project."""
    library = library_of(app)
    await folders.get(library.store, identifier)
    marks = ",".join("?" * len(wanted))
    known = await library.store.rows(
        f"SELECT id FROM library_documents WHERE shared=1 AND id IN ({marks})", tuple(wanted)
    )
    if len(known) != len(set(wanted)):
        raise AppError("not_found", "One of those files isn't in the Library any more.", 404)
    await files.join(library, identifier, list(dict.fromkeys(wanted)))
    await library.emit("library.changed", {})
    library.resume()
    return await project(app, identifier)


async def text(app: FastAPI, identifier: str, body: ProjectText) -> LibraryDocument:
    """Words typed or pasted in, as a file with the title, or named after how they begin."""
    words = body.text.strip()
    if not words:
        raise AppError("validation_error", "There's no text to add.", 422)
    title = body.title.strip()
    if not title:
        first = next(line for line in words.splitlines() if line.strip())
        title = re.sub(r"^[\s#>*\-•]+", "", first).strip()[:60].rstrip(" .,:;") or "Text"
    answer = await files.add_text(
        library_of(app), filename(title, "md"), words + "\n", files.Place(folder_id=identifier)
    )
    assert isinstance(answer, LibraryDocument)  # A project takes what's known already, too.
    return answer


async def take_out(app: FastAPI, identifier: str, document: str) -> None:
    """Take a file out of a project. One that isn't in the Library or another project goes."""
    library = library_of(app)
    row = await library.store.one(
        "SELECT 1 AS n FROM project_files WHERE folder_id=? AND document_id=?",
        (identifier, document),
    )
    if not row:
        raise AppError("not_found", "File not found.", 404)
    await library.store.batch(
        [
            (
                "DELETE FROM project_files WHERE folder_id=? AND document_id=?",
                (identifier, document),
            ),
            ("UPDATE folders SET updated_at=? WHERE id=?", (now(), identifier)),
        ]
    )
    await tidy(library)


async def remove(app: FastAPI, identifier: str) -> None:
    """Delete a project. Its chats go back to the history; its own files go with it."""
    library = library_of(app)
    await folders.delete(library.store, identifier)
    await tidy(library)


async def tidy(library: Library) -> None:
    """Files that belong to no project any more, and never were in the Library."""
    for row in await library.store.rows(
        "SELECT id FROM library_documents WHERE shared=0 "
        "AND id NOT IN (SELECT document_id FROM project_files)"
    ):
        await library.delete(str(row["id"]))
    await library.emit("library.changed", {})

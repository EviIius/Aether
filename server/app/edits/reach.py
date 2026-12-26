"""Which files an answer can draft changes for: the ones attached in its chat, the documents
written there (meeting notes, a Word document), and the files of the chat's project. A file that
was picked by name or from the reader is that file itself."""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from pathlib import PurePath

from ..db.core import Store
from ..files.service import kind_of
from ..office import naming
from ..projects.along import Project
from ..schemas import Message

KINDS = ("word", "sheet", "slides", "text")
# Where each kind of file a picked one can be is kept (files/service.py).
OWN = {
    "doc": "docs",
    "library": "library_documents",
    "attachment": "attachments",
    "form": "form_drafts",
    "answer": "messages",
}


@dataclass(frozen=True)
class Editable:
    ref: str
    name: str
    kind: str
    written: bool = False  # An answer in this chat: notes, or a document.


async def editable(store: Store, messages: list[Message], project: Project) -> list[Editable]:
    """The newest first; a file that's in the chat twice, once."""
    found: dict[str, Editable] = {}
    for message in reversed(messages):
        if message.role == "assistant" and (written := await document(store, message)):
            found[written.ref] = written
        for item in message.attachments if message.role == "user" else []:
            kind = kind_of(item.filename)
            if item.kind != "text" or kind not in KINDS:
                continue
            row = await store.one("SELECT origin,meta_json FROM attachments WHERE id=?", (item.id,))
            if row is None:
                continue
            origin = str(row["origin"] or "")
            source, _, ident = origin.partition(":")
            if source in OWN and await store.one(
                f"SELECT id FROM {OWN[source]} WHERE id=?", (ident.partition(":")[0],)
            ):
                found.setdefault(origin, Editable(origin, item.filename, kind))
                continue
            kept = json.loads(row["meta_json"] or "{}")
            if not kept or kept.get("original"):  # Older documents kept only their text.
                ref = f"attachment:{item.id}"
                found.setdefault(ref, Editable(ref, item.filename, kind))
    for file in [*project.along, *project.longer]:
        kind, ref = kind_of(file.name), f"library:{file.id}"
        if kind in KINDS:
            found.setdefault(ref, Editable(ref, file.name, kind))
    return list(found.values())


async def document(store: Store, message: Message) -> Editable | None:
    """An answer that's a document or a presentation: its own text, or once the file made from it
    was changed by hand, that file."""
    written = message.document is not None or naming.is_notes(message)
    if not written or message.status not in ("complete", "stopped"):
        return None
    if message.files == ["xlsx"]:
        return None
    made = "pptx" if "pptx" in message.files else "docx"
    name, ref = f"{naming.of(message, None)}.{made}", f"answer:{message.id}:{made}"
    if await store.one("SELECT ref FROM file_edits WHERE ref=?", (ref,)):
        return Editable(ref, name, kind_of(name), True)
    return Editable(f"answer:{message.id}:md", name, "text", True)


def closest(name: str, files: list[Editable]) -> Editable | None:
    """The file a model means: with no name the newest one, and small slips are common."""

    def bare(text: str) -> str:
        return re.sub(r"[\W_]+", " ", text.casefold()).strip()

    wanted = bare(name)
    if not wanted:
        return files[0] if files else None
    for exact in (True, False):
        for file in files:
            if bare(file.name if exact else PurePath(file.name).stem) == wanted:
                return file
    inside = [file for file in files if wanted in bare(file.name)]
    if len(inside) == 1:
        return inside[0]
    near = difflib.get_close_matches(wanted, [bare(file.name) for file in files], 1, 0.7)
    return next((file for file in files if near and bare(file.name) == near[0]), None)

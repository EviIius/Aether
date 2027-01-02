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
from ..office.xlsx import has_table
from ..projects.along import Project
from ..schemas import Message

WORDS = ("word", "sheet", "slides", "text")
KINDS = (*WORDS, "image", "pdf")  # Pictures and PDFs where there's a program for them.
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
    draft: str = ""  # A picture, a PDF or a spreadsheet as the steps of this draft leave it,
    of: str = ""  # and the file it's of, if it's of one.


async def editable(store: Store, messages: list[Message], project: Project) -> list[Editable]:
    """The newest first; a file that's in the chat twice, once."""
    found: dict[str, Editable] = {}
    for message in reversed(messages):
        if message.role == "assistant" and (written := await document(store, message)):
            found[written.ref] = written
        if message.role == "assistant":
            for made in await stepped(store, message, set(found)):
                found.setdefault(made.draft and f"draft:{made.draft}" or made.ref, made)
        for item in message.attachments if message.role == "user" else []:
            kind = kind_of(item.filename)
            if item.kind != ("image" if kind == "image" else "text") or kind not in KINDS:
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


async def stepped(store: Store, message: Message, later: set[str]) -> list[Editable]:
    """The pictures, PDFs and spreadsheets an answer came to, newest first: "now make it darker"
    means those. One that a later answer went on from isn't among them."""
    out = []
    for row in await store.rows(
        "SELECT id,ref,kind,status,filename,result_json,made_ref,next_id FROM file_drafts "
        "WHERE message_id=? AND (result_json IS NOT NULL OR kind='sheet') AND status!='dismissed' "
        "ORDER BY created_at DESC, id DESC",
        (message.id,),
    ):
        kind, name = str(row["kind"]), str(row["filename"])
        told = json.loads(row["result_json"] or "null") or {"name": name, "fresh": False}
        # A new PDF is of several files; a workbook is of the CSV it's made of.
        of = "" if told["fresh"] and kind != "sheet" else name
        if row["status"] == "pending" and f"draft:{row['next_id']}" not in later:
            draft = Editable(str(row["ref"]), told["name"], kind, draft=str(row["id"]), of=of)
            out.append(draft)
        elif row["made_ref"]:  # Kept as a file of its own: that's what's changed from now on.
            ident = str(row["made_ref"]).removeprefix("doc:")
            if doc := await store.one("SELECT name,kind FROM docs WHERE id=?", (ident,)):
                made = Editable(str(row["made_ref"]), str(doc["name"]), str(doc["kind"]), of=of)
                out.append(made)
    return out


async def document(store: Store, message: Message) -> Editable | None:
    """An answer that's a document or a presentation: its own text, or once the file made from it
    was changed by hand, that file. Of one that's a workbook, the file."""
    done = message.status in ("complete", "stopped")
    if message.files == ["xlsx"] and done and has_table(message.content):
        ref = f"answer:{message.id}:xlsx"
        return Editable(ref, f"{naming.of(message, None)}.xlsx", "sheet", True)
    written = message.document is not None or naming.is_notes(message)
    if not written or not done or message.files == ["xlsx"]:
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
            names = [file.name, file.of] if file.of else [file.name]
            if any(bare(one if exact else PurePath(one).stem) == wanted for one in names):
                return file
    inside = [file for file in files if wanted in bare(file.name)]
    if len(inside) == 1:
        return inside[0]
    near = difflib.get_close_matches(wanted, [bare(file.name) for file in files], 1, 0.7)
    return next((file for file in files if near and bare(file.name) == near[0]), None)

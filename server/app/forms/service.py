"""Forms: keep a fillable PDF the user attached, list its fields, and fill reviewed copies.

A form that is only printed, as a PDF or a photo, gets its fields first: `find` looks for its
blanks and writes a copy with a field at each (flat.py). A PDF that reads like a form is
looked at when it's attached; anything else when he asks to fill it in.

`fill_form` is a write tool, so the model only drafts values; the user reviews them on the
card under the answer and taps Save, and only then is a filled copy written, next to the
original as `attachments/<id>.filled-<draft>.pdf`. The original is never changed and nothing
is ever submitted anywhere. Parsing and filling run in a worker process with a time limit,
because a PDF is untrusted input.
"""

import asyncio
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..db.cards import changed, rewrite
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..schemas import FormDraft, FormDraftField, FormRow, Message
from .fields import MARK, FormField

# "Fill this in for me", "can you complete the form": the form tools are offered then, too.
FILL = re.compile(
    r"\bfill(?:ing|ed)?\b[^.?!\n]{0,80}\b(?:in|out|up)\b|\bfill\s+(?:this|it|that|the|my|these)\b"
    r"|\bcomplet(?:e|ing)\b[^.?!\n]{0,40}\b(?:form|application|paperwork|questionnaire)\b"
    r"|\b(?:the|this|that|my|a|which)\s+(?:\w+\s+){0,3}form\b",
    re.IGNORECASE,
)
ERRORS = {
    "form_unreadable": "Couldn't read this form. It may be damaged.",
    "form_encrypted": "This form is password-protected. Remove the password and try again.",
    "form_timeout": "This form took too long to read.",
    "form_not_found": "That form isn't attached to this chat.",
}
SERVER = Path(__file__).resolve().parents[2]


def error(code: str) -> AppError:
    return AppError(code, ERRORS[code], 404 if code == "form_not_found" else 422)


def original(data_dir: Path, attachment_id: str) -> Path:
    return data_dir / "attachments" / f"{attachment_id}.pdf"


def filled(data_dir: Path, attachment_id: str, draft_id: str) -> Path:
    return data_dir / "attachments" / f"{attachment_id}.filled-{draft_id}.pdf"


def filled_name(filename: str) -> str:
    """What a filled copy is called; that of a photo is a PDF, too."""
    stem = re.sub(r"\.(?:pdf|png|jpe?g|gif|webp|heic)$", "", filename, flags=re.IGNORECASE)
    return f"{stem} (filled).pdf"


class Forms:
    def __init__(self, data_dir: Path, timeout: float = 30, concurrency: int = 2) -> None:
        self.data_dir = data_dir
        self.timeout = timeout
        self.capacity = asyncio.Semaphore(concurrency)

    async def run(self, *args: str, longer: float = 0) -> dict[str, Any]:
        async with self.capacity:
            with tempfile.TemporaryDirectory(prefix="aether-form-") as folder:
                output = Path(folder) / "result.json"
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "app.forms.worker",
                    *args,
                    str(output),
                    cwd=SERVER,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                try:
                    await asyncio.wait_for(process.wait(), self.timeout + longer)
                except TimeoutError:
                    raise error("form_timeout") from None
                finally:
                    if process.returncode is None:
                        process.kill()
                        await process.wait()
                if process.returncode or not output.is_file():
                    raise error("form_unreadable")
                result: dict[str, Any] = json.loads(output.read_text(encoding="utf-8"))
        if result.get("error"):
            raise error(result["error"] if result["error"] in ERRORS else "form_unreadable")
        return result

    async def fields(self, path: Path) -> list[FormField]:
        if not path.is_file():
            raise error("form_not_found")
        result = await self.run("fields", str(path))
        return [FormField(**item) for item in result["fields"]]

    async def find(self, attachment_id: str, source: Path) -> int:
        """Look for the blanks of a printed form; its copy with fields becomes the form. 0
        when there are none."""
        target = original(self.data_dir, attachment_id)
        part = target.with_name(target.name + ".part")
        part.unlink(missing_ok=True)
        try:
            result = await self.run("find", str(source), str(part), longer=30)
            if result["found"]:
                part.replace(target)
        finally:
            part.unlink(missing_ok=True)
        return int(result["found"])

    async def fill(self, source: Path, target: Path, values: dict[str, str]) -> int:
        if not source.is_file():
            raise error("form_not_found")
        target.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix="aether-form-") as folder:
            chosen = Path(folder) / "values.json"
            chosen.write_text(json.dumps(values), encoding="utf-8")
            result = await self.run("fill", str(source), str(chosen), str(target))
        return int(result["filled"])

    async def redrawn(self, data: bytes) -> bytes:
        """A PDF as the reader saved it. What was typed into the blanks of a printed form goes
        on its lines and in its boxes; anything else stays as it is."""
        if MARK.encode() not in data:
            return data
        with tempfile.TemporaryDirectory(prefix="aether-form-") as folder:
            typed, target = Path(folder) / "typed.pdf", Path(folder) / "drawn.pdf"
            await asyncio.to_thread(typed.write_bytes, data)
            try:
                await self.run("draw", str(typed), str(target))
            except AppError:
                return data  # As the reader drew it.
            return await asyncio.to_thread(target.read_bytes) if target.is_file() else data

    def sweep(self, known: set[str]) -> None:
        """Remove kept forms, filled copies, documents' originals and photo text whose
        attachment is gone."""
        folder = self.data_dir / "attachments"
        for path in [
            *folder.glob("*.pdf"),
            *folder.glob("*.ocr.txt"),
            *folder.glob("*.now.*"),
            *folder.glob("*.original.*"),
        ]:
            if path.name.split(".", 1)[0] not in known:
                path.unlink(missing_ok=True)


def companions(data_dir: Path, attachment_id: str) -> list[Path]:
    """Files kept beside an attachment, for deleting with it: a form's original and filled
    copies, a document's or a photo's original, what a model reads or sees of it once it's
    changed, and a photo's recognized text."""
    folder = data_dir / "attachments"
    return [
        folder / f"{attachment_id}.pdf",
        folder / f"{attachment_id}.ocr.txt",
        *folder.glob(f"{attachment_id}.now.*"),
        *folder.glob(f"{attachment_id}.filled-*.pdf"),
        *folder.glob(f"{attachment_id}.original.*"),
    ]


def forms_along(selected: list[Message], data_dir: Path) -> tuple[bool, bool]:
    """Whether these messages bring a form, and if not, whether the last question asks to fill
    in a PDF or a photo that has no fields yet."""
    enclosed = [a for m in selected for a in m.attachments]
    if any(
        (a.document is not None and a.document.form_fields > 0)
        or (a.kind == "image" and original(data_dir, a.id).is_file())
        for a in enclosed
    ):
        return True, False
    question = next((m.content for m in reversed(selected) if m.role == "user"), "")
    return False, FILL.search(question) is not None and any(
        a.kind == "image" or (a.document is not None and a.document.source == "pdf")
        for a in enclosed
    )


async def attached(store: Store, chat_id: str) -> list[dict[str, Any]]:
    """The documents and photos of a chat's sent messages, newest first."""
    rows = await store.rows(
        "SELECT a.id,a.kind,a.filename,a.path,a.origin,a.meta_json FROM attachments a "
        "JOIN messages m "
        "ON m.id=a.message_id WHERE m.chat_id=? AND a.kind IN ('text','image') "
        "ORDER BY m.created_at DESC,a.created_at DESC",
        (chat_id,),
    )
    return [{**json.loads(row["meta_json"] or "{}"), **row} for row in map(dict, rows)]


def printed(item: dict[str, Any], data_dir: Path) -> Path | None:
    """The file of a form that may only be printed: a PDF without fields, or a photo."""
    if item["kind"] == "image":
        return data_dir / str(item["path"])
    path = data_dir / str(item.get("original") or "")
    return path if path.suffix == ".pdf" and path.is_file() else None


async def forms_in_chat(store: Store, chat_id: str, data_dir: Path) -> list[dict[str, Any]]:
    """The forms attached to a chat, newest first: PDFs with fields, their own or found, and
    photos whose blanks were."""
    return [
        item
        for item in await attached(store, chat_id)
        if item.get("form_fields")
        or (item["kind"] == "image" and original(data_dir, item["id"]).is_file())
    ]


async def look(store: Store, forms: Forms, chat_id: str, name: str = "") -> dict[str, Any] | None:
    """Find the blanks of a printed form he asks about: the one with that name, or the
    newest document or photo. None when it isn't one."""
    items = [
        (item, path)
        for item in await attached(store, chat_id)
        if not item.get("form_fields") and (path := printed(item, forms.data_dir))
    ]
    wanted = name.strip().lower()
    named = [i for i in items if wanted and wanted in str(i[0]["filename"]).lower()]
    for item, path in (named or items)[:2]:
        found = await forms.find(item["id"], path)
        if not found:
            continue
        if item["kind"] == "text":
            row = await store.one("SELECT meta_json FROM attachments WHERE id=?", (item["id"],))
            meta = {**json.loads((row or {}).get("meta_json") or "{}"), "form_fields": found}
            meta |= {"found_fields": True, "original": f"attachments/{item['id']}.pdf"}
            await store.execute(
                "UPDATE attachments SET meta_json=? WHERE id=?", (json.dumps(meta), item["id"])
            )
        return {**item, "form_fields": found, "found_fields": True}
    return None


async def edited(store: Store, data_dir: Path, ref: str) -> Path | None:
    """A PDF as he changed it in the reader, when he did."""
    row = await store.one("SELECT path FROM file_edits WHERE ref=?", (ref,))
    path = data_dir / str(row["path"]) if row else None
    return path if path and path.suffix.lower() == ".pdf" and path.is_file() else None


async def latest(store: Store, data_dir: Path, attachment_id: str) -> Path:
    """The form as it is now, with what he typed into it in the reader. One picked from Files
    or the Library is that file, unless Aether had to find its fields: they're in its copy."""
    kept = original(data_dir, attachment_id)
    row = await store.one(
        "SELECT kind,origin,meta_json FROM attachments WHERE id=?", (attachment_id,)
    )
    if not row or row["kind"] == "image":
        return kept
    found = json.loads(row["meta_json"] or "{}").get("found_fields")
    ref = str(row["origin"] or "") if not found else ""
    if ref.startswith("doc:"):
        doc = await store.one("SELECT path FROM docs WHERE id=?", (ref[4:],))
        return data_dir / str(doc["path"]) if doc else kept
    return await edited(store, data_dir, ref or f"attachment:{attachment_id}") or kept


async def source(store: Store, data_dir: Path, item: FormDraft) -> tuple[Path, dict[str, str]]:
    """What a draft's values are written into: the form, or the copy filled earlier that it
    adds to. When that copy is gone, its values come along instead."""
    if item.base:
        copy = await edited(store, data_dir, f"form:{item.base}") or filled(
            data_dir, item.attachment_id, item.base
        )
        if copy.is_file():
            return copy, {}
        row = await store.one("SELECT values_json FROM form_drafts WHERE id=?", (item.base,))
        before = {f["name"]: f["value"] for f in json.loads(row["values_json"])} if row else {}
        return await latest(store, data_dir, item.attachment_id), before
    return await latest(store, data_dir, item.attachment_id), {}


def build(row: dict[str, Any]) -> FormDraft:
    return FormDraft(
        id=str(row["id"]),
        attachment_id=str(row["attachment_id"]),
        filename=str(row["filename"]),
        message_id=row["message_id"],
        status=row["status"],
        fields=[FormDraftField(**item) for item in json.loads(row["values_json"])],
        filled=int(row["filled"] or 0),
        base=row["base"],
        next=row["next"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


async def draft(store: Store, identifier: str) -> FormDraft:
    row = await store.one(
        "SELECT d.*,a.filename FROM form_drafts d JOIN attachments a ON a.id=d.attachment_id "
        "WHERE d.id=?",
        (identifier,),
    )
    if not row:
        raise AppError("not_found", "That draft no longer exists.", 404)
    return build(dict(row))


async def drafts(store: Store, message_id: str) -> list[FormDraft]:
    rows = await store.rows(
        "SELECT d.*,a.filename FROM form_drafts d JOIN attachments a ON a.id=d.attachment_id "
        "WHERE d.message_id=? ORDER BY d.created_at",
        (message_id,),
    )
    return [build(dict(r)) for r in rows]


async def earlier(
    store: Store, attachment_id: str, message_id: str
) -> tuple[FormDraft | None, FormDraft | None]:
    """The values drafted for a form before: by this same answer, and by the newest answer
    before it that did. The branch it stands in counts, not what another one drafted."""
    rows = await store.rows(
        "WITH RECURSIVE branch(id,parent_id) AS (SELECT id,parent_id FROM messages WHERE id=? "
        "UNION ALL SELECT m.id,m.parent_id FROM messages m JOIN branch b ON m.id=b.parent_id) "
        "SELECT d.*,a.filename FROM form_drafts d JOIN attachments a ON a.id=d.attachment_id "
        "WHERE d.attachment_id=? AND d.message_id IN (SELECT id FROM branch) "
        "AND (d.status!='dismissed' OR d.next IS NOT NULL) ORDER BY d.created_at DESC,d.rowid DESC",
        (message_id, attachment_id),
    )
    known = [build(dict(row)) for row in rows]
    for item in known:
        if item.status == "saved":  # As he saved it: what he unticked isn't in the copy.
            item.fields = [f for f in item.fields if f.value]
    same = next((d for d in known if d.message_id == message_id and d.status == "pending"), None)
    before = next((d for d in known if d.message_id != message_id), None)
    return same, before if before and standing(before.fields) else None


def standing(fields: list[FormDraftField]) -> list[FormDraftField]:
    """The values as they stand on the card: as he changed them, without what he unticked."""
    return [
        f if f.mine is None else f.model_copy(update={"value": f.mine, "check": ""})
        for f in fields
        if f.keep
    ]


def merged(before: list[FormDraftField], new: list[FormDraftField]) -> list[FormDraftField]:
    """Values drafted earlier with the new ones among them; an empty one takes its field out.
    What he made of a value on the card stays when the model only repeats what it said."""
    fields = {f.number: f for f in before}
    for one in new:
        had = fields.get(one.number)
        if not (had and had.keep and had.mine is not None and one.value == had.value):
            fields[one.number] = one
    return [fields[n] for n in sorted(fields) if fields[n].value or fields[n].kind != "text"]


async def create(
    store: Store,
    attachment_id: str,
    chat_id: str,
    message_id: str,
    proposed: list[FormDraftField],
    before: FormDraft | None = None,
) -> FormDraft:
    """Draft values for his review. Those of `before` stay: they move on to this draft, or
    when they're filled in already, this one adds to that copy."""
    base = before.id if before and before.status == "saved" else None
    if before and not base:
        # As the card is now: he may have changed something since it was read.
        before = await draft(store, before.id)
        base, proposed = before.base, merged(before.fields, proposed)
    identifier, stamp = uid(), now()
    await store.batch(
        [
            (
                "INSERT INTO form_drafts(id,attachment_id,chat_id,message_id,values_json,status,"
                "base,created_at,updated_at) VALUES (?,?,?,?,?,'pending',?,?,?)",
                (identifier, attachment_id, chat_id, message_id, dumped(proposed), base)
                + (stamp, stamp),
            ),
            (
                "UPDATE form_drafts SET status='dismissed',next=?,updated_at=? "
                "WHERE id=? AND status!='saved'",
                (identifier, stamp, before.id if before else ""),
            ),
        ]
    )
    return await draft(store, identifier)


async def extend(store: Store, item: FormDraft, proposed: list[FormDraftField]) -> FormDraft:
    """More values from the same answer go on the same card."""
    await rewrite(
        store,
        "form_drafts",
        item.id,
        lambda rows: [
            f.model_dump() for f in merged([FormDraftField(**row) for row in rows], proposed)
        ],
    )
    return await draft(store, item.id)


async def change(store: Store, identifier: str, rows: list[FormRow]) -> FormDraft:
    """Keeps what he has changed on the card, for when he comes back to it, on another device,
    and for a later answer that goes on from it."""
    await draft(store, identifier)
    await rewrite(store, "form_drafts", identifier, changed({r.name: r for r in rows}, "name"))
    return await draft(store, identifier)


def dumped(fields: list[FormDraftField]) -> str:
    return json.dumps([item.model_dump() for item in fields])

"""Forms: keep a fillable PDF the user attached, list its fields, and fill reviewed copies.

`fill_form` is a write tool, so the model only drafts values; the user reviews them on the
card under the answer and taps Save, and only then is a filled copy written, next to the
original as `attachments/<id>.filled-<draft>.pdf`. The original is never changed and nothing
is ever submitted anywhere. Parsing and filling run in a worker process with a time limit,
because a PDF is untrusted input.
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..schemas import FormDraft, FormDraftField
from .fields import FormField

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


class Forms:
    def __init__(self, data_dir: Path, timeout: float = 30, concurrency: int = 2) -> None:
        self.data_dir = data_dir
        self.timeout = timeout
        self.capacity = asyncio.Semaphore(concurrency)

    async def run(self, *args: str) -> dict[str, Any]:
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
                    await asyncio.wait_for(process.wait(), self.timeout)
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

    async def fields(self, attachment_id: str) -> list[FormField]:
        path = original(self.data_dir, attachment_id)
        if not path.is_file():
            raise error("form_not_found")
        result = await self.run("fields", str(path))
        return [FormField(**item) for item in result["fields"]]

    async def fill(self, attachment_id: str, draft_id: str, values: dict[str, str]) -> int:
        target = filled(self.data_dir, attachment_id, draft_id)
        target.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix="aether-form-") as folder:
            chosen = Path(folder) / "values.json"
            chosen.write_text(json.dumps(values), encoding="utf-8")
            result = await self.run(
                "fill", str(original(self.data_dir, attachment_id)), str(chosen), str(target)
            )
        return int(result["filled"])

    def sweep(self, known: set[str]) -> None:
        """Remove kept forms, filled copies, documents' originals and photo text whose
        attachment is gone."""
        folder = self.data_dir / "attachments"
        for path in [
            *folder.glob("*.pdf"),
            *folder.glob("*.ocr.txt"),
            *folder.glob("*.now.txt"),
            *folder.glob("*.original.*"),
        ]:
            if path.name.split(".", 1)[0] not in known:
                path.unlink(missing_ok=True)


def companions(data_dir: Path, attachment_id: str) -> list[Path]:
    """Files kept beside an attachment, for deleting with it: a form's original and filled
    copies, a document's original, its text as changed, and a photo's recognized text."""
    folder = data_dir / "attachments"
    return [
        folder / f"{attachment_id}.pdf",
        folder / f"{attachment_id}.ocr.txt",
        folder / f"{attachment_id}.now.txt",
        *folder.glob(f"{attachment_id}.filled-*.pdf"),
        *folder.glob(f"{attachment_id}.original.*"),
    ]


async def forms_in_chat(store: Store, chat_id: str) -> list[dict[str, Any]]:
    """Fillable PDFs attached to sent messages in a chat, newest first."""
    rows = await store.rows(
        "SELECT a.id,a.filename,a.meta_json FROM attachments a JOIN messages m "
        "ON m.id=a.message_id WHERE m.chat_id=? AND a.kind='text' ORDER BY a.created_at DESC",
        (chat_id,),
    )
    found = []
    for row in rows:
        meta = json.loads(row["meta_json"] or "{}")
        if meta.get("form_fields"):
            found.append({"id": row["id"], "filename": row["filename"], **meta})
    return found


def build(row: dict[str, Any]) -> FormDraft:
    return FormDraft(
        id=str(row["id"]),
        attachment_id=str(row["attachment_id"]),
        filename=str(row["filename"]),
        message_id=row["message_id"],
        status=row["status"],
        fields=[FormDraftField(**item) for item in json.loads(row["values_json"])],
        filled=int(row["filled"] or 0),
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


async def create(
    store: Store,
    attachment_id: str,
    chat_id: str,
    message_id: str,
    proposed: list[FormDraftField],
) -> FormDraft:
    identifier, stamp = uid(), now()
    await store.execute(
        "INSERT INTO form_drafts(id,attachment_id,chat_id,message_id,values_json,status,"
        "created_at,updated_at) VALUES (?,?,?,?,?,'pending',?,?)",
        (
            identifier,
            attachment_id,
            chat_id,
            message_id,
            json.dumps([item.model_dump() for item in proposed]),
            stamp,
            stamp,
        ),
    )
    return await draft(store, identifier)

"""Form drafts: review what the model proposed for a fillable PDF, then fill a copy."""

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from ..db.connections import now
from ..errors import AppError
from ..forms import service
from ..schemas import FormDraft, FormRows, FormSave

router = APIRouter(prefix="/api/forms", tags=["forms"])


@router.get("/drafts")
async def drafts(message_id: str, request: Request) -> list[FormDraft]:
    return await service.drafts(request.app.state.store, message_id)


@router.patch("/drafts/{identifier}")
async def change(identifier: str, body: FormRows, request: Request) -> FormDraft:
    """Keep what the user has changed on the card so far. Nothing is filled yet, and a draft
    that was saved or discarded in the meantime stays as it is."""
    return await service.change(request.app.state.store, identifier, body.rows)


@router.post("/drafts/{identifier}/save")
async def save(identifier: str, body: FormSave, request: Request) -> FormDraft:
    """Fill a copy with the values the user kept. The original form is never changed."""
    store = request.app.state.store
    item = await service.draft(store, identifier)
    known = {field.name: field for field in item.fields}
    values = {v.name: v.value for v in body.values if v.name in known}
    if not values:
        raise AppError("validation_error", "Keep at least one value to fill.", 422)
    forms = request.app.state.forms
    source, before = await service.source(store, forms.data_dir, item)
    target = service.filled(forms.data_dir, item.attachment_id, item.id)
    filled = await forms.fill(source, target, {**before, **values})
    # The draft keeps the values as saved, so the card shows exactly what went in.
    for field in item.fields:
        field.value, field.mine, field.keep = values.get(field.name, ""), None, True
    await store.execute(
        "UPDATE form_drafts SET status='saved',filled=?,values_json=?,updated_at=? WHERE id=?",
        (
            filled,
            "[" + ",".join(f.model_dump_json() for f in item.fields) + "]",
            now(),
            identifier,
        ),
    )
    return await service.draft(store, identifier)


@router.post("/drafts/{identifier}/dismiss")
async def dismiss(identifier: str, request: Request) -> FormDraft:
    store = request.app.state.store
    await service.draft(store, identifier)
    await store.execute(
        "UPDATE form_drafts SET status='dismissed',updated_at=? WHERE id=? AND status='pending'",
        (now(), identifier),
    )
    return await service.draft(store, identifier)


@router.post("/drafts/{identifier}/restore")
async def restore(identifier: str, request: Request) -> FormDraft:
    """Discarded by mistake. A draft whose values went on to a later one stays as it is."""
    store = request.app.state.store
    await service.draft(store, identifier)
    await store.execute(
        "UPDATE form_drafts SET status='pending',updated_at=? "
        "WHERE id=? AND status='dismissed' AND next IS NULL",
        (now(), identifier),
    )
    return await service.draft(store, identifier)


@router.get("/drafts/{identifier}/file")
async def file(identifier: str, request: Request) -> FileResponse:
    item = await service.draft(request.app.state.store, identifier)
    path = service.filled(request.app.state.forms.data_dir, item.attachment_id, item.id)
    if item.status != "saved" or not path.is_file():
        raise AppError("not_found", "Save the draft to make a filled copy first.", 404)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=service.filled_name(item.filename),
        headers={"Cache-Control": "no-store"},
    )

import asyncio
import json

from fastapi import APIRouter, Request, Response

from ..db import chats, messages, settings
from ..db.connections import now, uid
from ..errors import AppError
from ..office import export
from ..runs.context import assemble
from ..schemas import BriefInfo, BriefTopic, Regenerate, RunResponse

router = APIRouter(prefix="/api/messages")


@router.post("/{identifier}/regenerate", status_code=202)
async def regenerate(identifier: str, body: Regenerate, request: Request) -> RunResponse:
    old = await messages.message(request.app.state.store, identifier)
    async with request.app.state.runs.chat_lock(old.chat_id):
        return await start_regeneration(identifier, body, request)


async def start_regeneration(identifier: str, body: Regenerate, request: Request) -> RunResponse:
    store = request.app.state.store
    old = await messages.message(store, identifier)
    if old.kind == "image":
        raise AppError("validation_error", "Use the image turn's Try again action.", 422)
    if old.role != "assistant":
        raise AppError("validation_error", "Only assistant messages can be regenerated.", 422)
    if any(r.chat_id == old.chat_id for r in await request.app.state.runs.active()):
        raise AppError("run_active", "This chat is still generating.", 409)
    chat = await chats.chat(store, old.chat_id)
    model = await request.app.state.registry.resolve(
        body.connection_id or chat.connection_id, body.model_id or chat.model_id
    )
    if chat.library_enabled:
        from ..library.privacy import guard

        await guard(store, model.connection_id, await settings.get(store))
    params = await request.app.state.registry.params(model, chat.params)
    history = await messages.list_messages(store, chat.id)
    brief = None
    if old.brief:  # The same day's brief again, gathered afresh.
        brief = BriefInfo(
            day=old.brief.day,
            place=old.brief.place,
            topics=[BriefTopic(topic=topic.topic) for topic in old.brief.topics],
        )
        history = [m for m in history if m.id == old.parent_id]
    assembled = await assemble(
        store,
        request.app.state.config.data_dir,
        chat,
        history,
        old.parent_id,
        model,
        params,
        await settings.get(store),
    )
    new_id, date = uid(), now()
    await store.batch(
        [
            (
                "INSERT INTO messages(id,chat_id,parent_id,role,status,connection_id,mode"
                "l_id,params_json,brief_json,created_at,updated_at) VALUES (?,?,?,'assist"
                "ant','streaming',?,?,?,?,?,?)",
                (
                    new_id,
                    old.chat_id,
                    old.parent_id,
                    model.connection_id,
                    model.model_id,
                    json.dumps(params),
                    brief.model_dump_json() if brief else None,
                    date,
                    date,
                ),
            ),
            (
                "UPDATE chats SET current_leaf_id=?,connection_id=?,model_id=?,updated_at"
                "=? WHERE id=?",
                (new_id, model.connection_id, model.model_id, date, chat.id),
            ),
        ]
    )
    assistant = await messages.message(store, new_id)
    run = request.app.state.runs.start(assistant, model, assembled, params, body.force_web)
    return RunResponse(run_id=run.id, assistant_message=assistant)


@router.get("/{identifier}/download")
async def download(identifier: str, request: Request, format: str = "docx") -> Response:
    """An answer as a Word document or an Excel workbook, made when asked for."""
    store = request.app.state.store
    message = await messages.message(store, identifier)
    if format not in export.MIME:
        raise AppError("validation_error", "Download format must be docx or xlsx.", 422)
    if message.role != "assistant" or message.kind != "text":
        raise AppError("validation_error", "Only answers can be downloaded as files.", 422)
    if message.status == "streaming" or not message.content.strip():
        raise AppError("validation_error", "This answer has nothing to download yet.", 422)
    chat = await chats.chat(store, message.chat_id)
    sources = (await messages.sources(store, message.chat_id)).get(message.id, [])
    # Figures are drawn with Matplotlib: off the event loop.
    body, name = await asyncio.to_thread(export.answer, message, chat, sources, format)
    return Response(
        body,
        media_type=export.MIME[format],
        headers={"Content-Disposition": export.disposition(name), "Cache-Control": "no-store"},
    )

import json
from collections.abc import Sequence
from urllib.parse import urlsplit

from ..errors import AppError
from ..schemas import (
    AgentInfo,
    BriefInfo,
    ErrorDetail,
    LibraryInfo,
    Message,
    MessageModel,
    Passage,
    ResearchInfo,
    Source,
    Stats,
    WatchInfo,
    WebInfo,
    WebRead,
)
from .attachments import attachment, recording_ref
from .core import Store
from .image_jobs import image_job


async def message(store: Store, identifier: str) -> Message:
    row = await store.one("SELECT * FROM messages WHERE id=?", (identifier,))
    if not row:
        raise AppError("not_found", "Message not found.", 404)
    attachments = [
        await attachment(store, str(r["id"]))
        for r in await store.rows("SELECT * FROM attachments WHERE message_id=?", (identifier,))
    ]
    model = None
    if row["connection_id"] and row["model_id"]:
        pref = await store.one(
            "SELECT display_name FROM model_prefs WHERE connection_id=? AND model_id=?",
            (row["connection_id"], row["model_id"]),
        )
        model = MessageModel(
            connection_id=str(row["connection_id"]),
            model_id=str(row["model_id"]),
            display_name=str(
                pref["display_name"] if pref and pref["display_name"] else row["model_id"]
            ),
        )
    return Message(
        **{
            **row,
            "model": model,
            "attachments": attachments,
            "error": ErrorDetail(**json.loads(str(row["error_json"])))
            if row["error_json"]
            else None,
            "stats": Stats(**json.loads(str(row["stats_json"]))) if row["stats_json"] else None,
            "web": WebInfo(**json.loads(str(row["web_json"]))) if row["web_json"] else None,
            "library": LibraryInfo(**json.loads(row["library_json"]))
            if row["library_json"]
            else None,
            "agent": AgentInfo(**json.loads(row["agent_json"])) if row.get("agent_json") else None,
            "files": json.loads(row["files_json"]) if row.get("files_json") else [],
            "brief": BriefInfo(**json.loads(row["brief_json"])) if row.get("brief_json") else None,
            "research": ResearchInfo(**json.loads(row["research_json"]))
            if row.get("research_json")
            else None,
            "watch": WatchInfo(**json.loads(row["watch_json"])) if row.get("watch_json") else None,
            "recording": await recording_ref(store, str(row["transcript_of"]))
            if row.get("transcript_of")
            else None,
            "images": [
                await image_job(store, r["job_id"])
                for r in await store.rows(
                    "SELECT job_id FROM message_images WHERE message_id=? ORDER BY position",
                    (identifier,),
                )
            ]
            if row["kind"] == "image"
            else None,
        }
    )


async def list_messages(store: Store, chat_id: str) -> list[Message]:
    return [
        await message(store, str(r["id"]))
        for r in await store.rows(
            "SELECT id FROM messages WHERE chat_id=? ORDER BY created_at,id", (chat_id,)
        )
    ]


async def sources(
    store: Store, chat_id: str, among: Sequence[str] | None = None
) -> dict[str, list[Source]]:
    """The sources of a chat's answers, or only of these."""
    out: dict[str, list[Source]] = {}
    only = ""
    asked: tuple[str, ...] = (chat_id,)
    if among is not None:
        only = f" AND message_id IN ({','.join('?' * len(among))})"
        asked = (chat_id, *among)
    for r in await store.rows(
        "SELECT message_sources.*,messages.created_at AS source_saved_at "
        "FROM message_sources JOIN messages ON message_i"
        f"d=messages.id WHERE chat_id=?{only} ORDER BY n",
        asked,
    ):
        cached = await store.one("SELECT fetched_at FROM page_cache WHERE url=?", (r["url"],))
        parsed = Source(
            **{
                **r,
                "domain": urlsplit(str(r["url"])).hostname or "",
                "fetched_at": str(cached["fetched_at"]) if cached else str(r["source_saved_at"]),
                "passages": json.loads(str(r["passages_json"])),
            }
        )
        out.setdefault(str(r["message_id"]), []).append(parsed)
    for r in await store.rows(
        "SELECT message_library_sources.*,messages.created_at AS source_saved_at "
        "FROM message_library_sources JOIN messages ON message_id=messages.id "
        f"WHERE chat_id=?{only} ORDER BY n",
        asked,
    ):
        parsed = Source(
            n=r["n"],
            title=r["filename"],
            site_name=r["filename"],
            domain="",
            fetched_at=r["source_saved_at"],
            kind="document",
            document_id=r["document_id"],
            page_start=r["page_start"],
            page_end=r["page_end"],
            cited=bool(r["cited"]),
            url=(
                f"/api/library/documents/{r['document_id']}/file"
                + (f"#page={r['page_start']}" if r["page_start"] else "")
            )
            if r["document_id"]
            else "",
            passages=[
                Passage.model_validate({"source_url": r["document_id"] or "", "ord": i, **p})
                for i, p in enumerate(json.loads(r["passages_json"]))
            ],
        )
        out.setdefault(str(r["message_id"]), []).append(parsed)
    return out


async def reads(store: Store, chat_id: str) -> dict[str, list[WebRead]]:
    out: dict[str, list[WebRead]] = {}
    for r in await store.rows(
        "SELECT web_reads.* FROM web_reads JOIN messages ON message_id=messages.id WHERE chat_id=?",
        (chat_id,),
    ):
        out.setdefault(str(r["message_id"]), []).append(WebRead(**r))
    return out


async def save(store: Store, msg: Message, final: bool = False) -> None:
    from .connections import now

    statements: list[tuple[str, tuple[object, ...]]] = [
        (
            "UPDATE messages SET content=?,reasoning=?,status=?,error_json=?,stats_js"
            "on=?,web_json=?,library_json=?,agent_json=?,files_json=?,brief_json=?,"
            "research_json=?,watch_json=?,updated_at=? WHERE id=?",
            (
                msg.content,
                msg.reasoning,
                msg.status,
                msg.error.model_dump_json() if msg.error else None,
                msg.stats.model_dump_json() if msg.stats else None,
                msg.web.model_dump_json() if msg.web else None,
                msg.library.model_dump_json() if msg.library else None,
                msg.agent.model_dump_json() if msg.agent else None,
                json.dumps(msg.files) if msg.files else None,
                msg.brief.model_dump_json() if msg.brief else None,
                msg.research.model_dump_json() if msg.research else None,
                msg.watch.model_dump_json() if msg.watch else None,
                now(),
                msg.id,
            ),
        )
    ]
    if final:
        statements += [
            ("DELETE FROM chat_search WHERE message_id=?", (msg.id,)),
            (
                "INSERT INTO chat_search(chat_id,message_id,title,content) SELECT chat_id"
                ",id,(SELECT title FROM chats WHERE id=chat_id),content FROM messages WHE"
                "RE id=?",
                (msg.id,),
            ),
        ]
    await store.batch(statements)

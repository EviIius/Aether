import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from ..errors import AppError
from ..schemas import (
    AgentInfo,
    AnswerDocument,
    BriefInfo,
    ErrorDetail,
    LibraryInfo,
    Message,
    MessageModel,
    Passage,
    RecordingRef,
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


async def asked_about(store: Store, identifiers: list[str]) -> list[RecordingRef]:
    if not identifiers:
        return []
    from ..meetings.asked import kept

    return await kept(store, [str(one) for one in identifiers])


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
            "document": AnswerDocument(**json.loads(row["document_json"]))
            if row.get("document_json")
            else None,
            "brief": BriefInfo(**json.loads(row["brief_json"])) if row.get("brief_json") else None,
            "research": ResearchInfo(**json.loads(row["research_json"]))
            if row.get("research_json")
            else None,
            "watch": WatchInfo(**json.loads(row["watch_json"])) if row.get("watch_json") else None,
            "recording": await recording_ref(store, str(row["transcript_of"]))
            if row.get("transcript_of")
            else None,
            "recordings": await asked_about(store, json.loads(row.get("recordings_json") or "[]")),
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
        "SELECT message_library_sources.*,messages.created_at AS source_saved_at,"
        "(SELECT created_at FROM attachments WHERE id=document_id) AS recorded "
        "FROM message_library_sources JOIN messages ON message_id=messages.id "
        f"WHERE chat_id=?{only} ORDER BY n",
        asked,
    ):
        said = r["kind"] == "recording"
        there = r["recorded"] if said else r["document_id"]
        parsed = Source(
            n=r["n"],
            title=r["filename"],
            site_name=r["filename"],
            domain="",
            published_at=r["dated"],
            fetched_at=r["source_saved_at"],
            kind=r["kind"],
            document_id=r["document_id"] if there else None,
            page_start=r["page_start"],
            page_end=r["page_end"],
            cited=bool(r["cited"]),
            url=located(r) if there else "",
            passages=[
                Passage.model_validate({"source_url": r["document_id"] or "", "ord": i, **p})
                for i, p in enumerate(json.loads(r["passages_json"]))
            ],
        )
        out.setdefault(str(r["message_id"]), []).append(parsed)
    return out


def located(row: dict[str, Any]) -> str:
    """Where a source of his own opens: a recording at its place in Meetings, or a file."""
    if row["kind"] == "recording":
        return f"/meetings/{row['document_id']}"
    page = f"#page={row['page_start']}" if row["page_start"] else ""
    return f"/api/library/documents/{row['document_id']}/file{page}"


async def reads(store: Store, chat_id: str) -> dict[str, list[WebRead]]:
    out: dict[str, list[WebRead]] = {}
    for r in await store.rows(
        "SELECT web_reads.* FROM web_reads JOIN messages ON message_id=messages.id WHERE chat_id=?",
        (chat_id,),
    ):
        out.setdefault(str(r["message_id"]), []).append(WebRead(**r))
    return out


def searchable(identifier: str) -> list[tuple[str, tuple[object, ...]]]:
    """A message as the chat search finds it: its text as it is now."""
    return [
        ("DELETE FROM chat_search WHERE message_id=?", (identifier,)),
        (
            "INSERT INTO chat_search(chat_id,message_id,title,content) SELECT chat_id"
            ",id,(SELECT title FROM chats WHERE id=chat_id),content FROM messages WHE"
            "RE id=?",
            (identifier,),
        ),
    ]


async def rewrite(store: Store, identifier: str, content: str) -> None:
    """A finished answer with other words in it (changes to notes that Jake applied)."""
    from .connections import now

    msg = await message(store, identifier)
    if msg.agent:  # What led to it shows above it: its old places in the text are gone.
        for step in msg.agent.steps:
            step.offset = 0
        for thought in msg.agent.thoughts:
            thought.offset = 0
    agent = msg.agent.model_dump_json() if msg.agent else None
    await store.batch(
        [
            (
                "UPDATE messages SET content=?,agent_json=?,updated_at=? WHERE id=?",
                (content, agent, now(), identifier),
            ),
            *searchable(identifier),
        ]
    )


async def save(store: Store, msg: Message, final: bool = False) -> None:
    from .connections import now

    statements: list[tuple[str, tuple[object, ...]]] = [
        (
            "UPDATE messages SET content=?,reasoning=?,status=?,error_json=?,stats_js"
            "on=?,web_json=?,library_json=?,agent_json=?,files_json=?,document_json=?,"
            "brief_json=?,research_json=?,watch_json=?,updated_at=? WHERE id=?",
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
                msg.document.model_dump_json() if msg.document else None,
                msg.brief.model_dump_json() if msg.brief else None,
                msg.research.model_dump_json() if msg.research else None,
                msg.watch.model_dump_json() if msg.watch else None,
                now(),
                msg.id,
            ),
        )
    ]
    if final:
        statements += searchable(msg.id)
    await store.batch(statements)

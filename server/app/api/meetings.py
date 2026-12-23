"""Recordings as meetings (SPEC §F24): the list, one of them with its transcript and notes, and
where something was said. Nothing here changes a recording or its transcript."""

from fastapi import APIRouter, Request

from ..db import attachments
from ..db.core import Store
from ..errors import AppError
from ..mcp import catalog
from ..mcp.catalog import Recording
from ..meetings import notes
from ..meetings.lines import called, lines
from ..meetings.notes import Written
from ..schemas import (
    Meeting,
    MeetingAction,
    MeetingDetail,
    MeetingFound,
    MeetingLine,
    MeetingNotes,
)

router = APIRouter(prefix="/api/meetings")


async def places(store: Store) -> dict[str, tuple[str, str]]:
    """The chat and message each recording was sent with."""
    return {
        row["id"]: (row["chat_id"], row["message_id"])
        for row in await store.rows(
            "SELECT a.id,m.chat_id,a.message_id FROM attachments a JOIN messages m "
            "ON m.id=a.message_id WHERE a.kind='audio'"
        )
    }


async def writing(store: Store) -> set[str]:
    rows = await store.rows("SELECT attachment_id FROM meeting_notes WHERE status='running'")
    return {row["attachment_id"] for row in rows}


def shown(
    recording: Recording, place: tuple[str, str] | None, written: Written | None, busy: bool
) -> Meeting:
    return Meeting(
        id=recording.id,
        title=called(recording),
        filename=recording.filename,
        at=recording.moment.isoformat(),
        timed=recording.exact or recording.recorded is None,
        added=recording.recorded is None,
        duration_seconds=recording.duration,
        words=recording.words,
        status=recording.status,  # type: ignore[arg-type]
        chat_id=place[0] if place else None,
        message_id=place[1] if place else None,
        chat_title=recording.chat_title,
        writing=busy,
        notes=MeetingNotes(
            chat_id=written.chat_id,
            message_id=written.message_id,
            gist=written.gist,
            decisions=written.decisions,
            actions=[
                MeetingAction(owner=one.owner, what=one.what, when=one.when)
                for one in written.actions
            ],
        )
        if written
        else None,
    )


@router.get("")
async def listing(request: Request) -> list[Meeting]:
    """Every recording, newest first."""
    store = request.app.state.store
    where, known, busy = await places(store), await notes.written(store), await writing(store)
    return [
        shown(recording, where.get(recording.id), known.get(recording.id), recording.id in busy)
        for recording in await catalog.recordings(store)
    ]


@router.get("/search")
async def search(request: Request, q: str) -> list[MeetingFound]:
    """The moments these words come up in, or something to the same effect."""
    from ..db import settings

    store = request.app.state.store
    question = " ".join(q.split())[:200]
    if not question:
        return []
    found = await request.app.state.recordings.search(
        await settings.get(store), [question], await catalog.recordings(store), 0.3
    )
    return [
        MeetingFound(
            id=one.recording.id,
            moments=[
                MeetingLine(
                    n=passage.first, text=passage.text, start=passage.start, end=passage.end
                )
                for passage in one.passages
            ],
        )
        for one in found
    ]


@router.post("/{identifier}/notes", status_code=202)
async def write(identifier: str, request: Request) -> MeetingDetail:
    """Have its notes written now, in a chat of their own (SPEC §F12)."""
    store = request.app.state.store
    if await store.one(
        "SELECT 1 AS n FROM meeting_notes WHERE attachment_id=? AND status='running'",
        (identifier,),
    ):
        raise AppError("run_active", "Its notes are being written already.", 409)
    if not await store.one(
        "SELECT 1 AS n FROM transcripts WHERE attachment_id=? AND status='ready'", (identifier,)
    ):
        raise AppError("transcript_not_ready", "Waiting for the transcript", 409)
    made = await request.app.state.notes.make(identifier)
    if made.status == "failed":
        raise AppError("notes_failed", made.detail or "The notes couldn't be written.", 422)
    return await detail(identifier, request)


@router.get("/{identifier}")
async def detail(identifier: str, request: Request) -> MeetingDetail:
    store = request.app.state.store
    recording = next((r for r in await catalog.recordings(store) if r.id == identifier), None)
    if recording is None:
        raise AppError("not_found", "That recording isn't here any more.", 404)
    written = (await notes.written(store)).get(identifier)
    base = shown(
        recording,
        (await places(store)).get(identifier),
        written,
        identifier in await writing(store),
    )
    said: list[MeetingLine] = []
    cleaned = False
    if recording.ready:
        value = await attachments.transcript(store, identifier)
        cleaned = value.cleaned_text is not None
        said = [
            MeetingLine(n=one.n, text=one.text, speaker=one.speaker, start=one.start, end=one.end)
            for one in lines(value, recording.split)
        ]
    return MeetingDetail(
        **base.model_dump(),
        lines=said,
        written=written.text if written else "",
        cleaned=cleaned,
    )

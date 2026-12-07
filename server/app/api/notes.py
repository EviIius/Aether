from fastapi import APIRouter, Request

from ..db.connections import now
from ..notes import note, recent
from ..schemas import MeetingNote

router = APIRouter(prefix="/api/notes")


@router.get("")
async def listing(request: Request) -> list[MeetingNote]:
    """Meeting notes written lately (recordings skipped when notes were turned on aren't
    listed), newest first."""
    return await recent(request.app.state.store)


@router.post("/{attachment_id}/seen", status_code=204)
async def seen(attachment_id: str, request: Request) -> None:
    """The notes were opened or dismissed, so they stop waiting on Home."""
    store = request.app.state.store
    await note(store, attachment_id)
    await store.execute(
        "UPDATE meeting_notes SET seen_at=? WHERE attachment_id=? AND seen_at IS NULL",
        (now(), attachment_id),
    )

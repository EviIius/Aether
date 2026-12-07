from fastapi import APIRouter, Request

from ..notes import recent
from ..schemas import MeetingNote

router = APIRouter(prefix="/api/notes")


@router.get("")
async def listing(request: Request) -> list[MeetingNote]:
    """Meeting notes written lately (recordings skipped when notes were turned on aren't
    listed), newest first."""
    return await recent(request.app.state.store)

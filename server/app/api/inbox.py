from fastapi import APIRouter, Request

from .. import inbox
from ..schemas import Inbox

router = APIRouter(prefix="/api/inbox")


@router.get("")
async def waiting(request: Request) -> Inbox:
    """Everything waiting for the user, newest first: memory suggestions, form values to
    review, and meeting notes not yet opened."""
    return await inbox.waiting(request.app.state.store)

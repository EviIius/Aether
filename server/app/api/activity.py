from fastapi import APIRouter, Query, Request

from ..db import activity
from ..schemas import ActivityPage

router = APIRouter(prefix="/api")


@router.get("/activity")
async def page(
    request: Request,
    before: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
) -> ActivityPage:
    """Every tool call the agent made, newest first."""
    return await activity.page(request.app.state.store, before, limit)

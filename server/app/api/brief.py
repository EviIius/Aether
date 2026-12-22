from fastapi import APIRouter, Request

from ..brief.service import Briefs
from ..schemas import Brief, BriefInput, Routine

router = APIRouter(prefix="/api/brief")


def briefs(request: Request) -> Briefs:
    service: Briefs = request.app.state.briefs
    return service


@router.get("")
async def state(request: Request) -> Brief:
    """The daily brief's settings and its newest edition, for Home."""
    return await briefs(request).state()


@router.put("")
async def save(body: BriefInput, request: Request) -> Routine:
    """Set the brief up, or change its schedule, place and topics."""
    return await briefs(request).save(body)


@router.post("/seen", status_code=204)
async def seen(request: Request) -> None:
    """The newest edition was read, or closed on Home."""
    await briefs(request).seen()

from fastapi import APIRouter, Request

from ..routines import Routines
from ..schemas import Routine, RoutineInput, RoutinePatch, RunResponse

router = APIRouter(prefix="/api")


def routines(request: Request) -> Routines:
    service: Routines = request.app.state.routines
    return service


@router.get("/routines")
async def listing(request: Request) -> list[Routine]:
    return await routines(request).all()


@router.put("/chats/{chat_id}/routine")
async def save(chat_id: str, body: RoutineInput, request: Request) -> Routine:
    """Make this chat a routine (or replace its schedule and prompt)."""
    return await routines(request).save(chat_id, body)


@router.patch("/routines/{identifier}")
async def patch(identifier: str, body: RoutinePatch, request: Request) -> Routine:
    return await routines(request).patch(identifier, body)


@router.delete("/routines/{identifier}", status_code=204)
async def delete(identifier: str, request: Request) -> None:
    await routines(request).delete(identifier)


@router.post("/routines/{identifier}/run", status_code=202)
async def run(identifier: str, request: Request) -> RunResponse:
    service = routines(request)
    response = await service.fire(await service.row(identifier), None)
    assert response is not None  # Run now raises instead of skipping.
    return response

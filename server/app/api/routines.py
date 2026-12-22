from fastapi import APIRouter, Request

from .. import background
from ..errors import AppError
from ..routines import Routines
from ..schemas import (
    BackgroundTask,
    Routine,
    RoutineCreate,
    RoutineInput,
    RoutinePatch,
    RunResponse,
    WatchInput,
)
from ..watch.service import Watches

router = APIRouter(prefix="/api")


def routines(request: Request) -> Routines:
    service: Routines = request.app.state.routines
    return service


@router.get("/routines")
async def listing(request: Request) -> list[Routine]:
    return await routines(request).all()


@router.post("/routines", status_code=201)
async def create(body: RoutineCreate, request: Request) -> Routine:
    """A scheduled task made on the Scheduled page, in a new chat of its own."""
    return await routines(request).create(body)


@router.get("/background")
async def others(request: Request) -> list[BackgroundTask]:
    """What Aether does by itself besides them: sites and feeds, the backup, meeting notes."""
    return await background.tasks(request.app.state)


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
    row = await service.row(identifier)
    if row["watch_json"]:
        raise AppError("validation_error", "A watch looks with POST /api/watches/{id}/look.", 422)
    response = await service.fire(row, None)
    assert response is not None  # Run now raises instead of skipping.
    return response


# Watches: "tell me when…" (SPEC §F21). They're listed, switched and removed as routines.


def watches(request: Request) -> Watches:
    service: Watches = request.app.state.watches
    return service


@router.post("/watches", status_code=201)
async def watch(body: WatchInput, request: Request) -> Routine:
    """A new watch in a chat of its own, which begins with its first look."""
    return await watches(request).create(body)


@router.put("/watches/{identifier}")
async def rewatch(identifier: str, body: WatchInput, request: Request) -> Routine:
    return await watches(request).save(identifier, body)


@router.post("/watches/{identifier}/look", status_code=202)
async def look(identifier: str, request: Request) -> Routine:
    """Look now, in the background."""
    await watches(request).memory(identifier)
    watches(request).soon(identifier)
    return await routines(request).routine(identifier)


@router.post("/watches/{identifier}/seen", status_code=204)
async def seen(identifier: str, request: Request) -> None:
    """What it told was read or put away, so it stops waiting on Home."""
    await watches(request).waits(identifier, None)

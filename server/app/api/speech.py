"""Answers read aloud (SPEC §F25): the voices there are, passages in, and their sound."""

from collections.abc import AsyncIterator

from fastapi import APIRouter, Request, Response
from sse_starlette import EventSourceResponse

from ..schemas import SpeechAsk, SpeechMade, SpeechState
from ..speech.service import Speech

router = APIRouter(prefix="/api/speech", tags=["speech"])


def speech(request: Request) -> Speech:
    found: Speech = request.app.state.speech
    return found


@router.get("")
async def state(request: Request) -> SpeechState:
    return await speech(request).state()


@router.get("/events")
async def events(request: Request) -> EventSourceResponse:
    """How far a voice's download is."""
    service = speech(request)

    async def stream() -> AsyncIterator[dict[str, str]]:
        yield {"event": "speech.state", "data": (await service.state()).model_dump_json()}
        async for _ in service.changes.follow():
            if await request.is_disconnected():
                break
            yield {"event": "speech.state", "data": (await service.state()).model_dump_json()}

    return EventSourceResponse(
        stream(), ping=15, headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.post("/voice")
async def fetch(request: Request) -> SpeechState:
    """The user's tap: Ollama downloads its voice."""
    return await speech(request).fetch()


@router.post("")
async def ask(body: SpeechAsk, request: Request) -> SpeechMade:
    """What will be read. Only a voice on this Mac reads it, and nothing is kept on disk."""
    return SpeechMade(ids=await speech(request).ask(body.passages, body.voice))


@router.get("/{identifier}")
async def sound(identifier: str, request: Request) -> Response:
    made = await speech(request).sound(identifier)
    return Response(
        made.data,
        media_type=made.media_type,
        headers={"Cache-Control": "private, no-store", "X-Seconds": f"{made.seconds:.3f}"},
    )

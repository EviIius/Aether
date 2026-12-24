"""Answers read aloud (SPEC §F25): the voices there are, passages in, and their sound. And a
conversation (§F26): what was said in, words out, and an answer said while it's written."""

import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from sse_starlette import EventSourceResponse

from ..errors import AppError
from ..schemas import (
    SpeechAsk,
    SpeechHeard,
    SpeechMade,
    SpeechName,
    SpeechSay,
    SpeechState,
    SpeechVoice,
    SpeechWish,
    TalkNumbers,
)
from ..speech.clips import LONGEST
from ..speech.live import live
from ..speech.service import Speech

Name = Annotated[str, Path(pattern="^[0-9a-f]{32}$")]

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


@router.post("/voices", status_code=201)
async def try_out(body: SpeechWish, request: Request) -> SpeechVoice:
    """A voice as he describes it, to hear before he keeps it. The same description and take
    give the same voice."""
    return await speech(request).try_out(body)


@router.put("/voices/{identifier}")
async def keep(identifier: str, body: SpeechName, request: Request) -> SpeechState:
    """Keeps the voice he just made under this name, or renames one he has."""
    await speech(request).own.keep(identifier, body.name)
    return await speech(request).state()


@router.delete("/voices/{identifier}")
async def let_go(identifier: str, request: Request) -> SpeechState:
    await speech(request).let_go(identifier)
    return await speech(request).state()


@router.post("")
async def ask(body: SpeechAsk, request: Request) -> SpeechMade:
    """What will be read. Only a voice on this Mac reads it, and nothing is kept on disk."""
    return SpeechMade(ids=await speech(request).ask(body.passages, body.voice))


@router.post("/wake")
async def wake(request: Request, voice: str | None = None, ears: bool = True) -> SpeechState:
    """A conversation begins: its voice and its ears are loaded. Or, without the ears, someone
    is about to try the voices."""
    return await speech(request).wake(voice, ears)


@router.post("/say")
async def say(body: SpeechSay, request: Request) -> Response:
    """A sentence as sound while it's made: 16-bit samples, 24,000 a second. Whoever stops
    listening stops the voice."""
    parts = await speech(request).say(body.text, body.voice, body.soon)
    headers = {"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"}
    if parts is None:
        return Response(status_code=204, headers=headers)
    # A voice that can't speak says so before anything is sent.
    first = await anext(parts, b"")

    async def whole() -> AsyncIterator[bytes]:
        try:
            yield first
            async for part in parts:
                yield part
        finally:
            await parts.aclose()

    return StreamingResponse(whole(), media_type="application/octet-stream", headers=headers)


@router.get("/answers/{run}")
async def answer(run: str, request: Request) -> EventSourceResponse:
    """An answer while it's written, for someone who listens: its words, and the sound of its
    first sentence. It may be asked for before its message has arrived."""

    async def stream() -> AsyncIterator[dict[str, str]]:
        told = live(request.app.state.runs, speech(request), run)
        try:
            async for kind, data in told:
                yield {"event": kind, "data": json.dumps(data)}
        except AppError:
            yield {"event": "done", "data": '{"ok": false}'}  # Its message never came.
        finally:
            await told.aclose()

    return EventSourceResponse(
        stream(), ping=15, headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


async def sound_of(request: Request) -> bytes:
    """What a request brings: whole samples of 16 bits, and not more than someone says at once."""
    sound = bytearray()
    async for part in request.stream():
        sound += part
        if len(sound) > LONGEST:
            raise AppError("speech_long", "That was too long to take in at once.", 413)
    return bytes(sound[: len(sound) // 2 * 2])


@router.post("/hear")
async def hear(
    request: Request,
    chat: str | None = None,
    clip: Annotated[str | None, Query(pattern="^[0-9a-f]{32}$")] = None,
    start: Annotated[int, Query(ge=0, le=LONGEST)] = 0,
) -> SpeechHeard:
    """What someone said: 16-bit samples, 16,000 a second, or the rest of a `clip` whose first
    `start` bytes came before. The names in the chat help."""
    sound = await sound_of(request)
    if clip and start:
        sound = await speech(request).clips.whole(clip, start, sound)
    rows = (
        await request.app.state.store.rows(
            "SELECT content FROM messages WHERE chat_id=? ORDER BY created_at DESC LIMIT 8", (chat,)
        )
        if chat
        else []
    )
    said = [str(row["content"]) for row in reversed(rows)]
    return SpeechHeard(text=await speech(request).hear(sound, said))


@router.post("/hear/{clip}", status_code=204)
async def hear_part(
    clip: Name, request: Request, start: Annotated[int, Query(ge=0, le=LONGEST)] = 0
) -> None:
    """A part of what he's saying, while he says it, from its byte `start` on."""
    speech(request).clips.add(clip, start, await sound_of(request))


@router.post("/talks", status_code=204)
async def talked(body: TalkNumbers, request: Request) -> None:
    """A conversation is over: how quick it was, and how often it was interrupted."""
    speech(request).talks.append(body)


@router.get("/talks")
async def talks(request: Request) -> list[TalkNumbers]:
    """The last conversations in numbers, for whoever looks into why one went badly. They're
    kept until Aether starts again."""
    return list(speech(request).talks)


@router.get("/{identifier}")
async def sound(identifier: str, request: Request) -> Response:
    made = await speech(request).sound(identifier)
    return Response(
        made.data,
        media_type=made.media_type,
        headers={"Cache-Control": "private, no-store", "X-Seconds": f"{made.seconds:.3f}"},
    )

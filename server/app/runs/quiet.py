"""One answer nobody sees: the small jobs the host gives a model beside a chat's own answers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import TYPE_CHECKING, Any

from ..errors import AppError
from ..providers.base import ChatRequest, Finish, ProviderEvent, ProviderMessage, TextDelta
from ..schemas import ModelInfo

if TYPE_CHECKING:
    from .manager import RunManager


async def reply(adapter: Any, request: ChatRequest, seconds: float) -> str:
    """What the model answers, by whoever has its turn already."""
    text = ""
    stream: AsyncGenerator[ProviderEvent, None] = adapter.stream(request)
    try:
        async with asyncio.timeout(seconds):
            async for event in stream:
                if isinstance(event, TextDelta):
                    text += event.text
                elif isinstance(event, Finish) and event.reason == "error":
                    raise AppError("provider_error", event.detail or "provider_error", 502)
    except TimeoutError:
        raise AppError("provider_timeout", "The model took too long.", 504) from None
    finally:
        await stream.aclose()
    return text


def small(model: ModelInfo, system: str, user: str, careful: bool = False) -> ChatRequest:
    """A request for one small job: without thinking, or when it needs care with a little."""
    wanted = "low" if careful else "off"
    offered = model.reasoning is not None and wanted in model.reasoning.options
    return ChatRequest(
        model.model_id,
        [ProviderMessage("system", system), ProviderMessage("user", user)],
        {},
        model.context_length,
        wanted if offered else None,
    )


async def quiet(manager: RunManager, model: ModelInfo, request: ChatRequest, seconds: float) -> str:
    """Such an answer in its turn: it waits like a chat's answer does."""
    conn = model.connection_id
    if conn not in manager.semaphores:
        row = await manager.store.one("SELECT max_concurrent FROM connections WHERE id=?", (conn,))
        limit = int(str(row["max_concurrent"])) if row else 1
        manager.semaphores[conn], manager.limits[conn] = asyncio.Semaphore(limit), limit
    async with manager.semaphores[conn]:
        return await reply(await manager.registry.adapter(conn), request, seconds)

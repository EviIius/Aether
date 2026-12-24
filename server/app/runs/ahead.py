"""The model reads what comes before a question while it's still being asked (SPEC §C7).

Before the first word of an answer the model reads the rules, the tools and all of the chat,
and keeps what it has read for the next message. But another chat may have come in between, or
the model was let go after half an hour. On 23 December 2026 the first answer of a conversation
began 6.7 seconds after his last word; reading was one and a half of them, and in a chat with a
recording it can be ten. So when he begins to type or to talk, a stand-in for his message goes
the way of a real one, up to the moment the model is asked. There the question is left out: the
model reads what's before it, writes one word, and that's all.

A chat's own next message then begins exactly like this: test_ahead.py holds it to that. How
much the model is to think stands at the very beginning of what it reads (Qwen4), so whoever
talks is read ahead for without thinking, like his message will be. Until 23 December 2026 that
was left out: the first answer of every talk began 1.5 seconds after his words, not 0.25.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import nullcontext
from dataclasses import replace
from typing import TYPE_CHECKING

from ..db import settings
from ..db.connections import now, uid
from ..errors import AppError
from ..office.reading import quick
from ..providers.base import ChatRequest
from ..providers.ollama import Ollama
from ..schemas import Chat, Message, ModelInfo
from .context import assemble

if TYPE_CHECKING:
    from .manager import RunManager

MOST = 100_000  # Tokens. More takes over a minute, which is too long on a guess.
log = logging.getLogger(__name__)


class Read(Exception):  # noqa: N818 - it isn't an error, only the end of it.
    """All that comes before the question has been read."""


def begins(request: ChatRequest, before: ChatRequest) -> bool:
    """Whether a request starts with all that was read."""
    return (
        request.model_id == before.model_id
        and request.context_length == before.context_length
        and request.reasoning == before.reasoning
        and request.tools == before.tools
        and request.messages[: len(before.messages)] == before.messages
    )


class Ahead:
    """For one chat at a time: the one he's in."""

    def __init__(self, manager: RunManager) -> None:
        self.manager = manager
        self.task: asyncio.Task[None] | None = None
        self.chat: Chat | None = None
        self.spoken = False
        self.now: ChatRequest | None = None  # What the model reads at this moment.

    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    def start(
        self, chat: Chat, messages: list[Message], model: ModelInfo, spoken: bool = False
    ) -> None:
        if self.busy and (self.chat, self.spoken) == (chat, spoken):
            return
        self.stop()
        self.chat, self.spoken = chat, spoken
        self.task = asyncio.create_task(self.go(chat, messages, model, spoken), name="ahead")

    def stop(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()

    def make_way(self, request: ChatRequest) -> None:
        """Something is asked. What's being read for it goes on, anything else ends."""
        if self.now is None or not begins(request, self.now):
            self.stop()

    async def go(self, chat: Chat, messages: list[Message], model: ModelInfo, spoken: bool) -> None:
        from .manager import Run

        manager = self.manager
        question = Message(
            id=uid(),
            chat_id=chat.id,
            parent_id=chat.current_leaf_id,
            role="user",
            content="",
            status="complete",
            created_at=now(),
        )
        try:
            values = await settings.get(manager.store)
            params = await manager.registry.params(model, chat.params)
            if spoken and (least := quick(model)):
                params = {**params, "reasoning": least}
            said = [*messages, question]
            context = await assemble(
                manager.store, manager.data_dir, chat, said, question.id, model, params, values
            )
            if context.used_tokens > MOST:
                return
            answer = question.model_copy(
                update={"id": uid(), "parent_id": question.id, "role": "assistant"}
            )
            run = Run(uid(), answer, ahead=chat)
            await manager.generate(run, model, context, params, False)
            if not model.loaded:
                manager.registry.updated = 0  # It is now.
        except AppError as exc:
            log.info("Nothing was read ahead: %s", exc.code)

    async def read(self, adapter: Ollama, request: ChatRequest) -> None:
        """Behind everyone who asks something."""
        params = {**request.params, "max_tokens": 1}
        before = replace(request, messages=request.messages[:-1], params=params)
        capacity = adapter.capacity
        async with capacity.lease(background=True) if capacity else nullcontext():
            self.now = before
            stream = adapter.native_stream(before)
            try:
                async for _ in stream:
                    pass
            finally:
                self.now = None
                await stream.aclose()

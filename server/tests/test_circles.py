"""A model that goes round in circles is stopped, and asked once more (runs/circles.py)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.providers.base import (
    ChatRequest,
    Finish,
    ProviderEvent,
    ProviderMessage,
    ReasoningDelta,
    TextDelta,
    ToolCall,
)
from app.providers.ollama import Ollama
from app.runs.circles import Circles, straight
from tests.test_agent import ask, web  # noqa: F401
from tests.test_chat import chat_app, finish  # noqa: F401

ROUND = "I'll read the garden list first, then I'll write the answer. Let me make the call. "
FRESH = " ".join(
    f"Bed {n} gets {n * 7} liters and {n * 3} seeds of kind {n * 11}." for n in range(400)
)


def heard(text: str, size: int = 7) -> int | None:
    """How many letters it took to notice."""
    circles = Circles()
    for at in range(0, len(text), size):
        if circles.heard(text[at : at + size]):
            return at + size
    return None


def test_the_same_over_and_over_is_noticed_soon() -> None:
    at = heard(FRESH[:3000] + ROUND * 200)
    assert at and 3000 < at < 3000 + 30 * len(ROUND)
    assert heard("specifically " * 2000)
    assert heard("专门" * 12000)  # Without a space between them.


def test_going_back_over_a_draft_is_no_circle() -> None:
    assert heard(FRESH) is None
    # Written out once more in full, and a sentence of it that's gone back to all the time.
    draft, rest = FRESH[:3000], FRESH[3000:]
    parts = [rest[at : at + 160] for at in range(0, len(rest), 160)]
    assert heard(draft + " " + draft + "".join(f" {ROUND}{part}" for part in parts)) is None


class Model:
    """Thinks one of these after another, and then answers."""

    def __init__(self, *thinks: str) -> None:
        self.thinks, self.levels, self.closed = list(thinks), list[str | None](), 0

    async def stream(self, request: ChatRequest) -> AsyncGenerator[ProviderEvent, None]:
        text = self.thinks[len(self.levels)]
        self.levels.append(request.reasoning)
        try:
            for at in range(0, len(text), 9):
                yield ReasoningDelta(text[at : at + 9])
            yield TextDelta("Water bed 4.")
            yield Finish("stop")
        finally:
            self.closed += 1


async def told(model: Any, level: str = "high") -> tuple[str, int, list[ProviderEvent]]:
    cuts: list[int] = []
    request = ChatRequest("m", [ProviderMessage("user", "Which bed?")], reasoning=level)
    events = [e async for e in straight(model, request, "off", lambda: cuts.append(1))]
    text = "".join(event.text for event in events if isinstance(event, TextDelta))
    return text, len(cuts), events


async def test_it_is_asked_once_more_with_less_thinking() -> None:
    model = Model(ROUND * 900, "")
    text, cuts, events = await told(model)
    assert (text, cuts, model.levels, model.closed) == ("Water bed 4.", 1, ["high", "off"], 2)
    assert len(events) < 1000 and isinstance(events[-1], Finish)
    assert sum(isinstance(event, Finish) for event in events) == 1


async def test_one_that_goes_on_in_circles_ends() -> None:
    model = Model(ROUND * 900, ROUND * 900)
    text, cuts, events = await told(model)
    assert (text, cuts, model.closed) == ("", 2, 2) and isinstance(events[-1], Finish)


async def test_one_that_does_not_is_left_alone() -> None:
    model = Model(FRESH)
    text, cuts, _ = await told(model)
    assert (text, cuts, model.levels) == ("Water bed 4.", 0, ["high"])


async def test_an_answer_in_circles_ends_there(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def stream(self: Ollama, request: ChatRequest) -> AsyncGenerator[ProviderEvent, None]:
        while True:  # Nothing in the model ends it.
            yield TextDelta(ROUND)

    monkeypatch.setattr(Ollama, "stream", stream)
    app, client, _ = chat_app
    message = (await finish(app, await ask(client, "Which bed?", web=False))).message
    assert message.status == "complete" and len(message.content) < 60 * len(ROUND)


async def test_the_same_call_is_not_made_twice(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[ChatRequest] = []

    async def stream(self: Ollama, request: ChatRequest) -> AsyncGenerator[ProviderEvent, None]:
        seen.append(request)
        if request.tools:
            yield ToolCall("1", "calculate", '{"expression": "8 * 1.5"}')
        else:
            yield TextDelta("It's 12.")
        yield Finish("stop")

    monkeypatch.setattr(Ollama, "stream", stream)
    app, client, _ = chat_app
    message = (await finish(app, await ask(client, "How much water?"))).message
    assert message.content == "It's 12." and message.agent
    # Made once, asked for three times more, and then it had to answer.
    assert message.agent.calculations == 1 and len(message.agent.steps) == 1
    assert len(seen) == 5 and "same call before" in seen[2].messages[-1].content

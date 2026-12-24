"""An answer that begins by thinking out loud is asked for again (runs/outloud.py)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

import pytest

from app.providers.base import (
    ChatRequest,
    Finish,
    ProviderEvent,
    ProviderMessage,
    TextDelta,
    ToolCall,
)
from app.runs.outloud import begins, plain
from tests.test_chat import finish


@pytest.mark.parametrize(
    ("text", "aloud"),
    [
        ("The user just said thanks.", True),
        ("the user's message is a thank you", True),
        ("Okay, the user is happy", True),
        ("  \nThe user\n", None),  # What comes next?
        ("The use", None),
        ("", None),
        ("Okay", None),
        ("The username goes first.", False),
        ("The usual: butter and salt.", False),
        ("Okay, then you're set.", False),
        ("You're welcome.", False),
        ("Thanks! The user is you.", False),
    ],
)
def test_the_first_words_give_it_away(text: str, aloud: bool | None) -> None:
    assert begins(text) is aloud


class Model:
    """Says one of these after another, a few letters at a time."""

    def __init__(self, *says: str) -> None:
        self.says, self.asked, self.closed = list(says), 0, 0

    async def stream(self, request: ChatRequest) -> AsyncGenerator[ProviderEvent, None]:
        text = self.says[self.asked]
        self.asked += 1
        try:
            for at in range(0, len(text), 5):
                yield TextDelta(text[at : at + 5])
            yield ToolCall("1", "calculate", "{}")
            yield Finish("stop")
        finally:
            self.closed += 1


async def told(model: Any, reasoning: str = "off", **more: Any) -> tuple[str, list[str]]:
    request = ChatRequest("m", [ProviderMessage("user", "Nice.")], reasoning=reasoning)
    events = [event async for event in plain(model, request, **more)]
    text = "".join(event.text for event in events if isinstance(event, TextDelta))
    return text, [type(event).__name__ for event in events if not isinstance(event, TextDelta)]


async def test_a_thought_is_stopped_and_the_answer_asked_for_again() -> None:
    model = Model("The user just said nice. I should be brief.", "Glad you like it.")
    assert await told(model) == ("Glad you like it.", ["ToolCall", "Finish"])
    assert (model.asked, model.closed) == (2, 2)


async def test_the_last_try_is_taken_as_it_is() -> None:
    story = "The user opens the app and signs in."
    model = Model(story, story, story)
    assert (await told(model))[0] == story and model.asked == 2
    model = Model(story, story, story)
    assert (await told(model, again=2))[0] == story and model.asked == 3


async def test_instructions_read_out_count_too() -> None:
    model = Model("This is a spoken conversation: a program", "Glad to hear it.")
    said = await told(model, also=("this is a spoken conversation",))
    assert said[0] == "Glad to hear it."


async def test_a_model_that_thinks_is_left_alone() -> None:
    model = Model("The user opens the app.")
    assert (await told(model, reasoning="on"))[0] == "The user opens the app."
    assert model.asked == 1


async def test_nothing_of_a_short_answer_is_lost() -> None:
    for text in ("The user", "Ok", ""):
        assert await told(Model(text)) == (text, ["ToolCall", "Finish"])


async def test_an_answer_in_a_chat_is_asked_for_again(chat_app: Any) -> None:
    app, client, runtime = chat_app
    connection = (await client.get("/api/connections")).json()[0]["id"]
    new = {"connection_id": connection, "model_id": "fake-reasoning", "web_enabled": False}
    said = "The user just said thanks."
    for body, level, asked in (
        ({"spoken": True}, "on", 4),  # Someone listens: three more times.
        ({}, "off", 2),
        ({}, "on", 1),
    ):
        chat = (await client.post("/api/chats", json=new)).json()["id"]
        params = {"params": {"reasoning": level}}
        assert (await client.patch(f"/api/chats/{chat}", json=params)).status_code == 200
        runtime.state.captures.clear()
        sent = {"content": f"#say {said}", **body}
        run = await finish(
            app, (await client.post(f"/api/chats/{chat}/messages", json=sent)).json()
        )
        assert run.message.content.endswith(said)  # The last is taken as it is.
        calls = [c for c in runtime.state.captures if "#say" in str(c.get("messages", [""])[-1])]
        assert len([c for c in calls if "The name of this chat:" not in str(c)]) == asked

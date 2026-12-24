"""What the model reads while a question is still being asked is how the question's own request
begins, word for word: otherwise it reads everything again."""

import asyncio
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI

from app.capacity import Capacity
from app.speech import talk
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_notes import recording

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]


def asked(runtime: FastAPI) -> list[dict[str, Any]]:
    return [one for one in runtime.state.captures if "messages" in one]


async def read(app: FastAPI, client: httpx.AsyncClient, runtime: FastAPI, **body: Any) -> Any:
    """The request that goes out for a chat before anything is asked."""
    count = len(asked(runtime))
    told = await client.post("/api/chats/ahead", json=body)
    assert told.status_code == 202, told.text
    if not told.json()["reading"]:
        return None
    await app.state.runs.ahead.task
    sent = asked(runtime)[count:]
    assert len(sent) <= 1
    return sent[0] if sent else None


async def ask(app: FastAPI, client: httpx.AsyncClient, chat: str, **send: Any) -> Any:
    response = await client.post(f"/api/chats/{chat}/messages", json=send)
    assert response.status_code == 202, response.text
    await finish(app, response.json())
    return response.json()["assistant_message"]["id"]


def begins(request: dict[str, Any], like: dict[str, Any]) -> bool:
    """Whether a request starts with all of another one."""
    count = len(like["messages"])
    return bool(
        request["messages"][:count] == like["messages"]
        and request.get("tools") == like.get("tools")
        and request.get("think") == like.get("think")
        and request["options"]["num_ctx"] == like["options"]["num_ctx"]
    )


@pytest.mark.parametrize("model", ["fake-chat", "fake-tools"])
@pytest.mark.parametrize("web", [True, False])
async def test_a_new_chat_begins_as_it_was_read(chat_app: App, model: str, web: bool) -> None:  # noqa: F811
    app, client, runtime = chat_app
    connection = app.state.test_connection
    await client.post("/api/memory", json={"text": "They grow leeks."})
    new = {"connection_id": connection, "model_id": model, "web_enabled": web}
    before = await read(app, client, runtime, **new)
    if web and model == "fake-chat":
        assert before is None  # It's given pages it can't know yet.
        return
    assert [m["role"] for m in before["messages"]] == ["system"]
    assert before["options"]["num_predict"] == 1
    assert (await client.get("/api/chats")).json()["items"] == []
    for spoken in (False, True):
        count = len(asked(runtime))
        chat = (await client.post("/api/chats", json=new)).json()["id"]
        await ask(app, client, chat, content="When are leeks ready?", spoken=spoken)
        sent = asked(runtime)[count]
        assert begins(sent, before)
        # The rule for spoken answers stands behind the words, never in the system's.
        said = sent["messages"][-1]["content"]
        assert said.endswith("When are leeks ready?") and (talk.RULE in said) is spoken


async def test_who_talks_is_read_ahead_for_without_thinking(chat_app: App) -> None:  # noqa: F811
    """How much it's to think stands at the beginning of what the model reads: with another
    level it reads everything again."""
    app, client, runtime = chat_app
    new = {"connection_id": app.state.test_connection, "model_id": "fake-reasoning"}
    chat, parent = "", None
    for spoken in (True, False, True):
        body = {"chat_id": chat} if chat else new
        before = await read(app, client, runtime, **body, spoken=spoken)
        assert (before.get("think") is False) is spoken
        chat = chat or (await client.post("/api/chats", json=new)).json()["id"]
        count = len(asked(runtime))
        more = {"parent_id": parent, "spoken": spoken}
        parent = await ask(app, client, chat, content="When are leeks ready?", **more)
        assert begins(asked(runtime)[count], before)
    # Reading for a message that's typed is no use to one that's said.
    ahead = app.state.runs.ahead
    runtime.state.stuck = {"model": "another", "until": "2030-01-01T00:00:00+00:00"}
    await client.post("/api/chats/ahead", json={"chat_id": chat})
    typed = ahead.task
    await client.post("/api/chats/ahead", json={"chat_id": chat, "spoken": True})
    assert ahead.task is not typed and ahead.busy
    runtime.state.stuck = None
    ahead.stop()


async def test_a_chat_goes_on_as_it_was_read(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    new = {"connection_id": app.state.test_connection, "model_id": "fake-tools"}
    chat = (await client.post("/api/chats", json=new)).json()["id"]
    first = await ask(app, client, chat, content="#say Kale and leeks.", spoken=True)
    before = await read(app, client, runtime, chat_id=chat)
    assert [m["role"] for m in before["messages"]] == ["system", "user", "assistant"]
    # A chat remembers what was said, not how it was asked for.
    assert before["messages"][1]["content"] == "#say Kale and leeks."
    saved = (await client.get(f"/api/chats/{chat}")).json()
    assert len(saved["messages"]) == 2
    count = len(asked(runtime))
    await ask(app, client, chat, content="#say In spring.", parent_id=first)
    assert begins(asked(runtime)[count], before)


async def test_it_makes_way_for_every_other_question(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    model = {"connection_id": app.state.test_connection, "model_id": "fake-tools"}
    new = {**model, "web_enabled": True}
    ahead = app.state.runs.ahead

    async def begin(**body: Any) -> asyncio.Task[None]:
        """Another model is in the way, so that it's still reading when someone asks."""
        runtime.state.stuck = {"model": "another", "until": "2030-01-01T00:00:00+00:00"}
        assert (await client.post("/api/chats/ahead", json=body)).json() == {"reading": True}
        async with asyncio.timeout(5):
            while not ahead.now:
                await asyncio.sleep(0.01)
        return cast(asyncio.Task[None], ahead.task)

    async def send(chat: str, content: str, **more: Any) -> tuple[Any, bool]:
        """A message, and whether what was being read went on beside it."""
        body = {"content": content, **more}
        response = await client.post(f"/api/chats/{chat}/messages", json=body)
        assert response.status_code == 202, response.text
        await asyncio.sleep(0.1)
        went_on = ahead.busy
        runtime.state.stuck = None
        run = await finish(app, response.json())
        assert run.message.status == "complete"
        return response.json()["assistant_message"]["id"], went_on

    first = (await client.post("/api/chats", json=new)).json()["id"]
    task = await begin(**new)
    # Asked for again, it goes on.
    await client.post("/api/chats/ahead", json=new)
    assert ahead.task is task
    # The message that begins this chat begins with what's being read…
    parent, went_on = await send(first, "#say Yes.")
    assert went_on
    # …this one belongs to another chat…
    await begin(chat_id=first)
    second = (await client.post("/api/chats", json=new)).json()["id"]
    _, went_on = await send(second, "#say No.")
    assert not went_on
    # …and this one to the same chat, but he has turned the web off since.
    await begin(chat_id=first)
    await client.patch(f"/api/chats/{first}", json={"web_enabled": False})
    parent, went_on = await send(first, "#say Maybe.", parent_id=parent)
    assert not went_on
    await begin(chat_id=first)
    parent, went_on = await send(first, "#say Sure.", parent_id=parent)
    assert went_on


async def test_a_question_does_not_wait_behind_what_has_not_begun(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    new = {"connection_id": app.state.test_connection, "model_id": "fake-tools"}
    chat = (await client.post("/api/chats", json=new)).json()["id"]
    capacity = app.state.registry.capacity = Capacity()
    async with capacity.lease():  # Something else has the model.
        await client.post("/api/chats/ahead", json=new)
        await asyncio.sleep(0.05)
        assert app.state.runs.ahead.busy and not app.state.runs.ahead.now
        body = {"content": "#say Yes."}
        response = await client.post(f"/api/chats/{chat}/messages", json=body)
        await asyncio.sleep(0.05)
        assert not app.state.runs.ahead.busy  # It would only be read after the answer.
    run = await finish(app, response.json())
    assert [event.type for event in run.events[:2]] == ["run.started", "run.queued"]


async def test_a_project_and_a_recording_are_read_too(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    new = {"connection_id": app.state.test_connection, "model_id": "fake-tools"}
    project = (await client.post("/api/folders", json={"name": "Shed"})).json()["id"]
    told = {"instructions": "Prices in dollars."}
    await client.patch(f"/api/folders/{project}", json=told)
    before = await read(app, client, runtime, **new, folder_id=project)
    assert "Prices in dollars." in before["messages"][0]["content"]
    count = len(asked(runtime))
    chat = (await client.post("/api/chats", json={**new, "folder_id": project})).json()["id"]
    await ask(app, client, chat, content="#say Two hundred dollars.")
    assert begins(asked(runtime)[count], before)

    # Its words stand in the first message; the next question comes after all of them.
    await recording(app, "fence", text="The fence is due in March.")
    chat = (await client.post("/api/chats", json=new)).json()["id"]
    first = await ask(app, client, chat, content="#say In March.", transcript_of="fence")
    before = await read(app, client, runtime, chat_id=chat)
    assert "The fence is due in March." in before["messages"][1]["content"]
    count = len(asked(runtime))
    await ask(app, client, chat, content="#say The fence.", parent_id=first)
    assert begins(asked(runtime)[count], before)


async def test_nothing_is_read_where_it_would_not_help(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    connection = app.state.test_connection
    missing = {"connection_id": connection, "model_id": "gone"}
    assert (await client.post("/api/chats/ahead", json=missing)).status_code == 422
    assert (await client.post("/api/chats/ahead", json={"chat_id": "x"})).status_code == 404
    new = {"connection_id": connection, "model_id": "fake-tools"}
    chat = (await client.post("/api/chats", json=new)).json()["id"]
    await client.patch(f"/api/chats/{chat}", json={"library_enabled": True})
    assert await read(app, client, runtime, chat_id=chat) is None

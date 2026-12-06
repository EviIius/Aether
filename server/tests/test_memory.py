import httpx
import pytest
from fastapi import FastAPI

from app import memory
from app.db.connections import now, uid
from tests.test_agent import ask, model_calls, web  # noqa: F401
from tests.test_chat import chat_app, finish  # noqa: F401


@pytest.mark.parametrize(
    ("text", "asks"),
    [
        ("Remember that I prefer metric units", True),
        ("From now on, answer in British English", True),
        ("please don't forget my sister's name is Avery", True),
        ("Keep in mind I'm on a budget", True),
        ("What's the weather tomorrow?", False),
        ("Who won the 2021 NBA Finals?", False),
        # Words inside attached files or transcripts aren't the user asking.
        ('<file name="a.txt">remember the milk</file>\nSummarize this', False),
        ('<transcript name="call.m4a" duration="0:01:00">from now on</transcript>\nNotes', False),
    ],
)
def test_only_a_request_to_remember_offers_the_tool(text: str, asks: bool) -> None:
    assert memory.asks_to_remember(text) is asks


async def test_memories_are_added_edited_deduplicated_and_forgotten(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    _, client, _ = chat_app
    first = await client.post("/api/memory", json={"text": "Keeps three  synthetic beehives"})
    assert first.status_code == 201
    assert first.json()["text"] == "Keeps three synthetic beehives"
    assert first.json()["source"] == "you"
    second = (await client.post("/api/memory", json={"text": "Prefers metric units"})).json()
    again = await client.post("/api/memory", json={"text": "keeps THREE synthetic beehives"})
    assert again.json()["id"] == first.json()["id"]  # The same fact once, brought to the top.
    assert [m["id"] for m in (await client.get("/api/memory")).json()] == [
        first.json()["id"],
        second["id"],
    ]
    edited = await client.patch(f"/api/memory/{second['id']}", json={"text": "Uses metric"})
    assert edited.json()["text"] == "Uses metric"
    assert (await client.post("/api/memory", json={"text": "x"})).status_code == 422
    assert (await client.patch("/api/memory/missing", json={"text": "ok ok"})).status_code == 404
    assert (await client.delete(f"/api/memory/{second['id']}")).status_code == 204
    assert (await client.delete(f"/api/memory/{second['id']}")).status_code == 404
    assert [m["text"] for m in (await client.get("/api/memory")).json()] == [
        "Keeps three synthetic beehives"
    ]


async def test_every_chat_on_this_mac_gets_the_memory(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await client.post("/api/memory", json={"text": "Prefers metric units"})
    await client.post("/api/memory", json={"text": "Keeps three synthetic beehives"})
    await finish(app, await ask(client, "Hello there", web=False, model="fake-chat"))
    system = model_calls(runtime)[-1]["messages"][0]["content"]
    assert memory.HEADER in system
    assert system.index("- Keeps three synthetic beehives") < system.index("- Prefers metric units")

    await client.patch("/api/settings", json={"memory.enabled": False})
    await finish(app, await ask(client, "Hello again", web=False, model="fake-chat"))
    assert memory.HEADER not in model_calls(runtime)[-1]["messages"][0]["content"]
    assert (await client.patch("/api/settings", json={"memory.enabled": "no"})).status_code == 422


async def test_memory_stays_off_the_wire_for_models_off_this_mac(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    store = app.state.store
    await client.post("/api/memory", json={"text": "Prefers metric units"})
    remote = uid()
    await store.execute(
        "INSERT INTO connections (id,kind,name,base_url,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?)",
        (remote, "openai_compat", "Remote", "https://models.example/v1", now(), now()),
    )
    local = (await client.get("/api/connections")).json()[0]["id"]
    values = (await client.get("/api/settings")).json()
    assert (await memory.block(store, values, local))[1] == ["Prefers metric units"]
    assert await memory.block(store, values, remote) == ("", [])
    # Turning "Only with models on this Mac" off is the user's call.
    assert (await memory.block(store, {**values, "memory.requires_local": False}, remote))[1]


async def test_the_model_suggests_a_memory_only_when_asked_and_you_save_it(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    store = app.state.store
    # A plain question: no remember tool, and the web-only payload is unchanged.
    await finish(app, await ask(client, "Who won the 2021 NBA Finals?"))
    names = [t["function"]["name"] for t in model_calls(runtime)[-1]["tools"]]
    assert "remember" not in names

    # Asked to remember, even with web search off: the tool is there, and what the model
    # suggests waits for the user (a write tool needs approval).
    response = await ask(client, "#agent:remember Remember that I prefer metric units", web=False)
    run = await finish(app, response)
    agent = run.message.agent
    assert agent and [(s.kind, s.label, s.status, s.result) for s in agent.steps] == [
        ("memory", "Suggested a memory", "done", "Waiting for you")
    ]
    listed = (await client.get("/api/memory")).json()
    assert [(m["text"], m["source"], m["status"]) for m in listed] == [
        ("Prefers metric units", "chat", "pending")
    ]
    assert listed[0]["chat_id"] == run.message.chat_id
    assert listed[0]["message_id"] == run.message.id
    assert listed[0]["chat_title"]
    values = (await client.get("/api/settings")).json()
    local = (await client.get("/api/connections")).json()[0]["id"]
    assert await memory.block(store, values, local) == ("", [])  # Not used before Save.
    activity = (await client.get("/api/activity")).json()["items"]
    assert any(item["tool"] == "remember" and item["tier"] == "write" for item in activity)

    saved = await client.post(f"/api/memory/{listed[0]['id']}/save")
    assert saved.json()["status"] == "saved"
    assert (await client.post(f"/api/memory/{listed[0]['id']}/save")).json()["status"] == "saved"
    assert (await memory.block(store, values, local))[1] == ["Prefers metric units"]
    assert (await client.post("/api/memory/missing/save")).status_code == 404

    # Suggesting a saved fact again changes nothing.
    run = await finish(
        app, await ask(client, "#agent:remember Remember that I prefer metric units", web=False)
    )
    assert run.message.agent and run.message.agent.steps[0].result == "Already saved"
    assert [m["status"] for m in (await client.get("/api/memory")).json()] == ["saved"]


async def test_a_suggestion_moves_to_the_newest_answer_and_your_own_add_saves_it(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    first = await finish(
        app, await ask(client, "#agent:remember Remember that I prefer metric units", web=False)
    )
    second = await finish(
        app, await ask(client, "#agent:remember Please remember metric units", web=False)
    )
    listed = (await client.get("/api/memory")).json()
    assert len(listed) == 1 and listed[0]["status"] == "pending"
    assert listed[0]["message_id"] == second.message.id != first.message.id
    # Don't save: a suggestion is deleted like any memory.
    assert (await client.delete(f"/api/memory/{listed[0]['id']}")).status_code == 204
    assert (await client.get("/api/memory")).json() == []
    await finish(
        app, await ask(client, "#agent:remember Remember that I prefer metric units", web=False)
    )
    pending = (await client.get("/api/memory")).json()[0]
    # The user adding the same fact in Settings is their Save.
    added = await client.post("/api/memory", json={"text": "prefers METRIC units"})
    assert added.json()["id"] == pending["id"] and added.json()["status"] == "saved"


async def test_web_searches_cannot_carry_the_users_memory(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await client.post(
        "/api/memory", json={"text": "My team runs the zorbex quillon orchard ledger audit"}
    )
    run = await finish(app, await ask(client, "#agent:memleak What's new this week?"))
    agent = run.message.agent
    assert agent and agent.steps[0].status == "failed"
    assert agent.steps[0].result == "Repeated a memory"
    assert web == []  # Nothing went out.

    # The user's own question may name it: then the words are theirs to search.
    run = await finish(
        app,
        await ask(client, "#agent:memleak Any news on the zorbex quillon orchard ledger audit?"),
    )
    agent = run.message.agent
    assert agent and agent.steps[0].status == "done" and web

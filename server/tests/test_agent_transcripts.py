"""The agent's transcript tools: synthetic recordings only, never a real transcript."""

import re
from typing import Any

import httpx
from fastapi import FastAPI

from app.agent import prompt
from app.agent.tools import TRANSCRIPT_TOOLS
from app.db.connections import now
from app.schemas import ModelInfo
from tests.test_agent import model_calls, web  # noqa: F401
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_mcp import seed

ALL = [*TRANSCRIPT_TOOLS, "calculate", "current_time"]


async def new_chat(client: httpx.AsyncClient, search: bool) -> str:
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-tools", "web_enabled": search},
        )
    ).json()
    return str(chat["id"])


async def say(
    app: FastAPI, client: httpx.AsyncClient, chat: str, text: str, parent: str | None = None
) -> Any:
    response = await client.post(
        f"/api/chats/{chat}/messages", json={"content": text, "parent_id": parent}
    )
    assert response.status_code == 202, response.text
    return await finish(app, response.json())


async def test_agent_lists_and_reads_a_recording(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app)
    run = await say(app, client, await new_chat(client, False), "#agent:rec What did we decide?")
    message = run.message
    assert message.status == "complete", message.error
    agent = message.agent
    assert agent and agent.tools == ALL and agent.transcript_calls == 2
    assert [(s.kind, s.status, s.detail, s.result) for s in agent.steps] == [
        ("transcript", "done", "", "5 recordings"),
        ("transcript", "done", "Team sync", "Team sync"),
    ]
    calls = model_calls(runtime)[-3:]
    system = calls[0]["messages"][0]["content"]
    assert system.endswith(prompt.build(ALL)) and "web_search" not in system
    assert "- list_recordings, search_transcripts and read_transcript" in system
    read = calls[2]["messages"][-1]["content"]
    # A numbered source with the times it was said, in the cleaned-up words (SPEC §F24).
    assert '<source id="1" recording="Team sync"' in read and re.search(r"\[0:\d\d\] ", read)
    assert "Citation label: [1]" in read and "Avery owns the lantern cleanup." in read
    assert read.endswith("Budget used: 2 of 8 recording look-ups. Steps left: 6.")
    activity = (await client.get("/api/activity")).json()["items"]
    assert [(i["tool"], i["summary"], i["client"]) for i in activity[:2]] == [
        ("read_transcript", "Team sync", None),
        ("list_recordings", "", None),
    ]
    assert web == []


async def test_reading_a_transcript_closes_the_web_for_the_chat(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await seed(app)
    chat = await new_chat(client, True)
    first = await say(app, client, chat, "#agent:recweb Storage?")
    steps = first.message.agent.steps if first.message.agent else []
    assert [(s.kind, s.status, s.result) for s in steps] == [
        ("transcript", "done", "2 recordings"),
        ("search", "failed", "A transcript was read"),
    ]
    # Later answers in the same chat may carry the transcript's words: still no web.
    later = await say(app, client, chat, "Who won the 2021 NBA Finals?", first.message.id)
    steps = later.message.agent.steps if later.message.agent else []
    assert [(s.kind, s.result) for s in steps] == [
        ("search", "A transcript was read"),
        ("read", "A transcript was read"),
    ]
    assert web == []
    # The user can allow web search beside recordings, as in recording chats.
    await client.patch("/api/settings", json={"transcription.block_web": False})
    open_ = await say(app, client, await new_chat(client, True), "#agent:recweb Storage?")
    steps = open_.message.agent.steps if open_.message.agent else []
    assert [s.status for s in steps] == ["done", "done"]
    assert web == ["synthetic storage vendors"]


async def test_long_transcripts_fit_the_model_window(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await seed(app)
    run = await say(app, client, await new_chat(client, False), "#agent:recpart Lecture?")
    steps = run.message.agent.steps if run.message.agent else []
    assert [s.result.split(" of ")[0] for s in steps] == [
        "Long lecture · part 1",
        "Long lecture · part 2",
    ]
    parts = int(steps[0].result.rsplit(" ", 1)[1])
    assert parts > 3  # 160K characters, cut to a quarter of the model's window.
    longest = max(len(m["content"]) for m in model_calls(runtime)[-1]["messages"])
    window = run.message.stats.context_length if run.message.stats else None
    assert longest < 0.5 * (window or 8192) / 0.3


async def test_when_transcript_tools_are_offered(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    agent = app.state.runs.agent
    values = (await client.get("/api/settings")).json()
    local = ModelInfo(
        connection_id=app.state.test_connection, model_id="fake-tools", display_name="t"
    )
    assert not await agent.transcripts_ready(local, values)  # Nothing transcribed yet.
    plain = await say(app, client, await new_chat(client, False), "#agent:rec Hi")
    assert plain.message.agent is None
    await seed(app)
    assert await agent.transcripts_ready(local, values)
    assert not await agent.transcripts_ready(local, {**values, "agent.transcripts": False})
    await app.state.store.execute(
        "INSERT INTO connections(id,kind,name,base_url,created_at,updated_at)"
        " VALUES ('remote','ollama','Remote','http://192.168.1.50:11434',?,?)",
        (now(), now()),
    )
    remote = local.model_copy(update={"connection_id": "remote"})
    # Unlike the Library setting, there is no way to send transcripts to a remote model.
    assert not await agent.transcripts_ready(remote, {**values, "library.requires_local": False})

"""The agent's Library tool: synthetic files only, never the user's Library."""

from typing import Any

import httpx
from fastapi import FastAPI

from app.agent import prompt
from app.agent.tools import WEB_TOOLS
from app.db.connections import now
from app.schemas import ModelInfo
from tests.test_agent import ask, model_calls, web  # noqa: F401
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_library import select, terminal, upload

LEDGER = b"Invented lanterns are blue and the orchard ledger lists seven quiet harvest moons."


async def library(app: FastAPI, client: httpx.AsyncClient, data: bytes = LEDGER) -> str:
    await select(app, client)
    document = await upload(client, data=data)
    await terminal(app.state.library, document)
    return document


def tool_names(call: dict[str, Any]) -> list[str]:
    return [t["function"]["name"] for t in call["tools"]]


async def test_agent_reads_the_library_without_the_web(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await library(app, client)
    response = await ask(client, "#agent:library What color are invented lanterns?", web=False)
    run = await finish(app, response)
    message = run.message
    assert message.status == "complete", message.error
    assert message.content == "Your files say invented lanterns are blue [1]."
    agent = message.agent
    assert agent and agent.tools == ["library_search", "calculate", "current_time"]
    assert [(s.kind, s.status, s.result) for s in agent.steps] == [("library", "done", "1 file")]
    assert agent.steps[0].detail == "invented lanterns" and agent.steps[0].sources == [1]
    assert agent.library_searches == 1 and web == []  # Nothing went to the web.
    calls = model_calls(runtime)[-2:]
    assert tool_names(calls[0]) == ["library_search", "calculate", "current_time"]
    system = calls[0]["messages"][0]["content"]
    assert system.endswith(prompt.build(tool_names(calls[0]))) and "web_search" not in system
    result = calls[1]["messages"][-1]["content"]
    assert '<source id="1" file="Invented ledger.md" site="Your files">' in result
    assert "Invented lanterns are blue" in result
    assert result.endswith("Budget used: 1 of 3 Library searches. Steps left: 7.")
    detail = (await client.get("/api/chats/" + message.chat_id)).json()
    sources = detail["sources"][message.id]
    assert [(s["n"], s["kind"], s["cited"], s["title"]) for s in sources] == [
        (1, "document", True, "Invented ledger.md")
    ]
    assert sources[0]["url"].startswith("/api/library/documents/")
    assert detail["messages"][-1]["library"] is None
    activity = (await client.get("/api/activity")).json()["items"]
    assert (activity[0]["tool"], activity[0]["summary"]) == ("library_search", "invented lanterns")
    replay = (await client.get(f"/api/runs/{run.id}/events")).text
    assert '"kind": "document"' in replay


async def test_web_and_library_share_one_numbering(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    await library(app, client)
    run = await finish(app, await ask(client, "#agent:mixed Lanterns and the finals?"))
    message = run.message
    assert message.status == "complete", message.error
    assert message.content == (
        "Your files say invented lanterns are blue [3]. The synthetic finals were decided [1]."
    )
    calls = model_calls(runtime)[-3:]
    assert tool_names(calls[0]) == [
        "web_search",
        "read_page",
        "weather",
        "library_search",
        "calculate",
        "current_time",
    ]
    assert calls[2]["messages"][-1]["content"].endswith(
        "Budget used: 1 of 4 searches, 0 of 6 page reads, 1 of 3 Library searches. Steps left: 6."
    )
    detail = (await client.get("/api/chats/" + message.chat_id)).json()
    sources = detail["sources"][message.id]
    # Web snippet 2 wasn't cited, so it's dropped; the file keeps number 3.
    assert sorted((s["n"], s["kind"], s["cited"]) for s in sources) == [
        (1, "snippet", True),
        (3, "document", True),
    ]


async def test_library_numbers_are_not_pages_and_text_stays_private(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await library(app, client)
    run = await finish(app, await ask(client, "#agent:libread Lanterns?"))
    steps = run.message.agent.steps if run.message.agent else []
    assert [(s.kind, s.status, s.result) for s in steps] == [
        ("library", "done", "1 file"),
        ("read", "failed", "A Library source"),
    ]
    leak = await finish(app, await ask(client, "#agent:libleak Orchard?"))
    steps = leak.message.agent.steps if leak.message.agent else []
    assert [(s.kind, s.result) for s in steps] == [
        ("library", "1 file"),
        ("search", "Repeated private text"),
    ]
    assert web == []  # The query repeating the file's words never left the Mac.


async def test_library_budget_and_one_number_per_file(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, _ = chat_app
    await library(app, client)
    run = await finish(app, await ask(client, "#agent:libtwice Lanterns?", web=False))
    message = run.message
    agent = message.agent
    assert agent and agent.library_searches == 3
    assert [(s.status, s.result) for s in agent.steps] == [
        ("done", "1 file"),
        ("done", "1 file"),
        ("done", "1 file"),
        ("failed", "Budget used up"),
    ]
    assert message.content == "Your files say invented lanterns are blue [1]."
    detail = (await client.get("/api/chats/" + message.chat_id)).json()
    assert [s["n"] for s in detail["sources"][message.id]] == [1]


async def test_when_the_library_tool_is_offered(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    agent = app.state.runs.agent
    values = (await client.get("/api/settings")).json()
    local = ModelInfo(
        connection_id=app.state.test_connection, model_id="fake-tools", display_name="t"
    )
    assert not await agent.library_ready(local, {**values, "library.embedding": None})
    # No ready files yet: a chat without Search keeps the plain path.
    plain = await finish(app, await ask(client, "#agent:library Lanterns?", web=False))
    assert plain.message.agent is None
    await library(app, client)
    values = (await client.get("/api/settings")).json()
    assert await agent.library_ready(local, values)
    assert not await agent.library_ready(local, {**values, "agent.library": False})
    await app.state.store.execute(
        "INSERT INTO connections(id,kind,name,base_url,created_at,updated_at)"
        " VALUES ('remote','ollama','Remote','http://192.168.1.50:11434',?,?)",
        (now(), now()),
    )
    remote = local.model_copy(update={"connection_id": "remote"})
    assert not await agent.library_ready(remote, values)
    assert await agent.library_ready(remote, {**values, "library.requires_local": False})
    app.state.library.available = False
    assert not await agent.library_ready(local, values)
    app.state.library.available = True
    # The Library switch turns the tool off; a Search chat keeps its web tools.
    await client.patch("/api/settings", json={"agent.library": False})
    searched = await finish(app, await ask(client, "#agent:direct Hello"))
    # SearXNG is on by default, so a Search chat also gets live weather.
    assert searched.message.agent and searched.message.agent.tools == [
        "web_search",
        "read_page",
        "weather",
        "calculate",
        "current_time",
    ]
    await client.patch("/api/settings", json={"agent.library": True})
    # Library chats keep their own single-shot pipeline.
    conn = app.state.test_connection
    chat = (
        await client.post("/api/chats", json={"connection_id": conn, "model_id": "fake-tools"})
    ).json()
    await client.patch("/api/chats/" + chat["id"], json={"library_enabled": True})
    sent = await client.post(
        f"/api/chats/{chat['id']}/messages", json={"content": "#lib What color are lanterns?"}
    )
    kept = await finish(app, sent.json())
    assert kept.message.agent is None and kept.message.library
    assert kept.message.library.status == "used"


def test_prompt_lists_only_the_tools_offered() -> None:
    assert prompt.build(WEB_TOOLS) == prompt.PROMPT
    both = prompt.build(["web_search", "read_page", "library_search", "calculate"])
    assert "- library_search searches the user's own files" in both and "web_search" in both
    files_only = prompt.build(["library_search", "calculate", "current_time"])
    assert "web_search" not in files_only and "read_page" not in files_only
    assert files_only.startswith("You can use tools while you answer")

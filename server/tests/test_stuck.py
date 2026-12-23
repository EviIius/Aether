"""A model that's stuck in Ollama and keeps the others waiting: it's noticed, named and freed."""

import asyncio
import json
import os
import stat
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.providers import runners
from app.providers.base import ChatRequest, Finish, ProviderMessage
from app.providers.ollama import Ollama
from app.providers.runners import Loaded, in_the_way, running
from tests.test_chat import chat_app, finish, start  # noqa: F401
from tests.test_push import Sent, device, sent  # noqa: F401
from tests.test_routines import Clock, at, new_chat, routine_body, routines, settle  # noqa: F401

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
GEMMA = "gemma4:12b-mlx"


def ago(minutes: float) -> datetime:
    return datetime.now().astimezone() - timedelta(minutes=minutes)


def test_who_is_in_the_way() -> None:
    now, later = ago(0), ago(-20)
    # One that should have been gone for an hour: that's said at the first look.
    assert in_the_way([Loaded(GEMMA, ago(60))], "qwen4", now, 1) == GEMMA
    # A little late it may be at something: it gets a minute.
    assert in_the_way([Loaded(GEMMA, ago(4))], "qwen4", now, 1) is None
    assert in_the_way([Loaded(GEMMA, ago(4))], "qwen4", now, 5) == GEMMA
    # In its time, or without one: nothing's wrong with it, however often it's looked at…
    two = [Loaded("nomic-embed-text:latest", later, 3), Loaded(GEMMA, None, 9)]
    assert in_the_way(two, "qwen4", now, 20) is None
    # …until nothing has come in all the time there was. Then the bigger one is in the way,
    # or the wanted one itself, if it's there.
    assert in_the_way(two, "qwen4", now, 25, over=True) == GEMMA
    assert in_the_way([*two, Loaded("qwen4", later, 5)], "qwen4", now, 25, over=True) == "qwen4"
    assert in_the_way([], "qwen4", now, 25, over=True) is None
    # It may work on what it was just asked for as long as it takes, but it wasn't to be there
    # any more before that.
    assert in_the_way([Loaded("qwen4", ago(3))], "qwen4", ago(4), 20) is None
    assert in_the_way([Loaded("qwen4", ago(30))], "qwen4", ago(4), 1) == "qwen4"


def test_the_program_of_a_model() -> None:
    ollama = "/Applications/Ollama.app/Contents/Resources/ollama"
    found = {
        11: f"{ollama} runner --mlx-engine --model {GEMMA} --port 51001",
        12: f"{ollama} runner --mlx-engine --model qwen4:35b-a3b-64k --port 51002",
        13: f"{ollama} runner --ollama-engine --model /m/blobs/sha256-0123456789abcdef --port 5",
    }
    others = [["qwen4:35b-a3b-64k"], ["nomic-embed-text:latest", "sha256-0123456789abcdef"]]
    assert running(found, [GEMMA], others) == [11]
    assert running(found, ["nomic-embed-text:latest", "sha256-0123456789abcdef"], []) == [13]
    # A name inside another name is another model.
    assert running({11: found[11]}, ["gemma4:12b"], [[GEMMA]]) == []
    assert running({1: "ollama runner --model gemma4 --port 5"}, ["gemma4:latest"], []) == [1]
    # When none says what it runs, those that may be it.
    assert running({14: f"{ollama} runner --port 5", 12: found[12]}, [GEMMA], others) == [14]
    for command in found.values():
        assert runners.RUNNER.search(command)
    for command in (f"{ollama} serve", "/Applications/Ollama.app/Contents/MacOS/Ollama hidden"):
        assert not runners.RUNNER.search(command)
    assert not runners.RUNNER.search("grep -f runner.txt /tmp/ollama.log")


async def test_its_program_is_ended_and_no_other(tmp_path: Path) -> None:
    script = tmp_path / "ollama"
    script.write_text("#!/bin/sh\nread nothing\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    invented = [f"invented-{os.getpid()}-{kind}:1b" for kind in ("one", "two")]
    pipe = asyncio.subprocess.PIPE
    one, two = [
        await asyncio.create_subprocess_exec(script, "runner", "--model", name, stdin=pipe)
        for name in invented
    ]
    try:
        assert {one.pid, two.pid} <= set(await runners.programs())
        assert await runners.end([invented[0]], [[invented[1]]])
        assert await asyncio.wait_for(one.wait(), 5) == -9
        assert two.returncode is None
    finally:
        for child in (one, two):
            if child.returncode is None:
                child.kill()
            await child.wait()


async def ask(model: Ollama, text: str = "hello") -> list[Any]:
    request = ChatRequest("fake-chat", [ProviderMessage("user", text)])
    return [event async for event in model.stream(request)]


async def test_it_is_named_early_and_a_waiting_answer_still_comes(chat_app: App) -> None:  # noqa: F811
    app, _, runtime = chat_app
    model = await app.state.registry.adapter(app.state.test_connection)
    runtime.state.stuck = {"model": GEMMA, "until": ago(80).isoformat()}
    model.look = 0.02
    last = (await ask(model))[-1]
    assert isinstance(last, Finish) and last.detail == (
        f"runtime_stuck:{GEMMA} is stuck in Ollama, and fake-chat has to wait for it."
    )
    # Not for a request that only takes a turn: a small one waits like that as well.
    with pytest.raises(Exception, match="is stuck in Ollama"):
        await model.load("fake-chat", None)

    # One that's at something for someone is waited for, and then the answer comes.
    runtime.state.stuck = {"model": GEMMA, "until": ago(-5).isoformat()}
    asyncio.get_running_loop().call_later(0.3, setattr, runtime.state, "stuck", None)
    last = (await ask(model))[-1]
    assert isinstance(last, Finish) and last.reason == "stop"


class Stalls(httpx.AsyncByteStream):
    """An answer that begins, and then doesn't go on."""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield json.dumps({"message": {"content": "It was"}}).encode() + b"\n"
        await asyncio.sleep(30)


async def test_one_that_stops_in_the_middle_gets_less_time_after_that(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    says = "stalls"
    given: list[bool] = []

    async def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "fake-chat"}]})
        if says == "stalls":
            return httpx.Response(200, stream=Stalls())
        if says == "nothing":
            await asyncio.sleep(30)
        return httpx.Response(200, json={"message": {"content": "Hello"}, "done": True})

    def patience(characters: int, quick: bool = False) -> float:
        given.append(quick)
        return 0.1

    monkeypatch.setattr("app.providers.room.first_word", patience)
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        model = Ollama("test", "http://127.0.0.1:11434", client=client, idle_timeout=0.05)
        events = await ask(model)
        assert events[0].text == "It was" and events[-1].error().code == "idle_timeout"
        assert events[-1].error().message == "fake-chat stopped in the middle."
        # Asked again it says nothing at all, though it's in memory: it's stuck itself.
        says = "nothing"
        error = (await ask(model))[-1].error()
        assert error.code == "runtime_stuck" and error.message == "fake-chat is stuck in Ollama."
        says = "hello"
        assert (await ask(model))[-1].reason == "stop"
        await ask(model)
    assert given == [False, True, True, False]


async def test_the_chat_says_which_and_frees_it(
    chat_app: App,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app
    model = await app.state.registry.adapter(app.state.test_connection)
    model.look = 0.02
    runtime.state.stuck = {"model": GEMMA, "until": ago(80).isoformat()}
    response = await start(client, "hello", "fake-chat")
    run = await finish(app, response)
    assert run.message.error.code == "runtime_stuck" and run.message.content == ""
    assert run.message.error.message.startswith(GEMMA + " is stuck")

    ended: list[list[str]] = []

    async def end(names: list[str], others: list[list[str]]) -> bool:
        ended.append(names)
        assert others == [["fake-chat"]]
        runtime.state.stuck = None
        return True

    body = {"connection_id": app.state.test_connection, "model_id": GEMMA}
    # Ollama says yes and does nothing, and there's no program to be found.
    monkeypatch.setattr(runners, "programs", lambda: asyncio.sleep(0, {}))
    refused = await client.post("/api/models/free", json=body)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "still_stuck"
    # Asking it to go made its time start afresh, but it's known now.
    runtime.state.stuck = {"model": GEMMA, "until": ago(0).isoformat()}
    again = await client.post(f"/api/messages/{run.message.id}/regenerate", json={})
    assert (await finish(app, again.json())).message.error.code == "runtime_stuck"
    monkeypatch.setattr(runners, "end", end)
    assert (await client.post("/api/models/free", json=body)).json() == {"ok": True}
    assert ended == [[GEMMA]]
    again = await client.post(f"/api/messages/{run.message.id}/regenerate", json={})
    assert (await finish(app, again.json())).message.status == "complete"
    # Gone already: there's nothing to do, and nothing is ended.
    assert (await client.post("/api/models/free", json=body)).status_code == 200
    assert len(ended) == 1


async def test_one_that_writes_is_left_alone_and_only_this_mac_can(
    chat_app: App,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = chat_app
    body = {"connection_id": app.state.test_connection, "model_id": "fake-chat"}
    response = await start(client, "#long:200 #slow:20", "fake-chat")
    run = app.state.runs.runs[response["run_id"]]
    run.message.content = "Half a sentence"
    refused = await client.post("/api/models/free", json=body)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "model_busy"
    await app.state.runs.cancel(run.id)
    monkeypatch.setattr("app.providers.room.here", lambda url: False)
    refused = await client.post("/api/models/free", json=body)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "not_here"


async def test_a_scheduled_run_tells_the_phone_at_once(
    chat_app: App,  # noqa: F811
    routines: tuple[FastAPI, httpx.AsyncClient, Clock],  # noqa: F811
    sent: Sent,  # noqa: F811
) -> None:
    app, client, clock = routines
    runtime = chat_app[2]
    await device(client)
    chat = await new_chat(client)
    routine = (await client.put(f"/api/chats/{chat}/routine", json=routine_body("hello"))).json()
    model = await app.state.registry.adapter(app.state.test_connection)
    model.look = 0.02
    runtime.state.stuck = {"model": GEMMA, "until": ago(80).isoformat()}
    clock.now = at(routine["next_run_at"]) + timedelta(seconds=1)
    await app.state.routines.tick()
    await settle(app)
    said = json.loads(sent.calls[-1]["data"])["body"]
    assert said.startswith(GEMMA + " is stuck in Ollama") and said.endswith("Open this to free it.")
    state = (await client.get("/api/routines")).json()[0]
    assert state["retrying"] and state["runs"][0]["detail"].startswith(GEMMA)

    # Freed and made again by hand, it isn't made a second time ten minutes later.
    runtime.state.stuck = None
    failed = state["runs"][0]["message_id"]
    again = await client.post(f"/api/messages/{failed}/regenerate", json={})
    await finish(app, again.json())
    clock.now += timedelta(minutes=10, seconds=1)
    await app.state.routines.tick()
    await settle(app)
    state = (await client.get("/api/routines")).json()[0]
    assert len(state["runs"]) == 1 and not state["retrying"]
    assert at(state["next_run_at"]) == at(routine["next_run_at"]) + timedelta(days=1)

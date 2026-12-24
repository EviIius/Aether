"""Looking things up while someone waits to hear the answer (SPEC §F26). Pages and results are
invented."""

import asyncio
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.agent import loop, tools
from app.search import cache
from app.search.extract import Page
from tests.test_agent import PAGE_TEXT, model_calls, web  # noqa: F401
from tests.test_agent_transcripts import new_chat
from tests.test_chat import chat_app, finish  # noqa: F401

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
FIRST, SECOND = "https://example.org/2021", "https://example.net/2020"


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch, web: list[str]) -> dict[str, Any]:  # noqa: F811
    """What's fetched and when, with how many seconds a page takes."""
    seen: dict[str, Any] = {"asked": [], "slow": {}, "let go": []}

    async def read(store: Any, url: str, *more: Any) -> Page:
        seen["asked"].append(url)
        try:
            await asyncio.sleep(seen["slow"].get(url, 0.01))
        except asyncio.CancelledError:
            seen["let go"].append(url)
            raise
        return Page(url, "NBA Finals", "Example", None, PAGE_TEXT)

    monkeypatch.setattr(cache, "read", read)
    return seen


async def answer(app: FastAPI, client: httpx.AsyncClient, chat: str, spoken: bool = True) -> Any:
    body = {"content": "Who won the 2021 NBA Finals?", "spoken": spoken}
    sent = await client.post(f"/api/chats/{chat}/messages", json=body)
    assert sent.status_code == 202, sent.text
    run = await finish(app, sent.json())
    assert run.message.status == "complete", run.message.error
    return run.message


async def test_the_page_it_picks_is_on_its_way_already(
    chat_app: App,  # noqa: F811
    pages: dict[str, Any],
) -> None:
    app, client, runtime = chat_app
    pages["slow"][SECOND] = 30
    runtime.state.steps = [
        ("web_search", {"query": "NBA Finals 2021"}),
        ("read_page", {"url": "1"}),
        ("read_page", {"url": "2"}),
        "The Bucks did [1].",
    ]
    message = await answer(app, client, await new_chat(client, True))
    assert [(s.tool, s.status, s.result) for s in message.agent.steps] == [
        ("web_search", "done", "2 results"),
        ("read_page", "done", "Example"),
        ("read_page", "failed", "Budget used up"),  # One is enough while he waits.
    ]
    # Both were fetched once, before it asked; the one nobody read was let go.
    assert sorted(pages["asked"]) == sorted([FIRST, SECOND]) and pages["let go"] == [SECOND]
    searched = model_calls(runtime)[1]["messages"][-1]["content"]
    assert 'url="1"' in searched and FIRST not in searched
    assert "1 of 2 searches, 0 of 1 page reads" in searched
    assert message.agent.steps[1].detail == FIRST

    # In writing it's as it was: addresses, more of everything, and nothing is guessed.
    pages["asked"].clear()
    runtime.state.steps = [("web_search", {"query": "NBA Finals 2021"}), "The Bucks did [1]."]
    await answer(app, client, await new_chat(client, True), spoken=False)
    assert f'url="{FIRST}"' in model_calls(runtime)[-1]["messages"][-1]["content"]
    assert pages["asked"] == []


async def test_a_page_that_takes_too_long_is_left(
    chat_app: App,  # noqa: F811
    pages: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app
    monkeypatch.setattr(loop, "PAGE_SECONDS", 0.05)
    monkeypatch.setattr(tools, "PAGE_SECONDS", 0.05)
    pages["slow"][FIRST] = 30
    runtime.state.steps = [
        ("web_search", {"query": "NBA Finals 2021"}),
        ("read_page", {"url": "1"}),
        "The Bucks, as far as I can see [1].",
    ]
    message = await answer(app, client, await new_chat(client, True))
    assert message.agent.steps[1].status == "failed"
    assert message.agent.steps[1].result.startswith("Timed out")


async def test_an_address_it_made_up_is_the_result_from_there(
    chat_app: App,  # noqa: F811
    pages: dict[str, Any],
) -> None:
    app, client, runtime = chat_app
    runtime.state.steps = [
        ("web_search", {"query": "NBA Finals 2021"}),
        ("read_page", {"url": "https://www.example.org/news/finals-2021-bucks"}),
        ("read_page", {"url": "https://elsewhere.example/finals"}),
        "The Bucks did [1].",
    ]
    message = await answer(app, client, await new_chat(client, True), spoken=False)
    assert [(s.detail, s.status) for s in message.agent.steps[1:]] == [
        (FIRST, "done"),
        ("https://elsewhere.example/finals", "failed"),
    ]
    assert pages["asked"] == [FIRST]

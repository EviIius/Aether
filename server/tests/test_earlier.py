"""Answers that go on from earlier ones keep those answers' sources (runs/earlier.py)."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.agent import prompt
from app.office import export
from app.schemas import Message, Source
from app.search import citations
from tests import invented_pages
from tests.test_agent import ask, model_calls, web  # noqa: F401
from tests.test_chat import chat_app, finish  # noqa: F401

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]


async def follow(app: FastAPI, client: httpx.AsyncClient, chat: str, text: str) -> Message:
    leaf = (await client.get(f"/api/chats/{chat}")).json()["chat"]["current_leaf_id"]
    sent = await client.post(
        f"/api/chats/{chat}/messages", json={"content": text, "parent_id": leaf}
    )
    assert sent.status_code == 202, sent.text
    message: Message = (await finish(app, sent.json())).message
    assert message.status == "complete", message.error
    return message


async def sources(client: httpx.AsyncClient, message: Message) -> list[dict[str, Any]]:
    return list(
        (await client.get(f"/api/chats/{message.chat_id}")).json()["sources"].get(message.id, [])
    )


async def test_a_follow_up_keeps_the_sources_it_repeats(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    first = (await finish(app, await ask(client, "Who won the 2021 NBA Finals?"))).message
    again = await follow(app, client, first.chat_id, "Put it in a table #agent:again")
    # The label it kept is a source of its own now; the made-up one is gone.
    assert again.content == "Once more: the Bucks won [1]. Nobody won twice."
    [kept] = await sources(client, again)
    assert (kept["n"], kept["url"], kept["cited"]) == (1, "https://example.org/2021", True)
    assert "Bucks" in kept["passages"][0]["text"]
    # The model saw the label, and what it means.
    sent = model_calls(runtime)[-1]["messages"]
    assert sent[2]["content"].endswith("in 2021 [1].")
    assert sent[0]["content"].count(prompt.EARLIER) == 1
    # And the app gets the source before the first word.
    run = next(r for r in app.state.runs.runs.values() if r.message.id == again.id)
    started = next(event for event in run.events if event.type == "run.started")
    assert [source["n"] for source in started.data["sources"]] == [1]
    # A chat without sources says nothing about them.
    plain = (await finish(app, await ask(client, "Hello #agent:direct"))).message
    await follow(app, client, plain.chat_id, "And again #agent:direct")
    assert prompt.EARLIER not in model_calls(runtime)[-1]["messages"][0]["content"]


async def test_research_numbers_its_own(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    research = app.state.research
    research.find, research.open = invented_pages.find, invented_pages.open_page
    research.wait = 0
    first = (await finish(app, await ask(client, "Who won the 2021 NBA Finals?"))).message
    leaf = (await client.get(f"/api/chats/{first.chat_id}")).json()["chat"]["current_leaf_id"]
    sent = await client.post(
        f"/api/chats/{first.chat_id}/messages",
        json={"content": invented_pages.REQUEST, "parent_id": leaf, "tool": "research"},
    )
    run = await finish(app, sent.json())
    assert run.message.status == "complete", run.message.error
    started = next(event for event in run.events if event.type == "run.started")
    assert started.data["sources"] is None and not run.earlier
    assert "https://example.org/2021" not in str(await sources(client, run.message))
    planning = next(
        b["messages"]
        for b in model_calls(runtime)
        if "You plan web research" in str(b["messages"][0]["content"])
    )
    assert not any("[1]" in m["content"] for m in planning if m["role"] == "assistant")


async def test_labels_of_several_answers_are_counted_on(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    first = (await finish(app, await ask(client, "Who won the 2021 NBA Finals?"))).message
    second = await follow(app, client, first.chat_id, "And who won in 2020?")
    store = app.state.store
    # As if the second answer had rested on another page, under the same number.
    await store.execute(
        "UPDATE message_sources SET url='https://example.com/other' WHERE message_id=?",
        (second.id,),
    )
    both = await follow(app, client, first.chat_id, "Both in one line #agent:again")
    assert both.content.startswith("Once more: the Bucks won [1][2].")
    assert [(s["n"], s["url"]) for s in await sources(client, both)] == [
        (1, "https://example.org/2021"),
        (2, "https://example.com/other"),
    ]
    # What its tools find is numbered after them, and a page they had before keeps its number.
    more = await follow(app, client, first.chat_id, "Look again #agent:againsearch")
    assert more.content.startswith("Once more: the Bucks won [1][2]. The Lakers won before [3].")
    assert [(s["n"], s["url"], s["cited"]) for s in await sources(client, more)] == [
        (1, "https://example.org/2021", True),
        (2, "https://example.com/other", True),
        (3, "https://example.net/2020", True),
    ]
    assert more.web and more.web.source_count == 3
    results = model_calls(runtime)[-1]["messages"][-1]["content"]
    assert '<source id="1"' in results and '<source id="3"' in results


async def test_a_single_search_numbers_from_one(
    chat_app: App,  # noqa: F811
    web: list[str],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    first = await finish(app, await ask(client, "Who won the 2021 NBA Finals?", model="fake-chat"))
    chat, answer = first.message.chat_id, first.message.id
    await app.state.store.execute(
        "UPDATE messages SET content='The Bucks won [1]. rows[1] too.' WHERE id=?", (answer,)
    )
    await app.state.store.execute(
        "UPDATE message_sources SET cited=1 WHERE message_id=? AND n=1", (answer,)
    )
    await follow(app, client, chat, "And in 2020?")
    sent = next(b for b in reversed(model_calls(runtime)) if "And in 2020?" in str(b["messages"]))
    said = next(m["content"] for m in sent["messages"] if m["role"] == "assistant")
    assert said.startswith("The Bucks won.")
    assert prompt.EARLIER not in sent["messages"][0]["content"]


async def test_code_in_the_history_keeps_its_brackets(chat_app: App) -> None:  # noqa: F811
    app, client, runtime = chat_app
    first = (await finish(app, await ask(client, "Hello #agent:direct", web=False))).message
    code = "Use `row[0]`, or a[1] here [1].\n```py\nx = rows[2]\n```"
    await app.state.store.execute("UPDATE messages SET content=? WHERE id=?", (code, first.id))
    await follow(app, client, first.chat_id, "Fix it #agent:direct")
    said = model_calls(runtime)[-1]["messages"][2]["content"]
    assert said == "Use `row[0]`, or a[1] here.\n```py\nx = rows[2]\n```"


@pytest.mark.parametrize(
    "text,kept",
    [
        ("It rose [1]. Then it fell [2][3], twice.", "It rose. Then it fell, twice."),
        ("| 48 GB | ~33 GB [1] |", "| 48 GB | ~33 GB |"),
        ("The element a[1] and `b[2]`.", "The element a[1] and `b[2]`."),
        ("[1] Smith, On Bikes.", "[1] Smith, On Bikes."),
        ("See [1](https://a.b).", "See [1](https://a.b)."),
    ],
)
def test_labels_that_point_at_nothing(text: str, kept: str) -> None:
    assert citations.loose(text) == kept


def test_a_file_counts_its_sources_from_one() -> None:
    def source(n: int) -> Source:
        return Source(
            n=n,
            url=f"https://example.org/{n}",
            title=f"Page {n}",
            site_name="Example",
            domain="example.org",
            fetched_at="now",
            passages=[],
            cited=n != 9,
        )

    text = "B is first [7]. A is second [2]. `x[2]` B again [7]."
    words = export.with_sources(text, [source(2), source(7), source(9)], "docx")
    assert words == (
        "B is first [1]. A is second [2]. `x[2]` B again [1].\n\n## Sources\n\n"
        "1. [Page 7](https://example.org/7) · Example\n"
        "2. [Page 2](https://example.org/2) · Example\n"
    )
    # An answer that cites none lists what it read.
    assert export.with_sources("Nothing cited.", [source(9)], "docx").count("Page 9") == 1

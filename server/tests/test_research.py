"""Deep research: the plan, what's read for it, the report and its check against the sources."""

import asyncio
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI

from app.agent import prompt
from app.errors import AppError
from app.office import intent
from app.research import proof
from app.research.plan import parse
from app.research.service import clipped
from app.schemas import Passage, SearchResult, Source
from app.search.extract import Page
from tests import invented_pages
from tests.test_agent import model_calls
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_notes import recording

World = tuple[FastAPI, httpx.AsyncClient, FastAPI]


@pytest.fixture
def world(chat_app: World) -> World:  # noqa: F811
    research = chat_app[0].state.research
    research.find, research.open = invented_pages.find, invented_pages.open_page
    research.wait = 0  # No countdown, except in the tests about it.
    return chat_app


async def new_chat(client: httpx.AsyncClient, model: str = "fake-reasoning") -> str:
    conn = (await client.get("/api/connections")).json()[0]["id"]
    made = await client.post("/api/chats", json={"connection_id": conn, "model_id": model})
    return str(made.json()["id"])


async def ask(
    client: httpx.AsyncClient,
    content: str = invented_pages.REQUEST,
    chat: str | None = None,
    **more: Any,
) -> dict[str, Any]:
    chat = chat or await new_chat(client)
    response = await client.post(
        f"/api/chats/{chat}/messages",
        json={"content": content, "parent_id": None, "tool": "research"} | more,
    )
    assert response.status_code == 202, response.text
    return dict(response.json())


async def answer(client: httpx.AsyncClient, started: dict[str, Any]) -> dict[str, Any]:
    chat = started["assistant_message"]["chat_id"]
    found = (await client.get(f"/api/chats/{chat}")).json()
    return next(m for m in found["messages"] if m["id"] == started["assistant_message"]["id"])


async def until(app: FastAPI, started: dict[str, Any], state: str) -> Any:
    """Wait for the research to get to a stage; its run."""
    run = app.state.runs.runs[started["run_id"]]
    async with asyncio.timeout(10):
        async for _, event in run.tail():
            if event.type == "research.updated" and event.data["research"]["state"] == state:
                return run
    raise AssertionError(f"never got to {state}")


def states(run: Any) -> list[str]:
    seen = [e.data["research"]["state"] for e in run.events if e.type == "research.updated"]
    return [s for i, s in enumerate(seen) if i == 0 or seen[i - 1] != s]


# The model's lines ------------------------------------------------------------------------


def test_a_plan_is_read_however_its_lines_are_dressed() -> None:
    title, plan = parse(
        "Here is the plan:\n\n**TITLE:** Kilns for a school\n"
        "1. **Q:** Which kilns fit a small room?\n   - S: small kiln school\n   - S: kiln size\n"
        "Question 2: What do they cost to run?\nSearch: kiln electricity cost\n"
        "S: Kiln electricity cost\n- Q3. Who repairs them?\n",
        5,
    )
    assert title == "Kilns for a school"
    assert [q.text for q in plan] == [
        "Which kilns fit a small room?",
        "What do they cost to run?",
        "Who repairs them?",
    ]
    assert [q.queries for q in plan] == [
        ["small kiln school", "kiln size"],
        ["kiln electricity cost"],
        ["Who repairs them?"],  # Its own words when it came without any.
    ]
    assert len(parse("Q: One?\nQ: Two?\nQ: Three?", 2)[1]) == 2
    assert parse("I would look at kilns.", 5) == ("", [])


def source(n: int, text: str) -> Source:
    return Source(
        n=n,
        url=f"https://{n}.example",
        title=f"Page {n}",
        site_name="",
        domain=f"{n}.example",
        fetched_at="",
        kind="page",
        passages=[Passage(source_url=f"https://{n}.example", ord=0, text=text)],
    )


SOURCES = {
    1: source(1, "The Alder kiln costs $1,250.50 and holds 60 litres, says Dr. A. Reed."),
    2: source(2, "Glaze sales rose 4% in 2025."),
}
REPORT = (
    "# Kilns\n\n"
    "The Alder costs $1,250.50, says Dr. Reed. [1] It holds 75 litres [1]. It's a fine kiln.\n\n"
    "- Sales rose 4% in 2025 [2].\n- It won a medal in 1998 [2].\n\n"
    "## Prices\n\n| Kiln | Price |\n| --- | --- |\n| Alder | $1,300 [1] |\n\n"
    "## Prizes\n\nIt has nine prizes [2].\n\n"
    "## Code\n\n```\nleft = right [1]\n```\n"
)


def test_every_sentence_that_cites_something_is_a_claim() -> None:
    found = proof.claims(REPORT, SOURCES)
    assert [(c.text.strip(), c.cites, c.odd, c.row) for c in found] == [
        ("The Alder costs $1,250.50, says Dr. Reed. [1]", [1], [], False),
        ("It holds 75 litres [1].", [1], ["75"], False),
        ("Sales rose 4% in 2025 [2].", [2], [], False),
        ("It won a medal in 1998 [2].", [2], ["1998"], False),
        ("| Alder | $1,300 [1] |", [1], ["1300"], True),
        ("It has nine prizes [2].", [2], [], False),
    ]
    assert all(REPORT[c.start : c.end] == c.text for c in found)
    assert (
        proof.listed(found).splitlines()[1] == "2. It holds 75 litres [1]. (not in its sources: 75)"
    )


def test_corrections_go_in_and_nothing_else_changes() -> None:
    found = proof.claims(REPORT, SOURCES)
    text, changed = proof.corrected(
        REPORT,
        found,
        "1 OK\n2 FIX: It holds 60 litres [1].\n3. OK\n4 CUT\n"
        "5 FIX: | Alder | $1,250.50 [1] |\n6 CUT\n9 CUT\nnonsense",
        set(SOURCES),
    )
    assert changed == 4
    assert text == (
        "# Kilns\n\n"
        "The Alder costs $1,250.50, says Dr. Reed. [1] It holds 60 litres [1]. It's a fine kiln."
        "\n\n- Sales rose 4% in 2025 [2].\n\n"
        "## Prices\n\n| Kiln | Price |\n| --- | --- |\n| Alder | $1,250.50 [1] |\n\n"
        "## Code\n\n```\nleft = right [1]\n```"
    )


@pytest.mark.parametrize(
    "line",
    [
        "2 FIX: It holds 60 litres.",  # No source.
        "2 FIX: It holds 60 litres [7].",  # A source that doesn't exist.
        "2 FIX: " + "It holds 60 litres, " * 20 + "[1].",  # A new paragraph, not a correction.
        "5 FIX: The Alder costs $1,250.50 [1].",  # A table's row has to stay one.
        "2 FIX: It holds $2,730–$2,730 [1].",  # A range from a number to itself.
        "5 CUT",
        "2 MAYBE",
    ],
)
def test_a_correction_that_isnt_one_is_left_out(line: str) -> None:
    found = proof.claims(REPORT, SOURCES)
    assert proof.corrected(REPORT, found, line, set(SOURCES)) == (REPORT.strip(), 0)


def test_a_corrected_sentence_still_ends() -> None:
    found = proof.claims(REPORT, SOURCES)
    fix = "2 FIX: It holds 60 litres [1]"
    text, changed = proof.corrected(REPORT, found, fix, set(SOURCES))
    assert changed == 1 and "It holds 60 litres [1]. " in text


def test_a_finding_ends_with_a_whole_word() -> None:
    assert clipped("Half of them.", 40) == "Half of them."
    assert (
        clipped("Prices fell, and the page says why they did.", 30) == "Prices fell, and the page…"
    )


# A whole run ------------------------------------------------------------------------------


async def test_a_question_becomes_a_checked_report(world: World) -> None:
    app, client, runtime = world
    started = await ask(client)
    assert started["user_message"]["tool"] == "research"
    assert started["assistant_message"]["research"]["state"] == "planning"
    run = await finish(app, started)
    message = await answer(client, started)
    assert message["status"] == "complete", message["error"]
    assert states(run) == ["looking", "checking", "looking", "writing", "proving"]
    assert message["research"]["state"] == "done" and message["research"]["finished_at"]

    info = message["research"]
    assert info["title"] == "Cargo bikes for a garden co-op"
    assert [q["added"] for q in info["questions"]] == [False, False, False, True]
    assert {q["state"] for q in info["questions"]} == {"done"}
    assert info["questions"][1]["finding"].startswith("With a full load of 150 kg,")
    assert (info["searches"], info["pages"]) == (5, 5)
    # Every page opened once, however many questions it helped with; one never opened.
    steps = message["agent"]["steps"]
    pages = [s["detail"] for s in steps if s["kind"] == "read"]
    assert sorted(pages) == sorted(invented_pages.PAGES)
    assert [s["detail"] for s in steps if s["status"] == "failed"] == [
        "https://closed.example/cargo-bike-guide"
    ]
    # The report said 75 km, and that the bell is gold: one was put right, the other cut.
    text = message["content"]
    assert text.startswith("# Cargo bikes for a garden co-op\n\nBuy the Larch 250.")
    assert "went 61 km" in text and "75 km" not in text and "gold" not in text
    assert (info["checked"], info["corrected"]) == (7, 2)
    cited = [s["url"] for s in (await sources(client, started)) if s["cited"]]
    assert "https://trail.example/cargo-bikes-compared" in cited and len(cited) == 4

    # Nothing but the search words left the Mac, and the model saw each page as data.
    planning, *_, writing, checking = model_calls(runtime)
    assert "You plan web research for the user." in planning["messages"][0]["content"]
    assert writing["messages"][-1]["content"].count("<source ") == 5
    # The check goes on where the report ended, so the pages needn't be read again.
    assert checking["messages"][: len(writing["messages"])] == writing["messages"]
    # Only planning thinks: the notes, the report and its check are quick.
    assert "think" not in planning and writing["think"] is False and checking["think"] is False


async def test_a_thorough_report_is_thought_over(world: World) -> None:
    app, client, runtime = world
    await finish(app, await ask(client, depth="thorough"))
    *_, writing, checking = model_calls(runtime)
    assert "think" not in writing and "think" not in checking


async def sources(client: httpx.AsyncClient, started: dict[str, Any]) -> list[dict[str, Any]]:
    chat = started["assistant_message"]["chat_id"]
    found = (await client.get(f"/api/chats/{chat}")).json()["sources"]
    return list(found[started["assistant_message"]["id"]])


async def test_the_plan_waits_and_can_be_changed(world: World) -> None:
    app, client, _ = world
    app.state.research.wait = 30
    started = await ask(client)
    run = await until(app, started, "planned")
    path = f"/api/runs/{started['run_id']}/plan"
    info = run.message.research
    assert info.starts_at and len(info.questions) == 3
    # The model is free while the plan waits: another chat gets its answer.
    other = await client.post(
        f"/api/chats/{await new_chat(client)}/messages", json={"content": "Hi", "parent_id": None}
    )
    async with asyncio.timeout(5):
        await finish(app, other.json())
    assert (await client.post(path, json={"hold": True})).status_code == 202
    await asyncio.sleep(0.05)
    assert run.message.research.starts_at is None  # No countdown while it's changed.
    bad: list[dict[str, Any]] = [{"questions": []}, {"questions": ["  "]}, {"depth": "endless"}]
    for wrong in bad:
        assert (await client.post(path, json=wrong)).status_code == 422
    changed = ["What do owners say goes wrong with them?", "Can a group get a grant for one?"]
    done = await client.post(path, json={"questions": changed, "depth": "quick", "start": True})
    assert done.status_code == 202
    await finish(app, started)
    message = await answer(client, started)
    assert message["status"] == "complete", message["error"]
    assert [q["text"] for q in message["research"]["questions"]] == changed
    assert message["research"]["depth"] == "quick"  # Which looks for nothing else afterwards.
    late = await client.post(path, json={"start": True})
    assert (late.status_code, late.json()["error"]["code"]) == (409, "research_started")
    assert (await client.post("/api/runs/none/plan", json={})).status_code == 404


async def test_a_plan_nobody_touches_starts_by_itself(world: World) -> None:
    app, client, _ = world
    app.state.research.wait = 0.05
    started = await ask(client, depth="quick")
    run = await finish(app, started)
    assert states(run)[:3] == ["planned", "looking", "writing"]


async def test_write_it_now_uses_whats_there(world: World) -> None:
    app, client, _ = world
    research, slow = app.state.research, asyncio.Event()

    async def find(host: Any, query: str) -> Any:
        if "problems" in query:  # The last question's search never comes back.
            slow.set()
            await asyncio.sleep(60)
        return await invented_pages.find(host, query)

    research.find = find
    started = await ask(client)
    run = app.state.runs.runs[started["run_id"]]
    async with asyncio.timeout(10):
        await slow.wait()
        while not all(q.state == "done" for q in run.message.research.questions[:2]):
            await asyncio.sleep(0.01)
        assert (await client.post(f"/api/runs/{run.id}/answer-now")).status_code == 202
        await finish(app, started)
    message = await answer(client, started)
    assert message["status"] == "complete" and message["agent"]["answered_early"]
    assert [q["state"] for q in message["research"]["questions"]] == ["done", "done", "skipped"]
    assert {s["status"] for s in message["agent"]["steps"]} == {"done", "failed", "skipped"}
    assert "went 75 km" in message["content"]  # In a hurry there's no check.


async def test_stopping_leaves_the_model_free(world: World) -> None:
    app, client, _ = world
    app.state.research.wait = 30
    chat = await new_chat(client)
    started = await ask(client, chat=chat)
    await until(app, started, "planned")
    assert (await client.post(f"/api/runs/{started['run_id']}/cancel")).status_code == 202
    await finish(app, started)
    message = await answer(client, started)
    assert (message["status"], message["research"]["state"]) == ("stopped", "planned")
    async with asyncio.timeout(5):
        again = await client.post(
            f"/api/messages/{message['id']}/regenerate", json={"force_web": False}
        )
        assert again.status_code == 202, again.text
        run = await until(app, again.json(), "planned")
    # Trying again plans afresh.
    assert again.json()["assistant_message"]["research"]["state"] == "planning"
    assert run.message.research.questions
    await client.post(f"/api/runs/{run.id}/cancel")
    await finish(app, again.json())


async def test_no_pages_is_said_plainly(world: World) -> None:
    app, client, _ = world

    async def nothing(host: Any, query: str) -> Any:
        return [], ["SearXNG isn't running"]

    app.state.research.find = nothing
    started = await ask(client)
    await finish(app, started)
    message = await answer(client, started)
    assert message["status"] == "error"
    assert message["error"]["message"] == (
        "Couldn't find or open any pages for this. SearXNG isn't running."
    )


async def test_pages_the_user_linked_are_read_first(world: World) -> None:
    app, client, _ = world
    link = "https://wire.example/cargo-bike-grants"
    started = await ask(client, f"Which cargo bike should we buy? See {link}", depth="quick")
    await finish(app, started)
    message = await answer(client, started)
    page = next(s for s in await sources(client, started) if s["url"] == link)
    first = message["research"]["questions"][0]
    assert page["n"] in first["sources"] and first["pages"] == 4  # On top of its own three.


async def test_a_report_comes_even_when_the_notes_dont(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.research.service import Job

    app, client, runtime = world
    real = Job.ask

    async def ask_or_fail(self: Job, system: str, *rest: Any, **more: Any) -> str:
        if system.startswith("You take notes"):
            raise AppError("provider_timeout", "The model took too long.", 504)
        return await real(self, system, *rest, **more)

    monkeypatch.setattr(Job, "ask", ask_or_fail)
    started = await ask(client, depth="quick")
    await finish(app, started)
    message = await answer(client, started)
    assert message["status"] == "complete", message["error"]
    # The writer got every page that was read, as it is.
    writing = next(
        c for c in model_calls(runtime) if "You write a research" in c["messages"][0]["content"]
    )
    assert writing["messages"][-1]["content"].count("<source ") == message["research"]["pages"]


async def test_one_site_doesnt_fill_the_list(world: World) -> None:
    app, client, _ = world
    opened: list[str] = []

    async def find(host: Any, query: str) -> Any:
        sites = ["big.example"] * 5 + ["small.example", "other.example"]
        return [
            SearchResult(url=f"https://{site}/bikes-{n}", title=f"Cargo bikes, part {n}")
            for n, site in enumerate(sites)
        ], []

    async def open_page(host: Any, url: str) -> Page:
        opened.append(url)
        return Page(url, "Cargo bikes", "", None, "Cargo bikes carry loads.")

    app.state.research.find, app.state.research.open = find, open_page
    await finish(app, await ask(client, depth="standard"))
    first = [urlsplit(url).hostname for url in opened[:4]]
    assert sorted(str(site) for site in first) == [
        "big.example",
        "big.example",
        "other.example",
        "small.example",
    ]


# What stays on the Mac --------------------------------------------------------------------


async def test_search_words_never_repeat_a_file(world: World) -> None:
    app, client, runtime = world
    secret = "the harbour garden pays Avery Reed forty dollars every week for watering beds"
    chat = await new_chat(client)
    file = await client.post("/api/attachments", files={"file": ("pay.txt", secret, "text/plain")})
    runtime.state.plan = (
        f"TITLE: Pay\nQ: What does watering pay?\nS: {secret}\nS: cargo bike payload comparison\n"
    )
    started = await ask(
        client, "Is this fair?", chat=chat, attachment_ids=[file.json()["id"]], depth="quick"
    )
    await finish(app, started)
    message = await answer(client, started)
    searched = [s["detail"] for s in message["agent"]["steps"] if s["kind"] == "search"]
    assert searched == ["cargo bike payload comparison"]


async def test_a_chat_with_a_recording_cant_research(world: World) -> None:
    app, client, _ = world
    chat = await new_chat(client)
    await recording(app, "a" * 32)
    response = await client.post(
        f"/api/chats/{chat}/messages",
        json={
            "content": "Look into this",
            "parent_id": None,
            "tool": "research",
            "transcript_of": "a" * 32,
        },
    )
    assert (response.status_code, response.json()["error"]["code"]) == (422, "research_private")
    # Nothing was sent: the words are still in the message box.
    assert (await client.get(f"/api/chats/{chat}")).json()["messages"] == []


# Tools picked by name for one message -----------------------------------------------------


async def test_a_named_place_is_where_that_answer_looks(world: World) -> None:
    app, client, runtime = world
    chat = await new_chat(client, "fake-tools")

    async def send(tool: str, words: str = "Hello") -> httpx.Response:
        return await client.post(
            f"/api/chats/{chat}/messages",
            json={"content": words, "parent_id": None, "tool": tool},
        )

    # Without a transcript there's nothing to look in.
    refused = await send("recordings")
    assert (refused.status_code, refused.json()["error"]["code"]) == (422, "recordings_unavailable")
    await recording(app, "b" * 32)
    await finish(app, (await send("recordings")).json())
    system = model_calls(runtime)[-1]["messages"][0]["content"]
    assert system.endswith(prompt.RECORDINGS_FIRST) and "web_search" not in system
    await finish(app, (await send("search")).json())
    system = model_calls(runtime)[-1]["messages"][0]["content"]
    assert system.endswith(prompt.SEARCH_FIRST) and "web_search" in system
    # The chat's own switches stay as they were.
    saved = (await client.get(f"/api/chats/{chat}")).json()
    assert not saved["chat"]["web_enabled"]
    assert [m["tool"] for m in saved["messages"] if m["role"] == "user"] == ["recordings", "search"]


async def test_a_named_file_comes_whatever_the_words_say(world: World) -> None:
    app, client, runtime = world
    chat = await new_chat(client)
    sent = await client.post(
        f"/api/chats/{chat}/messages",
        json={"content": "Three rules for the kiln room", "parent_id": None, "tool": "word"},
    )
    await finish(app, sent.json())
    message = await answer(client, sent.json())
    assert message["files"] == ["docx"]
    again = await client.post(f"/api/messages/{message['id']}/regenerate", json={})
    await finish(app, again.json())
    assert (await answer(client, again.json()))["files"] == ["docx"]
    assert intent.prompt(["docx"]).strip() in model_calls(runtime)[-1]["messages"][0]["content"]

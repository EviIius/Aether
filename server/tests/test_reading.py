"""Notes on people talking: a close reading that thinks, then the notes from what it found."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.office import intent, reading
from app.providers.base import ProviderMessage
from app.runs.context import Context
from app.runs.generate import source_of
from app.schemas import ModelInfo, ReasoningCaps

from .test_chat import chat_app, finish  # noqa: F401

CALL = (
    "Take notes on this:\n"
    "Avery: Can everyone see the booking page?\nCasey: Yes. Who holds the key?\n"
    "Avery: The desk does. Blake, is that right?\nBlake: It is.\n"
    "Casey: Can I get the link?\nAvery: I'll send it to you today.\nCasey: Thanks.\n"
)


def model(*options: str, default: str | None = None) -> ModelInfo:
    return ModelInfo(
        connection_id="c",
        model_id="m",
        display_name="M",
        reasoning=ReasoningCaps(options=list(options), default=default) if options else None,
    )


def calls(runtime: FastAPI) -> list[dict[str, Any]]:
    return [body for body in runtime.state.captures if body.get("messages")]


async def thinking(client: httpx.AsyncClient, content: str, level: str) -> dict[str, Any]:
    """Sends a message to the model that can think, at this level."""
    conn = (await client.get("/api/connections")).json()[0]["id"]
    made = {"connection_id": conn, "model_id": "fake-reasoning"}
    chat = (await client.post("/api/chats", json=made)).json()
    params = {"params": {"reasoning": level}}
    assert (await client.patch(f"/api/chats/{chat['id']}", json=params)).status_code == 200
    response = await client.post(f"/api/chats/{chat['id']}/messages", json={"content": content})
    assert response.status_code == 202, response.text
    return {"chat": chat, **response.json()}


async def test_notes_come_from_a_close_reading(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    typed = CALL + "#say # Booking sync\n"
    run = await finish(app, await thinking(client, typed, "on"))
    # Two calls: who owns which action is settled in the first, so it isn't asked again.
    read, written = calls(runtime)
    # First it reads, thinking, with what was typed: the user may say who someone is.
    system, asked = read["messages"]
    assert reading.prompt(len(typed.split())) in system["content"] and read["think"] is True
    assert "The user wants notes" not in system["content"]
    assert asked["content"] == typed + reading.ASK
    # Then it writes from that, and doesn't think it over again.
    system, asked = written["messages"][0], written["messages"][-1]
    assert written["think"] is False
    assert intent.FOUND in system["content"] and intent.SETTLE not in system["content"]
    assert asked["content"].startswith("<findings>\nKind: training\n\n## People")
    # It was a training, so the notes get a How to section.
    assert system["content"].endswith(intent.notes_line(len(typed.split()), kind="training"))
    assert asked["content"].endswith("</findings>\n\n" + typed)

    message = run.message
    assert message.content.strip() == "# Booking sync" and message.document.notes
    agent = message.agent
    assert agent and [(s.tool, s.status, s.detail) for s in agent.steps] == [
        ("read_closely", "done", "transcript")
    ]
    # What it thought and what it put down show in the answer's line of work, apart.
    first, second = agent.thoughts
    assert (first.findings, first.step) == (False, 1) and (second.findings, second.step) == (
        True,
        1,
    )
    assert message.reasoning[second.start :].startswith("Kind: training")
    assert first.ms is not None and second.ms is not None
    assert "Whoever says" in message.reasoning[: second.start]
    kinds = [event.type for event in run.events]
    assert (
        kinds.index("tool.started") < kinds.index("thought.started") < kinds.index("tool.finished")
    )


async def test_answer_now_writes_them_without_it(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    started = await thinking(client, CALL + "#slow:8\n#say # Booking sync\n", "on")
    run = app.state.runs.runs[started["run_id"]]
    async with asyncio.timeout(5):
        while not (run.message.agent and run.message.agent.steps):
            await asyncio.sleep(0.02)
    pressed = await client.post(f"/api/runs/{run.id}/answer-now")
    assert pressed.status_code == 202
    run = await finish(app, started)
    agent = run.message.agent
    assert agent and agent.answered_early and agent.steps[0].status == "skipped"
    assert run.message.content.strip() == "# Booking sync" and run.message.status == "complete"
    system = next(
        str(body["messages"][0]["content"])
        for body in reversed(calls(runtime))
        if "The user wants notes" in str(body["messages"][0]["content"])
    )
    assert intent.SETTLE in system and intent.FOUND not in system


@pytest.mark.parametrize(
    ("typed", "level"),
    [
        (CALL, "off"),  # Asked not to think.
        ("Take notes on this: the shed is painted and the key hangs by the door.", "on"),
    ],
)
async def test_other_notes_take_one_call(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    typed: str,
    level: str,
) -> None:
    app, client, runtime = chat_app
    run = await finish(app, await thinking(client, typed, level))
    assert run.message.document.notes and not (run.message.agent and run.message.agent.steps)
    assert not any(reading.ASK in str(body["messages"][-1]["content"]) for body in calls(runtime))


def test_what_notes_are_written_from() -> None:
    def source(*said: str) -> tuple[str, bool]:
        messages = [ProviderMessage("system", "s"), *[ProviderMessage("user", one) for one in said]]
        return source_of(Context(messages, 0, 0, 0, 0.3))

    recording = '<transcript name="a">\nhi\n</transcript>\nMake notes.'
    assert source(recording) == (recording, True)
    assert source(recording, "Again, and shorter.") == (recording, False)
    article = "Take notes on this article. " + "The garden opened in May. " * 40
    assert source(recording, article) == (article, True)


def test_what_counts_as_people_talking() -> None:
    assert reading.talk('<transcript name="sync.m4a" duration="0:10:00">\nhi\n</transcript>\n')
    assert reading.talk(CALL)
    said = "Avery: Hello.\nCasey: Hi.\n" * 3
    assert reading.talk(f'<file name="Training.txt">{said}</file>\nTake notes on this.')
    assert reading.talk("\n".join(f"Avery Lane   0:{n:02}\nSo, the beds." for n in range(12)))
    assert reading.talk("\n".join(f"00:00:{n:02}.000 --> 00:00:{n:02}.900\nSo." for n in range(12)))
    assert not reading.talk("Status: open\nOwner: Avery\nDue: May\nCost: $40\nPlace: shed\n")
    assert not reading.talk("The garden opened in May. It has two beds: roses and peas. " * 40)


def test_when_the_model_thinks_first() -> None:
    qwen = model("off", "low", "medium", "high", default="high")
    assert reading.thinks(qwen, None) and reading.thinks(qwen, "low")
    assert not reading.thinks(qwen, "off") and reading.quick(qwen) == "off"
    always = model("low", "medium", "high")
    assert reading.thinks(always, None) and reading.quick(always) == "low"
    assert not reading.thinks(model(), None) and reading.quick(model()) is None
    assert not reading.thinks(model("off", "on", default="off"), None)


def test_only_a_training_gets_a_how_to() -> None:
    assert reading.kind("Kind: training\n\n## People") == "training"
    assert reading.kind("**Kind: Training** (a handover)\n") == "training"
    assert reading.kind("Kind: meeting\nThey spoke of a training.") == "meeting"
    assert reading.kind("## People\n- Avery") == "meeting"
    talk = intent.notes_line(4000, kind="meeting")
    assert "How to" not in talk and "What still needs covering" not in talk
    headings = [line for line in talk.splitlines() if line.startswith("## ")]
    assert headings == [
        "## 1. Summary",
        "## 2. Discussion, in order",
        "## 3. Decisions",
        "## 4. Action items",
        "## 5. Open questions",
    ]
    assert "### 2.1 <Subject>" in talk and "{" not in re.sub(r"```flow.*?```", "", talk, flags=re.S)
    training = intent.notes_line(4000, kind="training")
    assert "## 2. How to <do it>" in training and "### 3.1 <Subject>" in training
    assert intent.FOUND in training and intent.SETTLE in intent.notes_line(4000)


def test_findings_stand_between_the_transcript_and_what_was_asked() -> None:
    block = '<transcript name="a">\nhi\n</transcript>\n'
    assert reading.with_findings(block + "Make notes.", " F \n") == (
        block + "\n<findings>\nF\n</findings>\n\nMake notes."
    )
    assert reading.with_findings("Redo the notes.", "F").startswith(
        "<findings>\nF\n</findings>\n\n"
    )

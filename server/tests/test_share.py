"""Sharing from the iPhone (SPEC §F27): what its Shortcuts send becomes a chat of its own, and
they're told in a sentence what became of it."""

import asyncio
import json
import plistlib
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.api import chats as chats_api
from app.errors import AppError
from app.share import shortcut
from app.share.shortcut import KINDS, workflow
from tests.test_chat import finish
from tests.test_files import png

type App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
LINK = "https://larch.example/fences"


@pytest.fixture
async def shared(chat_app: App) -> Any:
    """Shares something, waits until all of it is answered, and returns what was said on the
    phone and the chats there are."""
    app, client, _ = chat_app
    app.state.sharing.pause = 0.05
    connection = app.state.test_connection
    model = {"default_connection_id": connection, "default_model_id": "fake-vision"}
    assert (await client.patch("/api/settings", json=model)).status_code == 200

    async def share(*parts: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        replies = []
        for part in parts:
            file = {"file": part["file"]} if "file" in part else None
            data: dict[str, Any] = {name: part[name] for name in ("text", "ask") if name in part}
            sent = await client.post("/api/share", files=file, data=data)
            assert sent.status_code == 200, sent.text
            replies.append(sent.json())
        async with asyncio.timeout(10):
            while app.state.sharing.timer or app.state.sharing.asking:
                await asyncio.sleep(0.01)
            for run in list(app.state.runs.runs.values()):
                await asyncio.gather(run.task, return_exceptions=True)
        chats = (await client.get("/api/chats")).json()["items"]
        return replies, [
            (await client.get(f"/api/chats/{one['id']}")).json() for one in reversed(chats)
        ]

    return share


async def test_a_page_and_words(shared: Any) -> None:
    replies, chats = await shared(
        {"text": LINK, "ask": ""},
        {"text": "  " + LINK + " ", "ask": "What does a gate cost?"},
        {"text": "Set the posts first.\nThen the rails.", "ask": ""},
        {"text": " "},
    )
    assert [one["ok"] for one in replies] == [True, True, True, False]
    assert replies[0]["said"] == "On it. The answer will be in Aether."
    assert replies[3]["said"] == "There was nothing in it."
    said = [chat["messages"][0]["content"] for chat in chats]
    assert said == [
        f"Summarize this page.\n\n{LINK}",
        f"What does a gate cost?\n\n{LINK}",
        "Explain this briefly.\n\n“Set the posts first.\nThen the rails.”",
    ]
    assert [chat["chat"]["web_enabled"] for chat in chats[:2]] == [True, True]
    assert all(chat["messages"][1]["status"] == "complete" for chat in chats)


async def test_a_long_text_goes_along_as_a_file(shared: Any) -> None:
    _, [chat] = await shared({"text": "Dear neighbour, the hedge. " * 90, "ask": "Is it urgent?"})
    question = chat["messages"][0]
    assert question["content"] == "Is it urgent?"
    assert question["attachments"][0]["filename"] == "Dear neighbour the hedge Dear neighbour.txt"


async def test_several_files_are_one_question(shared: Any) -> None:
    def photo(name: str, ask: str = "") -> dict[str, Any]:
        return {"file": (name, png(), "image/png"), "ask": ask}

    # A Shortcut sends them one after the other. Another question is another chat, and a
    # message takes four pictures.
    replies, chats = await shared(
        photo("fence-1.png"),
        photo("fence-2.png"),
        {"file": ("offer.txt", b"Two gates, 480 dollars.", "text/plain"), "ask": ""},
        photo("bill.png", "How much is it?"),
        *(photo(f"shed-{n}.png", "Which is best?") for n in range(5)),
    )
    assert all(one["ok"] for one in replies)
    found = [
        (one["messages"][0]["content"], [a["filename"] for a in one["messages"][0]["attachments"]])
        for one in chats
    ]
    assert found == [
        ("What is this? Tell me what matters in it.", ["fence-1.png", "fence-2.png", "offer.txt"]),
        ("How much is it?", ["bill.png"]),
        ("Which is best?", [f"shed-{n}.png" for n in range(4)]),
        ("Which is best?", ["shed-4.png"]),
    ]


async def test_what_cant_be_taken_is_said(
    shared: Any, chat_app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _, _ = chat_app
    replies, chats = await shared({"file": ("odd.xyz", b"\0\1\2", "application/x-odd")})
    assert not replies[0]["ok"] and replies[0]["said"] and not chats
    # Nobody looks at the page: that it couldn't be asked is a notification too.
    told: list[tuple[str, str]] = []

    async def send(title: str, body: str, *_: str) -> tuple[int, int]:
        told.append((title, body))
        return 1, 0

    async def refuse(*_: Any) -> None:
        raise AppError("runtime_unreachable", "Ollama isn't running.", 502)

    monkeypatch.setattr(app.state.push, "send", send)
    monkeypatch.setattr(chats_api, "send", refuse)
    _, chats = await shared({"text": LINK})
    assert not chats
    assert told == [("Couldn't ask about what you shared", "Ollama isn't running.")]


async def test_the_answer_is_a_notification(
    shared: Any, chat_app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, _ = chat_app
    await app.state.store.execute(
        "INSERT INTO push_devices(id,endpoint,p256dh,auth,label,created_at) "
        "VALUES ('d','https://web.push.apple.com/x','p','a','iPhone','2026-12-23')"
    )
    told: list[tuple[str, str, str]] = []

    async def send(title: str, body: str, url: str, *_: str) -> tuple[int, int]:
        told.append((title, body, url))
        return 1, 0

    monkeypatch.setattr(app.state.push, "send", send)
    replies, [chat] = await shared({"text": LINK})
    assert replies[0]["said"] == "On it. The answer comes as a notification."
    async with asyncio.timeout(5):
        while not told:
            await asyncio.sleep(0.01)
    answer = chat["messages"][1]
    assert told[0][1].startswith("Fake runtime reply.")
    assert told[0][2] == f"/c/{chat['chat']['id']}#m-{answer['id']}"
    # A chat of the same length that he asked himself isn't worth one.
    model = {"connection_id": app.state.test_connection, "model_id": "fake-chat"}
    own = (await client.post("/api/chats", json=model)).json()["id"]
    sent = await client.post(f"/api/chats/{own}/messages", json={"content": "Hello"})
    await finish(app, sent.json())
    await asyncio.sleep(0.05)
    assert len(told) == 1


def test_a_shortcut_asks_sends_and_tells() -> None:
    for which in KINDS:
        made = workflow(which, "https://mini.example")
        # The same each time: adding it again changes nothing.
        assert made == workflow(which, "https://mini.example")
        assert plistlib.loads(plistlib.dumps(made, fmt=plistlib.FMT_BINARY)) == made
        assert made["WFWorkflowTypes"] == ["ActionExtension"]  # In the share sheet.
        steps = [
            one["WFWorkflowActionIdentifier"].split(".")[-1] for one in made["WFWorkflowActions"]
        ]
        assert steps[0] == "ask" and steps[-1] == "notification"
        sends = made["WFWorkflowActions"][steps.index("downloadurl")]["WFWorkflowActionParameters"]
        assert sends["WFURL"] == "https://mini.example/api/share"
        fields = sends["WFFormValues"]["Value"]["WFDictionaryFieldValueItems"]
        names = [one["WFKey"]["Value"]["string"] for one in fields]
        assert names == [{"files": "file", "links": "text"}[which], "ask"]
        # What a step refers to is a step before it.
        known: set[str] = set()
        for one in made["WFWorkflowActions"]:
            given = one["WFWorkflowActionParameters"]
            wanted = {part.split('"')[0] for part in json.dumps(given).split('"OutputUUID": "')[1:]}
            assert wanted <= known
            known.add(given.get("UUID", ""))


async def test_the_mac_signs_them(
    chat_app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client, _ = chat_app
    signer = tmp_path / "shortcuts"
    monkeypatch.setattr(shortcut, "SIGNER", signer)
    state = (await client.get("/api/share")).json()
    assert state["ready"] is False
    assert [one["name"] for one in state["shortcuts"]] == ["Ask Aether", "Ask Aether about a page"]
    assert (await client.get("/api/share/files.shortcut")).status_code == 409
    signer.write_text('#!/bin/sh\n(printf AEA1; cat "$5") > "$7"\n')
    signer.chmod(0o755)
    assert (await client.get("/api/share")).json()["ready"] is True
    made = await client.get("/api/share/links.shortcut")
    assert made.status_code == 200
    assert "Ask%20Aether%20about%20a%20page.shortcut" in made.headers["content-disposition"]
    assert plistlib.loads(made.content[4:])["WFWorkflowName"] == "Ask Aether about a page"
    signer.write_text("#!/bin/sh\necho 'Not signed in' >&2\nexit 1\n")
    with pytest.raises(AppError) as failed:
        await shortcut.signed("files", "https://mini.example")
    assert "Not signed in" in failed.value.message
    assert (await client.get("/api/share/other.shortcut")).status_code == 422

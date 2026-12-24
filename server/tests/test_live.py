"""The answer to someone who talks, on one connection (SPEC §F26): its words, and the sound of
its first sentence without being asked for it."""

import asyncio
import base64
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from app.speech import live as module
from app.speech.live import ends, live, opening
from tests.test_agent import web  # noqa: F401
from tests.test_chat import finish
from tests.voice_home import ENGINE, install, lines

type App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
RECIPE = json.loads((ENGINE / "voices.json").read_text())[0]["id"]


@pytest.mark.parametrize(
    ("written", "says"),
    [
        ("It's cheaper", None),
        ("It's cheaper.", None),  # "It's cheaper.99"? The page waits for what's next as well.
        ("It's cheaper. ", None),
        ("It's cheaper. But", "It's cheaper."),
        ("It's  cheaper [1]. But", "It's cheaper."),
        ("It's 3.5 percent a year [2, 3]. So yes.", "It's 3.5 percent a year."),
        ("Really? Yes.", "Really?"),
        ("“Really?” he said. Yes.", "“Really?”"),
        ("Ask Dr. Lin about it. She knows.", "Ask Dr. Lin about it."),
        ("Try e.g. the shop. It's open.", "Try e.g. the shop."),
        ("No full stop\nBut a line", "No full stop"),
        ("\n\nHello there. How", "Hello there."),
        # The page makes something else of these: it asks by itself.
        ("It's **much** cheaper. But", ""),
        ("| A | B |\n", ""),
        ("# A page\n", ""),
        ("1. First. Then", ""),
        ("- One thing. Then", ""),
        ("See [the page](https://larch.example). Then", ""),
        ("word " * 90, ""),
    ],
)
def test_the_first_sentence_is_known_when_its_complete(written: str, says: str | None) -> None:
    assert opening(written, False) == says


def test_a_pause_after_a_full_stop_ends_a_sentence() -> None:
    whole = ["Let me check.", "One moment!", "“Let me look that up.”", "Yes.\n\nLet me see…"]
    assert [text for text in whole if not ends(text)] == []
    parts = ["", "Let me", "It's $3.", "Ask Dr.", "Let me check.\n", "Let me check:"]
    assert [text for text in parts if ends(text)] == []


def test_an_answer_may_be_a_single_sentence() -> None:
    assert opening("Yes, it is", True) == "Yes, it is"
    assert opening("Yes.", True) == "Yes."
    assert opening("", True) == ""


async def talking(app: FastAPI, client: httpx.AsyncClient, tmp_path: Path) -> dict[str, Any]:
    """The best voice is there, and how a new chat begins."""
    install(app.state.speech.breeze, tmp_path / "voice", pace=0.03)
    return {"connection_id": app.state.test_connection, "model_id": "fake-tools"}


async def turn(
    app: FastAPI, client: httpx.AsyncClient, new: dict[str, Any], words: str
) -> list[tuple[str, dict[str, Any]]]:
    """He says something: the page listens for the answer before it has sent the message."""
    run = uuid4().hex
    listening = asyncio.create_task(client.get(f"/api/speech/answers/{run}"))
    await asyncio.sleep(0.02)
    chat = (await client.post("/api/chats", json=new)).json()["id"]
    body = {"content": words, "spoken": True, "run_id": run}
    sent = await client.post(f"/api/chats/{chat}/messages", json=body)
    assert sent.status_code == 202 and sent.json()["run_id"] == run
    # Sent twice by a page that wasn't sure, it's one message.
    assert (await client.post(f"/api/chats/{chat}/messages", json=body)).status_code == 409
    heard = await asyncio.wait_for(listening, 10)
    assert heard.status_code == 200
    await finish(app, sent.json())
    found = []
    for block in heard.text.replace("\r\n", "\n").split("\n\n"):
        parts = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in parts:
            found.append((parts["event"], json.loads(parts["data"])))
    return found


async def test_words_and_the_sound_of_the_first_sentence(chat_app: App, tmp_path: Path) -> None:
    app, client, _ = chat_app
    new = await talking(app, client, tmp_path)
    words = "#say It's cheaper by the month [1]. But you never own it."
    found = await turn(app, client, new, words)
    text = [data for kind, data in found if kind == "text"]
    assert "".join(one["text"] for one in text).startswith("It's cheaper by the month")
    assert [one["says"] for one in text if "says" in one] == ["It's cheaper by the month."]
    kinds = [kind for kind, _ in found]
    assert kinds.index("sound") > next(n for n, (_, data) in enumerate(found) if "says" in data)
    parts = [data for kind, data in found if kind == "sound"]
    sound = b"".join(base64.b64decode(one["pcm"]) for one in parts)
    home = app.state.speech.breeze.home
    assert lines(home, "said.txt") == [[RECIPE, "It's cheaper by the month.", True]]
    asked = await client.post("/api/speech/say", json={"text": "It's cheaper by the month."})
    assert sound == asked.content
    assert [data for kind, data in found if kind in ("said", "done")] == [{"ok": True}] * 2


async def test_what_it_says_before_a_look_up_is_heard_at_once(
    chat_app: App,
    web: list[str],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, client, _ = chat_app
    new = {**await talking(app, client, tmp_path), "web_enabled": True}
    found = await turn(app, client, new, "#agent:preamble Who won the 2021 NBA Finals?")
    text = [data for kind, data in found if kind == "text"]
    # The line is closed when the search begins, not when it goes on writing after it.
    assert "".join(one["text"] for one in text).startswith("Let me check.\n\n\n")
    assert [one for one in text if "says" in one] == [{"text": "\n", "says": "Let me check."}]
    assert web and found[-1][0] in ("said", "done")


async def test_a_single_sentence_is_said_when_all_is_written(chat_app: App, tmp_path: Path) -> None:
    app, client, _ = chat_app
    new = await talking(app, client, tmp_path)
    found = await turn(app, client, new, "#say Yes, it is.")
    assert ("done", {"says": "Yes, it is.", "ok": True}) in found
    assert [kind for kind, _ in found][-2:] == ["sound", "said"]


async def test_the_small_voice_says_that_it_was_all(chat_app: App) -> None:
    app, client, runtime = chat_app
    runtime.state.voice["installed"] = True
    await client.get("/api/models?refresh=true")
    new = {"connection_id": app.state.test_connection, "model_id": "fake-tools"}
    found = await turn(app, client, new, "#say Yes, it is. All of it.")
    assert [data["last"] for kind, data in found if kind == "sound"] == [True]


async def test_what_the_page_makes_of_it_is_left_to_the_page(chat_app: App, tmp_path: Path) -> None:
    app, client, _ = chat_app
    new = await talking(app, client, tmp_path)
    found = await turn(app, client, new, "#say It's **much** cheaper. But you never own it.")
    assert not [kind for kind, _ in found if kind in ("sound", "said")]
    assert not any("says" in data for _, data in found)
    # And a voice that breaks says so: the page tries it by itself.
    found = await turn(app, client, new, "#say Engines explode now and then. Rarely.")
    assert ("said", {"ok": False}) in found and ("done", {"ok": True}) in found


async def test_a_message_that_never_comes(chat_app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _ = chat_app
    monkeypatch.setattr(module, "WAIT", 0.05)
    found = await client.get(f"/api/speech/answers/{uuid4().hex}")
    assert "event: done" in found.text and '{"ok": false}' in found.text


async def test_whoever_breaks_in_stops_the_voice(chat_app: App, tmp_path: Path) -> None:
    app, client, _ = chat_app
    new = await talking(app, client, tmp_path)
    breeze = app.state.speech.breeze
    (breeze.home / "test.json").write_text(json.dumps({"pace": 0.4, "slow": 0.02}))
    chat = (await client.post("/api/chats", json=new)).json()["id"]
    body = {"content": "#say " + "word " * 70 + "end. More.", "spoken": True, "run_id": "a" * 32}
    sent = await client.post(f"/api/chats/{chat}/messages", json=body)
    told = live(app.state.runs, app.state.speech, "a" * 32)
    async for kind, _ in told:
        if kind == "sound":
            break
    await told.aclose()
    # The rest of a sentence of half a minute isn't made: another one comes at once.
    parts = breeze.say(RECIPE, "Yes.", True)
    assert await asyncio.wait_for(anext(parts), 1.5)
    await parts.aclose()
    await finish(app, sent.json())

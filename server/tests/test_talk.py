"""Talking with the model (SPEC §F26): the program that speaks and listens, what it's told, and
how the model answers someone who listens."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi import FastAPI

from app.errors import AppError
from app.providers.thinktags import ThinkSplitter
from app.speech import clips, talk
from app.speech.breeze import Breeze
from tests.test_chat import finish
from tests.voice_home import ENGINE, install, lines

type App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
RECIPES = json.loads((ENGINE / "voices.json").read_text())
FIRST = RECIPES[0]["id"]


@pytest.fixture
async def breeze(tmp_path: Path) -> Any:
    found = Breeze(tmp_path)
    install(found, tmp_path / "voice", pace=0.05, heard=["Hello there.", "Stop."])
    yield found
    await found.close()


async def said(breeze: Breeze, text: str, soon: bool = True) -> bytes:
    return b"".join([part async for part in breeze.say(FIRST, text, soon)])


async def test_it_speaks_and_listens_in_a_program_of_its_own(breeze: Breeze) -> None:
    assert breeze.speaks and breeze.hears
    assert [one.group for one in breeze.voices()] == ["best", "best", "character"]
    await breeze.wake(FIRST)
    assert breeze.awake == {"voice", "ears"}
    sound = await said(breeze, "One two three four.")
    assert len(sound) == int(24_000 * 0.05 * 4) * 2
    # Every voice is made equally strong: this one was softer than it should be.
    assert np.abs(np.frombuffer(sound, dtype="<i2")).max() > 6_000
    assert await breeze.hear(b"\0\0" * 16_000, ["Avery"]) == "Hello there."
    assert lines(breeze.home, "names.txt") == [[16_000, ["Avery"]]]
    # Two seconds of silence are half a second at most.
    assert len(await said(breeze, "hesitate a little")) == (12_000 + int(24_000 * 0.05 * 3)) * 2
    # The others are made in between, each once, and then they're known.
    assert breeze.making is not None
    await breeze.making
    child = breeze.child
    assert child is not None
    await breeze.close()
    assert child.returncode == 0 and breeze.child is None
    assert len(await said(breeze, "Again.")) > 0
    await breeze.making
    assert len((breeze.home / "designed.txt").read_text().splitlines()) == len(RECIPES)
    assert len(list((breeze.home / "voices").iterdir())) == len(RECIPES)


async def test_voices_that_are_made_give_way_to_someone_who_talks(breeze: Breeze) -> None:
    (breeze.home / "test.json").write_text(
        json.dumps({"pace": 0.05, "heard": ["Wait."], "designs": 1.5})
    )
    await asyncio.wait_for(breeze.wake(FIRST), 5)
    # The second voice is being made now, which takes a while: neither has to wait for it.
    assert await asyncio.wait_for(breeze.hear(b"\0\0" * 800, []), 1) == "Wait."
    assert await asyncio.wait_for(said(breeze, "Yes."), 1)
    assert breeze.making is not None and not breeze.making.done()
    await breeze.close()  # And the program ends without finishing it.
    assert breeze.making.done()


async def test_whoever_stops_listening_stops_the_voice(breeze: Breeze) -> None:
    (breeze.home / "test.json").write_text(
        json.dumps({"pace": 0.4, "slow": 0.02, "heard": ["Wait."]})
    )
    speaking = breeze.say(FIRST, "word " * 100, True)
    assert await anext(speaking)
    # Someone talks while it's still being made: that's heard right away.
    heard = await asyncio.wait_for(breeze.hear(b"\0\0" * 800, []), 1.5)
    assert heard == "Wait."
    await speaking.aclose()
    # The rest isn't made: the next sentence comes at once.
    assert await asyncio.wait_for(said(breeze, "Yes."), 1.5)


async def test_a_voice_that_breaks_is_started_again(breeze: Breeze) -> None:
    with pytest.raises(AppError) as failed:
        await said(breeze, "explode")
    assert failed.value.status == 502
    assert await said(breeze, "Better.")
    assert breeze.child is not None
    breeze.child.kill()
    with pytest.raises(AppError):
        await said(breeze, "Gone.")
        await said(breeze, "Gone.")
    assert await said(breeze, "Back again.")


async def test_it_leaves_when_nobody_wants_it(tmp_path: Path) -> None:
    breeze = Breeze(tmp_path, idle=0.2)
    install(breeze, tmp_path / "voice")
    assert await said(breeze, "Hello.")
    child = breeze.child
    assert child is not None
    await asyncio.wait_for(child.wait(), 5)
    assert await said(breeze, "Hello again.")
    await breeze.close()


async def test_without_its_folder_there_is_no_better_voice(tmp_path: Path) -> None:
    breeze = Breeze(tmp_path / "nothing")
    assert not breeze.speaks and not breeze.hears and breeze.voices() == []


async def test_a_conversation_over_the_api(chat_app: App, tmp_path: Path) -> None:
    app, client, runtime = chat_app
    assert (await client.post("/api/speech/wake")).status_code == 409
    breeze = app.state.speech.breeze
    install(
        breeze, tmp_path / "voice", pace=0.03, heard=["What did Priya say about Larch and Sons?"]
    )
    state = (await client.post("/api/speech/wake")).json()
    assert state["ready"] and state["hears"] and state["voice"] == f"breeze/{FIRST}"
    assert state["voices"][0]["group"] == "best"
    await app.state.speech.waking
    # A short clip first; long ones when the voice is ready as well.
    assert lines(breeze.home, "warmed.txt") == [1, 4, 10]

    say = await client.post(
        "/api/speech/say", json={"text": "It's due 2026-12-24 [1].", "soon": True}
    )
    assert say.status_code == 200 and len(say.content) == int(24_000 * 0.03 * 5) * 2
    assert lines(breeze.home, "said.txt")[-1] == [FIRST, "It's due December 24, 2026.", True]
    assert (await client.post("/api/speech/say", json={"text": "—"})).status_code == 204
    failed = await client.post("/api/speech/say", json={"text": "explode"})
    assert failed.status_code == 502

    # What's read aloud uses the same voice, and pictures of it stay in memory.
    ids = (await client.post("/api/speech", json={"passages": [{"text": "Hello."}]})).json()["ids"]
    assert (await client.get(f"/api/speech/{ids[0]}")).headers["content-type"] == "audio/wav"

    connection = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post("/api/chats", json={"connection_id": connection, "model_id": "fake-chat"})
    ).json()["id"]
    await client.patch("/api/settings", json={"notes.terms": "Avery: runs the budget"})
    await app.state.store.execute(
        "INSERT INTO messages(id,chat_id,role,content,status,created_at,updated_at) "
        "VALUES ('m1',?,'user','We met with Priya and Larch and Sons about it','complete','1','1')",
        (chat,),
    )
    heard = await client.post(f"/api/speech/hear?chat={chat}", content=b"\0\0" * 8_000)
    assert heard.json() == {"text": "What did Priya say about Larch and Sons?"}
    known = ["Aether", "Priya and Larch and Sons", "Avery"]
    assert lines(breeze.home, "names.txt")[-1] == [8_000, known]
    long = await client.post("/api/speech/hear", content=b"\0" * (100 * 32_000 + 2))
    assert long.status_code == 413
    # How it went is kept in numbers, without a word of it.
    told = {"seconds": 40, "turns": [{"written": 180, "first": 1500}], "echo": 0.1, "voice": "x"}
    assert (await client.post("/api/speech/talks", json=told)).status_code == 204
    assert (await client.get("/api/speech/talks")).json()[-1]["turns"][0]["first"] == 1500
    refused = await client.post("/api/speech/talks", json={**told, "said": "What we said"})
    assert refused.status_code == 422
    # Nothing of it is on the disk.
    assert not list(app.state.config.data_dir.rglob("*speech*"))


async def test_what_he_says_comes_in_parts_while_he_talks(
    chat_app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, _ = chat_app
    breeze = app.state.speech.breeze
    install(breeze, tmp_path / "voice", heard=["Hello.", "Hello there.", "Bye."])
    clip, url = "a" * 32, "/api/speech/hear"

    async def part(name: str, start: int, size: int) -> int:
        sent = await client.post(f"{url}/{name}?start={start}", content=b"\1\0" * (size // 2))
        return sent.status_code

    async def rest(start: int, size: int = 200) -> httpx.Response:
        query = f"clip={clip}&start={start}"
        return await client.post(f"{url}?{query}", content=b"\1\0" * (size // 2))

    # The second is here first, and the first while the last bit is waiting for it.
    assert await part(clip, 16_000, 16_000) == 204
    waiting = asyncio.create_task(rest(32_000))
    await asyncio.sleep(0.05)
    assert not waiting.done() and await part(clip, 0, 16_000) == 204
    assert (await waiting).json() == {"text": "Hello."}
    assert lines(breeze.home, "names.txt")[-1][0] == 32_200 // 2
    # He went on talking.
    assert await part(clip, 32_000, 16_000) == 204
    assert (await rest(48_000, 100)).json() == {"text": "Hello there."}
    assert lines(breeze.home, "names.txt")[-1][0] == 48_100 // 2
    # One that got lost: the page sends all of it.
    monkeypatch.setattr(clips, "WAIT", 0.05)
    lost = await rest(64_000)
    assert lost.status_code == 409 and lost.json()["error"]["code"] == "speech_parts"
    # A few clips at a time, none too long, and with a name that can't be guessed.
    for name in "bcd":
        assert await part(name * 32, 0, 100) == 204
    assert clip not in app.state.speech.clips.known and (await rest(48_000)).status_code == 409
    assert await part("b" * 32, clips.LONGEST - 50, 100) == 413
    assert await part("mine", 0, 100) == 422
    assert not list(app.state.config.data_dir.rglob("*clip*"))


def test_names_come_from_the_chat_and_his_list() -> None:
    found = talk.names(
        "# Garden\nAvery: runs the budget\nSEEDBNK = the seed sheet",
        [
            "The bill from Larch and Sons is here. Ask Priya, or Alder Fencing.",
            "It's in the HVAC notes, I'm sure. Then OK.",
        ],
    )
    chat = ["Larch and Sons", "Priya", "Alder Fencing", "HVAC"]
    assert found == ["Aether", *chat, "Avery", "SEEDBNK"]


@pytest.mark.parametrize(
    ("chunks", "text"),
    [
        (["</think>", "Leasing means"], "Leasing means"),
        (["</th", "ink>\n\nYes."], "Yes."),
        (["<", "b>bold"], "<b>bold"),
    ],
)
def test_a_tag_nobody_opened_isnt_said(chunks: list[str], text: str) -> None:
    splitter = ThinkSplitter()
    events = [event for chunk in chunks for event in splitter.feed(chunk)] + splitter.end()
    assert "".join(getattr(event, "text", "") for event in events) == text


async def told(chat_app: App, model: str, **said: Any) -> dict[str, Any]:
    """What the model gets for the second message of a chat, when both are sent like this."""
    app, client, runtime = chat_app
    connection = (await client.get("/api/connections")).json()[0]["id"]
    new = {"connection_id": connection, "model_id": model, "web_enabled": model == "fake-tools"}
    chat = (await client.post("/api/chats", json=new)).json()
    if model == "fake-reasoning":
        level = {"params": {"reasoning": "on"}}
        assert (await client.patch(f"/api/chats/{chat['id']}", json=level)).status_code == 200
    path = f"/api/chats/{chat['id']}/messages"
    body = {"content": "#say Leasing is renting a car.", "parent_id": None, **said}
    first = (await client.post(path, json=body)).json()
    await finish(app, first)
    parent = first["assistant_message"]["id"]
    body = {"content": "#say Yes.", "parent_id": parent, "heard": 'renting "a car', **said}
    second = await client.post(path, json=body)
    assert second.status_code == 202, second.text
    await finish(app, second.json())
    return next(
        dict(one)
        for one in reversed(runtime.state.captures)
        if "messages" in one and "#say Yes." in str(one["messages"][-1]["content"])
    )


async def test_what_the_model_is_told_when_someone_talks(chat_app: App) -> None:
    aloud = await told(chat_app, "fake-reasoning", spoken=True)
    said = talk.cut("renting 'a car") + "\n\n#say Yes."
    assert aloud["messages"][-1]["content"] == f"<spoken>\n{talk.RULE}\n</spoken>\n\n{said}"
    # Only with his last words: neither the system's rules nor what was said before change.
    assert sum(talk.RULE in m["content"] for m in aloud["messages"]) == 1
    assert aloud["think"] is False  # Someone waits, whatever the chat's level is.
    written = await told(chat_app, "fake-reasoning")
    assert written["messages"][0] == aloud["messages"][0]
    assert written["messages"][-1]["content"] == "#say Yes."
    assert written["think"] is not False


async def test_with_tools_the_rule_stays_with_his_words(chat_app: App) -> None:
    app, client, runtime = chat_app
    connection = (await client.get("/api/connections")).json()[0]["id"]
    new = {"connection_id": connection, "model_id": "fake-tools", "web_enabled": True}
    chat = (await client.post("/api/chats", json=new)).json()["id"]
    words = '#do calculate {"expression": "2+2"}\n#say Four.'
    body = {"content": words, "spoken": True}
    await finish(app, (await client.post(f"/api/chats/{chat}/messages", json=body)).json())
    sent = [one for one in runtime.state.captures if one.get("tools")]
    # Also when it answers after what a tool found.
    assert [m["role"] for m in sent[-1]["messages"]] == ["system", "user", "assistant", "tool"]
    for one in sent:
        assert one["messages"][1]["content"] == f"<spoken>\n{talk.RULE}\n</spoken>\n\n{words}"


async def test_ears_alone_are_enough_to_talk(chat_app: App, tmp_path: Path) -> None:
    """Until there are better voices, the quick one answers."""
    app, client, runtime = chat_app
    runtime.state.voice["installed"] = True
    await client.get("/api/models?refresh=true")
    breeze = app.state.speech.breeze
    install(breeze, tmp_path / "voice", heard=["Hello."])
    breeze.recipes = tmp_path / "none.json"
    breeze.recipes.write_text("[]")
    state = (await client.post("/api/speech/wake")).json()
    assert state["hears"] and state["voice"].startswith("phonon/")
    await app.state.speech.waking
    assert breeze.awake == {"ears"}
    # The quick voice has said something nobody hears: its model is loaded, too.
    assert [text for _, text in runtime.state.voice["said"]] == ["Hello."]
    assert (await client.post("/api/speech/hear", content=b"\0\0" * 800)).json()["text"] == "Hello."
    said = await client.post("/api/speech/say", json={"text": "Good morning."})
    assert said.status_code == 200 and said.content
    assert runtime.state.voice["said"][-1][1] == "Good morning."

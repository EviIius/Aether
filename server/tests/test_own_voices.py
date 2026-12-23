"""Voices of his own (SPEC §F25): described, heard, tried again, kept, and gone."""

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.errors import AppError
from app.speech.own import checked
from tests.voice_home import install, lines

type App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
SAILOR = "An old sailor with a gravelly voice, slow and amused."


async def says(client: httpx.AsyncClient, voice: str) -> bytes:
    asked = {"passages": [{"text": "Ahoy there."}], "voice": voice}
    ids = (await client.post("/api/speech", json=asked)).json()["ids"]
    heard = await client.get(f"/api/speech/{ids[0]}")
    assert heard.status_code == 200, heard.text
    return heard.content


async def test_he_makes_a_voice(chat_app: App, tmp_path: Path) -> None:
    app, client, _ = chat_app
    name = "own-1a2b3c4d"
    wish: dict[str, Any] = {"sounds": SAILOR, "id": name}
    # Only the better voices' model can make one.
    assert (await client.post("/api/speech/voices", json=wish)).status_code == 409
    breeze = app.state.speech.breeze
    install(breeze, tmp_path / "voice", pace=0.03)
    assert (await client.get("/api/speech")).json()["makes"] is True
    made = await client.post("/api/speech/voices", json=wish)
    assert made.status_code == 201
    draft = made.json()
    assert (draft["id"], draft["group"], draft["about"]) == (f"breeze/{name}", "own", SAILOR)
    await says(client, draft["id"])
    # Another take of the same voice is another voice, though it has the same id.
    await client.post("/api/speech/voices", json={**wish, "take": 2})
    await says(client, draft["id"])
    designed = (breeze.home / "designed.txt").read_text().splitlines()
    assert [line for line in designed if SAILOR in line] == [f"1 {SAILOR}", f"2 {SAILOR}"]
    assert len(list((breeze.home / "voices").glob(f"{name}-*"))) == 1
    # It isn't in the list before he keeps it.
    state = (await client.get("/api/speech")).json()
    assert all(one["group"] != "own" for one in state["voices"])

    kept = await client.put(f"/api/speech/voices/{name}", json={"name": " Barnaby  Salt "})
    [mine] = [one for one in kept.json()["voices"] if one["group"] == "own"]
    assert (mine["id"], mine["name"]) == (draft["id"], "Barnaby Salt")
    # What he kept isn't changed by another page's try.
    assert (await client.post("/api/speech/voices", json=wish)).status_code == 409
    await client.patch("/api/settings", json={"speech.voice": mine["id"]})
    assert (await client.get("/api/speech")).json()["voice"] == mine["id"]

    # After a restart the program is told what it's made from, and it's the same take.
    await breeze.close()
    breeze.own.clear()
    said = await client.post("/api/speech/say", json={"text": "Yes.", "soon": True})
    assert said.status_code == 200 and lines(breeze.home, "said.txt")[-1] == [name, "Yes.", True]
    assert len((breeze.home / "designed.txt").read_text().splitlines()) == len(designed)

    renamed = await client.put(f"/api/speech/voices/{name}", json={"name": "Barnaby"})
    assert [v["name"] for v in renamed.json()["voices"] if v["group"] == "own"] == ["Barnaby"]
    gone = (await client.delete(f"/api/speech/voices/{name}")).json()
    assert all(one["group"] != "own" for one in gone["voices"])
    assert gone["voice"] != mine["id"]  # Another one reads.
    assert not list((breeze.home / "voices").glob(f"{name}-*"))
    assert (await client.delete(f"/api/speech/voices/{name}")).status_code == 404
    assert (await client.put(f"/api/speech/voices/{name}", json={"name": "x"})).status_code == 404
    refused = await client.patch("/api/settings", json={"speech.own": []})
    assert refused.status_code == 422


@pytest.mark.parametrize(
    "sounds",
    [
        "Someone who sounds like Avery Drew on the radio",
        "A deep voice like the actor Blake Casey",
        "Imitating Santa, with a big laugh",
        "A little girl who giggles a lot",
        "A teenager, a bit bored",
        "A 12 year old, very excited",
    ],
)
def test_a_voice_is_described_and_grown_up(sounds: str) -> None:
    with pytest.raises(AppError) as refused:
        checked(sounds)
    assert refused.value.status == 422


@pytest.mark.parametrize(
    "sounds",
    [
        SAILOR,
        "A woman in her fifties with a low, dry voice and a slight Scottish accent",
        "A British man, like a good documentary narrator, crisp and warm",
        "A sultry woman in her forties, breathy, slow, like in an old detective film",
        "A 65 year old man, as if he had all the time in the world, and I like it husky",
    ],
)
def test_what_he_may_ask_for(sounds: str) -> None:
    assert checked(f"  {sounds} ") == sounds

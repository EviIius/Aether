"""Answers read aloud (SPEC §F25): what the voice is given to say, and the sound it makes."""

import asyncio
import io
import stat
import wave
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi import FastAPI

from app.providers.ollama import Ollama
from app.speech.sound import RATE, finish, trimmed
from app.speech.voices import CHARACTERS, FIRST, PEOPLE, chosen, phonon
from app.speech.words import sounds, spoken

type App = tuple[FastAPI, httpx.AsyncClient, FastAPI]

LIST = """# Garden co-op
Avery: runs the budget (heard as "Avary")
SEEDBNK: the seed inventory sheet (heard as "seed bank")
ORC = the orchard (heard as "ORC", "ork")
AJ: minutes (heard as "a j")
"""


@pytest.mark.parametrize(
    ("written", "said"),
    [
        (
            "Meeting on 2026-12-22, starting at 2:00 PM — 18 min long.",
            "Meeting on December 22, 2026, starting at 2 PM, 18 minutes long.",
        ),
        ("Rota_Handover_Notes_2026-12-22", "Rota Handover Notes December 22, 2026"),
        ("Down from 30 → 14 days; draft → review → sign.",)
        + ("Down from 30 to 14 days; draft, then review, then sign.",),
        (
            "31 TB less, 1 GB each, about ~$13,100.",
            "31 terabytes less, 1 gigabyte each, about $13,100.",
        ),
        (
            "Due 12/22, or 3/4 of it by 1/9/2027.",
            "Due December 22, or 3/4 of it by January 9, 2027.",
        ),
        ("Pages 5–10 and 9:30 AM", "Pages 5 to 10 and 9:30 AM"),
        (
            "See https://www.garden.example/plots/apply?x=1, or notes.docx.",
            "See garden.example, or notes.",
        ),
        ("SEEDBNK vs the old one, e.g. ORC", "seed bank versus the old one, for example ork"),
        ("Ask Priya - before Friday | today · done", "Ask Priya, before Friday, today, done"),
        ("Month 13/45 stays, so does v0.40.21", "Month 13/45 stays, so does v0.40.21"),
        ("—", ""),
        ("It went live on Friday [1]. Both agree[2][3], says one [4, 5].",)
        + ("It went live on Friday. Both agree, says one.",),
        (
            "The bill (about $13,100) is lower (by a third). (Drew checks it.)",
            "The bill, about $13,100, is lower, by a third. Drew checks it.",
        ),
    ],
)
def test_what_a_voice_reads(written: str, said: str) -> None:
    assert spoken(written, sounds(LIST)) == said


def test_only_words_in_capitals_sound_as_they_are_heard() -> None:
    """Avery is said as it's written; AJ is two letters, which every voice knows."""
    assert sounds(LIST) == {"SEEDBNK": "seed bank", "ORC": "ork"}


def test_voices_are_offered_with_the_best_company_first() -> None:
    offered = phonon(["Azgorath", "Someone New", "Zoey", "default", "Hugh", "Hadley"])
    assert [one.name for one in offered] == ["Hadley", "Hugh", "Zoey", "Azgorath", "Someone New"]
    assert offered[-1].about == "" and offered[3].group == "character"
    assert chosen(offered, "").name == FIRST == "Hadley"
    assert chosen(offered, "PHONON/hugh").name == "Hugh"
    assert chosen(offered, "phonon/Gone").name == "Hadley"
    assert [one.name for one in phonon(["default"])] == ["Phonon"]
    assert not set(PEOPLE) & set(CHARACTERS)


def tone(milliseconds: int) -> np.ndarray[Any, np.dtype[np.int16]]:
    steps = np.arange(RATE * milliseconds // 1000)
    return (3000 * np.sin(steps * 2 * np.pi * 200 / RATE)).astype(np.int16)


def quiet(milliseconds: int) -> np.ndarray[Any, np.dtype[np.int16]]:
    return np.zeros(RATE * milliseconds // 1000, dtype=np.int16)


def test_every_passage_ends_with_the_same_pause(tmp_path: Path) -> None:
    said = np.concatenate([quiet(400), tone(500), quiet(900)])
    assert abs(len(trimmed(said)) / RATE - 0.61) < 0.02
    sound = finish(said.astype("<i2").tobytes() + b"\0", 300, tmp_path / "none")
    assert sound.media_type == "audio/wav"
    assert abs(sound.seconds - 0.91) < 0.02
    with wave.open(io.BytesIO(sound.data)) as file:
        assert (file.getframerate(), file.getnchannels(), file.getsampwidth()) == (RATE, 1, 2)
        assert file.getnframes() == round(sound.seconds * RATE)
    assert finish(b"", 200, tmp_path / "none").seconds == pytest.approx(0.2)


def test_a_mac_makes_the_sound_small(tmp_path: Path) -> None:
    """`afconvert` gets its files; when it fails, the sound goes out as it is."""
    converter = tmp_path / "afconvert"
    converter.write_text('#!/bin/sh\nfor last; do :; done\nhead -c 900 /dev/zero > "$last"\n')
    converter.chmod(converter.stat().st_mode | stat.S_IXUSR)
    made = finish(tone(300).astype("<i2").tobytes(), 0, converter)
    assert (made.media_type, len(made.data)) == ("audio/mp4", 900)
    converter.write_text("#!/bin/sh\nexit 1\n")
    assert finish(tone(300).astype("<i2").tobytes(), 0, converter).media_type == "audio/wav"


async def has_voice(runtime: FastAPI, client: httpx.AsyncClient, **more: Any) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=runtime), base_url="http://fake"
    ) as fake:
        await fake.post("/tests/voice", json={"installed": True, **more})
    await client.get("/api/models?refresh=true")


async def test_it_offers_a_voice_and_fetches_it(
    chat_app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, runtime = chat_app
    runtime.state.voice["pace"] = 0.001
    before = (await client.get("/api/speech")).json()
    assert before["ready"] is False
    assert before["offer"] == {"name": "Phonon", "megabytes": 113}
    none = await client.post("/api/speech", json={"passages": [{"text": "Hello."}]})
    assert (none.status_code, none.json()["error"]["code"]) == (409, "speech_missing")

    service = app.state.speech
    heard: list[float | None] = []
    # Every page that's open is told how far it is.
    monkeypatch.setattr(service.changes, "publish", lambda _: heard.append(service.progress))
    started = (await client.post("/api/speech/voice")).json()
    assert started["downloading"] == 0
    # A second tap changes nothing.
    first = service.download
    assert (await client.post("/api/speech/voice")).json()["downloading"] is not None
    assert service.download is first
    await asyncio.wait_for(service.download, 5)
    assert heard.pop() is None
    shares = [share for share in heard if share is not None]
    assert shares == sorted(shares) and 0 < shares[0] < shares[-1] < 1
    after = (await client.get("/api/speech")).json()
    assert after["ready"] and after["voice"] == "phonon/Easton"
    assert after["voices"] == [
        {
            "id": "phonon/Easton",
            "name": "Easton",
            "about": "American, close and punchy",
            "group": "everyday",
        },
        {
            "id": "phonon/Zoey",
            "name": "Zoey",
            "about": "American, playful",
            "group": "everyday",
        },
    ]
    assert after["offer"] is None and after["downloading"] is None


async def test_a_download_that_stops_says_so(chat_app: App) -> None:
    app, client, runtime = chat_app
    runtime.state.voice["fails"] = "no space left on device"
    await client.post("/api/speech/voice")
    await app.state.speech.download
    state = (await client.get("/api/speech")).json()
    assert state["problem"] == "no space left on device"
    assert not state["ready"] and state["downloading"] is None and state["offer"]


async def test_passages_become_sound(chat_app: App) -> None:
    app, client, runtime = chat_app
    await has_voice(runtime, client)
    await client.patch("/api/settings", json={"notes.terms": LIST, "speech.voice": "phonon/zoey"})
    passages = [
        {"text": "SEEDBNK is up to date.", "rest": 300},
        {"text": "· —"},
        {"text": "Due 2026-12-22."},
    ]
    ids = (await client.post("/api/speech", json={"passages": passages})).json()["ids"]
    assert ids[1] is None and ids[0] and ids[2]
    # The same words are the same sound: asked for twice, made once.
    again = (await client.post("/api/speech", json={"passages": passages})).json()["ids"]
    assert again == ids
    first, twice = await asyncio.gather(
        client.get(f"/api/speech/{ids[0]}"), client.get(f"/api/speech/{ids[0]}")
    )
    assert first.headers["content-type"] == "audio/wav" and first.content == twice.content
    assert first.headers["cache-control"] == "private, no-store"
    assert float(first.headers["x-seconds"]) > 0.3
    await client.get(f"/api/speech/{ids[2]}")
    assert runtime.state.voice["said"] == [
        ["Zoey", "seed bank is up to date."],
        ["Zoey", "Due December 22, 2026."],
    ]
    other = await client.post(
        "/api/speech", json={"passages": passages[:1], "voice": "phonon/Easton"}
    )
    await client.get(f"/api/speech/{other.json()['ids'][0]}")
    assert runtime.state.voice["said"][-1][0] == "Easton"
    # Nothing of it is on the disk.
    assert not list(app.state.config.data_dir.rglob("*speech*"))


async def test_a_voice_that_fails_and_a_passage_it_forgot(chat_app: App) -> None:
    app, client, runtime = chat_app
    await has_voice(runtime, client, fails="out of memory")
    ids = (await client.post("/api/speech", json={"passages": [{"text": "Hello."}]})).json()["ids"]
    failed = await client.get(f"/api/speech/{ids[0]}")
    assert failed.status_code == 502
    runtime.state.voice["fails"] = ""
    assert (await client.get(f"/api/speech/{ids[0]}")).status_code == 200
    assert (await client.get("/api/speech/unknown")).status_code == 404
    app.state.speech.made.clear()
    app.state.speech.asked.clear()
    assert (await client.get(f"/api/speech/{ids[0]}")).status_code == 404


async def test_only_a_voice_on_this_mac_reads(
    chat_app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, runtime = chat_app
    await has_voice(runtime, client)
    connection = (await client.get("/api/connections")).json()[0]["id"]
    await client.patch(f"/api/connections/{connection}", json={"base_url": "http://10.0.0.8:11434"})
    state = (await client.get("/api/speech")).json()
    assert state["ready"] is False and state["offer"] is None


async def test_an_older_ollama_offers_nothing(
    chat_app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client, runtime = chat_app

    async def older(self: Ollama) -> tuple[int, ...]:
        return (0, 39, 4)

    monkeypatch.setattr(Ollama, "version", older)
    state = (await client.get("/api/speech")).json()
    assert state["ready"] is False and state["offer"] is None
    assert (await client.post("/api/speech/voice")).status_code == 409


async def test_speech_settings(chat_app: App) -> None:
    _, client, _ = chat_app
    kept = await client.patch("/api/settings", json={"speech.rate": 1.5})
    assert kept.json()["speech.rate"] == 1.5
    for wrong in ({"speech.rate": 9}, {"speech.voice": 7}, {"speech.voice": "x" * 81}):
        assert (await client.patch("/api/settings", json=wrong)).status_code == 422

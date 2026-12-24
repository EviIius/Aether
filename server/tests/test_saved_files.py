"""Files that save themselves: every save builds on what was opened, and what a file was before
stays, to go back to."""

from __future__ import annotations

import asyncio
import io
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.db import connections
from app.files import earlier
from app.files.word import Word
from tests.papers import p, paper
from tests.test_chat import chat_app  # noqa: F401 - the app, as a fixture.

PAGE = paper(p("The beds") + p("Beans and peas") + p("The shed is locked at dusk"))


class Clock:
    """The time, set by hand."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.at = datetime.fromisoformat(connections.now())
        monkeypatch.setattr(earlier, "now", self)
        monkeypatch.setattr("app.files.service.now", self)

    def __call__(self) -> str:
        return self.at.isoformat()

    def later(self, **time: float) -> None:
        self.at += timedelta(**time)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    return Clock(monkeypatch)


class Reader:
    """A file open in the reader, which names the version it opened with every save."""

    def __init__(self, client: AsyncClient, doc: dict[str, Any], opened: str) -> None:
        self.client, self.doc = client, doc
        self.opened = self.version = opened

    @classmethod
    async def open(cls, client: AsyncClient, doc: dict[str, Any]) -> Reader:
        info = (await client.get(f"/api/files/info?ref={doc['ref']}")).json()
        return cls(client, doc, info["version"])

    async def post(self, **changes: Any) -> Any:
        body = {"ref": self.doc["ref"], "version": self.version, "base": self.opened, **changes}
        return await self.client.post("/api/files/edit", json=body)

    async def save(self, **changes: Any) -> None:
        response = await self.post(**changes)
        assert response.status_code == 200, response.text
        self.version = response.json()["version"]

    async def content(self) -> bytes:
        return (await self.client.get(f"/api/files/download?ref={self.doc['ref']}")).content

    async def words(self) -> list[str]:
        blocks = Word(await self.content()).model()["blocks"]
        return ["".join(run.get("text", "") for run in block["runs"]) for block in blocks]

    async def before(self) -> list[dict[str, Any]]:
        kept: list[dict[str, Any]] = (
            await self.client.get(f"/api/docs/{self.doc['id']}/versions")
        ).json()
        return kept


async def upload(client: AsyncClient, name: str, data: bytes) -> dict[str, Any]:
    response = await client.post("/api/docs/upload", files={"file": (name, data)})
    assert response.status_code == 201, response.text
    made: dict[str, Any] = response.json()
    return made


def put(ident: str, text: str) -> dict[str, Any]:
    return {"op": "set", "id": ident, "runs": [{"text": text}]}


async def test_every_save_builds_on_what_was_opened(chat_app: Any) -> None:  # noqa: F811
    _, client, _ = chat_app
    doc = await upload(client, "Beds.docx", PAGE)
    ids = [block["id"] for block in Word(PAGE).model()["blocks"]]
    reader = await Reader.open(client, doc)
    # A paragraph comes in before the others, so the ones after it are called something else in
    # the file by now. They go on being named as they were opened.
    new = {"op": "insert", "id": "n1", "before": ids[0], "runs": [{"text": "Saturday"}]}
    await reader.save(ops=[new])
    assert (await reader.words())[:2] == ["Saturday", "The beds"]
    await reader.save(ops=[new, put(ids[1], "Beans and garlic")])
    await reader.save(ops=[new, put(ids[1], "Beans, garlic"), {"op": "delete", "id": ids[2]}])
    assert await reader.words() == ["Saturday", "The beds", "Beans, garlic"]
    # All of it taken back, it's the very file that was there.
    await reader.save(ops=[])
    assert reader.version == reader.opened
    assert await reader.content() == PAGE

    # Whoever has it open elsewhere hears of it instead of losing what's there.
    other = await Reader.open(client, doc)
    await reader.save(ops=[put(ids[0], "The beds in May")])
    stale = await other.post(ops=[put(ids[0], "Mine")])
    assert (stale.status_code, stale.json()["error"]["code"]) == (409, "file_changed")
    unknown = await reader.post(ops=[], base="0123456789abcdef")
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (409, "file_changed")
    assert (await reader.words())[0] == "The beds in May"


async def test_what_a_file_was_is_kept_and_comes_back(chat_app: Any, clock: Clock) -> None:  # noqa: F811
    app, client, _ = chat_app
    doc = await upload(client, "Beds.docx", PAGE)
    [first, *_] = [block["id"] for block in Word(PAGE).model()["blocks"]]
    reader = await Reader.open(client, doc)
    assert await reader.before() == []
    clock.later(minutes=1)
    await reader.save(ops=[put(first, "One")])
    # What was opened is kept at once, what's typed after it every ten minutes.
    assert [one["version"] for one in await reader.before()] == [reader.opened]
    for minute in range(2, 26):
        clock.later(minutes=1)
        await reader.save(ops=[put(first, f"Minute {minute}")])
    kept = await reader.before()
    assert len(kept) == 3
    assert kept[-1]["version"] == reader.opened
    assert [one["saved_at"] for one in kept] == sorted(
        (one["saved_at"] for one in kept), reverse=True
    )

    # A copy of it as it was, to look at.
    copied = await client.post(
        "/api/docs/copy", json={"ref": doc["ref"], "version": kept[1]["version"]}
    )
    assert copied.status_code == 201, copied.text
    assert copied.json()["name"].startswith("Beds (")
    copy = await Reader.open(client, copied.json())
    assert (await copy.words())[0].startswith("Minute 1")

    # Back to what it was, and what it is now is kept as well.
    latest = reader.version
    back = await client.post(f"/api/docs/{doc['id']}/versions/{reader.opened}/restore")
    assert back.status_code == 200, back.text
    assert await reader.content() == PAGE
    now_kept = [one["version"] for one in await reader.before()]
    assert now_kept[0] == latest and reader.opened not in now_kept
    again = await client.post(f"/api/docs/{doc['id']}/versions/{latest}/restore")
    assert again.json()["version"] == latest
    assert (await reader.words())[0] == "Minute 25"
    gone = await client.post(f"/api/docs/{doc['id']}/versions/0123456789abcdef/restore")
    assert gone.status_code == 404

    # Deleted, nothing of it is left.
    folder = app.state.config.data_dir / "files/earlier" / doc["id"]
    assert any(folder.iterdir())
    assert (await client.delete(f"/api/docs/{doc['id']}")).status_code == 204
    assert not folder.exists()


async def test_only_so_many_are_kept(
    chat_app: Any,  # noqa: F811
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(earlier, "MOST", 8)
    _, client, _ = chat_app
    doc = await upload(client, "Rota.md", b"Week 0")
    for week in range(1, 15):
        clock.later(days=1)
        reader = await Reader.open(client, doc)
        await reader.save(text=f"Week {week}")
    kept = await reader.before()
    # The oldest go; those a reader may still have open stay a few days whatever happens.
    assert len(kept) == 8
    assert reader.opened == kept[0]["version"]


async def test_workbooks_and_texts_take_each_change_as_they_are(
    chat_app: Any,  # noqa: F811
    clock: Clock,
) -> None:
    _, client, _ = chat_app
    doc = await upload(client, "Costs.csv", b"Plot,Cost\nA1,25\n")
    reader = await Reader.open(client, doc)
    cost = {"sheet": 0, "cell": "B2", "input": "30"}
    plot = {"sheet": 0, "cell": "A3", "input": "B2"}
    await reader.save(edits=[cost])
    await reader.save(edits=[cost, plot])
    assert (await reader.content()).decode().splitlines() == ["Plot,Cost", "A1,30", "B2"]
    assert [one["version"] for one in await reader.before()] == [reader.opened]
    # Saved without a change, nothing is written and nothing is kept.
    version = reader.version
    clock.later(minutes=30)
    await reader.save(edits=[cost, plot])
    assert reader.version == version
    assert len(await reader.before()) == 1
    await reader.save(edits=[plot])
    assert (await reader.content()).decode().splitlines() == ["Plot,Cost", "A1,25", "B2"]
    await reader.save(edits=[])
    assert reader.version == reader.opened

    # A text comes as a whole.
    note = await Reader.open(client, await upload(client, "Rota.md", b"Avery waters"))
    await note.save(text="Avery waters, Blake turns the compost")
    await note.save(text="Avery waters")
    assert note.version == note.opened


async def test_two_who_change_it_at_once(chat_app: Any, clock: Clock) -> None:  # noqa: F811
    _, client, _ = chat_app
    doc = await upload(client, "Beds.docx", PAGE)
    [first, *_] = [block["id"] for block in Word(PAGE).model()["blocks"]]
    here, there = await Reader.open(client, doc), await Reader.open(client, doc)
    await there.save(ops=[put(first, "Theirs")])
    assert (await here.post(ops=[put(first, "Mine")])).status_code == 409
    # Told of it, he takes his. The other one stays to go back to.
    here.version = there.version
    await here.save(ops=[put(first, "Mine")], over=True)
    assert (await here.words())[0] == "Mine"
    assert there.version in [one["version"] for one in await here.before()]
    # Even in the same moment one of them comes first, and the other one hears of it.
    here, there = await Reader.open(client, doc), await Reader.open(client, doc)
    both = await asyncio.gather(
        here.post(ops=[put(first, "Now mine")]), there.post(ops=[put(first, "Now theirs")])
    )
    assert sorted(one.status_code for one in both) == [200, 409]


async def test_slides_build_on_what_was_opened(chat_app: Any) -> None:  # noqa: F811
    _, client, _ = chat_app
    data = (Path(__file__).parent / "fixtures/documents/season.pptx").read_bytes()
    doc = await upload(client, "Season.pptx", data)
    reader = await Reader.open(client, doc)
    model = (await client.get(f"/api/files/model?ref={doc['ref']}")).json()
    [ident, *_] = [
        one["id"]
        for shape in model["slides"][2]["shapes"]
        for one in shape.get("paragraphs") or []
        if one.get("id")
    ]
    new = {"op": "insert", "after": ident, "id": "n1", "runs": [{"text": "From ten"}]}
    await reader.save(ops=[new])
    await reader.save(ops=[put(ident, "Open gardens"), new])
    said = str((await client.get(f"/api/files/model?ref={doc['ref']}")).json()["slides"][2])
    assert "Open gardens" in said and said.count("From ten") == 1
    await reader.save(ops=[])
    assert io.BytesIO(await reader.content()).getvalue() == data

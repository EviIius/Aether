"""Files: Aether's own files (new blank Word, Excel and PowerPoint files, uploads and copies
kept from the reader), edited in place, and slides added, removed and moved."""

from __future__ import annotations

import io
import os
import stat
import zipfile
from typing import Any

import httpx
import pytest

from app.files import blank
from app.files.sheet import Workbook
from app.files.slides import Deck
from app.files.word import Word
from app.office import docx
from tests.test_chat import chat_app  # noqa: F401 - the app, as a fixture.
from tests.test_files import NOTES, Client, attach, deck, paragraphs, png


def texts(model: dict[str, Any]) -> list[list[str]]:
    return [
        [
            "".join(run["text"] for para in shape.get("paragraphs", []) for run in para["runs"])
            for shape in slide["shapes"]
        ]
        for slide in model["slides"]
    ]


def test_blank_files_open_everywhere_and_in_aether() -> None:
    for build in (blank.word, blank.sheet, blank.deck):
        archive = zipfile.ZipFile(io.BytesIO(build("Invented")))
        names = archive.namelist()
        assert "[Content_Types].xml" in names and "_rels/.rels" in names
        assert archive.testzip() is None
    assert [b["id"] for b in paragraphs(Word(blank.word()).model())] == ["p0"]
    sheet = Workbook(blank.sheet()).model()["sheets"]
    assert [(s["name"], s["cells"]) for s in sheet] == [("Sheet1", [])]
    model = Deck(blank.deck()).model()
    assert model["size"] == {"width": 960.0, "height": 540.0}
    title, subtitle = model["slides"][0]["shapes"]
    # The layout's placeholders give the slide its look: centred, the title at the bottom.
    assert (title["placeholder"], title["anchor"]) == ("ctrTitle", "bottom")
    assert title["paragraphs"][0]["align"] == "center" and title["paragraphs"][0]["size"] == 60
    assert subtitle["paragraphs"][0]["bullet"] == ""


def test_slides_are_added_removed_and_moved() -> None:
    data = Deck(blank.deck()).apply([{"op": "set", "id": "s0p0", "runs": [{"text": "Co-op"}]}])
    data = Deck(data).apply([{"op": "add_slide", "after": 0}])
    model = Deck(data).model()
    added = model["slides"][1]["shapes"]
    # New slides use the Title and Content layout: a title and a bulleted body.
    assert [s["placeholder"] for s in added] == ["title", "body"]
    assert added[1]["paragraphs"][0]["bullet"] == "•" and added[1]["y"] > added[0]["y"]
    data = Deck(data).apply(
        [
            {"op": "set", "id": "s1p0", "runs": [{"text": "Plots"}]},
            {"op": "add_slide", "after": 1},
            {"op": "move_slide", "slide": 2, "to": 0},
        ]
    )
    assert texts(Deck(data).model()) == [["", ""], ["Co-op", ""], ["Plots", ""]]
    data = Deck(data).apply([{"op": "delete_slide", "slide": 0}])
    assert texts(Deck(data).model()) == [["Co-op", ""], ["Plots", ""]]
    archive = zipfile.ZipFile(io.BytesIO(data))
    slides = sorted(n for n in archive.namelist() if n.startswith("ppt/slides/slide"))
    types = archive.read("[Content_Types].xml").decode()
    assert len(slides) == 2 and all(f"/{name}" in types for name in slides)
    assert types.count("presentationml.slide+xml") == 2
    with pytest.raises(Exception, match="at least one slide"):
        Deck(Deck(data).apply([{"op": "delete_slide", "slide": 0}])).apply(
            [{"op": "delete_slide", "slide": 0}]
        )


def test_a_slide_is_added_to_a_deck_with_only_its_own_layout() -> None:
    data = Deck(deck()).apply([{"op": "add_slide", "after": 1}])
    model = Deck(data).model()
    assert len(model["slides"]) == 3
    # The garden deck's layout has only a title: the new slide gets that.
    assert [s["placeholder"] for s in model["slides"][2]["shapes"]] == ["title"]


async def test_new_files_edit_in_place(chat_app: Client) -> None:  # noqa: F811
    app, client, _ = chat_app
    assert (await client.get("/api/docs")).json() == []
    made = {}
    for kind, name in (("word", ""), ("sheet", "Budget"), ("slides", "Co-op.pptx")):
        response = await client.post("/api/docs", json={"kind": kind, "name": name})
        assert response.status_code == 201, response.text
        made[kind] = response.json()
    assert [made[k]["name"] for k in made] == [
        "Untitled document.docx",
        "Budget.xlsx",
        "Co-op.pptx",
    ]
    ref = made["sheet"]["ref"]
    info = (await client.get("/api/files/info", params={"ref": ref})).json()
    assert info["owned"] is True and info["edited"] is False and info["editable"] is True
    saved = await client.post(
        "/api/files/edit",
        json={
            "ref": ref,
            "version": info["version"],
            "edits": [{"sheet": 0, "cell": "B2", "input": "12"}],
        },
    )
    assert saved.status_code == 200, saved.text
    # Saved in place: no edited copy, the same name, and Files shows it first.
    assert saved.json()["edited"] is False and saved.json()["download"] == "Budget.xlsx"
    listed = (await client.get("/api/docs")).json()
    assert listed[0]["id"] == made["sheet"]["id"] and listed[0]["bytes"] == saved.json()["bytes"]
    cells = Workbook((await client.get("/api/files/download", params={"ref": ref})).content)
    assert [c[:3] for c in cells.model()["sheets"][0]["cells"]] == [[1, 1, "12"]]
    stored = app.state.config.data_dir / "files" / "docs"
    assert len(list(stored.iterdir())) == 3
    assert all(stat.S_IMODE(os.stat(f).st_mode) == 0o600 for f in stored.iterdir())
    # Slides through the API: a new slide, then remove it again.
    deck_ref = made["slides"]["ref"]
    version = (await client.get("/api/files/info", params={"ref": deck_ref})).json()["version"]
    added = await client.post(
        "/api/files/edit",
        json={"ref": deck_ref, "version": version, "ops": [{"op": "add_slide", "after": 0}]},
    )
    assert added.status_code == 200, added.text
    model = (await client.get("/api/files/model", params={"ref": deck_ref})).json()
    assert len(model["slides"]) == 2
    # Renaming keeps the kind's ending; deleting removes the file.
    renamed = await client.patch(f"/api/docs/{made['word']['id']}", json={"name": "Plot plan"})
    assert renamed.json()["name"] == "Plot plan.docx"
    assert (await client.delete(f"/api/docs/{made['word']['id']}")).status_code == 204
    assert len(list(stored.iterdir())) == 2
    gone = await client.get("/api/files/info", params={"ref": made["word"]["ref"]})
    assert gone.status_code == 404


async def test_uploads_and_copies_from_the_reader(chat_app: Client) -> None:  # noqa: F811
    _, client, _ = chat_app
    uploaded = await client.post(
        "/api/docs/upload", files={"file": ("Plot photo.png", png(), "image/png")}
    )
    assert uploaded.status_code == 201 and uploaded.json()["kind"] == "image"
    for name, data, status in (
        ("notes.exe", b"MZ", 422),
        ("fake.docx", b"not a zip", 422),
        ("wrong.png", b"GIF89a", 422),
    ):
        response = await client.post("/api/docs/upload", files={"file": (name, data)})
        assert response.status_code == status, (name, response.text)
    # An attachment, edited in the reader, kept in Files as it is now.
    ref = await attach(client, "Garden plan.docx", docx.build(NOTES, "Garden plot plan"))
    model = (await client.get("/api/files/model", params={"ref": ref})).json()
    intro = paragraphs(model)[1]
    await client.post(
        "/api/files/edit",
        json={
            "ref": ref,
            "version": model["version"],
            "ops": [{"op": "set", "id": intro["id"], "runs": [{"text": "Kept in Files"}]}],
        },
    )
    copied = await client.post("/api/docs/copy", json={"ref": ref})
    assert copied.status_code == 201 and copied.json()["name"] == "Garden plan (edited).docx"
    kept = (await client.get("/api/files/download", params={"ref": copied.json()["ref"]})).content
    assert paragraphs(Word(kept).model())[1]["runs"][0]["text"] == "Kept in Files"
    assert [d["name"] for d in (await client.get("/api/docs")).json()] == [
        "Garden plan (edited).docx",
        "Plot photo.png",
    ]
    # Going back to the original of a file in Files does nothing.
    back = await client.delete("/api/files/edits", params={"ref": copied.json()["ref"]})
    assert back.status_code == 200 and back.json()["owned"] is True


async def test_a_picture_is_put_into_a_document(chat_app: Client) -> None:  # noqa: F811
    app, client, _ = chat_app
    made = (await client.post("/api/docs", json={"kind": "word", "name": "Visits"})).json()
    taken = await client.post("/api/files/pictures", files={"file": ("gate.png", png())})
    assert taken.status_code == 201, taken.text
    name = taken.json()["name"]
    assert (taken.json()["width"], taken.json()["height"]) == (6, 3)
    shown = await client.get(f"/api/files/pictures/{name}")
    assert shown.headers["content-type"] == "image/png" and shown.content.startswith(b"\x89PNG")
    assert "sandbox" in shown.headers["content-security-policy"]
    # It's kept where only this Mac's owner can read it, and the document has it once it's saved.
    path = app.state.files.photos.folder / name
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    model = (await client.get("/api/files/model", params={"ref": made["ref"]})).json()

    async def save(kept: str) -> httpx.Response:
        runs = [{"text": "\ufffc", "kept": kept, "box": [120, 60], "alt": "The gate"}]
        ops = [{"op": "set", "id": "p0", "runs": runs}]
        body = {"ref": made["ref"], "version": model["version"], "ops": ops}
        return await client.post("/api/files/edit", json=body)

    assert (await save(f"+{'0' * 32}.png")).status_code == 404
    assert (await save(f"+{name}")).status_code == 200
    model = (await client.get("/api/files/model", params={"ref": made["ref"]})).json()
    (run,) = paragraphs(model)[0]["runs"][0]["held"]
    assert (run["width"], run["alt"]) == (120, "The gate")
    inside = {"ref": made["ref"], "name": run["image"]}
    assert (await client.get("/api/files/picture", params=inside)).content == shown.content

    for wrong in ("0" * 32 + ".png", "..%2Fdocs", "x"):
        assert (await client.get(f"/api/files/pictures/{wrong}")).status_code == 404
    other = await client.post("/api/files/pictures", files={"file": ("notes.png", b"notes")})
    assert (other.status_code, other.json()["error"]["code"]) == (422, "image_unreadable")


def test_typed_percentages_and_amounts_look_as_in_excel() -> None:
    data = Workbook(blank.sheet()).apply(
        [
            {"sheet": 0, "cell": "A1", "input": "25%"},
            {"sheet": 0, "cell": "B1", "input": "$12.50"},
            {"sheet": 0, "cell": "C1", "input": "$1,200"},
            {"sheet": 0, "cell": "D1", "input": "7"},
        ]
    )
    data = Workbook(data).apply([{"sheet": 0, "cell": "A2", "input": "5%"}])
    cells = {
        (r, c): (shown, style)
        for r, c, shown, _, style, *_ in Workbook(data).model()["sheets"][0]["cells"]
    }
    assert cells[(0, 0)] == ("25%", 1) and cells[(1, 0)] == ("5%", 1)
    assert cells[(0, 1)][0] == "$12.50" and cells[(0, 2)][0] == "$1,200"
    assert cells[(0, 3)] == ("7", 0)

"""The design of one of his decks, for new presentations (SPEC §F11): what's kept of it, which of
its layouts are used, and that it's his own again when he likes. Invented decks only."""

import re
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.errors import AppError
from app.files import blank_deck, deck_design
from app.files.blank_deck import Design, theme
from app.files.designs import SAMPLE, Designs
from app.files.slides import Deck
from app.office import outline, pptx
from tests.decks import made, shape
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_files import deck as handmade
from tests.test_office import ask
from tests.test_presentations import TALK, WHEN, layouts, part, said, slides
from tests.test_slide_listing import archive, changed, named

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
GREENS = {
    **{"dk2": "1E4D2B", "lt2": "EEF5EA", "accent1": "2F7D4F", "accent2": "C97B2A"},
    **{"accent3": "7A8B3C", "accent4": "B8A04A", "accent5": "4C6E8A", "accent6": "8A4C4C"},
    **{"hlink": "2F7D4F", "folHlink": "4C6E8A"},
}


def larch() -> bytes:
    """A deck of Larch and Sons with a design of its own and two slides, one with a number and a
    footer."""
    look = Design(theme("Larch", GREENS, "Georgia"), blank_deck.layouts(), blank_deck.master)
    data = blank_deck.deck("Fences 2026", look, datetime(2026, 3, 1, tzinfo=UTC))
    first, points = (named(data)[name] for name in ("Title Slide", "Title and Content"))
    # As somebody would who has numbers and a footer on all slides: from the layout's own places.
    foot = (
        shape((0.9, 6.9, 3, 0.4), "Larch and Sons", seat='<p:ph type="ftr" idx="11"/>')
        + '<p:sp><p:nvSpPr><p:cNvPr id="77" name="Number"/><p:cNvSpPr/><p:nvPr><p:ph type="sldNum" '
        'idx="12"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:fld '
        'id="{8D1F0B72-5C3E-4A19-8E47-92A6C4D3B502}" type="slidenum"><a:rPr lang="en-US"/>'
        "<a:t>2</a:t></a:fld></a:p></p:txBody></p:sp>"
    )
    said_ = {"s0p0": "Fences", "s+1p0": "What Avery sold", "s+1p1": "Larch", "s+2p0": "Casey"}
    data = Deck(data).apply(
        [
            {"op": "new_slide", "id": "+1", "layout": points},
            {"op": "new_slide", "id": "+2", "layout": first},
            *({"op": "set", "id": at, "runs": [{"text": one}]} for at, one in said_.items()),
        ]
    )
    name = next(one for one, xml in archive(data).items() if "What Avery sold" in xml)
    return changed(data, name, ("</p:spTree>", f"{foot}</p:spTree>"))


def test_a_deck_is_taken_without_what_it_says() -> None:
    data = larch()
    kept = deck_design.taken(data)
    # One slide with nothing on it but the foot that its slides have.
    [slide] = slides(kept)
    assert [one["placeholder"] for one in slide["shapes"]] == ["ftr", "sldNum"]
    assert "Larch and Sons" in str(slide)
    assert not [name for name, xml in archive(kept).items() if re.search("Avery|Casey", xml)]
    assert "2F7D4F" in part(kept, "ppt/theme/theme1.xml")
    # Cards and steps stand where its words do, in its colors.
    known = named(kept)
    assert {"Title and Content", "Key Points", "Three Cards", "Five Steps"} <= known.keys()
    cards = part(kept, known["Three Cards"])
    assert 'type="title"' in cards and "Content Placeholder" not in cards
    # Taken from what was taken it's the same once more.
    assert named(deck_design.taken(kept)) == known


def test_an_answer_is_written_into_the_design() -> None:
    kept = deck_design.taken(larch())
    data = pptx.build(TALK, "Water", WHEN, kept)
    all_ = slides(data)
    assert len(all_) == 8 and said(all_[0])[0] == "Saving Water in the Garden"
    assert layouts(data)[:4] == ["Title Slide", "Key Points", "Three Cards", "Four Steps"]
    assert all_[0]["major"] == "Georgia"
    # Its foot is on all slides but the first, each with its own number.
    foot = [
        "".join(run["text"] for run in shape_["paragraphs"][0]["runs"])
        for shape_ in all_[3]["shapes"]
        if shape_.get("placeholder") in ("ftr", "sldNum")
    ]
    assert foot == ["Larch and Sons", "4"]
    assert not [one for one in all_[0]["shapes"] if one.get("placeholder") == "sldNum"]
    assert "<dc:title>Water</dc:title>" in part(data, "docProps/core.xml")
    # Its cards are the pale green of the theme.
    grounds = {one.get("fill") for one in all_[2]["shapes"] if one.get("fixed")}
    assert "#EEF5EA" in grounds
    # The same answer is the same file.
    assert pptx.build(TALK, "Water", WHEN, kept) == data


def test_a_blank_one_has_its_first_layout() -> None:
    kept = deck_design.taken(larch())
    data = deck_design.begun(kept, "Fences 2027", WHEN)
    [slide] = slides(data)
    assert [one["placeholder"] for one in slide["shapes"]] == ["ctrTitle", "subTitle"]
    assert layouts(data) == ["Title Slide"] and not said(slide)[0]
    assert "<dc:title>Fences 2027</dc:title>" in part(data, "docProps/core.xml")


def renamed(data: bytes, *names: tuple[str, str, str]) -> bytes:
    """Layouts as somebody made them: with a name, and no type that PowerPoint knows."""
    for name, kind, now in names:
        data = changed(data, named(data)[name], (f'name="{name}"', f'name="{now}"'))
        data = changed(data, named(data)[now], (f' type="{kind}"', ""))
    return data


def test_layouts_are_known_by_their_names_or_their_room() -> None:
    data = renamed(
        larch(),
        ("Title Slide", "title", "Larch cover"),
        ("Title and Content", "obj", "Larch wide"),
        ("Section Header", "secHead", "Divider"),
    )
    made_ = pptx.build(TALK, "Water", WHEN, deck_design.taken(data))
    found = layouts(made_)
    assert found[0] == "Larch cover" and "Three Cards" in found
    assert found[5] == "Divider"  # "Next steps" has nothing under it.
    # Its table is where there's most room: two halves have less, and so has a caption.
    assert found[4] == "Larch wide"


def test_a_place_is_as_large_as_the_slides_have_it() -> None:
    """Some templates have a line's height for the words, which grows as somebody types."""
    data = larch()
    name = named(data)["Title and Content"]
    line = '<p:spPr><a:xfrm><a:off x="838200" y="1825625"/><a:ext cx="10515600" cy="400000"/>'
    seat = '<p:ph idx="1"/></p:nvPr></p:nvSpPr>'
    data = changed(data, name, (f"{seat}<p:spPr>", f"{seat}{line}</a:xfrm>"))
    assert "Three Cards" not in named(deck_design.taken(data))  # There's no room for them.
    data = Deck(data).apply([{"op": "put_thing", "id": "s1o3", "box": [66, 143.75, 828, 330]}])
    kept = deck_design.taken(data)
    assert "Three Cards" in named(kept)
    assert f'cy="{330 * 12700}"' in part(kept, name)


def test_a_dark_deck_has_dark_cards() -> None:
    dark = blank_deck.mapping().replace(
        'bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2"', 'bg1="dk1" tx1="lt1" bg2="dk2" tx2="lt2"'
    )
    data = changed(larch(), "ppt/slideMasters/slideMaster1.xml", (blank_deck.mapping(), dark))
    found = slides(pptx.build(TALK, "Water", WHEN, deck_design.taken(data)))[2]
    assert found["background"] == "#000000"
    [ground] = {one["fill"] for one in found["shapes"] if one.get("fixed") and one["fill"]}
    level = int(ground[1:3], 16) + int(ground[3:5], 16) + int(ground[5:7], 16)
    assert 60 < level < 300
    for one in found["shapes"]:
        for paragraph in one["paragraphs"]:
            tone = paragraph["color"]
            assert int(tone[1:3], 16) + int(tone[3:5], 16) > 150, one


def test_what_has_no_place_for_words_is_no_design(tmp_path: Any) -> None:
    designs = Designs(tmp_path / "design")
    with pytest.raises(AppError, match="no layout with a title"):
        designs.take("Any", made("", ""))
    assert designs.told() is None and designs.data() is None and designs.blank("New") is None
    said_ = designs.take("Fences", larch())
    assert said_["name"] == "Fences" and designs.told() == said_
    assert len(slides(designs.sample())) == len(outline.pages(SAMPLE, ""))
    # One that can't be used leaves the one there is.
    with pytest.raises(AppError):
        designs.take("Any", made("", ""))
    assert designs.told() == said_
    designs.drop()
    designs.drop()
    assert designs.told() is None


async def test_new_presentations_have_his_design(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    upload = await client.post("/api/docs/upload", files={"file": ("Fences v6.2.pptx", larch())})
    ref = upload.json()["ref"]
    assert (await client.get("/api/files/design")).json() == {"design": None}
    assert (await client.get("/api/files/model", params={"ref": "design"})).status_code == 404
    run = await finish(app, await ask(client, f"#planner:{TALK}\nMake a presentation of this."))
    answer = {"ref": f"answer:{run.message.id}:pptx"}
    plain = (await client.get("/api/files/model", params=answer)).json()

    taken = await client.put("/api/files/design", json={"ref": ref})
    assert taken.status_code == 200 and taken.json()["name"] == "Fences v6.2"
    assert (await client.get("/api/files/design")).json()["design"] == taken.json()
    fresh = (await client.post("/api/docs", json={"kind": "slides", "name": ""})).json()
    assert fresh["name"] == "Untitled presentation.pptx"
    model = (await client.get("/api/files/model", params={"ref": fresh["ref"]})).json()
    assert model["slides"][0]["major"] == "Georgia" and len(model["slides"]) == 1
    # What was written in a chat has it too, in the reader and as a download.
    model = (await client.get("/api/files/model", params=answer)).json()
    assert model["slides"][0]["major"] == "Georgia" and model["version"] != plain["version"]
    download = await client.get(f"/api/messages/{run.message.id}/download?format=pptx")
    assert slides(download.content)[0]["major"] == "Georgia"

    # It can be looked at, and isn't changed.
    model = (await client.get("/api/files/model", params={"ref": "design"})).json()
    assert model["file"]["name"] == "Fences v6.2.pptx" and not model["file"]["editable"]
    title = model["slides"][0]["shapes"][0]["paragraphs"][0]["id"]
    change = {"op": "set", "id": title, "runs": [{"text": "Rain"}]}
    body = {"ref": "design", "version": model["version"], "ops": [change]}
    assert (await client.post("/api/files/edit", json=body)).status_code == 422
    assert (await client.put("/api/files/design", json={"ref": "design"})).status_code == 422
    kept = (await client.post("/api/docs/copy", json={"ref": "design"})).json()
    assert kept["name"] == "Fences v6.2.pptx"

    # Something else leaves it as it is; without it all is as before.
    word = (await client.post("/api/docs", json={"kind": "word", "name": ""})).json()
    refused = await client.put("/api/files/design", json={"ref": word["ref"]})
    assert refused.status_code == 422 and "presentation" in refused.json()["error"]["message"]
    bare = await client.post("/api/docs/upload", files={"file": ("bare.pptx", handmade())})
    refused = await client.put("/api/files/design", json={"ref": bare.json()["ref"]})
    assert refused.status_code == 422 and "no layout" in refused.json()["error"]["message"]
    assert (await client.get("/api/files/design")).json()["design"]["name"] == "Fences v6.2"
    assert (await client.delete("/api/files/design")).status_code == 204
    assert (await client.get("/api/files/design")).json() == {"design": None}
    model = (await client.get("/api/files/model", params=answer)).json()
    assert model["version"] == plain["version"]

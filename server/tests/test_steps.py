"""Steps on pictures and PDFs (SPEC §F28): how they're kept, what comes of them, and how they're
looked at, kept and taken back. Done by small stand-ins for the real programs (programs.py), or by
those themselves where `CRAFT_PROGRAMS` names their folder."""

import io
import os
import struct
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Text

from app.agent.craft_tools import EditPdfArgs, EditPictureArgs
from app.craft.apps import Craft
from app.craft.tool import Tools
from app.edits import making, pages, photo
from app.edits.pages import PageStep
from app.edits.photo import PictureStep
from app.edits.service import Page, page_of
from app.errors import AppError
from app.files.service import Opened, mime_of
from tests.programs import leaf, put_programs
from tests.test_agent import model_calls
from tests.test_chat import chat_app as chat_app
from tests.test_edits import ask, attach, do, drafts, results

Client = tuple[FastAPI, httpx.AsyncClient, FastAPI]
SKY, GRASS, ROOF = (120, 170, 220), (90, 150, 80), (200, 60, 50)


def garden(width: int = 1200, height: int = 800, ending: str = ".jpg", **more: Any) -> bytes:
    """An invented photo: sky, grass, and a red shed on the right."""
    image = Image.new("RGB", (width, height), SKY)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, height * 0.6, width, height), fill=GRASS)
    pen.rectangle((width * 0.7, height * 0.4, width * 0.9, height * 0.7), fill=ROOF)
    out = io.BytesIO()
    image.save(out, photo.KINDS[ending], quality=95, **more)
    return out.getvalue()


@pytest.fixture
def tools(tmp_path: Path) -> Tools:
    real = os.environ.get("CRAFT_PROGRAMS")
    return Tools(Craft(Path(real) if real else put_programs(tmp_path / "craft")))


@pytest.fixture
def app(chat_app: Client, tools: Tools) -> Client:  # noqa: F811
    """With the programs there, and a model that sees."""
    chat_app[0].state.edits.tools.craft = tools.craft
    chat_app[2].state.seeing.add("fake-tools")
    return chat_app


def pictured(data: bytes, name: str = "Garden.jpg") -> Page:
    return page_of(Opened("doc:1", name, mime_of(name), data, False, None))


def drafted(page: Page, tools: Tools, *steps: dict[str, Any], **more: Any) -> making.Tried:
    kind = PictureStep if page.kind == "image" else PageStep
    return making.draft(page, [kind(**step) for step in steps], more.get("known", []), 1, tools)


def near(image: Image.Image, at: tuple[int, int], wanted: tuple[int, ...], by: int = 25) -> bool:
    found = image.convert("RGB").getpixel(at)
    assert isinstance(found, tuple)
    return all(abs(a - b) <= by for a, b in zip(found, wanted, strict=True))


def red(image: Image.Image, at: tuple[int, int]) -> bool:
    """The shed, whatever was done to the light."""
    found = image.convert("RGB").getpixel(at)
    assert isinstance(found, tuple)
    return found[0] > 150 and found[0] > 2 * max(found[1:])


def opened(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def words(data: bytes) -> list[str]:
    return [(page.extract_text() or "").strip() for page in PdfReader(io.BytesIO(data)).pages]


# Pictures ----------------------------------------------------------------------------------------


def test_places_are_kept_by_where_they_are_in_the_picture(tools: Tools) -> None:
    page = pictured(garden())
    # The shed, cropped to, and then a place in what's left: the middle of it.
    first = drafted(
        page, tools, {"action": "crop", "box": [700, 400, 900, 700], "what": "the shed"}
    )
    (crop,) = first.changes
    assert crop["box"] == [0.7, 0.4, 0.9, 0.7] and first.done
    assert (first.done.about["width"], first.done.about["height"]) == (240, 240)
    assert first.shown[0].text == "Crop to the shed: 240 × 240 pixels"
    second = drafted(
        page,
        tools,
        {"action": "hide", "box": [250, 250, 750, 750], "what": "the door"},
        {"action": "rotate", "degrees": 90},
        known=first.changes,
    )
    assert second.changes[1]["box"] == [0.75, 0.475, 0.85, 0.625]
    assert second.done and [one.text for one in second.shown] == [
        "Crop to the shed: 240 × 240 pixels",
        "Black out the door",
        "Turn to the right",
    ]
    image = opened(second.done.data)
    assert near(image, (120, 120), (0, 0, 0)) and near(image, (20, 20), ROOF)
    # Without the crop, what's blacked out is still the door.
    whole = opened(making.make(page, second.changes[1:], tools).data)
    assert whole.size == (800, 1200)
    assert near(whole, (800 - 440, 960), (0, 0, 0)) and near(whole, (700, 100), SKY)


def test_a_picture_is_turned_and_straightened_without_empty_corners(tools: Tools) -> None:
    page = pictured(garden())
    done = drafted(page, tools, {"action": "rotate", "degrees": -4}).done
    assert done
    image = opened(done.data)
    assert image.width < 1200 and abs(image.width / image.height - 1.5) < 0.01
    for corner in ((2, 2), (image.width - 3, 2)):
        assert near(image, corner, SKY)
    assert near(image, (2, image.height - 3), GRASS)
    mirrored = drafted(page, tools, {"action": "mirror"}, {"action": "crop", "shape": "square"})
    assert mirrored.done and opened(mirrored.done.data).size == (800, 800)
    assert mirrored.shown[1].text == "Crop (square): 800 × 800 pixels"


def lake(turn: float) -> bytes:
    """An invented shore, crooked by so many degrees."""
    image = Image.new("RGB", (1400, 1100), SKY)
    pen = ImageDraw.Draw(image)
    pen.polygon([(0, 600), (300, 430), (560, 560), (900, 390), (1400, 600)], fill=GRASS)
    pen.rectangle((0, 600, 1400, 1100), fill=(40, 90, 130))
    image = image.rotate(-turn, Image.Resampling.BICUBIC).crop((200, 200, 1200, 900))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    return out.getvalue()


@pytest.mark.parametrize("turn", [5.0, -3.0, 1.5])
def test_a_crooked_horizon_is_measured(tools: Tools, turn: float) -> None:
    page = pictured(lake(turn))
    tried = drafted(page, tools, {"action": "straighten"})
    (change,) = tried.changes
    assert change["action"] == "rotate" and abs(change["degrees"] + turn) <= 0.3
    assert tried.done
    level = photo.tilt(opened(tried.done.data))
    assert level is not None and abs(level) <= 0.3
    again = drafted(page, tools, {"action": "straighten"}, known=tried.changes)
    assert again.problems == ["straighten: its lines are level already"]


def test_what_cannot_be_measured_goes_by_eye(tools: Tools) -> None:
    noise = Image.effect_noise((600, 400), 60).convert("RGB")
    out = io.BytesIO()
    noise.save(out, "JPEG")
    page = pictured(out.getvalue())
    assert drafted(page, tools, {"action": "straighten"}).problems == [
        "straighten: there's no clear line to go by: rotate it by some degrees instead"
    ]
    by_eye = drafted(page, tools, {"action": "straighten", "degrees": -2})
    assert by_eye.changes[0]["degrees"] == -2


def test_what_a_picture_cannot_do_is_said(tools: Tools) -> None:
    page = pictured(garden())
    tried = drafted(
        page,
        tools,
        {"action": "crop"},
        {"action": "crop", "box": [500, 500, 501, 900]},
        {"action": "crop", "shape": "roundish"},
        {"action": "hide"},
        {"action": "light"},
        {"action": "light", "color": "vivid"},
        {"action": "write"},
        {"action": "rotate", "degrees": 360},
        {"action": "resize"},
        {"action": "cut_out", "color": "blurple"},
    )
    assert tried.done is None and not tried.changes
    assert tried.problems == [
        "crop: crop needs the box that stays, a shape, or both",
        "crop: the box [500, 500, 501, 900] has no room in it",
        'crop: "roundish" isn\'t a shape: say "square" or "4:3"',
        "hide: hide needs the box it's about",
        "light: light needs auto, or how much brighter, warmer and so on",
        'light: color is how strong the colors are, from -100 to 100, not "vivid"',
        "write: write needs the text",
        "rotate: rotate needs degrees, clockwise",
        "resize: resize needs a width or a height in pixels",
        'cut_out: there\'s no color "blurple": say "white" or "#f2efe8"',
    ]


def remembered(tucked_in: bytes) -> bytes:
    """What a phone writes into a photo: who made it, which way is up, where it was taken, and a
    small copy of it."""
    about = Image.Exif()
    about[0x010F], about[0x0112] = "Larch Phones", 6  # Taken with the phone upright.
    about[photo.GPS] = {1: "N", 2: (39.0, 44.0, 21.0)}
    raw = bytearray(about.tobytes().removeprefix(b"Exif\0\0"))
    order = "<" if raw[:2] == b"II" else ">"
    (first,) = struct.unpack_from(f"{order}L", raw, 4)
    (count,) = struct.unpack_from(f"{order}H", raw, first)
    at = len(raw)
    struct.pack_into(f"{order}L", raw, first + 2 + 12 * count, at)  # A second list follows here.
    raw += struct.pack(f"{order}H", 3) + struct.pack(f"{order}HHLHH", 0x103, 3, 1, 6, 0)
    for tag, value in ((0x201, at + 42), (0x202, len(tucked_in))):
        raw += struct.pack(f"{order}HHLL", tag, 4, 1, value)
    return b"Exif\0\0" + bytes(raw) + bytes(4) + tucked_in


def test_what_a_phone_keeps_beside_a_photo(tools: Tools) -> None:
    """Which way is up is done to the picture itself, its colors stay what they are, and the small
    copy of it that's tucked in doesn't outlive what was blacked out."""
    profile, tucked_in = b"colors of this phone", garden(160, 107)
    data = garden(exif=remembered(tucked_in), icc_profile=profile)
    assert tucked_in in data and photo.GPS in opened(data).getexif()
    page = pictured(data)
    assert page.size == (800, 1200)
    box = [0, 0, 1000, 200]
    for hiding in ({"action": "hide"}, {"action": "blur"}):
        done = drafted(page, tools, {**hiding, "box": box}).done
        assert done and done.about["note"] == photo.UNPLACED
        image = opened(done.data)
        assert image.size == (800, 1200) and tucked_in not in done.data
        assert near(image, (400, 100), (0, 0, 0)) or hiding["action"] == "blur"
        assert dict(image.getexif()) == {0x010F: "Larch Phones"}
        assert image.info["icc_profile"] == profile
    # Where it was taken stays with a photo that's only made nicer.
    for other in ({"action": "sharpen"}, {"action": "blur"}, {"action": "crop", "box": box}):
        done = drafted(page, tools, other).done
        assert done and not done.about["note"] and tucked_in not in done.data
        places = opened(done.data).getexif().get_ifd(photo.GPS)
        assert places[2] == (39.0, 44.0, 21.0)


def test_the_file_is_what_was_asked_for(tools: Tools) -> None:
    page = pictured(garden(), "Garden.JPG")
    small = drafted(
        page,
        tools,
        {"action": "resize", "width": 600},
        {"action": "format", "format": "webp", "megabytes": 0.01},
    )
    assert small.done and small.done.name == "Garden.webp" and len(small.done.data) <= 10_000
    assert [one.text for one in small.shown] == [
        "Make it 600 pixels wide",
        "Save it as WEBP, at most 0.01 MB",
    ]
    # It stays the kind it was. Without its background it can't be a JPG.
    same = drafted(page, tools, {"action": "black_and_white"}).done
    assert same and same.name == "Garden.JPG" and opened(same.data).format == "JPEG"
    assert same.about["still"] and small.done.about["still"]
    clear = drafted(page, tools, {"action": "cut_out"}).done
    assert clear and clear.name == "Garden.png"
    assert opened(clear.data).getchannel("A").getextrema()[0] == 0
    white = drafted(page, tools, {"action": "cut_out", "color": "white"}).done
    assert white and white.name == "Garden.JPG"


def test_words_are_written_where_they_fit(tools: Tools) -> None:
    page = pictured(garden())
    done = drafted(page, tools, {"action": "write", "text": "Open garden\nSunday", "at": "top"})
    assert done.done and done.shown[0].text == "Write “Open garden\nSunday”, top"
    image = opened(done.done.data).convert("RGB")
    spots = [(x, y) for x in range(0, 1200, 3) for y in (60, 70, 130)]
    assert sum(near(image, spot, (255, 255, 255), 12) for spot in spots) > 40
    assert near(image, (20, 780), GRASS, 6)
    odd = drafted(page, tools, {"action": "write", "text": "Öffnet um 9 – für alle 🌻"})
    assert odd.problems == ["write: there are no letters here for 🌻: leave that out"]


def test_slips_of_a_small_model_are_put_right() -> None:
    """One step without its list, numbers and lists as words, words for nothing, and things that
    aren't asked for."""
    flat = EditPictureArgs.model_validate(
        {
            "action": "crop",
            "box": "[0, 250, 1000, 1000]",
            "degrees": "-3",
            "way": "false",
            "mirrors": "false",
            "height": "",
            "file": "a.jpg",
            "start_over": "false",
        }
    )
    (step,) = flat.steps
    assert (step.action, step.box, step.degrees, step.way) == ("crop", [0, 250, 1000, 1000], -3, "")
    assert (flat.file, flat.start_over) == ("a.jpg", False)
    added = EditPdfArgs.model_validate({"action": "add", "file": "b.pdf", "name": "Both"})
    assert (added.steps[0].file, added.file, added.name) == ("b.pdf", "", "Both")
    text = EditPdfArgs.model_validate(
        {"steps": '[{"action": "delete", "pages": 3}]'.replace("3", '"3"')}
    )
    assert text.steps[0].pages == "3"


# PDFs --------------------------------------------------------------------------------------------

LETTER = ["Repairs at the tool library", "Call Avery Birch at 555-0142", "Paid $420 on March 3"]
PAGES = [LETTER, ["Shelf plan", "Avery counts the shelves"], ["Blank on purpose"], ["Map"]]


def booked(data: bytes | None = None, name: str = "Repairs.pdf") -> Page:
    data = data or leaf(*PAGES)
    return page_of(Opened("doc:2", name, mime_of(name), data, False, None))


def test_pages_come_go_and_move(tools: Tools) -> None:
    page = booked()
    tried = drafted(
        page,
        tools,
        {"action": "delete", "pages": "3"},
        {"action": "move", "pages": "last", "after": "0"},
        {"action": "rotate", "pages": "1", "degrees": 90},
    )
    assert tried.done and [one.text for one in tried.shown] == [
        "Delete page 3",
        "Move page 4 to the front",
        "Turn page 1 to the right",
    ]
    assert [text.split("\n")[0] for text in words(tried.done.data)] == [
        "Map",
        "Repairs at the tool library",
        "Shelf plan",
    ]
    assert [p.rotation for p in PdfReader(io.BytesIO(tried.done.data)).pages] == [0, 90, 0]
    assert tried.done.about["count"] == 3
    assert tried.done.about["pages"] == [{"n": 1, "was": 4}, {"n": 2, "was": 1}]
    # Later steps go by the numbers it has now. Any of them can be left out.
    more = drafted(
        page,
        tools,
        {"action": "keep", "pages": "2-3"},
        {"action": "delete", "pages": "9"},
        {"action": "delete", "pages": "1-3"},
        known=tried.changes,
    )
    assert more.shown[3].text == "Keep only pages 2 and 3"
    assert more.problems == [
        'delete: there\'s no page "9": it has 3 pages',
        "delete: that would leave no page",
    ]
    left = [one for one in more.changes if one["action"] != "delete"]
    done = making.make(page, left, tools)
    assert [text.split("\n")[0] for text in words(done.data)] == [
        "Repairs at the tool library",
        "Shelf plan",
    ]


def test_what_is_blacked_out_cannot_be_read_any_more(tools: Tools) -> None:
    page = booked()
    tried = drafted(
        page,
        tools,
        {"action": "black_out", "find": ["Avery", "Nobody here"], "sorts": ["phone", "iban"]},
        {"action": "replace", "find": ["Shelf plan"], "text": "Plan for the shelves"},
        {"action": "black_out", "find": ["Not in it"]},
        {"action": "black_out", "pages": "4", "box": [0, 0, 1000, 300], "what": "the heading"},
    )
    assert tried.problems == [
        'black_out: "Nobody here" isn\'t in the file as text',
        "black_out: no account numbers (IBAN) were found",
        'black_out: "Not in it" isn\'t in the file as text',
    ]
    assert [one.text for one in tried.shown] == [
        "Black out “Avery”, phone numbers (3 places)",
        "Replace “Shelf plan” with “Plan for the shelves” (1 place)",
        "Black out the heading on page 4 (1 place)",
    ]
    assert tried.done
    text = "\n".join(words(tried.done.data))
    for gone in ("Avery", "555-0142", "Map", "Shelf plan"):
        assert gone not in text
    assert "Birch" in text and "Plan for the shelves" in text
    assert b"Avery" not in tried.done.data
    assert [one["n"] for one in tried.done.about["pages"]] == [1, 2, 4]


def test_what_is_left_of_a_name_is_said(tools: Tools) -> None:
    tried = drafted(booked(), tools, {"action": "black_out", "find": ["Avery Birch"]})
    assert tried.left == ["page 2: “Avery counts the shelves”"]
    both = {"action": "black_out", "find": ["Avery Birch", "Avery"]}
    assert drafted(booked(), tools, both).left == []


def test_nor_anywhere_else_in_the_file(tools: Tools) -> None:
    """A name can stand in a bookmark, a comment, what's attached and what the file is called."""
    made = PdfWriter(clone_from=io.BytesIO(leaf(*PAGES)))
    made.add_outline_item(title="Avery's repairs", page_number=0)
    made.add_annotation(1, Text(text="Ask Avery about it", rect=(50, 550, 200, 650)))
    made.add_attachment("avery.txt", b"About Avery")
    made.add_metadata({"/Title": "Avery's file", "/Author": "Blake"})
    out = io.BytesIO()
    made.write(out)
    page = booked(out.getvalue())
    tried = drafted(page, tools, {"action": "black_out", "find": ["Avery"]})
    assert tried.done and tried.shown[0].text == (
        "Black out “Avery” (2 places), without its bookmarks, comments and attachments, which say "
        "it too"
    )
    left = PdfReader(io.BytesIO(tried.done.data))
    assert not left.outline and not left.attachments and left.metadata
    assert (left.metadata.author, left.metadata.title) == ("Blake", None)
    assert b"Avery" not in tried.done.data and b"avery" not in tried.done.data


def test_files_are_put_together(tools: Tools) -> None:
    page = booked()
    other = pages.Along("doc:3", "Shed.jpg", "v", 1, garden(), True)
    more = pages.Along("doc:4", "Rules.pdf", "v", 3, leaf(["One"], ["Two"], ["Three"]))
    page.names = {"Shed.jpg": other, "rules": more}
    assert page.book
    page.book.along = {other.ref: other, more.ref: more}
    tried = drafted(
        page,
        tools,
        {"action": "add", "file": "rules", "pages": "2-3", "after": "1"},
        {"action": "add", "file": "Shed.jpg"},
        {"action": "add", "file": "nothing"},
        {"action": "number"},
    )
    assert tried.problems == ["add: add needs the name of the other file"]
    assert tried.done and [one.text for one in tried.shown] == [
        "Add “Rules.pdf” (pages 2 and 3) behind page 1",
        "Add “Shed.jpg” at the end",
        "Number the pages, bottom",
    ]
    first = [text.split("\n")[0] for text in words(tried.done.data)]
    assert first[:5] == [
        "Repairs at the tool library",
        "Two",
        "Three",
        "Shelf plan",
        LETTER and "Blank on purpose",
    ]
    assert len(first) == 7
    assert [one["was"] for one in tried.done.about["pages"]] == [1, None, None, 2, 3, 4, None]


def test_pictures_become_a_pdf(tools: Tools) -> None:
    opened_ = Opened("attachment:1", "Front.jpg", "image/jpeg", garden(), False, None)
    page = page_of(opened_, "pdf")
    assert (page.kind, page.name) == ("pdf", "Front.pdf")
    alone = drafted(page, tools)
    assert alone.done and [one.text for one in alone.shown] == ["Add “Front.jpg”"]
    assert alone.done.name == "Front.pdf" and alone.done.about["count"] == 1
    back = pages.Along("attachment:2", "Back.png", "v", 1, garden(600, 900, ".png"), True)
    page.names = {"Back.png": back}
    assert page.book
    page.book.along[back.ref] = back
    page.title = "The shed"
    both = drafted(
        page,
        tools,
        {"action": "add", "file": "Back.png"},
        {"action": "rotate", "pages": "1", "degrees": 180},
    )
    assert both.done and both.done.name == "The shed.pdf" and both.done.about["count"] == 2
    sizes = [
        (p.mediabox.width, p.mediabox.height) for p in PdfReader(io.BytesIO(both.done.data)).pages
    ]
    assert sizes == [(792, 612), (612, 792)]
    with pytest.raises(AppError, match="no page"):
        making.make(page, [], tools)


# In a chat ---------------------------------------------------------------------------------------


def pictures(fake: FastAPI) -> list[Image.Image]:
    """What the model was shown by its tools, in the latest answer."""
    import base64

    said = [m for m in model_calls(fake)[-1]["messages"] if m["role"] == "tool"]
    return [opened(base64.b64decode(one)) for m in said for one in m.get("images") or []]


async def content(client: httpx.AsyncClient, ref: str) -> bytes:
    response = await client.get(f"/api/files/content?ref={ref}")
    assert response.status_code == 200, response.text
    return response.content


async def post(client: httpx.AsyncClient, draft: dict[str, Any], what: str, **body: Any) -> Any:
    return await client.post(f"/api/edits/{draft['id']}/{what}", json=body)


async def test_a_photo_is_edited_looked_at_kept_and_taken_back(app: Client) -> None:
    server, client, fake = app
    attachment = await attach(client, "Garden.jpg", garden())
    ref = f"attachment:{attachment}"
    message = await ask(
        server,
        client,
        "Make it nicer, square, and hide the shed's door.\n"
        + do(
            "edit_picture",
            steps=[{"action": "light", "auto": True}, {"action": "crop", "shape": "square"}],
        )
        + do(
            "edit_picture",
            steps=[{"action": "hide", "box": [800, 500, 950, 700], "what": "the door"}],
        )
        + "#say Square now, with the door blacked out.",
        attachment_ids=[attachment],
    )
    assert message.status == "complete", message.error
    assert [(s.tool, s.label, s.status, s.result) for s in message.agent.steps] == [
        ("edit_picture", "Edited a picture", "done", "2 steps to review"),
        ("edit_picture", "Edited a picture", "done", "3 steps to review"),
    ]
    assert message.agent.tools == [
        "look_at_file",
        "edit_picture",
        "edit_pdf",
        "calculate",
        "current_time",
    ]
    told = results(fake)
    assert "2. Crop (square): 800 × 800 pixels" in told[0] and '"Garden.jpg": 800 × 800' in told[0]
    # It sees what came of it, small.
    first, second = pictures(fake)
    assert first.size == (800, 800) and near(second, (700, 480), (0, 0, 0))

    (draft,) = await drafts(client, message)
    assert (draft["kind"], draft["status"], draft["ref"]) == ("image", "pending", ref)
    assert [one["text"] for one in draft["changes"]] == [
        "Light and color by itself",
        "Crop (square): 800 × 800 pixels",
        "Black out the door",
    ]
    made = draft["result"]
    assert (made["width"], made["height"], made["same"], draft["owned"]) == (800, 800, True, False)
    assert near(opened(await content(client, made["ref"])), (700, 480), (0, 0, 0))
    info = (await client.get(f"/api/files/info?ref={made['ref']}")).json()
    assert (info["name"], info["kind"], info["editable"]) == ("Garden.jpg", "image", False)
    small = await client.get(f"/api/files/look?ref={made['ref']}&wide=200")
    assert (
        opened(small.content).size == (200, 200) and "immutable" in small.headers["cache-control"]
    )
    # It only waits under its answer: a photo in a chat isn't one of his files.
    assert not (await client.get("/api/inbox")).json()["items"]
    assert not (await client.get(f"/api/files/info?ref={ref}")).json()["edited"]

    # Without the black place, and then kept as a file of its own.
    other = (await post(client, draft, "result", keep=[1, 2])).json()
    assert other["ref"] != made["ref"]
    assert red(opened(await content(client, other["ref"])), (700, 480))
    whole = (await post(client, draft, "result", keep=[1, 2, 3])).json()
    assert whole["ref"] == made["ref"]
    kept = (await post(client, draft, "apply", keep=[1, 2], new_file=True)).json()
    assert kept["status"] == "applied" and kept["undoable"] and kept["made"].startswith("doc:")
    assert [one["applied"] for one in kept["changes"]] == [True, True, False]
    (doc,) = (await client.get("/api/docs")).json()
    assert (
        (doc["name"], doc["ref"]) == (kept["made_name"], kept["made"]) == ("Garden.jpg", doc["ref"])
    )
    assert red(opened(await content(client, doc["ref"])), (700, 480))

    # "A bit darker": that's about the file that was kept.
    again = await ask(
        server,
        client,
        "A bit darker.\n"
        + do("edit_picture", steps=[{"action": "light", "brightness": -30}])
        + "#say Darker.",
        chat=message.chat_id,
        parent_id=message.id,
    )
    before = "\n".join(str(m["content"]) for m in model_calls(fake)[-1]["messages"])
    assert 'drafted here for "Garden.jpg", kept by the user as a new file: Light' in before
    assert "[Garden.jpg, 1200 × 800 pixels]\nMake it nicer" in before
    (later,) = await drafts(client, again)
    assert (later["ref"], later["owned"]) == (kept["made"], True)
    assert [one["text"] for one in later["changes"]] == ["Darker (-30)"]
    assert later["result"]["width"] == 800
    assert not (await drafts(client, message))[0]["went_on"]  # What he kept is settled.

    back = (await post(client, draft, "undo")).json()
    assert (back["status"], back["made"]) == ("pending", "")
    assert not (await client.get("/api/docs")).json()


async def test_a_photo_in_files_changes_in_place(app: Client) -> None:
    server, client, fake = app
    doc = (await client.post("/api/docs/upload", files={"file": ("Shed.jpg", garden())})).json()
    item = (await client.post("/api/attachments/from", json={"ref": doc["ref"]})).json()
    message = await ask(
        server,
        client,
        "Turn it.\n"
        + do("edit_picture", steps=[{"action": "rotate", "degrees": 90}])
        + "#say Turned.",
        attachment_ids=[item["id"]],
    )
    (draft,) = await drafts(client, message)
    assert draft["owned"] and draft["ref"] == doc["ref"]
    assert [i["text"] for i in (await client.get("/api/inbox")).json()["items"]] == ["Shed.jpg"]
    done = (await post(client, draft, "apply", keep=[1])).json()
    assert done["status"] == "applied" and not done["made"]
    assert opened(await content(client, doc["ref"])).size == (800, 1200)
    # From now on the chat sees it as it is.
    await ask(server, client, "And now?\n#say Fine.", chat=message.chat_id, parent_id=message.id)
    import base64

    sent = [one for m in model_calls(fake)[-1]["messages"] for one in m.get("images") or []]
    assert opened(base64.b64decode(sent[0])).size == (800, 1200)
    await post(client, draft, "undo")
    assert opened(await content(client, doc["ref"])).size == (1200, 800)
    # A copy of it has a name of its own.
    copied = (await post(client, draft, "apply", keep=[1], new_file=True)).json()
    names = {one["ref"]: one["name"] for one in (await client.get("/api/docs")).json()}
    assert names[copied["made"]] == "Shed 2.jpg" and names[doc["ref"]] == "Shed.jpg"
    # Changed in the meantime, the copy isn't thrown away with the undo.
    doc = await server.state.files.open(copied["made"])
    await server.state.files.save(doc, garden(300, 200), over=True)
    late = await post(client, draft, "undo")
    assert late.status_code == 409 and "Shed 2.jpg was changed" in late.json()["error"]["message"]


async def test_a_phones_photo_is_kept_whole(app: Client) -> None:
    server, client, fake = app
    about = Image.Exif()
    about[0x010F], about[0x0112] = "Larch Phones", 6
    photo_ = garden(3000, 2000, exif=about.tobytes())
    attachment = await attach(client, "IMG_0142.JPG", photo_)
    item = (await client.get(f"/api/attachments/{attachment}/info")).json()
    assert (item["filename"], item["mime_type"], item["bytes"]) == (
        "IMG_0142.JPG",
        "image/jpeg",
        len(photo_),
    )
    # A model gets a small one, upright, and nothing of what the phone wrote beside it.
    sent = opened((await client.get(f"/api/attachments/{attachment}")).content)
    assert sent.size == (1365, 2048) and not dict(sent.getexif())
    assert await content(client, f"attachment:{attachment}") == photo_
    message = await ask(
        server,
        client,
        "Smaller.\n"
        + do("edit_picture", steps=[{"action": "crop", "shape": "square"}])
        + "#say So.",
        attachment_ids=[attachment],
    )
    (draft,) = await drafts(client, message)
    assert (draft["result"]["width"], draft["result"]["name"]) == (2000, "IMG_0142.JPG")
    folder = server.state.config.data_dir / "attachments"
    assert len(list(folder.glob(f"{attachment}.*"))) == 2
    await client.delete(f"/api/chats/{message.chat_id}")
    assert not list(folder.glob(f"{attachment}.*"))
    # A screenshot without anything beside it goes as it is, and one with holes stays a PNG.
    plain = garden(800, 500, ".png")
    small = await attach(client, "Screen.png", plain)
    assert (await client.get(f"/api/attachments/{small}")).content == plain
    clear = Image.new("RGBA", (3000, 300), (0, 0, 0, 0))
    out = io.BytesIO()
    clear.save(out, "PNG")
    holes = await attach(client, "Logo.png", out.getvalue())
    shown = opened((await client.get(f"/api/attachments/{holes}")).content)
    assert (shown.format, shown.mode, shown.size) == ("PNG", "RGBA", (2048, 205))


async def test_a_pdf_that_changed_is_read_again(app: Client) -> None:
    server, client, fake = app
    doc = (
        await client.post("/api/docs/upload", files={"file": ("Repairs.pdf", leaf(*PAGES))})
    ).json()
    item = (await client.post("/api/attachments/from", json={"ref": doc["ref"]})).json()
    message = await ask(
        server,
        client,
        "Only the plan.\n"
        + do("edit_pdf", steps=[{"action": "keep", "pages": "2"}])
        + "#say Kept.",
        attachment_ids=[item["id"]],
    )
    (draft,) = await drafts(client, message)
    await post(client, draft, "apply", keep=[1])
    await ask(server, client, "And now?\n#say Fine.", chat=message.chat_id, parent_id=message.id)
    said = next(m["content"] for m in model_calls(fake)[-1]["messages"] if m["role"] == "user")
    assert "[Page 1]\nShelf plan" in said and "Birch" not in said
    await post(client, draft, "undo")
    await ask(server, client, "And now?\n#say Fine.", chat=message.chat_id, parent_id=message.id)
    said = next(m["content"] for m in model_calls(fake)[-1]["messages"] if m["role"] == "user")
    assert "[Page 2]\nShelf plan" in said and "Birch" in said


async def test_places_are_told_again_once_things_have_moved(app: Client) -> None:
    server, client, fake = app
    attachment = await attach(client, "Garden.jpg", garden())
    crop = {"action": "crop", "box": [500, 0, 1000, 1000]}
    roof = {"action": "hide", "box": [400, 400, 800, 700]}
    message = await ask(
        server,
        client,
        "Crop.\n" + do("edit_picture", steps=[crop]) + "#say Cropped.",
        attachment_ids=[attachment],
    )
    later = await ask(
        server,
        client,
        "Hide the shed.\n"
        + do("edit_picture", steps=[roof])
        + do("edit_picture", steps=[roof])
        + "#say Hidden.",
        chat=message.chat_id,
        parent_id=message.id,
    )
    # It was sent the whole photo again, but the draft is half of it: it's shown that first.
    steps = [(s.status, s.result) for s in later.agent.steps]
    assert steps == [("failed", "Looked first"), ("done", "2 steps to review")]
    shown, done = pictures(fake)
    assert shown.size == (600, 800) and near(shown, (360, 440), ROOF)
    assert near(done, (360, 440), (0, 0, 0)) and near(done, (100, 440), SKY)
    assert (await drafts(client, message))[0]["went_on"]
    # From the file itself, the places are those of the photo.
    over = await ask(
        server,
        client,
        "No, start over.\n"
        + do("edit_picture", steps=[{**roof, "box": [700, 400, 900, 700]}], start_over=True)
        + do("look_at_file")
        + "#say Only the shed.",
        chat=message.chat_id,
        parent_id=later.id,
    )
    (draft,) = await drafts(client, over)
    assert [one["text"] for one in draft["changes"]] == ["Black out a part"]
    *_, looked = pictures(fake)
    assert looked.size == (1024, 683) and near(looked, (820, 375), (0, 0, 0))
    assert "1,200 × 800 pixels, jpg" in results(fake)[1]


async def test_of_two_calls_at_once_the_second_sees_what_the_first_did(app: Client) -> None:
    server, client, fake = app
    attachment = await attach(client, "Lake.jpg", lake(5.0))
    level, hide = {"action": "straighten"}, {"action": "hide", "box": [0, 700, 300, 1000]}
    beside = do("edit_picture", steps=[hide]).replace("#do", "#also")
    message = await ask(
        server,
        client,
        "Level it and hide the corner.\n" + do("edit_picture", steps=[level]) + beside + "#say OK.",
        attachment_ids=[attachment],
    )
    steps = [(s.status, s.result) for s in message.agent.steps]
    assert steps == [("done", "1 step to review"), ("failed", "Looked first")]
    assert "the steps before this moved what was there" in results(fake)[1]


async def test_a_pdf_is_edited_in_a_chat(app: Client) -> None:
    server, client, fake = app
    attachment = await attach(client, "Repairs.pdf", leaf(*PAGES))
    shed = await attach(client, "Shed.jpg", garden())
    message = await ask(
        server,
        client,
        "Take out page 3, hide Avery, add the photo.\n"
        + do(
            "edit_pdf",
            file="repairs",
            name="Repairs for the board",
            steps=[
                {"action": "delete", "pages": "3"},
                {"action": "black_out", "find": ["Avery"]},
                {"action": "add", "file": "shed"},
            ],
        )
        + do("look_at_file", file="Repairs.pdf", pages="1")
        + "#say Done: three things.",
        attachment_ids=[attachment, shed],
    )
    assert message.status == "complete", message.error
    told = results(fake)
    assert "2. Black out “Avery” (2 places)" in told[0] and "4 pages" in told[0]
    assert "The picture shows pages 1–2 and 4 of the result" in told[0]
    assert "Call  Birch" in told[1] or "Call Birch" in told[1]
    wide, one = pictures(fake)
    assert wide.width > 1200 and one.width == 1000 and 1290 < one.height < 1300
    (draft,) = await drafts(client, message)
    made = draft["result"]
    assert (draft["kind"], made["name"], made["count"]) == ("pdf", "Repairs for the board.pdf", 4)
    assert made["pages"] == [{"n": 1, "was": 1}, {"n": 2, "was": 2}, {"n": 4, "was": None}]
    page = await client.get(f"/api/files/look?ref={made['ref']}&page=4&wide=300")
    assert opened(page.content).size[0] == 300
    assert (await client.get(f"/api/files/look?ref={made['ref']}&page=9")).status_code == 404
    got = await client.get(f"/api/files/download?ref={made['ref']}")
    assert "Repairs%20for%20the%20board.pdf" in got.headers["content-disposition"]
    assert b"Avery" not in got.content
    kept = (await post(client, draft, "apply", keep=[1, 2, 3], new_file=True)).json()
    (doc,) = (await client.get("/api/docs")).json()
    assert (doc["name"], doc["ref"]) == ("Repairs for the board.pdf", kept["made"])

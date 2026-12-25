"""Pictures that are put into Word documents: taken in, written there, made larger or smaller, and
described."""

from __future__ import annotations

import io
import os
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.errors import AppError
from app.files import photos
from app.files.photos import Photos, taken
from app.files.word import Word

from .papers import STYLES, p, paper, r

Block = dict[str, Any]


def drawn(size: tuple[int, int] = (400, 200), kind: str = "PNG", mode: str = "RGB",
          colour: Any = "#3c6ec8", **more: Any) -> bytes:  # fmt: skip
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, kind, **more)
    return out.getvalue()


def opened(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


# Taken in


def test_a_photo_is_turned_upright_and_says_nothing_of_where_it_was() -> None:
    about = Image.Exif()
    about[0x0112] = 6  # Held on its side.
    about[0x010F] = "Larch camera"
    photo = taken(drawn((3000, 2000), "JPEG", exif=about, dpi=(72, 72)))
    assert photo.name.endswith(".jpg") and opened(photo.data).size == (1600, 2400)
    # As large as it was, before it was made smaller: 96 of its pixels are an inch.
    assert (photo.width, photo.height) == (1500, 2250)
    assert b"Larch" not in photo.data and not opened(photo.data).getexif()


def test_a_picture_of_a_sharp_screen_is_half_as_large() -> None:
    photo = taken(drawn((800, 300), dpi=(144, 144)))
    assert photo.name.endswith(".png")
    assert (round(photo.width), round(photo.height)) == (400, 150)
    assert "dpi" not in opened(photo.data).info


@pytest.mark.parametrize(
    ("data", "ending", "mode"),
    [
        (drawn(mode="RGBA", colour=(0, 0, 0, 0)), "png", "RGBA"),
        (drawn(mode="RGBA", colour=(9, 9, 9, 255)), "png", "RGB"),  # Nothing shows through it.
        (drawn(mode="P", colour=3, kind="GIF"), "png", "RGB"),
        (drawn(mode="I;16", colour=40_000), "png", "L"),
        (drawn(kind="WEBP"), "png", "RGB"),
        (drawn(kind="JPEG", mode="CMYK", colour=(0, 0, 0, 0)), "jpg", "RGB"),
    ],
)
def test_word_can_show_whatever_comes(data: bytes, ending: str, mode: str) -> None:
    photo = taken(data)
    assert photo.name.endswith(ending) and opened(photo.data).mode == mode
    # The same picture is called the same.
    assert taken(data).name == photo.name


def test_a_photo_kept_without_loss_is_one_again() -> None:
    noise = Image.frombytes("RGB", (1500, 1500), os.urandom(1500 * 1500 * 3))
    out = io.BytesIO()
    noise.resize((2000, 2000), Image.Resampling.BICUBIC).save(out, "PNG")
    photo = taken(out.getvalue())
    assert photo.name.endswith(".jpg") and len(photo.data) * 3 < len(out.getvalue())


def test_its_colours_are_those_of_its_profile() -> None:
    from PIL import ImageCms

    space = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    assert opened(taken(drawn(icc_profile=space)).data).info["icc_profile"] == space
    # One for print says nothing of what's shown.
    print_ = space[:16] + b"CMYK" + space[20:]
    assert "icc_profile" not in opened(taken(drawn(icc_profile=print_)).data).info


def test_only_pictures_are_taken_in(monkeypatch: pytest.MonkeyPatch) -> None:
    for wrong in (b"", b"not a picture", b"<svg xmlns='http://www.w3.org/2000/svg'/>"):
        with pytest.raises(AppError, match="can't read that picture"):
            taken(wrong)
    monkeypatch.setattr(photos, "PIXELS", 1000)
    with pytest.raises(AppError, match="too many pixels"):
        taken(drawn())
    monkeypatch.setattr(photos, "LIMIT", 10)
    with pytest.raises(AppError, match="up to 40 MB"):
        taken(drawn())


def test_they_stay_as_long_as_a_document_may_be_open(tmp_path: Path) -> None:
    held = Photos(tmp_path / "pictures")
    first, second = held.keep(drawn()), held.keep(drawn(colour="red"))
    assert held.read(first.name) == first.data
    old = time.time() - photos.STAYS - 60
    for one in (first, second):
        os.utime(held.folder / one.name, (old, old))
    held.read(second.name)  # It's in a document that has just been saved.
    held.keep(drawn(colour="green"))
    with pytest.raises(AppError, match="isn't here any more"):
        held.read(first.name)
    assert held.read(second.name) == second.data
    for wrong in ("../secret.png", "", "x.png", f"{first.name}/.."):
        with pytest.raises(AppError):
            held.read(wrong)


# In a document

PICTURE = "+0123456789abcdef0123456789abcdef.png"
OTHER = "+fedcba9876543210fedcba9876543210.jpg"
HELD = {PICTURE[1:]: drawn(), OTHER[1:]: drawn(kind="JPEG")}


def saved(data: bytes, *ops: Block) -> tuple[list[Block], str, zipfile.ZipFile, bytes]:
    out = Word(data, HELD.__getitem__).apply(list(ops))
    package = zipfile.ZipFile(io.BytesIO(out))
    return Word(out).model()["blocks"], package.read("word/document.xml").decode(), package, out


def put(kept: str = PICTURE, box: tuple[float, float] = (200, 100), **more: Any) -> Block:
    return {"text": "\ufffc", "kept": kept, "box": list(box), **more}


def test_a_picture_is_put_among_the_words() -> None:
    data = paper(p("Ask at the shed."), styles=STYLES)
    runs = [
        {"text": "Ask at ", "as": "p0:0"},
        put(alt="The  shed & its\ndoor"),
        {"text": "the shed.", "as": "p0:7"},
    ]
    (block,), xml, package, _ = saved(data, {"op": "set", "id": "p0", "runs": runs})
    before, picture, after = block["runs"]
    assert (before["text"], after["text"]) == ("Ask at ", "the shed.")
    held = {"image": "word/media/image1.png", "width": 200, "height": 100, "sizes": True}
    assert picture["held"] == [{**held, "alt": "The shed & its door"}]
    assert package.read("word/media/image1.png") == HELD[PICTURE[1:]]
    # As Word writes it, and says what it is.
    assert "<pic:pic>" in xml and 'cx="2540000" cy="1270000"' in xml
    assert 'Extension="png"' in package.read("[Content_Types].xml").decode()


def test_words_beside_it_look_as_the_line_did() -> None:
    small = p(props='<w:rPr><w:sz w:val="16"/></w:rPr>')
    data = paper(small + p(runs=r("Beds", "<w:i/>")), styles=STYLES)
    beds, after = {"text": "Beds", "as": "p1:0", "i": True}, {"text": " behind it", "as": "-"}
    ops: list[Block] = [
        {"op": "set", "id": "p0", "runs": [put(), after, beds, after]},
        {"op": "delete", "id": "p1"},
    ]
    (block,), _, _, _ = saved(data, *ops)
    assert [run.get("size", block["look"]["size"]) for run in block["runs"][1:]] == [8, 11, 8]


def test_its_file_is_there_once_however_often_it_is_seen() -> None:
    data = paper(p("One.") + p("Two."), styles=STYLES)
    ops = [
        {"op": "set", "id": "p0", "runs": [put(), put(box=(50, 25))]},
        {"op": "set", "id": "p1", "runs": [put(), put(OTHER)]},
    ]
    blocks, xml, package, _ = saved(data, *ops)
    names = [run["held"][0]["image"] for block in blocks for run in block["runs"]]
    assert names == [*["word/media/image1.png"] * 3, "word/media/image2.jpg"]
    rels = package.read("word/_rels/document.xml.rels").decode()
    assert rels.count("/relationships/image") == 2
    # Each drawing has a number of its own.
    assert [f'docPr id="{n}"' in xml for n in range(1, 6)] == [True] * 4 + [False]


def test_a_document_goes_on_counting_its_own() -> None:
    first = saved(paper(p("One."), styles=STYLES), {"op": "set", "id": "p0", "runs": [put()]})[3]
    ops: list[Block] = [
        {"op": "insert", "id": "n1", "after": "p0", "look": {}, "runs": [put(OTHER)]},
        {"op": "set", "id": "p0", "runs": [put("p0#0", box=(80, 40), alt="Beds")]},
    ]
    blocks, xml, package, _ = saved(first, *ops)
    (was,), (new,) = (block["runs"] for block in blocks)
    assert was["held"][0] == {
        **{"image": "word/media/image1.png", "width": 80, "height": 40, "sizes": True},
        "alt": "Beds",
    }
    assert new["held"][0]["image"] == "word/media/image2.jpg"
    assert xml.count('docPr id="1"') == 1 and xml.count('docPr id="2"') == 1
    assert len([name for name in package.namelist() if "/media/" in name]) == 2
    # What isn't said of one stays as it was.
    again = saved(first, {"op": "set", "id": "p0", "runs": [{"text": "\ufffc", "kept": "p0#0"}]})
    assert again[0][0]["runs"][0]["held"][0]["width"] == 200


def test_a_picture_can_be_in_a_link() -> None:
    data = paper(p("One."), styles=STYLES)
    runs = [put(rid="+https://larch.example/beds"), {"text": " Beds", "as": "-"}]
    (block,), xml, _, _ = saved(data, {"op": "set", "id": "p0", "runs": runs})
    assert block["runs"][0]["link"] == "https://larch.example/beds"
    assert "link" not in block["runs"][1] and xml.count("<w:hyperlink") == 1


@pytest.mark.parametrize(
    "wrong", [{"box": None}, {"box": [0, 10]}, {"box": [10]}, {"box": [9000, 10]}, {"box": "ab"}]
)
def test_a_picture_is_of_a_size_a_page_has(wrong: Block) -> None:
    data = paper(p("One."), styles=STYLES)
    with pytest.raises(AppError):
        saved(data, {"op": "set", "id": "p0", "runs": [{**put(), **wrong}]})


def test_only_pictures_change_their_size() -> None:
    field = '<w:fldSimple w:instr=" PAGE "><w:r><w:t>3</w:t></w:r></w:fldSimple>'
    data = paper(p(runs=r("Page ") + field), styles=STYLES)
    with pytest.raises(AppError, match="only be changed in Word"):
        saved(data, {"op": "set", "id": "p0", "runs": [put("p0#0")]})

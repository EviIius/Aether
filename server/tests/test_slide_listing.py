"""A deck's slides: new ones from its layouts, copies, others taken away, and all of them in another
order. Invented decks only (tests/decks.py, and the one that Aether starts with)."""

import io
import re
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files import blank
from app.files.slide_listing import P14, rising
from app.files.slides import Deck
from tests.decks import NS, RELS, R, beds, made, rels, season, shape

Op = dict[str, Any]
Slide = dict[str, Any]


def archive(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as file:
        return {name: file.read(name).decode("utf-8", "replace") for name in file.namelist()}


def changed(data: bytes, name: str, *swaps: tuple[str, str]) -> bytes:
    """The deck with some words of a part put otherwise."""
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as old,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new,
    ):
        for one in old.namelist():
            text = old.read(one)
            if one == name:
                for was, now in swaps:
                    assert was.encode() in text
                    text = text.replace(was.encode(), now.encode())
            new.writestr(one, text)
    return out.getvalue()


def after(data: bytes, *ops: Op) -> bytes:
    return Deck(data).apply(list(ops))


def slides(data: bytes) -> list[Slide]:
    found: list[Slide] = Deck(data).model()["slides"]
    return found


def titles(data: bytes) -> list[str]:
    """The first words on each slide."""
    return [
        next(
            (
                words
                for one in slide["shapes"]
                for para in one.get("paragraphs", [])
                if (words := "".join(run["text"] for run in para["runs"]))
            ),
            "",
        )
        for slide in slides(data)
    ]


def named(data: bytes) -> dict[str, str]:
    """The layouts by their names."""
    return {one["name"]: one["id"] for one in Deck(data).model()["layouts"]}


def anonymous(slide: Slide) -> Any:
    """What a slide says, but for which one it is."""

    def bare(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: bare(one) for key, one in value.items() if key != "index"}
        if isinstance(value, list):
            return [bare(one) for one in value]
        return re.sub(r"^s\+?\d+(?=[opt]\d)", "s", value) if isinstance(value, str) else value

    return bare(slide)


def three() -> bytes:
    return made(*(shape((1, 1, 8, 1), words) for words in ("Beds", "Water", "Harvest")))


def test_a_new_deck_has_the_layouts_people_know() -> None:
    data = blank.deck()
    layouts = Deck(data).model()["layouts"]
    assert [one["name"] for one in layouts] == [
        *("Title Slide", "Title and Content", "Section Header", "Two Content", "Comparison"),
        *("Title Only", "Blank", "Content with Caption", "Picture with Caption"),
    ]
    assert [one["type"] for one in layouts][:4] == ["title", "obj", "secHead", "twoObj"]
    ops = [
        {"op": "new_slide", "id": f"+{at}", "layout": one["id"], "after": 0}
        for at, one in enumerate(layouts)
    ]
    drafts = Deck(data).drafts(ops)
    done = after(data, *ops)
    # They look as they were shown before they were made.
    for at, slide in enumerate(slides(done)[1:]):
        assert anonymous(drafts["slides"][f"+{at}"]) == anonymous(slide)
    left, right = slides(done)[4]["shapes"][1:]
    # Both halves of two are alike. (In the master, 2 is the number of the date.)
    assert left["paragraphs"][0]["size"] == right["paragraphs"][0]["size"] == 28
    assert left["paragraphs"][0]["bullet"] == right["paragraphs"][0]["bullet"] == "•"
    assert right["x"] > left["x"] + left["w"]
    assert [one["placeholder"] for one in slides(done)[9]["shapes"]] == ["title", "pic", "body"]
    assert not slides(done)[7]["shapes"]
    # Nine levels to go down in a list, each smaller than the one above it, or as small.
    points = [one["run"]["size"] for one in Deck(done).model()["levels"][left["levels"]]]
    assert points == [28, 24, 20, 18, 18, 18, 18, 18, 18]


def test_words_and_things_come_onto_new_slides_at_once() -> None:
    data = three()
    layout = Deck(data).model()["layouts"][0]["id"]
    done = after(
        data,
        {"op": "new_slide", "id": "+1", "like": 1},
        {"op": "new_slide", "id": "+2", "layout": layout, "after": "+1"},
        {"op": "set", "id": "s+1p0", "runs": [{"text": "Water less"}]},
        {"op": "set", "id": "s1p0", "runs": [{"text": "Water more"}]},
        {"op": "put_thing", "id": "s+1o2", "box": [10, 20, 300, 40]},
        {"op": "add_thing", "id": "+7", "slide": "+2", "like": "s0o2", "box": [72, 72, 576, 72]},
        {"op": "order_slides", "all": [0, 1, "+1", "+2", 2]},
    )
    assert titles(done) == ["Beds", "Water more", "Water less", "Beds", "Harvest"]
    moved = slides(done)[2]["shapes"][0]
    assert (moved["x"], moved["y"], moved["w"], moved["h"]) == (10, 20, 300, 40)


def test_a_copy_has_its_own_chart_and_shares_its_pictures() -> None:
    chart = season()
    done = after(chart, {"op": "new_slide", "id": "+1", "like": 1})
    was, now = slides(done)[1], slides(done)[3]
    assert anonymous(was) == anonymous(now)
    parts = archive(done)
    led = [
        re.findall(r'Target="\.\./charts/([^"]+)"', parts[f"ppt/slides/_rels/slide{n}.xml.rels"])
        for n in (2, 4)
    ]
    assert led == [["chart1.xml"], ["chart2.xml"]]
    assert parts["ppt/charts/chart1.xml"] == parts["ppt/charts/chart2.xml"]

    done = after(beds(), {"op": "new_slide", "id": "+1", "like": 0})
    assert anonymous(slides(done)[0]) == anonymous(slides(done)[2])
    assert len([name for name in archive(done) if "/media/" in name]) == 1


def noted() -> bytes:
    """Three slides, the second with notes, a remark and a workbook behind its chart."""
    notes = f"<p:notes {NS}/>"
    back = rels(("rId1", "slide", "../slides/slide1.xml"))
    return made(
        shape((1, 1, 8, 1), "Beds"),
        more=[
            ("notesSlide", "notesSlides/notesSlide1.xml", notes),
            ("comments", "comments/comment1.xml", "<a/>"),
        ],
        charts=["<c/>"],
        beside={
            "notesSlides/_rels/notesSlide1.xml.rels": back,
            "charts/_rels/chart1.xml.rels": rels(("rId1", "package", "../embeddings/Beds.xlsx")),
            "embeddings/Beds.xlsx": "PK",
        },
    )


def test_notes_and_workbooks_are_copied_with_a_slide_and_remarks_arent() -> None:
    parts = archive(after(noted(), {"op": "new_slide", "id": "+1", "like": 0}))
    fresh = parts["ppt/slides/_rels/slide2.xml.rels"]
    assert "../notesSlides/notesSlide2.xml" in fresh and "comments" not in fresh
    # The notes say whose they are, and the chart has its own numbers.
    assert "../slides/slide2.xml" in parts["ppt/notesSlides/_rels/notesSlide2.xml.rels"]
    assert "../embeddings/Beds1.xlsx" in parts["ppt/charts/_rels/chart2.xml.rels"]
    assert {"ppt/embeddings/Beds.xlsx", "ppt/embeddings/Beds1.xlsx"} <= parts.keys()


def test_all_that_only_a_slide_had_goes_with_it() -> None:
    data = after(noted(), {"op": "new_slide", "id": "+1", "like": 0})
    parts = archive(after(data, {"op": "drop_slide", "slide": 0}))
    assert "ppt/slides/slide1.xml" not in parts and "ppt/slides/slide2.xml" in parts
    for kind in ("charts/chart", "notesSlides/notesSlide", "comments/comment"):
        assert f"ppt/{kind}1.xml" not in parts
    assert "ppt/embeddings/Beds.xlsx" not in parts and "ppt/embeddings/Beds1.xlsx" in parts
    # Nothing says what's no longer there.
    assert "slide1.xml" not in parts["[Content_Types].xml"]
    assert "slides/slide1.xml" not in parts["ppt/_rels/presentation.xml.rels"]


def test_a_pictures_file_goes_with_the_picture() -> None:
    data = beds()
    picture = next(one["thing"] for one in slides(data)[0]["shapes"] if one["type"] == "picture")
    # The other slide leads to the same file: it stays as long as that does.
    kept = archive(after(data, {"op": "drop_thing", "id": picture}))
    assert "ppt/media/image1.png" in kept
    assert "image1.png" not in kept["ppt/slides/_rels/slide1.xml.rels"]
    gone = after(data, {"op": "drop_thing", "id": picture}, {"op": "drop_slide", "slide": 1})
    assert "ppt/media/image1.png" not in archive(gone)


def test_a_slide_that_words_lead_to_can_go() -> None:
    link = f'<a:hlinkClick r:id="rId31" action="ppaction://hlinksldjump" xmlns:r="{R}"/>'
    text = f'<a:p><a:r><a:rPr lang="en-US">{link}</a:rPr><a:t>See the water</a:t></a:r></a:p>'
    data = made(
        shape((1, 1, 8, 1), text=text),
        shape((1, 1, 8, 1), "Water"),
        more=[("slide", "slides/slide2.xml", "")],
    )
    data = changed(
        data,
        "ppt/slides/slide2.xml",
        ("</p:sp>", "</p:sp>"),
    )
    assert slides(data)[0]["shapes"][0]["paragraphs"][0]["runs"][0]["link"] == "#slide-2"
    done = after(data, {"op": "drop_slide", "slide": 1})
    run = slides(done)[0]["shapes"][0]["paragraphs"][0]["runs"][0]
    assert run["text"] == "See the water" and "link" not in run
    assert "slide2.xml" not in archive(done)["ppt/slides/_rels/slide1.xml.rels"]


SECTIONS = (
    f'<p:extLst><p:ext uri="{{521415D9-36F7-43E2-AB2F-B90AF26B5E84}}"><p14:sectionLst '
    f'xmlns:p14="{P14}"><p14:section name="Spring" id="{{A}}"><p14:sldIdLst><p14:sldId id="256"/>'
    '<p14:sldId id="257"/></p14:sldIdLst></p14:section><p14:section name="Summer" id="{B}">'
    '<p14:sldIdLst><p14:sldId id="258"/></p14:sldIdLst></p14:section></p14:sectionLst></p:ext>'
    "</p:extLst></p:presentation>"
)
SHOW = (
    '<p:custShowLst><p:custShow name="Short" id="0"><p:sldLst><p:sld r:id="rId10"/>'
    '<p:sld r:id="rId12"/></p:sldLst></p:custShow></p:custShowLst>'
)


def held(data: bytes) -> list[list[str]]:
    """The slides that each section holds, by their first words."""
    root = archive(data)["ppt/presentation.xml"]
    order = re.findall(r'<p:sldId id="(\d+)"', root)
    words = dict(zip(order, titles(data), strict=True))
    return [
        [words[one] for one in re.findall(r'sldId id="(\d+)"', section)]
        for section in re.findall(r"<p14:section .*?</p14:section>", root)
    ]


def test_sections_and_shows_keep_up_with_the_slides() -> None:
    data = changed(three(), "ppt/presentation.xml", ("</p:presentation>", SHOW + SECTIONS))
    assert held(data) == [["Beds", "Water"], ["Harvest"]]
    more = after(
        data,
        {"op": "new_slide", "id": "+1", "like": 1},
        {"op": "new_slide", "id": "+2", "like": 2},
        {"op": "order_slides", "all": [0, 1, "+1", 2, "+2"]},
    )
    assert held(more) == [["Beds", "Water", "Water"], ["Harvest", "Harvest"]]
    moved = after(data, {"op": "order_slides", "all": [0, 2, 1]})
    assert held(moved) == [["Beds"], ["Harvest", "Water"]]
    # One that was put between those of another section is in that one now.
    moved = after(more, {"op": "order_slides", "all": [0, 4, 1, 2, 3]})
    assert held(moved) == [["Beds", "Harvest", "Water", "Water"], ["Harvest"]]
    gone = after(data, {"op": "drop_slide", "slide": 2})
    assert held(gone) == [["Beds", "Water"], []]
    # The show doesn't ask for a slide that isn't there.
    show = re.findall(r'<p:sld r:id="(\w+)"', archive(gone)["ppt/presentation.xml"])
    assert show == ["rId10"]


def test_which_ones_stay_in_order() -> None:
    assert rising([0, 1, 0, 0, 1, 1]) == {0, 2, 3, 4, 5}
    assert rising([1, 0, 0]) == {1, 2}
    assert rising([None, 0, None]) == {1}
    assert rising([None]) == rising([]) == set()


def test_a_new_slide_is_numbered_like_the_one_before() -> None:
    data = blank.deck()
    names = named(data)
    data = after(data, {"op": "new_slide", "id": "+1", "layout": names["Title and Content"]})
    seats = (
        '<p:sp><p:nvSpPr><p:cNvPr id="9" name="Number"/><p:cNvSpPr/><p:nvPr><p:ph type="sldNum" '
    )
    count = (
        f'{seats}sz="quarter" idx="12"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:p>'
        '<a:fld id="{A}" type="slidenum"><a:rPr lang="en-US"/><a:t>2</a:t></a:fld></a:p></p:txBody>'
        "</p:sp></p:spTree>"
    )
    data = changed(data, "ppt/slides/slide2.xml", ("</p:spTree>", count))
    done = after(data, {"op": "new_slide", "id": "+1", "layout": names["Title Only"], "after": 1})
    title, number = slides(done)[2]["shapes"]
    assert title["placeholder"] == "title"
    assert number["paragraphs"][0]["runs"] == [
        {**number["paragraphs"][0]["runs"][0], "text": "3", "field": "slide"}
    ]
    # After one that has none there's none.
    done = after(data, {"op": "new_slide", "id": "+1", "layout": names["Title Only"], "after": 0})
    assert len(slides(done)[2]["shapes"]) == 1


def test_a_layout_can_ask_for_something_of_its_own() -> None:
    data = changed(
        blank.deck(),
        "ppt/slideLayouts/slideLayout6.xml",
        ('<p:ph type="title"/>', '<p:ph type="title" hasCustomPrompt="1"/>'),
        ("Click to add title", "What did we decide?"),
    )
    done = after(data, {"op": "new_slide", "id": "+1", "layout": named(data)["Title Only"]})
    assert slides(done)[1]["shapes"][0]["prompt"] == "What did we decide?"
    assert "hasCustomPrompt" not in archive(done)["ppt/slides/slide2.xml"]


@pytest.mark.parametrize(
    ("ops", "code"),
    [
        ([{"op": "new_slide", "id": "+1", "layout": "ppt/slideLayouts/other.xml"}], "file_changed"),
        ([{"op": "new_slide", "id": "+1", "like": 9}], "file_changed"),
        ([{"op": "new_slide", "id": "s1", "like": 0}], "file_changed"),
        ([{"op": "new_slide", "id": "+1", "like": 0}] * 2, "file_changed"),
        ([{"op": "order_slides", "all": [0, 1]}], "file_changed"),
        ([{"op": "order_slides", "all": [0, 1, 1]}], "file_changed"),
        ([{"op": "drop_slide", "slide": 5}], "file_changed"),
        ([{"op": "drop_slide", "slide": 0}] * 2, "file_changed"),
        ([{"op": "drop_slide", "slide": at} for at in range(3)], "last_slide"),
        ([{"op": "set", "id": "s+1p0", "runs": []}], "file_changed"),
    ],
)
def test_what_cant_be_done_is_refused(ops: list[Op], code: str) -> None:
    with pytest.raises(AppError) as refused:
        after(three(), *ops)
    assert refused.value.code == code


def test_a_deck_without_slides_gets_its_first() -> None:
    data = changed(
        blank.deck(),
        "ppt/presentation.xml",
        ('<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>', ""),
    )
    assert not slides(data)
    for op in ({"op": "new_slide", "id": "+1"}, {"op": "add_slide"}):
        done = after(data, op)
        assert [one["placeholder"] for one in slides(done)[0]["shapes"]] == ["ctrTitle", "subTitle"]
        root = archive(done)["ppt/presentation.xml"]
        assert root.index("sldMasterIdLst") < root.index("sldIdLst") < root.index("sldSz")


def test_each_part_that_leads_somewhere_has_a_type() -> None:
    """A few files say of every one of these parts what it is, and not of their ending."""
    data = three()
    kind = "application/vnd.openxmlformats-package.relationships+xml"
    said = "".join(
        f'<Override PartName="/{name}" ContentType="{kind}"/>'
        for name in archive(data)
        if name.endswith(".rels")
    )
    default = f'<Default Extension="rels" ContentType="{kind}"/>'
    data = changed(data, "[Content_Types].xml", (default, ""), ("</Types>", said + "</Types>"))
    parts = archive(after(data, {"op": "new_slide", "id": "+1", "like": 0}))
    assert 'Extension="rels"' in parts["[Content_Types].xml"]
    parts = archive(after(data, {"op": "drop_slide", "slide": 0}))
    assert "slide1.xml.rels" not in parts["[Content_Types].xml"]
    assert RELS in parts["ppt/_rels/presentation.xml.rels"]

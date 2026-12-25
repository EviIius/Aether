"""The tools over a deck: what the page is told of how its words look, and what's written of how
they're made to. Invented decks only (tests/decks.py)."""

import io
import json
import re
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files.slides import Deck
from tests.decks import BODY, SHED, made, para, said, shape, solid, talk

Paragraph = dict[str, Any]
Op = dict[str, Any]


def read(data: bytes) -> dict[str, Paragraph]:
    """The paragraphs of a deck that can be typed into, by their names."""
    found: dict[str, Paragraph] = {}
    for slide in Deck(data).model()["slides"]:
        for one in slide["shapes"]:
            cells = [cell for row in one.get("rows", []) for cell in row["cells"]]
            for box in (one, *cells):
                found |= {each["id"]: each for each in box.get("paragraphs", []) if each["id"]}
    return found


def slide(data: bytes, number: int = 1) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(f"ppt/slides/slide{number}.xml").decode()


def rels(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read("ppt/slides/_rels/slide1.xml.rels").decode()


def after(data: bytes, *ops: Op) -> tuple[dict[str, Paragraph], str, bytes]:
    out = Deck(data).apply(list(ops))
    return read(out), slide(out), out


def words(one: Paragraph) -> str:
    return "".join(run["text"] for run in one["runs"])


def written(xml: str, text: str) -> str:
    """The paragraph that says something, as the file has it."""
    return next(one[0] for one in re.finditer(r"<a:p>.*?</a:p>", xml) if text in one[0])


def runs(*some: tuple[str, str], **more: Any) -> list[Op]:
    return [{"text": text, "as": name, **more} for text, name in some]


# What the page is told


def test_the_page_knows_every_level_and_what_a_paragraph_says_itself() -> None:
    model = Deck(talk()).model()
    json.dumps(model)
    title, points, notes, rota = model["slides"][0]["shapes"]
    # Text boxes and points have other levels, and each set is there once.
    assert len({title["levels"], points["levels"], notes["levels"]}) == 3
    assert model["slides"][1]["shapes"][0]["levels"] == title["levels"]
    body, boxes = model["levels"][points["levels"]], model["levels"][notes["levels"]]
    assert (len(body), len(boxes)) == (9, 9)
    assert body[1]["bullet"] == {"char": "•"} and body[1]["left"] == 54
    assert body[0]["run"] == {"color": "#000000", "size": 28}
    assert [one["left"] for one in boxes[:3]] == [0, 36, 72] and "bullet" not in boxes[0]
    first, second, third = points["paragraphs"]
    assert "own" not in first and "own" not in second and second["level"] == 1
    # A run says what's its own where that's no news, and what's bold is it already.
    assert [run.get("b") for run in third["runs"]] == [None, True, None]
    # A line without words says how those will look that come.
    assert notes["paragraphs"][2]["end"] == {"i": True, "size": 14}
    assert notes["paragraphs"][1]["runs"][1]["rid"] == "rId20"
    assert model["slides"][0]["links"] == "#0563C1"
    # A table's style says something of the words in its cells.
    head = rota["rows"][0]["cells"][0]
    assert head["base"] == {"b": True, "color": "#FFFFFF"} and "levels" in head


def test_a_run_says_what_it_has_itself_although_its_paragraph_looks_so_too() -> None:
    same = para(said("Bold", ' b="1" sz="1800"'), said(" and plain", ' b="0"'))
    text = para(said("Large", ' sz="4000"'), said(" and usual"))
    data = made(shape((1, 1, 6, 1), text=same + text), usual=True)
    one, other = read(data).values()
    assert one["runs"] == [
        {"text": "Bold", "b": True, "size": 18, "own": ["size"]},
        {"text": " and plain", "own": ["b"]},
    ]
    # This one is only told how large it is so that its line is as high as the rest.
    assert other["runs"] == [{"text": "Large", "size": 40}, {"text": " and usual", "size": 18}]


def test_signs_of_symbol_fonts_are_told_as_any_font_has_them() -> None:
    props = (
        '<a:pPr marL="342900" indent="-342900"><a:buFont typeface="Wingdings"/>'
        '<a:buChar char="Ø"/></a:pPr>'
    )
    [one] = read(made(shape((1, 1, 6, 1), text=para(said("Beans"), props=props)))).values()
    assert one["bullet"] == "➢"
    assert one["own"] == {
        "left": 27,
        "indent": -27,
        "bullet": {"char": "➢"},
        "bullet_font": None,
    }


# Letters


def test_letters_get_the_size_font_and_colour_they_are_given() -> None:
    asked = {"size": 20, "font": "Verdana", "color": "#C00000", "hl": "#FFF2A8"}
    found, xml, _ = after(
        talk(),
        {
            "op": "set",
            "id": "s0p1",
            "runs": [
                {"text": "Sow", "as": "s0p1:0", "set": asked},
                {"text": " the beans in May", "as": "s0p1:3"},
            ],
        },
    )
    assert found["s0p1"]["runs"] == [
        {"text": "Sow", "size": 20, "font": "Verdana", "color": "#C00000", "hl": "#FFF2A8"},
        {"text": " the beans in May"},
    ]
    # In the order the schema has them.
    assert (
        '<a:rPr lang="en-US" sz="2000"><a:solidFill><a:srgbClr val="C00000"/></a:solidFill>'
        '<a:highlight><a:srgbClr val="FFF2A8"/></a:highlight><a:latin typeface="Verdana"/>'
        '<a:cs typeface="Verdana"/></a:rPr>'
    ) in xml.replace(" />", "/>")


def test_a_colour_of_the_theme_goes_with_it() -> None:
    model = Deck(talk()).model()
    assert model["slides"][0]["palette"][:5] == [
        *("#FFFFFF", "#000000", "#E7E6E6", "#44546A", "#4472C4"),
    ]
    blue = {"text": "Sow", "as": "s0p1:0", "set": {"color": "#4472C4"}}
    found, xml, _ = after(talk(), {"op": "set", "id": "s0p1", "runs": [blue]})
    assert found["s0p1"]["runs"] == [{"text": "Sow", "color": "#4472C4"}]
    assert '<a:schemeClr val="accent1"' in written(xml, "Sow")


def test_letters_can_be_as_their_paragraph_has_them_again() -> None:
    nothing = {"size": None, "font": None, "color": None}
    for run in (
        {"text": "Bring gloves", "as": "s0p4:0", "set": nothing},
        {"text": "Bring gloves", "as": "-"},
    ):
        found, xml, _ = after(talk(), {"op": "set", "id": "s0p4", "runs": [run]})
        assert found["s0p4"]["runs"] == [{"text": "Bring gloves"}]
        assert '<a:rPr lang="en-US"' in written(xml, "Bring gloves")


def test_words_keep_the_look_of_the_letters_they_are_like() -> None:
    """Wherever they are now: in another paragraph, or before what they came after."""
    some = runs((" in the day", "s0p3:16"), ("Bring", "s0p4:0"))
    bold = {"text": "early", "as": "s0p3:11", "b": True}
    found, _, _ = after(talk(), {"op": "set", "id": "s0p1", "runs": [bold, *some]})
    assert found["s0p1"]["runs"] == [
        {"text": "early", "b": True},
        {"text": " in the day"},
        {"text": "Bring", "size": 24, "color": "#ED7D31", "font": "Georgia"},
    ]


def test_marks_are_said_only_where_the_paragraph_is_otherwise() -> None:
    some = [
        {"text": "Water", "as": "s0p3:0", "i": True, "u": True, "s": True},
        {"text": " them early", "as": "s0p3:11"},  # No longer bold.
    ]
    found, xml, _ = after(talk(), {"op": "set", "id": "s0p3", "runs": some})
    assert found["s0p3"]["runs"] == [
        {"text": "Water", "i": True, "u": True, "s": True},
        {"text": " them early", "own": ["b"]},
    ]
    assert all(mark in written(xml, "Water") for mark in ('i="1"', 'u="sng"', "sngStrike"))
    # In a table's heading what isn't bold says so.
    plain = [{"text": "Week", "as": "s0t0:0"}]
    found, _, _ = after(talk(), {"op": "set", "id": "s0t0", "runs": plain})
    assert found["s0t0"]["runs"] == [{"text": "Week", "b": False}]


def test_a_line_that_was_struck_through_or_under_twice_stays_so() -> None:
    text = para(said("Not", ' u="dbl" strike="dblStrike"'), said(" this"))
    data = made(shape((1, 1, 6, 1), text=text))
    some: list[Op] = [
        {"text": "Not", "as": "s0p0:0", "u": True, "s": True},
        {"text": " that", "as": "s0p0:3"},
    ]
    _, xml, _ = after(data, {"op": "set", "id": "s0p0", "runs": some})
    assert 'u="dbl"' in xml and 'strike="dblStrike"' in xml
    some[0] |= {"u": False, "s": False}
    _, xml, _ = after(data, {"op": "set", "id": "s0p0", "runs": some})
    assert 'u="none"' in xml and "strike" not in xml


def test_a_line_without_words_keeps_how_they_will_look() -> None:
    line = {"text": "", "as": "s0p1:0", "set": {"size": 40}, "b": True}
    found, xml, _ = after(talk(), {"op": "set", "id": "s0p1", "runs": [line]})
    assert found["s0p1"]["runs"] == [] and found["s0p1"]["end"] == {"b": True, "size": 40}
    assert "<a:endParaRPr" in xml
    # What's typed in one looks as it said.
    some = [{"text": "Hats, too", "as": "s0p6:0", "i": True}]
    found, _, _ = after(talk(), {"op": "set", "id": "s0p6", "runs": some})
    assert found["s0p6"]["runs"] == [{"text": "Hats, too", "size": 14, "i": True}]


def test_a_break_is_as_high_as_the_letters_around_it() -> None:
    line = [{"text": "Bring\n\ngloves", "as": "s0p4:0"}]
    found, xml, _ = after(talk(), {"op": "set", "id": "s0p4", "runs": line})
    assert words(found["s0p4"]) == "Bring\n\ngloves"
    assert xml.count("<a:br><a:rPr") == 2 and {r["size"] for r in found["s0p4"]["runs"]} == {24}


# Paragraphs


def test_a_paragraph_goes_to_another_level_and_looks_as_that_does() -> None:
    found, xml, _ = after(talk(), {"op": "look", "id": "s0p1", "look": {"level": 1}})
    one = found["s0p1"]
    assert (one["level"], one["size"], one["left"], one["bullet"]) == (1, 24, 54, "•")
    assert '<a:pPr lvl="1"' in written(xml, "Sow the beans")
    # Back out, nothing is said any more.
    found, xml, _ = after(talk(), {"op": "look", "id": "s0p2", "look": {"level": 0}})
    assert found["s0p2"]["level"] == 0 and "<a:pPr" not in written(xml, "Two seeds")


def test_lists_begin_and_end() -> None:
    dot = {"sign": "bullet", "left": 22.5, "first": -22.5}
    found, xml, out = after(talk(), {"op": "look", "id": "s0p4", "look": dot})
    one = found["s0p4"]
    assert (one["bullet"], one["left"], one["indent"]) == ("•", 22.5, -22.5)
    assert 'marL="285750" indent="-285750"' in xml
    # Numbers count on from one to the next.
    count = {"sign": "number", "left": 27, "first": -27}
    ops = [{"op": "look", "id": ident, "look": count} for ident in ("s0p4", "s0p5")]
    found, xml, _ = after(out, *ops)
    assert [found[ident]["bullet"] for ident in ("s0p4", "s0p5")] == ["1.", "2."]
    assert "<a:buChar" not in written(xml, "Bring gloves")
    # Points of the deck's own end with that said, and begin again by saying nothing.
    none = {"sign": "", "left": 0, "first": 0}
    found, xml, out = after(talk(), {"op": "look", "id": "s0p1", "look": none})
    assert (found["s0p1"]["bullet"], found["s0p1"]["left"]) == ("", 0)
    assert "<a:buNone" in written(xml, "Sow the beans")
    again = {"sign": None, "left": None, "first": None}
    found, xml, _ = after(out, {"op": "look", "id": "s0p1", "look": again})
    assert found["s0p1"]["bullet"] == "•" and "<a:pPr" not in written(xml, "Sow the beans")


def test_a_side_and_the_room_between_lines() -> None:
    look = {"align": "center", "line": 1.5}
    ops = [{"op": "look", "id": ident, "look": look} for ident in ("s0p0", "s0t3")]
    found, xml, _ = after(talk(), *ops)
    for ident in ("s0p0", "s0t3"):
        assert (found[ident]["align"], found[ident]["line"]) == ("center", 1.5)
    # The room comes before the sign, where the schema has it.
    dot = {"line": 2, "sign": "bullet", "left": 22.5, "first": -22.5, "align": "justify"}
    _, xml, _ = after(talk(), {"op": "look", "id": "s0p4", "look": dot})
    props = re.search(r"<a:pPr.*?</a:pPr>", written(xml, "Bring gloves"))
    assert props and [one for one in re.findall(r"<a:(\w+)", props[0])] == [
        *("pPr", "lnSpc", "spcPct", "buFont", "buChar"),
    ]


def test_a_new_paragraph_looks_like_one_that_was_there() -> None:
    """Also when that one has been given another look since: what's said of the new one is all."""
    ops: list[Op] = [
        {"op": "look", "id": "s0p2", "look": {"level": 0, "align": "right"}},
        {
            "op": "insert",
            "after": "s0p2",
            "like": "s0p2",
            "id": "n1",
            "runs": runs(("Label them", "s0p2:0")),
        },
        {
            "op": "insert",
            "after": "n1",
            "like": "s0p2",
            "look": {"sign": "number", "left": 81, "first": -27},
            "id": "n2",
            "runs": runs(("Then wait", "-")),
        },
    ]
    found, _, _ = after(talk(), *ops)
    told = [(words(one), one["level"], one["align"], one["bullet"]) for one in found.values()]
    assert told[2:5] == [
        ("Two seeds to a pot", 0, "right", "•"),
        ("Label them", 1, "left", "•"),
        ("Then wait", 1, "left", "1."),
    ]


def test_everything_is_checked() -> None:
    wrong: list[tuple[Op, str]] = [
        ({"op": "look", "id": "s0p1", "look": {"level": 9}}, "bad_input"),
        ({"op": "look", "id": "s0p1", "look": {"level": "1"}}, "bad_input"),
        ({"op": "look", "id": "s0p1", "look": {"sign": "star"}}, "bad_input"),
        ({"op": "look", "id": "s0p1", "look": {"align": "up"}}, "bad_input"),
        ({"op": "look", "id": "s0p1", "look": {"line": 0}}, "bad_input"),
        ({"op": "look", "id": "s0p1", "look": {"left": 9000}}, "bad_input"),
        ({"op": "look", "id": "s0p99", "look": {}}, "file_changed"),
        ({"op": "set", "id": "s0p1", "runs": runs(("x", "s0p99:0"))}, "file_changed"),
        ({"op": "set", "id": "s0p1", "runs": runs(("x", "s0p1:x"))}, "file_changed"),
        ({"op": "set", "id": "s0p1", "runs": runs(("x", "-"), set={"size": 0})}, "bad_input"),
        ({"op": "set", "id": "s0p1", "runs": runs(("x", "-"), set={"color": "red"})}, "bad_input"),
        ({"op": "set", "id": "s0p1", "runs": runs(("x", "-"), set={"font": "a\nb"})}, "bad_input"),
        ({"op": "set", "id": "s0p1", "runs": runs(("x", "-"), rid="+javascript:1")}, "bad_input"),
        ({"op": "set", "id": "s0p1", "runs": runs(("x", "-"), rid="rId99")}, "file_changed"),
    ]
    for op, code in wrong:
        with pytest.raises(AppError) as caught:
            Deck(talk()).apply([op])
        assert caught.value.code == code, op


# Links


def test_a_link_is_made_sent_elsewhere_and_taken_away() -> None:
    to = "https://larch.example/beans?a=1&b=2"
    link = [{"text": "Sow", "as": "s0p1:0", "rid": f"+{to}"}, *runs((" the beans", "s0p1:3"))]
    found, xml, out = after(talk(), {"op": "set", "id": "s0p1", "runs": link})
    first = found["s0p1"]["runs"][0]
    assert (first["link"], first["color"]) == (to, "#0563C1")
    assert 'Target="https://larch.example/beans?a=1&amp;b=2" TargetMode="External"' in rels(out)
    # One that's there already is used again, and words can come to a link.
    more = [
        *runs(("Ask at the ", "s0p5:0")),
        {"text": "garden ", "as": "-", "rid": "rId20"},
        {"text": "shed", "as": "s0p5:11", "rid": f"+{SHED}"},
    ]
    found, xml, out = after(talk(), {"op": "set", "id": "s0p5", "runs": more})
    assert [run.get("link") for run in found["s0p5"]["runs"]] == [None, SHED, SHED]
    assert rels(out).count("hyperlink") == 1
    # And none any more.
    gone = runs(("Ask at the ", "s0p5:0"), ("shed.", "s0p5:0"))
    found, xml, _ = after(talk(), {"op": "set", "id": "s0p5", "runs": gone})
    assert not any("link" in run for run in found["s0p5"]["runs"]) and "hlinkClick" not in xml


def test_links_from_slide_to_slide_are_told_and_stay() -> None:
    jump = '<a:hlinkClick r:id="rId31" action="ppaction://hlinksldjump"/>'
    onward = '<a:hlinkClick r:id="" action="ppaction://hlinkshowjump?jump=nextslide"/>'
    text = para(said("Back", "", jump), said(" or on", "", onward))
    data = made(shape((1, 1, 6, 1), text=text), shape((1, 1, 6, 1), "Beans"))
    # The second slide is what the first one's link goes to.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    name = "ppt/slides/_rels/slide1.xml.rels"
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
    link = f'<Relationship Id="rId31" Type="{kind}" Target="slide2.xml"/></Relationships>'
    parts[name] = parts[name].decode().replace("</Relationships>", link).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for each, content in parts.items():
            archive.writestr(each, content)
    one = read(out.getvalue())["s0p0"]
    assert [run["link"] for run in one["runs"]] == ["#slide-2", "#next"]
    names = [run["rid"] for run in one["runs"]]
    assert names == ["rId31", "ppaction://hlinkshowjump?jump=nextslide"]
    some = [
        {"text": "Back to it", "as": "s0p0:0", "rid": names[0]},
        {"text": " or on", "as": "s0p0:4", "rid": names[1]},
    ]
    found, xml, _ = after(out.getvalue(), {"op": "set", "id": "s0p0", "runs": some})
    assert [run["link"] for run in found["s0p0"]["runs"]] == ["#slide-2", "#next"]


def test_a_link_can_have_a_colour_of_its_own() -> None:
    red = {"text": "shed", "as": "s0p5:11", "rid": "rId20", "set": {"color": "#C00000"}}
    some = [*runs(("Ask at the ", "s0p5:0")), red]
    found, xml, out = after(talk(), {"op": "set", "id": "s0p5", "runs": some})
    assert found["s0p5"]["runs"][1]["color"] == "#C00000" and 'val="tx"' in xml
    # It keeps that when it goes somewhere else, and has the theme's again when that's asked for.
    here = {"text": "shed", "as": "s0p5:11", "rid": "+https://larch.example/"}
    found, xml, out = after(out, {"op": "set", "id": "s0p5", "runs": [here]})
    assert found["s0p5"]["runs"][0]["color"] == "#C00000"
    usual = {"text": "shed", "as": "s0p5:0", "rid": "rId21", "set": {"color": None}}
    [name] = {run["rid"] for run in found["s0p5"]["runs"]}
    found, xml, _ = after(out, {"op": "set", "id": "s0p5", "runs": [usual | {"rid": name}]})
    assert found["s0p5"]["runs"][0]["color"] == "#0563C1" and 'val="tx"' not in xml


# What's drafted by a model says none of this


def test_words_without_a_name_keep_the_look_they_had() -> None:
    some = [{"text": "Water them "}, {"text": "late", "b": True}, {"text": " in the day"}]
    found, _, _ = after(talk(), {"op": "set", "id": "s0p3", "runs": some})
    assert [run.get("b") for run in found["s0p3"]["runs"]] == [None, True, None]
    boxes = made(shape((1, 1, 6, 1), text=para(said("Red", "", solid("C00000")))), usual=True)
    found, _, _ = after(boxes, {"op": "set", "id": "s0p0", "runs": [{"text": "Red bed"}]})
    assert found["s0p0"]["runs"] == [{"text": "Red bed", "color": "#C00000"}]


def test_a_deck_without_levels_of_its_own_can_be_dressed_too() -> None:
    data = made(shape((1, 1, 6, 1), "Beans", seat=BODY))
    found, _, _ = after(data, {"op": "look", "id": "s0p0", "look": {"level": 5}})
    assert found["s0p0"]["level"] == 5

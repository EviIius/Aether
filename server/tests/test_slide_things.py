"""What stands on a slide: moved, made larger, turned, laid over the others, copied, put there and
taken away. Invented decks only (tests/decks.py)."""

import io
import re
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files.slides import Deck
from tests.decks import (
    BODY,
    NS,
    R,
    bars,
    beds,
    chart,
    chart_frame,
    drawn,
    emu,
    group,
    line,
    made,
    para,
    said,
    season,
    series,
    shape,
    solid,
    table,
    talk,
)

Op = dict[str, Any]
Shape = dict[str, Any]


def part(data: bytes, name: str = "slides/slide1.xml") -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(f"ppt/{name}").decode().replace(" />", "/>")


def names(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.namelist()


def after(data: bytes, *ops: Op) -> bytes:
    return Deck(data, lambda name: drawn()).apply(list(ops))


def own(data: bytes, slide: int = 0) -> list[Shape]:
    """The shapes that stand on a slide itself, from the lowest."""
    return [one for one in Deck(data).model()["slides"][slide]["shapes"] if one.get("thing")]


def words(one: Shape) -> list[str]:
    return ["".join(run["text"] for run in para["runs"]) for para in one.get("paragraphs", [])]


def place(one: Shape) -> list[float]:
    return [one[key] for key in ("x", "y", "w", "h")]


def runs(words: str, like: str = "-") -> list[Op]:
    return [{"text": words, "as": like}]


def put(name: str, box: list[float] | None = None, **more: Any) -> Op:
    return {"op": "put_thing", "id": name, **({"box": box} if box else {}), **more}


def numbers(xml: str) -> dict[str, str]:
    """The numbers of a slide's shapes, by their names."""
    return {name: ident for ident, name in re.findall(r'cNvPr id="(\d+)" name="([^"]*)"', xml)}


# What the page is told


def test_everything_on_a_slide_has_a_name_and_the_design_has_none() -> None:
    first, second, _ = Deck(season()).model()["slides"]
    assert [one.get("thing") for one in first["shapes"]] == [None, "s0o2", "s0o3"]
    assert [one["thing"] for one in second["shapes"][1:]] == ["s1o2", "s1o3", "s1o4", "s1o5"]
    # A chart has its numbers in a file of its own: there can't be another like it.
    assert second["things"] == [{"id": "s1o5", "once": True}]
    assert first["things"] == [{"id": "s0o3", "lone": True}]  # PowerPoint groups no tables.


def test_a_group_is_one_thing_with_a_box_of_its_own() -> None:
    inner = shape((0, 0, 1, 1), "One", name="One") + shape((3, 1, 1, 1), "Two", name="Two")
    [slide] = Deck(
        made(group((1, 1, 8, 4), inner, turn=30) + shape((9, 1, 1, 1), "Three"))
    ).model()["slides"]
    assert [one["thing"] for one in slide["shapes"]] == ["s0o2", "s0o2", "s0o3"]
    [said_] = slide["things"]
    assert said_["id"] == "s0o2" and place(said_["box"]) == [72, 72, 576, 288]
    assert said_["box"]["rotate"] == 30
    assert place(slide["shapes"][1]) == [180, 108, 36, 36]


def test_a_text_that_its_box_follows_says_so() -> None:
    fits = shape((1, 1, 3, 1), "Fits", name="Fits").replace(
        "<a:bodyPr/>", "<a:bodyPr><a:spAutoFit/></a:bodyPr>"
    )
    [one, other] = own(made(fits + shape((1, 3, 3, 1), "Stays")))
    assert one["grows"] is True and "grows" not in other


# Where things stand


def test_something_goes_somewhere_else_and_stays_as_large_as_it_was() -> None:
    data = made(shape((1.0001, 1, 3, 0.7777), "Rota", name="Rota"))
    out = after(data, put("s0o2", [100, 72, 216, 56]))
    [one] = own(out)
    assert place(one) == [100, 72, 216, 56] and words(one) == ["Rota"]
    # What it wasn't asked for stays to the last digit.
    assert f'<a:off x="1270000" y="{emu(1)}"/><a:ext cx="{emu(3)}" cy="{emu(0.7777)}"/>' in part(
        out
    )


def test_something_is_made_larger_and_turned() -> None:
    out = after(made(shape((1, 1, 3, 1), "Rota")), put("s0o2", [72, 72, 300, 90.5], turn=-15))
    [one] = own(out)
    assert place(one) == [72, 72, 300, 90.5] and one["rotate"] == 345
    [back] = own(after(out, put("s0o2", turn=0)))
    assert back["rotate"] == 0 and " rot=" not in part(after(out, put("s0o2", turn=0)))


def test_a_placeholder_says_where_it_is_once_it_is_moved() -> None:
    seat = shape((1, 1, 6, 2), "", seat=BODY, name="Body")
    bare = re.sub(r"<a:xfrm>.*?</a:xfrm>", "", shape((9, 9, 1, 1), "Sow", seat=BODY, name="Sow"))
    data = made(bare, layout=seat)
    [one] = own(data)
    assert place(one) == [72, 72, 432, 144]
    out = after(data, put("s0o2", [72, 100, 432, 144]))
    [moved] = own(out)
    assert place(moved) == [72, 100, 432, 144]
    assert part(out).count("<a:xfrm>") == 1 and '<p:ph idx="1"' in part(out)


def test_a_table_is_as_wide_as_its_columns_and_as_high_as_its_rows() -> None:
    data = made(table([["Week", "Waters"], ["1", "Avery"]], at=(1, 1), wide=2, high=0.5))
    [one] = own(after(data, put("s0o2", [72, 72, 432, 144])))
    assert one["cols"] == [216, 216] and [row["h"] for row in one["rows"]] == [72, 72]
    assert place(one) == [72, 72, 432, 144]


def test_a_group_takes_along_what_is_in_it() -> None:
    data = made(group((1, 1, 8, 4), shape((0, 0, 1, 1), "One") + shape((3, 1, 1, 1), "Two")))
    one, two = own(after(data, put("s0o2", [0, 72, 288, 288])))
    assert place(one) == [0, 72, 18, 36] and place(two) == [54, 108, 18, 36]


def test_a_line_goes_the_other_way() -> None:
    data = made(line((3, 2, 2, 0)))
    [one] = own(after(data, put("s0o2", [200, 100, 80, 40], flip="v")))
    assert one["flip"] == "v" and place(one) == [200, 100, 80, 40]
    [back] = own(after(data, put("s0o2", [200, 100, 80, 40])))
    assert "flip" not in back


def test_what_is_there_twice_is_moved_twice() -> None:
    kinds = '<mc:Choice Requires="p14">{0}</mc:Choice><mc:Fallback>{0}</mc:Fallback>'
    both = kinds.format(shape((1, 1, 1, 1), "New"))
    space = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    data = made(f'<mc:AlternateContent xmlns:mc="{space}">{both}</mc:AlternateContent>')
    out = after(data, put("s0o2", [10, 10, 72, 72]))
    assert part(out).count('<a:off x="127000" y="127000"/>') == 2


# Over each other, and away


def test_the_order_is_as_asked_for() -> None:
    data = made("".join(shape((n, 1, 1, 1), word) for n, word in enumerate(("A", "B", "C"))))
    order = {"op": "order_things", "slide": 0, "all": ["s0o4", "s0o2", "s0o3"]}
    assert [words(one) for one in own(after(data, order))] == [["C"], ["A"], ["B"]]
    with pytest.raises(AppError):
        after(data, {**order, "all": ["s0o4", "s0o9"]})
    with pytest.raises(AppError):
        after(data, {**order, "all": ["s0o4", "s0o4"]})


def effect(ident: str, number: int) -> str:
    return (
        f'<p:par><p:cTn id="{number}" presetID="1" nodeType="clickEffect"><p:stCondLst>'
        f'<p:cond delay="0"/></p:stCondLst><p:childTnLst><p:set><p:cBhvr><p:cTn id="{number + 1}"/>'
        f'<p:tgtEl><p:spTgt spid="{ident}"/></p:tgtEl></p:cBhvr></p:set></p:childTnLst></p:cTn>'
        "</p:par>"
    )


def moving(*steps: str, builds: str = "") -> str:
    """What a slide does with a click each."""
    clicks = "".join(
        f'<p:par><p:cTn id="{10 * n}"><p:childTnLst>{step}</p:childTnLst></p:cTn></p:par>'
        for n, step in enumerate(steps, 1)
    )
    return (
        '<p:timing><p:tnLst><p:par><p:cTn id="1" nodeType="tmRoot"><p:childTnLst><p:seq>'
        f'<p:cTn id="2" nodeType="mainSeq"><p:childTnLst>{clicks}</p:childTnLst></p:cTn></p:seq>'
        f"</p:childTnLst></p:cTn></p:par></p:tnLst>{builds}</p:timing>"
    )


def with_timing(data: bytes, timing: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            text = old.read(name)
            if name == "ppt/slides/slide1.xml":
                text = text.replace(b"</p:cSld>", b"</p:cSld>" + timing.encode())
            new.writestr(name, text)
    return out.getvalue()


def test_what_goes_is_forgotten_by_what_the_slide_does() -> None:
    data = made(shape((1, 1, 1, 1), "A", name="A") + shape((3, 1, 1, 1), "B", name="B"))
    ident = numbers(part(data))
    builds = "".join(f'<p:bldP spid="{ident[name]}" grpId="0"/>' for name in "AB")
    both = moving(
        effect(ident["A"], 11), effect(ident["B"], 21), builds=f"<p:bldLst>{builds}</p:bldLst>"
    )
    out = after(with_timing(data, both), {"op": "drop_thing", "id": "s0o2"})
    assert [words(one) for one in own(out)] == [["B"]]
    assert f'spid="{ident["A"]}"' not in part(out)
    assert part(out).count(f'spid="{ident["B"]}"') == 2 and part(out).count("clickEffect") == 1
    # Nothing is left of it when nothing is left to move.
    gone = after(
        with_timing(data, moving(effect(ident["A"], 11))), {"op": "drop_thing", "id": "s0o2"}
    )
    assert "timing" not in part(gone)


def test_a_line_says_what_it_holds_on_to_and_lets_go() -> None:
    held = own(beds())[3]
    assert (held["type"], held["start"], held["end"]) == ("line", "s0o3", "s0o4")
    one = own(after(beds(), put("s0o5", loose=["st"])))[3]
    assert "start" not in one and one["end"] == "s0o4"


def test_a_line_lets_go_of_what_is_gone() -> None:
    left = own(after(beds(), {"op": "drop_thing", "id": "s0o3"}))[2]
    assert "start" not in left and left["end"] == "s0o3"


# New ones


def test_a_text_box_is_put_on_a_slide_and_written_in() -> None:
    data = talk()
    tea = {"text": "tea", "as": "-", "b": True, "set": {"size": 24}}
    dot = {"sign": "bullet", "left": 18, "first": -18}
    asked: list[Op] = [
        {"op": "add_thing", "id": "+1", "slide": 0, "box": [100, 200, 300, 60]},
        {"op": "insert", "into": "+1", "id": "n1", "like": "+1", "runs": [*runs("Bring "), tea]},
        {
            "op": "insert",
            "after": "n1",
            "id": "n2",
            "like": "+1",
            "look": dot,
            "runs": runs("cake"),
        },
    ]
    out = after(data, *asked)
    fresh = own(out)[-1]
    assert place(fresh) == [100, 200, 300, 60] and words(fresh) == ["Bring tea", "cake"]
    first, second = fresh["paragraphs"]
    assert first["runs"][1] == {"text": "tea", "size": 24, "b": True}
    assert first["size"] == 24 and second["bullet"] == "•" and second["size"] == 18
    assert fresh["grows"] is True and fresh["levels"] == Deck(data).model()["slides"][0]["plain"]
    xml = part(out)
    ident = max(int(one) for one in numbers(part(data)).values()) + 1
    assert f'<p:cNvPr id="{ident}" name="TextBox {ident - 1}"/><p:cNvSpPr txBox="1"/>' in xml


def test_a_picture_is_put_on_two_slides_and_is_one_file() -> None:
    picture = {"op": "add_thing", "picture": "ab12.png", "alt": "Beans  in\nrows"}
    out = after(
        talk(),
        {**picture, "id": "+1", "slide": 0, "box": [10, 20, 80, 40]},
        {**picture, "id": "+2", "slide": 1, "box": [10, 20, 160, 80]},
        {**picture, "id": "+3", "slide": 1, "box": [10, 120, 160, 80]},
    )
    [one, two, three] = own(out)[-1:] + own(out, 1)[-2:]
    assert [each["type"] for each in (one, two, three)] == ["picture"] * 3
    assert one["alt"] == "Beans in rows" and place(two) == [10, 20, 160, 80]
    assert one["image"] == two["image"] == "ppt/media/image1.png"
    assert [name for name in names(out) if "media" in name] == ["ppt/media/image1.png"]
    assert part(out, "slides/_rels/slide2.xml.rels").count("../media/image1.png") == 1
    with zipfile.ZipFile(io.BytesIO(out)) as archive:
        assert b'<Default Extension="png" ContentType="image/png"' in archive.read(
            "[Content_Types].xml"
        )


def test_a_picture_is_seen_in_part() -> None:
    picture = {"op": "add_thing", "picture": "ab12.png", "id": "+1", "slide": 1}
    out = after(talk(), {**picture, "box": [10, 20, 40, 40], "cut": [0.25, 0, 0.25, 0]})
    seen = own(out, 1)[-1]
    assert seen["cut"] == [0.25, 0, 0.25, 0] and place(seen) == [10, 20, 40, 40]
    # The schema wants it between the picture and how that fills its place.
    fill = part(out, "slides/slide2.xml").partition("<p:blipFill")[2]
    assert fill.index("<a:blip") < fill.index("<a:srcRect") < fill.index("<a:stretch")
    out = after(out, {**put("s1o3"), "cut": [0, 0.1, 0, 0.123456]})
    assert own(out, 1)[-1]["cut"] == [0, 0.1, 0, 0.1235]
    assert part(out, "slides/slide2.xml").count("srcRect") == 1
    out = after(out, {**put("s1o3"), "cut": [0, 0, 0, 0]})
    assert "cut" not in own(out, 1)[-1] and "srcRect" not in part(out, "slides/slide2.xml")


def test_new_ones_can_go_under_the_others() -> None:
    out = after(
        made(shape((1, 1, 1, 1), "A") + shape((2, 1, 1, 1), "B")),
        {"op": "add_thing", "id": "+1", "slide": 0, "box": [0, 0, 100, 100]},
        {"op": "order_things", "slide": 0, "all": ["+1", "s0o2", "s0o3"]},
    )
    assert [words(one) for one in own(out)] == [[""], ["A"], ["B"]]


# Copies


def looks(one: Shape) -> list[Any]:
    """How something looks, wherever it is."""
    keys = (
        "align",
        "level",
        "bullet",
        "size",
        "left",
        "indent",
        "color",
        "before",
        "after",
        "line",
    )
    paragraphs = [
        [*(para.get(key) for key in keys), [{**run, "own": None} for run in para["runs"]]]
        for para in one["paragraphs"]
    ]
    return [one.get("fill"), one.get("line"), one["anchor"], one["insets"], paragraphs]


def test_a_copy_of_a_placeholder_looks_the_same_and_is_none() -> None:
    fills = shape(
        (1, 1, 6, 2),
        "",
        look=solid("accent2"),
        body=' anchor="ctr" lIns="0"',
        seat=BODY,
        name="Body",
    )
    lines = para(said("Sow")) + para(said("in rows"), props='<a:pPr lvl="1"/>')
    data = made(
        re.sub(r"<p:spPr>.*?</p:spPr>", "<p:spPr/>", shape((1, 1, 1, 1), text=lines, seat=BODY)),
        layout=fills,
        usual=True,
    )
    out = after(
        data, {"op": "add_thing", "id": "+1", "slide": 0, "like": "s0o2", "box": [90, 90, 432, 144]}
    )
    one, other = own(out)
    assert looks(one) == looks(other) and other["fill"] == "#ED7D31"
    assert [para["bullet"] for para in other["paragraphs"]] == ["•", "•"]
    assert place(other) == [90, 90, 432, 144]
    assert part(out).count("<p:ph") == 1 and part(out).count('prst="rect"') == 1
    assert other["placeholder"] == ""


def test_a_line_between_two_copies_holds_on_to_them() -> None:
    def like(name: str, other: str, **more: Any) -> Op:
        return {"op": "add_thing", "id": name, "slide": "0", "like": other, **more}

    both = [like("+1", "s0o3"), like("+2", "s0o4")]
    ends = {"start": "+1", "end": "+2"}
    data = after(beds(), like("+3", "s0o5", holds=ends), *both)
    line, first, last = own(data)[-3:]
    assert (line["start"], line["end"]) == (first["thing"], last["thing"])
    assert own(data)[3]["start"] == "s0o3"  # The other one holds on to what it did.
    # What isn't there, or is somewhere else, isn't held on to.
    line, _ = own(after(beds(), like("+3", "s0o5", holds={"start": "+9"}), both[0]))[-2:]
    assert "start" not in line and "end" not in line
    there = like("+3", "s0o5", slide="1", holds=ends)
    assert "start" not in own(after(beds(), there, *both), 1)[-1]


def test_what_is_changed_in_a_copy_isnt_in_the_other() -> None:
    out = after(
        talk(),
        {"op": "add_thing", "id": "+1", "slide": 0, "like": "s0o4"},
        {"op": "set", "id": "s0p4", "runs": runs("Bring boots", "s0p4:0")},
        {
            "op": "insert",
            "into": "+1:s0p4",
            "id": "n1",
            "like": "s0p4",
            "runs": runs("A hat", "s0p4:0"),
        },
    )
    _, _, one, _, other = own(out)
    assert words(one) == ["Bring boots", "Ask at the shed.", ""] and words(other) == ["A hat"]
    assert other["paragraphs"][0]["runs"][0]["font"] == "Georgia"


def test_a_copy_keeps_its_words_when_nothing_is_said_of_them() -> None:
    fresh = own(after(talk(), {"op": "add_thing", "id": "+1", "slide": 0, "like": "s0o4"}))[-1]
    assert words(fresh) == ["Bring gloves", "Ask at the shed.", ""]


def test_a_copy_on_another_slide_leads_to_the_same_places() -> None:
    out = after(talk(), {"op": "add_thing", "id": "+1", "slide": 1, "like": "s0o4"})
    fresh = own(out, 1)[-1]
    assert words(fresh) == ["Bring gloves", "Ask at the shed.", ""]
    assert fresh["paragraphs"][1]["runs"][1]["link"] == "https://larch.example/shed"


def test_the_shapes_of_a_copied_group_have_numbers_of_their_own() -> None:
    pair = shape((0, 0, 1, 1), "A", name="A") + shape((3, 0, 1, 1), "B", name="B")
    ident = numbers(part(made(pair)))
    data = made(group((1, 1, 8, 4), pair + line((1, 1, 2, 0), int(ident["A"]), int(ident["B"]))))
    out = part(after(data, {"op": "add_thing", "id": "+1", "slide": 0, "like": "s0o2"}))
    every = re.findall(r'cNvPr id="(\d+)"', out)
    assert len(every) == len(set(every)) == 9
    held = re.findall(r'<a:(?:st|end)Cxn id="(\d+)"', out)
    assert held[:2] == [ident["A"], ident["B"]] and set(held[2:]) <= set(every) - set(held[:2])


def test_a_chart_cant_be_copied_here() -> None:
    beans = chart(bars(series("Beans", [1, 2], ["May", "June"])))
    data = made(chart_frame("rId11", (1, 1, 4, 3)), charts=[beans])
    with pytest.raises(AppError, match="PowerPoint"):
        after(data, {"op": "add_thing", "id": "+1", "slide": 0, "like": "s0o2"})
    [one] = own(after(data, put("s0o2", [0, 0, 400, 300])))
    assert one["type"] == "chart" and place(one) == [0, 0, 400, 300]


# What can't be

PICTURE = {
    **{"op": "add_thing", "id": "+1", "slide": 0, "picture": "ab12.png"},
    "box": [0, 0, 9, 9],
}


@pytest.mark.parametrize(
    "op",
    [
        put("s0o9", [0, 0, 1, 1]),
        put("s0o2", [0, 0, 1]),
        put("s0o2", [0, 0, -1, 1]),
        put("s0o2", ["a", 0, 1, 1]),  # type: ignore[list-item]
        put("s0o2", [1e9, 0, 1, 1]),
        put("s0o2", turn=True),
        {**put("s0o2"), "cut": [0.1, 0, 0, 0]},
        {**PICTURE, "cut": [0.5, 0, 0.5, 0]},
        {**PICTURE, "cut": [0, 0.9, 0, 0.2]},
        {**PICTURE, "cut": [-0.1, 0, 0, 0]},
        {**PICTURE, "cut": [0.1, 0]},
        {**PICTURE, "cut": "all"},
        {"op": "drop_thing", "id": "s4o2"},
        {"op": "add_thing", "id": "+1", "slide": 7, "box": [0, 0, 9, 9]},
        {"op": "add_thing", "id": "1", "slide": 0, "box": [0, 0, 9, 9]},
        {"op": "add_thing", "id": "+1", "slide": 0, "like": "s0o7"},
        {"op": "insert", "into": "+4", "id": "n1", "runs": []},
    ],
)
def test_everything_is_checked(op: Op) -> None:
    with pytest.raises(AppError) as told:
        after(talk(), op)
    assert told.value.status in (409, 422)


def test_a_picture_nobody_has_is_said_so() -> None:
    asked = {"op": "add_thing", "id": "+1", "slide": 0, "picture": "x.png", "box": [0, 0, 9, 9]}
    with pytest.raises(AppError, match="Add it again"):
        Deck(talk()).apply([asked])


def test_nothing_is_said_twice_of_a_deck_that_says_it_once() -> None:
    assert R in NS  # The spaces of what's new are those that the slide has already.
    out = part(after(talk(), {"op": "add_thing", "id": "+1", "slide": 0, "box": [0, 0, 9, 9]}))
    assert out.count("xmlns:a=") == 1 and "ns0:" not in out


# How it will look


def test_the_page_asks_how_something_looks_that_is_made_larger() -> None:
    data = made(shape((1, 1, 2, 1), "On", kind="rightArrow", look=solid("accent1")))
    [before] = own(data)
    found = Deck(data).looks([put("s0o2", [72, 72, 288, 72])])
    [now] = found["s0o2"]
    assert now["w"] == 288 and now["paths"] != before["paths"]
    # As it's in the file once that's saved.
    assert now == own(after(data, put("s0o2", [72, 72, 288, 72])))[0]


def test_and_how_a_new_one_does() -> None:
    asked = [
        {"op": "add_thing", "id": "+1", "slide": 1, "like": "s0o3"},
        put("s0o4", [0, 0, 100, 50]),
    ]
    found = Deck(talk()).looks(asked)
    assert words(found["+1"][0])[:2] == ["Sow the beans in May", "Two seeds to a pot"]
    assert place(found["s0o4"][0]) == [0, 0, 100, 50]

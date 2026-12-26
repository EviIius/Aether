"""Shapes put on slides, and the colours of those that are there. Invented decks only
(tests/decks.py)."""

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from app.errors import AppError
from app.files.drawing import shapes, variant, varied
from app.files.slide_shapes import LINES, called
from app.files.slides import Deck
from tests.decks import beds, made, shape, solid, talk

Op = dict[str, Any]
WEB = Path(__file__).parents[2] / "web/src/components/reader/shapes.ts"


def part(data: bytes, name: str = "slides/slide1.xml") -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(f"ppt/{name}").decode().replace(" />", "/>")


def after(data: bytes, *ops: Op) -> bytes:
    return Deck(data).apply(list(ops))


def own(data: bytes, slide: int = 0) -> list[dict[str, Any]]:
    return [one for one in Deck(data).model()["slides"][slide]["shapes"] if one.get("thing")]


def new(form: str, name: str = "+1", **more: Any) -> Op:
    op = {"op": "add_thing", "id": name, "slide": "0", "shape": form}
    return {**op, "box": [100, 50, 144, 90], **more}


def plain(themed: str = "", accent: str = "") -> bytes:
    """A deck with one box on it, and something else in its theme."""
    data = made(shape((1, 1, 3, 1), "Beds"), usual=True)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as archive, zipfile.ZipFile(out, "w") as copy:
        for one in archive.namelist():
            said = archive.read(one)
            if one.startswith("ppt/theme/") and one.endswith(".xml"):
                text = said.decode()
                if themed:
                    text = re.sub(
                        r"<a:objectDefaults ?/>|<a:objectDefaults>.*?</a:objectDefaults>", "", text
                    )
                    text = text.replace("</a:themeElements>", f"</a:themeElements>{themed}")
                if accent:
                    text = re.sub(r"(<a:accent1><a:srgbClr val=\")\w+", rf"\g<1>{accent}", text)
                said = text.encode()
            copy.writestr(one, said)
    return out.getvalue()


def test_a_new_shape_has_words_in_its_middle() -> None:
    data = after(
        plain(),
        new("roundRect"),
        {"op": "insert", "id": "n1", "into": "+1", "like": "+1", "runs": [{"text": "Sort them"}]},
    )
    one = own(data)[-1]
    assert (one["type"], one["fill"], one["anchor"]) == ("text", "#4472C4", "middle")
    assert [one[key] for key in "xywh"] == [100, 50, 144, 90]
    assert one["radius"] > 10 and "line" not in one
    [words] = one["paragraphs"]
    assert words["align"] == "center" and words["color"] == "#FFFFFF"
    assert words["runs"][0]["text"] == "Sort them"
    assert 'name="Rectangle: Rounded Corners ' in part(data)


def test_what_the_page_offers_is_known_here() -> None:
    forms = re.findall(r'one\(\s*"(\w+)"', WEB.read_text())
    assert len(forms) == len(set(forms)) == 24
    assert set(forms) - set(LINES) <= set(shapes())
    assert "Shape" not in {called(form) for form in forms}
    data = after(plain(), *(new(form, f"+{n}") for n, form in enumerate(forms, 1)))
    found = own(data)[1:]
    assert len(found) == 24
    assert {one["type"] for one in found} == {"text", "line"}
    # Each is seen: it's filled, or it's a line.
    assert all(one.get("fill") or one["line"]["color"] for one in found)


def test_lines_have_their_arrows() -> None:
    data = after(plain(), *(new(form, f"+{n}") for n, form in enumerate(LINES, 1)))
    ends = {
        form: ("head" in one["line"], "tail" in one["line"])
        for form, one in zip(LINES, own(data)[1:], strict=True)
    }
    assert ends == {
        "line": (False, False),
        "arrow": (False, True),
        "arrows": (True, True),
        "elbow": (False, True),
        "curve": (False, True),
    }
    assert {one["line"]["width"] for one in own(data)[1:]} == {1.5}


def test_how_it_will_look_is_told_with_its_levels() -> None:
    found = Deck(plain()).looks([new("can")])
    [one] = found["+1"]
    levels = found["levels"][one["levels"]]
    assert len(levels) == 9 and levels[0]["run"]["color"] == "#FFFFFF"
    assert one["paragraphs"][0]["own"] == {"align": "center"}
    # They're there already for anything else.
    moved = {"op": "put_thing", "id": own(plain())[0]["thing"], "box": [9, 9, 99, 99]}
    assert "levels" not in Deck(plain()).looks([moved])


def test_words_on_something_light_are_dark() -> None:
    light = own(after(plain(accent="FFE08A"), new("rect")))[-1]
    assert (light["fill"], light["paragraphs"][0]["color"]) == ("#FFE08A", "#000000")


DEFAULTS = (
    '<a:objectDefaults><a:spDef><a:spPr><a:solidFill><a:srgbClr val="F2E9DC"/></a:solidFill>'
    '<a:ln w="19050"><a:solidFill><a:srgbClr val="7A5C3E"/></a:solidFill></a:ln></a:spPr>'
    '<a:bodyPr lIns="36000" anchor="b"/><a:lstStyle><a:defPPr algn="r"><a:defRPr sz="1400" b="1"/>'
    '</a:defPPr></a:lstStyle></a:spDef><a:lnDef><a:spPr><a:ln w="38100"><a:solidFill>'
    '<a:srgbClr val="7A5C3E"/></a:solidFill><a:prstDash val="dash"/></a:ln></a:spPr><a:bodyPr/>'
    "<a:lstStyle/></a:lnDef></a:objectDefaults>"
)


def test_a_deck_says_how_its_new_shapes_look() -> None:
    data = after(
        plain(DEFAULTS),
        new("rect"),
        new("arrow", "+2"),
        {"op": "insert", "id": "n1", "into": "+1", "like": "+1", "runs": [{"text": "Beds"}]},
    )
    _, box, arrow = own(data)
    assert (box["fill"], box["line"]["color"], box["line"]["width"]) == ("#F2E9DC", "#7A5C3E", 1.5)
    assert (box["anchor"], box["paragraphs"][0]["align"]) == ("bottom", "right")
    assert box["paragraphs"][0]["color"] == "#000000"  # White wouldn't be seen on that.
    assert (arrow["line"]["width"], arrow["line"]["color"]) == (3, "#7A5C3E")
    assert arrow["line"]["dash"] and arrow["line"]["tail"]["type"] == "triangle"


def test_words_in_a_new_shape_say_what_the_deck_has_them_say() -> None:
    """The page calls what they say by the shape's name, which may have gone since."""
    big = (
        "<a:objectDefaults><a:spDef><a:spPr/><a:bodyPr/><a:lstStyle><a:defPPr>"
        '<a:defRPr sz="2800" b="1"/></a:defPPr></a:lstStyle></a:spDef></a:objectDefaults>'
    )
    data = plain(big)
    lines = [
        {"op": "insert", "id": "n1", "into": "+2", "like": "+2"},
        {"op": "insert", "id": "n2", "after": "n1", "like": "+1"},
        {"op": "insert", "id": "n3", "after": "n2", "like": "+2"},
    ]
    runs = [
        [{"text": "Rakes", "b": True, "as": "+2:0"}],
        [{"text": "Hoes", "as": "+1:0"}],  # Somebody has taken that away again.
        [{"text": "", "b": True, "as": "+2:0"}],
    ]
    ops = [{**line, "runs": run} for line, run in zip(lines, runs, strict=True)]
    one = own(after(data, new("rect", "+2"), *ops))[-1]
    assert [para["size"] for para in one["paragraphs"]] == [28, 28, 28]
    assert [para["runs"][0].get("b") for para in one["paragraphs"][:2]] == [True, None]
    assert one["paragraphs"][2]["end"] == {"size": 28, "b": True}
    told = Deck(data).looks([new("rect")])["+1"]
    assert told[0]["paragraphs"][0]["end"] == {"size": 28, "b": True}


def test_colours_of_what_is_there() -> None:
    """The first box is filled by the theme's style, the arrow is a shape, the line holds on to
    two of them, and the picture has nothing around it."""
    data = beds()
    names = {one["thing"]: one for one in own(data)}
    sort, line = "s0o3", next(name for name, one in names.items() if one["type"] == "line")
    gate = next(name for name, one in names.items() if one["type"] == "picture")
    palette = Deck(data).model()["slides"][0]["palette"]
    tint = palette[12]  # The first accent, 80 % lighter.
    data = after(
        data,
        {"op": "put_thing", "id": sort, "fill": tint, "line": "#C00000", "width": 2.25},
        {"op": "put_thing", "id": line, "line": palette[5], "width": 4},
        {"op": "put_thing", "id": gate, "line": "#112233"},
    )
    now = {one["thing"]: one for one in own(data)}
    assert now[sort]["fill"] == tint
    assert now[sort]["line"] == {"color": "#C00000", "width": 2.25}
    assert (now[line]["line"]["color"], now[line]["line"]["width"]) == (palette[5], 4)
    assert now[line]["start"] == names[line]["start"]
    assert now[gate]["line"] == {"color": "#112233", "width": 0.75}
    xml = part(data)
    # The theme's are called by its names, so that they go with it.
    assert '<a:schemeClr val="accent1"><a:lumMod val="20000"/><a:lumOff val="80000"/>' in xml
    assert '<a:schemeClr val="accent2"/>' in xml and '<a:srgbClr val="C00000"/>' in xml

    data = after(data, {"op": "put_thing", "id": sort, "fill": "", "line": ""})
    bare = {one["thing"]: one for one in own(data)}[sort]
    assert bare["fill"] == "" and "line" not in bare


@pytest.mark.parametrize(
    "said",
    [{"fill": "red"}, {"fill": "#12345"}, {"line": 7}, {"width": -1}, {"width": "2"}],
)
def test_no_colours_at_all(said: Op) -> None:
    with pytest.raises(AppError):
        after(beds(), {"op": "put_thing", "id": "s0o3", **said})


def test_what_has_no_colours_of_its_own() -> None:
    data = talk()
    table = next(one["thing"] for one in own(data) if one["type"] == "table")
    with pytest.raises(AppError, match="only be coloured in PowerPoint"):
        after(data, {"op": "put_thing", "id": table, "fill": "#112233"})
    gate = next(one["thing"] for one in own(beds()) if one["type"] == "picture")
    with pytest.raises(AppError, match="only be coloured in PowerPoint"):
        after(beds(), {"op": "put_thing", "id": gate, "fill": "#112233"})
    assert not any("plain" in one for one in Deck(beds()).model()["slides"][0]["things"])


def test_there_are_no_such_shapes() -> None:
    with pytest.raises(AppError, match="no such shape"):
        after(plain(), new("heptapus"))


def test_lines_that_are_like_something_that_has_gone() -> None:
    """A copy of a new shape says that its lines are like those of the other, which may have been
    taken away again."""
    lines: list[Op] = [
        {"op": "insert", "id": "n1", "into": "+2", "like": "+1", "runs": [{"text": "One"}]},
        {"op": "insert", "id": "n2", "after": "n1", "like": "+1", "runs": [{"text": "Two"}]},
        {"op": "insert", "id": "n3", "after": "n2", "like": "+1", "runs": []},
    ]
    one = own(after(plain(), new("cube", "+2"), *lines))[-1]
    looks = [(para["align"], para["color"]) for para in one["paragraphs"]]
    assert looks == [("center", "#FFFFFF")] * 3


@pytest.mark.parametrize("accent", ["2DA2BF", "4472C4", "E8E8E8", "0E2841", "7F7F7F", "C00001"])
def test_a_variant_is_the_same_once_the_file_says_so(accent: str) -> None:
    data = plain(accent=accent)
    palette = Deck(data).model()["slides"][0]["palette"]
    tones = [one for one in dict.fromkeys(palette[4::8])]
    ops = [new("rect", f"+{n}", fill=one) for n, one in enumerate(tones, 1)]
    assert [one["fill"] for one in own(after(data, *ops))[1:]] == tones


def test_the_variants_powerpoint_offers() -> None:
    assert [variant("#4472C4", *by) for by in varied("#4472C4")] == [
        *("#DAE3F3", "#B4C7E7", "#8FAADC", "#2F5597", "#203864"),
    ]
    assert [variant("#FFFFFF", *by) for by in varied("#FFFFFF")][:2] == ["#F2F2F2", "#D9D9D9"]
    assert [variant("#000000", *by) for by in varied("#000000")][:2] == ["#808080", "#595959"]


def test_a_shape_keeps_its_ground_when_another_deck_colour_is_chosen() -> None:
    data = made(shape((1, 1, 3, 1), "Beds", look=solid("accent1")), usual=True)
    [one] = own(data)
    data = after(data, {"op": "put_thing", "id": one["thing"], "width": 3, "line": "#000000"})
    assert own(data)[0]["fill"] == one["fill"]

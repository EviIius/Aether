"""PowerPoint slides as PowerPoint shows them: tables, shapes, the deck's own design and charts,
with their words still there to type into. Invented decks only (tests/decks.py)."""

import io
import json
import math
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest
from PIL import Image

from app.documents.extract import extract
from app.files.drawing import inside, outline
from app.files.drawing import shapes as outlines
from app.files.slide_charts import ticks
from app.files.slide_model import numbered, told
from app.files.slides import Deck
from tests.decks import (
    ROTA,
    A,
    bars,
    chart,
    chart_frame,
    made,
    paragraphs,
    rels,
    season,
    series,
    shape,
    solid,
    table,
)


def shapes(data: bytes, slide: int = 0) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = Deck(data).model()["slides"][slide]["shapes"]
    return found


def words(cell: dict[str, Any]) -> str:
    return "\n".join("".join(r["text"] for r in p["runs"]) for p in cell["paragraphs"])


def rows(data: bytes) -> list[list[str]]:
    [grid] = [one for one in shapes(data) if one["type"] == "table"]
    return [[words(cell) for cell in row["cells"]] for row in grid["rows"]]


def part(data: bytes, name: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name).decode()


# Tables


def test_a_table_has_the_look_of_its_style() -> None:
    """A styled table says nothing of its colours in the file: they come from its style."""
    [grid] = shapes(made(table(ROTA)))
    assert (grid["type"], grid["cols"], grid["head"]) == ("table", [144.0] * 3, True)
    head, first, second = grid["rows"]
    assert [words(cell) for cell in head["cells"]] == ROTA[0] and head["h"] == 36
    assert {cell["fill"] for cell in head["cells"]} == {"#4472C4"}
    top = head["cells"][0]["paragraphs"][0]
    assert (top["color"], top["bold"], top["size"]) == ("#FFFFFF", True, 18)
    # The rows take turns; both are tints of the same colour.
    assert first["cells"][0]["fill"] != second["cells"][0]["fill"]
    assert first["cells"][0]["paragraphs"][0]["color"] == "#000000"
    assert not first["cells"][0]["paragraphs"][0].get("bold")
    # Without a style there's only what the cells say themselves.
    plain = table(
        ROTA,
        style="{2D5ABB26-0587-4C30-8999-92F81FD0307C}",
        flags="",
        looks={(1, 1): solid("accent6", '<a:lumMod val="40000"/><a:lumOff val="60000"/>')},
    )
    [grid] = shapes(made(plain))
    fills = [[cell["fill"] for cell in row["cells"]] for row in grid["rows"]]
    assert fills == [["", "", ""], ["", "#C5E0B4", ""], ["", "", ""]] and "head" not in grid


def test_merged_cells_are_one_cell() -> None:
    merged = table(
        [["Who waters when", "", ""], ["1 and 2", "Avery", "Blake"], ["", "Casey", "Drew"]],
        cells={
            (0, 0): ' gridSpan="3"',
            (0, 1): ' hMerge="1"',
            (0, 2): ' hMerge="1"',
            (1, 0): ' rowSpan="2"',
            (2, 0): ' vMerge="1"',
        },
    )
    [grid] = shapes(made(merged))
    held = [
        [(words(c), c.get("span", 1), c.get("down", 1)) for c in r["cells"]] for r in grid["rows"]
    ]
    assert held == [
        [("Who waters when", 3, 1)],
        [("1 and 2", 1, 2), ("Avery", 1, 1), ("Blake", 1, 1)],
        [("Casey", 1, 1), ("Drew", 1, 1)],
    ]
    # Which row a merged one belongs to isn't Aether's to guess.
    ident = grid["rows"][2]["cells"][0]["paragraphs"][0]["id"]
    for op in ({"op": "add_row", "after": ident, "id": "n"}, {"op": "delete_row", "id": ident}):
        with pytest.raises(Exception, match="merged cells"):
            Deck(made(merged)).apply([op])


def test_typing_into_a_cell_changes_that_cell_only() -> None:
    data = made(table(ROTA))
    [grid] = shapes(data)
    ident = [[c["paragraphs"][0]["id"] for c in row["cells"]] for row in grid["rows"]]
    edited = Deck(data).apply(
        [
            {"op": "set", "id": ident[2][2], "runs": [{"text": "Drew"}]},
            {"op": "set", "id": ident[0][1], "runs": [{"text": "Waters first", "b": True}]},
        ]
    )
    assert rows(edited) == [
        ["Week", "Waters first", "Turns the compost"],
        ROTA[1],
        ["2", "Casey", "Drew"],
    ]
    # The head is bold because it's the head: that isn't written into the file.
    assert ' b="' not in part(edited, "ppt/slides/slide1.xml")
    slanted = Deck(data).apply(
        [{"op": "set", "id": ident[0][0], "runs": [{"text": "Week", "b": False, "i": True}]}]
    )
    assert re.search(r'<a:rPr[^>]* b="0"[^>]* i="1"', part(slanted, "ppt/slides/slide1.xml"))
    assert shapes(slanted)[0]["rows"][0]["cells"][0]["paragraphs"][0]["runs"] == [
        {"text": "Week", "b": False, "i": True}
    ]


def test_rows_are_added_and_deleted() -> None:
    data = made(table(ROTA))
    [grid] = shapes(data)
    ident = [row["cells"][0]["paragraphs"][0]["id"] for row in grid["rows"]]
    more = Deck(data).apply(
        [
            {
                "op": "add_row",
                "after": ident[2],
                "id": "n1",
                "cells": [[{"text": "3"}], [{"text": "Mara"}]],
            },
            {"op": "add_row", "after": "n1", "id": "n2", "cells": [[{"text": "4"}]]},
            {"op": "add_row", "after": ident[0], "id": "n3", "cells": [[{"text": "0"}]]},
            {"op": "delete_row", "id": ident[1]},
        ]
    )
    assert rows(more) == [ROTA[0], ["0", "", ""], ROTA[2], ["3", "Mara", ""], ["4", "", ""]]
    [after] = shapes(more)
    # A row after the head looks like the rows, not like the head; the frame grew with them.
    assert not after["rows"][1]["cells"][0]["paragraphs"][0].get("bold")
    assert after["h"] == grid["h"] + 2 * 36
    marks = re.findall(r'rowId [^>]*val="(\d+)"', part(more, "ppt/slides/slide1.xml"))
    assert len(marks) == len(set(marks)) == 5
    with pytest.raises(Exception, match="3 columns"):
        Deck(data).apply(
            [{"op": "add_row", "after": ident[1], "id": "n", "cells": [[{"text": "x"}]] * 4}]
        )
    # Without its last row a table is gone.
    alone = made(shape((1, 1, 4, 1), "Rota") + table([["Avery"]], at=(1, 3)))
    ident_alone = shapes(alone)[1]["rows"][0]["cells"][0]["paragraphs"][0]["id"]
    left = shapes(Deck(alone).apply([{"op": "delete_row", "id": ident_alone}]))
    assert [one["type"] for one in left] == ["text"]


# Shapes


def test_shapes_have_their_outline_colours_and_lines() -> None:
    tint = '<a:lumMod val="60000"/><a:lumOff val="40000"/>'
    slide = (
        shape((1, 1, 2, 1), "Sort", kind="roundRect", look=solid("accent1", tint))
        + shape((4, 1, 2, 1), "Sow", kind="ellipse", look=solid("C0392B"))
        + shape(
            (7, 1, 2, 1),
            kind="chevron",
            look="<a:noFill/>" + f'<a:ln w="28575">{solid("tx1")}<a:prstDash val="dash"/></a:ln>',
        )
        + shape(
            (1, 3, 2, 1),
            look='<a:gradFill><a:gsLst><a:gs pos="0"><a:srgbClr val="FF0000"/></a:gs>'
            '<a:gs pos="100000"><a:srgbClr val="0000FF"><a:alpha val="50000"/></a:srgbClr></a:gs>'
            '</a:gsLst><a:lin ang="5400000"/></a:gradFill>',
        )
        + shape((4, 3, 2, 1), kind="noSuchShape", look=solid("bg2", '<a:shade val="50000"/>'))
    )
    rounded, oval, arrow, shaded, unknown = shapes(made(slide))
    assert (rounded["fill"], rounded["radius"]) == ("#8FAADC", 12)
    assert oval["fill"] == "#C0392B" and len(oval["paths"]) == 1 and "A" in oval["paths"][0]["d"]
    assert not arrow.get("fill") and arrow["line"]["color"] == "#000000"
    assert arrow["line"]["width"] == 2.25 and arrow["line"]["dash"]
    assert (
        shaded["fill"].startswith("linear-gradient(") and "rgba(0, 0, 255, 0.5)" in shaded["fill"]
    )
    # An outline Aether doesn't know is a plain box, not nothing.
    assert unknown["fill"].startswith("#") and not unknown.get("paths")


def test_the_decks_design_is_seen_but_not_in_the_way() -> None:
    """A band and words on the master are on every slide. They aren't the slide's own: nobody
    can type into them, and a model doesn't read them again and again."""
    band = shape((0, 0, 13.333, 0.4), "Garden co-op", look=solid("accent2"), name="Band")
    data = made(shape((1, 1, 6, 1), "Plots open in May"), shape((1, 1, 6, 1), "Costs"), design=band)
    for slide, own in enumerate(("Plots open in May", "Costs")):
        design, mine = shapes(data, slide)
        assert design["fixed"] and design["design"] and design["fill"] == "#ED7D31"
        assert words(design) == "Garden co-op" and not design["paragraphs"][0]["id"]
        assert words(mine) == own and mine["paragraphs"][0]["id"] == f"s{slide}p0"
        assert list(told(Deck(data).model()["slides"][slide])) == [own]
    # A slide can say it goes without.
    alone = made(shape((1, 1, 6, 1), "Costs"), design=band, slide_flags=' showMasterSp="0"')
    assert [words(one) for one in shapes(alone)] == ["Costs"]


def test_a_dark_deck_is_dark() -> None:
    data = made(
        shape((1, 1, 6, 1), "On a dark ground"),
        mapping="bg1=dk1 tx1=lt1",
        ground=solid("bg1", '<a:lumMod val="85000"/><a:lumOff val="15000"/>'),
    )
    slide = Deck(data).model()["slides"][0]
    assert slide["background"] == "#262626"
    assert slide["shapes"][0]["paragraphs"][0]["color"] == "#FFFFFF"


def test_numbers_count_on() -> None:
    def point(text: str, kind: str = "arabicPeriod", level: int = 0, start: str = "") -> str:
        sign = f'<a:buAutoNum type="{kind}"{start}/>' if kind else "<a:buNone/>"
        return (
            f'<a:p><a:pPr lvl="{level}" marL="457200" indent="-457200">{sign}</a:pPr>'
            f"<a:r><a:rPr/><a:t>{text}</a:t></a:r></a:p>"
        )

    listed = "".join(
        [
            point("Sort the seeds"),
            point("By month", "alphaLcParenR", 1),
            point("By plot", "alphaLcParenR", 1),
            point("Sow"),
            point("A pause", ""),
            point("Plant out", start=' startAt="7"'),
            point("Water", start=' startAt="7"'),
        ]
    )
    [box] = shapes(made(shape((1, 1, 6, 4), text=listed)))
    assert [one["bullet"] for one in box["paragraphs"]] == ["1.", "a)", "b)", "2.", "", "7.", "8."]
    # The page counts on from what it's told, while one types.
    counts = [one.get("count") for one in box["paragraphs"]]
    assert counts[1] == ["alphaLcParenR", 1] and counts[4] is None
    assert counts[6] == ["arabicPeriod", 7]
    assert [numbered(n, "alphaUcPeriod") for n in (1, 26, 27)] == ["A.", "Z.", "AA."]
    assert numbered(14, "romanLcParenBoth") == "(xiv)" and numbered(3, "arabicPlain") == "3"


def test_links_have_their_own_colour() -> None:
    linked = (
        '<a:p><a:r><a:rPr lang="en-US"/><a:t>Order at </a:t></a:r><a:r><a:rPr lang="en-US">'
        '<a:hlinkClick r:id="rId20"/></a:rPr><a:t>the seed shop</a:t></a:r></a:p>'
    )
    data = made(shape((1, 1, 6, 1), text=linked), links={"rId20": "https://seeds.example/orders"})
    [box] = shapes(data)
    assert box["paragraphs"][0]["color"] == "#000000"
    assert box["paragraphs"][0]["runs"] == [
        {"text": "Order at "},
        {
            "text": "the seed shop",
            "color": "#0563C1",
            "rid": "rId20",
            "link": "https://seeds.example/orders",
        },
    ]
    # Typing beside a link leaves it a link.
    runs = [{"text": "Order early at "}, {"text": "the seed shop"}]
    edited = Deck(data).apply([{"op": "set", "id": "s0p0", "runs": runs}])
    assert shapes(edited)[0]["paragraphs"][0]["runs"][-1]["link"] == "https://seeds.example/orders"


def test_newer_pictures_of_a_thing_dont_shift_the_places_of_words() -> None:
    """A slide may hold a shape twice, the second one for older PowerPoints. An answer that names
    a paragraph means the same one as before."""
    twice = (
        "<mc:AlternateContent "
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:Choice xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" '
        'Requires="p14">'
        + shape((1, 1, 4, 1), "The new way")
        + "</mc:Choice><mc:Fallback>"
        + shape((1, 1, 4, 1), "The old way")
        + "</mc:Fallback></mc:AlternateContent>"
    )
    data = made(twice + shape((1, 3, 4, 1), "After it"))
    seen = shapes(data)
    assert [words(one) for one in seen] == ["The old way", "After it"]
    ident = seen[1]["paragraphs"][0]["id"]
    edited = Deck(data).apply([{"op": "set", "id": ident, "runs": [{"text": "Changed"}]}])
    assert [words(one) for one in shapes(edited)] == ["The old way", "Changed"]
    assert "The new way" in part(edited, "ppt/slides/slide1.xml")


def test_the_nearest_place_that_says_something_counts() -> None:
    """The master's title has no fill of its own. A title on a slide that names one of the
    theme's styles has that one's fill, line and letters all the same."""
    named = (
        '<p:style><a:lnRef idx="2"><a:schemeClr val="accent2"/></a:lnRef>'
        '<a:fillRef idx="1"><a:schemeClr val="accent1"/></a:fillRef><a:effectRef idx="0"/>'
        '<a:fontRef idx="major"><a:schemeClr val="lt1"/></a:fontRef></p:style>'
    )
    seat = '<p:ph type="title"/>'
    plain = shape(
        (1, 1, 6, 1), "Click to edit", seat=seat, look="<a:noFill/><a:ln><a:noFill/></a:ln>"
    )
    data = made(
        shape((1, 1, 6, 1), "Session one", seat=seat, style=named),
        shape((1, 1, 6, 1), "Session two", seat=seat),
        design=plain,
        layout=plain,
    )
    [first], [second] = shapes(data, 0), shapes(data, 1)
    assert (first["fill"], first["line"]["color"]) == ("#4472C4", "#ED7D31")
    assert (first["paragraphs"][0]["color"], first["paragraphs"][0]["font"]) == (
        "#FFFFFF",
        "Calibri Light",
    )
    assert second["fill"] == "" and "line" not in second
    assert second["paragraphs"][0]["color"] == "#000000"


def test_signs_look_like_the_words_after_them() -> None:
    def point(run: str, sign: str = "", words: str = "Water") -> str:
        return (
            f'<a:p><a:pPr marL="342900" indent="-342900">{sign}</a:pPr><a:r><a:rPr{run}</a:rPr>'
            f"<a:t>{words}</a:t></a:r></a:p>"
        )

    red = f' sz="1800" b="1" i="1">{solid("C0392B")}'
    letters = {"§": "▪", "\uf0d8": "➢", "ü": "✔", "\uf0b7": "•"}
    listed = [
        point(red, '<a:buAutoNum type="arabicPeriod"/>'),
        point(red, '<a:buClr><a:srgbClr val="2E7D32"/></a:buClr><a:buSzPct val="50000"/>'
              '<a:buChar char="•"/>'),
        *(point(">", f'<a:buFont typeface="Wingdings"/><a:buChar char="{n}"/>') for n in letters),
        point(">", '<a:buFont typeface="Wingdings 3"/><a:buChar char="}"/>'),
    ]  # fmt: skip
    [box] = shapes(made(shape((1, 1, 6, 4), text="".join(listed))))
    number, dot, *symbols = box["paragraphs"]
    assert number["bullet"] == "1." and number["bullet_color"] == "#C0392B"
    assert number["bullet_bold"] and number["bullet_italic"] and "bullet_size" not in number
    assert (dot["bullet_color"], dot["bullet_size"]) == ("#2E7D32", 0.5)
    assert [one["bullet"] for one in symbols] == [*letters.values(), "▸"]
    assert "bullet_font" not in symbols[0]


def test_empty_lines_are_as_high_as_they_say() -> None:
    small = '<a:rPr lang="en-US" sz="600"/>'
    words = (
        f"<a:p><a:br>{small}</a:br><a:r>{small}<a:t>Below an empty line</a:t></a:r>"
        f"<a:br>{small}</a:br></a:p>"
    )
    arabic = '<a:p><a:pPr algn="r" rtl="1"/><a:r><a:rPr/><a:t>من اليمين</a:t></a:r></a:p>'
    [box] = shapes(made(shape((1, 1, 6, 1), text=words + arabic)))
    first, second = box["paragraphs"]
    assert first["size"] == 6 and [run["text"] for run in first["runs"]] == [
        "\n",
        "Below an empty line\n",
    ]
    assert {run["size"] for run in first["runs"]} == {6}
    assert second["rtl"] and second["align"] == "right" and "rtl" not in first


def picture(size: tuple[int, int] = (48, 24)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "#2E7D32").save(out, "PNG")
    return out.getvalue()


def test_pictures_fill_shapes_as_tiles_or_cut() -> None:
    def filled(how: str, blip: str = "") -> str:
        return f'<a:blipFill><a:blip r:embed="rId31">{blip}</a:blip>{how}</a:blipFill>'

    data = made(
        shape((1, 1, 2, 1), look=filled('<a:tile sx="50000" sy="50000" tx="127000" ty="0"/>'))
        + shape((4, 1, 2, 1), look=filled("<a:stretch><a:fillRect/></a:stretch>"))
        + shape(
            (7, 1, 2, 1),
            look=filled(
                '<a:srcRect l="25000" r="25000"/><a:stretch><a:fillRect/></a:stretch>',
                '<a:alphaModFix amt="40000"/>',
            ),
        ),
        more=[("image", "media/image1.png", picture())],
    )
    tiled, whole, cut = shapes(data)
    # 48 by 24 pixels are 36 by 18 points, laid at half their size.
    assert tiled["put"] == [10, 0, 18, 9] and tiled["tiles"]
    assert whole["image"] == "ppt/media/image1.png" and "put" not in whole
    assert cut["put"] == [-72, 0, 288, 72] and cut["opacity"] == 0.4 and "tiles" not in cut


def test_a_picture_no_page_can_show_is_a_box() -> None:
    pic = (
        '<p:pic><p:nvPicPr><p:cNvPr id="7" name="From Excel"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rId31"/></p:blipFill><p:spPr><a:xfrm><a:off x="0" y="0"/>'
        '<a:ext cx="914400" cy="914400"/></a:xfrm></p:spPr></p:pic>'
    )
    data = made(pic, more=[("image", "media/image1.emf", b"\x01\x00\x00\x00")])
    [box] = shapes(data)
    assert (box["type"], box["label"]) == ("other", "Picture")


def test_every_shape_of_powerpoint_has_an_outline() -> None:
    """All of them, small and large, flat and upright: paths a page can draw."""
    name = '<x xmlns:a="{}"><a:prstGeom prst="{}"><a:avLst/></a:prstGeom></x>'
    assert len(outlines()) == 187
    for kind in outlines():
        node = ET.fromstring(name.format(A, kind))
        for w, h in ((200, 100), (30, 140), (0, 50)):
            made_of = outline(node, w, h)
            for one in made_of.get("paths", []):
                assert re.fullmatch(r"(?:[MLCQAZ][-\d. e]*)+", one["d"]), (kind, one["d"])
                assert "nan" not in one["d"] and "inf" not in one["d"]
            left, top, right, bottom = inside(node, w, h)
            assert all(map(math.isfinite, (left, top, right, bottom))), kind
    can = outline(ET.fromstring(name.format(A, "can")), 100, 80)["paths"]
    assert [one.get("shade") for one in can] == [None, 0.4, None]
    assert outline(ET.fromstring(name.format(A, "rect")), 10, 10) == {}
    # A quarter of a flat oval begins and ends where the oval is.
    pie = '<x xmlns:a="{}"><a:prstGeom prst="pie"><a:avLst><a:gd name="adj1" fmla="val 0"/>' \
          '<a:gd name="adj2" fmla="val 2700000"/></a:avLst></a:prstGeom></x>'  # fmt: skip
    [slice_] = outline(ET.fromstring(pie.format(A)), 200, 100)["paths"]
    assert slice_["d"].startswith("M200 50") and "144.72 94.72" in slice_["d"]


# Diagrams

DSP = "http://schemas.microsoft.com/office/drawing/2008/diagram"
DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
DRAWING = "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing"


def diagram_frame() -> str:
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="60" name="Diagram"/>'
        "<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr><p:xfrm>"
        '<a:off x="914400" y="914400"/><a:ext cx="4572000" cy="2743200"/></p:xfrm><a:graphic>'
        f'<a:graphicData uri="{DGM}"><dgm:relIds xmlns:dgm="{DGM}" r:dm="rId31"/>'
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )


def diagram_data() -> str:
    def node(ident: str, words: str, kind: str = "") -> str:
        said = f' type="{kind}"' if kind else ""
        return (
            f'<dgm:pt modelId="{ident}"{said}><dgm:t><a:bodyPr/><a:p><a:r><a:t>{words}</a:t></a:r>'
            "</a:p></dgm:t></dgm:pt>"
        )

    links = [("0", 0, "1"), ("0", 1, "2"), ("1", 0, "3")]
    return (
        f'<dgm:dataModel xmlns:dgm="{DGM}" xmlns:a="{A}"><dgm:ptLst>'
        + node("0", "", "doc")
        + node("1", "Sort the seeds")
        + node("2", "Sow in trays")
        + node("3", "By month")
        + node("9", "between", "sibTrans")
        + "</dgm:ptLst><dgm:cxnLst>"
        + "".join(f'<dgm:cxn modelId="c{n}" srcId="{a}" destId="{c}" srcOrd="{b}"/>'
                  for n, (a, b, c) in enumerate(links))
        + "</dgm:cxnLst></dgm:dataModel>"
    )  # fmt: skip


def test_a_diagram_is_drawn_from_what_powerpoint_drew() -> None:
    step = (
        f'<dsp:drawing xmlns:dsp="{DSP}" xmlns:a="{A}"><dsp:spTree><dsp:sp><dsp:nvSpPr/><dsp:spPr>'
        '<a:xfrm><a:off x="0" y="0"/><a:ext cx="1828800" cy="914400"/></a:xfrm>'
        f'<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>{solid("accent6")}</dsp:spPr>'
        f"<dsp:txBody><a:bodyPr/><a:lstStyle/>{paragraphs('Sort the seeds')}</dsp:txBody>"
        '<dsp:txXfrm><a:off x="0" y="457200"/><a:ext cx="914400" cy="457200"/></dsp:txXfrm>'
        "</dsp:sp></dsp:spTree></dsp:drawing>"
    )
    parts = [
        ("diagramData", "diagrams/data1.xml", diagram_data()),
        (DRAWING, "diagrams/drawing1.xml", step),
    ]
    data = made(diagram_frame(), more=parts)
    [oval] = shapes(data)
    assert (oval["x"], oval["w"], oval["fill"]) == (72, 144, "#70AD47")
    # Its words stand where the drawing says, not in the middle of the oval.
    assert oval["insets"] == [7.2, 36 + 3.6, 72 + 7.2, 3.6]
    assert oval["fixed"] and "design" not in oval and not oval["paragraphs"][0]["id"]
    assert list(told(Deck(data).model()["slides"][0])) == ["Sort the seeds"]


def test_a_diagram_without_a_drawing_says_its_words() -> None:
    empty = f'<dsp:drawing xmlns:dsp="{DSP}"><dsp:spTree/></dsp:drawing>'
    for parts in (
        [("diagramData", "diagrams/data1.xml", diagram_data())],
        [
            ("diagramData", "diagrams/data1.xml", diagram_data()),
            (DRAWING, "diagrams/drawing1.xml", empty),
        ],
    ):
        [box] = shapes(made(diagram_frame(), more=parts))
        assert [(words({"paragraphs": [one]}), one["level"]) for one in box["paragraphs"]] == [
            ("Sort the seeds", 0),
            ("By month", 1),
            ("Sow in trays", 0),
        ]
        assert box["fixed"] and all(one["locked"] for one in box["paragraphs"])


# Charts

MONTHS = ["June", "July", "August"]


def drawn(xml: str, size: tuple[float, float] = (6, 4)) -> dict[str, Any]:
    [one] = shapes(made(chart_frame("rId11", (1, 1, *size)), charts=[xml]))
    assert one["type"] == "chart"
    found: dict[str, Any] = one["chart"]
    return found


def test_a_chart_comes_with_its_numbers() -> None:
    labels = '<c:dLbls><c:numFmt formatCode="0.0" sourceLinked="0"/><c:showVal val="1"/></c:dLbls>'
    found = drawn(
        chart(
            bars(
                series("Tomatoes", [4, 18, 31], MONTHS),
                series("Peppers", [2, None, 14], MONTHS, at=1),
                more=labels,
            ),
            title="Harvest in kilos",
            legend="b",
            category_axis="<c:title><c:tx><c:rich><a:p><a:r><a:t>Month</a:t></a:r></a:p></c:rich></c:tx></c:title>",
        )
    )
    assert (found["title"], found["legend"], found["categories"]) == (
        "Harvest in kilos",
        "b",
        MONTHS,
    )
    [plot] = found["plots"]
    assert (plot["kind"], plot["across"], plot["gap"]) == ("bar", False, 1)
    first, second = plot["series"]
    assert (first["name"], first["color"], first["values"]) == ("Tomatoes", "#4472C4", [4, 18, 31])
    assert (second["color"], second["values"]) == ("#ED7D31", [2, None, 14])
    assert first["labels"] == ["4.0", "18.0", "31.0"] and second["labels"] == ["2.0", "", "14.0"]
    assert [text for _, text in found["value"]["ticks"]][0] == "0"
    assert found["value"]["ticks"][-1][0] >= 31 and found["value"]["grid"]
    across = {key: found["across"][key] for key in ("hidden", "turn", "title", "back", "grid")}
    assert across == {"hidden": False, "turn": 0, "title": "Month", "back": False, "grid": False}
    json.dumps(found, allow_nan=False)


def test_stacks_and_shares() -> None:
    rows = [series("Tomatoes", [4, 18, 31], MONTHS), series("Basil", [6, 7, 5], MONTHS, at=1)]
    summed = drawn(chart(bars(*rows, grouping="stacked")))
    assert summed["plots"][0]["stack"] == "sum" and summed["value"]["ticks"][-1][0] >= 36
    shared = drawn(chart(bars(*rows, grouping="percentStacked", across=True)))
    assert shared["plots"][0]["stack"] == "share" and shared["plots"][0]["across"]
    assert shared["value"]["ticks"][0] == (0, "0%") and shared["value"]["ticks"][-1] == (1, "100%")


def test_a_pie_says_each_share() -> None:
    pie = (
        '<c:pieChart><c:varyColors val="1"/>'
        + series(
            "Costs",
            [35, 40, 25],
            ["Seeds", "Soil", "Tools"],
            more=f'<c:dPt><c:idx val="1"/><c:spPr>{solid("C0392B")}</c:spPr></c:dPt>',
        )
        + '<c:dLbls><c:showCatName val="1"/><c:showPercent val="1"/></c:dLbls></c:pieChart>'
    )
    found = drawn(chart(pie, axes=False, legend="r"))
    [costs] = found["plots"][0]["series"]
    assert costs["colors"] == {"0": "#4472C4", "1": "#C0392B", "2": "#A5A5A5"}
    assert costs["labels"] == ["Seeds 35%", "Soil 40%", "Tools 25%"]
    assert "value" not in found and found["title"] == ""  # The title was taken away.


def test_two_measures_get_an_axis_each() -> None:
    line = (
        '<c:lineChart><c:grouping val="standard"/>'
        + series("Rain", [0.2, 0.5, 0.1], MONTHS, at=1)
        + '<c:marker val="1"/><c:axId val="3"/><c:axId val="4"/></c:lineChart>'
    )
    more = (
        '<c:catAx><c:axId val="3"/><c:delete val="1"/></c:catAx><c:valAx><c:axId val="4"/>'
        '<c:delete val="0"/><c:axPos val="r"/><c:numFmt formatCode="0%" sourceLinked="0"/>'
        "</c:valAx>"
    )
    xml = chart(bars(series("Harvest", [4, 18, 31], MONTHS)) + line).replace(
        "</c:plotArea>", more + "</c:plotArea>"
    )
    found = drawn(xml)
    columns, lines = found["plots"]
    assert not columns.get("second") and lines["second"] and lines["series"][0]["dot"]
    assert found["value"]["ticks"][-1][0] >= 31 and found["second"]["ticks"][-1][1].endswith("%")


@pytest.mark.parametrize(
    ("low", "high", "want", "marks"),
    [
        (0, 31, 4, [0, 10, 20, 30, 40]),
        (0, 0.35, 4, [0, 0.1, 0.2, 0.3, 0.4]),
        (-12, 30, 5, [-20, -10, 0, 10, 20, 30, 40]),
        (0, 0, 4, [0, 0.5, 1, 1.5]),
        (95, 99, 5, [94, 95, 96, 97, 98, 99, 100]),
    ],
)
def test_marks_stand_at_round_numbers(
    low: float, high: float, want: int, marks: list[float]
) -> None:
    assert [at for at, _ in ticks(low, high, want, "", False)] == pytest.approx(marks)


def test_colours_come_from_the_charts_style() -> None:
    rows = [series(f"Plot {n}", [n + 1.0], ["June"], at=n) for n in range(8)]
    six = drawn(chart(bars(*rows[:2])))["plots"][0]["series"]
    assert [one["color"] for one in six] == ["#4472C4", "#ED7D31"]
    # With more of them than colours, the first ones are darker and the last ones lighter.
    eight = [one["color"] for one in drawn(chart(bars(*rows)))["plots"][0]["series"]]
    assert len(set(eight)) == 8 and eight[0] < "#4472C4" < eight[6]
    # One of the styles in tones of a single colour, and the one in greys.
    red = drawn(chart(bars(*rows[:3])).replace("<c:chart>", '<c:style val="4"/><c:chart>', 1))
    shades = [one["color"] for one in red["plots"][0]["series"]]
    assert shades == sorted(shades) and shades[1] == "#ED7D31"
    grey = drawn(chart(bars(*rows[:2])).replace("<c:chart>", '<c:style val="1"/><c:chart>', 1))
    for one in grey["plots"][0]["series"]:
        assert one["color"][1:3] == one["color"][3:5] == one["color"][5:7]


def test_a_chart_may_bring_a_theme_of_its_own() -> None:
    own = '<a:themeOverride xmlns:a="{}"><a:clrScheme name="Old"><a:dk1><a:srgbClr val="111111"/>' \
          '</a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:accent1><a:srgbClr val="4F81BD"/>' \
          "</a:accent1></a:clrScheme></a:themeOverride>"  # fmt: skip
    data = made(
        chart_frame("rId11", (1, 1, 6, 4)),
        charts=[chart(bars(series("Harvest", [4], ["June"])))],
        beside={
            "charts/_rels/chart1.xml.rels": rels(
                ("rId1", "themeOverride", "../theme/themeOverride1.xml")
            ),
            "theme/themeOverride1.xml": own.format(A),
        },
    )
    [box] = shapes(data)
    assert box["chart"]["plots"][0]["series"][0]["color"] == "#4F81BD"


def test_titles_somebody_took_away_stay_away() -> None:
    alone = bars(series("Harvest", [4, 18], MONTHS[:2]))
    asked = chart(alone).replace('<c:autoTitleDeleted val="1"/>', "<c:title/>")
    assert drawn(asked)["title"] == "Harvest"
    emptied = asked.replace(
        "<c:title/>",
        "<c:title><c:tx><c:rich><a:p><a:endParaRPr/></a:p></c:rich></c:tx></c:title>",
    )
    assert drawn(emptied)["title"] == ""
    two = bars(series("Harvest", [4], ["June"]), series("Rain", [2], ["June"], at=1))
    many = chart(two).replace('<c:autoTitleDeleted val="1"/>', "<c:title/>")
    assert drawn(many)["title"] == "Chart Title"


def test_a_chart_laid_out_by_hand() -> None:
    place = "<c:layout><c:manualLayout>{}</c:manualLayout></c:layout>".format(
        '<c:layoutTarget val="inner"/><c:xMode val="edge"/><c:yMode val="edge"/>'
        '<c:x val="0.1"/><c:y val="0.2"/><c:w val="0.5"/><c:h val="0.6"/>'
    )
    letters = (
        '<c:txPr><a:bodyPr rot="-5400000"/><a:p><a:pPr><a:defRPr sz="800" b="1"/></a:pPr></a:p>'
        "</c:txPr>"
    )
    xml = chart(bars(series("Harvest", [4, 18], MONTHS[:2])), category_axis=letters)
    found = drawn(xml.replace("<c:layout/>", place, 1), (10, 5))
    assert found["inner"] == [72, 72, 360, 216]
    assert found["across"]["turn"] == -90 and found["across"]["look"] == {"size": 8, "bold": True}


def test_a_chart_that_cant_be_read_is_a_box() -> None:
    for xml in (chart("", axes=False), "<c:chartSpace xmlns:c='x'/>"):
        [one] = shapes(made(chart_frame("rId11", (1, 1, 6, 4)), charts=[xml]))
        assert (one["type"], one["label"]) == ("other", "Chart")


# What a model reads


def test_a_model_reads_the_tables_and_the_numbers(tmp_path: Path) -> None:
    path = tmp_path / "season.pptx"
    path.write_bytes(season())
    assert extract(path, ".pptx").text.splitlines() == [
        "--- Slide 1 ---",
        "Who waters when",
        "Week\tWaters\tTurns the compost",
        "1\tAvery\tBlake",
        "2\tCasey\t",
        "",
        "--- Slide 2 ---",
        "Sort the seeds",
        "Sow in trays",
        "Plant out",
        "Bar chart: Harvest in kilos",
        "\tTomatoes\tPeppers",
        "June\t4\t2",
        "July\t18\t9",
        "August\t31\t14",
        "",
        "--- Slide 3 ---",
        "Open day",
        "On Saturday",
    ]

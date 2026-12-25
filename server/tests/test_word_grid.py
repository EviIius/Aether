"""Tables whose rows and columns come and go, and new ones, as the page has them: cells keep what's
in them, new ones look like those beside them, and ones over several rows go on being that."""

# ruff: noqa: E501 - a document's XML reads best a paragraph to a line.
from __future__ import annotations

import io
import re
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files.word import Word, framed

from .papers import cell, p, paper, table

Block = dict[str, Any]
Op = dict[str, Any]


def saved(data: bytes, *ops: Op) -> tuple[list[Block], str]:
    out = Word(data).apply(list(ops))
    xml = zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml").decode()
    return Word(out).model()["blocks"], xml


def told(block: Block) -> list[list[str]]:
    """What a table says, cell by cell; "^" for one that goes on from above."""
    return [
        ["^" if one["merged"] else " ".join("".join(r["text"] for r in q["runs"]) for q in one["blocks"]) for one in row["cells"]]
        for row in block["rows"]
    ]  # fmt: skip


def row(name: str | None, *cells: str | Op, like: str = "") -> Op:
    held = [one if isinstance(one, dict) else {"is": one} for one in cells]
    return {**({"is": name} if name else {}), **({"like": like} if like else {}), "cells": held}


def new(ident: str, like: str = "", **more: int) -> Op:
    return {"id": ident, **({"like": like} if like else {}), **more}


def into(ident: str, text: str, name: str, like: str = "p0") -> Op:
    return {"op": "insert", "id": name, "into": ident, "like": like, "runs": [{"text": text, "as": "-"}]}  # fmt: skip


SHADE = '<w:shd w:val="clear" w:fill="EAF1ED"/>'
BEDS = paper(
    p("Beds")
    + table([cell("Bed", SHADE) + cell("What", SHADE), cell("North") + cell("Beans")])
    + p("After")
)


def test_the_page_knows_the_tables_there_are() -> None:
    inner = table([cell("in")])
    held = f"<w:tc><w:tcPr/>{inner}{p()}</w:tc>"
    blocks = Word(paper(table([held + cell("a")]) + table([cell("b")]))).model()["blocks"]
    assert [block["id"] for block in blocks] == ["t0", "t2"]
    assert blocks[0]["rows"][0]["cells"][0]["blocks"][0]["id"] == "t1"
    assert "fixed" not in blocks[0]
    odd = table([]).replace("</w:tbl>", f"<w:sdt><w:sdtContent><w:tr>{cell('a')}</w:tr></w:sdtContent></w:sdt></w:tbl>")  # fmt: skip
    (block,) = Word(paper(odd)).model()["blocks"]
    assert block["fixed"]
    with pytest.raises(AppError, match="only be changed in Word"):
        Word(paper(odd)).apply([{"op": "grid", "id": "t0", "rows": [row("t0.0", "t0.0.0")]}])


def test_rows_come_between_others() -> None:
    rows = [
        row("t0.0", "t0.0.0", "t0.0.1"),
        row(None, new("x1", "t0.1.0"), new("x2", "t0.1.1"), like="t0.1"),
        row("t0.1", "t0.1.0", "t0.1.1"),
    ]
    blocks, xml = saved(
        BEDS, {"op": "grid", "id": "t0", "rows": rows}, into("x1", "South", "n1", "p3")
    )
    assert told(blocks[1]) == [["Bed", "What"], ["South", ""], ["North", "Beans"]]
    assert [block["type"] for block in blocks] == ["p", "table", "p"]
    # The others are as they were, to the letter.
    assert xml.count("EAF1ED") == 2 and "tblGrid" in xml


def test_columns_come_and_go() -> None:
    rows = [
        row("t0.0", "t0.0.0", new("x1", "t0.0.1"), "t0.0.1"),
        row("t0.1", "t0.1.0", new("x2", "t0.1.1"), "t0.1.1"),
    ]
    wide = [100, 80, 70]
    blocks, xml = saved(
        BEDS,
        {"op": "grid", "id": "t0", "widths": wide, "rows": rows},
        into("x1", "Size", "n1", "p2"),
        into("x2", "Two feet", "n2", "p4"),
    )
    assert told(blocks[1]) == [["Bed", "Size", "What"], ["North", "Two feet", "Beans"]]
    assert blocks[1]["widths"] == wide
    # A new cell of the first row has the ground of those beside it.
    assert [one["fill"] for one in blocks[1]["rows"][0]["cells"]] == ["#EAF1ED"] * 3
    assert re.findall(r'<w:gridCol w:w="(\d+)"', xml) == ["2000", "1600", "1400"]
    # A table that was a share of the page's width is as wide as its columns are now.
    half = '<w:tblW w:w="80%" w:type="pct"/>'
    share = paper(p("Beds") + table([cell("Bed") + cell("What")], half))
    (now,) = [b for b in saved(share, {"op": "grid", "id": "t0", "widths": [120], "rows": [row("t0.0", "t0.0.0")]})[0] if b["type"] == "table"]  # fmt: skip
    assert Word(share).model()["blocks"][1]["widths"] != [100, 150] and now["widths"] == [120]
    # And one goes with all its cells.
    rows = [row("t0.0", "t0.0.1"), row("t0.1", "t0.1.1")]
    gone = [{"op": "delete", "id": ident} for ident in ("p1", "p3")]
    blocks, _ = saved(BEDS, {"op": "grid", "id": "t0", "widths": [250], "rows": rows}, *gone)
    assert told(blocks[1]) == [["What"], ["Beans"]] and blocks[1]["widths"] == [250]


def test_a_table_whose_rows_are_all_new_is_still_there() -> None:
    gone = [{"op": "delete", "id": f"p{n}"} for n in range(1, 5)]
    rows = [row(None, new("x1", "t0.1.0"), new("x2", "t0.1.1"), like="t0.1")]
    grid = {"op": "grid", "id": "t0", "rows": rows}
    blocks, _ = saved(BEDS, grid, into("x2", "Peas", "n1"), *gone)
    assert told(blocks[1]) == [["", "Peas"]]
    # What comes before or after it is there by its name.
    over = {"op": "insert", "id": "n2", "before": "t0", "runs": [{"text": "Over"}]}
    under = {"op": "insert", "id": "n3", "after": "t0", "runs": [{"text": "Under"}]}
    blocks, _ = saved(BEDS, over, grid, into("x2", "Peas", "n1"), under, *gone)
    assert [block["type"] for block in blocks] == ["p", "p", "table", "p", "p"]
    assert [blocks[at]["runs"][0]["text"] for at in (1, 3)] == ["Over", "Under"]


DOWN = '<w:vMerge w:val="restart"/>'
MERGED = paper(
    table(
        [
            cell("Bed", DOWN) + cell("Spring") + cell("Fall"),
            cell("", "<w:vMerge/>") + cell("Beans") + cell("Kale"),
            cell("Wide", '<w:gridSpan w:val="2"/>') + cell("End"),
        ],
        widths=(1000, 1000, 1000),
    )
)


def test_a_cell_over_several_rows_takes_in_one_that_comes_there() -> None:
    (block,) = Word(MERGED).model()["blocks"]
    assert told(block) == [["Bed", "Spring", "Fall"], ["^", "Beans", "Kale"], ["Wide", "End"]]
    rows = [
        row("t0.0", {"is": "t0.0.0", "down": 3}, "t0.0.1", "t0.0.2"),
        row(None, new("x1", "t0.1.1"), new("x2", "t0.1.2"), like="t0.1"),
        row("t0.1", "t0.1.1", "t0.1.2"),
        row("t0.2", {"is": "t0.2.0", "span": 2}, "t0.2.1"),
    ]
    (block,), xml = saved(MERGED, {"op": "grid", "id": "t0", "rows": rows}, into("x1", "Peas", "n1"))  # fmt: skip
    assert told(block) == [["Bed", "Spring", "Fall"], ["^", "Peas", ""], ["^", "Beans", "Kale"], ["Wide", "End"]]  # fmt: skip
    assert block["rows"][0]["cells"][0]["down"] == 3
    assert xml.count("<w:vMerge") == 3 and xml.count("<w:gridSpan") == 1
    # Without the row it went on in, it's a cell like others.
    rows = [
        row("t0.0", "t0.0.0", "t0.0.1", "t0.0.2"),
        row("t0.2", {"is": "t0.2.0", "span": 2}, "t0.2.1"),
    ]
    gone = [{"op": "delete", "id": ident} for ident in ("p4", "p5")]
    (block,), xml = saved(MERGED, {"op": "grid", "id": "t0", "rows": rows}, *gone)
    assert told(block) == [["Bed", "Spring", "Fall"], ["Wide", "End"]] and "vMerge" not in xml


def test_a_new_table_is_like_the_one_there_is_or_as_word_has_them() -> None:
    rows = [row(None, new("x1"), new("x2")), row(None, new("x3"), new("x4"))]
    grid = {"op": "grid", "id": "+1", "after": "p0", "widths": [200, 268], "rows": rows}
    blocks, xml = saved(paper(p("Beds")), grid, into("x1", "Bed", "n1"), into("x4", "Beans", "n2"))
    assert [block["type"] for block in blocks] == ["p", "table"]
    assert told(blocks[1]) == [["Bed", ""], ["", "Beans"]] and blocks[1]["widths"] == [200, 268]
    line = {"w": 0.5, "color": "#BFBFBF"}
    corner = blocks[1]["rows"][0]["cells"][0]
    assert all(corner["lines"][side].items() >= line.items() for side in ("top", "left", "right"))
    assert corner["insets"] == [5.4, 2.9, 5.4, 2.9]
    # Another one in this document has that one's look, header and all.
    like = [
        row(None, new("x1", "t0.0.0"), new("x2", "t0.0.1"), like="t0.0"),
        row(None, new("x3", "t0.1.0"), new("x4", "t0.1.1"), like="t0.1"),
    ]
    blocks, _ = saved(BEDS, {**grid, "after": "p5", "like": "t0", "rows": like})
    assert [one["fill"] for one in blocks[3]["rows"][0]["cells"]] == ["#EAF1ED"] * 2
    # What's typed after it goes on there.
    after = {"op": "insert", "id": "n1", "after": "+1", "like": "p0", "runs": [{"text": "Then"}]}
    blocks, _ = saved(paper(p("Beds") + p("Paths")), grid, after)
    assert [block["type"] for block in blocks] == ["p", "table", "p", "p"]
    assert blocks[2]["runs"][0]["text"] == "Then"


ENDS = '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/></w:sectPr>'


def test_a_table_at_the_end_of_a_section_is_in_it() -> None:
    data = paper(p("Beds", ENDS) + p("Paths"))
    rows = [row(None, new("x1"))]
    grid: Op = {"op": "grid", "id": "+1", "after": "p0", "widths": [400], "rows": rows}
    line: Op = {"op": "insert", "id": "n1", "after": "+1", "runs": [{"text": "Then"}]}
    for ops, said in (([grid], ["Beds", "", "Paths"]), ([grid, line], ["Beds", "Then", "Paths"])):
        out = Word(data).apply(ops)
        model = Word(out).model()
        kinds = [block["type"] for block in model["blocks"]]
        assert kinds == ["p", "table", "p", "p"] and [one["to"] for one in model["sections"]] == [3, 4]  # fmt: skip
        words = ["".join(run["text"] for run in b["runs"]) for b in model["blocks"] if b["type"] == "p"]  # fmt: skip
        assert words == said


BANDS = """
<w:style w:type="table" w:styleId="Bands"><w:name w:val="Bands"/><w:tblPr><w:tblStyleRowBandSize w:val="1"/></w:tblPr>
<w:tblStylePr w:type="firstRow"><w:rPr><w:b/></w:rPr><w:tcPr><w:shd w:val="clear" w:fill="1F4E3D"/></w:tcPr></w:tblStylePr>
<w:tblStylePr w:type="band1Horz"><w:tcPr><w:shd w:val="clear" w:fill="EAF1ED"/></w:tcPr></w:tblStylePr></w:style>"""
LOOK = '<w:tblStyle w:val="Bands"/><w:tblLook w:firstRow="1" w:noHBand="0" w:noVBand="1"/>'


def test_it_can_be_asked_how_a_table_will_look() -> None:
    """Every second row is shaded: once there's one more, others are."""
    lines = [cell(word) for word in ("Bed", "North", "South")]
    data = paper(p("Beds") + table([cell("a")]) + table(lines, LOOK, (4000,)), styles=BANDS)

    def fills(*ops: Op) -> list[str]:
        (one,) = framed(data, list(ops), 1)["tables"]
        assert one["widths"] == [200]
        return [line[0]["fill"] for line in one["rows"]]

    dark, light = "#1F4E3D", "#EAF1ED"
    assert fills() == [dark, light, ""]
    rows = [row("t1.0", "t1.0.0"), row(None, new("x1", "t1.1.0"), like="t1.1"), row("t1.1", "t1.1.0"), row("t1.2", "t1.2.0")]  # fmt: skip
    assert fills({"op": "grid", "id": "t1", "rows": rows}) == [dark, light, "", light]
    # What the first row says of its letters goes to the one that's first now.
    gone = {"op": "delete", "id": "p2"}
    asked = framed(data, [{"op": "grid", "id": "t1", "rows": rows[1:]}, into("x1", "", "n1"), gone], 1)  # fmt: skip
    first = asked["tables"][0]["rows"][0][0]
    assert first["fill"] == dark and asked["unders"][first["under"]]["look"] == {"b": True}
    with pytest.raises(AppError):
        framed(data, [], 2)


def test_what_a_page_cannot_have_meant_is_refused() -> None:
    lines = [row("t0.0", "t0.0.0", "t0.0.1")]
    for op, said in (
        ({"id": "t0", "rows": []}, "between 1"),
        ({"id": "t0", "rows": [row("t0.7", "t0.0.0")]}, "changed since"),
        ({"id": "t0", "rows": [row("t0.0", "t0.0.9")]}, "changed since"),
        ({"id": "t0", "rows": [row("t0.0", *[new(f"x{n}") for n in range(64)])]}, "63 columns"),
    ):
        with pytest.raises(AppError, match=said):
            Word(BEDS).apply([{"op": "grid", **op}])
    twice = [into("x1", "a", "n1"), into("x1", "b", "n2")]
    lines[0]["cells"].append(new("x1", "t0.0.0"))
    with pytest.raises(AppError, match="new cell"):
        Word(BEDS).apply([{"op": "grid", "id": "t0", "rows": lines}, *twice])


def test_rows_that_a_model_adds_still_come() -> None:
    op = {"op": "add_row", "id": "n1", "after": "p3", "cells": [[{"text": "South"}], [{"text": "Peas"}]]}  # fmt: skip
    blocks, _ = saved(BEDS, op)
    assert told(blocks[1])[-1] == ["South", "Peas"]

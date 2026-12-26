"""Tables on slides: put there, and with other rows and columns. Invented decks only
(tests/decks.py)."""

import io
import re
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files.slides import Deck
from tests.decks import ROTA, emu, made, shape, table

Op = dict[str, Any]
Cell = dict[str, Any]


def part(data: bytes, name: str = "slides/slide1.xml") -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(f"ppt/{name}").decode().replace(" />", "/>")


def rota(**more: Any) -> bytes:
    return made(table(ROTA, wide=2, high=0.5, **more), usual=True)


def grids(data: bytes, slide: int = 0) -> list[Cell]:
    shapes = Deck(data).model()["slides"][slide]["shapes"]
    return [one for one in shapes if one["type"] == "table"]


def words(one: Cell) -> list[list[str]]:
    return [
        [
            "|".join("".join(run["text"] for run in para["runs"]) for para in cell["paragraphs"])
            for cell in row["cells"]
        ]
        for row in one["rows"]
    ]


def after(data: bytes, *ops: Op) -> bytes:
    return Deck(data).apply(list(ops))


def there(rows: int, columns: int, wide: float = 144, high: float = 36) -> Op:
    """A table as it is, by its rows and columns."""
    return {
        "cols": [{"is": c, "w": wide} for c in range(columns)],
        "rows": [
            {"is": r, "h": high, "cells": [{"is": f"{r}.{c}"} for c in range(columns)]}
            for r in range(rows)
        ],
    }


def put(grid: Op, name: str = "s0o2") -> Op:
    return {"op": "put_thing", "id": name, "grid": grid}


def typed(cell: str, said: str, **more: Any) -> Op:
    return {"op": "insert", "id": "n1", "into": cell, "runs": [{"text": said}], **more}


def test_a_new_table() -> None:
    grid = {
        "cols": [{"w": 100}, {"w": 60.5}],
        "rows": [
            {"h": 29.2, "cells": [{"id": "+2"}, {"id": "+3"}]},
            {"h": 29.2, "cells": [{"id": "+4"}, {"id": "+5"}]},
        ],
    }
    new = {"op": "add_thing", "id": "+1", "slide": "0", "box": [50, 80, 9, 9], "grid": grid}
    data = after(
        made(shape((1, 1, 3, 1), "Beds"), usual=True),
        new,
        typed("+2", "Week"),
        typed("+5", "Avery", like="+5", look={"align": "center"}, id="n2"),
    )
    [one] = grids(data)
    assert words(one) == [["Week", ""], ["", "Avery"]]
    assert [one[key] for key in ("x", "y", "w", "h")] == [50, 80, 160.5, 58.4]
    assert one["cols"] == [100, 60.5]
    assert one["rows"][1]["cells"][1]["paragraphs"][0]["align"] == "center"
    # It has the style that PowerPoint gives a table, with a look for its first row.
    head, line = (row["cells"][0] for row in one["rows"])
    assert head["fill"] and head["fill"] != line["fill"]
    assert head["base"]["b"] and "b" not in line.get("base", {})
    xml = part(data)
    assert re.search(r'<p:cNvPr id="(\d+)" name="Table \d+"/>', xml)
    assert '<a:tblPr firstRow="1" bandRow="1">' in xml


def test_a_deck_may_have_a_style_of_its_own_for_new_tables() -> None:
    data = made(shape((1, 1, 3, 1), "Beds"), usual=True)
    own = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
    deck = Deck(data)
    deck.reader()  # Reads what there is.
    styles = (
        '<a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'def="{own}"/>'
    )
    from xml.etree import ElementTree as ET

    from app.files.slide_tables import USUAL, Styles

    assert Styles(ET.fromstring(styles)).usual == own
    assert Styles(ET.fromstring(styles.replace(own, "&quot;/>"))).usual == USUAL
    assert Styles(None).usual == USUAL


def test_rows_and_columns_among_others() -> None:
    grid = there(3, 3)
    grid["rows"].insert(
        2, {"like": 1, "h": 30, "cells": [{"id": f"+{c}", "like": f"1.{c}"} for c in range(3)]}
    )
    for r, row in enumerate(grid["rows"]):
        row["cells"].insert(1, {"id": f"+a{r}", "like": f"{min(r, 2)}.0"})
    grid["cols"].insert(1, {"like": 0, "w": 90})
    data = after(rota(), put(grid), typed("+1", "Drew", like="s0t4"), typed("+a0", "Bed", id="n2"))
    [one] = grids(data)
    assert words(one) == [
        ["Week", "Bed", "Waters", "Turns the compost"],
        ["1", "", "Avery", "Blake"],
        ["", "", "Drew", ""],
        ["2", "", "Casey", ""],
    ]
    assert one["cols"] == [144, 90, 144, 144]
    assert [row["h"] for row in one["rows"]] == [36, 36, 30, 36]
    assert (one["w"], one["h"]) == (522, 138)
    # Every second row has another ground, and those that come take part in that.
    fills = [row["cells"][0]["fill"] for row in one["rows"]]
    assert fills[1] == fills[3] != fills[2]
    xml = part(data)
    marks = re.findall(r'rowId [^>]*val="(\d+)"', xml)
    assert len(marks) == len(set(marks)) == 4
    assert f'<a:gridCol w="{emu(1.25)}"/>' in xml


def test_rows_and_columns_that_go() -> None:
    grid = there(3, 3)
    del grid["rows"][0], grid["cols"][2]
    for row in grid["rows"]:
        del row["cells"][2]
    said = [{"text": "Drew", "b": True}, {"text": " or Mara"}]
    data = after(rota(), put(grid), {"op": "set", "id": "s0t4", "runs": said})
    [one] = grids(data)
    assert words(one) == [["1", "Drew or Mara"], ["2", "Casey"]]
    # What was the second row is the first one now, and looks like that: only what's not bold there
    # says so itself.
    assert one["rows"][0]["cells"][0]["base"]["b"]
    bold, plain = re.findall(r"<a:r>.*?</a:r>", part(data))[1:3]
    assert "Drew" in bold and ' b="' not in bold
    assert "Mara" in plain and ' b="0"' in plain


JOINED = {
    (0, 0): ' gridSpan="2"',
    (0, 1): ' hMerge="1"',
    (1, 2): ' rowSpan="2"',
    (2, 2): ' vMerge="1"',
}


def test_cells_over_several_go_on_being_that() -> None:
    data = rota(cells=JOINED)
    [was] = grids(data)
    assert words(was) == [["Week", "Turns the compost"], ["1", "Avery", "Blake"], ["2", "Casey"]]
    grid = {
        "cols": [
            {"is": 0, "w": 100},
            {"like": 0, "w": 50},
            {"is": 1, "w": 100},
            {"is": 2, "w": 99},
        ],
        "rows": [
            {"is": 0, "h": 36, "cells": [{"is": "0.0", "span": 3}, {"is": "0.2"}]},
            {
                "is": 1,
                "h": 36,
                "cells": [
                    {"is": "1.0"},
                    {"id": "+1", "like": "1.0"},
                    {"is": "1.1"},
                    {"is": "1.2", "down": 3},
                ],
            },
            {"like": 1, "h": 36, "cells": [{"id": f"+{n}", "like": "1.0"} for n in (2, 3, 4)]},
            {"is": 2, "h": 36, "cells": [{"is": "2.0"}, {"id": "+5"}, {"is": "2.1"}]},
        ],
    }
    data = after(data, put(grid), typed("+3", "New"))
    [one] = grids(data)
    assert words(one) == [
        ["Week", "Turns the compost"],
        ["1", "", "Avery", "Blake"],
        ["", "New", ""],
        ["2", "", "Casey"],
    ]
    assert one["rows"][0]["cells"][0]["span"] == 3
    assert one["rows"][1]["cells"][3]["down"] == 3
    rows = re.findall(r"<a:tr .*?</a:tr>", part(data))
    # Each row has a cell for each column, whatever lies over it.
    assert [len(re.findall(r"<a:tc[ >]", row)) for row in rows] == [4] * 4
    assert [row.count("hMerge") for row in rows] == [2, 0, 0, 0]
    assert [row.count("vMerge") for row in rows] == [0, 0, 1, 1]


def test_a_row_out_of_one_that_goes_on() -> None:
    grid = {
        "cols": [{"is": c, "w": 144} for c in range(3)],
        "rows": [
            {"is": 0, "h": 36, "cells": [{"is": "0.0", "span": 2}, {"is": "0.2"}]},
            {"is": 2, "h": 36, "cells": [{"is": "2.0"}, {"is": "2.1"}, {"is": "1.2"}]},
        ],
    }
    [one] = grids(after(rota(cells=JOINED), put(grid)))
    assert words(one) == [["Week", "Turns the compost"], ["2", "Casey", "Blake"]]
    assert "down" not in one["rows"][1]["cells"][2]


def test_another_like_one_with_other_rows() -> None:
    grid = there(3, 3)
    grid["rows"][1:2] = [{"h": 20, "cells": [{"id": f"+7.{c}"} for c in range(3)]}]
    copy = {"op": "add_thing", "id": "+7", "slide": "0", "like": "s0o2", "grid": grid}
    data = after(
        rota(),
        copy,
        typed("+7.1", "Elsewhere"),
        {
            "op": "insert",
            "id": "n2",
            "into": "+7:s0t1",
            "like": "s0t1",
            "runs": [{"text": "Helps"}],
        },
        {"op": "set", "id": "s0t1", "runs": [{"text": "Carries"}]},
    )
    first, other = grids(data)
    assert words(first)[0] == ["Week", "Carries", "Turns the compost"]
    assert words(other) == [
        ["Week", "Helps", "Turns the compost"],
        ["", "Elsewhere", ""],
        ["2", "Casey", ""],
    ]


def test_how_it_will_look_is_told_and_nothing_made() -> None:
    data = rota()
    grid = there(3, 3)
    line = {"like": 0, "h": 36, "cells": [{"id": f"+{c}", "like": f"0.{c}"} for c in range(3)]}
    grid["rows"].insert(0, line)
    deck = Deck(data)
    [one] = deck.looks([put(grid)])["s0o2"]
    top, was = one["rows"][0]["cells"][0], one["rows"][1]["cells"][0]
    [now] = grids(data)
    assert top["fill"] == now["rows"][0]["cells"][0]["fill"] != was["fill"]
    assert top["base"]["b"] and "b" not in was.get("base", {})


def test_what_its_like_may_have_gone() -> None:
    """A text box that's like one which was put there and taken away again says itself how its words
    stand."""
    op = typed("+2", "By itself", like="+1", look={"align": "center"})
    box = {"op": "add_thing", "id": "+2", "slide": "0", "box": [10, 10, 200, 30]}
    data = after(made(shape((1, 1, 3, 1), "Beds"), usual=True), box, op)
    last = Deck(data).model()["slides"][0]["shapes"][-1]
    assert last["paragraphs"][0]["align"] == "center"


def test_rows_that_end_before_the_table_does_are_filled_up() -> None:
    data = made(table([*ROTA, ["3", "Mara"]]), usual=True)
    grid = there(4, 3)
    del grid["rows"][3]["cells"][2]
    data = after(data, put(grid))
    assert words(grids(data)[0])[3] == ["3", "Mara", ""]


@pytest.mark.parametrize(
    "grid",
    [
        {"cols": [], "rows": []},
        {"cols": [{"w": 10}] * 76, "rows": [{"h": 10, "cells": []}]},
        {"cols": [{"w": 10}], "rows": [{"h": 10, "cells": [{"id": "+1"}]}] * 501},
        {"cols": [{"w": -1}], "rows": [{"h": 10, "cells": [{"id": "+1"}]}]},
        {"cols": [{"w": 10}], "rows": [{"h": "x", "cells": [{"id": "+1"}]}]},
        {"cols": [{"w": 10}], "rows": [{"h": 10, "cells": [{"is": "9.9"}]}]},
        {"cols": [{"is": 9, "w": 10}], "rows": [{"h": 10, "cells": [{"id": "+1"}]}]},
        {"cols": [{"w": 10}], "rows": [{"h": 10, "cells": [{"id": "1"}]}]},
        {"cols": [{"w": 10}], "rows": [{"h": 10, "cells": [{"id": "+1"}, {"id": "+2"}]}]},
        {"cols": [{"w": 10}], "rows": [{"h": 10, "cells": [{"id": "+1", "down": 2}]}]},
        "no",
    ],
)
def test_what_no_table_can_be_like(grid: Any) -> None:
    with pytest.raises(AppError):
        after(rota(), put(grid))


def test_only_tables_have_rows() -> None:
    data = made(shape((1, 1, 3, 1), "Beds"), usual=True)
    with pytest.raises(AppError, match="Only a table"):
        after(data, put(there(1, 1)))

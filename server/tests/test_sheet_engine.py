"""What the spreadsheet engine does beside typing into cells (files/sheet_steps.py): looks, rules,
sorting, tables, charts, pivot tables, sheets. Each on an invented list of spending, and read back
from the file, whose parts have to hang together: Excel refuses one with a loose end."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from app.errors import AppError
from app.files import pivot_reading
from app.files.from_csv import workbook_of
from app.files.sheet import Workbook
from app.files.sheet_charting import drawn, hung
from app.files.sheet_grid import named

SPENDING = (Path(__file__).parent / "fixtures/files/spending.xlsx").read_bytes()
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def apply(*edits: dict[str, Any], data: bytes = SPENDING) -> bytes:
    return Workbook(data).apply([{"sheet": 0, **edit} for edit in edits])


def parts(data: bytes) -> list[str]:
    return zipfile.ZipFile(io.BytesIO(data)).namelist()


def part(data: bytes, name: str) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read(name).decode()


def shown(data: bytes, sheet: int = 0) -> list[list[str]]:
    """The sheet as its rows of words."""
    model = Workbook(data).model()["sheets"][sheet]
    rows = [[""] * model["cols"] for _ in range(model["rows"])]
    for r, c, text, *_ in model["cells"]:
        rows[r][c] = str(text)
    return rows


def sound(data: bytes) -> None:
    """Every part that's named is there, is listed, and can be read; nothing's left over."""
    archive = zipfile.ZipFile(io.BytesIO(data))
    names = archive.namelist()
    assert len(names) == len(set(names))
    types = archive.read("[Content_Types].xml").decode()
    for listed in re.findall(r'PartName="/([^"]+)"', types):
        assert listed in names
    reached = set()
    for name in names:
        if not name.endswith((".xml", ".rels")):
            continue
        ET.fromstring(archive.read(name))
        if not name.endswith(".rels"):
            continue
        folder = name.replace("_rels/", "").rpartition("/")[0]
        for target, mode in re.findall(
            r'Target="([^"]+)"(?: TargetMode="(\w+)")?', archive.read(name).decode()
        ):
            if mode == "External":
                continue
            base = [] if target.startswith("/") else folder.split("/")
            for step in target.strip("/").split("/"):
                base = base[:-1] if step == ".." else [*base, step]
            reached.add("/".join(one for one in base if one))
    assert reached <= set(names), reached - set(names)
    loose = {n for n in names if n.startswith("xl/") and not n.endswith(".rels")} - reached
    assert not loose, loose


# Looks --------------------------------------------------------------------------------------------


def test_cells_get_looks_and_keep_the_rest() -> None:
    data = apply(
        {
            "op": "look",
            "at": "A1:D1",
            "look": {"b": True, "fill": "rgb:1F3864", "color": "rgb:FFFFFF"},
        },
        {"op": "look", "at": "D2:D41", "look": {"code": '"$"#,##0.00'}},
        {"op": "look", "at": "D2", "look": {"i": True}},
    )
    model = Workbook(data).model()
    looks = {(r, c): model["styles"][s] for r, c, _, _, s, *_ in model["sheets"][0]["cells"]}
    assert looks[0, 0]["b"] and looks[0, 0]["fill"] == "#1F3864"
    rows = shown(data)
    assert rows[1][3] == "$83.13" and looks[1, 3]["i"] and "b" not in looks[1, 3]
    sound(data)


def test_a_list_is_tidied_by_what_is_in_it() -> None:
    data = apply({"op": "tidy"})
    model = Workbook(data).model()
    sheet = model["sheets"][0]
    looks = {(r, c): model["styles"][s] for r, c, _, _, s, *_ in sheet["cells"]}
    assert looks[0, 1]["b"] and looks[0, 3]["align"] == "right"  # Over its numbers.
    assert shown(data)[2][3] == "43.00"  # All numbers of a column read alike.
    assert sheet["frozen"] == [1, 0] and len(sheet["widths"]) == 4


def test_rules_color_what_they_are_about() -> None:
    rule = {"kind": "cellIs", "operator": "greaterThan", "formulas": ["150"]}
    look = {"fill": "rgb:F8CBCB"}
    data = apply({"op": "rule", "at": "D2:D41", "rule": {**rule, "look": look}})
    text = part(data, "xl/worksheets/sheet1.xml")
    assert 'sqref="D2:D41"' in text and "<dxf>" in part(data, "xl/styles.xml")
    model = Workbook(data).model()
    lit = {r for r, c, _, _, s, *_ in model["sheets"][0]["cells"] if model["styles"][s].get("fill")}
    values = [float(row[3]) for row in shown(data)[1:]]
    assert {r - 1 for r in lit} == {n for n, value in enumerate(values) if value > 150}
    sound(data)
    assert "conditionalFormatting" not in part(
        apply({"op": "unrule"}, data=data), "xl/worksheets/sheet1.xml"
    )


# Rows ---------------------------------------------------------------------------------------------


def test_sorting_takes_whole_rows_along() -> None:
    before = shown(SPENDING)[1:]
    data = apply({"op": "sort", "at": "A2:D41", "by": [[1, False], [3, True]]})
    after = shown(data)[1:]
    assert after == sorted(before, key=lambda row: (row[1], -float(row[3])))
    with pytest.raises(AppError, match="merged"):
        apply({"op": "merge", "at": "A3:B3"}, {"op": "sort", "at": "A2:D41", "by": [[3, False]]})


def test_formulas_follow_sorted_rows() -> None:
    edits = [{"cell": f"E{n}", "input": f"=D{n}*2"} for n in range(2, 42)]
    data = apply(*edits, {"op": "sort", "at": "A2:E41", "by": [[3, False]]})
    for row in shown(data)[1:]:
        assert float(row[4]) == pytest.approx(2 * float(row[3]))
    # One that reads the row above would come to something else.
    with pytest.raises(AppError):
        apply({"cell": "E3", "input": "=E2+D3"}, {"op": "sort", "at": "A2:E41", "by": [[3, False]]})


def test_rows_go_to_the_end_in_one_go() -> None:
    data = apply({"op": "sort", "at": "A2:D41", "by": [], "last": [1, 3, 40]})
    before, after = shown(SPENDING), shown(data)
    assert after[1] == before[2] and after[-3:] == [before[1], before[3], before[40]]


def test_a_formula_is_filled_into_every_row() -> None:
    data = apply(
        {"op": "look", "at": "D2:D41", "look": {"code": '"$"#,##0.00'}},
        {"op": "fill", "at": "E1", "input": "Double", "beside": 3},
        {"op": "fill", "at": "E2:E41", "input": "=D2*2", "beside": 3},
    )
    rows = shown(data)
    assert rows[0][4] == "Double" and rows[1][4] == "$166.26" and rows[40][4] == "$287.70"
    assert "<f>D41*2</f>" in part(data, "xl/worksheets/sheet1.xml").replace("x:", "")


# Tables -------------------------------------------------------------------------------------------


def test_a_table_grows_and_gets_a_total() -> None:
    data = apply(
        {"op": "table", "at": "A1:D41", "name": "All spending"},
        {"op": "fill", "at": "E1", "input": "Tax", "beside": 3},
        {"op": "fill", "at": "E2:E41", "input": "=[@Amount]*0.2", "beside": 3},
        {"op": "grow", "at": "A1:D41"},
        {"op": "totals", "at": "A1:E41", "does": {0: "Total", 3: "sum", 4: "average"}},
    )
    root = ET.fromstring(part(data, "xl/tables/table1.xml"))
    assert (root.get("ref"), root.get("displayName")) == ("A1:E42", "All_spending")
    assert [one.get("ref") for one in root.iter(f"{S}autoFilter")] == ["A1:E41"]
    columns = root.findall(f"{S}tableColumns/{S}tableColumn")
    assert [one.get("name") for one in columns][-1] == "Tax"
    assert [one.get("totalsRowFunction") for one in columns][3:] == ["sum", "average"]
    total = shown(data)[41]
    assert (total[0], total[3]) == ("Total", "3952.95") and float(total[4]) == pytest.approx(
        19.76, 0.01
    )
    sound(data)
    with pytest.raises(AppError, match="already"):
        apply({"op": "table", "at": "A1:B5"}, data=data)


# Charts -------------------------------------------------------------------------------------------


def test_a_chart_draws_cells_and_is_replaced() -> None:
    made = {"op": "chart", "at": "B1:B9,D1:D9", "kind": "column", "title": "First rows"}
    data = apply(made)
    [one] = hung(Workbook(data), 0)
    assert (one.title, one.kind, one.refs) == ("First rows", "column", ["Spending!$D$2:$D$9"])
    assert drawn(Workbook(data), one) == ("Spending", [(0, 1, 8, 1), (0, 3, 8, 3)])
    assert one.col > 3  # Beside the list, not over it.
    sound(data)
    pie = {"op": "chart", "at": "B1:B5,D1:D5", "kind": "pie", "title": "Shares"}
    data = apply({**pie, "instead": "first rows"}, data=data)
    [other] = hung(Workbook(data), 0)
    assert (other.title, other.kind, other.row, other.col) == ("Shares", "pie", one.row, one.col)
    sound(data)
    gone = apply({"op": "unchart", "chart": "Shares"}, data=data)
    assert not [name for name in parts(gone) if "chart" in name or "drawing" in name]
    sound(gone)


def test_a_chart_goes_on_a_sheet_of_its_own() -> None:
    data = apply({"op": "chart", "at": "B1:B9,D1:D9", "kind": "bar", "new": "Charts"})
    book = Workbook(data)
    assert [name for name, _, _ in book.sheets] == ["Spending", "Charts"]
    assert len(hung(book, 1)) == 1 and not hung(book, 0)
    sound(data)


# Pivot tables -------------------------------------------------------------------------------------

BY_KIND: dict[str, Any] = {
    "op": "pivot", "at": "A1:D41", "rows": ["Category"], "columns": [],
    "values": [{"column": "Amount", "does": "sum"}], "name": "Summary", "title": "By category",
}  # fmt: skip


def test_a_pivot_table_adds_a_list_up() -> None:
    data = apply(BY_KIND)
    assert shown(data, 1) == [
        ["By category", ""],
        ["", ""],
        ["Category", "Sum of Amount"],
        ["Car", "928.97"],
        ["Food", "1,119.02"],
        ["Fun", "905.97"],
        ["Rent", "998.99"],
        ["Grand Total", "3,952.95"],
    ]
    cache = part(data, "xl/pivotCache/pivotCacheDefinition1.xml")
    assert 'refreshOnLoad="1"' in cache and 'sheet="Spending"' in cache
    assert part(data, "xl/pivotCache/pivotCacheRecords1.xml").count("<r>") == 40
    sound(data)


def test_dates_go_by_month_and_a_filter_leaves_rows_out() -> None:
    data = apply(
        {**BY_KIND, "rows": [["Date", "months"]], "columns": ["Account"],
         "only": [["Category", "", ["Food", "Rent"]]]}
    )  # fmt: skip
    rows = [row for row in shown(data, 1) if row[0] in ("Jan", "Feb", "Mar", "Grand Total")]
    assert [row[0] for row in rows] == ["Jan", "Feb", "Mar", "Grand Total"]
    assert float(rows[-1][-1].replace(",", "")) == pytest.approx(1119.02 + 998.99)
    sound(data)


def test_a_pivot_table_follows_its_list() -> None:
    data = apply(BY_KIND)
    data = apply({"cell": "D2", "input": "1083.13"}, data=data)
    assert shown(data, 1)[4] == ["Food", "2,119.02"]
    data = apply({"op": "delete_rows", "at": 1, "count": 1}, data=data)
    assert shown(data, 1)[4] == ["Food", "1,035.89"]
    sound(data)


def test_a_pivot_table_takes_the_place_of_another() -> None:
    data = apply(BY_KIND, {"op": "chart", "of": "pivot", "kind": "column", "title": "Look"})
    data = apply(
        {**BY_KIND, "rows": ["Account"], "instead": "Summary", "title": "By account"}, data=data
    )
    rows = [row[:2] for row in shown(data, 1)]
    assert rows[2:] == [
        ["Account", "Sum of Amount"],
        ["Card", "1,788.45"],
        ["Joint", "2,164.50"],
        ["Grand Total", "3,952.95"],
    ]
    assert len([name for name in parts(data) if "pivotTable" in name and "_rels" not in name]) == 1
    sound(data)
    data = apply(
        {"op": "unpivot", "pivot": "Summary"},
        {"op": "unchart", "chart": "1", "sheet": 1},
        data=data,
    )
    assert not [name for name in parts(data) if "pivot" in name]
    sound(data)


@pytest.mark.parametrize(
    ("wrong", "said"),
    [
        ({"rows": ["Nothing"]}, 'no column "Nothing"'),
        ({"rows": []}, "which column"),
        ({"on": "Spending", "where": "B3"}, "something in it"),
        ({"values": [{"column": "Amount", "does": "guess"}]}, "guess|does"),
    ],
)
def test_what_a_pivot_table_cannot_do_is_said(wrong: dict[str, Any], said: str) -> None:
    with pytest.raises(AppError, match=said):
        apply({**BY_KIND, **wrong})


def test_pivot_tables_are_read_back_as_they_were_asked_for() -> None:
    data = apply({**BY_KIND, "rows": [["Date", "months"]], "columns": ["Category"]})
    book = Workbook(data)
    [(index, name, cache)] = pivot_reading.parts(book)
    found = pivot_reading.read(book, index, name, cache)
    assert pivot_reading.shows(book, found)  # It comes out as the file says.


# Sheets -------------------------------------------------------------------------------------------


def test_sheets_come_go_and_get_names() -> None:
    data = apply(
        {"op": "add_sheet", "name": "Plan"},
        {"sheet": "Plan", "cell": "A1", "input": "=SUM(Spending!D2:D41)"},
        {"op": "rename_sheet", "name": "All of it"},
    )
    assert [name for name, _, _ in Workbook(data).sheets] == ["All of it", "Plan"]
    assert shown(data, 1) == [["3952.95"]]
    assert "'All of it'!D2:D41" in part(data, "xl/worksheets/sheet2.xml")
    with pytest.raises(AppError, match="Plan counts with it"):
        Workbook(data).apply([{"sheet": 0, "op": "delete_sheet"}])
    gone = Workbook(data).apply([{"sheet": 1, "op": "delete_sheet"}])
    assert [name for name, _, _ in Workbook(gone).sheets] == ["All of it"]
    sound(gone)
    with pytest.raises(AppError):
        Workbook(gone).apply([{"sheet": 0, "op": "delete_sheet"}])  # One has to stay.


def test_a_sheet_that_a_pivot_table_needs_stays() -> None:
    with pytest.raises(AppError, match="pivot"):
        apply({"op": "delete_sheet"}, data=apply(BY_KIND))


# From CSV -----------------------------------------------------------------------------------------


def test_a_csv_becomes_a_workbook() -> None:
    csv = (
        b"code;day;name;share;amount;seen\n"
        b"007;13.01.2027;Avery;5%;1,200.50;2027-01-13T08:30:00Z\n"
        b"008;2.2.2027;Blake;7.5%;(12);\n"
        b";;;;;\n"
    )
    data = workbook_of(csv, ".csv", "Orders: 2027")
    book = Workbook(data)
    assert book.sheets[0][0] == "Orders  2027"
    assert shown(data) == [
        ["code", "day", "name", "share", "amount", "seen"],
        ["007", "2027-01-13", "Avery", "5%", "1,200.50", "1/13/2027 8:30"],
        ["008", "2027-02-02", "Blake", "7.50%", "-12", ""],
    ]
    assert data == workbook_of(csv, ".csv", "Orders: 2027")
    sound(data)
    with pytest.raises(AppError):
        workbook_of(b"\n\n", ".csv", "Nothing")


def test_long_lists_are_followed_to_their_end() -> None:
    from app.files.sheet_grid import Cells
    from app.files.sheet_tidy import regions

    rows = "\n".join(f"{n},{n % 7}" for n in range(20_500))
    book = Workbook(workbook_of(f"id,kind\n{rows}".encode(), ".csv", "Long"))
    assert [named(box) for box in regions(Cells(book.sheet_root(0)))] == ["A1:B20501"]

"""Spreadsheets that work things out: formulas read and moved, results like Excel's, rows that
come and go with everything that names them. The workbook is invented, made with openpyxl and
worked out by LibreOffice, whose results the calculator has to match."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from app.errors import AppError
from app.files.calc import Calculator, Cell, Fault, Unknown, alike
from app.files.formula import Shift, filled, letters
from app.files.sheet import Delimited, Workbook, parse_input, position

BUDGET = (Path(__file__).parent / "fixtures/files/budget.xlsx").read_bytes()
NOT_THERE = Fault("#NAME?")  # A function LibreOffice doesn't know by the name in the file.


def cells(data: bytes, sheet: int = 0) -> dict[str, tuple[str, str]]:
    """Each cell as (shown, typed), by its name."""
    model = Workbook(data).model()["sheets"][sheet]
    return {letters(c) + str(r + 1): (shown, typed) for r, c, shown, typed, _, _ in model["cells"]}


def part(data: bytes, name: str) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read(name).decode()


def with_part(data: bytes, name: str, text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            target.writestr(item, text if item.filename == name else source.read(item))
    return out.getvalue()


def apply(*edits: dict[str, Any], data: bytes = BUDGET) -> bytes:
    return Workbook(data).apply([{"sheet": 0, **edit} for edit in edits])


@pytest.mark.parametrize(
    ("formula", "at", "count", "result"),
    [
        ("SUM(B2:B12)", 12, 1, "SUM(B2:B12)"),
        ("SUM(B2:B13)", 12, 1, "SUM(B2:B14)"),
        ("$B$13+B12*LOG10(B13)", 12, 2, "$B$15+B12*LOG10(B15)"),
        ("'Budget'!B13&\"B13\"&Other!B13", 12, 1, "'Budget'!B14&\"B13\"&Other!B13"),
        ("SUM(A:A)+SUM(13:13)", 12, 1, "SUM(A:A)+SUM(14:14)"),
        ("SUM(B2:B6)", 4, -2, "SUM(B2:B4)"),
        ("B5+B7", 4, -2, "#REF!+B5"),
        ("SUM(Table1[Rent])+[@Cost]", 0, 3, "SUM(Table1[Rent])+[@Cost]"),
    ],
)
def test_formulas_follow_their_cells(formula: str, at: int, count: int, result: str) -> None:
    assert Shift(at, count).formula(formula, "Budget", "Budget")[0] == result


def test_ranges_take_in_what_comes_right_after_them() -> None:
    after = Shift(13, 1)
    assert after.formula("SUM(B2:B13)", "Budget", "Budget", "both") == ("SUM(B2:B14)", True)
    assert after.formula("SUM(B2:B13)", "Budget", "Budget") == ("SUM(B2:B13)", False)
    assert after.places("A2:H13 C1") == "A2:H14 C1"
    # And what comes right before the first one, where a total stands below.
    first = Shift(1, 1)
    assert first.formula("SUM(B2:B13)", "Budget", "Budget", "both") == ("SUM(B2:B14)", True)
    assert first.formula("SUM(B2:B13)", "Budget", "Budget", "end") == ("SUM(B3:B14)", False)
    assert Shift(2, 1, rows=False).formula("SUM(B2:D2)", "B", "B")[0] == "SUM(B2:E2)"
    assert filled("B2+$C$2+D$2+$E2", 1, 1) == "C3+$C$2+E$2+$E3"
    assert filled("A1", -1, 0) == "#REF!"


def test_results_are_the_ones_a_spreadsheet_gives() -> None:
    book = Workbook(BUDGET).book()
    assert book is not None
    calc = Calculator(book, lambda key: book.cells.get(key, Cell()).value)
    seen = 0
    for key, cell in book.cells.items():
        if cell.formula and cell.value != NOT_THERE:
            assert alike(calc.work_out(key, cell.formula), cell.value), cell.formula
            seen += 1
    assert seen > 80
    # What it doesn't know it says so, instead of guessing.
    with pytest.raises(Unknown):
        calc.work_out((0, 0, 0), "XIRR(B2:B5,A2:A5)")
    assert calc.work_out((0, 0, 0), 'XLOOKUP("late",H2:H13,E2:E13)') == 1638.5
    assert calc.work_out((0, 0, 0), "SUM(Data[Hours])") == 32.5
    assert calc.work_out((0, 0, 0), "1/0") == Fault("#DIV/0!")


def test_a_change_shows_in_every_total() -> None:
    before = cells(BUDGET)
    after = cells(apply({"cell": "B2", "input": "2,200"}))
    assert (before["B2"][0], after["B2"][0]) == ("$1,200.00", "$2,200.00")
    assert after["E2"][0] == "$2,590.50"
    grown = float(after["E14"][1].lstrip("=") == "SUM(E2:E13)")
    assert grown and after["E14"][0] != before["E14"][0]
    assert after["B16"][0] != before["B16"][0]  # The average.
    assert cells(apply({"cell": "B2", "input": "2,200"}), 1)["F1"] != cells(BUDGET, 1)["F1"]
    # What didn't rest on it is as it was, and Excel is told to work it all out again.
    assert after["B18"] == before["B18"]
    assert 'fullCalcOnLoad="1"' in part(apply({"cell": "B2", "input": "1"}), "xl/workbook.xml")


def test_a_result_it_cant_work_out_goes_instead_of_getting_old() -> None:
    xml = part(BUDGET, "xl/worksheets/sheet1.xml")
    formula = re.search(r"<f[^>]*>MEDIAN\(C2:C13\)</f>", xml)
    assert formula is not None
    strange = with_part(
        BUDGET, "xl/worksheets/sheet1.xml", xml.replace(formula[0], "<f>MYSTERY(C2:C13)</f>")
    )
    assert cells(strange)["B31"][0]
    # Another cell's change leaves its result; one it rests on takes it.
    assert cells(apply({"cell": "B2", "input": "1"}, data=strange))["B31"] == cells(strange)["B31"]
    gone = apply({"cell": "C2", "input": "1"}, data=strange)
    assert cells(gone)["B31"] == ("", "=MYSTERY(C2:C13)")
    # A result that Excel saw otherwise isn't trusted either, now or after the next change.
    wrong = with_part(
        BUDGET,
        "xl/worksheets/sheet1.xml",
        re.sub(r"(MEDIAN\(C2:C13\)</f><v>)[^<]+", r"\g<1>7", xml),
    )
    once = apply({"cell": "C2", "input": "1"}, data=wrong)
    assert cells(once)["B31"] == ("", "=MEDIAN(C2:C13)")
    assert cells(apply({"cell": "C2", "input": "2"}, data=once))["B31"][0] == ""


def test_rows_come_in_with_all_that_names_them() -> None:
    data = apply(
        {"op": "insert_rows", "at": 13, "count": 1},
        {"cell": "A14", "input": "1/1/2027"},
        {"cell": "B14", "input": "1400"},
        {"cell": "C14", "input": "300"},
        {"cell": "E14", "input": "=SUM(B14:D14)"},
    )
    after = cells(data)
    # It looks like the row above, and the totals below take it in.
    assert after["A14"][0] == "Jan 2027" and after["B14"][0] == "$1,400.00"
    assert after["E14"] == ("$1,700.00", "=SUM(B14:D14)")
    assert after["B15"][1] == "=SUM(B2:B14)" and after["E15"][1] == "=SUM(E2:E14)"
    assert after["F2"][1] == "=E2/$E$15"
    assert after["B19"][1] == '=COUNTIF(H2:H14,"late")'
    sheet = part(data, "xl/worksheets/sheet1.xml")
    assert 'ref="A61:C61"' in sheet and 'ref="A1:H14"' in sheet
    assert 'sqref="C2:C14"' in sheet and "$C$17" in sheet and 'sqref="H2:H14"' in sheet
    assert "$C$15" in part(data, "xl/workbook.xml")
    assert "$B$2:$B$14" in part(data, "xl/charts/chart1.xml")
    assert cells(data, 1)["F1"][1] == "=Budget!E15"


def test_a_new_first_row_counts_too() -> None:
    after = cells(
        apply({"op": "insert_rows", "at": 1, "count": 1}, {"cell": "B2", "input": "1000"})
    )
    assert after["B15"] == ("16060", "=SUM(B2:B14)") and after["E3"][1] == "=SUM(B3:D3)"
    assert after["B2"][0] == "$1,000.00"  # Not like the heading above it.


def test_rows_go_with_all_that_names_them() -> None:
    before, data = cells(BUDGET), apply({"op": "delete_rows", "at": 3, "count": 2})
    after = cells(data)
    assert after["B12"][1] == "=SUM(B2:B11)" and after["A4"][0] == "May 2026"
    assert after["B12"][0] != before["B14"][0]
    assert "Check this" not in part(data, "xl/comments1.xml")  # The note on C5 went with it.
    # A total that rests on a row that's gone says so.
    lone = cells(apply({"op": "delete_rows", "at": 13, "count": 1}))
    assert lone["F2"] == ("#REF!", "=E2/#REF!")


def test_columns_come_and_go() -> None:
    data = apply({"op": "insert_columns", "at": 4, "count": 1}, {"cell": "E1", "input": "Heat"})
    after = cells(data)
    assert after["E1"][0] == "Heat" and after["F2"][1] == "=SUM(B2:E2)"
    assert after["F14"][1] == "=SUM(F2:F13)"
    gone = cells(apply({"op": "delete_columns", "at": 1, "count": 1}))
    assert gone["B1"][0] == "Food" and gone["D2"][1] == "=SUM(B2:C2)"


def test_tables_take_the_rows_typed_below_them() -> None:
    data = Workbook(BUDGET).apply(
        [
            {"sheet": 1, "cell": "A6", "input": "Mara"},
            {"sheet": 1, "cell": "B6", "input": "4"},
            {"sheet": 1, "cell": "C6", "input": "25", "like": "C5"},
            {"sheet": 1, "cell": "D6", "input": "=B6*C6"},
        ]
    )
    assert 'ref="A1:D6"' in part(data, "xl/tables/table1.xml")
    assert cells(data)["B50"] == ("36.5", "=SUM(Data[Hours])")
    with pytest.raises(AppError, match="only go in Excel"):
        Workbook(BUDGET).apply([{"sheet": 1, "op": "delete_rows", "at": 0, "count": 1}])
    with pytest.raises(AppError, match="only go in Excel"):
        Workbook(BUDGET).apply([{"sheet": 1, "op": "insert_columns", "at": 1, "count": 1}])


def test_formulas_that_cells_share_are_each_cells_own() -> None:
    xml = part(BUDGET, "xl/worksheets/sheet1.xml")
    for row in range(2, 14):
        old = re.search(rf"<f[^>]*>SUM\(B{row}:D{row}\)</f>", xml)
        assert old is not None
        first = f'<f t="shared" ref="E2:E13" si="0">SUM(B{row}:D{row})</f>'
        xml = xml.replace(old[0], first if row == 2 else '<f t="shared" si="0"/>', 1)
    shared = with_part(BUDGET, "xl/worksheets/sheet1.xml", xml)
    assert cells(shared) == cells(BUDGET)
    # One of them can be changed, and rows can come between them.
    changed = cells(apply({"cell": "E5", "input": "5"}, data=shared))
    assert changed["E5"][1] == "5" and changed["E6"][1] == "=SUM(B6:D6)"
    moved = cells(apply({"op": "insert_rows", "at": 6, "count": 1}, data=shared))
    assert moved["E6"][1] == "=SUM(B6:D6)" and moved["E8"][1] == "=SUM(B8:D8)"


def test_new_cells_look_like_their_neighbours() -> None:
    after = cells(
        apply(
            {"cell": "J1", "input": "=SUM(B2:B4)"},
            {"cell": "J2", "input": "=B2*F2"},
            {"cell": "J3", "input": "=G3-A3"},
            {"cell": "J4", "input": "=A4+7"},
            {"cell": "J5", "input": "=COUNT(B2:B4)"},
            {"cell": "J6", "input": "12/24/2026"},
            {"cell": "J7", "input": "99", "like": "B7"},
        )
    )
    assert after["J1"][0] == "$3,630.00" and after["J2"][0].startswith("$")
    assert after["J3"][0] == "30" and after["J5"][0] == "3"
    assert after["J4"][0] == "Mar 2026" and after["J6"][0] == "12/24/2026"
    assert after["J7"][0] == "$99.00"


@pytest.mark.parametrize(
    ("typed", "value"),
    [
        ("12/24/2026", "46380"),
        ("2026-12-24", "46380"),
        ("Dec 24, 2026", "46380"),
        ("24 December 2026", "46380"),
        ("2:30 PM", repr(14.5 / 24)),
        ("12/24/2026 6:00", "46380.25"),
    ],
)
def test_dates_are_taken_as_excel_takes_them(typed: str, value: str) -> None:
    assert parse_input(typed) == ("number", value)


@pytest.mark.parametrize("typed", ["13/45/2026", "May 2026 plan", "25:00", "1-2", "12/24/2026x"])
def test_what_only_looks_like_a_date_stays_text(typed: str) -> None:
    assert parse_input(typed) == ("text", typed)


def test_rows_in_a_csv() -> None:
    sheet = Delimited(b"Item,Cost\nSeeds,4\nTwine,2\n", ".csv")
    out = sheet.apply(
        [
            {"op": "insert_rows", "at": 2, "count": 1},
            {"cell": "A3", "input": "Gloves, large"},
            {"cell": "B3", "input": "9"},
            {"op": "delete_rows", "at": 1, "count": 1},
        ]
    )
    assert out == b'Item,Cost\n"Gloves, large",9\nTwine,2\n'
    assert position("$AA$10") == (9, 26)

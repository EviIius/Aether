"""A model's steps on a spreadsheet, as they're read (edits/desk.py and what comes after it): what
it says in headings and plain words, as exact places and formulas, with its slips put right. And
the questions it asks in SQL (edits/asking.py). The lists are invented."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.agent.file_tools import EditCellsArgs, EditSheetArgs
from app.agent.outcome import lifted
from app.edits import asking, board
from app.edits.asking import Tables, tables_of
from app.edits.cells import CellChange
from app.edits.desk import SheetStep
from app.edits.service import Drafted, changed, drafted, page_of, previewed
from app.edits.text import Refused
from app.files.service import Opened, mime_of
from app.files.sheet import Workbook
from app.files.sheet_charting import hung
from app.office import xlsx
from tests.test_sheet_engine import apply, shown, sound

SPENDING = (Path(__file__).parent / "fixtures/files/spending.xlsx").read_bytes()
COSTS = xlsx.build(
    "## Costs\n\n| Item | Price | Count | Total |\n|---|---|---|---|\n"
    "| Wood | $12.50 | 4 | =B2*C2 |\n| Nails | $3.00 | 10 | =B3*C3 |\n"
    "| Wood | $12.50 | 4 | =B4*C4 |\n"
)


def draft(
    *steps: dict[str, Any], data: bytes = SPENDING, known: Any = (), sheet: str = ""
) -> tuple[Drafted, bytes]:
    """What comes of some steps, and the file with them."""
    page = page_of(Opened("doc:1", "List.xlsx", mime_of("List.xlsx"), data, True, None))
    found = drafted(page, [SheetStep(**step) for step in steps], list(known), sheet)
    kept = {change["id"] for change in found.changes}
    after = changed(page, found.changes, kept) if kept else data
    sound(after)
    if kept:
        previewed(page, found.changes, kept, True)
    return found, after


def texts(found: Drafted) -> list[str]:
    return [change["text"] for change in found.changes]


def values(data: bytes, c: int = 3, sheet: int = 0) -> list[str]:
    return [row[c] for row in shown(data, sheet)[1:]]


# Which rows ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "words", "left"),
    [
        ({"cells": "Category", "when": "= Fun"}, "Category is Fun", 30),
        ({"when": '=Category="Fun"'}, 'Category is "Fun"', 30),
        ({"when": "Category is Food and Amount > 100"},
         "Category is Food and Amount is over 100", 34),
        ({"when": "Category is Food or Amount over 200"},
         "Category is Food or Amount is over 200", 28),
        ({"when": "Amount between 20 and 50 and Category is Car"},
         "Amount is between 20 and 50 and Category is Car", 36),
        ({"when": '=AND([Category]="Fun",[Amount]>100)'}, 'AND(Category="Fun",Amount>100)', 36),
        ({"when": "=D2>200"}, "D2>200", 37),
        ({"when": "Date before 2027-02-01"}, "Date is before 2027-02-01", 26),
        ({"cells": "Amount", "when": "below average"}, "Amount is below average", 19),
        ({"cells": "Amount", "when": "top 5"}, "Amount is in the top 5", 35),
        ({"when": "Category one of Rent, Car"}, "Category is Rent or Car", 20),
        ({"when": "Category contains oo"}, 'Category contains "oo"', 30),
        ({"when": "Fun"}, "a cell is Fun", 30),
    ],
)  # fmt: skip
def test_rows_are_told_in_many_ways(said: dict[str, str], words: str, left: int) -> None:
    found, data = draft({"action": "delete_rows", **said})
    assert texts(found) == [f"Delete {40 - left} row{'s' if left < 39 else ''} where {words}"]
    assert found.notes[1] == f"{left} rows are left." and len(values(data)) == left
    lit, _ = draft({"action": "highlight", "style": "bad", "whole_row": True, **said})
    assert texts(lit) == [f"Highlight rows in red where {words}"]
    assert lit.notes[1].startswith(f"Cells in {40 - left} of 40 rows")


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ({"when": "> 100"}, "say in cells which column"),
        ({"when": "Amount > 0"}, "nothing would be left"),
        ({"when": "Category is Nothing"}, "there is no row where Category is Nothing"),
        ({"when": "Amount > 100 and Nothing = 5"}, '"Nothing = 5" says no column'),
        ({"cells": "Category", "when": "duplicates"}, ""),
        ({"when": "empty"}, "there are no empty rows"),
        ({}, "say which rows"),
    ],
)
def test_what_is_not_clear_deletes_nothing(said: dict[str, str], why: str) -> None:
    found, data = draft({"action": "delete_rows", **said})
    if why:
        assert not found.changes and why in found.problems[0] and data == SPENDING
    else:  # Of those that are alike, the first stays.
        assert texts(found) == ["Remove 36 duplicate rows (same Category)"]


def test_rows_go_one_by_one_or_in_one_go() -> None:
    found, data = draft({"action": "delete_rows", "cells": "A3:A5"})
    assert texts(found) == ["Delete rows 3–5"]
    assert values(data)[:2] == [values(SPENDING)[0], values(SPENDING)[4]]
    # With something beside the list, only the list's own cells move.
    beside = apply({"cell": "F3", "input": "stays"})
    found, data = draft({"action": "delete_rows", "when": "Category is Fun"}, data=beside)
    assert shown(data)[2][5] == "stays" and len([one for one in values(data) if one]) == 30


def test_empty_rows_between_lists_go() -> None:
    gaps = apply(
        {"op": "insert_rows", "at": 5, "count": 2}, {"op": "insert_rows", "at": 20, "count": 1}
    )
    found, data = draft({"action": "delete_rows", "when": "empty"}, data=gaps)
    assert texts(found) == ["Delete 3 empty rows"] and shown(data) == shown(SPENDING)


# New columns and totals ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("formula", "first", "says"),
    [
        ('=IF([Amount]>100,"Yes","No")', '=IF(D2>100,"Yes","No")', "No"),
        ("[Amount]*1.2", "=D2*1.2", "99.76"),
        ("=Amount*2", "=D2*2", "166.26"),
        ("=[Amount]/SUM([Amount])", "=D2/SUM($D$2:$D$41)", "0.02"),
        ("=[@Amount]/SUMIF([Category],[@Category],[Amount])",
         "=D2/SUMIF($B$2:$B$41,B2,$D$2:$D$41)", "0.07"),
        ("=RANK([Amount],[Amount])", "=RANK(D2,$D$2:$D$41)", "22"),
        ("=MAX([Amount],100)", "=MAX(D2,100)", "100"),
        ("=List1[@Amount]+1", "=D2+1", "84.13"),
    ],
)  # fmt: skip
def test_a_new_column_goes_by_headings(formula: str, first: str, says: str) -> None:
    found, data = draft({"action": "add_column", "name": "New", "formula": formula})
    assert not found.problems
    cells = {
        (r, c): (text, typed)
        for r, c, text, typed, *_ in Workbook(data).model()["sheets"][0]["cells"]
    }
    assert cells[0, 4][0] == "New" and cells[1, 4] == (says, first)
    assert cells[40, 4][1] == first.replace("D2", "D41").replace("B2,", "B41,").replace(
        "$D$41:", "$D$2:"
    )


def test_a_share_is_written_as_one() -> None:
    _, data = draft({"action": "add_column", "name": "Share", "formula": "=[Amount]/SUM([Amount])"})
    assert values(data, 4)[0] == "2.1%"


def test_what_a_column_cannot_be_is_said() -> None:
    for step, why in [
        ({"formula": "=[Nothing]*2"}, 'no column "Nothing"'),
        ({"formula": "=FOO([Amount])"}, "can't be worked out"),
        ({"formula": "=[Amount]*(2"}, "isn't complete"),
        ({"name": ""}, "say in name"),
        ({"name": "Amount"}, "already"),
    ]:
        found, _ = draft({"action": "add_column", "name": "New", **step})
        assert not found.changes and why in found.problems[0]


def test_totals_go_below_and_take_new_columns_along() -> None:
    found, data = draft(
        {"action": "add_total"},
        {"action": "add_column", "name": "Double", "formula": "=Amount*2"},
        {"action": "add_total"},
    )
    assert texts(found) == ["Add a total below: Amount", 'Add a column "Double": =Amount*2']
    assert found.problems == ["add_total: there is a total already, in row 42"]
    assert shown(data)[41] == ["Total", "", "", "3952.95", "7905.9"]
    assert found.notes[1] == "Row 42 is now:\nTotal |  |  | 3952.95"
    _, data = draft({"action": "add_total", "values": ["Amount", "average of Amount"]})
    assert [row[0] for row in shown(data)[41:]] == ["Total", "Average"]
    assert shown(data)[42][3] == "98.82"


def test_a_table_of_excels_gets_its_own_total() -> None:
    found, data = draft(
        {"action": "table", "name": "Spending"},
        {"action": "add_column", "name": "Big", "formula": "=IF([Amount]>100,1,0)"},
        {"action": "add_total"},
    )
    assert not found.problems and shown(data)[41][3:] == ["3952.95", "19"]


# Looks --------------------------------------------------------------------------------------------


def test_looks_are_said_in_words() -> None:
    found, data = draft(
        {"action": "format", "cells": "Amount", "number": "currency", "bold": True},
        {"action": "format", "cells": "A1:D1", "fill": "navy"},
        {"action": "width", "columns": ["A", "B"]},
        {"action": "freeze"},
        {"action": "format", "cells": "Nothing", "bold": True},
    )
    assert texts(found) == [
        "Format Amount: bold, currency",
        "Format A1:D1: navy fill",
        "Make Date, Category as wide as what's in them",
        "Keep the first row in view",
    ]
    assert values(data)[1] == "$43.00" and "no column" in found.problems[0]


def test_a_total_style_is_for_the_total() -> None:
    _, data = draft(
        {"action": "add_total"},
        {"action": "format", "cells": "D:D", "number": "currency", "style": "total"},
    )
    model = Workbook(data).model()
    looks = {r: model["styles"][s] for r, c, _, _, s, *_ in model["sheets"][0]["cells"] if c == 3}
    assert "b" not in looks[5] and looks[41]["b"] and shown(data)[41][3] == "$3,952.95"


def test_highlights_without_a_column_are_about_numbers() -> None:
    found, _ = draft(
        {"action": "highlight", "when": "> 100"}, {"action": "highlight", "when": "duplicates"}
    )
    assert texts(found) == [
        "Highlight Amount over 100 in yellow",
        "Highlight rows that come up again in yellow",
    ]


def test_to_highlight_in_a_color_is_about_the_ground() -> None:
    for said in ({"color": "red"}, {"fill": "red"}):
        found, _ = draft({"action": "highlight", "cells": "Amount", "when": "> 150", **said})
        assert texts(found) == ["Highlight Amount over 150 in red"]
        assert list(found.changes[0]["edits"][0]["rule"]["look"]) == ["fill"]


# Charts and pivot tables --------------------------------------------------------------------------


def charts(data: bytes) -> dict[str, list[tuple[str, str, list[str]]]]:
    book = Workbook(data)
    return {
        name: [(one.kind, one.title, one.refs) for one in there]
        for n, (name, _, _) in enumerate(book.sheets)
        if (there := hung(book, n))
    }


def test_a_list_is_added_up_before_it_is_drawn() -> None:
    _, data = draft({"action": "chart", "columns": ["Category", "Amount"]})
    title = "Amount by category"
    assert charts(data) == {title: [("column", title, [f"'{title}'!$B$4:$B$7"])]}
    found, data = draft(
        {"action": "chart", "columns": ["Category", "Amount"], "stacked": "percent"}
    )
    assert texts(found)[0].startswith('Column chart "')  # Every column would be as high.
    # What's added up already is drawn as it is.
    _, data = draft({"action": "chart", "columns": ["Item", "Total"], "kind": "bar"}, data=COSTS)
    assert charts(data) == {"Costs": [("bar", "Total by item", ["Costs!$D$2:$D$4"])]}


def test_what_is_called_a_total_is_one() -> None:
    step = {"action": "chart", "columns": ["Total"], "title": "Total by item"}
    _, data = draft(step, data=COSTS)
    assert charts(data) == {
        "Total by item": [("column", "Total by item", ["'Total by item'!$B$4:$B$5"])]
    }


def test_a_title_says_what_is_drawn() -> None:
    for title, points in [
        ("Spending by category", [4]),
        ("Accounts", [2]),
        ("Amount by month", [3]),
        ("Categories over time", [3, 3, 3, 3]),
    ]:
        _, data = draft({"action": "chart", "title": title})
        [(_, _, refs)] = charts(data)[title]
        rows = [[int(n) for n in re.findall(r"\$(\d+)", ref)] for ref in refs]
        assert [last - first + 1 for first, last in rows] == points


def test_a_pivot_table_stays_off_its_list() -> None:
    # Small models say the list's own sheet when they mean what's added up.
    by_kind = {"action": "pivot", "on": "Spending", "rows": ["Category"], "values": ["Amount"]}
    found, data = draft(by_kind, {"action": "chart"})
    assert texts(found)[0].endswith('on a new sheet "Pivot"') and "in where.)" in found.notes[1]
    assert list(charts(data)) == ["Pivot"]
    found, data = draft({**by_kind, "where": "G2"}, {"action": "chart"})
    assert found.notes[1].startswith('At G2:H7 on "Spending"')
    assert list(charts(data)) == ["Spending"] and len(Workbook(data).sheets) == 1


def test_time_goes_from_left_to_right() -> None:
    steps = {"action": "pivot", "values": ["Amount"], "dates_by": "month"}
    for sides in (
        {"rows": ["Date"], "columns": ["Category"]},
        {"rows": ["Category"], "columns": ["Date"]},
    ):
        _, data = draft({**steps, **sides}, {"action": "chart", "kind": "line"})
        [(_, _, refs)] = charts(data)["Pivot"]
        assert len(refs) == 4  # A line for each category, with three months on it.
    _, data = draft({"action": "chart", "kind": "line", "title": "Spending over time"})
    [(_, _, refs)] = charts(data)["Spending over time"]
    assert len(refs) == 1


def test_a_second_pivot_table_finds_room() -> None:
    found, data = draft(
        {"action": "pivot", "on": "Overview", "rows": ["Category"], "values": ["Amount"]},
        {"action": "chart", "kind": "pie", "on": "Overview"},
        {"action": "pivot", "on": "Overview", "rows": ["month"], "columns": ["Category"]},
        {"action": "chart", "kind": "line", "on": "Overview", "columns": ["Category"]},
    )
    assert not found.problems and "D20:I25" in found.notes[3]
    assert [kind for kind, _, _ in charts(data)["Overview"]] == ["pie", "line"]


def test_a_drafted_chart_is_changed_without_piling_up() -> None:
    first, _ = draft({"action": "chart", "columns": ["Category", "Amount"], "numbers": True})
    again, data = draft(
        {"action": "chart", "kind": "pie", "replaces": "Amount by category"}, known=first.changes
    )
    assert texts(again) == [
        'Pie chart "Amount by category", added up on a new sheet "Amount by category"'
    ]
    assert again.gone == [texts(first)[0]] and len(charts(data)) == 1
    gone, data = draft(
        {"action": "remove", "what": "chart", "title": "amount by category"}, known=again.changes
    )
    assert not gone.changes and len(gone.gone) == 1


def test_nothing_is_replaced_where_there_is_nothing() -> None:
    found, data = draft(
        {"action": "pivot", "on": "By kind", "rows": ["Category"], "replaces": "By kind"},
        {"action": "chart", "kind": "pie", "title": "Kinds", "replaces": "Kinds"},
        {"action": "pivot", "on": "By account", "rows": ["Account"], "replaces": "By account"},
        {"action": "chart", "kind": "pie", "title": "Accounts", "replaces": "Accounts"},
    )
    assert len(found.changes) == 4 and not found.problems and not found.gone
    assert list(charts(data)) == ["By kind", "By account"]
    found, _ = draft({"action": "chart", "replaces": "Something else"}, data=data)
    assert 'no chart "Something else"' in found.problems[0]


def test_a_chart_in_the_file_is_drawn_another_way() -> None:
    _, data = draft(
        {"action": "pivot", "rows": ["Category"], "values": ["Amount"]},
        {"action": "chart", "kind": "column", "title": "Where it goes"},
    )
    found, after = draft({"action": "chart", "kind": "pie", "replaces": "where it goes"}, data=data)
    assert texts(found) == ['Replace the chart "where it goes" with a pie chart']
    assert charts(after) == {"Pivot": [("pie", "Where it goes", ["Pivot!$B$4:$B$7"])]}
    # Changed once more, and then taken away: the one in the file goes too.
    more, after = draft(
        {"action": "remove", "what": "chart", "title": "Where it goes"},
        data=data, known=found.changes,
    )  # fmt: skip
    assert texts(more) == ['Remove the chart "Where it goes"'] and charts(after) == {}


def test_steps_know_what_they_cannot_do_without() -> None:
    found, _ = draft(
        {"action": "pivot", "rows": ["Category"], "values": ["Amount"]},
        {"action": "chart"},
        {"action": "sort", "by": ["Amount"]},
    )
    assert [change.get("needs", []) for change in found.changes] == [[], [1], []]
    page = page_of(Opened("doc:1", "List.xlsx", "", SPENDING, True, None))
    assert charts(changed(page, found.changes, {2, 3})) == {}  # Without it there's no chart.


def test_steps_that_change_nothing_are_left_out() -> None:
    found, _ = draft(
        {"action": "tidy"},
        {"action": "freeze"},
        {"action": "format", "cells": "A1:D1", "style": "heading"},
        {"action": "sort", "by": ["Date"]},
        {"action": "sort", "by": ["Date"]},
    )
    assert len(found.changes) == 2 and [change["id"] for change in found.changes] == [1, 2]
    assert found.same == [
        "Keep the first row in view",
        "Format A1:D1: heading style",
        "Sort by Date, oldest first",
    ]


@pytest.mark.parametrize(
    ("step", "cells"),
    [
        ({"action": "format", "cells": "D2:D41"}, "D2:D41"),
        ({"action": "format", "cells": "D2:D40"}, "D2:D41"),  # Miscounted.
        ({"action": "highlight", "cells": "Spending!D2:D43"}, "Spending!D2:D41"),
        ({"action": "format", "cells": "A1:D1"}, "A1:D1"),
        ({"action": "format", "cells": "D2:D20"}, None),
        ({"action": "format", "cells": "D7"}, None),
        ({"action": "delete_rows", "cells": "A2:A40"}, None),
        ({"action": "highlight", "cells": "D2:D41", "when": "=D2>C2"}, "D2:D41"),
        ({"action": "highlight", "cells": "D2:D41", "when": "=D3>C3"}, None),
    ],
)
def test_who_names_a_whole_column_need_not_look_first(
    step: dict[str, Any], cells: str | None
) -> None:
    found = board.settled(SPENDING, SheetStep(**step), "")
    assert (found.cells if found else None) == cells


def test_a_list_is_not_typed_twice() -> None:
    there = shown(SPENDING)[:4]
    page = page_of(Opened("doc:1", "List.xlsx", mime_of("List.xlsx"), SPENDING, True, None))
    for values, again in [(there, True), ([["Food", "Joint"], ["Fun", "Card"]], False)]:
        typed = CellChange(action="insert_rows", cell="A1", values=values)
        found = drafted(page, [typed], [], "")
        assert bool(found.changes) != again and ("already" in " ".join(found.problems)) == again


def test_alike_in_every_column_says_no_columns() -> None:
    doubled = apply({"op": "sort", "at": "A2:D41", "by": [[0, False]]})
    row = shown(doubled)[40]
    doubled = Workbook(doubled).apply(
        [
            {"sheet": 0, "cell": f"{letter}42", "input": value}
            for letter, value in zip("ABCD", row, strict=True)
        ]
    )
    heads = ["Date", "Category", "Account", "Amount"]
    for step in ({}, {"by": heads}, {"columns": heads}):
        found, _ = draft({"action": "remove_duplicates", **step}, data=doubled)
        assert texts(found) == ["Remove 1 duplicate row"]


def test_lists_written_as_text_are_lists() -> None:
    steps = '[{"action": "sort", "by": ["Date"]}]'
    for after in ("", "</br>", '; "file": "Spending.xlsx"}', "]", "}"):
        args = EditSheetArgs.model_validate({"steps": steps + after})
        assert args.steps[0].by == ["Date"] and args.file == (
            "Spending.xlsx" if ";" in after else ""
        )
    assert EditSheetArgs.model_validate({"action": "tidy"}).steps[0].action == "tidy"
    one = EditSheetArgs.model_validate(
        {"steps": [{"action": "add_total", "values": "A, sum of B"}]}
    )
    assert one.steps[0].values == ["A", "sum of B"]
    typed = EditCellsArgs.model_validate({"changes": '{"cell": "B2", "values": [["5"]]}'})
    assert typed.changes[0].values == [["5"]]
    with pytest.raises(ValidationError):
        EditSheetArgs.model_validate({"steps": "sort it"})


@pytest.mark.parametrize(
    ("text", "meant"),
    [
        ('[{"a": [1, 2]}, {"b": "x]}"}', [{"a": [1, 2]}, {"b": "x]}"}]),
        ('[{"a": {"b": [1}}]', [{"a": {"b": [1]}}]),
        ('[{"a": "q\\"uo"}]]}', [{"a": 'q"uo'}]),
        ("sort it", "sort it"),
    ],
)
def test_brackets_that_are_missing_are_put_in(text: str, meant: Any) -> None:
    assert lifted(text) == meant


def test_small_slips_are_put_right() -> None:
    step = SheetStep.model_validate(
        {"action": "pivot", "rows": '["Category"]', "values": "none", "bold": "null", "extra": 1}
    )
    assert step.rows == ["Category"] and step.values == [] and step.bold is None
    found, _ = draft({"action": "sort", "by": ["Amonut desc"]}, {"action": "sort", "by": ["date"]})
    assert texts(found) == ["Sort by Amount, largest first", "Sort by Date, oldest first"]


# Questions ----------------------------------------------------------------------------------------


def asked(sql: str, *files: tuple[bytes, str]) -> asking.Found:
    there = [
        table for data, name in files or [(SPENDING, "s.xlsx")] for table in tables_of(data, name)
    ]
    return Tables(there).ask(sql)


@pytest.mark.parametrize(
    ("sql", "rows"),
    [
        ("SELECT SUM(Amount) FROM data WHERE Category = 'food'", [(1119.02,)]),
        ("SELECT COUNT(*) FROM Spending WHERE month(Date) = 1", [(14,)]),
        (
            "SELECT strftime('%Y-%m', Date) m, COUNT(*) FROM spending GROUP BY m LIMIT 1",
            [("2027-01", 14)],
        ),
        ("SELECT COUNT(*) FROM data WHERE Amount > '200'", [(3,)]),  # A number in quotes.
        ('SELECT COUNT(*) FROM data WHERE Category = "Fun"', [(10,)]),  # Words in names' quotes.
        ("SELECT MAX(Amout) FROM expenses", [(234.49,)]),  # Neither name is right.
        ("```sql\nSELECT median(Amount) FROM data;\n```", [(93.62,)]),
        ("SELECT [Amount] FROM data WHERE `Amount` > 230", [(234.49,)]),
    ],
)
def test_questions_are_answered_from_every_row(sql: str, rows: list[Any]) -> None:
    found = asked(sql)
    assert [
        tuple(round(v, 2) if isinstance(v, float) else v for v in row) for row in found.rows
    ] == rows


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE Spending",
        "UPDATE data SET Amount = 0",
        "ATTACH 'x.db' AS x",
        "PRAGMA table_info(data)",
        "SELECT load_extension('x')",
        "SELECT 1; SELECT 2",
        "SELECT Nothing FROM data",
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT COUNT(*) FROM c",
    ],
)
def test_nothing_but_reading_is_possible(sql: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asking, "SECONDS", 0.3)
    with pytest.raises(Refused):
        asked(sql)


def test_totals_are_not_counted_twice_and_formulas_are_worked_out() -> None:
    table = COSTS  # Made here, so no program has worked its formulas out yet.
    assert asked("SELECT SUM(Total) FROM costs", (table, "costs.xlsx")).single == "130"
    _, data = draft({"action": "add_total"}, data=table)
    assert asked("SELECT SUM(Total) FROM costs", (data, "costs.xlsx")).single == "130"


def test_two_files_are_asked_together() -> None:
    csv = b"kind,budget\nFood,1000\nRent,1200\n"
    sql = (
        "SELECT b.kind, ROUND(SUM(s.Amount) - b.budget, 2) AS over FROM plan_2027 b "
        "JOIN Spending s ON s.Category = b.kind GROUP BY b.kind"
    )
    found = asked(sql, (SPENDING, "s.xlsx"), (csv, "plan-2027.csv"))
    assert found.rows == [("Food", 119.02), ("Rent", -201.01)]
    told = Tables([*tables_of(SPENDING, "s.xlsx"), *tables_of(csv, "plan-2027.csv")]).told()
    assert '"Spending" (40 rows, also called data): "Date" date' in told
    assert '"plan-2027" (2 rows): "kind" text, "budget" number (such as 1000)' in told


def test_who_finds_nothing_sees_how_a_row_is() -> None:
    there = Tables(tables_of(b"day,who,what\n13/01/2027,Avery,12.50\n", "orders-1.csv"))
    for sql in (
        "SELECT * FROM data WHERE day LIKE '%/01/%'",
        "SELECT SUM(what) FROM \"orders-1\" WHERE day > '2028'",
    ):
        found = there.ask(sql)
        row = 'The first row of "orders-1": "day" 2027-01-13, "who" Avery, "what" 12.5'
        assert found.nothing and there.first(found.sql) == row
    assert not there.ask("SELECT COUNT(*) FROM data").nothing


def test_long_results_are_cut_and_said_to_be() -> None:
    rows = "\n".join(str(n) for n in range(500))
    found = asked("SELECT n FROM data ORDER BY n", (f"n\n{rows}".encode(), "n.csv"))
    told = asking.told(found)
    assert found.count == 500 and told.endswith(
        "(and 440 more rows that aren't shown: narrow it down)"
    )
    assert asking.told(asked("SELECT 1 AS one WHERE 1 = 2")) == "one\n(no rows)"

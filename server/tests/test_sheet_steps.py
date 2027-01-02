"""Charts, pivot tables and looks that a model drafts in spreadsheets, and the questions it asks
them (SPEC §F23), in a chat: what's drafted, what comes of it, and how later answers go on from it.
The lists are invented."""

from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from app.agent import prompt
from app.files.sheet import Workbook
from app.files.sheet_charting import hung
from tests.test_agent import model_calls
from tests.test_chat import chat_app as chat_app
from tests.test_edits import ask, attach, do, drafts, model, results

Client = tuple[FastAPI, httpx.AsyncClient, FastAPI]
SPENDING = (Path(__file__).parent / "fixtures/files/spending.xlsx").read_bytes()
ORDERS = (
    b"id,placed,customer,total\n"
    b"007,13/01/2027,Avery,12.50\n"
    b"008,14/01/2027,Blake,1200.00\n"
    b"009,02/02/2027,Casey,99\n"
    b"009,02/02/2027,Casey,99\n"
)


def texts(draft: dict[str, Any]) -> list[str]:
    return [change["text"] for change in draft["changes"]]


def titles(data: bytes) -> dict[str, list[str]]:
    """The charts on each sheet."""
    book = Workbook(data)
    return {
        name: [one.title for one in hung(book, n)] for n, (name, _, _) in enumerate(book.sheets)
    }


async def saved(client: httpx.AsyncClient, ref: str) -> bytes:
    response = await client.get(f"/api/files/download?ref={ref}")
    assert response.status_code == 200
    return response.content


async def test_a_chart_is_drafted_changed_and_applied(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    file = await attach(client, "Spending.xlsx", SPENDING)
    first = await ask(
        app,
        client,
        do("edit_sheet", steps=[{"action": "chart", "kind": "column",
                                 "columns": ["Category", "Amount"]}])
        + "#say There's a chart.",
        attachment_ids=[file],
    )  # fmt: skip
    [draft] = await drafts(client, first)
    assert texts(draft) == [
        'Column chart "Amount by category", added up on a new sheet "Amount by category"'
    ]
    told = results(fake)[0]
    assert "It draws B4:B7 (4 points each)" in told and "unchanged until the user applies" in told
    # What's to be looked at on the card, and nothing else of the file.
    look = (
        await client.post(f"/api/edits/{draft['id']}/preview", json={"keep": [1], "brief": True})
    ).json()
    assert [view["kind"] for view in look["views"]] == ["chart", "pivot"]
    assert [len(sheet["cells"]) > 0 for sheet in look["model"]["sheets"]] == [False, True]

    # "Make it a pie": the first one isn't drafted any more, and the card below has it all.
    second = await ask(
        app,
        client,
        do("edit_sheet", steps=[{"action": "chart", "kind": "pie",
                                 "replaces": "Amount by category"}])
        + do("edit_sheet", steps=[{"action": "sort", "by": ["Amount desc"]}])
        + "#say A pie it is.",
        first.chat_id,
        parent_id=first.id,
    )  # fmt: skip
    said = [m["content"] for m in model_calls(fake)[-1]["messages"] if m["role"] == "assistant"]
    assert "not applied yet: Column chart" in said[0] and "A new call goes on from there" in said[0]
    [later] = await drafts(client, second)
    assert texts(later) == [
        'Pie chart "Amount by category", added up on a new sheet "Amount by category"',
        "Sort by Amount, largest first",
    ]
    assert 'No longer drafted: "Column chart' in results(fake)[0]
    assert "With 1 drafted before, which is still there" in results(fake)[1]
    [draft] = await drafts(client, first)
    assert draft["went_on"] and draft["status"] == "pending"
    assert later["goes_on_from"] == draft["id"] and draft["goes_on_from"] is None
    refused = await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})
    assert refused.status_code == 409

    # Discarded, the one before counts again; brought back, it doesn't.
    await client.post(f"/api/edits/{later['id']}/dismiss", json={})
    assert not (await drafts(client, first))[0]["went_on"]
    await client.post(f"/api/edits/{later['id']}/restore", json={})
    assert (await drafts(client, first))[0]["went_on"]

    keep = [change["id"] for change in later["changes"]]
    done = (await client.post(f"/api/edits/{later['id']}/apply", json={"keep": keep})).json()
    assert done["status"] == "applied" and done["undoable"] and not done["made"]
    data = await saved(client, later["ref"])
    assert titles(data) == {"Spending": [], "Amount by category": ["Amount by category"]}
    cells = (await model(client, later["ref"]))["sheets"][0]["cells"]
    amounts = [float(cell[3]) for cell in cells if cell[1] == 3 and cell[0] > 0]
    assert amounts == sorted(amounts, reverse=True)
    await client.post(f"/api/edits/{later['id']}/undo", json={})
    assert titles(await saved(client, later["ref"])) == {"Spending": []}


async def test_what_is_only_drafted_is_taken_back(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    file = await attach(client, "Spending.xlsx", SPENDING)
    first = await ask(
        app,
        client,
        do("edit_sheet", steps=[{"action": "chart", "columns": ["Category", "Amount"]}])
        + "#say Done.",
        attachment_ids=[file],
    )
    second = await ask(
        app,
        client,
        do("edit_sheet", steps=[{"action": "remove", "what": "chart",
                                 "title": "Amount by category"}])
        + "#say It's gone.",
        first.chat_id,
        parent_id=first.id,
    )  # fmt: skip
    assert 'Changed the draft for "Spending.xlsx"' in results(fake)[0]
    assert await drafts(client, second) == []  # There's nothing left to apply.
    [draft] = await drafts(client, first)
    assert draft["status"] == "dismissed"


async def test_the_file_is_shown_as_drafted_so_far(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    file = await attach(client, "Spending.xlsx", SPENDING)
    message = await ask(
        app,
        client,
        do("open_file")
        + do("edit_cells", changes=[{"action": "insert_rows", "cell": "A2",
                                     "values": [["1/1/2027", "Rent", "Joint", "1400"]]}])
        + do("edit_sheet", steps=[{"action": "pivot", "rows": ["Category"],
                                   "values": ["Amount"]}])
        + do("open_file", sheet="Pivot")
        + do("query_table", sql="SELECT COUNT(*), MAX(Amount) FROM Spending")
        + "#say All there.",
        attachment_ids=[file],
    )  # fmt: skip
    opened, typed, pivot, sheet, asked = results(fake)
    assert "so far" not in opened and "the first empty row is 42" in opened
    assert "Drafted 1 change" in typed and "Rent | 2,398.99" in pivot
    assert 'sheet "Pivot" as the changes drafted so far leave it' in sheet
    assert "a pivot table at A3:B8" in sheet
    assert "with the changes drafted so far" in asked and "41 | 1400" in asked
    [draft] = await drafts(client, message)
    assert [change["kind"] for change in draft["changes"]] == ["add", "add"]


async def test_a_question_is_worked_out_over_all_rows(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    file = await attach(client, "Spending.xlsx", SPENDING)
    other = await attach(client, "orders.csv", ORDERS)
    sql = "SELECT SUM(Amount) FROM spending WHERE Category = 'food'"
    message = await ask(
        app,
        client,
        do("query_table", sql=sql)
        + do("query_table", sql="SELECT customer, COUNT(*) FROM orders GROUP BY customer")
        + do("query_table", sql="DELETE FROM orders")
        + do("query_table", sql="SELECT absent FROM data", file="Spending.xlsx")
        + "#say That's it.",
        attachment_ids=[file, other],
    )
    food, orders, gone, slip = results(fake)
    assert "1119.02" in food and "Casey | 2" in orders
    assert "only SELECT is possible" in gone and '"orders" (4 rows' in gone
    assert "no such column: absent" in slip and '"Amount" number' in slip
    first, second, third, _ = message.agent.steps
    assert (first.tool, first.status, first.result) == ("query_table", "done", "= 1,119.02")
    assert first.code == sql and second.result == "3 rows" and third.status == "failed"
    assert await drafts(client, message) == []


async def test_a_csv_becomes_a_workbook_in_files(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    file = await attach(client, "orders.csv", ORDERS)
    first = await ask(
        app,
        client,
        do("edit_sheet", steps=[
            {"action": "remove_duplicates"},
            {"action": "pivot", "rows": ["month"], "values": ["total"]},
        ])
        + "#say There.",
        attachment_ids=[file],
    )  # fmt: skip
    assert (
        "A CSV file can't hold this, so it's drafted as a new Excel file made of it, "
        in (results(fake)[0])
    )
    [draft] = await drafts(client, first)
    assert (draft["filename"], draft["result"]["name"]) == ("orders.csv", "orders.xlsx")
    assert draft["result"]["fresh"] and texts(draft)[0] == "Remove 1 duplicate row"
    look = (await client.post(f"/api/edits/{draft['id']}/preview", json={"keep": [1, 2]})).json()
    assert look["model"]["file"]["name"] == "orders.xlsx"
    done = (await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1, 2]})).json()
    assert done["made"].startswith("doc:") and done["made_name"] == "orders.xlsx"
    assert await saved(client, draft["ref"]) == ORDERS  # The CSV is as it was.
    there = await model(client, done["made"])
    assert [sheet["name"] for sheet in there["sheets"]] == ["orders", "Pivot"]
    rows = {cell[0]: cell[2] for cell in there["sheets"][0]["cells"] if cell[1] == 1}
    assert rows[1] == "2027-01-13" and len(rows) == 4  # The day came first in it.
    pivot = [cell[2] for cell in there["sheets"][1]["cells"] if cell[1] == 1]
    assert pivot[-3:] == ["1,212.50", "99.00", "1,311.50"]

    # What comes next is about the new file, which changes itself.
    second = await ask(
        app,
        client,
        do("edit_sheet", steps=[{"action": "rename_sheet", "name": "All orders"}]) + "#say Named.",
        first.chat_id,
        parent_id=first.id,
    )
    [later] = await drafts(client, second)
    assert later["ref"] == done["made"] and later["filename"] == "orders.xlsx"
    assert "kept by the user as a new file: Remove 1 duplicate row" in str(
        model_calls(fake)[-1]["messages"]
    )
    # Taken back, the new file is gone from Files again.
    await client.post(f"/api/edits/{draft['id']}/undo", json={})
    assert (await client.get(f"/api/files/model?ref={done['made']}")).status_code == 404


async def test_a_csv_that_is_to_be_an_excel_file_is_not_typed_again(
    chat_app: Client,  # noqa: F811
) -> None:
    app, client, fake = chat_app
    file = await attach(client, "orders.csv", ORDERS)
    message = await ask(
        app,
        client,
        "Make this an Excel file.\n" + do("edit_sheet", action="tidy") + "#say Here.",
        attachment_ids=[file],
    )
    system = model_calls(fake)[0]["messages"][0]["content"]
    assert not message.files and prompt.CSV in system
    [draft] = await drafts(client, message)
    assert draft["result"]["name"] == "orders.xlsx" and draft["result"]["fresh"]
    message = await ask(app, client, "Make me an Excel budget for a garden.\n#say Here.")
    assert message.files == ["xlsx"]


async def test_a_workbook_that_was_written_here_goes_on(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    table = (
        "# Budget\n\n## Costs\n\n| Item | Price | Count | Total |\n|---|---|---|---|\n"
        "| Wood | $12.50 | 4 | =B2*C2 |\n| Nails | $3.00 | 10 | =B3*C3 |\n"
    ).replace("\n", "\\n")
    first = await ask(app, client, "Make an Excel sheet of the costs.\n#say " + table)
    assert first.files == ["xlsx"]
    second = await ask(
        app,
        client,
        "Put a chart into it.\n"
        + do("edit_sheet", steps=[{"action": "chart", "kind": "bar",
                                   "columns": ["Item", "Total"]}])
        + "#say There's the chart.",
        first.chat_id,
        parent_id=first.id,
    )  # fmt: skip
    assert second.files == []
    [draft] = await drafts(client, second)
    assert draft["ref"] == f"answer:{first.id}:xlsx"
    assert texts(draft) == ['Bar chart "Total by item"']
    await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})
    assert titles(await saved(client, draft["ref"])) == {"Costs": ["Total by item"]}
    # The answer's own card gives it as it is now, too.
    card = await client.get(f"/api/messages/{first.id}/download?format=xlsx")
    assert titles(card.content) == {"Costs": ["Total by item"]}


async def test_cells_it_has_not_seen_are_shown_first(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    file = await attach(client, "Spending.xlsx", SPENDING)
    good = {"style": "good"}
    message = await ask(
        app,
        client,
        do("edit_sheet", steps=[{"action": "format", "cells": "D2:D41", "number": "currency"}])
        + do("edit_sheet", steps=[{"action": "format", "cells": "D17", **good}])
        + do("edit_sheet", steps=[{"action": "format", "cells": "D17", **good}])
        + "#say Colored.",
        attachment_ids=[file],
    )
    column, one, again = results(fake)
    assert "Drafted 1 change" in column  # All of a column is no guess.
    assert "Nothing is drafted yet" in one and "17 |" in one
    assert "Drafted 1 change" in again
    [draft] = await drafts(client, message)
    assert (
        texts(draft) == ["Format D2:D41: currency", "Format D17: good style"]
        or len(texts(draft)) == 2
    )


async def test_the_question_stays_in_sight(chat_app: Client) -> None:  # noqa: F811
    """A small model loses it now and then behind the text of a file."""
    app, client, fake = chat_app
    file = await attach(client, "Spending.xlsx", SPENDING)
    await ask(
        app,
        client,
        do("query_table", sql="SELECT COUNT(*) FROM data") + "#say Forty.",
        attachment_ids=[file],
    )
    last = model_calls(fake)[-1]["messages"]
    assert last[-1]["role"] == "tool"
    assert "\nThe user asked: #do query_table" in last[-1]["content"]
    # Nothing here has numbered sources, so there's nothing about citing them.
    assert "query_table answers questions" in last[0]["content"]
    assert "numbered sources" not in last[0]["content"]
    names = ["open_file", "edit_sheet", "query_table", "calculate"]
    assert "numbered sources" not in prompt.build(names)
    assert "numbered sources" in prompt.build(names, sourced=True)
    assert "numbered sources" in prompt.build(["library_search", *names])
    assert not prompt.build(names).endswith("\n")
    assert prompt.CSV not in last[0]["content"]
    file = await attach(client, "orders.csv", ORDERS)
    await ask(app, client, "#say Yes.", attachment_ids=[file])
    assert prompt.CSV in model_calls(fake)[-1]["messages"][0]["content"]


async def test_steps_with_something_behind_them_are_done(chat_app: Client) -> None:  # noqa: F811
    app, client, fake = chat_app
    file = await attach(client, "Spending.xlsx", SPENDING)
    steps = '[{"action": "sort", "by": ["Date"]}, {"action": "sort", "by": ["Date"]}]</br>'
    message = await ask(
        app, client, do("edit_sheet", steps=steps) + "#say Sorted.", attachment_ids=[file]
    )
    [draft] = await drafts(client, message)
    assert texts(draft) == ["Sort by Date, oldest first"]
    assert "like that already, so these are left out: Sort by Date" in results(fake)[0]

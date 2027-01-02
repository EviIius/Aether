"""Changes a model drafts to files and Jake applies (SPEC §F23). A scripted model asks for them;
every file is invented."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.agent import prompt
from app.agent.loop import Agent
from app.edits import cells, markdown, preview, text
from app.edits.lines import listing
from app.edits.marks import locate, parse, pieces, show
from app.edits.reach import WORDS, Editable
from app.edits.text import LineChange
from app.files.sheet import Workbook
from app.files.slides import Deck
from app.files.word import Word
from app.office import docx
from app.runs.context import Context
from app.schemas import Chat, ModelInfo
from tests.decks import season
from tests.test_agent import model_calls
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_files import NOTES, deck, styled
from tests.test_library import select, terminal

App = tuple[FastAPI, httpx.AsyncClient, FastAPI]
BUDGET = (Path(__file__).parent / "fixtures/files/budget.xlsx").read_bytes()
RENT = """# Rental agreement

The monthly rent is $400, due on the first.

## Utilities

- Water
- Heat
"""


# Words -------------------------------------------------------------------------------------


def test_stars_are_bold_and_italic_and_nothing_else_is() -> None:
    assert parse("Pay **$450** *now*, 5 * 3 * 2") == [
        {"text": "Pay "},
        {"text": "$450", "b": True},
        {"text": " "},
        {"text": "now", "i": True},
        {"text": ", 5 * 3 * 2"},
    ]
    mixed: list[dict[str, Any]] = [
        {"text": "Pay "},
        {"text": "$450 ", "b": True},
        {"text": "now"},
    ]
    assert show(mixed) == "Pay **$450** now"
    assert show([{"text": "All of it", "b": True}]) == "All of it"  # A heading isn't starred.


def test_a_quotation_is_found_in_spite_of_quotes_dashes_and_capitals() -> None:
    line = "It’s “fine” – really  so"
    assert locate(line, 'it\'s "fine" - really so') == [(0, len(line))]
    assert locate("rent and Rent", "Rent") == [(9, 13)]
    assert locate("nothing", " ") == []


@pytest.mark.parametrize(
    ("old", "new", "shown"),
    [
        ("The rent is $400 a month.", "The rent is $450 a month.",
         "=The rent is |-$400|+$450|= a month."),
        ("We recieve teh goods.", "We receive the goods.",
         "=We |-recieve teh|+receive the|= goods."),
        ("Red, green and blue.", "Something else altogether here, friend",
         "-Red, green and blue.|+Something else altogether here, friend"),
    ],
)  # fmt: skip
def test_only_what_is_different_is_marked(old: str, new: str, shown: str) -> None:
    sign = {"same": "=", "out": "-", "in": "+"}
    assert "|".join(sign[p.kind] + p.text for p in pieces(old, new)) == shown


def drafted(model: dict[str, Any], *asked: dict[str, Any]) -> tuple[Any, list[Any], list[str]]:
    page, known = listing(model), []  # type: ignore[var-annotated]
    problems = text.draft(page, [LineChange(**one) for one in asked], known)
    return page, known, problems


def test_a_word_document_changes_line_by_line() -> None:
    page, known, problems = drafted(
        Word(styled()).model(),
        {"line": 2, "find": "$400", "text": "$450"},
        {"line": "L2", "find": "friday", "text": "Monday"},
        {"line": 3, "text": "Intro with **bold words**, and a link."},
        {"line": 4, "action": "insert_after", "text": "Do these in order:\n- Zeroth bullet"},
        {"line": 6, "action": "delete"},
        {"line": 16, "action": "add_row_after", "text": "C3 | 12 | $9.00"},
        {"line": 13, "action": "delete_row"},
        {"line": 0, "action": "insert_after", "text": "# Draft"},
        {"line": 1, "text": "# Garden plot plan 2027"},
        # What can't be done is said, in words to act on.
        {"line": 99, "text": "x"},
        {"find": "nothing like it", "text": "x"},
        {"line": 5, "text": "[bullet] First bullet"},
        {"line": 8, "find": "Three", "text": "x"},
        {"line": 1, "action": "add_row_after", "text": "x"},
    )
    assert problems == [
        "there is no L99",
        '"nothing like it" isn\'t in the file: open it and quote it exactly',
        'L8 doesn\'t say "Three", it says "One"',
        "L1 isn't in a table",
    ]
    after = Word(Word(styled()).apply(text.operations(page, known))).model()
    assert listing(after).told() == [
        "L1 [heading 1] Draft",
        "L2 [heading 1] Garden plot plan 2027",
        "L3 Pay $450 by Monday, not later",
        "L4 Intro with **bold words**, and a link.",
        "L5 [heading 1] Steps",
        "L6 Do these in order:",
        "L7 [bullet] Zeroth bullet",
        "L8 [bullet] First bullet",
        "L9 [bullet] Nested one",
        "L10 [1.] One",
        "L11 [2.] Two",
        "[table 1, row 1] L12 Plot | L13 Size | L14 Cost",
        "[table 1, row 2] L15 B2 | L16 20 | L17 $40.50",
        "[table 1, row 3] L18 C3 | L19 12 | L20 $9.00",
    ]
    shown = [text.seen(page, change) for change in known]
    assert [(one.kind, one.place) for one in shown[:4]] == [
        ("change", "Garden plot plan"),
        ("change", "Garden plot plan"),
        ("change", "Garden plot plan"),
        ("add", "Steps"),
    ]
    assert [(c.label, c.after) for c in shown[5].cells] == [
        ("Plot", "C3"),
        ("Size", "12"),
        ("Cost", "$9.00"),
    ]


def test_a_later_change_takes_the_place_of_an_earlier_one() -> None:
    _, known, _ = drafted(
        Word(styled()).model(),
        {"line": 2, "find": "$400", "text": "$450"},
        {"line": 2, "find": "$400", "text": "$475"},
        {"line": 5, "text": "Zeroth bullet"},
        {"line": 5, "action": "delete"},
    )
    assert [(one["do"], one.get("runs")) for one in known] == [
        ("words", [{"text": "$475"}]),
        ("remove", None),
    ]


@pytest.mark.parametrize(
    ("find", "words", "after"),
    [
        # It quotes one word and writes out the whole line.
        ("hosue", "No smoking in the house or the garden.",
         "No smoking in the house or the garden."),
        ("hosue", "in the house", "No smoking in the house or the garden."),
        ("hosue", "house or the yard", "No smoking in the house or the yard or the garden."),
        ("the garden", "the yard", "No smoking in the hosue or the yard."),
        ("smoking", "smoking, no smoking", "No smoking, no smoking in the hosue or the garden."),
        ("garden.", "garden. No candles.", "No smoking in the hosue or the garden. No candles."),
    ],
)  # fmt: skip
def test_words_written_out_around_a_quotation_are_not_doubled(
    find: str, words: str, after: str
) -> None:
    old = "No smoking in the hosue or the garden."
    page, known, problems = drafted(
        {"kind": "text", "text": old}, {"line": 1, "find": find, "text": words}
    )
    assert not problems and text.written(old, page, known) == after


def test_a_model_can_correct_its_own_draft() -> None:
    page, known, problems = drafted(
        Word(styled()).model(),
        {"line": 2, "text": "Please pay **$450** by Friday, or do please be late."},
        {"line": 2, "find": "or do please be late", "text": "or tell us"},
        {"line": 4, "action": "insert_after", "text": "Do this in ordre."},
        {"line": 4, "find": "ordre", "text": "order"},
    )
    assert not problems and len(known) == 2
    after = listing(Word(Word(styled()).apply(text.operations(page, known))).model()).told()
    assert after[1] == "L2 Please pay **$450** by Friday, or tell us."
    assert after[4] == "L5 Do this in order."


def marked_up(page: Any, after: Any, known: list[Any]) -> list[str]:
    """What a preview shows, line by line: new ones with +, changed ones with ~, gone with -."""
    told = preview.of_lines(page, listing(after), known, [])
    marks = {mark.id: mark for mark in told.marks}
    out = []
    for one in [one for one in told.gone if one.before]:
        out.append(f"- {one.text}")
    for line in listing(after).lines:
        mark = marks.get(line.id)
        sign = "+" if mark and mark.new else "~" if mark else "="
        out.append(f"{sign} {line.text}")
        out += [f"- {one.text}" for one in told.gone if one.after == line.id]
    return out


def test_a_preview_marks_what_is_different() -> None:
    page, known, _ = drafted(
        Word(styled()).model(),
        {"line": 1, "action": "delete"},
        {"line": 2, "find": "$400", "text": "$450"},
        {"line": 4, "action": "insert_after", "text": "Do these in order:\n- Zeroth bullet"},
        {"line": 6, "action": "delete"},
        {"line": 16, "action": "add_row_after", "text": "C3 | 12 | $9.00"},
        {"line": 13, "action": "delete_row"},
    )
    for number, change in enumerate(known, 1):
        change["id"] = number
    after = Word(Word(styled()).apply(text.operations(page, known))).model()
    assert marked_up(page, after, known) == [
        "- Garden plot plan",
        "~ Pay $450 by Friday, not later",
        "= Intro with bold words, italics and a link.",
        "= Steps",
        "+ Do these in order:",
        "+ Zeroth bullet",
        "= First bullet",
        "- Second bullet",
        "= Nested one",
        "= One",
        "= Two",
        "= Plot",
        "= Size",
        "= Cost",
        "= B2",
        "= 20",
        "= $40.50",
        "+ C3",
        "+ 12",
        "+ $9.00",
        "= ",
    ]
    told = preview.of_lines(page, listing(after), known, [])
    lines = {line.id: line.text for line in listing(after).lines}
    assert {n: lines[place] for n, place in told.places.items()} == {
        1: "Pay $450 by Friday, not later",
        2: "Pay $450 by Friday, not later",
        3: "Do these in order:",
        4: "First bullet",
        5: "C3",
        6: "Cost",
    }
    # One that's left out has its place too.
    after = Word(Word(styled()).apply(text.operations(page, known[2:]))).model()
    places = preview.of_lines(page, listing(after), known[2:], known[:2]).places
    lines = {line.id: line.text for line in listing(after).lines}
    assert [lines[places[n]] for n in (1, 2)] == [
        "Garden plot plan",
        "Pay $400 by Friday, not later",
    ]


def test_a_slide_says_what_it_holds_besides_text() -> None:
    model = Deck(deck()).model()
    boxes = [{"type": "picture"}, {"type": "picture"}, {"type": "chart", "label": "Chart"}]
    model["slides"][0]["shapes"] += [*boxes, {"type": "other", "label": ""}]
    bare = {"index": 2, "shapes": [{"type": "other", "label": "Object"}]}
    model["slides"].append(bare)
    told = listing(model).told()
    assert told[0] == "--- Slide 1 --- (also here, not as text: 2 pictures, a chart)"
    assert "--- Slide 2 ---" in told
    assert told[-1] == "--- Slide 3 --- (also here, not as text: an object)"


def test_a_deck_gets_slides_and_words() -> None:
    page, known, problems = drafted(
        Deck(deck()).model(),
        {"line": 2, "find": "May", "text": "June"},
        {"line": 3, "action": "insert_after", "text": "Compost rota"},
        {"line": 1, "action": "add_slide_after", "text": "# Who\n- Avery\n  - Mondays\n- Blake"},
        {"line": 6, "action": "delete_slide"},
        {"line": 4, "text": "2"},
    )
    assert problems == ["L4 can't be changed here"]
    model = Deck(Deck(deck()).apply(text.operations(page, known))).model()
    for number, change in enumerate(known, 1):
        change["id"] = number
    assert marked_up(page, model, known) == [
        "= Garden co-op",
        "~ Plots open in June",
        "= Water rota",
        "+ Compost rota",
        "= 1",
        "+ Who",
        "+ Avery",
        "+ Mondays",
        "+ Blake",
    ]
    after = listing(model)
    assert after.told() == [
        "--- Slide 1 ---",
        "L1 [title] Garden co-op",
        "L2 Plots open in June",
        "L3 Water rota",
        "L4 Compost rota",
        "L5 1 (can't be changed here)",
        "--- Slide 2 ---",
        "L6 [title] Who",
        "L7 Avery",
        "L8 Mondays",
        "L9 Blake",
    ]


def test_a_table_on_a_slide_gets_words_and_rows() -> None:
    data = season()
    model = Deck(data).model()
    told = listing(model).told()
    assert told[:5] == [
        "--- Slide 1 ---",
        "L1 Who waters when",
        "[table 1, row 1] L2 Week | L3 Waters | L4 Turns the compost",
        "[table 1, row 2] L5 1 | L6 Avery | L7 Blake",
        "[table 1, row 3] L8 2 | L9 Casey | L10 (empty)",
    ]
    page, known, problems = drafted(
        model,
        {"line": 10, "text": "Drew"},
        {"line": 4, "find": "Turns the", "text": "Carries"},
        {"line": 8, "action": "add_row_after", "text": "3 | Mara | Priya"},
        {"line": 5, "action": "delete_row"},
    )
    assert problems == []
    after = Deck(Deck(data).apply(text.operations(page, known))).model()
    [grid] = [one for one in after["slides"][0]["shapes"] if one["type"] == "table"]
    words = [
        ["".join(r["text"] for p in c["paragraphs"] for r in p["runs"]) for c in row["cells"]]
        for row in grid["rows"]
    ]
    assert words == [
        ["Week", "Waters", "Carries compost"],
        ["2", "Casey", "Drew"],
        ["3", "Mara", "Priya"],
    ]


def test_a_text_file_keeps_its_blank_lines() -> None:
    page, known, problems = drafted(
        {"kind": "text", "text": NOTES},
        {"line": 1, "text": "# New title\n\nWith a line"},
        {"line": 3, "action": "insert_after", "text": "Another paragraph"},
        {"line": 7, "action": "insert_after", "text": "- One more"},
        {"line": 9, "action": "delete"},
    )
    assert not problems
    written = text.written(NOTES, page, known)
    assert written.startswith("# New title\n\nWith a line\n\nIntro with **bold words**")
    assert "\n\nAnother paragraph\n\n## Steps\n\n- First bullet\n- One more\n- Second" in written
    assert "Nested one" not in written and written.endswith("| B2 | 20 | $40.50 |\n")
    for number, change in enumerate(known, 1):
        change["id"] = number
    shown = marked_up(page, {"kind": "text", "text": written}, known)
    assert shown[:5] == ["~ # New title", "+ ", "+ With a line", "= ", shown[4]]
    assert [line for line in shown if line[0] in "+-"][2:] == [
        "+ ",
        "+ Another paragraph",
        "+ - One more",
        "-   - Nested one",
    ]
    windows = NOTES.replace("\n", "\r\n")
    page, known, _ = drafted({"kind": "text", "text": windows}, {"find": "Intro", "text": "Now"})
    assert text.written(windows, page, known) == windows.replace("Intro", "Now")


# Cells -------------------------------------------------------------------------------------


def asked(*changes: dict[str, Any]) -> list[cells.CellChange]:
    return [cells.CellChange(**change) for change in changes]


def test_rows_can_be_left_out_and_the_rest_still_lands_right() -> None:
    before = cells.sheets(Workbook(BUDGET).model())
    known: list[dict[str, Any]] = []
    problems = cells.draft(
        before,
        "budget",
        asked(
            {"cell": "B7", "values": "1500"},
            {"action": "insert_rows", "cell": "A14", "values": [["1/1/2027", 1400, 300, 50]]},
            {"cell": "B17", "values": [["=AVERAGE(B2:B14)*2"]]},
            {"action": "delete_rows", "cell": "A3:A4"},
        ),
        known,
    )
    assert not problems
    for number, change in enumerate(known, 1):
        change["id"] = number

    def after(*keep: int) -> cells.Sheet:
        data = Workbook(BUDGET).apply(cells.edits(known, set(keep)))
        return cells.sheets(Workbook(data).model())[0]

    everything = after(1, 2, 3, 4)
    assert everything.shown(11, 0) == "Jan 2027" and everything.shown(12, 0) == "Total"
    assert everything.typed(12, 1) == "=SUM(B2:B12)"
    assert everything.typed(14, 1) == "=AVERAGE(B2:B12)*2"
    # Without the new row the average stands a row higher, and its formula names one row less.
    without = after(1, 3)
    assert without.typed(15, 1) == "=AVERAGE(B2:B13)*2" and without.shown(6, 1) == "$1,500.00"
    # Without the rows that go, what was to come before them stays where it was.
    assert after(2).shown(13, 0) == "Jan 2027" and after(4).shown(2, 0) == "Apr 2026"


def test_formulas_that_follow_by_themselves_are_no_change() -> None:
    before = cells.sheets(Workbook(BUDGET).model())
    known: list[dict[str, Any]] = []
    problems = cells.draft(
        before,
        "",
        asked(
            {"action": "insert_rows", "cell": "A14", "values": [["1/1/2027", 1400]]},
            {"cell": "B15", "values": [["=SUM(B2:B14)", "=SUM(C2:C14)"]]},
        ),
        known,
    )
    assert not problems and [one["do"] for one in known] == ["insert_rows"]


def test_cells_are_checked_before_they_are_drafted() -> None:
    before = cells.sheets(Workbook(BUDGET).model())
    known: list[dict[str, Any]] = []
    problems = cells.draft(
        before,
        "",
        asked(
            {"cell": "B7", "values": [["1250"]]},
            {"cell": "ZZZ9", "values": "1"},
            {"cell": "B2", "values": "=SUM(B3"},
            {"cell": "nowhere", "values": "1"},
            {"cell": "B8", "values": 5},
            {"cell": "B8", "values": 6},
        ),
        known,
    )
    assert problems == [
        "ZZZ9 is beyond what Aether can change",
        "B2: the formula =SUM(B3 isn't complete",
        "“nowhere1” isn't a cell.",
    ]
    assert [one["cells"] for one in known] == [[{"cell": "B8", "was": "1260", "input": "6"}]]
    # What it says already is only worth a word when that's all there is.
    assert cells.draft(before, "", asked({"cell": "B7", "values": 1250}), []) == [
        "B7 says that already"
    ]
    lines, parts = cells.told(before[0], 1, 600)
    assert parts > 2 and lines[1].startswith("1 | Month | Rent")
    second, _ = cells.told(before[0], 2, 600)
    assert second[1] == lines[1] and second[2] != lines[2]  # Each part has the headings.


# In a chat ---------------------------------------------------------------------------------


async def ask(
    app: FastAPI, client: httpx.AsyncClient, content: str, chat: str | None = None, **more: Any
) -> Any:
    if chat is None:
        chat = (
            await client.post(
                "/api/chats",
                json={
                    "connection_id": app.state.test_connection,
                    "model_id": "fake-tools",
                    "web_enabled": False,
                },
            )
        ).json()["id"]
    response = await client.post(f"/api/chats/{chat}/messages", json={"content": content, **more})
    assert response.status_code == 202, response.text
    return (await finish(app, response.json())).message


async def attach(client: httpx.AsyncClient, name: str, data: bytes) -> str:
    response = await client.post("/api/attachments", files={"file": (name, data)})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def do(tool: str, **arguments: Any) -> str:
    return f"#do {tool} {json.dumps(arguments)}\n"


def results(fake: FastAPI) -> list[str]:
    """What the tools told the model in the latest answer."""
    return [m["content"] for m in model_calls(fake)[-1]["messages"] if m["role"] == "tool"]


async def drafts(client: httpx.AsyncClient, message: Any) -> list[dict[str, Any]]:
    return list((await client.get(f"/api/edits?message_id={message.id}")).json())


async def model(client: httpx.AsyncClient, ref: str) -> dict[str, Any]:
    return dict((await client.get(f"/api/files/model?ref={ref}")).json())


async def test_a_workbook_is_opened_changed_applied_and_taken_back(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    attachment = await attach(client, "Garden budget.xlsx", BUDGET)
    ref = f"attachment:{attachment}"
    message = await ask(
        app,
        client,
        "Add January and put June's rent at 1500.\n"
        + do("open_file", file="garden budget")
        + do(
            "edit_cells",
            file="Garden budget.xlsx",
            sheet="Budget",
            changes=[
                {"cell": "B7", "values": [["1500"]]},
                {
                    "action": "insert_rows",
                    "cell": "A14",
                    "values": [["1/1/2027", 1400, 300, 50, "=SUM(B14:D14)"]],
                },
            ],
        )
        + "#say I drafted two changes.",
        attachment_ids=[attachment],
    )
    assert message.status == "complete", message.error
    assert [(s.tool, s.status, s.result) for s in message.agent.steps] == [
        ("open_file", "done", ""),
        ("edit_cells", "done", "2 changes to review"),
    ]
    told = results(chat_app[2])
    assert 'sheet "Budget": the first empty row is' in told[0]
    assert "7 | Jun 2026 | $1,250.00" in told[0]
    assert "- change (Budget): B7 $1,250.00 → $1,500.00" in told[1]
    assert "(Total, Rent) 15060 → 16710" in told[1]

    (draft,) = await drafts(client, message)
    assert (draft["status"], draft["filename"]) == ("pending", "Garden budget.xlsx")
    first, second = draft["changes"]
    assert first["cells"] == [
        {
            "cell": "B7",
            "label": "Jun 2026, Rent",
            "head": "Rent",
            "before": "$1,250.00",
            "after": "$1,500.00",
            "formula": "",
        }
    ]
    assert (second["kind"], second["place"]) == ("add", "Budget, row 14")
    assert second["cells"][4]["after"] == "$1,750.00"
    assert draft["effects"][0]["label"].startswith("Total")
    # Nothing has happened to the file, and it waits on Home.
    assert not (await client.get(f"/api/files/info?ref={ref}")).json()["edited"]
    inbox = (await client.get("/api/inbox")).json()
    assert [(i["kind"], i["text"], i["values"]) for i in inbox["items"]] == [
        ("edit", "Garden budget.xlsx", 2)
    ]

    store = app.state.store
    await store.execute("UPDATE file_drafts SET created_at='2026-01-01T00:00:00+00:00'")
    assert not (await client.get("/api/inbox")).json()["items"]  # Long seen in its chat.
    await store.execute("UPDATE file_drafts SET created_at=updated_at")

    # How it would look with only the second one: nothing of it is kept.
    preview = await client.post(f"/api/edits/{draft['id']}/preview", json={"keep": [2]})
    assert preview.status_code == 200, preview.text
    looks = preview.json()
    shown = {(r, c): shown for r, c, shown, *_ in looks["model"]["sheets"][0]["cells"]}
    assert shown[13, 0] == "Jan 2027" and shown[6, 1] == "$1,250.00"
    kinds = {(m["r"], m["c"]): (m["kind"], m["before"]) for m in looks["cells"]}
    assert kinds[13, 1] == ("add", "") and kinds[14, 1] == ("result", "15060")
    assert (6, 1) not in kinds and looks["places"] == {"1": "0:6:1", "2": "0:13:0"}
    assert looks["effects"][0]["after"] == "16460"
    whole = (await client.post(f"/api/edits/{draft['id']}/preview", json={"keep": [1, 2]})).json()
    assert {"sheet": 0, "r": 6, "c": 1, "kind": "change", "before": "$1,250.00"} in whole["cells"]
    assert not (await client.get(f"/api/files/info?ref={ref}")).json()["edited"]

    applied = await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [2]})
    assert applied.status_code == 200, applied.text
    assert [c["applied"] for c in applied.json()["changes"]] == [False, True]
    assert applied.json()["undoable"] and not (await client.get("/api/inbox")).json()["items"]
    sheet = (await model(client, ref))["sheets"][0]
    shown = {(r, c): shown for r, c, shown, *_ in sheet["cells"]}
    assert shown[13, 0] == "Jan 2027" and shown[6, 1] == "$1,250.00" and shown[14, 1] == "16460"
    assert (
        await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})
    ).status_code == 409

    # The chat goes on from the file as it is now, and knows what became of the changes.
    await ask(app, client, "And now?\n#say Fine.", chat=message.chat_id, parent_id=message.id)
    context = model_calls(chat_app[2])[-1]["messages"]
    assert any("Jan 2027" in m["content"] for m in context if m["role"] == "user")
    assert any("the user applied 1 of the 2" in m["content"] for m in context)

    undone = await client.post(f"/api/edits/{draft['id']}/undo")
    assert undone.json()["status"] == "pending"
    assert not (await client.get(f"/api/files/info?ref={ref}")).json()["edited"]
    await ask(app, client, "And now?\n#say Fine.", chat=message.chat_id, parent_id=message.id)
    context = model_calls(chat_app[2])[-1]["messages"]
    assert not any("Jan 2027" in m["content"] for m in context if m["role"] == "user")

    # Changed by hand in the meantime, it can't be taken back in one go.
    await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1, 2]})
    info = (await client.get(f"/api/files/info?ref={ref}")).json()
    body = {"ref": ref, "version": info["version"], "edits": [{"cell": "A20", "input": "x"}]}
    assert (await client.post("/api/files/edit", json=body)).status_code == 200
    late = await client.post(f"/api/edits/{draft['id']}/undo")
    assert late.status_code == 409 and "changed again" in late.json()["error"]["message"]


async def test_numbers_of_a_file_it_has_not_seen_are_not_taken(chat_app: App) -> None:  # noqa: F811
    app, client, fake = chat_app
    attachment = await attach(client, "Agreement.docx", styled())
    message = await ask(
        app,
        client,
        "Fix it.\n"
        + do("edit_file", changes=[{"line": 2, "find": "$400", "text": "$450"}])
        + do("edit_file", changes=[{"line": 2, "find": "$400", "text": "$450"}])
        + do("edit_file", changes=[{"find": "First bullet", "text": "Zeroth bullet"}])
        + do("edit_cells", changes=[{"cell": "A1", "values": "x"}])
        + "#say Done.",
        attachment_ids=[attachment],
    )
    steps = [(s.status, s.result) for s in message.agent.steps]
    assert steps[:3] == [
        ("failed", "Opened it first"),
        ("done", "1 change to review"),
        ("done", "1 change to review"),
    ]
    assert steps[3][0] == "failed"  # Not offered: there's no spreadsheet here.
    assert "L2 Pay $400 by Friday" in results(fake)[0]
    # Both are on one card.
    (draft,) = await drafts(client, message)
    assert [c["id"] for c in draft["changes"]] == [1, 2]
    assert message.agent.tools == ["open_file", "edit_file", "calculate", "current_time"]


async def test_a_file_of_aethers_own_changes_in_place(chat_app: App) -> None:  # noqa: F811
    app, client, fake = chat_app
    doc = (
        await client.post("/api/docs/upload", files={"file": ("Rental agreement.md", RENT)})
    ).json()
    item = (await client.post("/api/attachments/from", json={"ref": doc["ref"]})).json()
    assert item["filename"] == "Rental agreement.md"
    message = await ask(
        app,
        client,
        "Rent goes up.\n"
        + do("edit_file", changes=[{"find": "$400", "text": "$450"}])
        + "#say Drafted.",
        attachment_ids=[item["id"]],
    )
    (draft,) = await drafts(client, message)
    assert draft["ref"] == doc["ref"] and draft["changes"][0]["place"] == "Rental agreement"
    # Changed by hand meanwhile: the change still finds its line.
    now = await model(client, doc["ref"])
    body = {"ref": doc["ref"], "version": now["version"], "text": "Signed.\n\n" + RENT}
    assert (await client.post("/api/files/edit", json=body)).status_code == 200
    await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})
    after = (await model(client, doc["ref"]))["text"]
    assert after == "Signed.\n\n" + RENT.replace("$400", "$450")
    # The chat it was picked in reads it as it is now.
    await ask(app, client, "How much?\n#say $450.", chat=message.chat_id, parent_id=message.id)
    context = "\n".join(m["content"] for m in model_calls(fake)[-1]["messages"])
    assert "Signed." in context and "$450, due" in context and "$400, due" not in context
    undone = await client.post(f"/api/edits/{draft['id']}/undo")
    assert undone.status_code == 200
    assert (await model(client, doc["ref"]))["text"] == "Signed.\n\n" + RENT

    # When its line is gone, the change no longer fits, and says so.
    now = await model(client, doc["ref"])
    body = {"ref": doc["ref"], "version": now["version"], "text": "Nothing left"}
    assert (await client.post("/api/files/edit", json=body)).status_code == 200
    gone = await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})
    assert gone.status_code == 409 and "no longer fit" in gone.json()["error"]["message"]
    dismissed = await client.post(f"/api/edits/{draft['id']}/dismiss")
    assert dismissed.json()["status"] == "dismissed"
    back = await client.post(f"/api/edits/{draft['id']}/restore")
    assert back.json()["status"] == "pending"
    await client.post(f"/api/edits/{draft['id']}/dismiss")
    # Without the file in Files, the copy in the chat is what's left to change.
    await client.delete(f"/api/docs/{doc['id']}")
    again = await ask(
        app,
        client,
        "Again.\n" + do("edit_file", changes=[{"find": "Nothing", "text": "x"}]) + "#say Done.",
        chat=message.chat_id,
        parent_id=message.id,
    )
    assert again.agent.steps[0].status == "failed"


async def test_a_file_made_from_an_answer_can_be_changed_too(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    written = await ask(app, client, "Write it.\n#say The rent is $400 a month.")
    ref = f"answer:{written.id}:docx"
    item = (await client.post("/api/attachments/from", json={"ref": ref})).json()
    assert item["origin"] == ref and item["filename"].endswith(".docx")
    message = await ask(
        app,
        client,
        "Rent goes up.\n"
        + do("edit_file", changes=[{"find": "$400", "text": "$450"}])
        + "#say Drafted.",
        attachment_ids=[item["id"]],
    )
    (draft,) = await drafts(client, message)
    assert draft["ref"] == ref
    applied = await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})
    assert applied.status_code == 200, applied.text
    assert (await client.get(f"/api/files/info?ref={ref}")).json()["edited"]
    (line,) = [line for line in listing(await model(client, ref)).lines if "a month" in line.text]
    assert line.text == "The rent is $450 a month."
    # Where it came from is only a file's own reference.
    for wrong in ("answer:../x:docx", "https://larch.example/a", "docs"):
        refused = await client.post("/api/attachments/from", json={"ref": wrong})
        assert refused.status_code == 422


async def test_a_projects_file_changes_for_all_its_chats(chat_app: App) -> None:  # noqa: F811
    app, client, fake = chat_app
    await select(app, client)
    project = (await client.post("/api/folders", json={"name": "Flat"})).json()["id"]
    added = await client.post(
        f"/api/folders/{project}/files", files={"file": ("Agreement.md", RENT)}
    )
    document = added.json()["documents"][0]["id"]
    await terminal(app.state.library, document)
    chat = (
        await client.post(
            "/api/chats",
            json={
                "connection_id": app.state.test_connection,
                "model_id": "fake-tools",
                "folder_id": project,
                "web_enabled": False,
            },
        )
    ).json()["id"]
    message = await ask(
        app,
        client,
        "Rent goes up.\n"
        + do("edit_file", file="agreement", changes=[{"find": "$400", "text": "$450"}])
        + "#say Drafted.",
        chat=chat,
    )
    (draft,) = await drafts(client, message)
    assert draft["ref"] == f"library:{document}"
    assert (await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})).is_success
    await terminal(app.state.library, document)
    text_now = (await client.get(f"/api/library/documents/{document}/text")).json()["text"]
    assert "$450" in text_now and "$400" not in text_now
    rows = await app.state.store.rows(
        "SELECT text FROM library_chunks WHERE document_id=?", (document,)
    )
    assert rows and not any("$400" in str(row["text"]) for row in rows)
    # The original is still there to go back to, and what's known goes back with it.
    await client.delete(f"/api/files/edits?ref=library:{document}")
    text_now = (await client.get(f"/api/library/documents/{document}/text")).json()["text"]
    assert "$400" in text_now
    await terminal(app.state.library, document)
    assert fake


class Able:
    """Changes to these kinds of files can be drafted."""

    def __init__(self, *kinds: str) -> None:
        self.kinds = kinds

    def can(self, kind: str) -> bool:
        return kind in self.kinds


def drafting(*more: str) -> Agent:
    agent = Agent.__new__(Agent)
    agent.edits = Able(*WORDS, *more)  # type: ignore[assignment]
    return agent


def test_only_the_tools_a_file_needs_are_offered() -> None:
    agent = drafting()
    model = ModelInfo(connection_id="c", model_id="m", display_name="m", tools=True)
    chat = Chat.model_construct(web_enabled=False, library_enabled=False)
    offered = {}
    for kinds in (["word"], ["sheet"], ["text", "sheet"]):
        context = Context([], 0, 0, 0, 0.3)
        context.files = [Editable(f"doc:{kind}", f"a.{kind}", kind) for kind in kinds]
        offered[*kinds] = agent.offer(model, chat, context, {"agent.enabled": True}, False)
    rest = ["calculate", "current_time"]
    assert offered == {
        ("word",): ["open_file", "edit_file", *rest],
        ("sheet",): ["query_table", "open_file", "edit_cells", "edit_sheet", *rest],
        ("text", "sheet"): [
            "query_table",
            "open_file",
            "edit_file",
            "edit_cells",
            "edit_sheet",
            *rest,
        ],  # fmt: skip
    }


def test_pictures_and_pdfs_take_a_program_and_eyes() -> None:
    blind = ModelInfo(connection_id="c", model_id="m", display_name="m", tools=True)
    sees = blind.model_copy(update={"vision": True})
    chat = Chat.model_construct(web_enabled=False, library_enabled=False)

    def offered(agent: Agent, model: ModelInfo, *kinds: str) -> list[str]:
        context = Context([], 0, 0, 0, 0.3)
        context.files = [Editable(f"doc:{kind}", f"a.{kind}", kind) for kind in kinds]
        names = agent.offer(model, chat, context, {"agent.enabled": True}, False)
        return [name for name in names if name not in ("calculate", "current_time")]

    with_both, without = drafting("image", "pdf"), drafting()
    look, picture, pdf = "look_at_file", "edit_picture", "edit_pdf"
    assert offered(with_both, sees, "image") == [look, picture, pdf]
    assert offered(with_both, blind, "image") == []
    assert offered(with_both, blind, "pdf") == [look, pdf]
    assert offered(with_both, sees, "pdf", "word") == ["open_file", "edit_file", look, pdf]
    assert offered(drafting("image"), sees, "image", "pdf") == [look, picture]
    assert offered(without, sees, "image", "pdf") == []  # As before there were any.
    sheets = ["query_table", "open_file", "edit_cells", "edit_sheet"]
    assert offered(without, sees, "image", "sheet") == sheets


async def test_files_that_cannot_be_changed_offer_no_tools(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    pdf = (Path(__file__).parent / "fixtures/documents/two-pages.pdf").read_bytes()
    message = await ask(
        app,
        client,
        "What is this?\n#say A PDF.",
        attachment_ids=[await attach(client, "a.pdf", pdf)],
    )
    assert not message.agent


# Notes, and documents written in a chat ------------------------------------------------------

SYNC = """# Garden sync 3: Who Buys the Seeds

| Item | Detail |
|---|---|
| **Meeting date** | Tuesday, December 8, 2026, starting at 9:30 AM, 42 minutes long |
| **Our team** | Priya, Drew (likely on Mara's team) |

> [!NOTE] Note on the transcript
> No speaker labels.

## 1. Summary

1. **Seeds go out Friday.** Avery sends the order.
2. **Beds need compost.** The north ones first.

## 2. Discussion, in order

### 2.1 Seeds

- Casey asked who orders them. **Avery** does.

## 3. Action items

| Action | Owner | When |
|---|---|---|
| Send the seed order | Avery | Friday |
| Call Larch & Sons | Not assigned | Not stated |

## 4. Open questions

- Who waters in July?
"""


async def notes(app: FastAPI, client: httpx.AsyncClient) -> Any:
    written = await ask(app, client, "#planner:Take notes on this.\n" + SYNC)
    assert written.content == SYNC and written.document and written.document.notes
    return written


async def test_notes_change_where_they_stand(chat_app: App) -> None:  # noqa: F811
    app, client, fake = chat_app
    written = await notes(app, client)
    name = written.document.name
    message = await ask(
        app,
        client,
        "Drew is on Mara's team, Priya calls Larch, and leave out the open question.\n"
        + do(
            "edit_file",
            changes=[
                {"find": "Drew (likely on Mara's team)", "text": "Drew (Mara's team)"},
                {"find": "Not assigned", "text": "Priya"},
                {"find": "**Avery** does.", "text": "Avery does, **with Drew**."},
            ],
        )
        + do("open_file")
        + do(
            "edit_file",
            changes=[
                {"line": 18, "action": "delete"},
                {"line": 19, "action": "delete"},  # An empty line: nothing to ask about.
                {"line": 27, "action": "insert_after", "text": "| Order compost | Drew | May |"},
                {"line": 20, "action": "insert_after", "text": "## Budget\n\n- **$40** is left."},
            ],
        )
        + "#say Drafted.",
        chat=written.chat_id,
        parent_id=written.id,
    )
    # Its own words are the file it opens, by the name of the Word document made from it.
    system = model_calls(fake)[-1]["messages"][0]["content"]
    assert prompt.DOCUMENT.format(name=f"{name}.docx") in system
    first, opened, second = results(fake)
    assert f'Drafted 3 changes to "{name}.docx"' in first
    assert "L10 ## 1. Summary" not in opened and "L11 ## 1. Summary" in opened
    assert [step.label for step in message.agent.steps if step.kind == "edit"] == [
        "Drafted changes",
        "Opened a file",
        "Drafted changes",
    ]
    (draft,) = await drafts(client, message)
    assert (draft["ref"], draft["filename"], draft["kind"]) == (
        f"answer:{written.id}:docx",
        f"{name}.docx",
        "word",
    )
    said = [
        (
            change["kind"],
            change["place"],
            "|".join(piece["text"] for piece in change["pieces"]),
            [(cell["label"], cell["before"], cell["after"]) for cell in change["cells"]],
        )
        for change in draft["changes"]
    ]
    # The words of the document, without the signs it's written with.
    assert said == [
        ("change", "Our team", "Priya, Drew (|likely on |Mara's team)", []),
        ("change", "Action items · Call Larch & Sons", "", [("Owner", "Not assigned", "Priya")]),
        ("change", "Seeds", "Casey asked who orders them. Avery does|, with Drew|.", []),
        ("remove", "Seeds", "2.1 Seeds", []),
        ("add", "Action items", "",
         [("Action", "", "Order compost"), ("Owner", "", "Drew"), ("When", "", "May")]),
        ("add", "Seeds", "Budget\n$40 is left.", []),
    ]  # fmt: skip
    assert "Drafted 3 changes" in second

    # What Jake looks at is the Word file as it would be.
    keep = [change["id"] for change in draft["changes"]]
    seen = (await client.post(f"/api/edits/{draft['id']}/preview", json={"keep": keep})).json()
    assert seen["model"]["kind"] == "word" and seen["model"]["file"]["name"] == f"{name}.docx"
    lines = {line.id: line.text for line in listing(seen["model"]).lines}
    marks = {lines[mark["id"]]: mark for mark in seen["marks"]}
    assert set(marks) == {
        "Priya, Drew (Mara's team)", "Priya", "Casey asked who orders them. Avery does, with Drew.",
        "Budget", "$40 is left.", "Order compost", "Drew", "May",
    }  # fmt: skip
    assert marks["Budget"]["new"] and not marks["Priya"]["new"]
    assert [gone["text"] for gone in seen["gone"]] == ["2.1 Seeds"]
    assert set(map(int, seen["places"])) == set(keep)

    # Applied, the notes in the chat say it, and so does the Word file made from them.
    applied = await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": keep})
    assert applied.status_code == 200 and applied.json()["undoable"], applied.text
    chat = (await client.get(f"/api/chats/{written.chat_id}")).json()
    text_now = next(m["content"] for m in chat["messages"] if m["id"] == written.id)
    assert "| **Our team** | Priya, Drew (Mara's team) |" in text_now
    assert "| Call Larch & Sons | Priya | Not stated |\n| Order compost | Drew | May |" in text_now
    assert "- Casey asked who orders them. Avery does, **with Drew**.\n\n## Budget" in text_now
    assert "### 2.1 Seeds" not in text_now and "\n\n\n" not in text_now
    word = await model(client, f"answer:{written.id}:docx")
    assert "Order compost" in [line.text for line in listing(word).lines]
    # The chat search finds what's new in them.
    row = await app.state.store.one(
        "SELECT content FROM chat_search WHERE message_id=?", (written.id,)
    )
    assert row and "Order compost" in row["content"]
    # The next answer reads them as they are now, and is told that they were applied.
    await ask(app, client, "Thanks.\n#say Fine.", chat=written.chat_id, parent_id=message.id)
    sent = model_calls(fake)[-1]["messages"]
    assert (
        "Order compost | Drew" in sent[2]["content"]
        and "applied all of the 6" in sent[4]["content"]
    )

    back = await client.post(f"/api/edits/{draft['id']}/undo", json={})
    assert back.status_code == 200, back.text
    chat = (await client.get(f"/api/chats/{written.chat_id}")).json()
    assert next(m["content"] for m in chat["messages"] if m["id"] == written.id) == SYNC


def test_a_name_is_changed_wherever_it_stands() -> None:
    for model in (
        {"kind": "text", "text": SYNC + "\nAverys and avery, Avery.\n"},
        Word(docx.build(SYNC + "\nAverys and avery, Avery.\n")).model(),
    ):
        page = listing(model)
        known: list[Any] = []
        asked = LineChange(find="Avery", text="Avary", everywhere=True)
        assert text.draft(page, [asked], known) == []
        lines = {line.id: line for line in page.lines}
        after = [
            "".join(
                run["text"]
                for run in text.composed(lines[id], [c for c in known if c["line"] == id])
            )
            for id in dict.fromkeys(change["line"] for change in known)
        ]
        assert len(known) == 4  # Not in "Averys", and "avery" is written another way.
        assert after[-1] == "Averys and avery, Avary." and "Avary sends the order." in after[0]
    known = []
    missing = LineChange(find="Blake", text="B.", everywhere=True)
    assert text.draft(page, [missing], known) == ['"Blake" isn\'t in the file as words of its own']


def test_a_line_to_go_or_add_after_can_be_quoted() -> None:
    page = listing({"kind": "text", "text": SYNC})

    def drafted(**asked: Any) -> tuple[list[str], list[tuple[str, str]]]:
        known: list[Any] = []
        problems = text.draft(page, [LineChange(**asked)], known)
        lines = {line.id: line.text for line in page.lines}
        return problems, [(change["do"], lines[change["line"]]) for change in known]

    waters = "- Who waters in July?"
    assert drafted(action="delete", find="Who waters in July?") == ([], [("remove", waters)])
    # What a table's rows are asked with does for Markdown too, whose rows are lines.
    assert drafted(action="delete_row", find="Who waters in July?")[1] == [("remove", waters)]
    call = "| Call Larch & Sons | Not assigned | Not stated |"
    assert drafted(action="delete_row", find="Call Larch & Sons")[1] == [("remove", call)]
    row = "| Order compost | Drew | May |"
    assert drafted(action="add_row_after", find="Call Larch & Sons", text=row)[1] == [("add", call)]
    # Its number is off by one, but it says which line it means.
    assert drafted(action="delete", line=30, find="Who waters in July?")[1] == [("remove", waters)]
    # A few words of a line go; the rest of it stays.
    assert drafted(action="delete", find="The north ones first.")[1][0][0] == "words"
    problems, known = drafted(action="delete", find="Avery")
    assert not known and "is in more than one line" in problems[0]


def test_a_quotation_over_several_lines_changes_each_of_them() -> None:
    summary = (
        "1. **The desk decides.** A booking only holds a tool.\n"
        "2. **Four checks.** Member, deposit, condition and a safety talk.\n"
        "3. **Clean isn't checked.** Only a green tag says so.\n"
        "4. **Next session.** The ledger, on May 3."
    )
    page = listing(
        {"kind": "text", "text": f"# Sync\n\n## 1. Summary\n\n{summary}\n\n## 2. More\n"}
    )
    shorter = (
        "1. **The desk decides.** A booking only holds a tool, until the four checks.\n"
        "2. **Clean isn't checked.** Only a green tag says so.\n"
        "3. **Next session.** The ledger, on May 3.\n"
        "4. Bring your card."
    )

    def drafted(find: str, new: str, **more: Any) -> tuple[list[str], list[tuple[Any, ...]]]:
        known: list[Any] = []
        problems = text.draft(page, [LineChange(find=find, text=new, **more)], known)
        lines = {line.id: line for line in page.lines}
        return problems, [
            (
                change["do"],
                lines[change["line"]].n,
                *(one["text"] for one in change.get("lines", [])),
            )
            for change in known
        ]

    # The first is reworded, the second goes, two only count on, and one is new.
    assert drafted(summary, shorter, line=5) == (
        [],
        [("words", 5), ("remove", 6), ("add", 8, "4. Bring your card.")],
    )
    # Quoted without its numbers and stars, and with a line that isn't the first.
    bare = (
        "Four checks. Member, deposit, condition and a safety talk.\n"
        "Clean isn't checked. Only a green tag says so."
    )
    assert drafted(bare, "", action="delete")[1] == [("remove", 6), ("remove", 7)]
    problems, known = drafted("1. **The desk decides.**\n9. Something else", "x")
    assert not known and "change one line at a time" in problems[0]
    problems, known = drafted(summary, summary)
    assert not known and "say that already" in problems[0]


def test_lists_count_on_after_a_change() -> None:
    assert markdown.counted(
        "1. a\n3. b\n\n   more\n4. c\n\nText\n\n5. x\n7. y\n  1. p\n  3. q\n"
    ) == ("1. a\n2. b\n\n   more\n3. c\n\nText\n\n5. x\n6. y\n  1. p\n  2. q\n")
    code = "```\n1. a\n5. b\n```\n"
    assert markdown.counted(code) == code


def test_a_row_is_a_row_however_its_bars_are_written() -> None:
    """In the numbered lines a row reads "L4 | Casey | Friday |", and a model leaves out the
    first bar: it takes it for part of the number."""
    table = (
        "## Actions\n\n| Action | Owner | When |\n|---|---|---|\n"
        "| Write the card | Casey | Friday |\n| Call Larch and Sons | Blake | Monday |\n\nEnd.\n"
    )
    page = listing({"kind": "text", "text": table})

    def drafted(**asked: Any) -> tuple[list[str], str]:
        known: list[Any] = []
        problems = text.draft(page, [LineChange(**asked)], known)
        out: list[str] = []
        for line in page.lines:
            mine = [change for change in known if change["line"] == line.id]
            words = [change for change in mine if change["do"] == "words"]
            out.append("".join(run["text"] for run in text.composed(line, words)))
            out += [one["text"] for c in mine if c["do"] == "add" for one in c["lines"]]
        return problems, "\n".join(out)

    added = "| Change the deposit on the site | Mara | January 4 |"
    for written in (
        added,
        added.removeprefix("| "),
        added.strip("| "),
        "L6 " + added,
        added + " |",
    ):
        for action in ("insert_after", "add_row_after"):
            problems, after = drafted(line=5, action=action, text=written)
            assert problems == []
            assert f"| Friday |\n{added}\n| Call" in after
    # A row without its last cell is still a whole row; after the heads it's the first one.
    after = drafted(line=3, action="insert_after", text="Order tags | Drew")[1]
    assert "|---|---|---|\n| Order tags | Drew |  |\n| Write" in after
    problems, after = drafted(line=5, action="insert_after", text="| a | b | c | d |")
    assert after == table and "3 columns, not 4" in problems[0]

    changed = "| Write the card | Casey | Thursday |"
    for asked in (
        {"text": changed},
        {"text": changed.removeprefix("| ")},
        {"text": changed.strip("| ")},
        {"find": "Casey | Friday |", "text": "Casey | Thursday |"},
        {"find": "Friday", "text": "Thursday |"},
        {"find": "Friday |", "text": "Thursday"},
        {"find": "Write the card | Casey | Friday", "text": changed.removeprefix("| ")},
    ):
        problems, after = drafted(line=5, **asked)
        assert problems == [], asked
        assert f"|---|---|---|\n{changed}\n| Call" in after, asked
    problems, _ = drafted(line=5, text="Casey | Thursday")
    assert "that row has 3 cells" in problems[0]


def test_a_paragraph_after_a_table_is_no_row() -> None:
    table = "| Check | Why |\n|---|---|\n| Member | This year's card |\n| Deposit | $20 |\n"
    page = listing({"kind": "text", "text": table})
    known: list[Any] = []
    said = LineChange(line=3, action="insert_after", text="Guests borrow on a member's card.")
    assert text.draft(page, [said], known) == []
    assert [one["text"] for one in known[0]["lines"]] == ["", said.text, ""]


async def test_sections_are_counted_again_when_one_goes(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    written = await notes(app, client)
    message = await ask(
        app,
        client,
        "Leave out the discussion.\n"
        + do("open_file")
        + do(
            "edit_file",
            changes=[{"line": line, "action": "delete"} for line in (16, 18, 20)],
        )
        + "#say Drafted.",
        chat=written.chat_id,
        parent_id=written.id,
    )
    (draft,) = await drafts(client, message)
    assert (
        await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1, 2, 3]})
    ).is_success
    chat = (await client.get(f"/api/chats/{written.chat_id}")).json()
    text_now = next(m["content"] for m in chat["messages"] if m["id"] == written.id)
    assert [line for line in text_now.split("\n") if line.startswith("## ")] == [
        "## 1. Summary",
        "## 2. Action items",
        "## 3. Open questions",
    ]


async def test_notes_whose_word_file_was_edited_by_hand_change_there(chat_app: App) -> None:  # noqa: F811
    app, client, _ = chat_app
    written = await notes(app, client)
    ref = f"answer:{written.id}:docx"
    word = await model(client, ref)
    title = next(line for line in listing(word).lines if line.text.startswith("Garden sync"))
    saved = await client.post(
        "/api/files/edit",
        json={
            "ref": ref,
            "version": word["version"],
            "ops": [{"op": "set", "id": title.id, "runs": [{"text": "By hand"}]}],
        },
    )
    assert saved.is_success, saved.text
    message = await ask(
        app,
        client,
        "Friday is Monday.\n"
        + do(
            "edit_file", changes=[{"find": "Seeds go out Friday.", "text": "Seeds go out Monday."}]
        )
        + "#say Drafted.",
        chat=written.chat_id,
        parent_id=written.id,
    )
    (draft,) = await drafts(client, message)
    assert draft["ref"] == ref and draft["kind"] == "word"
    assert (await client.post(f"/api/edits/{draft['id']}/apply", json={"keep": [1]})).is_success
    texts = [line.text for line in listing(await model(client, ref)).lines]
    assert "By hand" in texts and any("Seeds go out Monday." in line for line in texts)


def test_a_chat_with_a_recording_offers_its_notes_and_nothing_else() -> None:
    agent = drafting("image")
    model = ModelInfo(connection_id="c", model_id="m", display_name="m", tools=True)
    context = Context([], 0, 0, 0, 0.3, True)
    values = {"agent.enabled": True, "transcription.block_web": True}
    for web in (True, False):
        chat = Chat.model_construct(web_enabled=web, library_enabled=False)
        context.files = [Editable("answer:a:md", "Sync_Notes.docx", "text", True)]
        assert agent.offer(model, chat, context, values, web) == ["open_file", "edit_file"]
        context.files = []
        assert agent.offer(model, chat, context, values, web) == []
    # Allowed to search beside a recording, a chat with the web on keeps its own path.
    context.files = [Editable("answer:a:md", "Sync_Notes.docx", "text", True)]
    chat = Chat.model_construct(web_enabled=True, library_enabled=False)
    assert (
        agent.offer(model, chat, context, {**values, "transcription.block_web": False}, False) == []
    )
    only = prompt.build(["open_file", "edit_file"])
    assert "calculate" not in only and "web" not in only and "edit_file drafts changes" in only
    photos = prompt.build(["look_at_file", "edit_picture"])
    assert "edit_picture changes a picture" in photos and "edit_file" not in photos
    assert photos.startswith(only[:40]) and photos.endswith(only[-60:])


def test_a_list_of_lines_of_markdown_is_shown_as_the_document_says_it() -> None:
    page = listing({"kind": "text", "text": SYNC})

    def shown(**change: Any) -> tuple[str, list[str]] | None:
        known: list[Any] = []
        assert text.draft(page, [LineChange(**change)], known) == []
        found = markdown.seen(page, known[0])
        return (
            (found.kind + ": " + "|".join(p.text for p in found.pieces), list(found.looks))
            if (found)
            else None
        )

    assert shown(line=2, action="insert_after", text="Some *words* with `code`") == (
        "add: Some words with code", [""]
    )  # fmt: skip
    assert shown(line=13, find="Avery sends", text="**Avery** sends") is None  # Only its look.
    assert shown(line=8, action="insert_after", text="> **Unsure:** Drew's name") == (
        "add: Unsure: Drew's name", [""]
    )  # fmt: skip
    rows = "| Water the beds | Drew | Daily |\n| Mow | Casey | Weekly |"
    assert shown(line=27, action="insert_after", text=rows) == (
        "add: Water the beds · Drew · Daily\nMow · Casey · Weekly", ["", ""]
    )  # fmt: skip

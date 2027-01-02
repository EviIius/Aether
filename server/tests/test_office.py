"""Word and Excel files from answers: the Markdown reader, both writers, intent, the API."""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi import FastAPI

from app.office import docx, intent, xlsx
from app.office.markdown import (
    Code,
    Heading,
    ListBlock,
    Paragraph,
    Rule,
    Table,
    first_heading,
    parse,
    plain,
)
from tests.test_chat import chat_app, finish  # noqa: F401

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

NOTES = """# Weekly sync — notes

**Date:** 2026-12-06 · Invented for testing

## Decisions
- Ship the *form filler* ([spec](https://example.com/spec))
  - nested `code` item
- [x] done task
- [ ] open task
- a [trap](javascript:alert(1)) link

1. First
2. Second

| Item | Cost | Share |
|:-----|-----:|:----:|
| Rent | $1,200.00 | 40% |
| Food | $450.50 | 15% |
| Total | =SUM(B2:B3) | =C2+C3 |

> A quote with \\*literal stars\\*.

```python
print("hi")
```

---
3. Third list starts at three
4. And continues
"""


def parts(body: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        assert archive.namelist()[0] == "[Content_Types].xml"
        return {name: archive.read(name) for name in archive.namelist()}


def test_markdown_blocks_and_inline_marks() -> None:
    blocks = parse(NOTES)
    kinds = [type(b).__name__ for b in blocks]
    assert kinds == [
        "Heading",
        "Paragraph",
        "Heading",
        "ListBlock",
        "ListBlock",
        "Table",
        "Paragraph",
        "Code",
        "Rule",
        "ListBlock",
    ]
    assert first_heading(blocks) == "Weekly sync — notes"
    bullets = blocks[3]
    assert isinstance(bullets, ListBlock)
    assert [(i.level, i.ordered, i.checked, plain(i.runs)) for i in bullets.items] == [
        (0, False, None, "Ship the form filler (spec)"),
        (1, False, None, "nested code item"),
        (0, False, True, "done task"),
        (0, False, False, "open task"),
        (0, False, None, "a trap link"),
    ]
    first = bullets.items[0].runs
    assert [(r.text, r.italic, r.link) for r in first if r.italic or r.link] == [
        ("form filler", True, None),
        ("spec", False, "https://example.com/spec"),
    ]
    assert [r.link for r in bullets.items[4].runs] == [None]  # javascript: is dropped.
    table = blocks[5]
    assert isinstance(table, Table) and table.align == [None, "right", "center"]
    assert [plain(c) for c in table.rows[2]] == ["Total", "=SUM(B2:B3)", "=C2+C3"]
    quote = blocks[6]
    assert isinstance(quote, Paragraph) and quote.quote
    assert plain(quote.runs) == "A quote with *literal stars*."
    code = blocks[7]
    assert isinstance(code, Code) and (code.text, code.language) == ('print("hi")', "python")
    assert isinstance(blocks[8], Rule)
    numbered = blocks[9]
    assert isinstance(numbered, ListBlock) and numbered.items[0].number == 3


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Line one\ncontinues", [("P", "Line one continues")]),
        ("Hard  \nbreak", [("P", "Hard\nbreak")]),
        ("Total was\n2023. we did it", [("P", "Total was 2023. we did it")]),
        ("Steps:\n1. first", [("P", "Steps:"), ("L", "first")]),
        ("Title\n===", [("H1", "Title")]),
        ("Title\n---", [("H2", "Title")]),
        ("- a\n\n1. b", [("L", "a"), ("L", "b")]),
        ("**bold _and italic_** ~~gone~~ `x*y*`", [("P", "bold and italic gone x*y*")]),
        ("Cell<br>break", [("P", "Cell\nbreak")]),
    ],
)
def test_markdown_edges(text: str, expected: list[tuple[str, str]]) -> None:
    out = []
    for block in parse(text):
        if isinstance(block, Heading):
            out.append((f"H{block.level}", plain(block.runs)))
        elif isinstance(block, Paragraph):
            out.append(("P", plain(block.runs)))
        elif isinstance(block, ListBlock):
            out += [("L", plain(item.runs)) for item in block.items]
    assert out == expected


def test_word_document_parts_styles_lists_and_links() -> None:
    body = parts(docx.build(NOTES + "\nControl \x01 character and < & >.\n"))
    assert {
        "[Content_Types].xml",
        "_rels/.rels",
        "word/document.xml",
        "word/styles.xml",
        "word/numbering.xml",
        "word/settings.xml",
        "word/footer1.xml",
        "word/_rels/document.xml.rels",
        "docProps/core.xml",
        "docProps/app.xml",
    } <= set(body)
    for data in body.values():
        ET.fromstring(data)  # Every part is well-formed XML.
    document = ET.fromstring(body["word/document.xml"])
    styles = [p.get(f"{W}val") for p in document.iter(f"{W}pStyle")]
    # The template's levels: "##" sections are Heading 1 under the title.
    assert styles[0] == "Title" and "Heading1" in styles and "Quote" in styles
    assert styles.count("Code") == 1 and "Rule" in styles and "TableText" in styles
    numbers = [str(n.get(f"{W}val")) for n in document.iter(f"{W}numId")]
    assert numbers.count("1") == 5  # Bullets share list 1.
    assert sorted(set(numbers) - {"1"}) == ["2", "3"]  # Each numbered list restarts.
    numbering = body["word/numbering.xml"].decode()
    assert '<w:startOverride w:val="3"/>' in numbering  # "3." starts at three.
    rels = body["word/_rels/document.xml.rels"].decode()
    assert 'Target="https://example.com/spec" TargetMode="External"' in rels
    assert "javascript" not in rels
    text = "".join(t.text or "" for t in document.iter(f"{W}t"))
    assert "Control  character and < & >." in text and "\x01" not in text
    assert "☑" in text and "☐" in text
    assert b"<dc:title>Weekly sync" in body["docProps/core.xml"]


def test_a_long_title_is_cut_at_a_word_in_the_footer() -> None:
    title = "Garden co-op stand-up, the plot plan, seed orders and the waiting list (December 8)"
    assert (
        docx.shortened(title, 66)
        == "Garden co-op stand-up, the plot plan, seed orders and the waiting…"
    )
    assert (
        docx.shortened(title, 70)
        == "Garden co-op stand-up, the plot plan, seed orders and the waiting list…"
    )
    assert docx.shortened("Weekly sync") == "Weekly sync"
    assert docx.shortened("x" * 120, 90) == "x" * 90 + "…"
    long = title + " — " + title
    assert docx.shortened(long) == title + "…"
    footer = parts(docx.build("# " + long))["word/footer1.xml"].decode()
    assert title + "… • Page " in footer and "Garde…" not in footer


def test_tables_keep_whole_words_and_short_tables_stay_on_one_page() -> None:
    widths = docx.column_widths(
        [["Decision", "Recommend raising the plot fee from $40 to $55"], ["Who", "Committee"]]
    )
    assert sum(widths) == docx.TEXT_WIDTH
    assert widths[1] >= len("Committee") * docx.CHAR + docx.PADDING  # Never "Committe-e".
    assert widths[0] > widths[1]  # The rest goes to the column with the most words.
    crowded = docx.column_widths([["word " * 40]] * 3 + [["Supercalifragilistic"] * 2] * 6)
    assert sum(crowded) == docx.TEXT_WIDTH and min(crowded) > 0

    def kept(rows: int) -> list[bool]:
        lines = "".join(f"| r{n} | v{n} |\n" for n in range(rows))
        document = ET.fromstring(
            parts(docx.build(f"| Metric | Value |\n|---|---|\n{lines}"))["word/document.xml"]
        )
        table = next(document.iter(f"{W}tbl"))
        return [
            next(row.iter(f"{W}pPr")).find(f"{W}keepNext") is not None
            for row in table.iter(f"{W}tr")
        ]

    assert kept(4) == [True, True, True, True, False]  # Header and rows ride together.
    assert not any(kept(docx.KEEP_ROWS))  # A long one breaks between rows.


def test_excel_types_cells_like_a_person_would() -> None:
    sheets: set[str] = set()
    cases = {
        "$1,200.00": ("n", 1200.0, xlsx.DOLLARS),
        "(1,234.50)": ("n", -1234.5, xlsx.DECIMAL),
        "-5": ("n", -5.0, xlsx.TEXT),
        "12%": ("n", 0.12, xlsx.PERCENT),
        "12.5%": ("n", 0.125, xlsx.PERCENT_2),
        "€40.00": ("n", 40.0, xlsx.EUROS),
        "2026": ("n", 2026.0, xlsx.TEXT),
        "1,000": ("n", 1000.0, xlsx.INTEGER),
        "02134": ("s", "02134", xlsx.TEXT),  # ZIP codes keep their zero.
        "1234567890123456": ("s", "1234567890123456", xlsx.TEXT),  # Account-like stays text.
        "2026-12-06": ("n", 46362.0, xlsx.DAY),
        "2026-02-30": ("s", "2026-02-30", xlsx.TEXT),
        "555-1234": ("s", "555-1234", xlsx.TEXT),
        "=SUM(B2:B3)": ("f", "SUM(B2:B3)", xlsx.TEXT),
        "=B2*C2+1": ("f", "B2*C2+1", xlsx.TEXT),
        '=HYPERLINK("http://x","y")': ("s", '=HYPERLINK("http://x","y")', xlsx.TEXT),
        "=cmd|' /C calc'!A0": ("s", "=cmd|' /C calc'!A0", xlsx.TEXT),
        "=[Other.xlsx]Sheet1!A1": ("s", "=[Other.xlsx]Sheet1!A1", xlsx.TEXT),
        "=Elsewhere!A1": ("s", "=Elsewhere!A1", xlsx.TEXT),
        "=WEBSERVICE(A1)": ("s", "=WEBSERVICE(A1)", xlsx.TEXT),
    }
    for value, expected in cases.items():
        assert xlsx.typed(value, sheets) == expected, value
    assert xlsx.typed("=Budget!B2", {"Budget"}) == ("f", "Budget!B2", xlsx.TEXT)
    assert xlsx.typed("x" * 70, sheets)[2] == xlsx.WRAP


def test_excel_workbook_sheets_formats_and_fallback() -> None:
    body = parts(xlsx.build(NOTES))
    for data in body.values():
        ET.fromstring(data)
    workbook = ET.fromstring(body["xl/workbook.xml"])
    assert [s.get("name") for s in workbook.iter(f"{S}sheet")] == ["Decisions"]
    sheet = ET.fromstring(body["xl/worksheets/sheet1.xml"])
    cells = {c.get("r"): c for c in sheet.iter(f"{S}c")}
    assert cells["A1"].get("s") == str(xlsx.HEADER)
    assert cells["B2"].findtext(f"{S}v") == "1200" and cells["B2"].get("s") == str(xlsx.DOLLARS)
    assert cells["C2"].findtext(f"{S}v") == "0.4"
    total = cells["B4"]
    assert total.findtext(f"{S}f") == "SUM(B2:B3)" and total.get("s") == str(xlsx.DOLLARS)
    assert cells["C4"].get("s") == str(xlsx.PERCENT)  # A formula takes its column's format.
    assert sheet.find(f"{S}autoFilter") is not None
    assert sheet.find(f".//{S}pane").get("state") == "frozen"  # type: ignore[union-attr]

    # A column of formulas alone takes the look of what they add up; a share isn't a price.
    table = "| Month | Rent | Food | Total | Share |\n| --- | --- | --- | --- | --- |\n"
    table += "| July | $1,250.00 | $410.00 | =SUM(B2:C2) | =B2/D2 |\n"
    table += "| Total | =SUM(B2:B2) | =SUM(C2:C2) | =SUM(D2:D2) | =COUNT(B2:C2) |\n"
    sheet = ET.fromstring(parts(xlsx.build(table))["xl/worksheets/sheet1.xml"])
    looks = {c.get("r"): c.get("s") for c in sheet.iter(f"{S}c")}
    assert looks["D2"] == looks["D3"] == looks["B3"] == str(xlsx.DOLLARS)
    assert looks["E2"] == looks["E3"] == str(xlsx.TEXT)

    names = xlsx.sheet_names(
        [("Rent: 2026/27", Table([], [], [])), ("rent  2026 27", Table([], [], []))]
    )
    assert names == ["Rent  2026 27", "rent  2026 27 (2)"]  # Invalid characters, duplicates.
    assert xlsx.sheet_names([("History", Table([], [], []))]) == ["History (2)"]

    plain_text = parts(xlsx.build("# Grocery list\n\n- Apples\n- Bread\n"))
    sheet = ET.fromstring(plain_text["xl/worksheets/sheet1.xml"])
    texts = [t.text for t in sheet.iter(f"{S}t")]
    assert texts == ["Notes", "Grocery list", "Apples", "Bread"]


def test_intent_reads_only_requests_for_files() -> None:
    assert intent.wanted("Make notes from this meeting in a Word doc") == ["docx"]
    assert intent.wanted("put my expenses in a spreadsheet") == ["xlsx"]
    assert intent.wanted("export this to Word and make an Excel workbook") == ["docx", "xlsx"]
    for text in [
        "In a word, what is entropy?",
        "How do I add a table in Word?",
        "you excel at this",
    ]:
        assert intent.wanted(text) == [], text
    assert intent.prompt([]) == ""
    assert intent.prompt(["docx"]) == "\n\n" + intent.WORD_LINE


def test_a_spreadsheet_that_is_here_is_worked_on() -> None:
    """Its numbers aren't written out again: for that an answer has to hold all of them."""
    for content, names, there in [
        ("Make me an Excel chart of this", ["Costs.xlsx"], True),
        ("Turn this into an Excel file", ["orders.csv"], True),
        ("I need the CSV as a spreadsheet", ["orders.csv"], True),
        ("Make an Excel file of this", ["Costs.xlsx"], False),  # Something new, from it.
        ("Make me an Excel budget for a garden", ["orders.csv"], False),
        ("Make me an Excel chart of this", [], False),
    ]:
        assert intent.works_on(content, names) == there, content


def test_intent_guides_notes_and_flows() -> None:
    assert intent.guides("Take notes on this transcript") == ["notes"]
    assert intent.guides("Make notes from this meeting in a Word doc") == ["notes"]
    assert intent.guides("Write detailed notes from the recording “Sync”") == ["notes"]
    # Where there are notes already, asking about them isn't asking for new ones.
    assert intent.guides("Make the notes say that Drew waters the beds", True) == []
    assert intent.guides("Take notes on this transcript", True) == []
    for again in (
        "Write the notes again, shorter",
        "redo the notes",
        "Rewrite all of my meeting notes please",
        "Start over and make new notes",
    ):
        assert intent.guides(again, True) == intent.guides(again) == ["notes"], again
    assert intent.guides("Rewrite the second point in the notes", True) == []
    assert intent.guides("draw a flowchart of the onboarding process") == ["flow"]
    assert intent.guides("show it as a timeline") == ["flow"]
    for text in [
        "What are the release notes for iOS?",
        "How do I take notes in class?",
        "what's the timeline for the launch?",
        "How do I make a flowchart in Word?",
        "Hello",
    ]:
        assert intent.guides(text) == [], text
    assert intent.guide_prompt([]) == ""
    assert intent.guide_prompt(["notes"]) == "\n\n" + intent.notes_line(0)
    assert intent.guide_prompt(["notes"], 3654) == "\n\n" + intent.notes_line(3654)
    assert intent.FLOW_GUIDE in intent.NOTES_LINE  # Notes can draw flows too.


async def ask(client: httpx.AsyncClient, content: str) -> dict[str, Any]:
    conn = (await client.get("/api/connections")).json()[0]["id"]
    chat = (
        await client.post(
            "/api/chats",
            json={"connection_id": conn, "model_id": "fake-chat", "web_enabled": False},
        )
    ).json()
    response = await client.post(f"/api/chats/{chat['id']}/messages", json={"content": content})
    assert response.status_code == 202, response.text
    return {"chat": chat, **response.json()}


def guide(runtime: FastAPI) -> str:
    """The system prompt of the newest request that has the notes guide."""
    for body in reversed(runtime.state.captures):
        system = str(body.get("messages", [{}])[0].get("content", ""))
        if "The user wants notes" in system:
            return system
    return ""


async def test_asking_for_word_adds_the_line_and_a_file(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    started = await ask(client, "#planner:# Invented notes\n\nMake this a Word document.")
    run = await finish(app, started)
    assert run.message.files == ["docx"]
    system = runtime.state.captures[-1]["messages"][0]["content"]
    assert system.endswith(intent.WORD_LINE)

    detail = (await client.get(f"/api/chats/{started['chat']['id']}")).json()
    assert detail["messages"][-1]["files"] == ["docx"]
    download = await client.get(f"/api/messages/{run.message.id}/download?format=docx")
    assert download.status_code == 200
    assert download.headers["content-type"] == docx.MIME
    assert download.headers["cache-control"] == "no-store"
    # Called after its title and the day it was written, as its card says.
    assert run.message.document and not run.message.document.notes
    assert re.fullmatch(r"Invented_Notes_\d{4}-\d\d-\d\d", run.message.document.name)
    assert f'"{run.message.document.name}.docx"' in download.headers["content-disposition"]
    assert detail["messages"][-1]["document"] == run.message.document.model_dump()
    assert download.content.startswith(b"PK")
    document = ET.fromstring(parts(download.content)["word/document.xml"])
    assert [p.get(f"{W}val") for p in document.iter(f"{W}pStyle")][0] == "Title"

    sheet = await client.get(f"/api/messages/{run.message.id}/download?format=xlsx")
    assert sheet.status_code == 200 and sheet.headers["content-type"] == xlsx.MIME
    assert (
        await client.get(f"/api/messages/{run.message.id}/download?format=pdf")
    ).status_code == 422
    user = run.message.parent_id
    assert (await client.get(f"/api/messages/{user}/download")).status_code == 422

    exported = await client.get(f"/api/chats/{started['chat']['id']}/export?format=docx")
    assert exported.status_code == 200 and exported.content.startswith(b"PK")
    named = re.search(r'filename="(.+?)\.docx"', exported.headers["content-disposition"])
    assert named and re.fullmatch(r"[\w-]+_\d{4}-\d\d-\d\d", named[1]), named
    chat_doc = ET.fromstring(parts(exported.content)["word/document.xml"])
    texts = [t.text for t in chat_doc.iter(f"{W}t")]
    assert "You" in texts and "Aether" in texts


async def test_asking_for_notes_or_a_flow_adds_its_guide(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    text = "Take notes on this: we agreed to meet Friday."
    run = await finish(app, await ask(client, text))
    assert guide(runtime).endswith(intent.notes_line(len(text.split())))
    assert run.message.files == ["docx"]  # Notes are a document of their own.
    assert run.message.document and run.message.document.notes
    await finish(app, await ask(client, "Draw a flow of how an invented refund works"))
    assert runtime.state.captures[-1]["messages"][0]["content"].endswith(intent.FLOW_LINE)


async def test_other_messages_keep_their_prompt(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    app, client, runtime = chat_app
    run = await finish(app, await ask(client, "How do I add a table in Word?"))
    assert run.message.files == []
    system = runtime.state.captures[-1]["messages"][0]["content"]
    assert intent.WORD_LINE not in system and intent.EXCEL_LINE not in system
    assert "The user wants notes" not in system and intent.FLOW_GUIDE not in system


def test_sources_follow_the_answer() -> None:
    from app.office.export import filename, with_sources
    from app.schemas import Source

    source = Source(
        n=1,
        url="https://example.com/a",
        title="An invented page",
        site_name="Example",
        domain="example.com",
        fetched_at="2026-12-06T00:00:00Z",
        passages=[],
    )
    word = with_sources("Answer [1].", [source], "docx")
    assert word.endswith("## Sources\n\n1. [An invented page](https://example.com/a) · Example\n")
    sheet = with_sources("| a |\n|---|\n| 1 |", [source], "xlsx")
    assert "| 1 | An invented page | Example | https://example.com/a |" in sheet
    assert filename('Q4: plan / "draft"?', "docx") == "Q4 plan draft.docx"
    assert re.fullmatch(r"Aether answer\.xlsx", filename("   ", "xlsx"))

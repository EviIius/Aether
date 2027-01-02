"""The files on /design's previews of the reader, made by the server's own readers and its own
drafts of changes from invented files, so that they're drawn from what the app really gets:
web/src/design/fixtures/reader.json and edits.json, and deck.json with a presentation that's made
from an answer. The deck in talk.json isn't shown: the page works out how a paragraph on a slide looks once more while it's typed into, and its tests hold
that against what the server says (slide-looks.test.ts).

    cd server && uv run python ../scripts/make_reader_preview.py [--check]
"""

# ruff: noqa: E501 - the invented files read best a paragraph to a line.
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from app.edits.cells import CellChange  # noqa: E402
from app.edits.desk import SheetStep  # noqa: E402
from app.edits.service import Page, drafted, page_of, previewed  # noqa: E402
from app.edits.text import LineChange  # noqa: E402
from app.files.service import Opened, mime_of, model_of  # noqa: E402
from app.files.sheet import Workbook  # noqa: E402
from app.office import docx, pptx, xlsx  # noqa: E402
from app.schemas import FileDraft, FileResult  # noqa: E402

FIXTURES = ROOT / "server/tests/fixtures"
OUT = ROOT / "web/src/design/fixtures"
FILES = {
    "design:word": ("Garden plot plan.docx", "documents/garden.docx"),
    "design:sheet": ("Garden plan.xlsx", "files/plan.xlsx"),
    "design:slides": ("Garden co-op.pptx", "documents/garden.pptx"),
}
AT = datetime(2026, 12, 22, 19, tzinfo=UTC)
AGREEMENT = """# Room rental agreement

This agreement is between Mara (the landlord) and Drew (the tenant) for the back room at the house on Larch Street. It starts on February 1, 2027.

## Rent

The rent is $400 a month, due on the first. Pay by bank transfer or check.

Rent includes heat and water. Electricty is shared: each housemate pays a quarter of the bill.

## House rules

- Quiet hours are from 10 PM to 7 AM.
- Guests can stay up to three nights in a row.
- No smoking anywhere in the hosue or the garden.
- Cats are welcome. Dogs only after talking to Mara.

## What's in the room

| Item | Condition |
| --- | --- |
| Bed and mattress | New |
| Desk | A scratch on the left side |
| Wardrobe | Good |

## Moving out

Either side can end this agreement with 30 days' notice in writing. The deposit of $400 is returned within two weeks, less any damage.
"""
MONTHS = [
    ("July", 1250, 410, 44),
    ("August", 1250, 388, 47),
    ("September", 1280, 402, 45),
    ("October", 1280, 395, 41),
    ("November", 1280, 421, 40),
]
HOUSEHOLD = (
    "| Month | Rent | Food | Water | Total |\n| --- | --- | --- | --- | --- |\n"
    + "\n".join(
        f"| {name} | ${rent}.00 | ${food}.00 | ${water}.00 | =SUM(B{n}:D{n}) |"
        for n, (name, rent, food, water) in enumerate(MONTHS, 2)
    )
    + "\n| Total | =SUM(B2:B6) | =SUM(C2:C6) | =SUM(D2:D6) | =SUM(E2:E6) |\n"
)
ORDERS = (
    "id,placed,customer,total\n007,2027-01-13,Avery,12.50\n008,2027-01-14,Blake,48.20\n"
    "009,2027-02-02,Casey,99.00\n010,2027-02-05,Drew,31.75\n"
)
LIST = (
    "# Shopping\n\n- Eggs\n- Bread\n- Coffee\n- Dish soap\n\nFor Saturday: 2 kg potatoes, cream\n"
)


def opened(ref: str, name: str, data: bytes) -> Opened:
    return Opened(ref, name, mime_of(name), data, False, None)


def reader() -> dict[str, Any]:
    found = {}
    for ref, (name, path) in FILES.items():
        file = opened(ref, name, (FIXTURES / path).read_bytes())
        info = {**file.info(), "version": "design"}
        model = {**model_of(file), "version": "design", "file": info}
        found[ref] = {"info": info, "model": model}
    return found


def talk() -> dict[str, Any]:
    data = (FIXTURES / "documents/talk.pptx").read_bytes()
    return model_of(opened("talk", "talk.pptx", data))


def drafts() -> dict[str, Any]:
    """A draft of changes to each kind of file, and the file with them."""
    house = Workbook(xlsx.build(HOUSEHOLD, "Household", AT)).apply(
        [{"sheet": 0, "cell": "G1", "input": ""}]
    )
    garden = (FIXTURES / "documents/garden.pptx").read_bytes()
    return {
        "word": made("word", "Room rental.docx", docx.build(AGREEMENT, "Room rental agreement", AT), lines(
            {"line": 4, "find": "$400 a month, due on the first", "text": "$425 a month, due on the 5th"},
            {"line": 5, "find": "Electricty", "text": "Electricity"},
            {"line": 7, "action": "insert_after", "text": "- Shoes off at the door."},
            {"line": 9, "find": "hosue", "text": "house"},
            {"line": 10, "action": "insert_after", "text": "# Parking\nOne spot in the driveway comes with the room for $40 a month. No trailers."},
            {"line": 18, "action": "add_row_after", "text": "Lamp | New"},
        )),
        "sheet": made("sheet", "Household 2026.xlsx", house, [
            CellChange(cell="C5", values=[["382.50"]]),
            CellChange(action="insert_rows", cell="A7", values=[["December", "1280", "402", "41", "=SUM(B7:D7)"]]),
        ]),
        "slides": made("slides", "Garden co-op.pptx", garden, lines(
            {"find": "May", "text": "June"},
            {"action": "delete", "find": "Seeds", "line": 6},
            {"action": "add_slide_after", "line": 6, "text": "Next steps\nOrder seeds\nCall the city\nSet a date"},
        )),
        "text": made("text", "Shopping.md", LIST.encode(), lines(
            {"line": 4, "action": "delete"},
            {"line": 6, "action": "insert_after", "text": "- Oat milk"},
            {"line": 8, "find": "2 kg", "text": "3 kg"},
        )),
        "steps": made("steps", "Spending 2027.xlsx", (FIXTURES / "files/spending.xlsx").read_bytes(), steps(
            {"action": "pivot", "rows": ["Date"], "columns": ["Category"], "values": ["Amount"], "title": "By month"},
            {"action": "chart", "kind": "line", "title": "Spending over time"},
            {"action": "highlight", "cells": "Amount", "when": "> 150", "fill": "red"},
            {"action": "sort", "by": ["Amount desc"]},
        )),
        "csv": made("csv", "orders.csv", ORDERS.encode(), steps(
            {"action": "tidy"},
            {"action": "add_total"},
            {"action": "chart", "kind": "pie", "columns": ["customer", "total"], "title": "Who ordered"},
        )),
    }  # fmt: skip


SLIDES = """# Saving Water in the Garden
Grow more with less this summer

## Three ways to water
- Drip: slow, right at the roots
- Soaker hose: along the rows
- By hand: for seedlings and pots
Notes: Ask who has tried one of them.

## What each one costs
| Way | Cost | Water saved |
| --- | ---: | ---: |
| Drip | $240 | 40% |
| Soaker hose | $90 | 25% |
| By hand | $0 | 10% |

## How a Saturday goes
1. Meet: at the gate, at nine
2. Share out: everyone takes a bed
3. Water: until ten, before it's hot
4. Write it down: in the shed

## Before spring
- [x] Ask the town about a rain barrel
- [ ] Buy two timers
- [ ] Mend the hose by the compost
"""


def deck() -> dict[str, Any]:
    """An answer that's a presentation, and what the reader draws of the file made from it."""
    data = pptx.build(SLIDES, "Saving Water in the Garden", AT)
    model = model_of(opened("answer:design-deck:pptx", "Saving Water.pptx", data))
    model["version"] = "design-deck"  # Which a file is depends on how it was packed.
    return {"content": SLIDES, "model": model}


def lines(*changes: dict[str, Any]) -> list[LineChange]:
    return [LineChange(**change) for change in changes]


def steps(*asked: dict[str, Any]) -> list[SheetStep]:
    return [SheetStep(**step) for step in asked]


def made(kind: str, name: str, data: bytes, asked: list[Any]) -> dict[str, Any]:
    """Of steps on a spreadsheet only what the card shows."""
    ident, stepping = f"design-edit-{kind}", isinstance(asked[0], SheetStep)
    page: Page = page_of(opened(f"attachment:{ident}", name, data), fresh=stepping)
    found = drafted(page, asked, [], "")
    assert not found.problems, found.problems
    book = page.opened if page.csv else None
    draft = FileDraft(
        id=ident, ref=page.opened.ref, filename=name, kind=page.kind, message_id=f"message-{ident}",
        status="pending", changes=found.shown, effects=found.effects,
        result=book and FileResult(ref="", name=book.name, bytes=len(book.data), same=False, fresh=True),
        created_at=AT.isoformat(), updated_at=AT.isoformat(),
    )  # fmt: skip
    kept = {change["id"] for change in found.changes}
    preview = previewed(page, found.changes, kept, stepping)
    told = {"draft": draft.model_dump(mode="json"), "preview": preview.model_dump(mode="json")}
    # What's put in may be dated, so the file is another one each time.
    model = told["preview"]["model"]
    model["version"] = model["file"]["version"] = ident
    model["file"]["bytes"] = len(data)
    return told


if __name__ == "__main__":
    made_of = {"reader.json": reader, "edits.json": drafts, "talk.json": talk, "deck.json": deck}
    for name, make in made_of.items():
        held = make()
        words = json.dumps(held, ensure_ascii=False, separators=(",", ":")) + "\n"
        if "--check" not in sys.argv:
            (OUT / name).write_text(words, encoding="utf-8")
        elif (OUT / name).read_text(encoding="utf-8") != words:
            sys.exit(f"{name} is of an older kind: run scripts/make_reader_preview.py.")
        print(f"{name}: {len(words) // 1024} KB")

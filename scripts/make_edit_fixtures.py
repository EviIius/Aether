"""Write the drafted changes shown on /design (web/src/design/fixtures/edits.json), made by the
server's own code from invented files, so the card and the reader show what they really get.
Run it after a change to what drafts or previews hold."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from app.edits.cells import CellChange  # noqa: E402
from app.edits.service import Page, drafted, page_of, previewed  # noqa: E402
from app.edits.text import LineChange  # noqa: E402
from app.files.service import Opened  # noqa: E402
from app.files.sheet import Workbook  # noqa: E402
from app.office import docx, xlsx  # noqa: E402
from app.schemas import FileDraft  # noqa: E402

AT = "2026-12-22T19:00:00+00:00"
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
MONTHS = [("July", 1250, 410, 44), ("August", 1250, 388, 47), ("September", 1280, 402, 45),
          ("October", 1280, 395, 41), ("November", 1280, 421, 40)]
HOUSEHOLD = (
    "| Month | Rent | Food | Water | Total |\n| --- | --- | --- | --- | --- |\n"
    + "\n".join(
        f"| {name} | ${rent}.00 | ${food}.00 | ${water}.00 | =SUM(B{n}:D{n}) |"
        for n, (name, rent, food, water) in enumerate(MONTHS, 2)
    )
    + "\n| Total | =SUM(B2:B6) | =SUM(C2:C6) | =SUM(D2:D6) | =SUM(E2:E6) |\n"
)
LIST = "# Shopping\n\n- Eggs\n- Bread\n- Coffee\n- Dish soap\n\nFor Saturday: 2 kg potatoes, cream\n"


GARDEN = ROOT / "server/tests/fixtures/documents/garden.pptx"


def made(ident: str, name: str, data: bytes, asked: list[Any], sheet: str = "") -> dict[str, Any]:
    page: Page = page_of(Opened(f"attachment:{ident}", name, "", data, False, None))
    found = drafted(page, asked, [], sheet)
    assert not found.problems, found.problems
    draft = FileDraft(
        id=ident, ref=page.opened.ref, filename=name, kind=page.kind, message_id=f"message-{ident}",
        status="pending", changes=found.shown, effects=found.effects, created_at=AT, updated_at=AT,
    )  # fmt: skip
    preview = previewed(page, found.changes, {change["id"] for change in found.changes})
    return {"draft": draft.model_dump(), "preview": preview.model_dump()}


def lines(*changes: dict[str, Any]) -> list[LineChange]:
    return [LineChange(**change) for change in changes]


def main() -> None:
    house = Workbook(xlsx.build(HOUSEHOLD, "Household")).apply([{"sheet": 0, "cell": "G1", "input": ""}])
    found = {
        "word": made("design-edit-word", "Room rental.docx", docx.build(AGREEMENT, "Room rental agreement"), lines(
            {"line": 4, "find": "$400 a month, due on the first", "text": "$425 a month, due on the 5th"},
            {"line": 5, "find": "Electricty", "text": "Electricity"},
            {"line": 7, "action": "insert_after", "text": "- Shoes off at the door."},
            {"line": 9, "find": "hosue", "text": "house"},
            {"line": 10, "action": "insert_after", "text": "# Parking\nOne spot in the driveway comes with the room for $40 a month. No trailers."},
            {"line": 18, "action": "add_row_after", "text": "Lamp | New"},
        )),
        "sheet": made("design-edit-sheet", "Household 2026.xlsx", house, [
            CellChange(cell="C5", values=[["382.50"]]),
            CellChange(action="insert_rows", cell="A7", values=[["December", "1280", "402", "41", "=SUM(B7:D7)"]]),
        ]),
        "slides": made("design-edit-slides", "Garden co-op.pptx", GARDEN.read_bytes(), lines(
            {"line": 2, "find": "May", "text": "June"},
            {"line": 6, "action": "delete"},
            {"line": 5, "action": "add_slide_after", "text": "Next steps\nOrder seeds\nCall the city\nSet a date"},
        )),
        "text": made("design-edit-text", "Shopping.md", LIST.encode(), lines(
            {"line": 4, "action": "delete"},
            {"line": 6, "action": "insert_after", "text": "- Oat milk"},
            {"line": 8, "find": "2 kg", "text": "3 kg"},
        )),
    }
    out = ROOT / "web/src/design/fixtures/edits.json"
    out.write_text(json.dumps(found, ensure_ascii=False, indent=2) + "\n")
    subprocess.run(["npx", "prettier", "--write", str(out)], cwd=ROOT / "web", check=True, stdout=subprocess.DEVNULL)
    print(f"{out.relative_to(ROOT)}: {out.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()

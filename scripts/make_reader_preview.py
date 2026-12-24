"""The files on /design's previews of the reader, made by the server's own readers from its
invented test files, so that the previews are drawn from what the app really gets:
web/src/design/fixtures/reader.json, and the deck with drafted changes in edits.json.

    cd server && uv run python ../scripts/make_reader_preview.py [--check]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from app.edits import text  # noqa: E402
from app.edits.service import page_of, previewed  # noqa: E402
from app.files.service import Opened, mime_of, model_of  # noqa: E402

FIXTURES = ROOT / "server/tests/fixtures"
OUT = ROOT / "web/src/design/fixtures"
FILES = {
    "design:word": ("Garden plot plan.docx", "documents/garden.docx"),
    "design:sheet": ("Garden plan.xlsx", "files/plan.xlsx"),
    "design:slides": ("Garden co-op.pptx", "documents/garden.pptx"),
}
ASKED: list[dict[str, Any]] = [
    {"find": "May", "text": "June"},
    {"action": "delete", "find": "Seeds", "line": 6},
    {"action": "add_slide_after", "line": 6,
     "text": "Next steps\nOrder seeds\nCall the city\nSet a date"},
]  # fmt: skip


def opened(ref: str, name: str, path: str) -> Opened:
    return Opened(ref, name, mime_of(name), (FIXTURES / path).read_bytes(), False, None)


def reader() -> dict[str, Any]:
    found = {}
    for ref, (name, path) in FILES.items():
        file = opened(ref, name, path)
        info = {**file.info(), "version": "design"}
        model = {**model_of(file), "version": "design", "file": info}
        found[ref] = {"info": info, "model": model}
    return found


def edits() -> dict[str, Any]:
    """The other drafts there stay as they were made; decks are what changed the most."""
    kept: dict[str, Any] = json.loads((OUT / "edits.json").read_text(encoding="utf-8"))
    part = kept["slides"]
    page = page_of(opened(part["draft"]["ref"], *FILES["design:slides"]))
    changes: list[text.Change] = []
    assert page.lines is not None
    trouble = text.draft(page.lines, [text.LineChange(**one) for one in ASKED], changes)
    assert not trouble, trouble
    for number, change in enumerate(changes, 1):
        change["id"] = number
    shown = [
        {**text.seen(page.lines, change).model_dump(mode="json"), "id": change["id"]}
        for change in changes
    ]
    preview = previewed(page, changes, {change["id"] for change in changes})
    part["draft"]["changes"] = shown
    part["preview"] = preview.model_dump(mode="json")
    # The new slide is dated, so its file is another one each time.
    model = part["preview"]["model"]
    model["version"] = model["file"]["version"] = "design-edit-slides"
    return kept


if __name__ == "__main__":
    for name, made in (("reader.json", reader()), ("edits.json", edits())):
        words = json.dumps(made, ensure_ascii=False, separators=(",", ":")) + "\n"
        if "--check" not in sys.argv:
            (OUT / name).write_text(words, encoding="utf-8")
        elif (OUT / name).read_text(encoding="utf-8") != words:
            sys.exit(f"{name} is of an older kind: run scripts/make_reader_preview.py.")
        print(f"{name}: {len(words) // 1024} KB")

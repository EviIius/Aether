"""A file as its drafted changes would leave it, with what's different marked: what Jake looks at
before he applies them. The reader draws the file from the same model as always; the marks say
which of its paragraphs or cells are new, which changed and how, and what's gone."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from ..schemas import FileCellMark, FileGone, FileMark, FilePiece
from .cells import Sheet, results, through, trail
from .lines import Line, Listing
from .text import Change, composed, different


@dataclass
class Told:
    """A line as the changes should leave it."""

    text: str
    slide: int | None = None  # The slide it's on, as numbered before.
    new: bool = False
    pieces: list[FilePiece] | None = None  # What's different about it.
    change: int = 0


def planned(listing: Listing, kept: list[Change]) -> Iterator[Told | tuple[Line, Change]]:
    """Every line in the order it will stand, and those that go with the change that takes
    them."""
    lines = {line.id: line for line in listing.lines}
    by_line: dict[str, list[Change]] = {}
    # The last line of each table row and of each slide: what's added comes after it.
    rows = {line.row: line.id for line in listing.lines}
    slides = {line.slide: line.id for line in listing.lines}
    after: dict[str, list[Change]] = {}
    gone: dict[str, Change] = {}
    for change in kept:
        line = lines[change["line"]]
        by_line.setdefault(line.id, []).append(change)
        match change["do"]:
            case "add" if not change["top"]:
                after.setdefault(line.id, []).append(change)
            case "add_row":
                after.setdefault(rows[line.row], []).append(change)
            case "add_slide":
                after.setdefault(slides[change["slide"]], []).append(change)
            case "remove":
                gone[line.id] = change
            case "remove_row":
                gone |= {other.id: change for other in listing.lines if other.row == line.row}
            case "remove_slide":
                gone |= {o.id: change for o in listing.lines if o.slide == change["slide"]}

    def fresh(change: Change, slide: int | None) -> Iterator[Told]:
        if change["do"] == "add":
            words = [one["text"] for one in change["lines"]]
        elif change["do"] == "add_row":
            words = change["texts"]
        else:
            words = [change["title"], *[point.strip() for point in change["points"]]]
        for text in words:
            yield Told(text, slide, True, [FilePiece(kind="in", text=text)], change["id"])

    for line in listing.lines:
        mine = by_line.get(line.id, [])
        for change in mine:
            if change["do"] == "add" and change["top"]:
                yield from fresh(change, line.slide)
        swaps = [change for change in mine if change["do"] == "words"]
        if line.id in gone:
            yield line, gone[line.id]
        elif swaps:
            text = "".join(run["text"] for run in composed(line, swaps))
            yield Told(text, line.slide, False, different(line, swaps), swaps[0]["id"])
        else:
            yield Told(line.text, line.slide)
        for change in after.get(line.id, []):
            yield from fresh(change, None if change["do"] == "add_slide" else line.slide)


@dataclass
class Marks:
    marks: list[FileMark]
    gone: list[FileGone]
    places: dict[int, str]  # Where each change is to be seen: a paragraph's id, or a cell's.


def of_lines(before: Listing, after: Listing, kept: list[Change]) -> Marks:
    """The marks on a document's paragraphs, a deck's or a text file's lines."""
    plan = list(planned(before, kept))
    told = [one for one in plan if isinstance(one, Told)]
    # A cloned table row can bring an empty paragraph along: the texts say which is which.
    pairs = SequenceMatcher(
        None, [one.text for one in told], [line.text for line in after.lines], autojunk=False
    )
    there: dict[int, Line] = {}
    for a, b, size in pairs.get_matching_blocks():
        for n in range(size):
            there[id(told[a + n])] = after.lines[b + n]
    out = Marks([], [], {})
    last: tuple[Told, Line] | None = None
    waiting: list[tuple[Line, Change]] = []

    def leave(following: tuple[Told, Line] | None) -> None:
        """Lines that go, beside the one before them, or at the top the one after."""
        near = last or following
        for line, change in waiting:
            if near is None:
                continue
            told_near, stands = near
            out.places.setdefault(change["id"], stands.id)
            # A table's row or a slide that goes leaves no line of its own to show.
            apart = change["do"] != "remove" or line.row or stands.row
            if apart or told_near.slide != line.slide or not line.text.strip():
                continue
            side = "after" if last else "before"
            out.gone.append(FileGone(text=line.text, **{side: stands.id}))
        waiting.clear()

    for one in plan:
        if isinstance(one, tuple):
            waiting.append(one)
            continue
        line = there.get(id(one))
        if line is None:
            continue
        leave((one, line))
        last = one, line
        if one.pieces:
            out.marks.append(FileMark(id=line.id, new=one.new, pieces=one.pieces))
            out.places.setdefault(one.change, line.id)
    leave(None)
    return out


def of_cells(
    ops: list[dict[str, Any]], before: list[Sheet], after: list[Sheet]
) -> tuple[list[FileCellMark], dict[int, str]]:
    """The marks on a spreadsheet's cells, and where each change is to be seen."""
    moves = trail(ops)
    old = {sheet.index: sheet for sheet in before}
    marks = []
    places: dict[int, str] = {}
    for one in moves.typed:
        was = old[one.sheet].shown(*one.was) if one.was else ""
        r, c = one.place
        marks.append(
            FileCellMark(sheet=one.sheet, r=r, c=c, kind="change" if was else "add", before=was)
        )
        places.setdefault(one.change, f"{one.sheet}:{r}:{c}")
    for sheet, (r, c), was in results(moves, before, after):
        marks.append(FileCellMark(sheet=sheet.index, r=r, c=c, kind="result", before=was))
    passed: dict[int, int] = {}
    for op in ops:
        if "op" not in op:
            continue
        sheet_moves = moves.shifts[op["sheet"]]
        passed[op["sheet"]] = passed.get(op["sheet"], 0) + 1
        rows = op["op"].endswith("rows")
        spot = through(
            sheet_moves[passed[op["sheet"]] :], *((op["at"], 0) if rows else (0, op["at"]))
        )
        if spot:
            places.setdefault(op["change"], f"{op['sheet']}:{spot[0]}:{spot[1]}")
    return marks, places

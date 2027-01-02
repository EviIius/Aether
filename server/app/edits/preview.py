"""A file as its drafted changes would leave it, with what's different marked: what Jake looks at
before he applies them. The reader draws the file from the same model as always; the marks say
which of its paragraphs or cells are new, which changed and how, and what's gone."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from ..schemas import FileCellMark, FileGone, FileMark, FilePiece
from .cells import STRUCTURE, Sheet, numbered, results, through, trail
from .lines import Line, Listing
from .text import Change, composed, different

Box = tuple[int | None, int]  # The slide and its text box, as numbered before.
CITED = re.compile(r"\[\d{1,3}\]")  # In a file an answer's sources are numbered anew.


@dataclass
class Told:
    """A line as the changes should leave it."""

    text: str
    line: str = ""  # The line it was, by its id.
    box: Box | None = None  # Where it stands: ghosts of others only stand beside it there.
    new: bool = False
    pieces: list[FilePiece] | None = None  # What's different about it.
    changes: list[int] = field(default_factory=list)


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

    def fresh(change: Change, box: Box | None) -> Iterator[Told]:
        if change["do"] == "add":
            words = [one["text"] for one in change["lines"]]
        elif change["do"] == "add_row":
            words = change["texts"]
        else:
            words = [change["title"], *[point.strip() for point in change["points"]]]
        for text in words:
            yield Told(text, "", box, True, [FilePiece(kind="in", text=text)], [change["id"]])

    for line in listing.lines:
        box = (line.slide, line.box)
        mine = by_line.get(line.id, [])
        for change in mine:
            if change["do"] == "add" and change["top"]:
                yield from fresh(change, box)
        swaps = [change for change in mine if change["do"] == "words"]
        if line.id in gone:
            yield line, gone[line.id]
        elif swaps:
            text = "".join(run["text"] for run in composed(line, swaps))
            pieces = different(line, swaps)
            yield Told(text, line.id, box, False, pieces, [swap["id"] for swap in swaps])
        else:
            yield Told(line.text, line.id, box)
        for change in after.get(line.id, []):
            yield from fresh(change, None if change["do"] == "add_slide" else box)


@dataclass
class Marks:
    marks: list[FileMark]
    gone: list[FileGone]
    places: dict[int, str]  # Where each change is to be seen: a paragraph's id, or a cell's.


def of_lines(before: Listing, after: Listing, kept: list[Change], rest: list[Change]) -> Marks:
    """The marks on a document's paragraphs, a deck's or a text file's lines."""
    return of_plan(list(planned(before, kept)), after, rest)


def of_plan(plan: list[Told | tuple[Line, Change]], after: Listing, rest: list[Change]) -> Marks:
    """The marks on a file, from the lines it should have by now. Of the `rest`, the changes
    that are left out, only where they'd be."""
    told = [one for one in plan if isinstance(one, Told)]
    # A cloned table row can bring an empty paragraph along: the texts say which is which.
    pairs = SequenceMatcher(
        None,
        [CITED.sub("", one.text) for one in told],
        [CITED.sub("", line.text) for line in after.lines],
        autojunk=False,
    )
    there: dict[int, Line] = {}
    for a, b, size in pairs.get_matching_blocks():
        for n in range(size):
            there[id(told[a + n])] = after.lines[b + n]
    out = Marks([], [], {})
    last: tuple[Told, Line] | None = None
    waiting: list[tuple[Line, Change]] = []

    def leave(following: tuple[Told, Line] | None) -> None:
        """Lines that go, beside the one before them or the one after, in the same place."""
        for line, change in waiting:
            if near := last or following:
                out.places.setdefault(change["id"], near[1].id)
            # A table's row or a slide that goes leaves no line of its own to show.
            if change["do"] != "remove" or line.row or not line.text.strip():
                continue
            for side, one in (("after", last), ("before", following)):
                if one and one[0].box == (line.slide, line.box) and not one[1].row:
                    gone = FileGone(text=line.text, change=change["id"], **{side: one[1].id})
                    out.gone.append(gone)
                    break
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
            out.marks.append(
                FileMark(id=line.id, new=one.new, pieces=one.pieces, changes=one.changes)
            )
            for number in one.changes:
                out.places.setdefault(number, line.id)
    leave(None)
    stands = {one.line: there[id(one)].id for one in told if one.line and id(one) in there}
    for change in rest:
        if change["line"] in stands:
            out.places[change["id"]] = stands[change["line"]]
    return out


def of_cells(
    ops: list[dict[str, Any]], before: list[Sheet], after: list[Sheet]
) -> tuple[list[FileCellMark], dict[int, str]]:
    """The marks on a spreadsheet's cells, and where each change is to be seen."""
    moves, numbers = trail(ops), numbered(ops, after)
    old: dict[int | str, Sheet] = {sheet.index: sheet for sheet in before}
    marks = []
    places: dict[int, str] = {}
    for one in moves.typed:
        was = old[one.sheet].shown(*one.was) if one.was and one.sheet in old else ""
        (r, c), sheet_ = one.place, numbers.of(one.sheet)
        if sheet_ < 0:
            continue
        marks.append(
            FileCellMark(sheet=sheet_, r=r, c=c, kind="change" if was else "add", before=was)
        )
        places.setdefault(one.change, f"{sheet_}:{r}:{c}")
    for sheet, (r, c), was in results(moves, before, after, numbers):
        marks.append(FileCellMark(sheet=sheet.index, r=r, c=c, kind="result", before=was))
    passed: dict[int | str, int] = {}
    for op in ops:
        if op.get("op") not in STRUCTURE:
            continue
        sheet_moves = moves.shifts[op["sheet"]]
        passed[op["sheet"]] = passed.get(op["sheet"], 0) + 1
        rows = op["op"].endswith("rows")
        spot = through(
            sheet_moves[passed[op["sheet"]] :], *((op["at"], 0) if rows else (0, op["at"]))
        )
        if spot:
            places.setdefault(op["change"], f"{numbers.of(op['sheet'])}:{spot[0]}:{spot[1]}")
    return marks, places

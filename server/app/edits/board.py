"""The draft of a spreadsheet: its changes one after the other, each on the workbook as the ones
before it leave it (cells.py types into cells, sheets.py does all else). They're read again when the
file has changed since, and it's here where it's said what's worth looking at before they're
applied."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from ..errors import AppError
from ..files import pivot_reading, pivot_upkeep, sheet_charting, sheet_tidy
from ..files.formula import letters
from ..files.ooxml import relationships
from ..files.sheet import Workbook, position
from ..files.sheet_cells import q
from ..files.sheet_grid import Box, named, used
from ..files.sheet_steps import Came
from ..files.sheet_tables import KINDS, corners
from ..files.sheet_ways import overlap
from ..schemas import FileView
from . import cells, sheet_draws, sheets
from .cells import STRUCTURE, CellChange
from .desk import Desk, SheetStep, Spot, at
from .text import Change, Refused

PLACE = re.compile(r"(?<![\w\"])(\$?[A-Za-z]{1,3}\$?\d+)(?![\w(])")
ROWS = 14  # Of a table, on the card.
VIEWS = 4
TOLD = 24  # Rows of a pivot table that a model is told.


def made(data: bytes, ops: list[dict[str, Any]]) -> tuple[bytes, list[Came]]:
    """The file with some edits made, and where the steps among them are to be seen."""
    book = Workbook(data)
    return book.apply(ops), book.came


@dataclass
class Board:
    """A workbook with some changes made."""

    desk: Desk
    came: list[Came] = field(default_factory=list)
    summed: Came | None = None  # The pivot table that was made last,
    dated: str = ""  # and which side of it goes by dates, if one does: "rows" or "columns".

    @classmethod
    def of(cls, data: bytes, changes: Sequence[Change] = ()) -> Board:
        board = cls(Desk(data))
        for change in changes:
            board = board.after(change)
        return board

    def index(self, key: int | str) -> int:
        """Which of its sheets a change means."""
        there = range(len(self.desk.book.sheets))
        found = next((n for n in there if self.desk.key(n) == key), None)
        if found is None:
            raise Refused("the sheet it's about isn't there")
        return found

    def after(self, change: Change) -> Board:
        """The same with one more, which was drafted on it."""
        index, count = self.index(change["sheet"]), len(self.desk.book.sheets)
        alone = {**change, "sheet": index, "needs": []}  # What it needs is there already.
        ops = cells.edits([alone], {change["id"]})
        data, came = made(self.desk.data, ops)
        keys: dict[int, int | str] = {n: self.desk.key(n) for n in range(count)}
        if change.get("makes"):
            keys[count] = change["makes"]
        if any(op.get("op") == "delete_sheet" for op in ops):
            keys.pop(index)
            keys = {n - (n > index): key for n, key in keys.items()}
        then = Board(Desk(data, keys), came, self.summed, self.dated)
        if change["do"] == "step" and change["asked"]["action"] == "pivot" and came:
            sides = [
                side for side in ("rows", "columns")
                if any(not isinstance(one, str) for one in change["edits"][0][side])
            ]  # fmt: skip
            then.summed, then.dated = came[0], sides[-1] if sides else ""
        return then

    def read(self, step: SheetStep, sheet: str) -> Change:
        """A step as it's done on it. A chart that says no cells draws the pivot table that was
        made just before, if it's about the same."""
        last = self.summed
        if step.action == "chart" and not step.cells and last and last.box:
            if self.dated or not sheet_draws.timely(step):
                name = self.desk.name(last.sheet)
                return sheets.read(self.desk, step, name, last.box, self.dated)
        return sheets.read(self.desk, step, sheet)


@dataclass
class Tried:
    problems: list[str]
    notes: dict[int, str]  # What a model is told of what came of a step.
    gone: list[str]  # Steps that aren't drafted any more, in words.
    same: list[str]  # And those that would change nothing.


def draft(
    data: bytes, asked: Sequence[SheetStep | CellChange], changes: list[Change], sheet: str
) -> Tried:
    """Adds what's asked for to the changes there are. What can't be is left out and said."""
    board, problems, notes = Board.of(data, changes), list[str](), dict[int, str]()
    number = max((int(change["id"]) for change in changes), default=0)
    typed = [one for one in asked if isinstance(one, CellChange)]
    if typed:
        desk = board.desk
        keys = {n: desk.key(n) for n in range(len(desk.book.sheets))}
        had = len(changes)
        problems += cells.draft(cells.sheets(desk.book.model()), sheet, typed, changes, keys)
        for change in changes[had:] if len(changes) > had else []:
            number += 1
            change["id"] = number
            needed(change, changes)
            board = board.after(change)
    board.summed = None  # A pivot table that an earlier call made isn't meant.
    gone, same = list[str](), list[str]()
    for step in (one for one in asked if isinstance(one, SheetStep)):
        step = instead(board, step)
        old = superseded(board, step, changes, sheet)
        if old:
            rest = [one for one in changes if one is not old]
            fresh = Board.of(data, rest)
            if not fresh.summed or fresh.summed.change not in old.get("needs", []):
                fresh.summed = None
            if step.action != "remove":
                step = again_as(step, old)
            elif replaced := old["asked"].get("replaces"):  # One in the file, which goes as well.
                step = step.model_copy(update={"title": replaced})
            else:
                changes[:], board = rest, fresh
                board.summed = None
                gone.append(old["text"])
                continue
        number += 1
        try:
            change = {**(fresh if old else board).read(step, sheet), "id": number}
            needed(change, rest if old else changes, (fresh if old else board).summed)
            then = (fresh if old else board).after(change)
        except (Refused, AppError) as exc:
            said = exc.message if isinstance(exc, AppError) else str(exc)
            problems.append(f"{step.action}: {said.rstrip('.')}")
            number -= 1
            continue
        if not old and alike(board.desk.data, then.desk.data):
            same.append(change["text"])
            number -= 1
            continue
        if old:
            changes[:], board = rest, fresh
            gone.append(old["text"])
        changes.append(change)
        if note := told(board, then, change):
            notes[number] = note
        if step.action == "rename_sheet" and sheet.casefold() in ("", change["name"].casefold()):
            sheet = str(change["edits"][0]["name"])
        board = then
    return Tried(problems, notes, gone, same)


def alike(one: bytes, other: bytes) -> bool:
    """Whether two workbooks hold the same."""

    def parts(data: bytes) -> list[tuple[str, int, int]]:
        with zipfile.ZipFile(io.BytesIO(data)) as found:
            return sorted((part.filename, part.CRC, part.file_size) for part in found.infolist())

    return parts(one) == parts(other)


def instead(board: Board, step: SheetStep) -> SheetStep:
    """A chart or a pivot table takes the place of another only where there is one. Small models
    fill that in also when there's none, often with its own title."""
    if not step.replaces or step.action not in ("chart", "pivot"):
        return step
    book = board.desk.book
    if step.action == "chart":
        there = [one.title for n in range(len(book.sheets)) for one in sheet_charting.hung(book, n)]
    else:
        there = [
            name
            for index, part, _ in pivot_reading.parts(book)
            for name in (book.package.xml(part).get("name") or "", book.sheets[index][0])
        ]
    said = step.replaces.strip().casefold()
    own = said in {one.strip().casefold() for one in (step.title, step.name, step.on)}
    if there and (not own or said in {one.casefold() for one in there}):
        return step
    return step.model_copy(update={"replaces": ""})


def superseded(board: Board, step: SheetStep, changes: list[Change], sheet: str) -> Change | None:
    """The change that a step takes the place of, or takes away, when it's only drafted so far: then
    it isn't drafted any more. None when others are built on it, or when it's in the file."""
    kind = step.what.rstrip("s") if step.action == "remove" else step.action
    said = step.replaces if step.action != "remove" else step.title or step.name or step.on
    if kind not in ("chart", "pivot") or step.action != "remove" and not said:
        return None
    desk, names = board.desk, set[str]()
    try:
        if kind == "chart":
            _, one = sheet_draws.hanging(Spot(desk, desk.index(sheet), step), said)
            names = {one.title}
        else:
            index, _, _, _, name = pivot_upkeep.by_name(desk.book, said)
            names = {desk.name(index), name}
    except (Refused, AppError):
        return None
    for change in reversed(changes):
        if change["do"] != "step" or change["asked"]["action"] != kind:
            continue
        made_ = change["edits"][-1]
        if names & {made_.get("title"), made_.get("name"), made_.get("on")} - {None, ""}:
            built_on = any(change["id"] in one.get("needs", []) for one in changes)
            return None if built_on else change
    return None


def again_as(step: SheetStep, old: Change) -> SheetStep:
    """A step that takes the place of one that's only drafted, without saying so. It's where that
    one was, and about the same as long as it doesn't say what else."""
    was = SheetStep(**old["asked"])
    usual = {name for name in step.model_fields_set if getattr(step, name) not in ("", [], 0)}
    other = any((step.columns, step.cells, step.rows, step.values))
    left = {"on", "where"} if other else was.model_fields_set - {"action"}
    if step.kind in ("pie", "doughnut", "scatter", "line"):
        left -= {"stacked", "lines"}
    kept = {name: getattr(was, name) for name in left - usual}
    return step.model_copy(update={**kept, "replaces": was.replaces})


def needed(change: Change, changes: list[Change], summed: Came | None = None) -> None:
    """Says which of the changes before it one can't do without: the one that makes the sheet it's
    on, or the pivot table it draws."""
    names = {change["sheet"]} | {
        edit[one] for edit in change.get("edits", []) for one in ("on", "instead") if edit.get(one)
    }
    needs = {one["id"] for one in changes if one.get("makes") and one["makes"] in names}
    if change["do"] == "step" and change["asked"]["action"] == "chart" and summed and summed.box:
        boxes_ = [corners(area) for area in str(change["edits"][0].get("at") or "").split(",")]
        if any(box and overlap(box, summed.box) for box in boxes_):
            needs.add(summed.change)
    if needs:
        change["needs"] = sorted(needs)


def there(data: bytes, index: int) -> list[str]:
    """What's on a sheet besides what's in its cells, in words for a model."""
    book = Workbook(data)
    root, out = book.sheet_root(index), list[str]()
    for n, one in enumerate(sheet_charting.hung(book, index), 1):
        title = f' "{one.title}"' if one.title else ""
        out.append(f"{one.kind} chart {n}{title} at {letters(one.col)}{one.row + 1}")
    for sheet, part, _ in pivot_reading.parts(book):
        box = pivot_upkeep.whole(book, part) if sheet == index else None
        if box:
            out.append(f"a pivot table at {named(box)}")
    for kind, target, _ in relationships(book.package, book.sheets[index][1]).values():
        if kind == KINDS + "table":
            node = book.package.xml(target)
            out.append(f'the table "{node.get("displayName")}" at {node.get("ref")}')
    buttons = root.find(q("autoFilter"))
    if buttons is not None:
        out.append(f"filter buttons at {buttons.get('ref')}")
    ruled = [one.get("sqref") or "" for one in root.findall(q("conditionalFormatting"))]
    if ruled:
        out.append(f"highlights at {', '.join(ruled[:8])}")
    return out


# Steps for which a column that's told a row or two too short or too long is the whole column.
WHOLE = {"format", "width", "highlight", "sort", "filter", "table", "dropdown", "chart"}


def settled(data: bytes, step: SheetStep, sheet: str) -> SheetStep | None:
    """A step whose cells are all of a table, its heading or whole columns of it: who says that
    knows where things are without having looked. None for any others."""
    desk = Desk(data)
    spot = Spot(desk, desk.index(step.cells.rpartition("!")[0] or sheet), step)
    said, areas = PLACE.findall(step.when) if step.when[:1] == "=" else [], spot.refs()
    for table in desk.tables(spot.index):
        ends = {table.head, table.last, *table.totals}
        about = max(2, (table.last - table.head) // 20) if step.action in WHOLE else 0
        boxes = [
            (top, left, bottom if bottom in ends else table.last, right)
            for top, left, bottom, right in areas
            if top in (table.head, table.head + 1)
            and table.left <= left <= right <= table.right
            and (bottom in ends or bottom - top > about and abs(bottom - table.last) <= about)
        ]
        if len(boxes) == len(areas) and all(
            table.left <= position(one)[1] <= table.right
            and position(one)[0] in (table.head + 1, table.last)
            for one in said
        ):
            if boxes == areas:
                return step
            on, mark, _ = step.cells.rpartition("!")
            return step.model_copy(update={"cells": f"{on}{mark}{at(boxes)}"})
    return None


# What came of a step ----------------------------------------------------------------------------


def told(before: Board, after: Board, change: Change) -> str:
    """What a model is told of a step besides its words, so that it can see whether it's right."""
    act, came = change["asked"]["action"], after.came[-1] if after.came else None
    if act in ("delete_rows", "remove_duplicates"):
        tables = after.desk.tables(after.index(change["sheet"]))
        left_ = tables[0].last - tables[0].head if tables else 0
        return f"{left_:,} row{' is' if left_ == 1 else 's are'} left."
    if came is None or came.box is None:
        return ""
    reading, (top, left, bottom, right) = after.desk.reading(came.sheet), came.box
    if act == "pivot":
        rows = [
            " | ".join(reading.words(r, c) for c in range(left, right + 1))
            for r in range(top, min(bottom, top + TOLD) + 1)
        ]
        more = f"\n(and {bottom - top - TOLD} more rows)" if bottom - top > TOLD else ""
        on, asked = after.desk.name(came.sheet), change["asked"]
        other = asked.get("on") and not asked.get("where") and after.desk.has(asked["on"])
        hint = ""
        if other and after.desk.index(asked["on"]) != came.sheet:
            hint = f'\n(To have it on "{asked["on"]}" itself, give a free cell there in where.)'
        return f'At {named(came.box)} on "{on}":\n' + "\n".join(rows) + more + hint
    if act == "chart":
        there = sheet_charting.hung(after.desk.book, came.sheet)
        mine = next((one for one in there if one.part == came.part), None)
        if mine is None:
            return ""
        refs = [ref.rpartition("!")[2].replace("$", "") for ref in mine.refs]
        where = corners(refs[0]) if refs else None
        points = max(where[2] - where[0], where[3] - where[1]) + 1 if where else 0
        place = f'"{after.desk.name(came.sheet)}", at {letters(left)}{top + 1}'
        return f"It draws {', '.join(refs)} ({points} points each), and stands on {place}."
    if act in ("sort", "add_column", "add_total"):
        near = [t for t in after.desk.tables(came.sheet) if overlap(t.box, came.box) or t.totals]
        table = next(iter(near), None)
        wide = range(table.left, table.right + 1) if table else range(left, right + 1)
        first = table.head + 1 if table and act == "add_column" else top
        total = table.totals if table and act == "add_total" else []
        rows = [
            " | ".join(reading.words(r, c) for c in wide)
            for r in total or range(first, min(bottom, first + 2) + 1)
        ]
        words = f"Row {total[0] + 1} is" if total else "The first rows are"
        return f"{words} now:\n" + "\n".join(rows)
    if act == "highlight":
        index = before.index(change["sheet"])
        return f"{lit(before.desk, after.desk, index, came.box)} now."
    return ""


def lit(before: Desk, after: Desk, index: int, box: Box) -> str:
    """How many cells of an area look otherwise than they did."""

    def looks(desk: Desk) -> dict[tuple[int, int], Any]:
        model = Workbook(desk.data).model()
        styles = [*model["styles"], {}]
        return {
            (r, c): (styles[style], more)
            for r, c, _, _, style, *more in model["sheets"][index]["cells"]
        }

    old, new, (top, left, bottom, right) = looks(before), looks(after), box
    there = [(r, c) for r in range(top, bottom + 1) for c in range(left, right + 1)]
    differs = [spot for spot in there if old.get(spot) != new.get(spot)]
    if not differs:
        return "No cell is highlighted"
    if left == right or len({c for _, c in differs}) == 1:
        return f"{len(differs)} of {bottom - top + 1} cells are highlighted"
    rows = len({r for r, _ in differs})
    return f"Cells in {rows} of {bottom - top + 1} rows are highlighted"


# A file that has changed since --------------------------------------------------------------------


def again(data: bytes, changes: list[Change], kept: set[int]) -> tuple[list[Change], set[int]]:
    """The kept changes for the file as it is now: steps are read again, and what was to be typed
    over something that says something else by now is left out."""
    ops, board, out = cells.edits(changes, kept), Board.of(data), list[Change]()
    for change in changes:
        mine = [op for op in ops if op["change"] == change["id"]]
        if not mine:
            continue
        try:
            fresh = anew(board, change, mine)
            board = board.after(fresh)
        except (Refused, AppError, ValueError):
            continue
        out.append(fresh)
    return out, {change["id"] for change in out}


def anew(board: Board, change: Change, ops: list[dict[str, Any]]) -> Change:
    """A change as it fits a file that's another one than it was drafted on."""
    index, name = board.index(change["sheet"]), str(change["name"])
    if board.desk.name(index) != name:
        index = board.desk.index(name)  # Sheets came or went before it.
    if change["do"] == "step":
        fresh = board.read(SheetStep(**change["asked"]), name)
        return {**fresh, "id": change["id"]}
    sheet = next(one for one in cells.sheets(board.desk.book.model()) if one.index == index)
    typed = [op for op in ops if "op" not in op]
    fresh = {**change, "sheet": board.desk.key(index)}
    if change["do"] in STRUCTURE:
        fresh["at"] = next(op["at"] for op in ops if "op" in op)
        if not cells.fits(sheet, fresh):
            raise Refused("it's another row now")
    elif any(sheet.typed(*position(op["cell"])) != op["was"] for op in typed):
        raise Refused("it says something else now")
    if "cells" in change:
        fresh["cells"] = [
            {key: op[key] for key in ("cell", "input", "was", "like") if key in op} for op in typed
        ]
    return fresh


# What's worth looking at --------------------------------------------------------------------------


def views(data: bytes, came: list[Came]) -> list[FileView]:
    """The places on the sheets where it's to be seen what the steps do: charts and pivot tables by
    themselves, and the tables that look otherwise."""
    desk, out = Desk(data), list[FileView]()
    for one in came:
        if one.box is None or one.op == "clear" or one.sheet >= len(desk.book.sheets):
            continue
        kind: Literal["chart", "pivot", "cells"] = (
            "chart" if one.op == "chart" else "pivot" if one.op == "pivot" else "cells"
        )
        box, end = one.box, one.box[2]
        if kind == "cells":
            box, end = framed(desk, one.sheet, box)
        elif kind == "pivot":
            box = (0 if box[0] <= 2 else box[0], box[1], min(box[2], box[0] + ROWS + 4), box[3])
        same = next(
            (v for v in out if v.sheet == one.sheet and v.kind == kind and overlap(v.area, box)),
            None,
        )  # fmt: skip
        if same and kind != "chart":
            (a, b, c, d), (e, f, g, h) = same.area, box
            same.area = min(a, e), min(b, f), max(c, g), max(d, h)
            same.changes += [one.change] if one.change not in same.changes else []
            same.more = same.more or end > same.area[2]
        else:
            view = FileView(sheet=one.sheet, area=box, kind=kind, changes=[one.change])
            view.more = end > box[2]
            out.append(view)
    out.sort(key=lambda view: ("chart", "pivot", "cells").index(view.kind))
    return out[:VIEWS]


def framed(desk: Desk, index: int, box: Box) -> tuple[Box, int]:
    """The table that some cells are part of, as far as it's shown on the card, and where it
    ends."""
    tables = sheet_tidy.regions(desk.reading(index).cells)
    near = [one for one in tables if overlap(one, box)]
    area = used(desk.book.sheet_root(index)) or box
    top = min([one[0] for one in near] or [box[0]])
    left = min([one[1] for one in near] or [box[1]])
    right = max([one[3] for one in near] or [min(box[3], area[3])])
    bottom = max([one[2] for one in near] or [min(box[2], area[2])])
    if box[0] - top > ROWS and box[2] - box[0] < ROWS:  # Further down: where it is.
        top = box[0] - 2
    return (top, left, min(bottom, top + ROWS - 1), right), bottom


def brief(model: dict[str, Any], shown: list[FileView]) -> dict[str, Any]:
    """A workbook's model with no more in it than what's looked at."""
    out = []
    for sheet in model["sheets"]:
        areas = [view.area for view in shown if view.sheet == sheet["index"]]
        if not areas:  # Only that it's there.
            nothing: dict[str, Any] = {"cells": [], "merged": [], "drawings": [], "rows": 0}
            out.append({**sheet, **nothing, "cols": 0, "heights": {}, "widths": {}, "fitted": []})
            continue

        def inside(r: int, c: int, areas: list[Box] = areas) -> bool:
            return any(a <= r <= b_ and l <= c <= d for a, l, b_, d in areas)  # noqa: E741

        low = max(area[2] for area in areas)
        far = max(area[3] for area in areas)
        trimmed = {
            **sheet,
            "cells": [cell for cell in sheet["cells"] if inside(cell[0], cell[1])],
            "rows": low + 1,
            "cols": far + 1,
            "merged": [one for one in sheet["merged"] if inside(one[0], one[1])],
            "drawings": [
                one for one in sheet.get("drawings", []) if inside(one["at"][0], one["at"][2])
            ],
        }
        trimmed["fitted"] = [r for r in sheet.get("fitted", []) if r <= low]
        for name in ("notes", "links", "choices", "more"):
            trimmed.pop(name, None)
        out.append(trimmed)
    return {**model, "sheets": out}

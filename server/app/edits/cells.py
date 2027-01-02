"""Changes to a spreadsheet's cells: the sheet as a model reads it, what it asks for as drafted
changes, what Jake sees (with the totals that come out differently), and the file's own edits.

The changes of a draft follow each other, each on the sheet as the ones before left it, as a
model writes them. Jake can leave any of them out: what comes after one that was to add or
remove rows is then moved back to where it belongs (`edits`)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from ..errors import AppError
from ..files.formula import Grow, Shift, filled, letters
from ..files.sheet import MAX_COLS, MAX_ROWS, position
from ..schemas import FileCell, FileChange
from .text import Already, Change, Refused, troubles

CELL_CHARS = 300
EFFECTS = 30
GONE = 12  # Rows (or columns) that go, shown one by one.
MOST_COLS = 26
RESULT = re.compile(
    r"\b(?:total|sum|balance|net|remaining|left|profit|grand|overall|average)\b", re.I
)
STRUCTURE = ("insert_rows", "delete_rows", "insert_columns", "delete_columns")


class CellChange(BaseModel):
    action: Literal["set", "insert_rows", "delete_rows", "insert_columns", "delete_columns"] = "set"
    cell: str = Field(
        max_length=40,
        description="The cell, such as B7: for set the first one to type into, or a range such "
        "as E2:E20 that gets the same formula, for insert_rows the row the new rows come before. "
        "For delete_rows and delete_columns it can be a range, such as A14:A16.",
    )
    values: list[list[str]] = Field(
        default_factory=list,
        max_length=2000,
        description="Rows of cells, from that cell to the right and down, each as typed into "
        'Excel: [["Dec", "1250", "=B14*2"]]. "" clears a cell. For insert_rows the new rows.',
    )

    @field_validator("values", mode="before")
    @classmethod
    def rows(cls, value: Any) -> Any:
        """One value, or one row of them, is a table too."""
        if isinstance(value, str):
            value = [line.split("\t") for line in value.split("\n")]
        if not isinstance(value, list):
            value = [[value]]
        if value and not any(isinstance(row, list) for row in value):
            value = [value]
        return [
            [typed(cell) for cell in (row if isinstance(row, list) else [row])] for row in value
        ]


def typed(value: Any) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return "" if value is None else str(value)


@dataclass
class Sheet:
    index: int
    name: str
    cells: dict[tuple[int, int], tuple[str, str]]  # (shown, typed)
    truncated: bool = False
    key: int | str = -1  # What changes call it: a sheet that a draft makes, by its name.

    def __post_init__(self) -> None:
        if self.key == -1:
            self.key = self.index

    @property
    def rows(self) -> int:
        return max((r for r, _ in self.cells), default=-1) + 1

    @property
    def cols(self) -> int:
        return max((c for _, c in self.cells), default=-1) + 1

    def typed(self, r: int, c: int) -> str:
        return self.cells.get((r, c), ("", ""))[1]

    def shown(self, r: int, c: int) -> str:
        return self.cells.get((r, c), ("", ""))[0]

    def moved(self, shift: Shift) -> None:
        """Its rows (or columns) moved, with its formulas as the file will have them."""
        after = {}
        for (r, c), (shown, words) in self.cells.items():
            place = shift.place(r if shift.rows else c)
            if place is None:
                continue
            if words.startswith("="):
                grow: Grow = "both" if (r if shift.rows else c) >= shift.at else ""
                fresh = "=" + shift.formula(words[1:], self.name, self.name, grow)[0]
                shown, words = (fresh if shown == words else shown), fresh
            after[(place, c) if shift.rows else (r, place)] = shown, words
        self.cells = after

    def head(self, r: int, c: int) -> str:
        """What stands above a cell's column, where that's words."""
        top = r
        while top > 0 and self.shown(top - 1, c).strip():
            top -= 1
        words = " ".join(self.shown(top, c).split())[:40] if top < r else ""
        return "" if re.fullmatch(r"[-$€£\d.,%() ]*", words) else words

    def label(self, r: int, c: int) -> str:
        """What a cell is about: the first words of its row, and its column's heading."""
        row = next(
            (
                self.shown(r, x)
                for x in range(c)
                if self.shown(r, x).strip() and not self.typed(r, x).startswith("=")
            ),
            "",
        )
        parts = [part for part in (" ".join(row.split())[:40], self.head(r, c)) if part]
        return ", ".join(dict.fromkeys(parts))


def sheets(model: dict[str, Any]) -> list[Sheet]:
    return [
        Sheet(
            sheet["index"],
            sheet["name"],
            {(r, c): (str(shown), str(words)) for r, c, shown, words, *_ in sheet["cells"]
             if shown != "" or words != ""},
            bool(sheet["truncated"]),
        )
        for sheet in model["sheets"]
        if not sheet["hidden"] and not sheet.get("chart")
    ]  # fmt: skip


def told(sheet: Sheet, part: int, size: int) -> tuple[list[str], int]:
    """A sheet as a model gets it, one part of it when it's long: its rows with their numbers,
    a formula with what it comes to. Every part starts with the sheet's first row."""
    if not sheet.cells:
        return ["(This sheet is empty.)"], 1
    rows: dict[int, dict[int, str]] = {}
    for (r, c), (shown, words) in sheet.cells.items():
        text = f"{words} → {shown}" if words.startswith("=") and shown != words else shown or words
        text = " / ".join(text.replace("|", "¦").split("\n"))
        rows.setdefault(r, {})[c] = text if len(text) <= CELL_CHARS else text[:CELL_CHARS] + "…"
    width = sheet.cols
    lines = {
        r: f"{r + 1} | " + " | ".join(cells.get(c, "") for c in range(max(cells) + 1))
        for r, cells in sorted(rows.items())
    }
    first = min(lines)
    head = "  | " + " | ".join(letters(c) for c in range(width))
    parts: list[list[str]] = [[]]
    used = 0
    for r, line in lines.items():
        if used + len(line) > size and parts[-1]:
            parts.append([lines[first]] if r != first else [])
            used = 0
        parts[-1].append(line)
        used += len(line) + 1
    chosen = parts[min(part, len(parts)) - 1]
    return [head, *chosen], len(parts)


# Drafting -----------------------------------------------------------------------------------


def draft(
    all_sheets: list[Sheet],
    name: str,
    asked: list[CellChange],
    known: list[Change],
    keys: dict[int, int | str] | None = None,
) -> list[str]:
    """Add what's asked for to the changes there are, on the sheet as they leave it. Gives what
    couldn't be. With `keys`, the sheets are as those changes leave them already: what each is
    called in a change, by its number now."""
    sheet = find_sheet(all_sheets, name)
    state = Sheet(sheet.index, sheet.name, dict(sheet.cells), sheet.truncated)
    if keys is not None:
        state.key = keys.get(sheet.index, sheet.index)
    for change in known if keys is None else []:
        if change["sheet"] == sheet.index:
            follow(state, change)
    problems: list[Refused] = []
    done = 0
    for one in asked:
        try:
            change = cell_change(state, one)
        except (Refused, AppError) as exc:
            problems.append(exc if isinstance(exc, Refused) else Refused(exc.message))
            continue
        done += 1
        if change["do"] == "cells":
            forget(known, change)
        known.append(change)
        was = [state.shown(*position(cell["cell"])) for cell in change.get("cells", [])]
        follow(state, change)
        if keys is not None:  # Once rows were sorted, only now can it be said what a cell is.
            for cell, shown in zip(change.get("cells", []), was, strict=True):
                r, c = position(cell["cell"])
                cell |= {"label": state.label(r, c), "head": state.head(r, c), "shown": shown}
    return troubles(problems, done > 0)


def find_sheet(all_sheets: list[Sheet], name: str) -> Sheet:
    if not all_sheets:
        raise Refused("this workbook has no sheets")
    wanted = name.strip().strip("'!").casefold()
    if not wanted:
        return all_sheets[0]
    for sheet in all_sheets:
        if sheet.name.casefold() == wanted:
            return sheet
    names = ", ".join(f'"{sheet.name}"' for sheet in all_sheets)
    raise Refused(f'there is no sheet "{name}". The sheets are {names}')


def cell_change(sheet: Sheet, asked: CellChange) -> Change:
    first, _, last = asked.cell.strip().rpartition("!")[2].partition(":")
    if not re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d{1,7}", first.strip()):
        first = {"r": f"A{first}", "c": f"{first}1"}[
            "c" if first.strip().isalpha() else "r"
        ]  # "14" for a row, "C" for a column.
        last = f"A{last}" if last.strip().isdigit() else f"{last}1" if last.strip() else ""
    r, c = position(first.strip())
    r2, c2 = position(last.strip()) if last.strip() else (r, c)
    base: Change = {"sheet": sheet.key, "name": sheet.name}
    if asked.action in ("delete_rows", "delete_columns"):
        rows = asked.action == "delete_rows"
        low, high = sorted((r, r2) if rows else (c, c2))
        old = [
            [sheet.shown(low + n, x) for x in range(sheet.cols)]
            if rows
            else [sheet.shown(y, low + n) for y in range(sheet.rows)]
            for n in range(min(high - low + 1, 50))
        ]
        if not any(cell for line in old for cell in line):
            what = f"row {low + 1}" if rows else f"column {letters(low)}"
            raise Refused(f"{what} is empty already")
        return {**base, "do": asked.action, "at": low, "count": high - low + 1, "old": old}
    if asked.action in ("insert_rows", "insert_columns"):
        rows = asked.action == "insert_rows"
        if rows and len(asked.values) > 1 and twice(sheet, asked.values):
            raise Refused(
                "the sheet has these rows already, so nothing has to be typed again: go on with "
                "what's asked for, such as a chart with edit_sheet"
            )
        size = len(asked.values) if rows else max((len(row) for row in asked.values), default=0)
        count = max(1, size)
        place = r if rows else c
        shift = Shift(place, count, rows)
        moved = Sheet(sheet.index, sheet.name, dict(sheet.cells))
        moved.moved(shift)
        return {
            **base, "do": asked.action, "at": place, "count": count,
            "edge": edge(sheet, place, rows),
            "cells": filled_in(moved, r, c, asked.values, True),
        }  # fmt: skip
    if not asked.values:
        raise Refused(f'{asked.cell}: give the values to type, or [[""]] to clear it')
    cells = filled_in(sheet, r, c, spread(asked.values, r2 - r + 1, c2 - c + 1), False)
    if not cells:
        raise Already(f"{asked.cell} says that already")
    return {**base, "do": "cells", "cells": cells}


def twice(sheet: Sheet, values: list[list[str]]) -> bool:
    """Whether rows to put in are the sheet's own first ones, as when a small model writes a CSV out
    again to make a workbook of it."""

    def plain(cells: list[str]) -> list[str]:
        return [" ".join(cell.casefold().split()) for cell in cells if cell.strip()]

    first = next((r for r in range(sheet.rows) if any(sheet.shown(r, c) for c in range(20))), 0)
    return bool(plain(values[0])) and all(
        plain(values[n]) == plain([sheet.shown(first + n, c) for c in range(sheet.cols)])
        for n in range(2)
    )


def spread(values: list[list[str]], high: int, wide: int) -> list[list[str]]:
    """One value or one row of them for an area is for all of it, as when it's pulled down in
    Excel: a formula as it reads in each cell."""
    if (high, wide) == (1, 1) or len(values) != 1 or len(values[0]) not in (1, wide):
        return values
    if high * wide > 5000:
        raise Refused("that's too many cells at once: edit_sheet has add_column for it")
    row = values[0] * wide if len(values[0]) == 1 else values[0]
    lone = len(values[0]) == 1
    return [
        [
            f"={filled(one[1:], down, right if lone else 0)}" if one.startswith("=") else one
            for right, one in enumerate(row)
        ]
        for down in range(high)
    ]


def edge(sheet: Sheet, at: int, rows: bool) -> list[str]:
    """What stands on both sides of a place where something comes in."""

    def line(n: int) -> str:
        cells = [
            sheet.shown(n, x) if rows else sheet.shown(x, n)
            for x in range(sheet.cols if rows else min(sheet.rows, 50))
        ]
        return " | ".join(cells).strip(" |")

    return [line(at - 1), line(at)]


def filled_in(
    sheet: Sheet, r: int, c: int, values: list[list[str]], fresh: bool
) -> list[dict[str, str]]:
    """What's typed cell by cell. An empty cell takes the look of the one above it, or of the one
    below when what's above is the heading; the rows that were put in have theirs already."""
    out = []
    for down, row in enumerate(values):
        for right, value in enumerate(row):
            y, x = r + down, c + right
            if y >= MAX_ROWS or x >= MAX_COLS:
                raise Refused(f"{letters(x)}{y + 1} is beyond what Aether can change")
            was = sheet.typed(y, x)
            if value.strip() == was.strip() or value == sheet.shown(y, x) != "":
                continue
            check_formula(value, f"{letters(x)}{y + 1}")
            cell = {"cell": f"{letters(x)}{y + 1}", "was": was, "input": value}
            if not was and not fresh:
                above = [y - n for n in range(1, y + 1) if sheet.shown(y - n, x)][:1]
                heading = above and not sheet.shown(above[0] - 1, x) and sheet.shown(y + 1, x)
                model = y + 1 if heading else above[0] if above else None
                if model is not None and abs(model - y) <= 3:
                    cell["like"] = f"{letters(x)}{model + 1}"
            out.append(cell)
    return out


def check_formula(value: str, cell: str) -> None:
    if not value.startswith("="):
        return
    bare = re.sub(r'"(?:[^"]|"")*"', "", value)
    if '"' in bare or bare.count("(") != bare.count(")"):
        raise Refused(f"{cell}: the formula {value[:80]} isn't complete")


def follow(sheet: Sheet, change: Change) -> None:
    """The sheet as a change leaves it."""
    for shift in shifts_of(change):
        sheet.moved(shift)
    for cell in change.get("cells", []):
        r, c = position(cell["cell"])
        if cell["input"].strip():
            sheet.cells[r, c] = (cell["input"], cell["input"])
        else:
            sheet.cells.pop((r, c), None)


def shift_of(change: Change) -> Shift:
    """What a change, or an edit, does to the places of cells."""
    act = str(change.get("op") or change["do"])
    sign = 1 if act.startswith("insert") else -1
    return Shift(change["at"], sign * change["count"], act.endswith("rows"))


def shifts_of(change: Change) -> list[Shift]:
    """The same of any change: a step can take rows out here and there."""
    if change["do"] in STRUCTURE:
        return [shift_of(change)]
    return [shift_of(one) for one in change.get("edits", []) if one["op"] in STRUCTURE]


def mixes(change: Change) -> bool:
    """Whether a change puts rows in another order."""
    return any(one["op"] == "sort" for one in change.get("edits", []))


def forget(known: list[Change], change: Change) -> None:
    """A cell that's changed again is only changed the new way."""
    again = {cell["cell"]: cell for cell in change["cells"]}
    for old in reversed(known):
        if old["sheet"] != change["sheet"]:
            continue
        if old["do"] == "step":
            break  # It can have moved them.
        for cell in [cell for cell in old.get("cells", []) if cell["cell"] in again]:
            again[cell["cell"]]["was"] = cell["was"]
            if "like" in cell:
                again[cell["cell"]]["like"] = cell["like"]
            old["cells"].remove(cell)
        if old["do"] in STRUCTURE:
            break  # Before this one the cells had other names.
    known[:] = [old for old in known if old["do"] in (*STRUCTURE, "step") or old["cells"]]


# Into the file ------------------------------------------------------------------------------


@dataclass
class Ghosts:
    """The rows and columns that were to come or go and don't, as places on the sheet with every
    change made."""

    shifts: dict[int | str, list[Shift]] = field(default_factory=dict)

    def passed(self, sheet: int | str, shift: Shift) -> None:
        self.shifts[sheet] = [
            Shift(place if (place := shift.place(ghost.at)) is not None else shift.at, *rest)
            if ghost.rows == shift.rows
            else ghost
            for ghost in self.shifts.get(sheet, [])
            for rest in [(ghost.count, ghost.rows)]
        ]

    def back(self, sheet: int | str) -> list[Shift]:
        """What takes a place back to where it is without them, one after the other."""
        left, out = list(self.shifts.get(sheet, [])), []
        while left:
            gone = left.pop().undone()
            out.append(gone)
            left = [
                Shift(
                    place if (place := gone.place(g.at)) is not None else gone.at, g.count, g.rows
                )
                if g.rows == gone.rows
                else g
                for g in left
            ]
        return out


def met(changes: list[Change], keep: set[int]) -> set[int]:
    """Those that can be kept: a chart of a pivot table that isn't made can't."""
    kept: set[int] = set()
    for change in changes:
        if change["id"] in keep and kept.issuperset(change.get("needs", [])):
            kept.add(change["id"])
    return kept


def edits(changes: list[Change], keep: set[int]) -> list[dict[str, Any]]:
    """The kept changes as the spreadsheet editor's own edits, in order."""
    keep = met(changes, keep)
    out: list[dict[str, Any]] = []
    ghosts = Ghosts()
    called: dict[int | str, int | str] = {}  # What the sheets that a draft makes are called now.
    names: dict[str, str] = {}  # Sheets that were to have another name and don't.
    for change in changes:
        key, name, kept = change["sheet"], change["name"], change["id"] in keep
        if isinstance(key, str) and key not in called:
            kept = False  # The sheet it's about isn't made.
        sheet, mark = called.get(key, key), {"change": change["id"]}
        if kept and change.get("makes"):
            called[change["makes"]] = change["makes"]
        for one in change["edits"] if change["do"] == "step" else [change_as_edit(change)]:
            if one.get("op") in STRUCTURE:
                shift, back = shift_of(one), ghosts.back(key)
                if kept:
                    place: int | None = shift.at
                    for step in back:
                        if step.rows == shift.rows and place is not None:
                            place = step.place(place)
                    at = shift.at if place is None else place
                    about = {"op": one["op"], "at": at, "count": one["count"]}
                    out.append({"sheet": sheet, **about, **mark})
                ghosts.passed(key, shift)
                if not kept:
                    ghosts.shifts.setdefault(key, []).append(shift)
            elif one.get("op") == "rename_sheet" and not kept:
                names[str(one["name"]).casefold()] = name
            elif one.get("op") and kept:
                if one["op"] == "rename_sheet" and isinstance(key, str):
                    called[key] = one["name"]
                if edit := placed_back(one, ghosts.back(key), name, names):
                    out.append({"sheet": sheet, **edit, **mark})
        back = ghosts.back(key)
        for cell in change.get("cells", []) if kept and change["do"] != "step" else []:
            place_now = returned(cell["cell"], back)
            if place_now is None:
                continue
            words = cell["input"]
            for step in back if words.startswith("=") else []:
                words = "=" + step.formula(words[1:], name, name)[0]
            edit = {"sheet": sheet, "cell": place_now, "input": words, "was": cell["was"], **mark}
            if cell.get("like") and (like := returned(cell["like"], back)):
                edit["like"] = like
            out.append(edit)
    return out


def change_as_edit(change: Change) -> dict[str, Any]:
    """Rows or columns that come or go, as an edit. Cells that are typed into come after."""
    if change["do"] not in STRUCTURE:
        return {}
    return {"op": change["do"], "at": change["at"], "count": change["count"]}


def placed_back(
    edit: dict[str, Any], back: list[Shift], name: str, names: dict[str, str]
) -> dict[str, Any] | None:
    """An operation without the rows and columns that don't come or go, or nothing where all it's
    about was in them."""
    out = dict(edit)
    for one in ("on", "instead"):
        if str(out.get(one) or "").casefold() in names:
            out[one] = names[str(out[one]).casefold()]
    for step in back:
        if out.get("at"):
            areas = [step.reference(area) for area in str(out["at"]).split(",")]
            areas = [area for area in areas if "#" not in area]
            if not areas:
                return None
            out["at"] = ",".join(areas)
        if out.get("where") and not out.get("on") and "#" not in step.reference(str(out["where"])):
            out["where"] = step.reference(str(out["where"]))
        if not step.rows and out.get("by"):
            by = [[step.place(int(c)), down] for c, down in out["by"]]
            out["by"] = [[c, down] for c, down in by if c is not None]
            if not out["by"]:
                return None
        if formulas := out.get("rule", {}).get("formulas"):
            moved_ = [step.formula(str(words), name, name)[0] for words in formulas]
            out["rule"] = {**out["rule"], "formulas": moved_}
    return out


def returned(cell: str, back: list[Shift]) -> str | None:
    """A cell's name without the rows that don't come or go, or None when it was in one."""
    r, c = position(cell)
    for step in back:
        place = step.place(r if step.rows else c)
        if place is None:
            return None
        r, c = (place, c) if step.rows else (r, place)
    return f"{letters(c)}{r + 1}"


def forward(cell: str, later: list[Change], sheet: int | str) -> str | None:
    """Where a cell stands once the changes after its own are made too, or None when it's gone, or
    its row was sorted to somewhere else."""
    r, c = position(cell)
    for change in later:
        if change["sheet"] != sheet:
            continue
        if mixes(change):
            return None
        for shift in shifts_of(change):
            place = shift.place(r if shift.rows else c)
            if place is None:
                return None
            r, c = (place, c) if shift.rows else (r, place)
    return f"{letters(c)}{r + 1}"


@dataclass
class Numbers:
    """Which sheet of the file each one is once all is done: some were added, some went."""

    gone: list[int]
    added: dict[str, int]  # By their names.

    def of(self, key: int | str) -> int:
        if isinstance(key, str):
            return self.added.get(key.casefold(), -1)
        return -1 if key in self.gone else key - sum(one < key for one in self.gone)


def numbered(ops: list[dict[str, Any]], after: list[Sheet]) -> Numbers:
    gone = [op["sheet"] for op in ops if op.get("op") == "delete_sheet"]
    names = {sheet.name.casefold(): sheet.index for sheet in after}
    for op in reversed(ops):  # One that was added and then called something else.
        if op.get("op") == "rename_sheet" and isinstance(op["sheet"], str):
            names.setdefault(op["sheet"].casefold(), names.get(str(op["name"]).casefold(), -1))
    return Numbers([one for one in gone if isinstance(one, int)], names)


# What Jake sees -------------------------------------------------------------------------------


def seen(changes: list[Change], before: list[Sheet], after: list[Sheet]) -> list[FileChange]:
    """The changes as rows on the card, with what every cell shows once all are made."""
    old: dict[int | str, Sheet] = {
        sheet.index: Sheet(sheet.index, sheet.name, dict(sheet.cells)) for sheet in before
    }
    new = {sheet.index: sheet for sheet in after}
    numbers = numbered(edits(changes, {change["id"] for change in changes}), after)
    several = len(before) > 1 or len(after) > 1
    out = []
    for index, change in enumerate(changes):
        key = change["sheet"]
        state = old.setdefault(key, Sheet(-1, change["name"], {}))
        final = new.get(numbers.of(key)) or Sheet(-1, change["name"], {})
        do, name = change["do"], change["name"] if several else ""
        where = ", ".join(part for part in (name, span(change)) if part)
        where = where[:1].upper() + where[1:]
        if do == "step":
            out.append(step_seen(change, where if len(before) > 1 else ""))
            follow(state, change)
            continue
        if do.startswith("delete"):
            cells = []
            for n, line in enumerate(change["old"][:GONE]):
                for m, was in enumerate(line[: MOST_COLS if do.endswith("rows") else GONE]):
                    r, c = (change["at"] + n, m) if do.endswith("rows") else (m, change["at"] + n)
                    if was:
                        cells.append(described(state, r, c, before=was))
            out.append(FileChange(id=0, kind="remove", place=where, cells=cells))
            follow(state, change)
            continue
        cells = []
        for cell in change["cells"]:
            r, c = position(cell["cell"])
            place = forward(cell["cell"], changes[index + 1 :], change["sheet"])
            y, x = position(place) if place else (r, c)
            shown = final.shown(y, x) if place else cell["input"]
            formula = cell["input"] if cell["input"].startswith("=") else ""
            was = state.shown(r, c) if do == "cells" else ""
            comes = shown if cell["input"].strip() else ""
            one = described(final, y, x, before=was, after=comes, formula=formula)
            if "shown" in cell:  # It was drafted after steps, and says itself what it's about.
                own = {"label": cell["label"], "head": cell["head"]}
                one = one.model_copy(update={**own, "before": cell["shown"] * (do == "cells")})
            cells.append(one.model_copy(update={"cell": cell["cell"]}))
        fresh = do != "cells" or not any(cell.before for cell in cells)
        out.append(FileChange(id=0, kind="add" if fresh else "change", place=where, cells=cells))
        follow(state, change)
    return out


def step_seen(change: Change, where: str) -> FileChange:
    """A step in words, with the rows it takes out."""
    heads, *rows = change.get("old") or [[]]
    cells = [
        FileCell(cell=f"{letters(c)}{r + 1}", label="", head=head, before=was)
        for r, row in enumerate(rows)
        for c, (head, was) in enumerate(zip(heads, row, strict=True))
        if was
    ]
    return FileChange(
        id=0, kind=change["kind"], place=where, text=change["text"], cells=cells,
        needs=change.get("needs", []),
    )  # fmt: skip


def described(sheet: Sheet, r: int, c: int, **more: str) -> FileCell:
    """A cell by its name and what it's about."""
    return FileCell(
        cell=f"{letters(c)}{r + 1}", label=sheet.label(r, c), head=sheet.head(r, c), **more
    )


def span(change: Change) -> str:
    if change["do"] in ("cells", "step"):
        return ""
    first, last = change["at"], change["at"] + change["count"] - 1
    if change["do"].endswith("rows"):
        return f"row {first + 1}" if first == last else f"rows {first + 1} to {last + 1}"
    return (
        f"column {letters(first)}"
        if first == last
        else f"columns {letters(first)} to {letters(last)}"
    )


def through(shifts: Iterable[Shift], r: int, c: int) -> tuple[int, int] | None:
    """Where a cell stands after rows and columns came and went, or None when it went too."""
    for shift in shifts:
        place = shift.place(r if shift.rows else c)
        if place is None:
            return None
        r, c = (place, c) if shift.rows else (r, place)
    return r, c


@dataclass
class Typed:
    """A cell that's typed into: where it is in the end, and where it was in the beginning."""

    sheet: int | str
    place: tuple[int, int]
    was: tuple[int, int] | None
    change: int


@dataclass
class Trail:
    """What the file's own edits do to its cells' places. Where rows were sorted, nobody can say
    any more: those sheets are `mixed`."""

    shifts: dict[int | str, list[Shift]]
    typed: list[Typed]
    mixed: set[int | str] = field(default_factory=set)


def trail(ops: list[dict[str, Any]]) -> Trail:
    shifts: dict[int | str, list[Shift]] = {}
    found: list[tuple[int | str, int, int, int, int]] = []
    last = {op["sheet"]: n for n, op in enumerate(ops) if op.get("op") == "sort"}
    for n, op in enumerate(ops):
        mine = shifts.setdefault(op["sheet"], [])
        if op.get("op") in STRUCTURE:
            mine.append(shift_of(op))
        elif "op" not in op and n > last.get(op["sheet"], -1):
            found.append((op["sheet"], *position(op["cell"]), len(mine), op["change"]))
    typed_in = []
    for sheet, r, c, passed, change in found:
        mine = shifts[sheet]
        if place := through(mine[passed:], r, c):
            was = through([shift.undone() for shift in reversed(mine[:passed])], r, c)
            typed_in.append(Typed(sheet, place, None if sheet in last else was, change))
    return Trail(shifts, typed_in, set(last))


def results(
    moves: Trail, before: list[Sheet], after: list[Sheet], numbers: Numbers | None = None
) -> list[tuple[Sheet, tuple[int, int], str]]:
    """The formulas that weren't touched and come out differently: where they stand, and what
    they showed."""
    new = {sheet.index: sheet for sheet in after}
    typed_in = {(one.sheet, one.place) for one in moves.typed}
    found = []
    for sheet in before:
        final = new.get(numbers.of(sheet.index) if numbers else sheet.index)
        if sheet.index in moves.mixed:
            continue
        for (r, c), (shown, words) in sorted(sheet.cells.items()):
            if not words.startswith("=") or final is None:
                continue
            place = through(moves.shifts.get(sheet.index, []), r, c)
            if place and (sheet.index, place) not in typed_in and final.shown(*place) != shown:
                found.append((final, place, shown))
    return found


def effects(
    moves: Trail, before: list[Sheet], after: list[Sheet], numbers: Numbers | None = None
) -> list[FileCell]:
    """Those results as Jake sees them, the totals first."""
    several = len(before) > 1
    found = []
    for sheet, (r, c), shown in results(moves, before, after, numbers):
        one = described(
            sheet, r, c, before=shown, after=sheet.shown(r, c), formula=sheet.typed(r, c)
        )
        name = f"{sheet.name}!{one.cell}" if several else one.cell
        found.append(one.model_copy(update={"cell": name}))

    def interest(cell: FileCell) -> int:
        """What people look at first: the row of totals, then a column of them."""
        row = cell.label.split(", ")[0]
        return 0 if RESULT.search(row) else 1 if RESULT.search(cell.label) else 2

    return sorted(found, key=interest)[:EFFECTS]


def lost(now: list[Sheet], changes: list[Change]) -> set[int]:
    """The changes that no longer fit: what they were drafted on says something else now."""
    state = {sheet.index: Sheet(sheet.index, sheet.name, dict(sheet.cells)) for sheet in now}
    gone: set[int] = set()
    for change in changes:
        sheet = state.get(change["sheet"])
        if sheet is None or sheet.name != change["name"] or not fits(sheet, change):
            gone.add(change["id"])
            if sheet is None or change["do"] == "cells":
                continue
        follow(sheet, change)
    return gone


def fits(sheet: Sheet, change: Change) -> bool:
    if change["do"] == "cells":
        return all(sheet.typed(*position(c["cell"])) == c["was"] for c in change["cells"])
    rows = change["do"].endswith("rows")
    if change["do"].startswith("insert"):
        return bool(edge(sheet, change["at"], rows) == change["edge"])
    at = int(change["at"])
    line: list[str] = change["old"][0]
    return [sheet.shown(at, x) if rows else sheet.shown(x, at) for x in range(len(line))] == line
